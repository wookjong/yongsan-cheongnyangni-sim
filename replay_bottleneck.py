"""Mixed input is cross-period illustrative, not the 2024 historical traffic."""
import pandas as pd
from pathlib import Path
from replay_des import requests
from replay import read,req
import bottleneck_simulator as sim
from dataclasses import replace
P=Path(__file__).parent

def headways():
 s=pd.read_csv(P/'segment_comparison.csv',dtype={'train_id':str});p=pd.read_csv(P/'corridor_comparison.csv',dtype={'train_id':str});keys=['date','train_id','service','direction','stops'];s=s.merge(p[keys],on=keys)
 s=s[((s.from_station=='왕십리')&(s.to_station=='청량리'))|((s.from_station=='청량리')&(s.to_station=='왕십리'))].copy()
 s['actual_start']=pd.to_datetime(s.actual_start);s=s.sort_values(['direction','actual_start']);s['prev_train']=s.groupby('direction').train_id.shift();s['gap_s']=s.groupby('direction').actual_start.diff().dt.total_seconds();s['gap_bin']=pd.cut(s.gap_s,[-1,300,600,1200,3600],labels=['0–300','301–600','601–1200','1201–3600']);s['excess_s']=s.observed_s-s.planned_s
 s.to_csv(P/'partial_headway_records.csv',index=False,encoding='utf-8-sig');z=s.dropna(subset=['gap_bin']).groupby(['gap_bin'],observed=True).agg(n=('observed_s','size'),actual_mean=('observed_s','mean'),plan_mean=('planned_s','mean'),excess_mean=('excess_s','mean'),median=('observed_s','median')).reset_index();z.to_csv(P/'partial_headway_summary.csv',index=False,encoding='utf-8-sig');print(z.round(2).to_string(index=False));print('gaps',s.gap_s.describe(),flush=True)

def main():
 headways();rows=[];trace=[];trains=[]
 base=requests();pub={x['train_id']:float(x['published_origin_departure_s_since_midnight']) for x in read('mixed_input.csv')}
 for name,cap,extent in [('v411',None,600),('ends600',45,600),('ends1200',55,1200)]:
  cfg=sim.Config(yongsan_target_kmh=30,yongsan_target_extent_m=800,ws_cr_target_kmh=cap,ws_cr_extent_m=extent)
  qs=[replace(q,entry_s=pub[q.train.id]-sim.geometry(q,cfg).stops.get(0,0)) for q in base]
  # GJ and BD approach simultaneously in an explicitly artificial merge experiment.
  gj=req('GJ','GJ');solo_gj=sim.run([gj],cfg,record=True);ws=next(e['time_s'] for e in solo_gj.events if e['event']=='FRONT_ENTER' and e['resource']=='WS>CR:B01')
  for ds,rs in [('mixed33',qs),('synthetic_merge',[gj,req('BD','BD',entry=ws-42),req('KTX','KTX',entry=250)])]:
   solo={q.train.id:sim.run([q],cfg,record=True).states[0] for q in rs};mix=sim.run(rs,cfg,record=True)
   delays=[s.completion-solo[s.req.train.id].completion for s in mix.states if s.done and solo[s.req.train.id].done]
   rows.append(dict(scenario=name,dataset=ds,status=mix.status,requested=len(rs),completed=len(delays),violations=len(mix.violations),total_delay_s=sum(delays),max_delay_s=max(delays,default=0)))
   print(rows[-1],flush=True)
   for st in mix.states:
    if st.done:trains.append(dict(scenario=name,dataset=ds,train_id=st.req.train.id,service=st.req.train.service,completion_delay_s=st.completion-solo[st.req.train.id].completion,station_hold_s=st.station_hold_s,signal_hold_s=st.signal_hold_s))
   for e in mix.events:
    if e['event']=='DENIED':
     st=next(s for s in mix.states if s.req.train.id==e['train_id']);group=st.groups[e['group']];resources=[st.spans[i].rid for i in group];
     if any('WS>CR' in r or 'CR>WS' in r or r.startswith(('J_WS','J_CR','L_WS')) for r in resources):trace.append(dict(scenario=name,dataset=ds,**e,requested_resources='|'.join(resources)))
 for name,data in [('ws_mixed_summary.csv',rows),('ws_mixed_trains.csv',trains),('ws_denial_events.csv',trace)]:pd.DataFrame(data).to_csv(P/name,index=False,encoding='utf-8-sig')
if __name__=='__main__':main()
