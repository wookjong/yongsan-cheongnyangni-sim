"""Matched service-number and matched physical-unit evaluation."""
import audit_order as a,pandas as pd
from itertools import combinations
P=a.P
frames=[];out=[];rows=[];obs=[]
for d in a.DATES:
 aliases=set() if d=='2026' else set(pd.read_csv(P/(d+'_coupling_planned.csv'),dtype=str).service_id)
 for mode,suf in [('v4.19',''),('coupled','_coupled' if d!='2026' else '')]:
  e=a.extract(d,suf);e=e[~e.train_id.isin(aliases)].copy();e['scenario']=mode;frames.append(e)
  for (sta,dr),g in e.groupby(['station','direction']):
   for ref,comp,tol in [('plan','sim',0),('actual','sim',60),('actual','plan',60)]:
    n=inv=tie=0
    for x,y in combinations(g.dropna(subset=[ref,comp]).itertuples(),2):
     delta=getattr(x,ref)-getattr(y,ref);v=getattr(x,comp)-getattr(y,comp)
     if not tol<abs(delta)<=600:continue
     n+=1;inv+=delta*v<0;tie+=v==0
    out.append(dict(dataset=d,scenario=mode,station=sta,direction=dr,reference=ref,comparison=comp,near_pairs=n,near_inversions=inv,near_ties=tie))
  if d!='2026':
   t=a.read(d+'_refined_1'+suf+'_trains.csv');t['scenario']=mode;t['physical_eval']=~t.train_id.isin(aliases);rows.append(t)
   t=a.read(d+'_refined_1_observed'+suf+'_trains.csv');t=t[t.actual_run.notna()].copy();t['scenario']=mode;t['dataset']=d;t['boundary_error']=t.sim_dep-(t.actual_arr-t.actual_run);t['run_error']=t.sim_run-t.actual_run;t['arrival_error']=t.sim_arr-t.actual_arr;obs.append(t)
pd.concat(frames).to_csv(P/'physical_order_events.csv',index=False);pd.DataFrame(out).to_csv(P/'physical_order_summary.csv',index=False)
t=pd.concat(rows);t['run_error']=t.sim_run-t.actual_run;t['arrival_error']=t.sim_arr-t.actual_arr;t['plan_error']=t.sim_run-t.planned_run;t.to_csv(P/'coupled_comparison_trains.csv',index=False)
pd.concat(obs).to_csv(P/'coupled_observed_boundary.csv',index=False)
for label,g in [('logical',t),('matched physical',t[t.physical_eval])]:
 print(label,g[g.actual_run.notna()].groupby('scenario').agg(n=('run_error','size'),mae=('run_error',lambda v:v.abs().mean()),bias=('run_error','mean'),arr=('arrival_error',lambda v:v.abs().mean())))
