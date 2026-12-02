"""Reproduce mixed timetable experiments and synthetic mechanism tests. Stdlib only."""
import csv,json,statistics as st
from dataclasses import asdict
from pathlib import Path
import traffic_simulator as s
import yongsan_cheongnyangni_model_v4_6 as m
P=Path(__file__).parent

def read(name):return list(csv.DictReader((P/name).open(encoding='utf-8-sig')))
def write(name,rows):
    if not rows:return
    with (P/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def req(id,k,d='DN',entry=0,idx=0,signals=False):
    t=m.Train(id,k,d,allowance_scenario='distance4');r=m.candidate_routes(k,d,t)[idx]
    # Explicit synthetic signal positions only; never applied to mixed timetable data.
    sig=tuple(x for x,y in zip(r,r[1:]) if m.R[x].kind==m.R[y].kind=='block') if signals else ()
    return s.Request(t,r,entry,sig)

def main():
    requests=[]
    for x in read('mixed_input.csv'):
        t=m.Train(x['train_id'],x['service'],x['direction'],stops_override=tuple(x['stops'].split('|')),allowance_scenario='distance4')
        requests.append(s.Request(t,x['route'].split('|'),float(x['model_entry_s'])))
    requests.sort(key=lambda x:(x.entry_s,x.train.id))
    ref={x['train_id']:x for x in read('comparison.csv') if x['service']=='ITX'}
    summary=[]; trains=[]; waits=[]; trace=[]; matches=[]; examples=[]; viz={}
    configs=[('global_station180',s.simulate,s.Policy()),('local_station180',s.simulate_local,s.Policy()),('local_speed180',s.simulate_local,s.Policy(mode='speed'))]
    for label,fn,pol in configs:
        print(label,flush=True)
        try:rs=fn(requests,pol)
        except s.Infeasible as e:
            summary.append(dict(scenario=label,status='infeasible',trains=0,raw_violations='',final_violations='',entry_hold_s='',station_signal_hold_s='',motion_delay_s='',total_completion_delay_s='',max_delay_s='',delayed_trains='',matched_itx_mae_s='',nominal_itx_mae_s='',note=str(e)));continue
        errors=s.final_validate([r.plan for r in rs],pol);raw=m.validate_schedule([m.Plan(r.train,r.route,r.entry_s) for r in requests],headway_policy=pol.headway)
        localmatches=[];nomerrors=[];v=[]
        for r in rs:
            p=r.plan;q=r.request;ev=m.plan_events(p);base=m.plan_events(m.Plan(q.train,q.route,q.entry_s));tid=q.train.id
            row=dict(scenario=label,train_id=tid,service=p.train.service,direction=p.train.direction,requested_entry_s=q.entry_s,actual_entry_s=p.entry_s,nominal_origin_departure_s=base[0][2],sim_origin_departure_s=ev[0][2],nominal_arrival_s=base[-1][1],sim_arrival_s=ev[-1][1],entry_hold_s=r.entry_delay,station_hold_s=sum(w for k,w in p.waits_s.items() if m.R[k].kind=='track'),signal_hold_s=sum(w for k,w in p.waits_s.items() if m.R[k].kind=='block'),motion_delay_s=r.motion_delay,completion_delay_s=r.completion_delay,origin_hold_s=p.waits_s.get(p.route[0],0),speed_caps=json.dumps(p.train.traffic_caps_kmh),signal_stops='|'.join(p.train.signal_stop_after));trains.append(row)
            for rid,a,b in ev:
                w=p.waits_s.get(rid,0)
                if w:
                    causes=[t for t in r.trace if t.get('hold_resource')==rid]
                    waits.append(dict(scenario=label,train_id=tid,resource=rid,start_s=b-w,end_s=b,wait_s=w,trigger_reasons='|'.join(sorted({t['reason'] for t in causes})),trigger_blockers='|'.join(sorted({t.get('blocker','') for t in causes}))))
            if r.entry_delay>1e-7:waits.append(dict(scenario=label,train_id=tid,resource='OUTSIDE',start_s=q.entry_s,end_s=p.entry_s,wait_s=r.entry_delay,trigger_reasons='|'.join(sorted({t['reason'] for t in r.trace if t.get('hold_resource')=='OUTSIDE'})),trigger_blockers='|'.join(sorted({t.get('blocker','') for t in r.trace if t.get('hold_resource')=='OUTSIDE'}))))
            trace.extend(dict(scenario=label,train_id=tid,revision=t) for t in r.trace)
            if tid in ref:
                rr=ref[tid]; obs=float(rr['reference_s']); nominal=base[-1][1]-base[0][2]; sim=ev[-1][1]-ev[0][2]; arrival_from_planned=ev[-1][1]-base[0][2];localmatches.append(abs(sim-obs));nomerrors.append(abs(nominal-obs));matches.append(dict(scenario=label,train_id=tid,reference_s=obs,nominal_departure_to_arrival_s=nominal,sim_departure_to_arrival_s=sim,sim_planned_departure_to_arrival_s=arrival_from_planned,departure_delay_s=ev[0][2]-base[0][2],error_s=sim-obs,quality='cross-period published timetable, not observed'))
            points=[]; pos=m.STATIONS[m.R[p.route[0]].station][1];sign=1 if p.train.direction=='DN' else -1
            for rid,a,b in ev:
                points.append([a,pos]);pos+=sign*m.R[rid].length_km if m.R[rid].kind=='block' else 0;points.append([b,pos])
            v.append(dict(id=tid,service=p.train.service,direction=p.train.direction,points=points,delay=r.completion_delay,holds=[dict(resource=k,seconds=w) for k,w in p.waits_s.items()]))
        viz[label]=v
        summary.append(dict(scenario=label,status='ok',trains=len(rs),raw_violations=len(raw),final_violations=len(errors),entry_hold_s=sum(r.entry_delay for r in rs),station_signal_hold_s=sum(r.holding for r in rs),motion_delay_s=sum(r.motion_delay for r in rs),total_completion_delay_s=sum(r.completion_delay for r in rs),max_delay_s=max(r.completion_delay for r in rs),delayed_trains=sum(r.completion_delay>1e-6 for r in rs),matched_itx_mae_s=st.mean(localmatches),nominal_itx_mae_s=st.mean(nomerrors),note='published inputs across periods; not actual operations'))
    for mode in ('station','speed','signal','hybrid'):
        pol=s.Policy(mode=mode);rs=s.simulate_local([req('local','GJ'),req('fast','ITX',entry=200,signals=True)],pol)
        for r in rs:examples.append(dict(case='follow_'+mode,train_id=r.request.train.id,entry_delay_s=r.entry_delay,hold_s=r.holding,motion_delay_s=r.motion_delay,total_s=r.completion_delay,holds=json.dumps(r.plan.waits_s),caps=json.dumps(r.plan.train.traffic_caps_kmh),signal_stops='|'.join(r.plan.train.signal_stop_after),violations=len(s.final_validate([x.plan for x in rs],pol))))
    for h in (120,180,240):
        pol=s.Policy(headway=m.HeadwayPolicy(fixed_s=h));rs=s.prescribed_overtake(req('local','GJ',idx=1),req('fast','KTX',entry=350),pol)
        for r in rs:examples.append(dict(case='pass_'+str(h),train_id=r.request.train.id,entry_delay_s=r.entry_delay,hold_s=r.holding,motion_delay_s=r.motion_delay,total_s=r.completion_delay,holds=json.dumps(r.plan.waits_s),caps=json.dumps(r.plan.train.traffic_caps_kmh),signal_stops='|'.join(r.plan.train.signal_stop_after),violations=len(s.final_validate([x.plan for x in rs],pol))))
    for name,rows in [('simulation_summary.csv',summary),('simulation_trains.csv',trains),('waiting_events.csv',waits),('matched_itx_comparison.csv',matches),('mechanism_tests.csv',examples)]:write(name,rows)
    (P/'revision_log.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2));(P/'trajectory_data.json').write_text(json.dumps(viz,ensure_ascii=False,separators=(',',':')))
    print(*summary,sep='\n')
if __name__=='__main__':main()
