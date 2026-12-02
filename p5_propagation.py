"""v4.24 Phase 5: exogenous entry delays -> simulated endogenous delay and propagation (2026 weekdays).

Planned-entry mode for ALL intercity trains (no observation of the simulated date is an input):
  ITX: Korail 2026 plan (Yongsan dep DN / Yongsan arr UP; CR dep = plan YS arr - 2024 planned offset [estimate]),
       stop pattern of that date, 2024 planned pacing profile.
  KTX/freight/metro: as experiments_v424 'kric_ktx_frt_pace_h120'.
Exogenous: entry delays from delay_trace.EntryDelaySampler (Sep-Oct day-block bootstrap) for ITX and KTX only.
Metro and freight: no exogenous delay (not observed) -> limitation.
No recovery running by default: every planned target of a delayed train is shifted by its entry delay (Phase 4 default).
'rec<f>' (e.g. rec0.5): ITX downstream targets keep only (1-f) of the entry delay (recovery running, Phase 6b).

  python p5_propagation.py 20261105 <seed|none>
"""
import sys,csv,json,collections,statistics as S
from pathlib import Path
from dataclasses import replace
import driving_simulator as s
from fixed_inputs import profile,m,P
import inputs_v424 as iv
import experiments_v424 as X
import delay_trace as T
NM=iv.NM;CODE={'YS':'용산','OS':'옥수','WS':'왕십리','CR':'청량리'}

def itx_planned(date,cfg):
    pdep={x['trn_no']:iv.tod(x['trn_plan_dptre_dt'],date) for x in iv.korail_items('plan_dep_용산_20260901_20261231.json') if x['run_ymd']==date and x['trn_no'][:3]=='020'}
    parr={x['trn_no']:iv.tod(x['trn_plan_arvl_dt'],date) for x in iv.korail_items('plan_arr_용산_20260901_20261231.json') if x['run_ymd']==date and x['trn_no'][:3]=='020'}
    seen=collections.defaultdict(set)
    for st in ('용산','옥수','왕십리','청량리'):
        for x in iv.korail_items(f'info_{st}_20260901_20261130.json'):
            if x['run_ymd']==date and x['mrnt_nm']=='경춘선':seen['0'+x['trn_no'][1:] if False else x['trn_no']].add(NM[st])
    prof=iv.itx_profiles_2024();out=[]
    for no,sts in seen.items():
        if not {'YS','CR'}<=sts:continue
        if no in pdep:d='DN';seq=['YS','OS','WS','CR']
        elif no in parr:d='UP';seq=['CR','WS','OS','YS']
        else:continue
        pat='|'.join(x for x in seq if x in sts);p=prof.get((d,pat))
        if p is None:continue
        origin=pdep[no] if d=='DN' else parr[no]-p['YS'][0]
        out.append(dict(no=no,direction=d,pattern=pat,plan_origin=origin,plan_exit=None if d=='DN' else parr[no],profile=p))
    return out

def itx_targets(tid,plan_origin,e,profile,stops,rec=0.):
    """Downstream pacing targets of a planned ITX that entered e seconds late.
    Recovery running (Phase 6b): targets keep (1-rec) of the entry delay; the train paces toward them as fast as
    the vehicle, signals and leaders allow. rec=0 -> no recovery (planned segment times from the late entry)."""
    ot=plan_origin+e*(1.-rec);arr,dep={},{}
    for st,(a,b) in profile.items():
        arr[(tid,st)]=ot+a
        if b is not None and st!=stops[-1]:dep[(tid,st)]=ot+b
    return arr,dep

