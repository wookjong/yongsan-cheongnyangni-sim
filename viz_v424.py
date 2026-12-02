"""v4.24 Phase 6 figures (matplotlib). Writes PNGs to reports/figures/.

  python viz_v424.py all
Figures
  td_<date>.png        time-distance diagram, 07:00-10:00: simulated trajectories (v4.24 reference, observed ITX
                       departures = conditional replay) + observed ITX/KTX station times (Korail, minute resolution)
  delay_cdf.png        exit-delay CDFs: observed vs v4.23-equivalent vs v4.24 vs v4.24+rules (Phase 6 held-out days)
  heatmap_<date>.png   authority-request wait by corridor segment x hour (model diagnostic, not observed)
  blockers.png         lost stop time by victim class <- blocker class (Phase 6 v4.24 runs)
"""
import sys,csv,glob,json,collections,statistics as S,datetime as dt
from pathlib import Path
import matplotlib;matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.rcParams['font.family']=['Malgun Gothic','DejaVu Sans'];plt.rcParams['axes.unicode_minus']=False
P=Path(__file__).parent;W=P.parent/'v424_work';FIG=P/'reports'/'figures';FIG.mkdir(parents=True,exist_ok=True)
KM={'YS':0.,'IC':1.9,'SB':3.6,'HN':5.5,'OS':7.1,'EB':8.9,'WS':10.3,'CR':12.7}
COL={'GJ':'#9aa5b1','GJX':'#5b7083','BD':'#e0a458','ITX':'#2a9d8f','KTX':'#d1495b','FRT':'#6a4c93'}

def capture_run(date,scenario):
    import experiments_v424 as X,driving_simulator as s
    cap=[];orig=X.s.run
    def wrap(r,c,record=False,**kw):
        res=orig(r,c,record=record,**kw)
        if record:cap.append(res)
        return res
    X.s.run=wrap
    X.run(date,scenario,str(W/'p6_viz'))
    X.s.run=orig
    return cap[-1]

