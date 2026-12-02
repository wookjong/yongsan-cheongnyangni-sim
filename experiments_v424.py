"""v4.24 Phase 2a scenario runner (2026 weekdays). Engine unchanged (v4.23 driving_simulator).

Scenarios (cumulative):
  v423      metro era 2026-05-31 + observed ITX departures            (= v4.23 replay_observed_2026 inputs)
  kric      metro era 2026-KRIC  + observed ITX
  kric_ktx  + KTX Seoul<->CR (planned entry, estimated YS/CR offsets; coupled pairs one request)
  kric_ktx_frt  + 6 planned through freight trains
  kric_ktx_frt_yard  + v4.21 Wangsimni BD turnback boundary proxy (resource sharing UNVERIFIED; sensitivity)
  *_obsktx  same but KTX entry from actual Seoul departure / actual CR departure (conditional replay)
ITX entry is always the observed departure (conditional), as in v4.23. Actual arrivals are never inputs.

  python experiments_v424.py 20261130 kric_ktx_frt [--out ../v424_work/p2a]
"""
import argparse,csv,json,collections,statistics as S,datetime as dt
from pathlib import Path
from dataclasses import replace
import driving_simulator as s
from fixed_inputs import profile,m,read,P,metro
from experiments import yard_jobs
import inputs_v424 as iv

NM=iv.NM
def write(p,rows):
    if rows:
        with open(p,'w',newline='',encoding='utf-8-sig') as f:
            w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)

def metro_inputs(era,cfg):
    rs,refs=metro(era,'평일',cfg,True);targets={};events={}
    for r in read(P/'station_events.csv'):
        if (r['era'],r['day'])!=(era,'평일'):continue
        key=r['train_id'],r['station'];a=float(r['arrival_s']) if r['arrival_s'] else None;d=float(r['departure_s']) if r['departure_s'] else None;events[key]=(a,d)
        if r['event_type']=='stop' and d is not None:targets[key]=d
    return rs,refs,events,targets

def itx_observed(date,cfg):
    rows=iv.korail_items('info_용산_20260901_20261130.json')+iv.korail_items('info_옥수_20260901_20261130.json')+iv.korail_items('info_왕십리_20260901_20261130.json')+iv.korail_items('info_청량리_20260901_20261130.json')
    trips=collections.defaultdict(dict)
    for r in rows:
        if r['run_ymd']==date and r['mrnt_nm']=='경춘선':trips[r['trn_no']][r['trn_run_sn']]=r
    reqs=[];ref={};gates={}
    for no,v in sorted(trips.items()):
        v=[v[k] for k in sorted(v,key=int)];names=[x['stn_nm'] for x in v]
        if not ({'용산','청량리'}<=set(names)):continue
        d='DN' if v[0]['uppln_dn_se_cd']=='D' else 'UP';dep=iv.tod(v[0]['trn_dptre_dt'],date);arr=iv.tod(v[-1]['trn_arvl_dt'],date)
        if arr<=dep:continue
        stops=tuple(NM[x] for x in names);tid='OBS_ITX_'+no
        t=m.Train(tid,'ITX',d,stops_override=stops,allowance_scenario='distance4')
        q=s.old.Request(t,m.candidate_routes('ITX',d,t)[0],0);g=s.geometry(q,cfg)
        reqs.append(replace(q,entry_s=dep-g.stops.get(0,0)));gates[tid,stops[0]]=dep
        ref[tid]=dict(kind='ITX',direction=d,pattern='|'.join(stops),observed_dep=dep,observed_arr=arr,observed_run=arr-dep)
    return reqs,ref,gates

def line_of(st):return m.effective(st.req.train).line

