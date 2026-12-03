"""Parametric delay noise for the timetable simulator (v4.24 Phase 7, experimental).

Why parametric instead of the day-block bootstrap (delay_trace.EntryDelaySampler)
  * a user timetable has new / renumbered trains: bootstrap by train number does not apply
  * delays can be scaled for scenarios (e.g. a bad day) and every source is explicit
  * KTX UP can be driven by the Cheongnyangni ARRIVAL delay (upstream of the corridor) instead of the CR
    DEPARTURE delay, which may already contain waiting for the metro ahead (double counting hypothesis)

Noise design (all delays >= 0; early running is not noise — ITX recovery `--rec` and dispatch handle it)
  1. day factor   one lognormal multiplier per simulated day on every component (bad days are correlated)
  2. entry delay  per class/direction: 0 with prob p0, else lognormal(median, sigma)
                  ITX/KTX: fitted on Sep-Oct 2026 weekdays (Korail actual vs plan, minute resolution)
                  per train number (`entry_by_train`, Phase 7b): a train with >= min_n Sep-Oct days gets its own
                  p0 and median (class sigma). Each train's typical lateness is stable over months (ITX UP:
                  corr 0.92 Sep-Oct vs Nov; peak vs off-peak does NOT differ), so this replaces a peak split.
                  Trains not in the table (new / renumbered) use the class distribution.
                  metro: structure only, OFF (no normal-day metro boundary data yet)
                  KTX UP CR dwell (`ktx_cr_dwell`, Phase 7c, arrival mode): the CR departure delay is
                  max(0, arrival delay + y), y = departure delay - max(arrival delay, 0) drawn from the fitted
                  empirical quantiles of its arrival-delay bin. Observed: late KTX do NOT shorten the CR dwell to
                  the minimum (Sep-Oct: +40 s over plan at 1-120 s late, +20 s at > 300 s), whereas the old rule
                  (dwell -> KTX_MIN_DWELL_CR) absorbed the lateness. Separate RNG stream, so the other draws are
                  unchanged and runs stay comparable with the previous config.
                  OFF by default: on the Sep->Oct split the mean moves from -34 s to +23 s but very late KTX then
                  lose far too much in the corridor (dispatch does not favour them; see README Phase 7c).
                  `downstream_recovery` (Phase 7d, absent = 1): share of the departure lateness a late KTX may
                  recover before 용산 (0 = downstream targets shifted by it; Sep data: no recovery). Used with
                  simulate_timetable --ktx-first (config H, README Phase 7d).
  3. dwell noise  extra dwell at scheduled intermediate stops (engine `disturbances`; slack before a
                  departure target absorbs it):
                  per stop = train_factor * Exp(mean[group, peak]) + Bernoulli(p_event) * lognormal(event)
                  metro: PROVISIONAL from 2026-12-02 07-09 realtime arrivals (work-to-rule day!) — not calibrated
                  ITX:   peak only, sized to the Sep-Oct on-time peak in-corridor loss (+77 s/trip) — hypothesis
                         that the loss is dwell (boarding), not running time

  python noise_model.py fit                              # refit ITX/KTX entry parts (Sep-Oct) -> noise_params.json
  python noise_model.py fit --months 09 --out <json>     # fit on a subset of months (time-split validation)
"""
import json,math,random,collections,statistics as S
from pathlib import Path
P=Path(__file__).parent
PARAMS=P/'noise_params.json'
PEAK_HOURS=frozenset((7,8,17,18))
MIN_N=15
MAJOR=frozenset(('YS','WS','CR'))
CR_BINS=(0.,120.,300.)   # arrival-delay bin edges for ktx_cr_dwell: <=0 | (0,120] | (120,300] | >300

def cr_bin(a):return sum(a>x for x in CR_BINS)

def load(path=None):
    return json.loads(Path(path or PARAMS).read_text(encoding='utf-8'))

