"""Empirical operating targets, not measured limits. Fit Nov 1–3, validate Nov 4–6."""
from pathlib import Path
from functools import lru_cache
import pandas as pd,numpy as np,json
import seobinggo_simulator as sim
m=sim.m;P=Path(__file__).parent
NAMES=[m.STATIONS[x][0] for x in m.ORDER];codes=dict(zip(NAMES,m.ORDER));keys=['date','train_id','service','direction','stops']
p=pd.read_csv(P/'corridor_comparison.csv',dtype={'train_id':str});s=pd.read_csv(P/'segment_comparison.csv',dtype={'train_id':str});p=p[p.date.between('2024-11-01','2024-11-06')].copy();s=s.merge(p[keys],on=keys,validate='many_to_one');s['split']=np.where(s.date<='2024-11-03','fit','holdout');p['split']=np.where(p.date<='2024-11-03','fit','holdout');s['section']=s.apply(lambda r:'–'.join(sorted([r.from_station,r.to_station],key=NAMES.index)),axis=1)
sections={name:s[s.section==name].copy() for name in ['이촌–서빙고','서빙고–한남','한남–옥수']};sections['용산–청량리']=p
assert all(len(v)==446 for v in sections.values())
@lru_cache(None)
def times(service,direction,stops,cap,extent):
 t=m.Train('solo',service,direction,stops_override=tuple(codes[x] for x in stops.split('|')),allowance_scenario='distance4');q=sim.old.Request(t,m.candidate_routes(service,direction,t)[0],0)
 cfg=sim.Config(yongsan_target_kmh=30,yongsan_target_extent_m=800,ws_cr_target_kmh=45,ws_cr_extent_m=600,sb_target_dn_kmh=cap,sb_target_up_kmh=cap,sb_extent_m=extent)
 r=sim.run([q],cfg,record=True);assert r.status=='ok' and not r.violations
 st=r.states[0];d={}
 for e in r.events:
  if e['event']=='FRONT_ENTER' and m.R[e['resource']].kind=='track':
   name=m.STATIONS[m.R[e['resource']].station][0];d[name]=[e['time_s'],e['time_s']]
 for v in st.stop_records.values():d[m.STATIONS[v['station']][0]]=[v['arrival_s'],v['departure_s']]
 d[NAMES[0 if direction=='DN' else -1]][1]=st.departure;d[NAMES[-1 if direction=='DN' else 0]][0]=st.arrived
 return d

def prediction(df,dn,up,extent):
 def one(r):
  d=times(r.service,r.direction,r.stops,dn if r.direction=='DN' else up,extent);return d[r.to_station][0]-d[r.from_station][1]
 return df.apply(one,axis=1)

def combined(a,b,label):
 cols=['observed_s','planned_s','prediction_s','error_s'];z=a.merge(b[keys+cols],on=keys,suffixes=('','_b'),validate='one_to_one')
 for c in cols:z[c]+=z.pop(c+'_b')
 z['section']=label;return z

def predictions(dn,up,extent,fit_only=False):
 out={}
 for sec,df in sections.items():
  if fit_only and sec not in ('이촌–서빙고','서빙고–한남'):continue
  if fit_only:df=df[df.split=='fit']
  z=df[keys+['split','observed_s','planned_s']].copy();z['section']=sec;z['prediction_s']=prediction(df,dn,up,extent).values;z['error_s']=z.prediction_s-z.observed_s;out[sec]=z
 out['이촌–한남']=combined(out['이촌–서빙고'],out['서빙고–한남'],'이촌–한남')
 if not fit_only:out['서빙고–옥수']=combined(out['서빙고–한남'],out['한남–옥수'],'서빙고–옥수')
 return pd.concat(out.values(),ignore_index=True)

def loss(d):return d.assign(q=np.maximum(-.1*d.error_s,.9*d.error_s)).groupby(['service','direction','section']).q.mean().mean()
def main():
 grid=[]
 for extent in (400,800,1900):
  for cap in (None,30,35,40,45,50,55,60,70):
   z=predictions(cap,cap,extent,True);f=z[z.section.isin(['서빙고–한남','이촌–한남'])]
   grid.append(dict(extent=extent,cap=cap or 0,loss=loss(f),dn_loss=loss(f[f.direction=='DN']),up_loss=loss(f[f.direction=='UP'])))
  print('grid',extent,flush=True)
 g=pd.DataFrame(grid);g.to_csv(P/'sb_grid.csv',index=False);g['tie']=g.cap.replace(0,999)
 pick=lambda df,col:df.sort_values([col,'tie','extent'],ascending=[True,False,True]).iloc[0]
 scenarios={'v412':(None,None,800)}
 for ext in (400,800,1900):
  a=pick(g[g.extent==ext],'loss');scenarios[f'shared{ext}']=(int(a.cap) or None,int(a.cap) or None,ext)
  a=pick(g[g.extent==ext],'dn_loss');b=pick(g[g.extent==ext],'up_loss');scenarios[f'directional{ext}']=(int(a.cap) or None,int(b.cap) or None,ext)
 print(scenarios,flush=True);(P/'sb_scenarios.json').write_text(json.dumps(scenarios,indent=2))
 allrows=pd.concat([predictions(*v).assign(scenario=k) for k,v in scenarios.items()],ignore_index=True);allrows.to_csv(P/'sb_predictions.csv',index=False,encoding='utf-8-sig')
 def summarize(group):return allrows.assign(ae=lambda x:x.error_s.abs()).groupby(group).agg(n=('error_s','size'),actual=('observed_s','mean'),plan=('planned_s','mean'),p10=('observed_s',lambda x:x.quantile(.1)),pred=('prediction_s','mean'),bias=('error_s','mean'),mae=('ae','mean')).reset_index()
 summary=summarize(['scenario','split','section']);summary.to_csv(P/'sb_summary.csv',index=False,encoding='utf-8-sig');by=summarize(['scenario','split','section','service','direction']);by.to_csv(P/'sb_by_service.csv',index=False,encoding='utf-8-sig');print(summary[summary.split=='holdout'].round(2).to_string(index=False))
if __name__=='__main__':main()
