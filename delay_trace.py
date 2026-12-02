"""v4.24 Phase 5 — delay tracing and exogenous entry-delay sampling.

Exogenous model (day-block bootstrap, calibration months only):
  pick ONE calibration weekday (Sep-Oct 2026) per simulated day -> every train takes the entry delay that the
  same train number had on that day; if it did not run that day, a random delay of the same class/direction and
  3-h bin from that day; else from the whole calibration pool. Keeps common daily state and time-of-day effects.
  Never uses validation-month (Nov) observations.

Tracing (post-processing of a recorded run; engine unchanged):
  * request wait   = DENIED -> GRANT intervals (authority waiting; NOT lost time)
  * lost stop time = part of a wait interval during which the train is actually stationary outside a
                     scheduled stop -> attributed to the blocker of that interval (each second counted once)
  * endogenous     = exit delay - entry delay (pacing anchored to the delayed entry, i.e. no recovery running)
  * unattributed   = endogenous - attributed stop time (speed reductions behind a leader, pacing infeasibility)
  * propagation    = blocker -> victim graph of lost stop time; roots = exogenously delayed trains (>=180 s)
"""
import csv,random,collections
from pathlib import Path
CAL_MONTHS=('09','10')
# Abnormal-operation days excluded from validation: rail-union work-to-rule ("안전 운행 투쟁") 2026-11-26..12-04
# (Seoul Shinmun 2026-12-01). Observed delays on 11/26-27 are several times the normal level.
# Public holidays that fall on Mon-Fri in the calibration months (추석 9/24-25, 개천절 대체공휴일 10/5, 한글날 10/9):
# holiday timetables/traffic, so they are not weekday calibration days.
HOLIDAYS=frozenset({'20260924','20260925','20261005','20261009'})
DISRUPTED_DATES=frozenset({'20261126','20261127','20261130','20261201','20261202','20261203','20261204'})
P=Path(__file__).parent

def load_observed(path=None):
    path=path or P.parent/'v424_work'/'p5'/'observed_delays_2026.csv'
    with open(path,encoding='utf-8-sig') as f:return list(csv.DictReader(f))

class EntryDelaySampler:
    def __init__(self,rows,seed,date=None):
        # v4.24 fix: the stream depends on (simulated date, seed). Before, every simulated date with the same seed
        # drew the SAME calibration day, so N dates x K seeds were only K distinct exogenous scenarios.
        self.rng=random.Random(f'{date}|{seed}' if date is not None else seed)
        cal=[r for r in rows if r['date'][4:6] in CAL_MONTHS and int(r['weekday'])<5 and r['entry_delay']!='']
        self.days=sorted({r['date'] for r in cal})
        self.by_day=collections.defaultdict(dict);self.bin=collections.defaultdict(list);self.pool=collections.defaultdict(list)
        for r in cal:
            v=float(r['entry_delay']);self.by_day[r['date']][(r['cls'],r['direction'],r['train_no'])]=v
            self.bin[(r['date'],r['cls'],r['direction'],int(r['hour'])//3)].append(v);self.pool[(r['cls'],r['direction'])].append(v)
        # holidays are rejected by redrawing (not removed from the list) so that every non-holiday draw made
        # before this fix is reproduced exactly (Phase 6 runs never drew a holiday)
        self.day=self.rng.choice(self.days)
        while self.day in HOLIDAYS or self.day in DISRUPTED_DATES:self.day=self.rng.choice(self.days)
    def delay(self,cls,direction,train_no,hour):
        d=self.by_day[self.day].get((cls,direction,train_no))
        if d is None:
            b=self.bin.get((self.day,cls,direction,int(hour)//3))
            d=self.rng.choice(b) if b else self.rng.choice(self.pool[(cls,direction)])
        return max(0.,d)  # early running is not injected as negative delay

def trace(res,exo,planned_exit,exit_time):
    """res: recorded engine result; exo: {tid: injected entry delay}; planned_exit: {tid: planned exit time};
    exit_time: function(state)->simulated exit time. Returns per-train rows and propagation edges."""
    states={st.req.train.id:st for st in res.states}
    dwell={tid:[(r['arrival_s'],r['departure_s'] if r['departure_s'] is not None else r['arrival_s']) for r in st.stop_records.values()] for tid,st in states.items()}
    # stationary samples outside scheduled stops
    def stopped_secs(tid,t0,t1):
        st=states[tid];sm=st.samples;tot=0.
        for (a,x,v,_),(b,_,_,_) in zip(sm,sm[1:]):
            lo,hi=max(a,t0),min(b,t1)
            if hi<=lo or v>0.5:continue
            mid=(lo+hi)/2
            if any(s-1<=mid<=e+1 for s,e in dwell[tid]):continue
            tot+=hi-lo
        return tot
    pend={};edges=collections.defaultdict(float);wait=collections.defaultdict(float)
    for e in res.events:
        if e['event'] not in ('DENIED','GRANT'):continue
        key=(e['train_id'],e['group']);prev=pend.pop(key,None)
        if prev is not None:
            wait[e['train_id']]+=e['time_s']-prev['time_s']
            b=prev.get('blocker') or 'none'
            lost=stopped_secs(e['train_id'],prev['time_s'],e['time_s'])
            if lost>0:edges[(b,e['train_id'])]+=lost
        if e['event']=='DENIED':pend[key]=e
    rows=[]
    for tid,st in states.items():
        if tid not in planned_exit or planned_exit[tid] is None:continue
        x=exit_time(st)
        if x is None:continue
        exit_delay=x-planned_exit[tid];ent=exo.get(tid,0.);endo=exit_delay-ent
        att=sum(v for (b,v2),v in edges.items() if v2==tid)
        rows.append(dict(train_id=tid,entry_delay=ent,exit_delay=round(exit_delay,1),endogenous=round(endo,1),request_wait=round(wait[tid],1),lost_stop_attributed=round(att,1),unattributed=round(endo-att,1)))
    return rows,dict(edges)

def propagation(edges,exo,min_root=180.,min_edge=10.):
    out=collections.defaultdict(list)
    for (b,v),s in edges.items():
        if s>=min_edge:out[b].append((v,s))
    res=[]
    for root,d in exo.items():
        if d<min_root:continue
        seen={root};frontier=[root];lost=0.;depth=0;maxd=0
        while frontier:
            nxt=[]
            for b in frontier:
                for v,s in out.get(b,()):
                    lost+=s
                    if v not in seen:seen.add(v);nxt.append(v)
            if nxt:depth+=1;maxd=depth
            frontier=nxt
        res.append(dict(root=root,root_delay=d,affected=len(seen)-1,lost_downstream_s=round(lost,1),amplification=round(lost/d,3),depth=maxd))
    return res
