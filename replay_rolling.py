"""Reproduce rolling authority experiments (stdlib). Same-engine solo controls."""
from rolling_simulator import *
from replay_des import requests
from replay import req,read,write
from dataclasses import replace
from pathlib import Path
import csv,json,statistics as st,time
P=Path(__file__).parent

def main():
    qs=requests();ref={x['train_id']:float(x['reference_s']) for x in read('comparison.csv') if x['service']=='ITX'}
    summary=[];trains=[];events=[];locks=[];matches=[];viz={};cache={};cases=[]
    def controls(qs,cfg):
        key=(cfg.group_blocks,cfg.dt,tuple((q.train.id,q.entry_s,tuple(q.route)) for q in qs))
        if key not in cache:
            cache[key]={q.train.id:run([q],cfg,record=False).states[0] for q in qs}
        return cache[key]
    def process(label,qs,cfg,main=True,dist=None,retain=False):
        solo=controls(qs,cfg);start=time.perf_counter();r=run(qs,cfg,disturbances=dist,record=retain);elapsed=time.perf_counter()-start
        rows=[];err=[];baseerr=[];pts=[]
        for s in r.states:
            q=s.req;tid=q.train.id;b=solo[tid]
            if not s.done or not b.done:continue
            delay=s.completion-b.completion;dur=s.arrived-s.departure;bdur=b.arrived-b.departure
            row=dict(scenario=label,train_id=tid,service=q.train.service,direction=q.train.direction,requested_entry_s=q.entry_s,admitted_s=s.admitted,departure_s=s.departure,arrival_s=s.arrived,completion_s=s.completion,solo_completion_s=b.completion,completion_delay_s=delay,entry_delay_s=s.admitted-b.admitted,departure_delay_s=s.departure-b.departure,arrival_delay_s=s.arrived-b.arrived,station_hold_s=s.station_hold_s,signal_hold_s=s.signal_hold_s,solo_station_hold_s=b.station_hold_s,solo_signal_hold_s=b.signal_hold_s,extra_motion_s=s.moving_s-b.moving_s,primary_s=s.primary_s,duration_s=dur,solo_duration_s=bdur)
            rows.append(row);trains.append(row)
            if main and tid in ref:
                err.append(abs(dur-ref[tid]));baseerr.append(abs(bdur-ref[tid]));matches.append(dict(scenario=label,train_id=tid,reference_s=ref[tid],solo_s=bdur,simulated_s=dur,error_s=dur-ref[tid],departure_delay_s=s.departure-b.departure,quality='cross-period published timetable, not observed'))
            if retain:
                origin=m.STATIONS[m.R[q.route[0]].station][1];sign=1 if q.train.direction=='DN' else -1
                pts.append(dict(id=tid,service=q.train.service,direction=q.train.direction,points=[[t,origin+sign*x/1000,v,origin+sign*a/1000] for t,x,v,a in s.samples],delay=delay))
        if retain:
            events.extend(dict(scenario=label,**e) for e in r.events)
            locks.extend(dict(scenario=label,train_id=l.owner,resource=l.rid,start_s=l.start,end_s=l.end) for l in r.locks if math.isfinite(l.end))
            viz[label]=pts
        d=dict(scenario=label,status=r.status,requested=len(qs),completed=len(rows),violations=len(r.violations),group_blocks=cfg.group_blocks,dt_s=cfg.dt,headway=cfg.headway.fixed_s if cfg.headway.mode=='fixed' else 'matrix',total_delay_s=sum(x['completion_delay_s'] for x in rows),max_delay_s=max((x['completion_delay_s'] for x in rows),default=0),entry_delay_s=sum(x['entry_delay_s'] for x in rows),station_hold_s=sum(x['station_hold_s']-x['solo_station_hold_s'] for x in rows),signal_hold_s=sum(x['signal_hold_s']-x['solo_signal_hold_s'] for x in rows),extra_motion_s=sum(x['extra_motion_s'] for x in rows),primary_s=sum(x['primary_s'] for x in rows),itx_mae_s=st.mean(err) if err else '',solo_itx_mae_s=st.mean(baseerr) if baseerr else '',elapsed_s=elapsed,reason=r.reason)
        (summary if main else cases).append(d);print(d,flush=True)
    for n,h,dt in [(3,180,1),(2,180,1),(4,180,1),(3,120,1),(3,240,1),(3,'matrix',1),(3,180,.5)]:
        cfg=Config(group_blocks=n,dt=dt,headway=m.HeadwayPolicy(mode='matrix') if h=='matrix' else m.HeadwayPolicy(fixed_s=h))
        process(f'g{n}_h{h}_dt{dt}',qs,cfg,retain=(n,h,dt)==(3,180,1))
    process('follow_ITX',[req('local','GJ'),req('fast','ITX',entry=200)],Config(),False,retain=True)
    pair=[req('a','GJ'),req('b','GJ',entry=180)]
    process('disturbance_300',pair,Config(),False,{('a','OS-DN'):300},True)
    process('merge',[req('a','GJ'),req('bd','BD',entry=300)],Config(),False,retain=True)
    for name,rows in [('rolling_summary.csv',summary),('rolling_trains.csv',trains),('rolling_itx_comparison.csv',matches),('rolling_cases.csv',cases),('rolling_events.csv',events),('rolling_locks.csv',locks)]:
        with (P/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)));w.writeheader();w.writerows(rows)
    (P/'rolling_trajectories.json').write_text(json.dumps(viz,ensure_ascii=False,separators=(',',':'),allow_nan=False))
if __name__=='__main__':main()