def run(date,scenario,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);tag=f'{date}__{scenario}'
    cfg=s.Config(**vars(profile('transfer_integrated_low',dt=2)))
    cfg=replace(cfg,timetable_mode='hold',driving_mode='refined',slack_fraction=1.,headway=m.HeadwayPolicy(fixed_s=180))
    era='2026-05-31' if scenario.startswith('v423') else iv.ERA
    mr,mrefs,events,targets=metro_inputs(era,cfg)
    dep_t=dict(targets);arr_t={k:v[0] for k,v in events.items() if v[0] is not None}
    itx,iref,gates=itx_observed(date,cfg);dep_t.update(gates)
    extra=[];xref={};coupled=();meta={}
    if 'ktx' in scenario or 'frt' in scenario:
        xr,xref,xd,xa,coupled,meta=iv.intercity_2026(date,cfg,'observed' if 'obsktx' in scenario else 'planned',m,s)
        keep=lambda q:(('ktx' in scenario and xref[q.train.id]['kind']=='KTX') or ('frt' in scenario and xref[q.train.id]['kind']=='FRT'))
        extra=[q for q in xr if keep(q)];ids={q.train.id for q in extra}
        dep_t.update({k:v for k,v in xd.items() if k[0] in ids});arr_t.update({k:v for k,v in xa.items() if k[0] in ids})
        xref={k:v for k,v in xref.items() if k in ids};coupled=tuple(c for c in coupled if c in ids)
    if 'pace' in scenario:
        # Phase 2b: timetable pacing targets (planned data unless 'pacecal')
        prof=iv.itx_profiles_2026cal() if 'pacecal' in scenario else iv.itx_profiles_2024()
        plan_dep={}
        if '_rec' in scenario:
            for nm,d in (('plan_dep_용산_20260901_20261231.json','DN'),('plan_dep_청량리_20260901_20261231.json','UP')):
                for x in iv.korail_items(nm):
                    if x['run_ymd']==date and x['trn_no'][:3]=='020':plan_dep[(d,x['trn_no'])]=iv.tod(x['trn_plan_dptre_dt'],date)
        for q in itx:
            r=iref[q.train.id];p=prof.get((r['direction'],r['pattern']))
            r['pace_source']='none' if p is None else ('2026-09..10 actual median' if 'pacecal' in scenario else '2024 plan')
            if p is None:continue
            o=r['observed_dep']
            if '_rec' in scenario:
                # partial recovery hypothesis: keep (1-REC) of the origin delay vs the 2026 planned departure
                rec=float(scenario.split('_rec')[1].split('_')[0])/100.
                pd_=plan_dep.get((r['direction'],q.train.id[8:]))
                if pd_ is not None:o=r['observed_dep']-rec*max(0.,r['observed_dep']-pd_);r['plan_dep']=pd_
            for st,(a,b) in p.items():
                if a is not None:arr_t[(q.train.id,st)]=o+a
                if b is not None and st!=r['pattern'].split('|')[-1]:dep_t[(q.train.id,st)]=o+b
        for tid,r in xref.items():
            if r['kind']=='KTX' and r['direction']=='UP':arr_t[(tid,'YS')]=r['entry']+r.get('ys_after_crdep',iv.KTX_UP_YS_AFTER_CRDEP)
            if r['kind']=='FRT' and r['direction']=='DN':dep_t[(tid,'CR')]=r['plan_cr_dep']
    cfg=replace(cfg,departure_targets=dep_t,arrival_targets=arr_t,coupled_train_ids=coupled)
    if 'yard' in scenario:cfg=replace(cfg,yard_jobs=yard_jobs('yard_platform'))
    if '_h120' in scenario:cfg=replace(cfg,headway=m.HeadwayPolicy(fixed_s=120))
    if '_hnone' in scenario:cfg=replace(cfg,headway_scope='none')
    if '_zone800' in scenario:cfg=replace(cfg,yongsan_target_kmh=30,yongsan_target_extent_m=800)
    if '_zone1900' in scenario:cfg=replace(cfg,yongsan_target_kmh=45,yongsan_target_extent_m=1900)
    reqs=mr+itx+extra
    # solo runs for ITX (same cfg), as v4.23
    solo={}
    for q in itx:
        r=s.run([q],cfg,record=False);st=r.states[0];start=st.departure if 0 in st.stops else st.admitted;solo[q.train.id]=(start,st.arrived)
    res=s.run(reqs,cfg,record=True)
    if res.status!='ok':raise RuntimeError(res.reason)
    cls={st.req.train.id:line_of(st) for st in res.states}
    rows=[]
    for st in res.states:
        tid=st.req.train.id;start=st.departure if 0 in st.stops else st.admitted
        row=dict(train_id=tid,line=cls[tid],direction=st.req.train.direction,requested_entry=st.req.entry_s,sim_admitted=st.admitted,sim_dep=start,sim_arr=st.arrived,sim_run=(st.arrived-start) if st.done else None,signal_hold=st.signal_hold_s,station_hold=st.station_hold_s,timetable_hold=st.timetable_hold_s)
        if tid in iref:row.update(iref[tid],solo_dep=solo[tid][0],solo_arr=solo[tid][1])
        if tid in xref:row.update(xref[tid])
        if tid in mrefs:row.update(planned_run=mrefs[tid]['planned_run'],planned_dep=mrefs[tid]['planned_dep'],planned_arr=mrefs[tid]['planned_arr'])
        # KTX DN: CR arrival from stop record; KTX UP: YS exit time
        if tid in xref and xref[tid]['kind']=='KTX' and xref[tid]['direction']=='DN':
            cr=[r for r in st.stop_records.values() if r['station']=='CR'];row['sim_cr_arr']=cr[0]['arrival_s'] if cr else None
        if tid in xref and xref[tid]['kind']=='FRT' and xref[tid]['direction']=='DN':
            cr=[r for r in st.stop_records.values() if r['station']=='CR'];row['sim_cr_arr']=cr[0]['arrival_s'] if cr else None
        rows.append(row)
    write(out/f'{tag}_trains.csv',rows)
    # pacing coverage per line: legs (stop-to-stop driving legs) that received an arrival target, and how many
    # of those were actually slowed (target later than the fastest feasible run)
    pc=collections.defaultdict(lambda:collections.Counter())
    for st in res.states:
        L=cls[st.req.train.id];pc[L]['trains']+=1;pc[L]['legs']+=len(st.drive_legs);pc[L]['legs_with_target']+=len(st.drive_records)
        pc[L]['legs_slowed']+=sum(1 for d in st.drive_records if d['target_s']-d['start_s']>d['fastest_s']+1)
        pc[L]['trains_with_any_target']+=1 if st.drive_records else 0
    pacing={L:dict(v,share_legs_targeted=round(v['legs_with_target']/max(v['legs'],1),3)) for L,v in pc.items()}
    write(out/f'{tag}_pacing.csv',[dict(line=L,**v) for L,v in pacing.items()])
    # request-wait intervals by (victim class, blocker class, reason) — wait while requesting authority, not lost time
    pending={};waits=collections.defaultdict(float);nwait=collections.Counter()
    for e in res.events:
        if e['event'] not in ('DENIED','GRANT'):continue
        key=e['train_id'],e['group'];prev=pending.pop(key,None)
        if prev is not None:
            k=(cls.get(prev['train_id'],'?'),cls.get(prev.get('blocker',''),prev.get('blocker','') or 'none'),prev['reason']);waits[k]+=e['time_s']-prev['time_s'];nwait[k]+=1
        if e['event']=='DENIED':pending[key]=e
    wrows=[dict(victim=k[0],blocker=k[1],reason=k[2],episodes=nwait[k],request_wait_s=round(v,1)) for k,v in sorted(waits.items(),key=lambda kv:-kv[1])]
    write(out/f'{tag}_waits.csv',wrows)
    it=[r for r in rows if r['line']=='ITX' and 'observed_run' in r]
    def mae(v):return round(S.mean(abs(x) for x in v),2) if v else None
    def mean(v):return round(S.mean(v),2) if v else None
    ktxdn=[r for r in rows if r.get('kind')=='KTX' and r['direction']=='DN' and r.get('actual_cr') is not None and r.get('sim_cr_arr') is not None]
    ktxup=[r for r in rows if r.get('kind')=='KTX' and r['direction']=='UP' and r.get('actual_seoul') is not None]
    met=[r for r in rows if r.get('planned_run') is not None and r['sim_run'] is not None]
    blocked_by_new=sum(w['request_wait_s'] for w in wrows if w['blocker'] in ('KTX','FRT') and w['victim'] not in ('KTX','FRT'))
    summ=dict(date=date,scenario=scenario,era=era,n_trains=len(rows),n_metro=len(mr),n_itx=len(itx),n_ktx_requests=sum(1 for r in rows if r.get('kind')=='KTX'),n_ktx_coupled=len(coupled),n_frt=sum(1 for r in rows if r.get('kind')=='FRT'),yard_jobs=len(cfg.yard_jobs),status=res.status,violations=len(res.violations),
        itx_solo_mae=mae([r['solo_arr']-r['solo_dep']-r['observed_run'] for r in it]),itx_mixed_mae=mae([r['sim_run']-r['observed_run'] for r in it]),itx_mixed_bias=mean([r['sim_run']-r['observed_run'] for r in it]),itx_arr_mae=mae([r['sim_arr']-r['observed_arr'] for r in it]),itx_mixed_minus_solo_arr=mean([r['sim_arr']-r['solo_arr'] for r in it]),
        ktx_dn_n=len(ktxdn),ktx_dn_cr_arr_mae=mae([r['sim_cr_arr']-r['actual_cr'] for r in ktxdn]),ktx_dn_cr_arr_bias=mean([r['sim_cr_arr']-r['actual_cr'] for r in ktxdn]),
        ktx_up_n=len(ktxup),ktx_up_seoul_est_mae=mae([r['sim_arr']+360-r['actual_seoul'] for r in ktxup]),
        metro_plan_mae=mae([r['sim_run']-r['planned_run'] for r in met]),metro_plan_bias=mean([r['sim_run']-r['planned_run'] for r in met]),
        signal_hold_total=round(sum(r['signal_hold'] for r in rows),1),station_hold_total=round(sum(r['station_hold'] for r in rows),1),
        request_wait_total=round(sum(w['request_wait_s'] for w in wrows),1),request_wait_caused_by_ktx_frt_on_others=round(blocked_by_new,1),yard_wait=sum(r['wait_s'] for r in res.yard_records),pacing=json.dumps({L:(v['legs_with_target'],v['legs'],v['legs_slowed']) for L,v in pacing.items()}),meta=json.dumps(meta,ensure_ascii=False))
    write(out/f'{tag}_summary.csv',[summ]);print(json.dumps(summ,ensure_ascii=False),flush=True)
    return summ

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('date');p.add_argument('scenario');p.add_argument('--out',default=str(P.parent/'v424_work'/'p2a'));a=p.parse_args();run(a.date,a.scenario,a.out)
