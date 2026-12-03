"""v4.24 시간표 시뮬레이터 — 사용자 시간표 CSV 한 장을 넣으면 용산-청량리 구간 운행을 시뮬레이션한다.

  python simulate_timetable.py export 20261124 my_tt.csv        # 2026 평일 기준 시간표를 CSV로 꺼내기(편집용)
  python simulate_timetable.py run my_tt.csv --out ../v424_work/tt_my [옵션]

옵션 (run)
  --seed N      ITX·KTX에 9~10월 실측에서 뽑은 진입 지연을 넣는다(같은 N이면 같은 결과). 없으면 계획대로 진입
  --pass        서빙고 대피 허용(늦은 빠른 열차가 완행을 앞지름)
  --order S     계획 진입 순서 유지, 최대 S초 대기 (가설 규칙)
  --ktx-first H --order와 함께: 출발역에서도 계획상 앞선 KTX가 H초 안에 출발할 수 있으면 다른 열차가 첫 본선 블록을
                먼저 쓰지 않는다 (Phase 7d 가설, dispatch_policy.KTXFirstAtMerge)
  --rec F       ITX 회복률 0~1 (늦게 진입한 지연 중 F만큼 구간 안에서 줄임)
  --plot H1-H2  시간-거리 그림(예: 7-10)
  --seed-key K  지연 표본 난수 키(선택). p5_propagation과 같은 표본을 쓰려면 그 날짜(YYYYMMDD)
  --delays M    bootstrap(기본: 9~10월 실측 날짜 블록에서 ITX·KTX 진입 지연을 뽑음) / noise(모수 노이즈, noise_model.py:
                하루 계수 + 종별 진입 지연 + 정차역 추가 정차시간; noise_params.json, 광역 부분은 잠정값)
  --ktx-up-entry arrival(기본)/departure   noise일 때 KTX 상행 지연을 청량리 도착에 넣을지(출발은 모델이 정함) 출발에 넣을지
  --noise-scale S  노이즈 전체 배율(시나리오용, 기본 1)
  권장: --seed N --pass --order 900 --rec 0.25  (v4.24 검증 설정)

시간표 CSV (UTF-8 또는 CP949, 한 줄 = 한 열차가 한 역에서 갖는 시각)
  열차ID   아무 문자열, 열차마다 고유
  종별     완행 급행 완행용산 급행용산 수인분당 ITX KTX 화물  (또는 GJ GJX GJ_TERM GJX_TERM BD ITX KTX FRT)
  방향     하행(용산→청량리) / 상행  (또는 DN/UP)
  역       용산 이촌 서빙고 한남 옥수 응봉 왕십리 청량리 (또는 YS IC SB HN OS EB WS CR)
  도착     HH:MM[:SS] (24시 이후는 25:10처럼), 비워도 됨
  출발     HH:MM[:SS], 비워도 됨
  정차     정차 / 통과 (비우면 정차)
  중련     Y 이면 KTX 두 편성 연결 운행(선택)
  열차번호 코레일 열차번호(선택; --seed 지연 표본에서 같은 번호 열차를 찾는 데 씀)
규칙
  * 첫 줄 = 구간 진입: 정차역이면 도착(<출발일 때) 또는 출발−정차시간, 통과역이면 출발(없으면 도착) 시각에 진입
  * 도착 = 그 시각보다 일찍 도착하지 않음(속도 조절), 정차역 출발 = 그 시각 전에 출발하지 않음(마지막 역 제외)
  * 정차시간 = 출발−도착 (둘 다 있고 출발>도착일 때), 없으면 종별 기본값
  * 시간표는 고정 입력이다. 모델은 열차 순서나 시각을 바꾸지 않는다(--pass/--order는 관제 가설)
출력 (--out 폴더)
  trains.csv    열차별 계획/시뮬레이션 진입·진출, 진출 지연, 구간 내 지연과 그 원인 분해
  stations.csv  정차역별 계획/시뮬레이션 도착·출발과 차이
  waits.csv     피해 종별 × 차단 종별 진로 대기
  propagation.csv  3분 이상 늦게 진입한 열차가 뒤 열차에 준 손실
  summary.json  종별 지연 요약, 대피 횟수, 안전 제약 위반 수(0이어야 함)
  td.png        (--plot) 시간-거리 그림
"""
import sys,csv,json,argparse,collections,statistics as S
from pathlib import Path
from dataclasses import replace
import driving_simulator as s
from fixed_inputs import profile,m,P
import delay_trace as T
import dispatch_policy as DP

