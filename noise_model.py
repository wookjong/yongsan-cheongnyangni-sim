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
  3. dwell noise  extra dwell at scheduled intermediate stops (engine `disturbances`; slack before a
                  departure target absorbs it):
                  per stop = train_factor * Exp(mean[group, peak]) + Bernoulli(p_event) * lognormal(event)
                  metro: PROVISIONAL from 2026-12-02 07-09 realtime arrivals (work-to-rule day!) — not calibrated
                  ITX:   peak only, sized to the Sep-Oct on-time peak in-corridor loss (+77 s/trip) — hypothesis
                         that the loss is dwell (boarding), not running time

  python noise_model.py fit        # refit ITX/KTX entry parts from the observed tables -> noise_params.json
"""
import json,math,random,collections,statistics as S
from pathlib import Path
P=Path(__file__).parent
PARAMS=P/'noise_params.json'
PEAK_HOURS=frozenset((7,8,17,18))
MIN_N=15
MAJOR=frozenset(('YS','WS','CR'))

def load(path=None):
    return json.loads(Path(path or PARAMS).read_text(encoding='utf-8'))

class Noise:
    def __init__(self,params,seed,scale=1.):
        self.p=params;self.rng=random.Random(f'noise|{seed}');self.scale=scale
        self.day=math.exp(self.rng.gauss(0.,params['day_sigma']))*scale
        self.train_factor={}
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

def fit():
    import csv,inputs_v424 as iv
    from delay_trace import HOLIDAYS,DISRUPTED_DATES
    with open(P.parent/'v424_work'/'p5'/'observed_delays_2026.csv',encoding='utf-8-sig') as f:
        obs=[r for r in csv.DictReader(f) if r['date'][4:6] in ('09','10') and int(r['weekday'])<5 and r['entry_delay']!='' and r['date'] not in HOLIDAYS|DISRUPTED_DATES]
    v=collections.defaultdict(list);daily=collections.defaultdict(list)
    for r in obs:
        e=float(r['entry_delay']);v[(r['cls'],r['direction'])].append(e);daily[r['date']].append(max(0.,e))
    # KTX UP arrival delay at CR = departure delay - (actual dwell - planned dwell[2024 plan median])
    dw=iv.ktx_cr_dwell_2024();info={(r['run_ymd'],r['trn_no']):r for r in iv.korail_items('info_청량리_20260901_20261130.json') if r['trn_no'][:3] in ('007','008') and r.get('trn_arvl_dt') and r.get('trn_dptre_dt')}
    arr=[];arr_no=[]
    for r in obs:
        if r['cls']!='KTX' or r['direction']!='UP' or (r['date'],r['train_no']) not in info:continue
        i=info[(r['date'],r['train_no'])];aw=iv.tod(i['trn_dptre_dt'],r['date'])-iv.tod(i['trn_arvl_dt'],r['date'])
        arr.append(float(r['entry_delay'])-(aw-dw.get((r['train_no'][2],'UP'),120.)));arr_no.append(r['train_no'])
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
    PARAMS.write_text(json.dumps(p,ensure_ascii=False,indent=1),encoding='utf-8');print(json.dumps(p['entry'],ensure_ascii=False,indent=1),'day_sigma',p['day_sigma'])

if __name__=='__main__':
    import sys
    if sys.argv[1:]==['fit']:fit()
