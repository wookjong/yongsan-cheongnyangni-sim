"""v4.24 Phase 3: headway-rule sensitivity on 2024 observed-entry (conditional) replays.
Runs the v4.21/23 recommended `observed_diagnostic` scenario unchanged except for the headway rule, records
trajectories, and measures passing-time gaps between consecutive intercity trains (ITX/KTX) at intermediate stations.
Observed 2024 reference (reservation-system actuals, minute resolution, same 5 stations):
  certainly <180 s: 23/2092 = 1.1 %;  observed <=3 min (true gap may reach 240 s): 76/2092 = 3.6 %.

  python p3_headway_2024.py 2024-11-04 {h180|h120|section|none}
"""
import sys,csv,json,collections,statistics as S
from dataclasses import replace
import experiments as E
import driving_simulator as s
from fixed_inputs import m,P
VAR=sys.argv[2];DATE=sys.argv[1];CAP=[];REFS={}
orig=s.run;orig_input=E.input_data
def input_wrapped(dataset,cfg):
    rs,refs,ev,tg=orig_input(dataset,cfg);REFS['refs']=refs;return rs,refs,ev,tg
def wrapped(rs,cfg,record=False,**kw):
    if VAR=='h120':cfg=replace(cfg,headway=m.HeadwayPolicy(fixed_s=120))
    elif VAR=='section':cfg=replace(cfg,headway_scope='section_entry')
    elif VAR=='none':cfg=replace(cfg,headway_scope='none')
    r=orig(rs,cfg,record=True,**kw);CAP.append(r);return r

def rows_from_result(res,refs):
    """v4.24 fix: metrics from the in-memory result (parallel runs overwrite experiments/<tag>_trains.csv)."""
    out=[]
    for st in res.states:
        tid=st.req.train.id;r=refs[tid];start=st.departure if 0 in st.stops else st.admitted
        out.append(dict(train_id=tid,direction=st.req.train.direction,completed=str(st.done),actual_run=r.get('actual_run'),actual_arr=r.get('actual_arr'),planned_dep=r.get('planned_dep'),planned_arr=r.get('planned_arr'),sim_dep=start,sim_arr=st.arrived,sim_run=(st.arrived-start) if st.done else None))
    return out
E.s.run=wrapped;E.input_data=input_wrapped
scen='bd_unknown_ktx_link_observed' if DATE=='2024-11-05' else 'bd_link_observed'
E.run(DATE,scen)
res=CAP[-1]
rows=rows_from_result(res,REFS['refs'])
act=[r for r in rows if r['actual_run'] is not None and r['completed']=='True']
err=[r['sim_run']-r['actual_run'] for r in act];arr=[r['sim_arr']-r['actual_arr'] for r in act]
delay=sorted(r['sim_arr']-r['planned_arr'] for r in act)
MID=['IC','SB','HN','OS','EB']
def passage(st,station):
    for r in st.stop_records.values():
        if r['station']==station:return r['arrival_s']
    x=next((loc for loc,n in st.passage_positions if n==station),None)
    if x is None:return None
    sm=st.samples
    for (t0,x0,_,_),(t1,x1,_,_) in zip(sm,sm[1:]):
        if x0<=x<=x1 and x1>x0:return t0+(t1-t0)*(x-x0)/(x1-x0)
    return None
ev=collections.defaultdict(list)
for st in res.states:
    L=m.effective(st.req.train).line
    if L not in ('ITX','KTX'):continue
    for n in MID:
        t=passage(st,n)
        if t is not None:ev[(n,st.req.train.direction)].append(t)
gaps=[b-a for v in ev.values() for a,b in zip(sorted(v),sorted(v)[1:])]
out=dict(date=DATE,variant=VAR,n_actual=len(act),run_mae=round(S.mean(map(abs,err)),2),bias=round(S.mean(err),2),arr_mae=round(S.mean(map(abs,arr)),2),
         p95_delay=delay[int(.95*(len(delay)-1))],violations=len(res.violations),gaps=len(gaps),share_lt180=round(sum(g<180 for g in gaps)/len(gaps),4),share_lt120=round(sum(g<120 for g in gaps)/len(gaps),4),min_gap=round(min(gaps),1),
         signal_hold=round(sum(st.signal_hold_s for st in res.states),1))
print('P3RESULT',json.dumps(out))