ORDER=list(m.STATIONS)
NAME2CODE={v[0]:k for k,v in m.STATIONS.items()};CODE2NAME={k:v[0] for k,v in m.STATIONS.items()}
TYPES={'완행':'GJ','급행':'GJX','완행용산':'GJ_TERM','급행용산':'GJX_TERM','수인분당':'BD','ITX':'ITX','KTX':'KTX','화물':'FRT'}
TYPE_LABEL={v:k for k,v in TYPES.items()}
for k in ('GJ','GJX','GJ_TERM','GJX_TERM','BD','ITX','KTX','FRT'):TYPES[k]=k
DIRS={'하행':'DN','상행':'UP','DN':'DN','UP':'UP'}
COLS={'열차ID':'train_id','종별':'type','방향':'direction','역':'station','도착':'arrival','출발':'departure','정차':'stop','중련':'coupled','열차번호':'train_no'}
HEADER=list(COLS)

class TimetableError(ValueError):pass

def parse_time(v):
    v=(v or '').strip()
    if not v:return None
    if ':' not in v:return float(v)
    p=[int(x) for x in v.split(':')]
    if len(p)==2:p.append(0)
    if len(p)!=3 or not (0<=p[1]<60 and 0<=p[2]<60):raise TimetableError(f'시각 형식 오류: {v!r} (HH:MM 또는 HH:MM:SS)')
    return float(p[0]*3600+p[1]*60+p[2])

def fmt_time(t):
    if t is None:return ''
    t=int(round(t));return f'{t//3600:02d}:{t%3600//60:02d}:{t%60:02d}'

def read_csv(path):
    raw=Path(path).read_bytes()
    for enc in ('utf-8-sig','cp949'):
        try:text=raw.decode(enc);break
        except UnicodeDecodeError:continue
    else:raise TimetableError('파일 인코딩을 읽을 수 없다 (UTF-8 또는 CP949로 저장)')
    rows=list(csv.DictReader(text.splitlines()))
    out=[]
    for i,r in enumerate(rows,start=2):
        r={COLS.get((k or '').strip(),(k or '').strip()):(v or '').strip() for k,v in r.items()}
        if not any(r.values()):continue
        r['_line']=i;out.append(r)
    return out

