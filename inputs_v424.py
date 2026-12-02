"""v4.24 Phase 2a — traffic restoration inputs (no engine change, no fitting).

1. `build-kric`: metro era '2026-KRIC' derived from the KRIC weekday timetable (collected 2026-12-01)
   by transforming the existing '2026-05-31' rows. Provenance per train in source_label:
     KRIC-identical  same times as 2026-05-31
     KRIC-shift      every KRIC station shifted by one constant -> whole train (incl. WS/CR) shifted
     KRIC-rebuilt    YS..EB from KRIC; WS/CR (absent in KRIC for K4) shifted by the EB delta [assumption]
     KRIC-template   train only in KRIC; WS/CR from 2026-05-31 median EB->WS->CR timings [assumption]
   Trains only in 2026-05-31 (K5114) are dropped; KRIC K530x (Yongsan-only, west side) are not corridor traffic.
   BD rows are copied unchanged from 2026-05-31 (KRIC K1 not merged in this phase).
2. `intercity_2026(date, cfg, entry)`: KTX (Gangneung 008xx / Jungang 007xx Seoul<->Cheongnyangni)
   and the 6 through freight trains, as engine requests.
   - KTX planned Seoul times: Korail plan API (2026). Seoul<->Yongsan and Seoul<->CR offsets are
     ESTIMATES from the 2024-11 reservation-system plan (DN: YS pass = Seoul dep + 240 s, CR arr = +1140 s;
     UP: CR dep = Seoul arr - 1200 s). CR dwell estimate = 2024 planned median by line/direction.
   - Coupled KTX: two train numbers with the same planned Seoul time on the same date -> one physical
     request (engine `coupled_train_ids`), detected from planned inputs only.
   - Freight: 2025-04 planned timetable (pass times at all 8 stations, CR crew change). Plan, not record.
   - entry='planned' uses only planned data. entry='observed' (conditional replay) replaces the KTX
     corridor entry by the actual Seoul departure (+240 s) / actual CR departure; never actual CR arrivals.
Vehicle: KTX uses the engine's EMU-260 profile for both lines (Gangneung KTX-Sancheon not modelled: assumption).
"""
import csv,json,sys,collections,statistics as S,datetime as dt
from pathlib import Path
from dataclasses import replace
P=Path(__file__).parent
OBS=P.parent/'rail_observation'
ORDER=['YS','IC','SB','HN','OS','EB','WS','CR']
KCODE={'K110':'YS','K111':'IC','K112':'SB','K113':'HN','K114':'OS','K115':'EB'}
NM={'용산':'YS','이촌':'IC','서빙고':'SB','한남':'HN','옥수':'OS','응봉':'EB','왕십리':'WS','청량리':'CR'}
ERA='2026-KRIC'
KTX_DN_YS_AFTER_SEOUL=240.;KTX_DN_CR_AFTER_SEOUL=1140.;KTX_UP_SEOUL_AFTER_CRDEP=1200.  # 2024 plan estimates
import functools
@functools.lru_cache(maxsize=1)
def ktx_up_offsets():
    """v4.24 fix: per-train planned (Seoul arr - CR dep) from the official Korail KTX timetable (2026-11-01,
    collected 2026-12-01, rail_observation/web_timetable_20261201). Key: int train number. Fallback 1170 s
    (official median) replaces the 2024 estimate 1200 s."""
    import sys as _s
    _s.path.insert(0,str(OBS/'report'))
    try:
        import web_timetable as W
    except Exception:
        return {}
    out={}
    sec=lambda x:int(x[:2])*3600+int(x[3:5])*60+int(x[6:8])
    for sh in ('강릉선','중앙선'):
        for k in W.ktx_trains(sh):
            tm=k['times']
            if k['block']=='상행' and '청량리' in tm and '서울' in tm:
                d=sec(tm['서울'])-sec(tm['청량리'])
                if 600<d<2400:out[k['trn']]=float(d)
    return out
