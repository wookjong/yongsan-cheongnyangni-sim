"""v4.23 diagnostic: observed ITX departures; fixed 2026-May metro proxy.
No optimizer, no actual destination input. Not a complete historical replay.
"""
import argparse, csv, collections, statistics as S, datetime as dt
from pathlib import Path
from dataclasses import replace
import driving_simulator as s
from experiments import input_data, yard_jobs
from fixed_inputs import profile,m
from xlsx_reader import sheet

def write(path,rows):
    if rows:
        with open(path,'w',newline='',encoding='utf-8-sig') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def qtile(v,p):
    a=sorted(v);k=(len(a)-1)*p;i=int(k);return a[i]+(a[min(i+1,len(a)-1)]-a[i])*(k-i)
def timestamp(v,date):
    origin=(dt.datetime.strptime(date,'%Y%m%d')-dt.datetime(1899,12,30)).days
    return round((float(v)-origin)*86400)
def run(xlsx,date,out,start_hour=6,end_hour=10):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    raw=list(sheet(xlsx,4));names={v[0]:k for k,v in m.STATIONS.items()};pools=collections.defaultdict(list);unique={};conflicts=set()
    for r in raw:
        if r['flag'] or not r['observed_s']:continue
        key=tuple(r[k] for k in ('run_ymd','trn_no','metric','from_station','to_station'))
        if key in unique and any(unique[key][k]!=r[k] for k in ('start_time','end_time','stop_pattern')):conflicts.add(key)
        unique[key]=r
    rows=[r for k,r in unique.items() if k not in conflicts]
    for r in rows:
        if '20260901'<=r['run_ymd']<='20261031' and r['metric']=='dwell' and r['from_station'] in ('옥수','왕십리'):
            pools[r['model_direction'],r['from_station']].append(float(r['observed_s']))
    stats=[dict(direction=d,station=st,n=len(v),p25=qtile(v,.25),p50=qtile(v,.5),p95=qtile(v,.95),mean=S.mean(v)) for (d,st),v in sorted(pools.items())]
    write(out/'dwell_fit.csv',stats)
    hold=collections.defaultdict(list)
    for r in rows:
        if r['run_ymd'].startswith('202611') and r['metric']=='dwell' and r['from_station'] in ('옥수','왕십리'):
            hold[r['model_direction'],r['from_station']].append(float(r['observed_s']))
    write(out/'dwell_november.csv',[dict(direction=d,station=st,n=len(v),p25=qtile(v,.25),p50=qtile(v,.5),p95=qtile(v,.95),mean=S.mean(v)) for (d,st),v in sorted(hold.items())])
    ends=[r for r in rows if r['metric']=='end_to_end' and r['run_ymd']==date]
    cfg=s.Config(**vars(profile('transfer_integrated_low',dt=2)))
    cfg=replace(cfg,timetable_mode='hold',driving_mode='refined',slack_fraction=1.,headway=m.HeadwayPolicy(fixed_s=180))
    metro,_,events,targets=input_data('2026',cfg)
    # 06:00–10:00 observed ITX, metro 05:00–11:00 for warmup and follow-through.
    lo,hi=start_hour*3600,end_hour*3600
    metro=[q for q in metro if lo-3600<=q.entry_s<hi+3600]
    mids={q.train.id for q in metro};targets={k:v for k,v in targets.items() if k[0] in mids}
    cfg=replace(cfg,departure_targets=targets,arrival_targets={k:v[0] for k,v in events.items() if k[0] in mids and v[0] is not None})
    itx=[];ref={};gates=dict(targets)
    for r in ends:
        dep=timestamp(r['start_time'],date);arr=timestamp(r['end_time'],date)
        if not lo<=dep<hi:continue
        tid='OBS_ITX_'+r['trn_no'];stops=tuple(names[n] for n in r['stop_pattern'].split('→'))
        t=m.Train(tid,'ITX',r['model_direction'],stops_override=stops,allowance_scenario='distance4')
        q=s.old.Request(t,m.candidate_routes('ITX',t.direction,t)[0],0);g=s.geometry(q,cfg)
        q=replace(q,entry_s=dep-g.stops.get(0,0));itx.append(q);gates[tid,stops[0]]=dep
        ref[tid]=dict(direction=t.direction,pattern=r['stop_pattern'],observed_dep=dep,observed_arr=arr,observed_run=arr-dep)
    if not itx:raise ValueError('no ITX observations in window')
    cfg=replace(cfg,departure_targets=gates)
    def result_row(st):
        tid=st.req.train.id;start=st.departure if 0 in st.stops else st.admitted
        return dict(train_id=tid,**ref[tid],requested_entry=st.req.entry_s,sim_admitted=st.admitted,sim_dep=start,sim_arr=st.arrived,sim_run=st.arrived-start,signal_hold=st.signal_hold_s,station_hold=st.station_hold_s,timetable_hold=st.timetable_hold_s)
    solo={};print('ITX',len(itx),'metro',len(metro),'fit',stats,flush=True)
    for q in itx:
        r=s.run([q],cfg,record=False);assert r.status=='ok';solo[q.train.id]=result_row(r.states[0])
    mixed=s.run(metro+itx,cfg,record=True);print('mixed',mixed.status,len(mixed.violations),flush=True)
    if mixed.status!='ok':raise RuntimeError(mixed.reason)
    paired=[]
    for st in mixed.states:
        if st.req.train.id not in ref:continue
        a=result_row(st);b=solo[a['train_id']];a.update(solo_dep=b['sim_dep'],solo_arr=b['sim_arr'],solo_run=b['sim_run'],mixed_minus_solo_arr=a['sim_arr']-b['sim_arr'],mixed_minus_solo_run=a['sim_run']-b['sim_run'],solo_error=b['sim_run']-a['observed_run'],mixed_error=a['sim_run']-a['observed_run'],arrival_error=a['sim_arr']-a['observed_arr']);paired.append(a)
    write(out/'paired.csv',paired)
    denied=[e for e in mixed.events if e['event']=='DENIED' and e['train_id'] in ref];write(out/'denied.csv',denied)
    # Group request blocking episodes: observed reason transitions, not additive delay.
    counts=collections.Counter((e['reason'],e['blocker'],e['blocked_resource']) for e in denied)
    write(out/'blockers.csv',[dict(reason=k[0],blocker=k[1],resource=k[2],transitions=v) for k,v in counts.most_common()])
    # Nonoverlapping reason intervals from consecutive log changes, until grant.
    # These are request wait intervals, not causal lost travel time.
    pending={};intervals=[]
    for e in mixed.events:
        if e['train_id'] not in ref or e['event'] not in ('DENIED','GRANT'):continue
        key=e['train_id'],e['group'];prev=pending.pop(key,None)
        if prev is not None:
            intervals.append(dict(**prev,end_s=e['time_s'],request_wait_s=e['time_s']-prev['time_s']))
        if e['event']=='DENIED':pending[key]=e
    assert not pending
    write(out/'request_wait_intervals.csv',intervals)
    summary=dict(date=date,window=f'{start_hour:02d}:00-{end_hour:02d}:00',itx_n=len(itx),metro_proxy_n=len(metro),completed=len(mixed.states),violations=len(mixed.violations),excluded_conflicting_keys=len(conflicts),solo_mae=S.mean(abs(x['solo_error']) for x in paired),mixed_mae=S.mean(abs(x['mixed_error']) for x in paired),arrival_mae=S.mean(abs(x['arrival_error']) for x in paired),mean_mixed_extra_arr=S.mean(x['mixed_minus_solo_arr'] for x in paired),max_mixed_extra_arr=max(x['mixed_minus_solo_arr'] for x in paired))
    write(out/'summary.csv',[summary]);print(summary,flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('xlsx');p.add_argument('--date',default='20261130');p.add_argument('--out',default='diagnostic_2026');p.add_argument('--start-hour',type=int,default=6);p.add_argument('--end-hour',type=int,default=10);a=p.parse_args();run(a.xlsx,a.date,a.out,a.start_hour,a.end_hour)
