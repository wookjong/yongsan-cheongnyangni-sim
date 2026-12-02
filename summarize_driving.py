"""Compare fixed input replays. Run from this directory; pandas required."""
from pathlib import Path
import pandas as pd
import hashlib
P=Path(__file__).parent
dates=['2024','2024-11-05','2024-11-06']
modes=['hold','pace_0.5','coast_0.5']
def read(name):return pd.read_csv(P/name)
def save(name,rows):pd.DataFrame(rows).to_csv(P/name,index=False,encoding='utf-8-sig')
rows=[]; agg=[]; dist=[]; sections=[]; phases=[]
for date in ['2026',*dates]:
 baseline=read(f'{date}_hold_summary.csv').input_hash.iloc[0]
 for mode in modes:
  sm=read(f'{date}_{mode}_summary.csv');assert set(sm.input_hash)=={baseline}
  assert (sm.completed==sm.n).all() and (sm.violations==0).all()
  rows.extend(sm.assign(experiment=mode).to_dict('records'))
  a=read(f'{date}_{mode}_trains.csv')
  if mode!='hold':
   for line,g in a.groupby('line'):
    phases.append(dict(dataset=date,mode=mode,line=line,n=len(g),n_coast=int((g.coast_s>0).sum()),**{k:g[k].mean() for k in ['traction_s','cruise_s','coast_s','brake_s']}))
  if date=='2026':
   a=read(f'{date}_{mode}_segments.csv');a['section']=a.section.map(lambda v:'-'.join(sorted(v.split('-'))))
   for (line,section),g in a.groupby(['line','section']):
    sections.append(dict(mode=mode,line=line,section=section,n=len(g),plan_mean=g.plan_run.mean(),sim_mean=g.sim_run.mean(),bias=g.error.mean(),mae=g.error.abs().mean()))
for mode in modes:
 a=pd.concat([read(f'{d}_{mode}_trains.csv') for d in dates]);a=a[a.actual_run.notna()].copy();assert len(a)==195
 a['err']=a.sim_run-a.actual_run;a['arr_err']=a.sim_arr-a.actual_arr;a['actual_entry']=a.actual_arr-a.actual_run
 for line,g in [('ALL',a),*a.groupby('line')]:
  agg.append(dict(mode=mode,line=line,n=len(g),run_mae=g.err.abs().mean(),run_bias=g.err.mean(),run_p90_abs_error=g.err.abs().quantile(.9),arrival_mae=g.arr_err.abs().mean(),actual_entry_delay=(g.actual_entry-g.planned_dep).mean(),sim_entry_delay=(g.sim_dep-g.planned_dep).mean(),entry_mae=(g.sim_dep-g.actual_entry).abs().mean()))
 for kind,x in [('actual',a.actual_arr-a.planned_arr),('sim',a.sim_arr-a.planned_arr)]:
  dist.append(dict(mode=mode,kind=kind,n=len(x),mean=x.mean(),std=x.std(),p10=x.quantile(.1),p50=x.quantile(.5),p90=x.quantile(.9),p95=x.quantile(.95),maximum=x.max(),early_fraction=(x<0).mean()))
head=[]
for h in [120,180,240]:
 tag='2024_coast_0.5'+(f'_h{h}_dt2' if h!=180 else '')
 sm=read(tag+'_summary.csv');assert set(sm.input_hash)=={read('2024_hold_summary.csv').input_hash.iloc[0]}
 head.extend(sm.assign(headway=h).to_dict('records'))
for name,data in [('comparison_all.csv',rows),('actual_195_driving.csv',agg),('delay_distribution.csv',dist),('section_driving_2026.csv',sections),('phase_summary.csv',phases),('headway_sensitivity.csv',head)]:save(name,data)
with open(P/'inputs_sha256.txt','w') as f:
 for name in ['train_inputs.csv','station_events.csv','corridor_comparison.csv','actual_station_events.csv']:
  f.write(hashlib.sha256((P/name).read_bytes()).hexdigest()+'  '+name+'\n')
print(pd.DataFrame(agg).round(3).to_string(index=False));print(pd.DataFrame(dist).round(3).to_string(index=False))
