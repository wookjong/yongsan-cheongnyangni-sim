"""Prescribed passing is an input, not a dispatch optimizer. Synthetic tests only."""
from pathlib import Path
from dataclasses import replace
import pandas as pd
import seobinggo_simulator as sim
from replay import req,read
from replay_des import requests
P=Path(__file__).parent
BASE=dict(yongsan_target_kmh=30,yongsan_target_extent_m=800,ws_cr_target_kmh=45,ws_cr_extent_m=600)
def main():
 rows=[];trains=[];events=[]
 def run(name,rs,cfg,out=None):
  solo={q.train.id:sim.run([q],replace(cfg,prescribed_passes=()),record=False).states[0] for q in rs}
  r=sim.run(rs,cfg,record=True);delays=[]
  for s in r.states:
   if not s.done:continue
   delta=s.completion-solo[s.req.train.id].completion;delays.append(delta)
   sb=next((v for v in s.stop_records.values() if v['station']=='SB'),{})
   trains.append(dict(case=name,train=s.req.train.id,service=s.req.train.service,direction=s.req.train.direction,completion_delay=delta,sb_arrival=sb.get('arrival_s'),sb_departure=sb.get('departure_s'),sb_hold=max(0,sb['departure_s']-sb['ready_s']) if sb and sb['departure_s'] is not None else None,station_hold=s.station_hold_s,signal_hold=s.signal_hold_s))
  order=[(e['train_id'],e['time_s']) for e in r.events if e['event']=='FRONT_ENTER' and e['resource']==out] if out else []
  rows.append(dict(case=name,status=r.status,n=len(rs),completed=len(delays),violations=len(r.violations),total_delay=sum(delays),max_delay=max(delays,default=0),outbound_order='|'.join(f'{i}:{t}' for i,t in order)))
  print(rows[-1],flush=True)
  for e in r.events:
   if out and (e['event']=='DENIED' or 'SB' in e.get('resource','') or e.get('resource')==out):events.append(dict(case=name,**e))
 for d in ('DN','UP'):
  out='SB>HN:B01' if d=='DN' else 'SB>IC:B01'
  for h in (120,180,240):
   for mode in ('main','loop','prescribed'):
    rs=[req('local','GJ',d,idx=0 if mode=='main' else 1),req('fast','KTX',d,entry=350)]
    cfg=sim.Config(**BASE,headway=sim.m.HeadwayPolicy(fixed_s=h),prescribed_passes=(('local','fast'),) if mode=='prescribed' else ())
    run(f'{d}_{h}_{mode}',rs,cfg,out)
 base=requests();pub={x['train_id']:float(x['published_origin_departure_s_since_midnight']) for x in read('mixed_input.csv')}
 for name,extra in [('v412',{}),('shared800',dict(sb_target_dn_kmh=70,sb_target_up_kmh=70,sb_extent_m=800)),('directional400',dict(sb_target_dn_kmh=70,sb_target_up_kmh=60,sb_extent_m=400))]:
  cfg=sim.Config(**BASE,**extra);rs=[replace(q,entry_s=pub[q.train.id]-sim.geometry(q,cfg).stops.get(0,0)) for q in base];run('mixed33_'+name,rs,cfg)
 for name,data in [('sb_traffic_summary.csv',rows),('sb_traffic_trains.csv',trains),('sb_traffic_events.csv',events)]:pd.DataFrame(data).to_csv(P/name,index=False,encoding='utf-8-sig')
if __name__=='__main__':main()
