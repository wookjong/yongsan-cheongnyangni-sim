"""Reproduce DES results and event log from fixed public timetable input; stdlib only."""
from pathlib import Path
import csv,json,statistics as st,time
from des_simulator import run,m,old
from replay import read,write,req
P=Path(__file__).parent

def requests():
    out=[]
    for x in read('mixed_input.csv'):
        t=m.Train(x['train_id'],x['service'],x['direction'],stops_override=tuple(x['stops'].split('|')),allowance_scenario='distance4')
        out.append(old.Request(t,x['route'].split('|'),float(x['model_entry_s'])))
    return out

def main():
    rs=requests();ref={x['train_id']:x for x in read('comparison.csv') if x['service']=='ITX'}
    summary=[];trains=[];events=[];matches=[];res=[];viz={};cases=[]
    def process(label,reqs,pol,dist=None,is_main=False):
        start=time.perf_counter();r=run(reqs,pol,disturbances=dist);elapsed=time.perf_counter()-start
        print(label,r.status,r.reason,len(r.plans),flush=True)
        raw=len(m.validate_schedule([m.Plan(q.train,q.route,q.entry_s) for q in reqs],headway_policy=pol.headway)); errors=old.final_validate(r.plans,pol) if r.status=='ok' else []
        for e in r.events:events.append(dict(scenario=label,**e))
        rows=[];v=[];mae=[];nom=[]
        for state in r.states:
            if not state.done:continue
            q,p=state.request,state.plan;ev=m.plan_events(p);base=m.plan_events(m.Plan(q.train,q.route,q.entry_s));tid=q.train.id
            dis=sum(v for (i,k),v in (dist or {}).items() if i==tid);entry=p.entry_s-q.entry_s;hold=sum(p.waits_s.values());arrival=ev[-1][1];dep=ev[0][2];delay=ev[-1][2]-base[-1][2]
            row=dict(scenario=label,train_id=tid,service=p.train.service,direction=p.train.direction,requested_entry_s=q.entry_s,actual_entry_s=p.entry_s,nominal_departure_s=base[0][2],departure_s=dep,nominal_arrival_s=base[-1][1],arrival_s=arrival,completion_s=ev[-1][2],entry_hold_s=entry,station_signal_hold_s=hold,disturbance_s=dis,traffic_hold_s=entry+hold-dis,completion_delay_s=delay,holds_json=json.dumps(p.waits_s),duration_s=arrival-dep)
            rows.append(row);trains.append(row)
            for o in state.booked:res.append(dict(scenario=label,train_id=tid,resource=o.resource,reserved_start_s=o.start,release_s=o.end))
            if is_main and tid in ref:
                actual=float(ref[tid]['reference_s']);model=arrival-dep;baseline=base[-1][1]-base[0][2];mae.append(abs(model-actual));nom.append(abs(baseline-actual));matches.append(dict(scenario=label,train_id=tid,reference_s=actual,nominal_s=baseline,simulated_s=model,error_s=model-actual,departure_delay_s=dep-base[0][2],quality='cross-period published timetable; not observed'))
            pts=[];pos=m.STATIONS[m.R[p.route[0]].station][1];sign=1 if p.train.direction=='DN' else -1
            for rid,a,b in ev:
                pts.append([a,pos]);pos+=sign*m.R[rid].length_km if m.R[rid].kind=='block' else 0;pts.append([b,pos])
            v.append(dict(id=tid,service=p.train.service,direction=p.train.direction,points=pts,delay=delay,holds=p.waits_s))
        d=dict(scenario=label,status=r.status,requested=len(reqs),completed=len(rows),raw_violations=raw,final_violations=len(errors) if r.status=='ok' else '',entry_hold_s=sum(x['entry_hold_s'] for x in rows),station_signal_hold_s=sum(x['station_signal_hold_s'] for x in rows),disturbance_s=sum(x['disturbance_s'] for x in rows),traffic_hold_s=sum(x['traffic_hold_s'] for x in rows),total_completion_delay_s=sum(x['completion_delay_s'] for x in rows),max_delay_s=max((x['completion_delay_s'] for x in rows),default=0),delayed_trains=sum(x['completion_delay_s']>1e-5 for x in rows),matched_itx_mae_s=st.mean(mae) if mae else '',nominal_itx_mae_s=st.mean(nom) if nom else '',denials=sum(e['event']=='DENIED' for e in r.events),grants=sum(e['event']=='GRANT' for e in r.events),event_count=len(r.events),elapsed_s=elapsed,note=r.reason)
        (summary if is_main else cases).append(d);viz[label]=v;return r
    for h in (120,180,240,'matrix'):
        pol=old.Policy(headway=m.HeadwayPolicy(mode='matrix') if h=='matrix' else m.HeadwayPolicy(fixed_s=h));process('des_'+str(h),rs,pol,is_main=True)
    a,b=req('A','GJ'),req('B','GJ',entry=180)
    process('disturbance_base',[a,b],old.Policy());process('disturbance_300s',[a,b],old.Policy(),{('A','OS-DN'):300})
    process('follow_ITX',[req('local','GJ'),req('fast','ITX',entry=200)],old.Policy())
    process('merge',[req('local','GJ'),req('bd','BD',entry=300)],old.Policy())
    for name,rows in [('des_summary.csv',summary),('des_trains.csv',trains),('des_reservations.csv',res),('des_itx_comparison.csv',matches),('des_cases.csv',cases)]:write(name,rows)
    (P/'des_events.json').write_text(json.dumps(events,ensure_ascii=False,allow_nan=False,separators=(',',':')))
    (P/'des_trajectories.json').write_text(json.dumps(viz,ensure_ascii=False,allow_nan=False,separators=(',',':')))
    with (P/'des_events.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for e in events for k in e)));w.writeheader();w.writerows(events)
    print(*summary,*cases,sep='\n')
if __name__=='__main__':main()