def run(date,seed):
    cfg=s.Config(**vars(profile('transfer_integrated_low',dt=2)))
    # V423: v4.23-equivalent inputs inside the same harness (2026-05-31 metro, no KTX/freight, no ITX pacing, 180 s)
    cfg=replace(cfg,timetable_mode='hold',driving_mode='refined',slack_fraction=1.,headway=m.HeadwayPolicy(fixed_s=180 if V423 else 120))
    mr,mrefs,events,targets=X.metro_inputs('2026-05-31' if V423 else iv.ERA,cfg);dep_t=dict(targets);arr_t={k:v[0] for k,v in events.items() if v[0] is not None}
    xr,xref,xd,xa,coupled,meta=iv.intercity_2026(date,cfg,'planned',m,s)
    samp=None if seed=='none' else T.EntryDelaySampler(T.load_observed(),int(seed),date)
    exo={};planned_exit={};reqs=list(mr);kinds={}
    # KTX + freight
    if V423:xr=[];xref={}
    for q in xr:
        tid=q.train.id;r=xref[tid];kinds[tid]=r['kind'];e=0.
        if r['kind']=='KTX' and samp:
            lead=r['ids'].split('+')[0];hour=(r['plan_seoul'] if r['direction']=='DN' else r['plan_seoul'])/3600
            e=samp.delay('KTX',r['direction'],lead,hour)
        exo[tid]=e
        if r['kind']=='KTX':
            if r['direction']=='DN':q=replace(q,entry_s=q.entry_s+e);arr_t[(tid,'CR')]=xa[(tid,'CR')]+e;planned_exit[tid]=r['plan_cr']
            else:q=replace(q,entry_s=q.entry_s+e);dep_t[(tid,'CR')]=xd[(tid,'CR')]+e;arr_t[(tid,'YS')]=xd[(tid,'CR')]+r.get('ys_after_crdep',iv.KTX_UP_YS_AFTER_CRDEP)+e;planned_exit[tid]=r['plan_seoul']-360.
        else:
            for k,v in xa.items():
                if k[0]==tid:arr_t[k]=v
            for k,v in xd.items():
                if k[0]==tid:dep_t[k]=v
            if r['direction']=='DN':dep_t[(tid,'CR')]=r['plan_cr_dep']
        reqs.append(q)
    # ITX planned
    itx_plan_origin={}
    for it in itx_planned(date,cfg):
        tid='P_ITX_'+it['no'];stops=tuple(it['pattern'].split('|'));d=it['direction']
        t=m.Train(tid,'ITX',d,stops_override=stops,allowance_scenario='distance4')
        q=s.old.Request(t,m.candidate_routes('ITX',d,t)[0],0.);g=s.geometry(q,cfg)
        e=samp.delay('ITX',d,it['no'],it['plan_origin']/3600) if samp else 0.
        o=it['plan_origin']+e;reqs.append(replace(q,entry_s=o-g.stops.get(0,0)));dep_t[(tid,stops[0])]=o
        a_,d_=itx_targets(tid,it['plan_origin'],e,{} if V423 else it['profile'],stops,REC);arr_t.update(a_);dep_t.update(d_)
        exo[tid]=e;kinds[tid]='ITX';itx_plan_origin[tid]=it['plan_origin']
        planned_exit[tid]=it['plan_exit'] if it['plan_exit'] is not None else it['plan_origin']+it['profile'][stops[-1]][0]
        xref[tid]=dict(kind='ITX',direction=d,plan_exit_observable=it['plan_exit'] is not None)
    cfg=replace(cfg,departure_targets=dep_t,arrival_targets=arr_t,coupled_train_ids=coupled)
    if ORDER:
        # 'maintain planned order' at the corridor boundary (hypothesis; dispatch_policy.PlannedOrder)
        import dispatch_policy as DP
        planned={tid:r['planned_dep'] for tid,r in mrefs.items()}
        for tid,r in xref.items():
            if r.get('kind')=='KTX':planned[tid]=r['entry']
            elif r.get('kind')=='FRT':planned[tid]=r['entry']
        for tid,v in itx_plan_origin.items():planned[tid]=v
        cfg=replace(cfg,dispatch_policy=DP.PlannedOrder(planned,horizon_s=ORDER_H))
    passes=();iters=0
    if PASS:
        import dispatch_policy as DP
        lo=lambda st:m.effective(st.req.train).line
        res,passes,iters=DP.apply_sb_passing(reqs,cfg,lambda r,c:s.run(r,c,record=True),lo,m.candidate_routes)
    else:res=s.run(reqs,cfg,record=True)
    if res.status!='ok':raise RuntimeError(res.reason)
    def exit_time(st):
        tid=st.req.train.id;r=xref.get(tid)
        if r is None:return None
        if r['kind']=='KTX' and r['direction']=='DN':
            cr=[x for x in st.stop_records.values() if x['station']=='CR'];return cr[0]['arrival_s'] if cr else None
        return st.arrived
    rows,edges=T.trace(res,exo,planned_exit,exit_time)
    for r in rows:r.update(kind=kinds.get(r['train_id']),direction=xref[r['train_id']]['direction'],observable=(kinds.get(r['train_id'])=='KTX' or xref[r['train_id']].get('plan_exit_observable',False)))
    prop=T.propagation(edges,exo)
    # metro endogenous (victims of intercity): lost stop time attributed per victim class
    cls={st.req.train.id:m.effective(st.req.train).line for st in res.states}
    vb=collections.defaultdict(float)
    for (b,v),sec in edges.items():vb[(cls.get(v,'?'),cls.get(b,'?'))]+=sec
    out=Path(__file__).parent.parent/'v424_work'/(OUTNAME or ('p5'+(('pass' if PASS else '')+('order' if ORDER else '') or 'base')));out.mkdir(parents=True,exist_ok=True);tag=f'{date}__seed{seed}'
    with open(out/f'{tag}_trace.csv','w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    if prop:
        with open(out/f'{tag}_propagation.csv','w',newline='',encoding='utf-8-sig') as f:
            w=csv.DictWriter(f,fieldnames=list(prop[0]));w.writeheader();w.writerows(prop)
    met=[st for st in res.states if st.req.train.id in mrefs and st.done]
    metro_mae=S.mean(abs((st.arrived-(st.departure if 0 in st.stops else st.admitted))-mrefs[st.req.train.id]['planned_run']) for st in met)
    summ=dict(date=date,seed=seed,recovery=REC,passes=len(passes),pass_iterations=iters,metro_plan_mae=round(metro_mae,2),calib_day=samp.day if samp else None,violations=len(res.violations),n_traced=len(rows),
              lost_by_victim_blocker={f'{a}<-{b}':round(v) for (a,b),v in sorted(vb.items(),key=lambda kv:-kv[1])[:10]},
              roots=len(prop),mean_affected=round(S.mean([p['affected'] for p in prop]),2) if prop else 0,mean_amplification=round(S.mean([p['amplification'] for p in prop]),3) if prop else 0,max_depth=max([p['depth'] for p in prop],default=0))
    print('P5RESULT',json.dumps(summ,ensure_ascii=False))
PASS='pass' in sys.argv[3:];ORDER=any(x.startswith('order') for x in sys.argv[3:])
ORDER_H=next((float(x[5:]) for x in sys.argv[3:] if x.startswith('order') and x[5:].isdigit()),300.);V423='v423' in sys.argv[3:]
REC=next((float(x[3:]) for x in sys.argv[3:] if x.startswith('rec') and x[3:].replace('.','',1).isdigit()),0.)
OUTNAME=next((x.split('=',1)[1] for x in sys.argv[3:] if x.startswith('--out=')),None)
if __name__=='__main__':run(sys.argv[1],sys.argv[2])
