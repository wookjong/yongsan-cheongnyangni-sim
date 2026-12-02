"""Controlled v4.21 experiments. No actual observations used in planned scenarios."""
import csv,sys,datetime as dt,hashlib,random,json,statistics as S
from pathlib import Path
from dataclasses import replace
from fixed_inputs import metro,intercity,read,P,m,profile
import driving_simulator as s
from coupling import collapse
import pandas as pd

def sec(hm):
 h,mi=map(int,hm.split(':'));return 3600*h+60*mi

def add_bd(rs,refs,events,targets,cfg):
 for d,times in [('DN','07:32 09:31 10:26 11:39 12:20 14:22 15:36 16:43 18:51'),('UP','07:48 09:47 10:43 11:53 12:37 14:36 15:50 16:56 19:04')]:
  for i,v in enumerate(times.split()):
   tid=f'BD24_{d}_{i+1}';a,b=('WS','CR') if d=='DN' else ('CR','WS');t=sec(v);train=m.Train(tid,'BD',d,stops_override=(a,b),dwell_override_s={a:120 if d=='DN' else 30,b:30},allowance_scenario='distance4');q=s.old.Request(train,m.candidate_routes('BD',d,train)[0],0);g=s.geometry(q,cfg);rs.append(replace(q,entry_s=t-g.stops.get(0,0)));refs[tid]=dict(planned_run=300.,planned_dep=t,planned_arr=t+300,actual_run=None,actual_arr=None,source='2024-June-candidate');events[tid,a]=(t-g.stops.get(0,0),t);events[tid,b]=(t+300,t+330);targets[tid,a]=t

def add_unknown(rs,refs,events,targets,date,cfg,svc):
 rows=[r for r in read(P/'unclassified_corridor_records.csv') if r['date']==date and r['train_id']=='4317'];
 if not rows:return
 origin=dt.datetime.fromisoformat(date);names={v[0]:k for k,v in m.STATIONS.items()};times={}
 for r in rows:times.setdefault(names[r['한글역명']],[]).append((dt.datetime.strptime(r['계획일시'],'%Y-%m-%d %H:%M')-origin).total_seconds())
 tid='4317_proxy';t=m.Train(tid,svc,'DN',stops_override=('CR',),dwell_override_s={'CR':120},allowance_scenario='distance4');q=s.old.Request(t,m.candidate_routes(svc,'DN',t)[0],min(times['YS']));rs.append(q);refs[tid]=dict(planned_run=min(times['CR'])-min(times['YS']),planned_dep=min(times['YS']),planned_arr=min(times['CR']),actual_run=None,actual_arr=None,source='unclassified-vehicle-proxy')
 for k,v in times.items():events[tid,k]=(min(v),max(v))

def yard_jobs(kind):
 jobs=[]
 for r in read(P/'2026_raw_selected.csv'):
  if (r['C'],r['G'],r['H'])!=('수인분당선','평일','왕십리'):continue
  if r['E']=='왕십리' and r['D']!='왕십리':d='IN';t=round(float(r['I'])*86400);platform='WS-BD-3';start=t;duration=25
  elif r['D']=='왕십리' and r['E']!='왕십리':d='OUT';t=round(float(r['J'])*86400);platform='WS-BD-4';start=t-25;duration=25
  else:continue
  # same throat conflicts for both hypothetical repeat tracks; alternating is not a consist assignment.
  resources=(f'J_WS:TB{1+len(jobs)%2}_{d}',)
  if kind=='yard_platform':resources+=(platform,);duration+=30;start=t if d=='IN' else t-duration
  jobs.append((f"YARD_{r['A']}_{d}",start,duration,resources))
 return tuple(jobs)

def input_data(dataset,cfg):
 era='2026-05-31' if dataset=='2026' else '2024-05-candidate';rs,refs=metro(era,'평일',cfg,True);targets={};events={}
 for r in read(P/'station_events.csv'):
  if (r['era'],r['day'])!=(era,'평일'):continue
  key=r['train_id'],r['station'];a=float(r['arrival_s']) if r['arrival_s'] else None;d=float(r['departure_s']) if r['departure_s'] else None;events[key]=(a,d)
  if r['event_type']=='stop' and d is not None:targets[key]=d
 if dataset!='2026':
  date=dataset;ic,ir=intercity(date,cfg);rs+=ic;refs.update(ir);names={v[0]:k for k,v in m.STATIONS.items()};origin=dt.datetime.fromisoformat(date)
  def ts(v):return (dt.datetime.fromisoformat(v)-origin).total_seconds()
  for r in read(P/'actual_station_events.csv'):
   if r['date']!=date or r['train_id'] not in ir:continue
   key=r['train_id'],names[r['station']];a,d=ts(r['planned_first']),ts(r['planned_last']);events[key]=(a,d)
   if int(r['planned_timestamp_count'])==2:targets[key]=d
  for q in ic:
   sta=m.R[q.route[0]].station
   if sta in m.effective(q.train).stops:targets[q.train.id,sta]=ir[q.train.id]['planned_dep']
 return rs,refs,events,targets

def hash_inputs(rs):return hashlib.sha256(repr([(q.train.id,q.train.service,q.train.direction,q.entry_s,q.route,q.train.stops_override,sorted(q.train.dwell_override_s.items())) for q in rs]).encode()).hexdigest()