def td(date='20261124',scenario='kric_ktx_frt_pace_h120',lo=7*3600,hi=10*3600):
    import fixed_inputs as F,inputs_v424 as iv
    res=capture_run(date,scenario);m=F.m
    fig,ax=plt.subplots(figsize=(13,7.5));seen=set()
    for st in res.states:
        L=m.effective(st.req.train).line;sm=st.samples
        if not sm or sm[-1][0]<lo or sm[0][0]>hi:continue
        up=st.req.train.direction=='UP';Ln=st.length
        xs=[t/3600 for t,x,v,a in sm];ys=[(12.7*(1-x/Ln)) if up else 12.7*x/Ln for t,x,v,a in sm]
        ax.plot(xs,ys,color=COL.get(L,'k'),lw=1.4 if L in ('ITX','KTX','FRT') else .7,alpha=.95 if L in ('ITX','KTX','FRT') else .6,label=None if L in seen else f'시뮬레이션 {L}');seen.add(L)
    # observed Korail station times (minute)
    obs=collections.defaultdict(list)
    for stn,code in (('용산','YS'),('옥수','OS'),('왕십리','WS'),('청량리','CR')):
        for r in iv.korail_items(f'info_{stn}_20260901_20261130.json'):
            if r['run_ymd']!=date or r['trn_no'][:3] not in ('020','007','008'):continue
            for k in ('trn_arvl_dt','trn_dptre_dt'):
                if r.get(k):
                    t=iv.tod(r[k],date)
                    if lo<=t<=hi:obs['ITX' if r['trn_no'][:3]=='020' else 'KTX'].append((t/3600,KM[code]))
    for L,pts in obs.items():
        ax.scatter([p[0] for p in pts],[p[1] for p in pts],s=22,marker='o',facecolors='none',edgecolors=COL[L],linewidths=1.3,label=f'실측 {L} 역 시각(분 단위)')
    ax.set_xlim(lo/3600,hi/3600);ax.set_ylim(-.3,13.0);ax.set_yticks(list(KM.values()));ax.set_yticklabels([f'{k} {v}km' for k,v in KM.items()])
    ax.set_xlabel('시각 (시)');ax.set_title(f'시간-거리 다이어그램 {date} {lo//3600:02d}:00–{hi//3600:02d}:00 — v4.24 기준(조건부: ITX 실제 출발)')
    ax.grid(alpha=.3);ax.legend(loc='upper left',fontsize=8,ncol=2);fig.tight_layout();fig.savefig(FIG/f'td_{date}.png',dpi=130);plt.close(fig)
    # heatmap from the same run: request wait by segment x hour (diagnostic)
    pend={};agg=collections.defaultdict(float)
    for e in res.events:
        if e['event'] not in ('DENIED','GRANT'):continue
        k=(e['train_id'],e['group']);p=pend.pop(k,None)
        if p is not None:
            seg=str(p.get('requested_resource') or '').split(':')[0]
            if '>' in seg:agg[(seg,int(p['time_s']//3600))]+=e['time_s']-p['time_s']
        if e['event']=='DENIED':pend[k]=e
    segs=['YS>IC','IC>SB','SB>HN','HN>OS','OS>EB','EB>WS','WS>CR','CR>WS','WS>EB','EB>OS','OS>HN','HN>SB','SB>IC','IC>YS']
    segs=[x for x in segs if any(k[0]==x for k in agg)];hours=list(range(5,25))
    import numpy as np
    Z=np.array([[agg.get((sg,h),0)/60 for h in hours] for sg in segs])
    fig,ax=plt.subplots(figsize=(12,5.5));im=ax.imshow(Z,aspect='auto',cmap='Reds')
    ax.set_yticks(range(len(segs)));ax.set_yticklabels(segs);ax.set_xticks(range(len(hours)));ax.set_xticklabels(hours)
    ax.set_xlabel('시각 (시)');ax.set_title(f'진로 승인 대기(분) — 구간×시간대, {date} v4.24 기준 (모델 내부 진단, 실측 아님)');fig.colorbar(im,ax=ax,label='분')
    fig.tight_layout();fig.savefig(FIG/f'heatmap_{date}.png',dpi=130);plt.close(fig)

def read(p):
    with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))

def cdf():
    obs=read(W/'p5'/'observed_delays_2026.csv')
    cfgs=[('p6c_v423','v4.23 상당'),('p6c_v424','v4.24 기준'),('p6c_po900','v4.24 + 대피·순서(900초)'),('p6d_po900_rec0.25','+ ITX 회복 0.25')]
    from delay_trace import DISRUPTED_DATES
    tr={c:[r for f in glob.glob(str(W/c/'*_trace.csv')) if Path(f).name.split('__')[0] not in DISRUPTED_DATES for r in read(f)] for c,_ in cfgs}
    from delay_trace import DISRUPTED_DATES
    dates={Path(f).name.split('__')[0] for f in glob.glob(str(W/'p6c_v424'/'*_trace.csv'))}-DISRUPTED_DATES
    fig,axs=plt.subplots(1,3,figsize=(15,4.6))
    for ax,(cls,d) in zip(axs,(('KTX','DN'),('KTX','UP'),('ITX','UP'))):
        o=sorted(float(r['exit_delay']) for r in obs if r['date'] in dates and r['cls']==cls and r['direction']==d and r['exit_delay']!='')
        ax.step(o,[i/len(o) for i in range(1,len(o)+1)],color='k',lw=2,label=f'실측 (n={len(o)})')
        for (c,lab),colr in zip(cfgs,('#bbbbbb','#2a9d8f','#d1495b','#3d5a80')):
            v=sorted(float(r['exit_delay']) for r in tr[c] if r['kind']==cls and r['direction']==d and r['observable']=='True')
            if v:ax.step(v,[i/len(v) for i in range(1,len(v)+1)],color=colr,lw=1.5,label=f'{lab} (n={len(v)})')
        ax.set_xlim(-180,900);ax.set_title(f'{cls} {d} 진출 지연 누적분포');ax.set_xlabel('지연 (초)');ax.grid(alpha=.3);ax.legend(fontsize=8,loc='lower right')
    fig.suptitle('Phase 6 검증일(11월 평일 8일, 준법투쟁 11/26·27 제외) — 계획 진입 + 외생 진입 지연(9~10월 날짜 블록)',fontsize=11);fig.tight_layout();fig.savefig(FIG/'delay_cdf.png',dpi=130);plt.close(fig)

def blockers():
    agg=collections.Counter()
    from delay_trace import DISRUPTED_DATES
    for f in glob.glob(str(W/'p6c_v424'/'logs'/'*.log')):
        if Path(f).name[:8] in DISRUPTED_DATES:continue
        for l in open(f,encoding='utf-8',errors='replace'):
            if l.startswith('P5RESULT'):
                for k,v in json.loads(l[9:])['lost_by_victim_blocker'].items():agg[k]+=v
    items=agg.most_common(10)
    fig,ax=plt.subplots(figsize=(9,4.5));ax.barh([k for k,v in items][::-1],[v/60 for k,v in items][::-1],color='#2a9d8f')
    ax.set_xlabel('정지 손실 시간 합계 (분)');ax.set_title('누가 누구를 세웠나 (피해 ← 차단), Phase 6 v4.24 기준 16회 합계(준법투쟁일 제외)');ax.grid(alpha=.3,axis='x')
    fig.tight_layout();fig.savefig(FIG/'blockers.png',dpi=130);plt.close(fig)

if __name__=='__main__':
    w=sys.argv[1] if len(sys.argv)>1 else 'all'
    if w in ('all','td'):td()
    if w in ('all','cdf'):cdf()
    if w in ('all','blockers'):blockers()
    print('figures in',FIG)
