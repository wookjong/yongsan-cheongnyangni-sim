"""Fixed timetable and conditional boundary replay comparisons (no fitting to actual outputs)."""
import pandas as pd
from pathlib import Path
P=Path(__file__).parent
D=['2024','2024-11-05','2024-11-06']; tags=['coast_0.5','coast_0.75','coast_0.9','coast_1','refined_1','waypoint_1','refined_1_observed']
rows=[]; checks=[]; passes=[]
for tag in tags:
    alltr=[]
    for d in (['2026']+D if 'observed' not in tag else D):
        a=pd.read_csv(P/f'{d}_{tag}_summary.csv');orig=pd.read_csv(P/f'{d}_coast_0.5_summary.csv')
        assert a.input_hash.equals(orig.input_hash),f'schedule changed: {d} {tag}'
        assert (a.completed==a.n).all() and (a.violations==0).all(),f'invalid {d} {tag}'
        for _,r in a.iterrows():checks.append(dict(scenario=tag,**r.to_dict()))
        if d=='2026':continue
        t=pd.read_csv(P/f'{d}_{tag}_trains.csv');t=t[t.actual_run.notna()].copy();alltr.append(t)
    t=pd.concat(alltr);assert len(t)==195
    for l in ('ALL','ITX','KTX'):
        u=t if l=='ALL' else t[t.line==l];e=u.sim_run-u.actual_run;a=u.sim_arr-u.actual_arr;entry=u.sim_dep-(u.actual_arr-u.actual_run)
        rows.append(dict(scenario=tag,line=l,n=len(u),run_mae=e.abs().mean(),run_bias=e.mean(),arr_mae=a.abs().mean(),entry_bias=entry.mean(),entry_mae=entry.abs().mean(),run_underestimate_count=(e<0).sum(),p95_terminal_delay=(u.sim_arr-u.planned_arr).quantile(.95),actual_p95_terminal_delay=(u.actual_arr-u.planned_arr).quantile(.95),schedule_only_run_mae=(u.planned_run-u.actual_run).abs().mean(),planned_run_mae=(u.sim_run-u.planned_run).abs().mean()))
for d in ['2026']+D:
    for tag in ['refined_1','waypoint_1']:
        p=pd.read_csv(P/f'{d}_{tag}_passes.csv');p=p[~p.station.isin(['YS','CR'])]
        passes.append(dict(dataset=d,scenario=tag,n=len(p),planned_pass_mae=p.error.abs().mean(),planned_pass_bias=p.error.mean()))
pd.DataFrame(rows).to_csv(P/'v4_19_actual195.csv',index=False,encoding='utf-8-sig')
pd.DataFrame(checks).to_csv(P/'v4_19_comparison.csv',index=False,encoding='utf-8-sig')
pd.DataFrame(passes).to_csv(P/'v4_19_passage_comparison.csv',index=False,encoding='utf-8-sig')
