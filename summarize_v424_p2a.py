"""Aggregate Phase 2a runs (experiments_v424.py outputs) across dates."""
import glob,csv,collections,statistics as S,sys
from pathlib import Path
D=Path(sys.argv[1] if len(sys.argv)>1 else Path(__file__).parent.parent/'v424_work'/'p2a')
def read(p):
    with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))
summ=[r for f in sorted(glob.glob(str(D/'*_summary.csv'))) for r in read(f)]
order=['v423','kric','kric_ktx','kric_ktx_frt','kric_ktx_frt_yard','kric_ktx_frt_obsktx']
keys=['n_trains','n_ktx_requests','n_ktx_coupled','n_frt','violations','itx_solo_mae','itx_mixed_mae','itx_mixed_bias','itx_arr_mae','itx_mixed_minus_solo_arr','ktx_dn_n','ktx_dn_cr_arr_mae','ktx_dn_cr_arr_bias','ktx_up_seoul_est_mae','metro_plan_mae','metro_plan_bias','signal_hold_total','station_hold_total','request_wait_total','request_wait_caused_by_ktx_frt_on_others','yard_wait']
out=[]
for sc in order:
    rows=[r for r in summ if r['scenario']==sc]
    if not rows:continue
    o=dict(scenario=sc,dates=len(rows))
    for k in keys:
        v=[float(r[k]) for r in rows if r.get(k) not in (None,'')]
        o[k]=round(S.mean(v),2) if v else None
    out.append(o)
with open(D/'phase2a_by_scenario.csv','w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
for o in out:print(o)
# who blocks whom (sum over dates) for the full-traffic scenario
for sc in ('kric','kric_ktx_frt'):
    agg=collections.defaultdict(float);ep=collections.Counter()
    for f in glob.glob(str(D/f'*__{sc}_waits.csv')):
        for r in read(f):agg[(r['victim'],r['blocker'])]+=float(r['request_wait_s']);ep[(r['victim'],r['blocker'])]+=int(r['episodes'])
    rows=[dict(scenario=sc,victim=k[0],blocker=k[1],request_wait_s=round(v,1),episodes=ep[k]) for k,v in sorted(agg.items(),key=lambda kv:-kv[1])]
    with open(D/f'phase2a_waits_{sc}.csv','w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    print(sc,rows[:12])
