"""Fixed timetable comparison. Actual records used only for scoring."""
import csv,sys,statistics as S,hashlib,datetime as dt
from dataclasses import replace
from fixed_inputs import metro,intercity,read,P,s,m,profile

def save(name,rows):
 if rows:
  with (P/name).open('w',encoding='utf-8-sig',newline='') as f:
   w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def replay(dataset,mode):
 base=s.Config(**vars(profile('transfer_integrated_low',dt=2)))
 era='2026-05-31' if dataset=='2026' else '2024-05-candidate'
 rs,refs=metro(era,'평일',base,True);targets={};events={}
 for r in read(P/'station_events.csv'):
  if (r['era'],r['day'])!=(era,'평일'):continue
  key=r['train_id'],r['station'];a=float(r['arrival_s']) if r['arrival_s'] else None;d=float(r['departure_s']) if r['departure_s'] else None;events[key]=(a,d)
  if r['event_type']=='stop' and d is not None:targets[key]=d
 if dataset!='2026':
  date='2024-11-04' if dataset=='2024' else dataset;ic,ir=intercity(date,base);rs+=ic;refs.update(ir);names={v[0]:k for k,v in m.STATIONS.items()};origin=dt.datetime.fromisoformat(date)
  def ts(v):return (dt.datetime.fromisoformat(v)-origin).total_seconds()
  for r in read(P/'actual_station_events.csv'):
   if r['date']!=date or r['train_id'] not in ir:continue
   key=r['train_id'],names[r['station']];a,d=ts(r['planned_first']),ts(r['planned_last']);events[key]=(a,d)
   if int(r['planned_timestamp_count'])==2:targets[key]=d
  for q in ic:
   sta=m.R[q.route[0]].station
   if sta in m.effective(q.train).stops:targets[q.train.id,sta]=ir[q.train.id]['planned_dep']
 sig=hashlib.sha256(repr([(q.train.id,q.train.service,q.train.direction,q.entry_s,q.route,q.train.stops_override,sorted(q.train.dwell_override_s.items())) for q in rs]).encode()).hexdigest()
 cfg=replace(base,timetable_mode=mode,departure_targets=targets)
 print('start',dataset,mode,len(rs),sig[:12],flush=True);res=s.run(rs,cfg,record=False);rows=[];strows=[];sections=[]
 for st in res.states:
  tid=st.req.train.id;r=refs[tid];start=st.departure if 0 in st.stops else st.admitted;duration=st.arrived-start if st.done else None;line=m.effective(st.req.train).line
  rows.append(dict(dataset=dataset,mode=mode,train_id=tid,line=line,direction=st.req.train.direction,completed=st.done,**r,sim_dep=start,sim_arr=st.arrived,sim_run=duration,timetable_hold_s=st.timetable_hold_s,station_hold_s=st.station_hold_s,signal_hold_s=st.signal_hold_s))
  evs=[]
  for i,rec in sorted(st.stop_records.items()):
   sta=rec['station'];a,d=events.get((tid,sta),(None,None));dep=rec['departure_s'];ar=rec['arrival_s'];target=targets.get((tid,sta)) if i<len(st.spans)-1 else None
   strows.append(dict(dataset=dataset,mode=mode,train_id=tid,line=line,direction=st.req.train.direction,station=sta,plan_arr=a,plan_dep=d,sim_arr=ar,sim_dep=dep,plan_gate=target,early_departure_s=max(0,target-dep) if target is not None and dep is not None else None,timetable_hold_s=rec['timetable_hold_s'],effective_required_s=rec['effective_required_s']))
   evs.append((sta,a,d,ar,dep))
  for x,y in zip(evs,evs[1:]):
   if x[2] is None or y[1] is None or x[4] is None:continue
   pr=y[1]-x[2];sr=y[3]-x[4]
   if pr>0:sections.append(dict(dataset=dataset,mode=mode,train_id=tid,line=line,direction=st.req.train.direction,section=x[0]+'-'+y[0],plan_run=pr,sim_run=sr,error=sr-pr))
 def mean(v):return round(S.mean(v),3) if v else None
 sm=[]
 for k in ['ALL']+sorted(set(r['line'] for r in rows)):
  a=[r for r in rows if k=='ALL' or r['line']==k];b=[r for r in a if r['completed']];c=[r for r in b if r['actual_run'] is not None];ss=[r for r in strows if k=='ALL' or r['line']==k];dep=[r for r in ss if r['early_departure_s'] is not None];arr=[r for r in ss if r['plan_arr'] is not None]
  sm.append(dict(dataset=dataset,mode=mode,line=k,n=len(a),completed=len(b),status=res.status,violations=len(res.violations),input_hash=sig,plan_run_mae=mean([abs(r['sim_run']-r['planned_run']) for r in b]),plan_arr_mae=mean([abs(r['sim_arr']-r['planned_arr']) for r in b]),actual_run_mae=mean([abs(r['sim_run']-r['actual_run']) for r in c]),actual_arr_mae=mean([abs(r['sim_arr']-r['actual_arr']) for r in c]),plan_run_bias=mean([r['sim_run']-r['planned_run'] for r in b]),actual_run_bias=mean([r['sim_run']-r['actual_run'] for r in c]),stop_dep_mae=mean([abs(r['sim_dep']-r['plan_gate']) for r in dep]),stop_arr_mae=mean([abs(r['sim_arr']-r['plan_arr']) for r in arr]),early_departures=sum(r['early_departure_s']>1e-6 for r in dep),departure_count=len(dep),timetable_hold_s=sum(r['timetable_hold_s'] for r in b),station_hold_s=sum(r['station_hold_s'] for r in b),signal_hold_s=round(sum(r['signal_hold_s'] for r in b),3)))
 for name,data in [('summary',sm),('trains',rows),('stops',strows),('segments',sections)]:save(f'{dataset}_{mode}_{name}.csv',data)
 print(sm,flush=True)
if __name__=='__main__':replay(*sys.argv[1:])
