"""Transfer experiments using existing published timetable references, not new observed data."""
from dataclasses import replace
from functools import lru_cache
import statistics as stats
import fleet_simulator as sim
from fleet_profiles import profile
from replay import read,write,req
from replay_des import requests
SCENARIOS=('reference','transfer_mild','transfer_shared','transfer_sb','transfer_freight')
@lru_cache(None)
def solo(name,service,direction,stops,origin_event,destination_event):
    t=sim.m.Train('solo',service,direction,stops_override=tuple(stops.split('|')) if stops else (),allowance_scenario='distance4')
    q=sim.old.Request(t,sim.m.candidate_routes(service,direction,t)[0],0)
    r=sim.run([q],profile(name),record=False);assert r.status=='ok' and not r.violations,(name,service,direction,r.status,r.violations)
    st=r.states[0]
    start=st.departure if origin_event=='departure' else st.admitted
    end=st.completion if destination_event=='departure' else st.arrived
    return end-start

def main():
    rows=[];summary=[];mix=[];trains=[];passes=[]
    for name in SCENARIOS:
        for x in read('comparison.csv'):
            if x['service'] not in ('GJ','GJX','BD','FRT'):continue
            y=solo(name,x['service'],x['direction'],x['stops'],x['origin_event'],x['destination_event']);ref=float(x['reference_s'])
            rows.append(dict(scenario=name,train_id=x['train_id'],service=x['service'],direction=x['direction'],reference_s=ref,model_s=y,error_s=y-ref,quality=x['quality'],source_period=x['source_period']))
        for svc in ('GJ','GJX','BD','FRT'):
            rr=[r for r in rows if r['scenario']==name and r['service']==svc]
            summary.append(dict(scenario=name,service=svc,n=len(rr),reference_mean=stats.mean(r['reference_s'] for r in rr),model_mean=stats.mean(r['model_s'] for r in rr),bias=stats.mean(r['error_s'] for r in rr),mae=stats.mean(abs(r['error_s']) for r in rr)))
        cfg=profile(name);base=requests();pub={x['train_id']:float(x['published_origin_departure_s_since_midnight']) for x in read('mixed_input.csv')}
        rs=[replace(q,entry_s=pub[q.train.id]-sim.geometry(q,cfg).stops.get(0,0)) for q in base]
        singles={q.train.id:sim.run([q],cfg,record=False).states[0] for q in rs}
        result=sim.run(rs,cfg,record=False);delays=[]
        for s in result.states:
            if s.done:
                d=s.completion-singles[s.req.train.id].completion;delays.append(d)
                trains.append(dict(scenario=name,train_id=s.req.train.id,service=s.req.train.service,delay_s=d,arrival_s=s.arrived,departure_s=s.departure,station_hold_s=s.station_hold_s,signal_hold_s=s.signal_hold_s))
        mix.append(dict(scenario=name,status=result.status,n=len(rs),completed=len(delays),violations=len(result.violations),total_delay=sum(delays),max_delay=max(delays,default=0)))
        print(name,summary[-4:],mix[-1],flush=True)
    for direction in ('DN','UP'):
        for local,fast in (('GJ','ITX'),('GJ','KTX'),('GJX','KTX'),('FRT','KTX')):
            a=req('local',local,direction)
            if 'SB' not in sim.m.effective(a.train).stops:
                t=replace(a.train,stops_override=tuple(dict.fromkeys((*sim.m.effective(a.train).stops,'SB'))))
                a=replace(a,train=t)
            loop=next((r for r in sim.m.candidate_routes(local,direction,a.train) if f'SB-{direction}-LOOP' in r),None)
            if loop is None:
                passes.append(dict(direction=direction,local=local,fast=fast,status='no_loop_route',completed=0,violations=None,order='',gap_s=None));continue
            a=replace(a,route=loop);b=req('fast',fast,direction,entry=350)
            cfg=profile('transfer_shared',prescribed_passes=(('local','fast'),))
            r=sim.run([a,b],cfg,record=True)
            out='SB>HN:B01' if direction=='DN' else 'SB>IC:B01';e=[x for x in r.events if x['event']=='FRONT_ENTER' and x['resource']==out]
            passes.append(dict(direction=direction,local=local,fast=fast,status=r.status,completed=sum(s.done for s in r.states),violations=len(r.violations),order='|'.join(x['train_id'] for x in e),gap_s=e[1]['time_s']-e[0]['time_s'] if len(e)==2 else None))
    for file,data in [('fleet_planned_comparison.csv',rows),('fleet_planned_summary.csv',summary),('fleet_mixed_summary.csv',mix),('fleet_mixed_trains.csv',trains),('fleet_pass_cases.csv',passes)]:write(file,data)
if __name__=='__main__':main()
