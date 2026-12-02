"""Phase 5 aggregation: simulated vs observed exit delays and corridor-internal increments (same Nov dates)."""
import glob,csv,collections,statistics as S,json,sys
from pathlib import Path
D=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent.parent/'v424_work'/'p5'
OBS=Path(__file__).parent.parent/'v424_work'/'p5'/'observed_delays_2026.csv'
def read(p):
    with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def stats(v):
    if not v:return {}
    v=sorted(v);q=lambda p:v[min(len(v)-1,int(round(p*(len(v)-1))))]
    return dict(n=len(v),mean=round(S.mean(v),1),sd=round(S.pstdev(v),1),p50=q(.5),p90=q(.9),p95=q(.95),p99=q(.99),ge1m=round(sum(x>=60 for x in v)/len(v),3),ge3m=round(sum(x>=180 for x in v)/len(v),3),ge5m=round(sum(x>=300 for x in v)/len(v),3),ge10m=round(sum(x>=600 for x in v)/len(v),3))
traces=collections.defaultdict(list)
for f in glob.glob(str(D/'*__seed*_trace.csv')):
    date,seed=Path(f).name.split('__seed');seed=seed.split('_trace')[0]
    for r in read(f):traces['none' if seed=='none' else 'exo'].append(dict(r,date=date))
dates=sorted({r['date'] for r in traces['exo']})
obs=[r for r in read(OBS) if r['date'] in dates and r['exit_delay']!='']
out=[]
for cls,d in (('KTX','DN'),('KTX','UP'),('ITX','UP')):
    o=[r for r in obs if r['cls']==cls and r['direction']==d]
    for label,rows in (('observed',None),('sim_exogenous',traces['exo']),('sim_no_exogenous',traces['none'])):
        if rows is None:ex=[float(r['exit_delay']) for r in o];inc=[float(r['exit_delay'])-float(r['entry_delay']) for r in o]
        else:
            sub=[r for r in rows if r['kind']==cls and r['direction']==d and r['observable']=='True']
            ex=[float(r['exit_delay']) for r in sub];inc=[float(r['endogenous']) for r in sub]
        out.append(dict(cls=cls,direction=d,source=label,metric='exit_delay',**stats(ex)));out.append(dict(cls=cls,direction=d,source=label,metric='internal_increment',**stats(inc)))
with open(D/'phase5_exit_delay_comparison.csv','w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in out for k in r)));w.writeheader();w.writerows(out)
for r in out:print(r)
# decomposition of simulated endogenous delay (all traced intercity, exogenous runs)
ex=traces['exo']
print('decomposition (exo runs, all traced intercity): endogenous mean',round(S.mean(float(r['endogenous']) for r in ex),1),'attributed stop',round(S.mean(float(r['lost_stop_attributed']) for r in ex),1),'unattributed',round(S.mean(float(r['unattributed']) for r in ex),1),'request wait',round(S.mean(float(r['request_wait']) for r in ex),1))
props=[r for f in glob.glob(str(D/'*_propagation.csv')) for r in read(f)]
if props:print('propagation roots',len(props),'mean affected',round(S.mean(float(p['affected']) for p in props),2),'share roots affecting >=1',round(sum(float(p['affected'])>0 for p in props)/len(props),3),'mean amplification',round(S.mean(float(p['amplification']) for p in props),3),'max depth',max(int(p['depth']) for p in props))
