from pathlib import Path
import pandas as pd
import numpy as np
P=Path(__file__).parent;E=P/'experiments';dates=['2024-11-04','2024-11-05','2024-11-06']
summary=pd.concat([pd.read_csv(p) for p in sorted(E.glob('*_summary.csv'))],ignore_index=True)
summary.to_csv(P/'experiment_summary.csv',index=False)
rows=[]
for name,scenarios in {'baseline':['baseline_planned']*3,'bd':['bd']*3,'bd_unknown':['bd','bd_unknown_ktx','bd'],'noallow':['noallow']*3,'h120':['h120']*3,'observed_baseline':['baseline_observed']*3,'observed_enriched':['bd_link_observed','bd_unknown_ktx_link_observed','bd_link_observed'],**{f'bd_seed{i}':[f'bd_seed{i}']*3 for i in (41,42,43)}}.items():
 paths=[E/f'{d}__{s}_trains.csv' for d,s in zip(dates,scenarios)]
 if not all(p.exists() for p in paths):continue
 df=pd.concat([pd.read_csv(p).assign(date=d) for p,d in zip(paths,dates)]);a=df[df.actual_run.notna()].copy();assert len(a)==174
 e=a.sim_run-a.actual_run;ar=a.sim_arr-a.actual_arr;de=a.sim_arr-a.planned_arr;real=a.actual_arr-a.planned_arr
 rows.append(dict(scenario=name,n=len(df),n_actual=len(a),mae=e.abs().mean(),rmse=np.sqrt((e**2).mean()),bias=e.mean(),arrival_mae=ar.abs().mean(),arrival_bias=ar.mean(),p95_delay=de.quantile(.95),actual_p95=real.quantile(.95),late300=(de>=300).mean(),actual_late300=(real>=300).mean(),station_hold=df.station_hold_s.sum(),signal_hold=df.signal_hold_s.sum(),within60=(e.abs()<=60).mean(),within120=(e.abs()<=120).mean()))
pd.DataFrame(rows).to_csv(P/'aggregate_physical174.csv',index=False)
print(pd.DataFrame(rows).round(3).to_string(index=False))