# ---------------------------------------------------------------- timetable -> trains
def load_timetable(path):
    """Returns ordered list of trains: dict(id,service,direction,rows=[dict(st,arr,dep,stop,line)],coupled,train_no)."""
    trains={};order=[]
    for r in read_csv(path):
        ln=r['_line']
        for k in ('train_id','type','direction','station'):
            if not r.get(k):raise TimetableError(f'{ln}행: {k} 값이 비어 있다')
        tid=r['train_id'];svc=TYPES.get(r['type']);d=DIRS.get(r['direction'].upper() if r['direction'].isascii() else r['direction'])
        if svc is None:raise TimetableError(f'{ln}행: 종별 {r["type"]!r}을 알 수 없다 ({", ".join(k for k in TYPES if not k.isascii())})')
        if d is None:raise TimetableError(f'{ln}행: 방향 {r["direction"]!r}은 하행/상행(DN/UP)이어야 한다')
        st=NAME2CODE.get(r['station'],r['station'] if r['station'] in CODE2NAME else None)
        if st is None:raise TimetableError(f'{ln}행: 역 {r["station"]!r}은 구간 밖이다 ({" ".join(NAME2CODE)})')
        stop=(r.get('stop') or '정차')
        if stop not in ('정차','통과','stop','pass'):raise TimetableError(f'{ln}행: 정차 값은 정차/통과')
        ev=dict(st=st,arr=parse_time(r.get('arrival')),dep=parse_time(r.get('departure')),stop=stop in ('정차','stop'),line=ln)
        if ev['arr'] is None and ev['dep'] is None:raise TimetableError(f'{ln}행: 도착·출발이 모두 비어 있다')
        if ev['arr'] is not None and ev['dep'] is not None and ev['dep']<ev['arr']:raise TimetableError(f'{ln}행: 출발이 도착보다 이르다')
        t=trains.get(tid)
        if t is None:
            t=trains[tid]=dict(id=tid,service=svc,direction=d,rows=[],coupled=False,train_no=None);order.append(tid)
        elif (t['service'],t['direction'])!=(svc,d):raise TimetableError(f'{ln}행: 열차 {tid}의 종별/방향이 앞 행과 다르다')
        if any(x['st']==st for x in t['rows']):raise TimetableError(f'{ln}행: 열차 {tid}에 역 {r["station"]}이 두 번 있다')
        t['rows'].append(ev)
        if (r.get('coupled') or '').upper() in ('Y','YES','1','TRUE','O'):t['coupled']=True
        if r.get('train_no'):t['train_no']=r['train_no']
    out=[]
    for tid in order:
        t=trains[tid];seq=ORDER if t['direction']=='DN' else ORDER[::-1]
        t['rows'].sort(key=lambda e:seq.index(e['st']));last=None
        for e in t['rows']:
            for v in (e['arr'],e['dep']):
                if v is None:continue
                if last is not None and v<last:raise TimetableError(f'{e["line"]}행: 열차 {tid} 시각이 운행 방향 순서로 줄어든다 ({fmt_time(v)})')
                last=v
        if t['coupled'] and t['service']!='KTX':raise TimetableError(f'열차 {tid}: 중련은 KTX만 가능')
        out.append(t)
    if not out:raise TimetableError('시간표에 열차가 없다')
    return out

def build(tt,cfg):
    """Engine requests + timetable targets. No exogenous delay here."""
    reqs=[];dep_t={};arr_t={};info={}
    for t in tt:
        tid=t['id'];rows=t['rows'];stops=tuple(e['st'] for e in rows if e['stop'])
        dwell={e['st']:e['dep']-e['arr'] for e in rows if e['stop'] and e['arr'] is not None and e['dep'] is not None and e['dep']>e['arr']}
        try:
            tr=m.Train(tid,t['service'],t['direction'],stops_override=stops,dwell_override_s=dwell,allowance_scenario='distance4')
            routes=m.candidate_routes(t['service'],t['direction'],tr)
        except ValueError as ex:raise TimetableError(f'열차 {tid}: 정차역이 이 종별의 운행 구간과 맞지 않는다 ({ex})')
        if not routes:
            raise TimetableError(f'열차 {tid}: 가능한 진로가 없다. 구간 안에서 시종착하는 종별(ITX, 완행용산, 수인분당)은 시종착역에 정차해야 한다')
        route=routes[1] if dwell.get('SB',0)>=120 and len(routes)>1 else routes[0]
        q=s.old.Request(tr,route,0.);g=s.geometry(q,cfg);f=rows[0]
        if f['stop']:entry=f['arr'] if f['arr'] is not None and f['dep'] is not None and f['arr']<f['dep'] else (f['dep'] if f['dep'] is not None else f['arr'])-g.stops.get(0,0)
        else:entry=f['dep'] if f['dep'] is not None else f['arr']
        reqs.append(replace(q,entry_s=entry))
        for i,e in enumerate(rows):
            if e['arr'] is not None:arr_t[(tid,e['st'])]=e['arr']
            if e['stop'] and e['dep'] is not None and i<len(rows)-1:dep_t[(tid,e['st'])]=e['dep']
        l=rows[-1];first_time=f['dep'] if f['dep'] is not None else f['arr']
        info[tid]=dict(type=t['service'],line=m.effective(tr).line,direction=t['direction'],train_no=t['train_no'],coupled=t['coupled'],
                       planned_entry=entry,order_key=entry if t['service']=='FRT' else first_time,
                       planned_exit=l['arr'] if l['arr'] is not None else l['dep'],exit_station=l['st'],exit_is_stop=l['stop'],rows=rows)
    return reqs,dep_t,arr_t,info

