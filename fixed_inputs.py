"""Fixed input construction inherited from v4.15; historical timetable validity unverified."""
import sys,csv,json,statistics as S,collections,datetime as dt
from pathlib import Path
from dataclasses import replace
P=Path(__file__).parent
M=P
import timetable_simulator as s
from integrated_profiles import profile
m=s.m

def read(p):
 with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))

def metro(era,day,cfg,loop):
 out=[]; refs={}
 for r in read(P/'train_inputs.csv'):
  if (r['era'],r['day'])!=(era,day):continue
  tid=r['train_id'];dwell=json.loads(r['dwell_json']);t=m.Train(tid,r['service'],r['direction'],stops_override=tuple(r['stops'].split('|')),dwell_override_s=dwell,allowance_scenario='distance4')
  routes=m.candidate_routes(t.service,t.direction,t);route=routes[1] if loop and dwell.get('SB',0)>=120 and len(routes)>1 else routes[0]
  q=s.old.Request(t,route,0);g=s.geometry(q,cfg)
  planned=float(r['planned_origin_departure_s']);a=r['planned_origin_arrival_s'];entry=float(a) if a and float(a)<planned else planned-g.stops.get(0,0)
  out.append(replace(q,entry_s=entry));refs[tid]=dict(planned_run=float(r['planned_run_s']),planned_dep=planned,planned_arr=float(r['planned_destination_arrival_s']),actual_run=None,actual_arr=None,source=era)
 return out,refs

def intercity(date,cfg):
 p=read(M/'corridor_comparison.csv');ev={(r['date'],r['train_id'],r['station']):r for r in read(M/'actual_station_events.csv')};origin=dt.datetime.fromisoformat(date);names={v[0]:k for k,v in m.STATIONS.items()};rs=[];refs={}
 def ts(v):return (dt.datetime.fromisoformat(v)-origin).total_seconds()
 for r in p:
  if r['date']!=date:continue
  tid=r['train_id'];stops=tuple(names[x] for x in r['stops'].split('|'));dwell={}
  for name in r['stops'].split('|'):
   v=ev[date,tid,name]
   if int(v['planned_timestamp_count'])==2:dwell[names[name]]=ts(v['planned_last'])-ts(v['planned_first'])
  t=m.Train(tid,r['service'],r['direction'],stops_override=stops,dwell_override_s=dwell,allowance_scenario='distance4');q=s.old.Request(t,m.candidate_routes(t.service,t.direction,t)[0],0);v=ev[date,tid,r['from_station']];dep=ts(v['planned_last'] if names[r['from_station']] in stops else v['planned_first']);g=s.geometry(q,cfg);rs.append(replace(q,entry_s=dep-g.stops.get(0,0)));refs[tid]=dict(planned_run=float(r['planned_s']),planned_dep=dep,planned_arr=dep+float(r['planned_s']),actual_run=float(r['observed_s']),actual_arr=ts(r['actual_end']),source=date)
 return rs,refs