KTX_UP_OFFSET_FALLBACK=1170.
def ktx_up_offset(trn_no):return ktx_up_offsets().get(int(trn_no),KTX_UP_OFFSET_FALLBACK)

def read(p):
    with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def write(p,rows,fields):
    with open(p,'w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
def ksec(t):
    if not t:return None
    return int(t[:2])*3600+int(t[2:4])*60+int(t[4:])
def wrap(d):
    d%=86400;return d-86400 if d>43200 else d

def kric_weekday(path):
    tr=collections.defaultdict(dict)
    for c in json.load(open(path,encoding='utf-8'))['calls']:
        if c['api']!='trainUseInfo/subwayTimetableExp':continue
        try:b=json.loads(c['response_text']).get('body')
        except Exception:continue
        for it in (b if isinstance(b,list) else []):
            if it['dayCd']=='8' and it['lnCd']=='K4' and it['stinCd'] in KCODE:
                tr[it['trnNo']][KCODE[it['stinCd']]]=(ksec(it.get('arvTm')),ksec(it.get('dptTm')))
    return tr

def build_kric(kric_json):
    ti=read(P/'train_inputs.csv');ev=read(P/'station_events.csv')
    tfields=list(ti[0]);efields=list(ev[0])
    ti=[r for r in ti if r['era']!=ERA];ev=[r for r in ev if r['era']!=ERA]
    base={r['train_id']:r for r in ti if r['era']=='2026-05-31' and r['day']=='평일'}
    bev=collections.defaultdict(dict)
    for r in ev:
        if r['era']=='2026-05-31' and r['day']=='평일':bev[r['train_id']][r['station']]=r
    k=kric_weekday(kric_json);newt=[];newe=[];log=collections.Counter()
    # median WS/CR timings for templates
    med=collections.defaultdict(list)
    for t,e in bev.items():
        if base[t]['service']=='BD' or not all(s in e for s in ('EB','WS','CR')):continue
        d=base[t]['direction'];f=lambda s,c:float(e[s][c]) if e[s][c] else None
        if d=='DN':med['DN'].append((f('WS','arrival_s')-f('EB','departure_s'),f('WS','departure_s')-f('WS','arrival_s'),f('CR','arrival_s')-f('WS','departure_s')))
        elif f('CR','departure_s') is not None:med['UP'].append((f('EB','arrival_s')-f('WS','departure_s'),f('WS','departure_s')-f('WS','arrival_s'),f('WS','arrival_s')-f('CR','departure_s')))
    for tid,r in base.items():
        e=bev[tid]
        if r['service']=='BD':
            newt.append(dict(r,era=ERA));newe+=[dict(x,era=ERA) for x in e.values()];log['BD-copied']+=1;continue
        if tid not in k:log['dropped-not-in-KRIC']+=1;continue
        kt=k[tid];deltas=set()
        for st,(a,b) in kt.items():
            if st not in e:continue
            for x,y in ((a,e[st]['arrival_s']),(b,e[st]['departure_s'])):
                if x is not None and y:deltas.add(wrap(x-float(y)))
        if deltas=={0} or not deltas:label='KRIC-identical';shift={s:0 for s in e}
        elif len(deltas)==1:label='KRIC-shift';d0=deltas.pop();shift={s:d0 for s in e}
        else:label='KRIC-rebuilt';shift=None
        evs={}
        for st,x in e.items():
            y=dict(x,era=ERA,source_label=label)
            if shift is not None:
                for c in ('arrival_s','departure_s'):
                    if y[c]:y[c]=str(int(float(y[c])+shift[st]))
            elif st in kt:
                a,b=kt[st]
                if x['arrival_s'] and a is not None:y['arrival_s']=str(a)
                if x['departure_s'] and b is not None:y['departure_s']=str(b)
                if y['arrival_s'] and y['departure_s'] and x['dwell_s']:y['dwell_s']=str(int(float(y['departure_s'])-float(y['arrival_s'])))
            else:  # WS/CR absent in KRIC: shift by EB delta (assumption)
                eb=kt.get('EB');dEB=wrap((eb[0] if eb[0] is not None else eb[1])-float(e['EB']['arrival_s'] or e['EB']['departure_s']))
                for c in ('arrival_s','departure_s'):
                    if y[c]:y[c]=str(int(float(y[c])+dEB))
            evs[st]=y
        # v4.23 convention: a service day runs from 0 s; a shift that crosses midnight backwards gives
        # negative times -> move the whole train by +86400 s (same clock time, late evening)
        if min(float(y[c]) for y in evs.values() for c in ('arrival_s','departure_s') if y[c])<0:
            for y in evs.values():
                for c in ('arrival_s','departure_s'):
                    if y[c]:y[c]=str(int(float(y[c])+86400))
            log['wrapped-midnight']+=1
        newe+=evs.values();newt.append(derive(r,evs,label));log[label]+=1
    for tid,kt in k.items():
        if tid in base or set(kt)=={'YS'}:
            if set(kt)=={'YS'}:log['kric-yongsan-only-skipped']+=1
            continue
        sts=sorted(kt,key=lambda s:(kt[s][1] or kt[s][0]));d='DN' if ORDER.index(sts[-1])>ORDER.index(sts[0]) else 'UP'
        a,b,c=(S.median(x[i] for x in med[d]) for i in range(3));evs={}
        for st in ORDER[:6]:
            if st not in kt:continue
            ar,de=kt[st];evs[st]=dict(era=ERA,day='평일',train_id=tid,direction=d,line='GJ',station=st,arrival_s=str(ar if ar is not None else de),departure_s=str(de if de is not None else ar),event_type='stop',dwell_s='' if ar is None or de is None else str(de-ar),endpoint='False',source_label='KRIC-template')
        if d=='DN':
            ebdep=kt['EB'][1]
            evs['WS']=dict(evs['EB'],station='WS',arrival_s=str(int(ebdep+a)),departure_s=str(int(ebdep+a+b)),dwell_s=str(int(b)))
            evs['CR']=dict(evs['EB'],station='CR',arrival_s=str(int(ebdep+a+b+c)),departure_s=str(int(ebdep+a+b+c)),dwell_s='',endpoint='True')
        else:  # UP: WS/CR precede EB; CR treated as origin stop (dwell unknown -> none) [assumption]
            ebarr=kt['EB'][0] if kt['EB'][0] is not None else kt['EB'][1]
            wsdep=ebarr-a;wsarr=wsdep-b;crdep=wsarr-c
            evs['WS']=dict(evs['EB'],station='WS',arrival_s=str(int(wsarr)),departure_s=str(int(wsdep)),dwell_s=str(int(b)))
            evs['CR']=dict(evs['EB'],station='CR',arrival_s=str(int(crdep)),departure_s=str(int(crdep)),dwell_s='',endpoint='True')
        tmpl=dict(next(r for r in base.values() if r['service']=='GJ' and r['direction']==d),train_id=tid,origin='KRIC',destination='KRIC-template')
        newe+=evs.values();newt.append(derive(tmpl,evs,'KRIC-template'));log['KRIC-template']+=1
    write(P/'train_inputs.csv',ti+newt,tfields);write(P/'station_events.csv',ev+newe,efields)
    print('era',ERA,dict(log),'trains',len(newt))

def derive(r,evs,label):
    d=r['direction'];seq=ORDER if d=='DN' else ORDER[::-1];sts=[s for s in seq if s in evs]
    f,l=evs[sts[0]],evs[sts[-1]];dwell={}
    for s in sts:
        e=evs[s]
        if e['arrival_s'] and e['departure_s'] and float(e['departure_s'])>float(e['arrival_s']):dwell[s]=int(float(e['departure_s'])-float(e['arrival_s']))
    return dict(r,era=ERA,planned_origin_arrival_s=f['arrival_s'],planned_origin_departure_s=f['departure_s'],planned_destination_arrival_s=l['arrival_s'],planned_destination_departure_s=l['departure_s'],planned_run_s=str(int(float(l['arrival_s'])-float(f['departure_s']))),stops='|'.join(sts),dwell_json=json.dumps(dwell,ensure_ascii=False),source_label=label)

# ---------------------------------------------------------------- KTX + freight
def korail_items(name):
    d=json.load(open(OBS/'korail_raw'/name,encoding='utf-8'));out=[]
    for p in d['pages']:
        it=json.loads(p['response_text'])['response']['body']['items']['item'];out+=it if isinstance(it,list) else [it]
    return out
def tod(v,date):
    t=dt.datetime.strptime(v[:19],'%Y-%m-%d %H:%M:%S');return (t-dt.datetime.strptime(date,'%Y%m%d')).total_seconds()

def ktx_cr_dwell_2024():
    ev=read(P/'actual_station_events.csv');out=collections.defaultdict(list)
    for r in ev:
        if r['service']=='KTX' and r['station']=='청량리' and r['planned_timestamp_count']=='2':
            a=dt.datetime.fromisoformat(r['planned_first']);b=dt.datetime.fromisoformat(r['planned_last'])
            out[(r['train_id'][0],r['direction'])].append((b-a).total_seconds())
    return {k:S.median(v) for k,v in out.items()}

def intercity_2026(date,cfg,entry='planned',m=None,s=None):
    """date 'YYYYMMDD'. Returns (requests, refs, departure_targets, arrival_targets, coupled_ids, meta)."""
    pdep=[r for r in korail_items('plan_dep_서울_20260901_20261231.json') if r['run_ymd']==date and r['trn_no'][:3] in ('007','008')]
    parr=[r for r in korail_items('plan_arr_서울_20260901_20261231.json') if r['run_ymd']==date and r['trn_no'][:3] in ('007','008')]
    act=collections.defaultdict(dict)
    for name in ('info_서울_20260901_20261130.json','info_청량리_20260901_20261130.json'):
        for r in korail_items(name):
            if r['run_ymd']==date and r['trn_no'][:3] in ('007','008'):act[r['trn_no']][r['stn_nm']]=r
    dw=ktx_cr_dwell_2024();reqs=[];refs={};dep_t={};arr_t={};meta=collections.Counter()
    groups=collections.defaultdict(list)
    for r in pdep:groups[('DN',r['trn_plan_dptre_dt'])].append(r)
    for r in parr:groups[('UP',r['trn_plan_arvl_dt'])].append(r)
    coupled=[]
    for (d,key),rows in sorted(groups.items()):
        rows=sorted(rows,key=lambda r:r['trn_no']);lead=rows[0];ids=[r['trn_no'] for r in rows]
        a=act.get(lead['trn_no'],{})
        # corridor membership from planned destination/origin: Seoul<->Cheongnyangni lines only
        if d=='DN':
            seoul=tod(key,date);cr_plan=seoul+KTX_DN_CR_AFTER_SEOUL;ent=seoul+KTX_DN_YS_AFTER_SEOUL
            if entry=='observed':
                if '서울' not in a or not a['서울'].get('trn_dptre_dt'):meta['observed-missing']+=1;continue
                ent=tod(a['서울']['trn_dptre_dt'],date)+KTX_DN_YS_AFTER_SEOUL
            cdw=dw.get((lead['trn_no'][2],'DN'),60.)
            t=m.Train('K'+lead['trn_no'],'KTX','DN',stops_override=('CR',),dwell_override_s={'CR':cdw},allowance_scenario='distance4')
            # v4.24 fix: observed entry keeps the planned YS->CR running time (no recovery running, Phase 4 default)
            q=s.old.Request(t,m.candidate_routes('KTX','DN',t)[0],ent);arr_t[(t.id,'CR')]=cr_plan if entry!='observed' else ent-KTX_DN_YS_AFTER_SEOUL+KTX_DN_CR_AFTER_SEOUL
            act_arr=tod(a['청량리']['trn_arvl_dt'],date) if '청량리' in a and a['청량리'].get('trn_arvl_dt') else None
            refs[t.id]=dict(kind='KTX',direction='DN',ids='+'.join(ids),plan_seoul=seoul,plan_cr=cr_plan,actual_seoul=tod(a['서울']['trn_dptre_dt'],date) if '서울' in a and a['서울'].get('trn_dptre_dt') else None,actual_cr=act_arr,entry=ent)
        else:
            seoul=tod(key,date);off=ktx_up_offset(lead['trn_no']);crdep=seoul-off
            cdw=dw.get((lead['trn_no'][2],'UP'),60.)
            t=m.Train('K'+lead['trn_no'],'KTX','UP',stops_override=('CR',),dwell_override_s={'CR':cdw},allowance_scenario='distance4')
            q=s.old.Request(t,m.candidate_routes('KTX','UP',t)[0],0.);g=s.geometry(q,cfg)
            dep=crdep
            if entry=='observed':
                if '청량리' not in a or not a['청량리'].get('trn_dptre_dt'):meta['observed-missing']+=1;continue
                dep=tod(a['청량리']['trn_dptre_dt'],date)
            q=replace(q,entry_s=dep-g.stops.get(0,0));dep_t[(t.id,'CR')]=dep
            refs[t.id]=dict(kind='KTX',direction='UP',ids='+'.join(ids),plan_seoul=seoul,plan_crdep=crdep,ys_after_crdep=off-360.,actual_seoul=tod(a['서울']['trn_arvl_dt'],date) if '서울' in a and a['서울'].get('trn_arvl_dt') else None,actual_crdep=tod(a['청량리']['trn_dptre_dt'],date) if '청량리' in a and a['청량리'].get('trn_dptre_dt') else None,entry=dep)
        reqs.append(q);meta[f'KTX-{d}']+=1
        if len(ids)>1:coupled.append(t.id);meta['coupled']+=1
    # freight (planned, daily)
    fr=list(csv.reader(open(OBS/'data'/'datagokr_files_20261201'/'15042241_화물열차 운행시간표.csv',encoding='cp949')))
    h=fr[0];ix={k:i for i,k in enumerate(h)};byno=collections.defaultdict(list)
    for r in fr[1:]:byno[r[ix['열차번호']]].append(r)
    sec=lambda v:int(v[:2])*3600+int(v[3:5])*60+int(v[6:8])
    for no,rows in sorted(byno.items()):
        cor=[r for r in rows if r[ix['역명']] in NM]
        if not {NM[r[ix['역명']]] for r in cor}>={'IC','SB','HN','OS','EB','WS'}:continue
        d='DN' if r_order(cor,ix)=='DN' else 'UP'
        crr=next(r for r in cor if r[ix['역명']]=='청량리');cdw=sec(crr[ix['출발시각']])-sec(crr[ix['도착시각']])
        t=m.Train('F'+no,'FRT',d,stops_override=('CR',),dwell_override_s={'CR':float(cdw)},allowance_scenario='distance4')
        q=s.old.Request(t,m.candidate_routes('FRT',d,t)[0],0.)
        for r in cor:
            st=NM[r[ix['역명']]];arr_t[(t.id,st)]=float(sec(r[ix['도착시각']]))
        if d=='DN':ent=float(sec(next(r for r in cor if r[ix['역명']]=='용산')[ix['출발시각']]))
        else:
            g=s.geometry(q,cfg);dep=float(sec(crr[ix['출발시각']]));ent=dep-g.stops.get(0,0);dep_t[(t.id,'CR')]=dep
        reqs.append(replace(q,entry_s=ent));meta[f'FRT-{d}']+=1
        refs[t.id]=dict(kind='FRT',direction=d,ids=no,plan_ys=float(sec(next(r for r in cor if r[ix['역명']]=='용산')[ix['도착시각']])),plan_cr_arr=float(sec(crr[ix['도착시각']])),plan_cr_dep=float(sec(crr[ix['출발시각']])),entry=ent)
    return reqs,refs,dep_t,arr_t,tuple(coupled),dict(meta)

# ---------------------------------------------------------------- Phase 2b: ITX/KTX timetable pacing profiles
KTX_UP_YS_AFTER_CRDEP=840.  # 2024 plan: Seoul arr - CR dep (1200) minus Seoul arr - YS pass (360)

def itx_profiles_2024():
    """Planned offsets from origin departure, per (direction, stop pattern): {station: (arr_off, dep_off)}.
    Source: 2024-10-31..11-06 reservation-system plan (actual_station_events.csv planned_* columns; PLAN, not actual).
    Mode over trains; ties -> first by count."""
    ev=[r for r in read(P/'actual_station_events.csv') if r['service']=='ITX']
    tr=collections.defaultdict(dict)
    for r in ev:tr[(r['date'],r['train_id'])][NM[r['station']]]=r
    cand=collections.defaultdict(list)
    for v in tr.values():
        d=next(iter(v.values()))['direction'];seq=ORDER if d=='DN' else ORDER[::-1]
        if seq[0] not in v or seq[-1] not in v:continue
        stops=[s for s in seq if s in (seq[0],seq[-1]) or v.get(s,{}).get('planned_timestamp_count')=='2']
        o=dt.datetime.fromisoformat(v[seq[0]]['planned_last'])
        prof=tuple((s,int((dt.datetime.fromisoformat(v[s]['planned_first'])-o).total_seconds()),int((dt.datetime.fromisoformat(v[s]['planned_last'])-o).total_seconds())) for s in stops[1:])
        cand[(d,'|'.join(stops))].append(prof)
    return {k:{s:(a,b) for s,a,b in collections.Counter(v).most_common(1)[0][0]} for k,v in cand.items()}

def itx_profiles_2026cal(months=('202609','202610')):
    """Sensitivity: medians of ACTUAL ITX stop times in calibration months (Sep-Oct 2026), never Nov."""
    rows=[]
    for name in ('info_용산_20260901_20261130.json','info_옥수_20260901_20261130.json','info_왕십리_20260901_20261130.json','info_청량리_20260901_20261130.json'):
        rows+=[r for r in korail_items(name) if r['mrnt_nm']=='경춘선' and r['run_ymd'][:6] in months]
    tr=collections.defaultdict(dict)
    for r in rows:tr[(r['run_ymd'],r['trn_no'])][r['trn_run_sn']]=r
    acc=collections.defaultdict(lambda:collections.defaultdict(list))
    P_=lambda v:dt.datetime.strptime(v[:19],'%Y-%m-%d %H:%M:%S')
    for v in tr.values():
        v=[v[k] for k in sorted(v,key=int)];names=[NM[x['stn_nm']] for x in v]
        if len(v)<2 or not v[0]['trn_dptre_dt']:continue
        d='DN' if v[0]['uppln_dn_se_cd']=='D' else 'UP';o=P_(v[0]['trn_dptre_dt'])
        for x in v[1:]:
            a=(P_(x['trn_arvl_dt'])-o).total_seconds() if x['trn_arvl_dt'] else None;b=(P_(x['trn_dptre_dt'])-o).total_seconds() if x['trn_dptre_dt'] else None
            acc[(d,'|'.join(names))][NM[x['stn_nm']]].append((a,b))
    out={}
    for k,st in acc.items():
        out[k]={s:(S.median([a for a,b in v if a is not None]),S.median([b for a,b in v if b is not None]) if any(b is not None for a,b in v) else None) for s,v in st.items()}
    return out

def r_order(cor,ix):
    i=[ORDER.index(NM[r[ix['역명']]]) for r in cor];return 'DN' if i[-1]>i[0] else 'UP'

if __name__=='__main__':
    if sys.argv[1]=='build-kric':build_kric(sys.argv[2])