def apply_delays(reqs,dep_t,arr_t,info,seed,rec,key=None):
    """Exogenous entry delays (Sep-Oct day-block bootstrap) for ITX and KTX; same rules as p5_propagation."""
    if seed is None:return reqs,{}
    samp=T.EntryDelaySampler(T.load_observed(),int(seed),key);exo={};out=[]
    for q in reqs:
        tid=q.train.id;r=info[tid];e=0.
        if r['type'] in ('ITX','KTX'):
            no=r['train_no'] or ''.join(c for c in tid if c.isdigit()).zfill(5)
            e=samp.delay(r['type'],r['direction'],no,(r['rows'][0]['dep'] or r['rows'][0]['arr'])/3600)
            share=(1.-rec) if r['type']=='ITX' else 1.
            first=r['rows'][0]['st']
            for k in [k for k in arr_t if k[0]==tid]:arr_t[k]+=e*share
            for k in [k for k in dep_t if k[0]==tid]:dep_t[k]+=e if k[1]==first else e*share
            q=replace(q,entry_s=q.entry_s+e)
        exo[tid]=e;out.append(q)
    info['_calib_day']=samp.day
    return out,exo

KTX_MIN_DWELL_CR=120.   # Sep-Oct KTX UP dwell at CR: 5th percentile 120 s (late arrivals shorten dwell: 154 vs 201 s)
KTX_FLOOR_DWELL_CR=60.  # shortest observed KTX UP CR dwell (Sep-Nov, minute resolution); the departure target governs
METRO=('GJ','GJX','GJ_TERM','GJX_TERM','BD')

def apply_noise(reqs,dep_t,arr_t,info,seed,rec,params,ktx_up_source='arrival',scale=1.):
    """Parametric noise (noise_model.py): entry delays for every class with an enabled component and extra dwell at
    intermediate stops. Returns (requests, exo entry delays, {(train, station): extra dwell s})."""
    import noise_model as NM
    nz=NM.Noise(params,seed,scale);exo={};dwell={};out=[]
    for q in reqs:
        tid=q.train.id;r=info[tid];typ=r['type'];e=0.;first=r['rows'][0]['st']
        if typ in ('ITX','KTX'):
            e=nz.entry(typ,r['direction'],ktx_up_source,r['train_no'] or ''.join(c for c in tid if c.isdigit()).zfill(5))
            if typ=='KTX' and r['direction']=='UP' and ktx_up_source=='arrival' and r['rows'][0]['stop']:
                # delay is applied to the CR ARRIVAL; the planned CR departure stays a hold target and the dwell may
                # shrink to KTX_MIN_DWELL_CR, so any extra departure delay is produced by the model (corridor ahead)
                # Phase 7c (ktx_cr_dwell present): the departure target moves to planned + max(0, e + y) with y the
                # fitted dwell behaviour of late trains (they do not shorten the dwell), dwell floor KTX_FLOOR_DWELL_CR
                y=nz.cr_extra(e)
                d=dict(q.train.dwell_override_s)
                if y is None:d[first]=min(d.get(first,KTX_MIN_DWELL_CR),KTX_MIN_DWELL_CR)
                else:
                    late=max(0.,e+y);d[first]=min(d.get(first,KTX_FLOOR_DWELL_CR),KTX_FLOOR_DWELL_CR);dep_t[(tid,first)]+=late
                    # Phase 7d: downstream arrival (pacing) targets keep (1 - downstream_recovery) of the departure
                    # lateness; absent = 1 (old behaviour: a late KTX runs flat out and uses the plan slack)
                    keep=1.-params['ktx_cr_dwell'].get('downstream_recovery',1.)
                    for k in [k for k in arr_t if k[0]==tid and k[1]!=first]:arr_t[k]+=late*keep
                q=replace(q,train=replace(q.train,dwell_override_s=d))
            else:
                share=(1.-rec) if typ=='ITX' else 1.
                for k in [k for k in arr_t if k[0]==tid]:arr_t[k]+=e*share
                for k in [k for k in dep_t if k[0]==tid]:dep_t[k]+=e if k[1]==first else e*share
        elif typ in METRO:e=nz.entry(typ,r['direction'])   # metro: late entry, timetable targets unchanged (slack recovery)
        q=replace(q,entry_s=q.entry_s+e);exo[tid]=e;out.append(q)
        for row in r['rows'][1:-1]:
            if not row['stop']:continue
            t0=row['arr'] if row['arr'] is not None else row['dep']
            x=nz.dwell(tid,r['line'],row['st'],t0/3600)
            if x>0:dwell[(tid,row['st'])]=x
    info['_noise_day_factor']=round(nz.day,3)
    return out,exo,dwell