class Noise:
    def __init__(self,params,seed,scale=1.):
        self.p=params;self.rng=random.Random(f'noise|{seed}');self.scale=scale
        self.day=math.exp(self.rng.gauss(0.,params['day_sigma']))*scale
        self.train_factor={};self.rng_cr=random.Random(f'cr|{seed}')
    def _mix(self,c,median=None,p0=None):
        if self.rng.random()<(c['p0'] if p0 is None else p0):return 0.
        return self.day*(c['median_s'] if median is None else median)*math.exp(self.rng.gauss(0.,c['sigma']))
    def entry(self,cls,direction,ktx_up_source='arrival',train_no=None):
        key={'ITX':f'ITX_{direction}','KTX':f'KTX_{direction}'}.get(cls,'metro')
        if key=='KTX_UP':key+='_'+ktx_up_source
        c=self.p['entry'].get(key)
        if not c or not c.get('enabled',True):return 0.
        bt=self.p.get('entry_by_train',{})
        t=bt.get(key,{}).get(str(train_no)) if bt.get('enabled',False) and train_no else None
        return self._mix(c,t['median_s'],t['p0']) if t else self._mix(c)
    def cr_extra(self,arr_delay):
        """KTX UP: y = CR departure delay - arrival delay (arrival delay > 0) or the departure delay itself (on time);
        None when the component is absent/disabled (caller keeps the old minimum-dwell rule)."""
        c=self.p.get('ktx_cr_dwell')
        if not c or not c.get('enabled',True):return None
        u=self.rng_cr.random()
        if self.scale==0:return 0.
        q=c['bins'][cr_bin(arr_delay)]['q'];x=u*(len(q)-1);i=min(int(x),len(q)-2)
        return q[i]+(q[i+1]-q[i])*(x-i)
    def dwell(self,tid,cls,station,hour):
        grp=self.p['dwell'].get('ITX' if cls=='ITX' else 'metro' if cls in ('GJ','GJX','BD') else None)
        if not grp or not grp.get('enabled',True):return 0.
        c=grp['major' if station in MAJOR else 'minor']['peak' if int(hour) in PEAK_HOURS else 'offpeak']
        f=self.train_factor.setdefault(tid,math.exp(self.rng.gauss(0.,self.p['train_sigma'])))
        x=self.day*f*self.rng.expovariate(1./c['mean_s']) if c['mean_s']>0 else 0.
        if c.get('p_event',0)>0 and self.rng.random()<c['p_event']:x+=self.day*c['event_median_s']*math.exp(self.rng.gauss(0.,c['event_sigma']))
        return x

# ---------------------------------------------------------------- fitting (ITX/KTX entry, day factor)
def _fit(v):
    pos=[x for x in v if x>0];n=len(v)
    if not pos:return dict(p0=1.,median_s=0.,sigma=0.)
    lg=[math.log(x) for x in pos]
    return dict(p0=round(1-len(pos)/n,3),median_s=round(math.exp(S.median(lg)),1),sigma=round(S.pstdev(lg),3),n=n)

def _quant(v,k=21):
    v=sorted(v);return [round(v[round(i*(len(v)-1)/(k-1))],1) for i in range(k)]

