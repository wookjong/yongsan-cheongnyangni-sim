"""Integrated traffic checks; observed-date replay is only ITX/KTX partial traffic."""
from dataclasses import replace
from functools import lru_cache
import statistics as stats
import pandas as pd
import integrated_simulator as s
from integrated_profiles import profile
from replay import req,read,write
from replay_des import requests
m=s.m
NAMES={v[0]:k for k,v in m.STATIONS.items()}

def traffic(label,rs,cfg,obs=None):
    solo={q.train.id:s.run([q],cfg,record=False).states[0] for q in rs}
    r=s.run(rs,cfg,record=True);rows=[];stops=[]
    for st in r.states:
        if not st.done:continue
        tid=st.req.train.id;ss=solo[tid];isstop=0 in st.stops
        start=st.departure if isstop else st.admitted
        basestart=ss.departure if isstop else ss.admitted
        row=dict(scenario=label,train_id=tid,service=st.req.train.service,direction=st.req.train.direction,completion_delay_s=st.completion-ss.completion,run_s=st.arrived-start,solo_run_s=ss.arrived-basestart,station_hold_s=st.station_hold_s,signal_hold_s=st.signal_hold_s,empirical_ready_extra_s=sum(v['empirical_ready_extra_s'] for v in st.stop_details.values()),arrival_s=st.arrived,departure_or_pass_s=start)
        if obs is not None:
            a=obs[tid];row.update(observed_s=a['observed_s'],planned_s=a['planned_s'],observed_arrival_s=a['actual_end_s'],duration_error_s=row['run_s']-a['observed_s'],solo_error_s=row['solo_run_s']-a['observed_s'],arrival_error_s=st.arrived-a['actual_end_s'])
        rows.append(row)
        for i,v in st.stop_records.items():
            dep=v['departure_s'] if v['departure_s'] is not None else st.completion
            stops.append(dict(scenario=label,train_id=tid,service=st.req.train.service,station=v['station'],planned_s=v['planned_s'],procedure_s=v['procedure_s'],empirical_extra_s=v['empirical_ready_extra_s'],ready_s=v['required_s'],traffic_hold_s=max(0,dep-v['ready_s']),terminal_proxy=v['departure_s'] is None))
    summary=dict(scenario=label,status=r.status,n=len(rs),completed=len(rows),violations=len(r.violations),total_delay=sum(x['completion_delay_s'] for x in rows),max_delay=max((x['completion_delay_s'] for x in rows),default=0),station_hold_s=sum(x['station_hold_s'] for x in rows),signal_hold_s=sum(x['signal_hold_s'] for x in rows),mean_run_s=stats.mean(x['run_s'] for x in rows) if rows else None,empirical_ready_extra_s=sum(x['empirical_ready_extra_s'] for x in rows))
    if obs is not None:
        summary.update(mae_s=stats.mean(abs(x['duration_error_s']) for x in rows),solo_mae_s=stats.mean(abs(x['solo_error_s']) for x in rows),arrival_mae_s=stats.mean(abs(x['arrival_error_s']) for x in rows))
    print(summary,flush=True);return summary,rows,stops

def main():
    import sys
    only_date=sys.argv[1] if len(sys.argv)>1 else None
    sums=[];tr=[];stops=[]
    pub={x['train_id']:float(x['published_origin_departure_s_since_midnight']) for x in read('mixed_input.csv')}
    for name in (() if only_date else ('reference','transfer_integrated_low','transfer_integrated_typical')):
        cfg=profile(name);rs=[replace(q,entry_s=pub[q.train.id]-s.geometry(q,cfg).stops.get(0,0)) for q in requests()]
        a,b,c=traffic('33_'+name,rs,cfg);sums.append(a);tr+=b;stops+=c
        rs=[req(f'{k}_{d}',k,d,entry=i*260+(100 if d=='UP' else 0)) for d in ('DN','UP') for i,k in enumerate(('GJ','GJX','ITX','KTX','BD','FRT'))]
        a,b,c=traffic('12_'+name,rs,cfg);sums.append(a);tr+=b;stops+=c
    write('integrated_mixed_summary.csv',sums);write('integrated_mixed_trains.csv',tr);write('integrated_stop_events.csv',stops)
    # Use actual same-day train set, not actual start as input. Planned entry aligned to planned origin departure/pass.
    p=pd.read_csv('corridor_comparison.csv',dtype={'train_id':str});ev=pd.read_csv('actual_station_events.csv',dtype={'train_id':str});ev=ev.set_index(['date','train_id','station']);sums=[];tr=[]
    for date in ((only_date,) if only_date else ('2024-11-04','2024-11-05','2024-11-06')):
        d=p[p.date==date];origin=pd.Timestamp(date);obs={};base=[]
        for row in d.itertuples():
            station=row.from_station;v=ev.loc[(date,row.train_id,station)];assert isinstance(v,pd.Series)
            stops_codes=tuple(NAMES[x] for x in row.stops.split('|'));over={}
            for name in row.stops.split('|'):
                v2=ev.loc[(date,row.train_id,name)]
                if v2.planned_timestamp_count==2:
                    sec=(pd.Timestamp(v2.planned_last)-pd.Timestamp(v2.planned_first)).total_seconds();over[NAMES[name]]=sec
            t=m.Train(row.train_id,row.service,row.direction,stops_override=stops_codes,dwell_override_s=over,allowance_scenario='distance4');q=s.old.Request(t,m.candidate_routes(t.service,t.direction,t)[0],0)
            planned=(pd.Timestamp(v.planned_last if NAMES[station] in stops_codes else v.planned_first)-origin).total_seconds()
            base.append((q,planned));obs[t.id]=dict(observed_s=row.observed_s,planned_s=row.planned_s,actual_end_s=(pd.Timestamp(row.actual_end)-origin).total_seconds())
        for name in ('reference','integrated_low','integrated_typical'):
            cfg=profile(name);rs=[replace(q,entry_s=planned-s.geometry(q,cfg).stops.get(0,0)) for q,planned in base]
            a,b,_=traffic(date+'_'+name,rs,cfg,obs);sums.append(a);tr+=b
    suffix='_'+only_date if only_date else '';write('partial_actual_replay_summary'+suffix+'.csv',sums);write('partial_actual_replay_trains'+suffix+'.csv',tr)
if __name__=='__main__':main()