def disturbances_for(reqs,dwell):
    """(train, station) extra dwell -> engine key (train, stop track resource of the CURRENT route)."""
    if not dwell:return {}
    out={}
    for q in reqs:
        for rid in q.route:
            R=m.R[rid]
            if R.kind=='track' and (q.train.id,R.station) in dwell and R.station in m.effective(q.train).stops:out[(q.train.id,rid)]=dwell[(q.train.id,R.station)]
    return out

# ---------------------------------------------------------------- run
def simulate(path,out,seed=None,passing=False,order=None,rec=0.,plot=None,quiet=False,seed_key=None,delays='bootstrap',noise_params=None,ktx_up_source='arrival',noise_scale=1.,ktx_first=None):
    cfg=s.Config(**vars(profile('transfer_integrated_low',dt=2)))
    cfg=replace(cfg,timetable_mode='hold',driving_mode='refined',slack_fraction=1.,headway=m.HeadwayPolicy(fixed_s=120))
    tt=load_timetable(path)
    reqs,dep_t,arr_t,info=build(tt,cfg)
    dwell={}
    if seed is not None and delays=='noise':
        import noise_model as NM
        reqs,exo,dwell=apply_noise(reqs,dep_t,arr_t,info,seed if seed_key is None else f'{seed_key}|{seed}',rec,NM.load(noise_params),ktx_up_source,noise_scale)
    else:reqs,exo=apply_delays(reqs,dep_t,arr_t,info,seed,rec,seed_key)
    calib=info.pop('_calib_day',None);dayf=info.pop('_noise_day_factor',None)
    run=lambda r,c:s.run(r,c,disturbances=disturbances_for(r,dwell),record=True)
    coupled=tuple(tid for tid,r in info.items() if r['coupled'])
    cfg=replace(cfg,departure_targets=dep_t,arrival_targets=arr_t,coupled_train_ids=coupled)
    if order is not None:
        pl={tid:r['order_key'] for tid,r in info.items()}
        cfg=replace(cfg,dispatch_policy=DP.PlannedOrder(pl,horizon_s=float(order)) if ktx_first is None else DP.KTXFirstAtMerge(pl,horizon_s=float(order),ktx_h_s=float(ktx_first)))
    elif ktx_first is not None:raise TimetableError('--ktx-first는 --order와 함께 써야 합니다')
    passes=()
    if passing:
        lo=lambda st:m.effective(st.req.train).line
        res,passes,_=DP.apply_sb_passing(reqs,cfg,run,lo,m.candidate_routes)
    else:res=run(reqs,cfg)
    if res.status!='ok':raise RuntimeError(f'시뮬레이션 실패: {res.reason}')
    def exit_time(st):
        r=info[st.req.train.id]
        if r['exit_is_stop']:
            x=[v for v in st.stop_records.values() if v['station']==r['exit_station']]
            if x:return x[0]['arrival_s']
        return st.arrived
    planned_exit={tid:r['planned_exit'] for tid,r in info.items()}
    rows,edges=T.trace(res,exo,planned_exit,exit_time)
    states={st.req.train.id:st for st in res.states}
    trows=[]
    for r in rows:
        tid=r['train_id'];i=info[tid];st=states[tid]
        trows.append(dict(train_id=tid,type=TYPE_LABEL.get(i['type'],i['type']),direction='하행' if i['direction']=='DN' else '상행',
            planned_entry=fmt_time(i['planned_entry']),sim_entry=fmt_time(st.admitted),planned_exit=fmt_time(i['planned_exit']),sim_exit=fmt_time(exit_time(st)),
            exit_station=CODE2NAME[i['exit_station']],entry_delay_s=round(r['entry_delay'],1),exit_delay_s=r['exit_delay'],in_corridor_delay_s=r['endogenous'],
            request_wait_s=r['request_wait'],lost_stop_by_others_s=r['lost_stop_attributed'],other_loss_s=r['unattributed'],
            dwell_noise_s=round(sum(v for (a,_),v in dwell.items() if a==tid),1),signal_hold_s=round(st.signal_hold_s,1),station_hold_s=round(st.station_hold_s,1),timetable_hold_s=round(st.timetable_hold_s,1)))
    srows=[]
    for tid,i in info.items():
        st=states[tid];rec_by={v['station']:v for v in st.stop_records.values()}
        for e in i['rows']:
            if not e['stop']:continue
            v=rec_by.get(e['st'],{});sa=v.get('arrival_s');sd=v.get('departure_s')
            srows.append(dict(train_id=tid,station=CODE2NAME[e['st']],planned_arr=fmt_time(e['arr']),sim_arr=fmt_time(sa),arr_diff_s=None if sa is None or e['arr'] is None else round(sa-e['arr'],1),
                              planned_dep=fmt_time(e['dep']),sim_dep=fmt_time(sd),dep_diff_s=None if sd is None or e['dep'] is None else round(sd-e['dep'],1)))
    line={tid:i['line'] for tid,i in info.items()}
    pend={};wait=collections.defaultdict(float);nw=collections.Counter()
    for e in res.events:
        if e['event'] not in ('DENIED','GRANT'):continue
        key=e['train_id'],e['group'];p=pend.pop(key,None)
        if p is not None:
            k=(line.get(p['train_id'],'?'),line.get(p.get('blocker') or '',p.get('blocker') or 'none'),p['reason']);wait[k]+=e['time_s']-p['time_s'];nw[k]+=1
        if e['event']=='DENIED':pend[key]=e
    wrows=[dict(victim=k[0],blocker=k[1],reason=k[2],episodes=nw[k],request_wait_s=round(v,1)) for k,v in sorted(wait.items(),key=lambda kv:-kv[1])]
    prop=T.propagation(edges,exo)
    vb=collections.defaultdict(float)
    for (b,v),sec in edges.items():vb[(line.get(v,'?'),line.get(b,'?'))]+=sec
    by=collections.defaultdict(list)
    for r in trows:by[r['type']].append(r['exit_delay_s'])
    def q95(v):v=sorted(v);return v[min(len(v)-1,int(round(.95*(len(v)-1))))]
    summ=dict(timetable=str(path),n_trains=len(info),seed=seed,delays=None if seed is None else delays,calib_day=calib,noise_day_factor=dayf,
              ktx_up_entry=ktx_up_source if seed is not None and delays=='noise' else None,dwell_noise_total_s=round(sum(dwell.values()),1),passing=passing,order_s=order,ktx_first_s=ktx_first,itx_recovery=rec,
              passes=len(passes),violations=len(res.violations),
              exit_delay_by_type={k:dict(n=len(v),mean_s=round(S.mean(v),1),p95_s=q95(v),share_5min=round(sum(x>=300 for x in v)/len(v),3),share_10min=round(sum(x>=600 for x in v)/len(v),3)) for k,v in sorted(by.items())},
              lost_stop_by_victim_blocker={f'{a}<-{b}':round(v) for (a,b),v in sorted(vb.items(),key=lambda kv:-kv[1])[:10]})
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    for name,data in (('trains.csv',trows),('stations.csv',srows),('waits.csv',wrows),('propagation.csv',prop)):
        with open(out/name,'w',newline='',encoding='utf-8-sig') as f:
            if data:w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
    (out/'summary.json').write_text(json.dumps(summ,ensure_ascii=False,indent=1),encoding='utf-8')
    if plot:plot_td(res,info,out/'td.png',*[float(x)*3600 for x in plot.split('-')])
    if not quiet:
        print(f'열차 {len(info)}편, 안전 제약 위반 {len(res.violations)}건, 대피 {len(passes)}회'+(f', 외생 지연 보정일 {calib}' if calib else ''))
        for k,v in summ['exit_delay_by_type'].items():print(f'  {k:6s} n={v["n"]:3d}  진출 지연 평균 {v["mean_s"]:7.1f}초  P95 {v["p95_s"]:7.1f}초  5분+ {v["share_5min"]:.1%}')
        print(f'결과: {out}')
    return summ,res

