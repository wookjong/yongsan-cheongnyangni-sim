"""Same input, origin departure anchors; no optimization or random perturbations."""
from dynamics_simulator import *
from replay_des import requests
from replay import read,write
from dataclasses import replace
import statistics as st

def main():
    source=requests();published={x['train_id']:float(x['published_origin_departure_s_since_midnight']) for x in read('mixed_input.csv')};ref={x['train_id']:float(x['reference_s']) for x in read('comparison.csv') if x['service']=='ITX'}
    summary=[];records=[];trains=[]
    for mode in ("legacy","traction","traction_heavy","traction_line1"):
        cfg=Config(station_mode="procedural",dynamics_mode=mode);qs=[]
        for q in source:
            g=geometry(q,cfg);qs.append(replace(q,entry_s=published[q.train.id]-g.stops.get(0,0)))
        solo={q.train.id:run([q],cfg,record=False).states[0] for q in qs};mix=run(qs,cfg,record=False)
        errors=[];baseerrors=[];ds=[];hold=[];over=[];depart_errors=[]
        for s in mix.states:
            tid=s.req.train.id;b=solo[tid]
            if not s.done or not b.done:continue
            delay=s.completion-b.completion;ds.append(delay);dur=s.arrived-s.departure;bdur=b.arrived-b.departure
            depart_errors.append(s.departure-published[tid]);trains.append(dict(mode=mode,train_id=tid,service=s.req.train.service,direction=s.req.train.direction,scheduled_departure_s=published[tid],actual_departure_s=s.departure,actual_arrival_s=s.arrived,solo_duration_s=bdur,mixed_duration_s=dur,completion_delay_s=delay))
            if tid in ref:errors.append(abs(dur-ref[tid]));baseerrors.append(abs(bdur-ref[tid]))
            for z in s.stop_records.values():
                h=None if z['departure_s'] is None else z['departure_s']-z['ready_s'];hold.append(h or 0);over.append(z['process_overrun_s']);records.append(dict(mode=mode,train_id=tid,service=s.req.train.service,**z,additional_hold_s=h,actual_dwell_s=None if z['departure_s'] is None else z['departure_s']-z['arrival_s']))
        summary.append(dict(mode=mode,status=mix.status,completed=len(ds),violations=len(mix.violations),total_traffic_delay_s=sum(ds),max_traffic_delay_s=max(ds,default=0),total_process_overrun_s=sum(over),station_ready_to_depart_s=sum(hold),mean_origin_departure_delay_s=st.mean(depart_errors),itx_mae_s=st.mean(errors),solo_itx_mae_s=st.mean(baseerrors)))
        print(summary[-1],flush=True)
    write('dynamics_summary.csv',summary);write('dynamics_station_events.csv',records);write('dynamics_trains.csv',trains)
if __name__=='__main__':main()
