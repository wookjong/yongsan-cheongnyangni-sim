"""Empirical target fit, not a measured limit; split by date."""
from pathlib import Path
from functools import lru_cache
import pandas as pd
import numpy as np
import bottleneck_simulator as sim
m=sim.m; P=Path(__file__).parent
NAMES=[m.STATIONS[x][0] for x in m.ORDER]; codes=dict(zip(NAMES,m.ORDER))
keys=['date','train_id','service','direction','stops']
p=pd.read_csv(P/'corridor_comparison.csv',dtype={'train_id':str});s=pd.read_csv(P/'segment_comparison.csv',dtype={'train_id':str})
p=p[p.date.between('2024-11-01','2024-11-06')].copy();s=s.merge(p[keys],on=keys);s['split']=np.where(s.date<='2024-11-03','fit','holdout');p['split']=np.where(p.date<='2024-11-03','fit','holdout')
s['section']=s.apply(lambda r:'–'.join(sorted([r.from_station,r.to_station],key=NAMES.index)),axis=1)
ws=s[s.section=='왕십리–청량리'].copy();eb=s[s.section=='응봉–왕십리'].copy();assert len(ws)==len(p)==len(eb)==446
@lru_cache(None)
def times(service,direction,stops,cap,extent):
 t=m.Train('solo',service,direction,stops_override=tuple(codes[x] for x in stops.split('|')),allowance_scenario='distance4')
 q=sim.old.Request(t,m.candidate_routes(service,direction,t)[0],0)
 r=sim.run([q],sim.Config(yongsan_target_kmh=30,yongsan_target_extent_m=800,ws_cr_target_kmh=cap,ws_cr_extent_m=extent),record=True)
 assert r.status=='ok' and not r.violations,(service,direction,stops,cap,extent,r.status)
 st=r.states[0];d={}
 for e in r.events:
  if e['event']=='FRONT_ENTER' and m.R[e['resource']].kind=='track':
   name=m.STATIONS[m.R[e['resource']].station][0];d[name]=[e['time_s'],e['time_s']]
 for v in st.stop_records.values():d[m.STATIONS[v['station']][0]]=[v['arrival_s'],v['departure_s']]
 d[NAMES[0 if direction=='DN' else -1]][1]=st.departure;d[NAMES[-1 if direction=='DN' else 0]][0]=st.arrived
 return d

def prediction(df,cap,extent):
 def one(r):
  d=times(r.service,r.direction,r.stops,cap,extent)
  return d[r.to_station][0]-d[r.from_station][1]
 return df.apply(one,axis=1)

def main():
 fit=ws[ws.split=='fit'];grid=[]
 for extent in (600.,1200.):
  for cap in (None,30,40,45,50,55,60,70,80):
   pred=prediction(fit,cap,extent);e=fit.observed_s-pred;loss=np.maximum(.1*e,-.9*e)
   grid.append(dict(extent_each_end_m=extent,cap_kmh=cap or 0,loss=loss.groupby([fit.service,fit.direction]).mean().mean(),mae=e.abs().mean(),prediction_mean=pred.mean()))
  print('grid',extent,flush=True)
 g=pd.DataFrame(grid);g.to_csv(P/'ws_grid.csv',index=False)
 chosen=g.sort_values(['loss','cap_kmh'],ascending=[True,False]).groupby('extent_each_end_m').first().reset_index()
 scenarios={'v411':(None,600.),**{f'ends{int(r.extent_each_end_m)}':(float(r.cap_kmh) or None,float(r.extent_each_end_m)) for r in chosen.itertuples()}}
 rows=[]
 for name,(cap,extent) in scenarios.items():
  for section,df in [('왕십리–청량리',ws),('응봉–왕십리',eb),('용산–청량리',p)]:
   d=df[keys+['split','observed_s','planned_s','model_s']].copy();d['section']=section;d['scenario']=name;d['prediction_s']=prediction(df,cap,extent).values;d['error_s']=d.prediction_s-d.observed_s;rows.append(d)
  a=rows[-3].copy();b=rows[-2];cols=['observed_s','planned_s','model_s','prediction_s','error_s'];a=a.merge(b[keys+cols],on=keys,suffixes=('','_eb'))
  for c in cols:a[c]+=a.pop(c+'_eb')
  a['section']='응봉–청량리(정차 제외)';rows.append(a)
 allrows=pd.concat(rows,ignore_index=True);allrows.to_csv(P/'ws_predictions.csv',index=False,encoding='utf-8-sig')
 summary=allrows.assign(ae=lambda x:x.error_s.abs()).groupby(['scenario','split','section']).agg(n=('error_s','size'),actual=('observed_s','mean'),planned=('planned_s','mean'),p10=('observed_s',lambda x:x.quantile(.1)),prediction=('prediction_s','mean'),bias=('error_s','mean'),mae=('ae','mean')).reset_index();summary.to_csv(P/'ws_summary.csv',index=False,encoding='utf-8-sig')
 by=allrows.assign(ae=lambda x:x.error_s.abs()).groupby(['scenario','split','section','service','direction']).agg(n=('error_s','size'),actual=('observed_s','mean'),prediction=('prediction_s','mean'),mae=('ae','mean')).reset_index();by.to_csv(P/'ws_by_service.csv',index=False,encoding='utf-8-sig')
 print(scenarios);print(summary[summary.split=='holdout'].round(2).to_string(index=False));print(by[(by.split=='holdout')&(by.section=='왕십리–청량리')].round(2).to_string(index=False))
if __name__=='__main__':main()