def plot_td(res,info,path,lo,hi):
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams['font.family']=['Malgun Gothic','DejaVu Sans'];plt.rcParams['axes.unicode_minus']=False
    KM={k:v[1] for k,v in m.STATIONS.items()};COL={'GJ':'#9aa5b1','GJX':'#5b7083','BD':'#e0a458','ITX':'#2a9d8f','KTX':'#d1495b','FRT':'#6a4c93'}
    fig,ax=plt.subplots(figsize=(13,7.5));seen=set()
    for st in res.states:
        L=m.effective(st.req.train).line;sm=st.samples
        if not sm or sm[-1][0]<lo or sm[0][0]>hi:continue
        sv=m.effective(st.req.train);up=st.req.train.direction=='UP';Ln=st.length;big=L in ('ITX','KTX','FRT')
        k0,k1=(KM[sv.dest_dn],KM[sv.origin_dn]) if up else (KM[sv.origin_dn],KM[sv.dest_dn])  # route ends (BD runs WS-CR only)
        ax.plot([t/3600 for t,x,v,a in sm],[k0+(k1-k0)*x/Ln for t,x,v,a in sm],color=COL.get(L,'k'),lw=1.4 if big else .7,alpha=.95 if big else .6,label=None if L in seen else f'시뮬레이션 {L}');seen.add(L)
        for e in info[st.req.train.id]['rows']:
            for t in (e['arr'],e['dep']):
                if t is not None and lo<=t<=hi:ax.plot(t/3600,KM[e['st']],'.',color=COL.get(L,'k'),ms=3,alpha=.5)
    ax.set_xlim(lo/3600,hi/3600);ax.set_ylim(-.3,13.0);ax.set_yticks(list(KM.values()));ax.set_yticklabels([f'{CODE2NAME[k]} {v}km' for k,v in KM.items()])
    ax.set_xlabel('시각 (시)');ax.set_title('시간-거리 다이어그램 (선 = 시뮬레이션, 점 = 입력 시간표)');ax.grid(alpha=.3);ax.legend(loc='upper left',fontsize=8,ncol=3)
    fig.tight_layout();fig.savefig(path,dpi=130);plt.close(fig)

