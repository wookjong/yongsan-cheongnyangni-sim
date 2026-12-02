"""Compare same-direction station order; observed timestamps are minute-resolution.
Stops use departure (destination arrival), through movements use front-entry marker.
No actual metro timestamps are available. No assumption of shared platforms.
"""
import pandas as pd, numpy as np
from pathlib import Path
from itertools import combinations
P=Path(__file__).parent
DATES=['2024','2024-11-05','2024-11-06','2026']
NAMES={'용산':'YS','이촌':'IC','서빙고':'SB','한남':'HN','옥수':'OS','응봉':'EB','왕십리':'WS','청량리':'CR'}
def read(n):return pd.read_csv(P/n,dtype={'train_id':str})
def extract(ds,suffix):
 stem=f'{ds}_refined_1{suffix}'
 t=read(stem+'_trains.csv'); st=read(stem+'_stops.csv'); ps=read(stem+'_passes.csv')
 rows=[]; meta=t.set_index('train_id').to_dict('index'); a=read('actual_station_events.csv'); a=a[a.date==('2024-11-04' if ds=='2024' else ds)]
 origin=pd.Timestamp('2024-11-04' if ds=='2024' else ds) if ds!='2026' else None
 actual={(r.train_id,NAMES[r.station]):r for r in a.itertuples() if r.station in NAMES}
 stops={(r.train_id,r.station):r for r in st.itertuples()}; passes={(r.train_id,r.station):r for r in ps.itertuples()}
 for tid,sta in sorted(stops.keys()|passes.keys()):
  q=meta[tid]; d=q['direction']; dest=('CR' if d=='DN' else ('WS' if q['line']=='BD' else 'YS')); start=('WS' if q['line']=='BD' and d=='DN' else ('YS' if d=='DN' else 'CR'))
  if sta==start:plan,sim=q['planned_dep'],q['sim_dep'];kind='origin'
  elif sta==dest:plan,sim=q['planned_arr'],q['sim_arr'];kind='destination'
  elif (tid,sta) in stops:
   r=stops[tid,sta];plan,sim=r.plan_dep,r.sim_dep;kind='departure'
  else:
   r=passes[tid,sta];plan,sim=r.planned_pass,r.sim_pass;kind='pass'
  act=np.nan
  if (tid,sta) in actual and pd.notna(q['actual_run']):
   r=actual[tid,sta];v=r.actual_last if kind in ('origin','departure') else r.actual_first
   act=(pd.Timestamp(v)-origin).total_seconds()
   if sta==start:act=q['actual_arr']-q['actual_run']
   if sta==dest:act=q['actual_arr']
  if pd.notna(plan) and pd.notna(sim):rows.append(dict(dataset=ds,train_id=tid,station=sta,direction=d,line=q['line'],kind=kind,plan=plan,sim=sim,actual=act))
 return pd.DataFrame(rows)
def audit(suffix=''):
 allrows=pd.concat([extract(d,suffix) for d in DATES]); summaries=[]; inversions=[]
 for (ds,sta,d),g in allrows.groupby(['dataset','station','direction']):
  for ref,comp,tol in [('plan','sim',0),('actual','sim',60),('actual','plan',60)]:
   h=g.dropna(subset=[ref,comp]); n=inv=tie=0; near=ni=nt=0
   for x,y in combinations(h.itertuples(),2):
    delta=getattr(x,ref)-getattr(y,ref); v=getattr(x,comp)-getattr(y,comp)
    if abs(delta)<=tol:continue
    n+=1; nearflag=abs(delta)<=600;near+=nearflag
    if v==0:tie+=1;nt+=nearflag
    elif delta*v<0:
     inv+=1;ni+=nearflag
     inversions.append(dict(dataset=ds,station=sta,direction=d,reference=ref,comparison=comp,train_a=x.train_id,train_b=y.train_id,line_a=x.line,line_b=y.line,reference_gap_s=delta,comparison_gap_s=v,near=nearflag))
   summaries.append(dict(dataset=ds,station=sta,direction=d,reference=ref,comparison=comp,n_pairs=n,inversions=inv,ties=tie,near_pairs=near,near_inversions=ni,near_ties=nt))
 allrows.to_csv(P/f'order_events{suffix}.csv',index=False);pd.DataFrame(summaries).to_csv(P/f'order_summary{suffix}.csv',index=False);pd.DataFrame(inversions).to_csv(P/f'order_inversions{suffix}.csv',index=False)
 print(pd.DataFrame(summaries).groupby(['reference','comparison'])[['n_pairs','inversions','ties','near_pairs','near_inversions','near_ties']].sum())
if __name__=='__main__':
 import sys
 audit(sys.argv[1] if len(sys.argv)>1 else '')