def run(dataset,scenario):
 cfg=s.Config(**vars(profile('transfer_integrated_low',dt=2)));rs,refs,events,targets=input_data(dataset,cfg);basehash=hash_inputs(rs)
 if 'bd' in scenario and dataset!='2026':add_bd(rs,refs,events,targets,cfg)
 if 'unknown' in scenario:add_unknown(rs,refs,events,targets,dataset,cfg,'FRT' if 'frt' in scenario else 'KTX')
 cfg=replace(cfg,timetable_mode='hold',departure_targets=targets,arrival_targets={k:v[0] for k,v in events.items() if v[0] is not None},driving_mode='refined',slack_fraction=1.,headway=m.HeadwayPolicy(fixed_s=180))
 rs,aliases=collapse(rs,refs,events);cfg=replace(cfg,coupled_train_ids=tuple(aliases))
 if 'noallow' in scenario:rs=[replace(q,train=replace(q.train,allowance_scenario='none')) for q in rs]
 if 'nocaps' in scenario:cfg=replace(cfg,line_targets=(),yongsan_target_kmh=None,ws_cr_target_kmh=None,sb_target_dn_kmh=None,sb_target_up_kmh=None,eb_targets=())
 if 'h120' in scenario:cfg=replace(cfg,headway=m.HeadwayPolicy(fixed_s=120))
 if 'section' in scenario:cfg=replace(cfg,headway_scope='section_entry')
 if 'g2' in scenario:cfg=replace(cfg,group_blocks=2)
 if 'dt1' in scenario:cfg=replace(cfg,dt=1)
 if 'dt05' in scenario:cfg=replace(cfg,dt=.5)
 if 'yard' in scenario:cfg=replace(cfg,yard_jobs=yard_jobs('yard_platform' if 'platform' in scenario else 'yard'))
 if 'link' in scenario:
  if dataset=='2026':links=tuple((r['inbound'],r['outbound_candidate'],180.) for r in read(P/'bd_turnback_candidates.csv') if r['day']=='평일')
  else:links=tuple((f'BD24_DN_{i}',f'BD24_UP_{i}',180.) for i in range(1,10))
  cfg=replace(cfg,vehicle_links=links)
 if 'observed' in scenario:
  adjusted=[];gates=dict(targets)
  for q in rs:
   r=refs[q.train.id]
   if r['actual_run'] is None:adjusted.append(q);continue
   obs=r['actual_arr']-r['actual_run'];g=s.geometry(q,cfg);sta=m.R[q.route[0]].station
   if 0 in g.stops:gates[q.train.id,sta]=obs
   adjusted.append(replace(q,entry_s=obs-g.stops.get(0,0)))
  rs=adjusted;cfg=replace(cfg,departure_targets=gates)
 # empirically resampled entry delay from Nov 1–3, not test dates, nonnegative.
 if 'seed' in scenario:
  seed=int(scenario.split('seed')[-1]);rng=random.Random(seed);pool={};fit_events={(r['date'],r['train_id'],r['station']):r for r in read(P/'actual_station_events.csv')}
  for r in read(P/'corridor_comparison.csv'):
   if r['date'] not in ('2024-11-01','2024-11-02','2024-11-03'):continue
   e=fit_events[r['date'],r['train_id'],r['from_station']];p=e['planned_last'] if r['from_station'] in r['stops'].split('|') else e['planned_first'];delta=(dt.datetime.fromisoformat(r['actual_start'])-dt.datetime.fromisoformat(p)).total_seconds()
   pool.setdefault(r['service'],[]).append(max(0.,delta))
  rs=[replace(q,entry_s=q.entry_s+rng.choice(pool[m.effective(q.train).line])) if refs[q.train.id]['actual_run'] is not None else q for q in rs]
 print('start',dataset,scenario,len(rs),len(cfg.yard_jobs),flush=True);res=s.run(rs,cfg,record=False);rows=[]
 for st in res.states:
  tid=st.req.train.id;r=refs[tid];start=st.departure if 0 in st.stops else st.admitted
  rows.append(dict(train_id=tid,line=m.effective(st.req.train).line,direction=st.req.train.direction,completed=st.done,**r,sim_dep=start,sim_arr=st.arrived,sim_run=st.arrived-start if st.done else None,station_hold_s=st.station_hold_s,signal_hold_s=st.signal_hold_s,timetable_hold_s=st.timetable_hold_s))
 df=pd.DataFrame(rows);out=P/'experiments';out.mkdir(exist_ok=True);tag=f'{dataset}__{scenario}';df.to_csv(out/f'{tag}_trains.csv',index=False);pd.DataFrame(res.yard_records).to_csv(out/f'{tag}_yard.csv',index=False) if res.yard_records else None
 actual=df[df.actual_run.notna()];err=actual.sim_run-actual.actual_run;arr=actual.sim_arr-actual.actual_arr;delay=actual.sim_arr-actual.planned_arr;plan=df.sim_run-df.planned_run
 summary=dict(dataset=dataset,scenario=scenario,input_hash=basehash,n=len(df),completed=int(df.completed.sum()),status=res.status,violations=len(res.violations),n_actual=len(actual),plan_mae=plan.abs().mean(),actual_mae=err.abs().mean(),bias=err.mean(),arr_mae=arr.abs().mean(),p95_delay=delay.quantile(.95),station_hold=df.station_hold_s.sum(),signal_hold=df.signal_hold_s.sum(),yard_n=len(res.yard_records),yard_wait=sum(r['wait_s'] for r in res.yard_records))
 pd.DataFrame([summary]).to_csv(out/f'{tag}_summary.csv',index=False);print(summary,flush=True)
if __name__=='__main__':run(*sys.argv[1:])