# ---------------------------------------------------------------- export the 2026 weekday baseline
def export(date,path):
    """Baseline timetable for a 2026 weekday (Sep 1 - Nov 30): metro = KRIC weekday plan, KTX/freight/ITX = that
    date's Korail plan with the same derived station times p5_propagation uses. Edit it, then `run` it."""
    import inputs_v424 as iv
    sys_argv=sys.argv;sys.argv=sys.argv[:1]
    try:import p5_propagation as P5
    finally:sys.argv=sys_argv
    cfg=s.Config(**vars(profile('transfer_integrated_low',dt=2)))
    cfg=replace(cfg,timetable_mode='hold',driving_mode='refined',slack_fraction=1.,headway=m.HeadwayPolicy(fixed_s=120))
    out=[]
    def add(tid,svc,d,st,a,dp,stop,coupled='',no=''):
        out.append({'열차ID':tid,'종별':TYPE_LABEL[svc],'방향':'하행' if d=='DN' else '상행','역':CODE2NAME[st],'도착':fmt_time(a),'출발':fmt_time(dp),'정차':'정차' if stop else '통과','중련':coupled,'열차번호':no})
    with open(P/'train_inputs.csv',encoding='utf-8-sig') as f:svc={r['train_id']:r['service'] for r in csv.DictReader(f) if r['era']==iv.ERA and r['day']=='평일'}
    with open(P/'station_events.csv',encoding='utf-8-sig') as f:evs=list(csv.DictReader(f))
    for r in evs:
        if r['era']!=iv.ERA or r['day']!='평일':continue
        a=float(r['arrival_s']) if r['arrival_s'] else None;d=float(r['departure_s']) if r['departure_s'] else None
        add(r['train_id'],svc[r['train_id']],r['direction'],r['station'],a,d,r['event_type']=='stop')
    xr,xref,xd,xa,coupled,meta=iv.intercity_2026(date,cfg,'planned',m,s)
    for q in xr:
        tid=q.train.id;r=xref[tid];d=r['direction'];c='Y' if tid in coupled else '';no=r['ids'].split('+')[0]
        dw=q.train.dwell_override_s.get('CR',60.)
        if r['kind']=='KTX':
            if d=='DN':add(tid,'KTX','DN','YS',None,q.entry_s,False,c,no);add(tid,'KTX','DN','CR',xa[(tid,'CR')],xa[(tid,'CR')]+dw,True,c,no)
            else:add(tid,'KTX','UP','CR',xd[(tid,'CR')]-dw,xd[(tid,'CR')],True,c,no);add(tid,'KTX','UP','YS',xa[(tid,'YS')] if (tid,'YS') in xa else xd[(tid,'CR')]+r.get('ys_after_crdep',iv.KTX_UP_YS_AFTER_CRDEP),None,False,c,no)
        else:
            seq=ORDER if d=='DN' else ORDER[::-1]
            for st in [x for x in seq if (tid,x) in xa]:
                if st=='CR':add(tid,'FRT',d,'CR',xa[(tid,'CR')],r['plan_cr_dep'],True,'',no)
                elif st=='YS' and d=='DN':add(tid,'FRT',d,'YS',xa[(tid,'YS')],q.entry_s,False,'',no)
                else:add(tid,'FRT',d,st,xa[(tid,st)],None,False,'',no)
    for it in P5.itx_planned(date,cfg):
        tid='P_ITX_'+it['no'];d=it['direction'];stops=it['pattern'].split('|');o=it['plan_origin']
        add(tid,'ITX',d,stops[0],None,o,True,'',it['no'])
        for st in stops[1:]:
            a,b=it['profile'][st];add(tid,'ITX',d,st,o+a,o+b if st!=stops[-1] else None,True,'',it['no'])
    if not any(r['종별'] in ('ITX','KTX') for r in out):
        print(f'경고: {date}의 코레일 계획(ITX/KTX/화물)이 수집 자료에 없습니다(2026-09-01~11-30만 있음). 광역 열차만 내보냅니다.',file=sys.stderr)
    with open(path,'w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=HEADER);w.writeheader();w.writerows(out)
    print(f'{date} 기준 시간표 {len({r["열차ID"] for r in out})}편, {len(out)}행 → {path}')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter);sub=ap.add_subparsers(dest='cmd',required=True)
    e=sub.add_parser('export');e.add_argument('date');e.add_argument('csv')
    r=sub.add_parser('run');r.add_argument('csv');r.add_argument('--out',default=None);r.add_argument('--seed',type=int);r.add_argument('--pass',dest='passing',action='store_true')
    r.add_argument('--order',type=float);r.add_argument('--rec',type=float,default=0.);r.add_argument('--plot');r.add_argument('--seed-key')
    r.add_argument('--delays',choices=('bootstrap','noise'),default='bootstrap');r.add_argument('--noise-params');r.add_argument('--noise-scale',type=float,default=1.)
    r.add_argument('--ktx-up-entry',choices=('arrival','departure'),default='arrival');r.add_argument('--ktx-first',type=float)
    a=ap.parse_args()
    try:
        if a.cmd=='export':export(a.date,a.csv)
        else:
            if not 0<=a.rec<=1:raise TimetableError('--rec는 0~1')
            simulate(a.csv,a.out or str(P.parent/'v424_work'/('tt_'+Path(a.csv).stem)),a.seed,a.passing,a.order,a.rec,a.plot,seed_key=a.seed_key,delays=a.delays,noise_params=a.noise_params,ktx_up_source=a.ktx_up_entry,noise_scale=a.noise_scale,ktx_first=a.ktx_first)
    except TimetableError as ex:sys.exit(f'시간표 오류: {ex}')