def fit(months=('09','10'),out=None):
    import csv,inputs_v424 as iv
    from delay_trace import HOLIDAYS,DISRUPTED_DATES
    with open(P.parent/'v424_work'/'p5'/'observed_delays_2026.csv',encoding='utf-8-sig') as f:
        obs=[r for r in csv.DictReader(f) if r['date'][4:6] in months and int(r['weekday'])<5 and r['entry_delay']!='' and r['date'] not in HOLIDAYS|DISRUPTED_DATES]
    v=collections.defaultdict(list);daily=collections.defaultdict(list)
    for r in obs:
        e=float(r['entry_delay']);v[(r['cls'],r['direction'])].append(e);daily[r['date']].append(max(0.,e))
    # KTX UP arrival delay at CR = departure delay - (actual dwell - planned dwell[2024 plan median])
    dw=iv.ktx_cr_dwell_2024();info={(r['run_ymd'],r['trn_no']):r for r in iv.korail_items('info_청량리_20260901_20261130.json') if r['trn_no'][:3] in ('007','008') and r.get('trn_arvl_dt') and r.get('trn_dptre_dt')}
    arr=[];arr_no=[];ydep=collections.defaultdict(list)
    for r in obs:
        if r['cls']!='KTX' or r['direction']!='UP' or (r['date'],r['train_no']) not in info:continue
        i=info[(r['date'],r['train_no'])];aw=iv.tod(i['trn_dptre_dt'],r['date'])-iv.tod(i['trn_arvl_dt'],r['date'])
        arr.append(float(r['entry_delay'])-(aw-dw.get((r['train_no'][2],'UP'),120.)));arr_no.append(r['train_no'])
        ydep[cr_bin(arr[-1])].append(float(r['entry_delay'])-max(arr[-1],0.))
    means=[S.mean(x) for x in daily.values()];mu=S.mean(means)
    p=load() if PARAMS.exists() else {}
    p.setdefault('entry',{});p['day_sigma']=round(S.pstdev([math.log(max(m,1.)/mu) for m in means]),3)
    for k in ('ITX_DN','ITX_UP','KTX_DN'):p['entry'][k]=dict(_fit(v[tuple(k.split('_'))]),source='Sep-Oct 2026 weekday Korail actual-plan (minute res.)')
    p['entry']['KTX_UP_departure']=dict(_fit(v[('KTX','UP')]),source='CR departure delay (may include waiting in the corridor)')
    p['entry']['KTX_UP_arrival']=dict(_fit(arr),source='CR arrival delay = dep delay - (actual dwell - 2024 planned dwell)')
    # per train number (Phase 7b): own p0 and median, class sigma; >= MIN_N Sep-Oct days
    byno=collections.defaultdict(lambda:collections.defaultdict(list))
    for r in obs:
        k=f"{r['cls']}_{r['direction']}"+('_departure' if (r['cls'],r['direction'])==('KTX','UP') else '')
        byno[k][r['train_no']].append(float(r['entry_delay']))
    for no,x in zip(arr_no,arr):byno['KTX_UP_arrival'][no].append(x)
    bt=dict(enabled=True,min_n=MIN_N,source='Sep-Oct 2026 weekdays, per train number; sigma from the class entry')
    for k,d in byno.items():
        tab={}
        for no,v in sorted(d.items()):
            if len(v)<MIN_N:continue
            pos=[x for x in v if x>0]
            tab[no]=dict(p0=round(1-len(pos)/len(v),3),median_s=round(math.exp(S.median([math.log(x) for x in pos])),1) if len(pos)>=5 else p['entry'][k]['median_s'],n=len(v))
        bt[k]=tab
    p['entry_by_train']=bt
    mon='+'.join(months)
    p['ktx_cr_dwell']=dict(enabled=p.get('ktx_cr_dwell',{}).get('enabled',False),bin_edges_s=list(CR_BINS),source=f'months {mon} weekdays: CR dep delay - max(arr delay, 0), KTX UP (minute res.; arr delay = dep delay - (actual - 2024 planned dwell))',
                           bins=[dict(n=len(ydep[b]),mean_s=round(S.mean(ydep[b]),1),q=_quant(ydep[b])) for b in range(len(CR_BINS)+1)])
    if tuple(months)!=('09','10'):p['entry_by_train']['source']=p['entry_by_train']['source'].replace('Sep-Oct 2026',f'months {mon} 2026')
    dst=Path(out) if out else PARAMS
    dst.write_text(json.dumps(p,ensure_ascii=False,indent=1),encoding='utf-8');print(json.dumps(p['entry'],ensure_ascii=False,indent=1),'day_sigma',p['day_sigma'])

if __name__=='__main__':
    import sys
    if sys.argv[1:2]==['fit']:
        a=sys.argv[2:];g=lambda k,d:a[a.index(k)+1] if k in a else d
        fit(tuple(g('--months','09,10').split(',')),g('--out',None))
