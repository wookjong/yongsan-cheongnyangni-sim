"""v4.24 Phase 4: dispatch-policy hypotheses on 2024 observed-entry (conditional) replays.
Same scenario as p3 (v4.21 `observed_diagnostic`), headway 120 s (v4.24 recommended) unless --h180.
Interaction metrics compared train-by-train with the same day's actuals:
  * late-entry internal gain: entry delay - exit delay for intercity trains entering >=180 s late
    (observed 2024 aggregate: KTX lose 67-84 s inside YS<->WS)
  * order swaps: intercity pairs (same direction) whose order at exit differs from order at entry

  python p4_policy_2024.py 2024-11-04 {fcfs|class_priority|planned_order|delayed_first} [--h180]
"""
import sys,csv,json,statistics as S
from dataclasses import replace
import experiments as E
import driving_simulator as s
import dispatch_policy as D
from fixed_inputs import m,P
DATE,POL=sys.argv[1],sys.argv[2];H180='--h180' in sys.argv;CAP=[];REFS={}
REC=next((float(x.split('=')[1]) for x in sys.argv if x.startswith('--recovery=')),None)
orig_run=s.run;orig_input=E.input_data
def input_wrapped(dataset,cfg):
    rs,refs,ev,tg=orig_input(dataset,cfg);REFS['refs']=refs;return rs,refs,ev,tg
def run_wrapped(rs,cfg,record=False,**kw):
    if not H180:cfg=replace(cfg,headway=m.HeadwayPolicy(fixed_s=120))
    planned={k:v['planned_dep'] for k,v in REFS['refs'].items() if v.get('planned_dep') is not None}
    cfg=replace(cfg,dispatch_policy=D.build(POL,planned))
    if REC is not None:
        # recovery hypothesis: a train entering late keeps a share (1-REC) of its entry delay on all later
        # planned targets, i.e. REC=0 -> it runs its planned segment times (no recovery running)
        sh={}
        for tid,r in REFS['refs'].items():
            if r.get('actual_run') is None:continue
            sh[tid]=max(0.,(r['actual_arr']-r['actual_run'])-r['planned_dep'])*(1-REC)
        at={k:v+sh.get(k[0],0.) for k,v in cfg.arrival_targets.items()}
        dt_={}
        for k,v in cfg.departure_targets.items():
            # origin gate is already the observed departure; shift later stops only
            dt_[k]=v if (k[0] in sh and abs(v-(REFS['refs'][k[0]]['actual_arr']-REFS['refs'][k[0]]['actual_run']))<1) else v+sh.get(k[0],0.)
        cfg=replace(cfg,arrival_targets=at,departure_targets=dt_)
    r=orig_run(rs,cfg,record=True,**kw);CAP.append(r);return r

def rows_from_result(res,refs):
    """v4.24 fix: metrics from the in-memory result (parallel runs overwrite experiments/<tag>_trains.csv)."""
    out=[]
    for st in res.states:
        tid=st.req.train.id;r=refs[tid];start=st.departure if 0 in st.stops else st.admitted
        out.append(dict(train_id=tid,direction=st.req.train.direction,completed=str(st.done),actual_run=r.get('actual_run'),actual_arr=r.get('actual_arr'),planned_dep=r.get('planned_dep'),planned_arr=r.get('planned_arr'),sim_dep=start,sim_arr=st.arrived,sim_run=(st.arrived-start) if st.done else None))
    return out
E.input_data=input_wrapped;E.s.run=run_wrapped
scen='bd_unknown_ktx_link_observed' if DATE=='2024-11-05' else 'bd_link_observed'
E.run(DATE,scen);res=CAP[-1]
rows=rows_from_result(res,REFS['refs'])
f=lambda r,k:float(r[k]) if r.get(k) not in (None,'') else None
act=[r for r in rows if r['actual_run'] is not None and r['completed']=='True']
err=[f(r,'sim_run')-f(r,'actual_run') for r in act];arr=[f(r,'sim_arr')-f(r,'actual_arr') for r in act]
delay=sorted(f(r,'sim_arr')-f(r,'planned_arr') for r in act)
def gains(sim):
    out=[]
    for r in act:
        a_dep=f(r,'actual_arr')-f(r,'actual_run');ed=a_dep-f(r,'planned_dep')
        if ed<180:continue
        xd=(f(r,'sim_arr') if sim else f(r,'actual_arr'))-f(r,'planned_arr');out.append(ed-xd)
    return out
def swaps(sim):
    n=0;tot=0
    for d in ('DN','UP'):
        v=[r for r in act if r['direction']==d]
        for i in range(len(v)):
            for j in range(i+1,len(v)):
                a,b=v[i],v[j]
                ea=f(a,'actual_arr')-f(a,'actual_run');eb=f(b,'actual_arr')-f(b,'actual_run')
                if abs(ea-eb)>900 or ea==eb:continue
                xa,xb=(f(a,'sim_arr'),f(b,'sim_arr')) if sim else (f(a,'actual_arr'),f(b,'actual_arr'))
                tot+=1;n+=(ea<eb)!=(xa<xb)
    return n,tot
og,sg=gains(False),gains(True);os_,ss=swaps(False),swaps(True)
holds=sum(1 for e in res.events if e['event']=='DENIED' and e.get('reason','').startswith('POLICY'))
out=dict(date=DATE,policy=POL,recovery=REC,headway=180 if H180 else 120,n=len(act),run_mae=round(S.mean(map(abs,err)),2),bias=round(S.mean(err),2),arr_mae=round(S.mean(map(abs,arr)),2),p95_delay=delay[int(.95*(len(delay)-1))],
         late_n=len(og),late_gain_obs=round(S.mean(og),1) if og else None,late_gain_sim=round(S.mean(sg),1) if sg else None,
         swaps_obs=os_[0],swaps_sim=ss[0],pairs=os_[1],policy_hold_events=holds,violations=len(res.violations))
print('P4RESULT',json.dumps(out))
