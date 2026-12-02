"""Phase 6 integrated validation: held-out Nov weekdays, 3 configurations vs observed exit delays.
Groups: class x direction x period (peak 07-09 & 17-19 h by planned time / off-peak). KS = max CDF distance."""
import glob,csv,collections,statistics as S
from pathlib import Path
W=Path(__file__).parent.parent/'v424_work'
def read(p):
    with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))
import sys
from delay_trace import DISRUPTED_DATES
CFG=[('p6_v423','v4.23-equiv'),('p6_v424','v4.24'),('p6_v424po','v4.24+pass/order')] if len(sys.argv)<2 else [(c,c) for c in sys.argv[1:]]
obs=read(W/'p5'/'observed_delays_2026.csv')
hour={(r['date'],r['train_no']):int(r['hour']) for r in obs}
peak=lambda h:'peak' if h in (7,8,17,18) else 'offpeak'
def tno(tid):return tid[1:] if tid.startswith('K') else tid.split('_')[-1]
def stats(v):
    if not v:return {}
    v=sorted(v);q=lambda p:v[min(len(v)-1,int(round(p*(len(v)-1))))]
    return dict(n=len(v),mean=round(S.mean(v),1),p50=q(.5),p90=q(.9),p95=q(.95),p99=q(.99),ge1m=round(sum(x>=60 for x in v)/len(v),3),ge3m=round(sum(x>=180 for x in v)/len(v),3),ge5m=round(sum(x>=300 for x in v)/len(v),3),ge10m=round(sum(x>=600 for x in v)/len(v),3))
def ks(a,b):
    if not a or not b:return None
    xs=sorted(set(a+b));a=sorted(a);b=sorted(b);import bisect
    return round(max(abs(bisect.bisect_right(a,x)/len(a)-bisect.bisect_right(b,x)/len(b)) for x in xs),3)
tr={}
for c,_ in CFG:
    rows=[]
    for f in glob.glob(str(W/c/'*_trace.csv')):
        date=Path(f).name.split('__')[0]
        if date in DISRUPTED_DATES:continue  # work-to-rule days: abnormal operation
        for r in read(f):
            if r['observable']=='True':rows.append(dict(r,date=date,hour=hour.get((date,tno(r['train_id'])))))
    tr[c]=rows
dates=sorted({r['date'] for r in tr[CFG[0][0]]})
out=[]
for cls,d in (('KTX','DN'),('KTX','UP'),('ITX','UP')):
    for per in ('all','peak','offpeak'):
        o=[float(r['exit_delay']) for r in obs if r['date'] in dates and r['cls']==cls and r['direction']==d and r['exit_delay']!='' and (per=='all' or peak(int(r['hour']))==per)]
        out.append(dict(cls=cls,direction=d,period=per,source='observed',**stats(o),ks=None))
        for c,lab in CFG:
            v=[float(r['exit_delay']) for r in tr[c] if r['kind']==cls and r['direction']==d and (per=='all' or (r['hour'] is not None and peak(r['hour'])==per))]
            out.append(dict(cls=cls,direction=d,period=per,source=lab,**stats(v),ks=ks(o,v)))
with open(W/('phase6_validation.csv' if len(sys.argv)<2 else 'phase6b_validation.csv'),'w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in out for k in r)));w.writeheader();w.writerows(out)
print('dates',dates)
for r in out:print(r['cls'],r['direction'],r['period'].ljust(7),r['source'][:16].ljust(16),'n',r.get('n'),'mean',r.get('mean'),'P90',r.get('p90'),'P95',r.get('p95'),'>=3m',r.get('ge3m'),'>=5m',r.get('ge5m'),'>=10m',r.get('ge10m'),'KS',r.get('ks'))
