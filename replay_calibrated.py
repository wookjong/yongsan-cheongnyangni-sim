from replay_des import requests
from replay import read,req
from calibrated_simulator import *
import csv

def main():
 rows=[]
 base=requests();pub={x['train_id']:float(x['published_origin_departure_s_since_midnight']) for x in read('mixed_input.csv')}
 for name,cap,extent in [('baseline',None,1900),('zone800',30,800),('zone1900',45,1900)]:
  cfg=Config(yongsan_target_kmh=cap,yongsan_target_extent_m=extent)
  qs=[replace(q,entry_s=pub[q.train.id]-geometry(q,cfg).stops.get(0,0)) for q in base]
  for dataset,rs in [('mixed33',qs),('synthetic_KTX_GJ',[req('local','GJ'),req('fast','KTX',entry=200)])]:
   solo={q.train.id:run([q],cfg,record=False).states[0] for q in rs};mix=run(rs,cfg,record=False)
   delays=[s.completion-solo[s.req.train.id].completion for s in mix.states if s.done and solo[s.req.train.id].done]
   rows.append(dict(scenario=name,dataset=dataset,requested=len(rs),completed=len(delays),status=mix.status,violations=len(mix.violations),delay_s=sum(delays),max_delay_s=max(delays,default=0)))
   print(rows[-1])
 with open('mixed_calibration_check.csv','w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
if __name__=='__main__':main()
