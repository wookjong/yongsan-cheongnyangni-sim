"""v4.24 Phase 5: observed corridor entry/exit delays (2026-09-01..11-30, Korail actual vs plan).

Entry delay (exogenous to the corridor, measured before the train enters it):
  KTX DN   Seoul actual dep - Seoul planned dep                          (both observed/plan)
  ITX DN   Yongsan actual dep - Yongsan planned dep                      (both observed/plan)
  KTX UP   CR actual dep - (Seoul planned arr - official per-train CR->Seoul time, 2026-11 timetable)
  ITX UP   CR actual dep - (Yongsan planned arr - 2024 planned CR->YS)   (offset ESTIMATED, 2024 plan)
Exit delay (validation targets, include corridor-internal delay):
  KTX UP   Seoul actual arr - Seoul planned arr
  ITX UP   Yongsan actual arr - Yongsan planned arr
  KTX DN   CR actual arr - (Seoul planned dep + 1140 s)                  (offset ESTIMATED)
Minute resolution: every delay value carries +-60 s.
"""
import collections,datetime as dt,csv
from pathlib import Path
import inputs_v424 as iv

def _plan(name,key):
    out={}
    for r in iv.korail_items(name):
        if r['trn_no'][:3] in ('007','008','020'):out[(r['run_ymd'],r['trn_no'])]=iv.tod(r[key],r['run_ymd'])
    return out

def observed_delays():
    pd_seoul=_plan('plan_dep_서울_20260901_20261231.json','trn_plan_dptre_dt');pa_seoul=_plan('plan_arr_서울_20260901_20261231.json','trn_plan_arvl_dt')
    pd_ys=_plan('plan_dep_용산_20260901_20261231.json','trn_plan_dptre_dt');pa_ys=_plan('plan_arr_용산_20260901_20261231.json','trn_plan_arvl_dt')
    act=collections.defaultdict(dict)
    for name in ('info_서울_20260901_20261130.json','info_용산_20260901_20261130.json','info_청량리_20260901_20261130.json','info_옥수_20260901_20261130.json','info_왕십리_20260901_20261130.json'):
        for r in iv.korail_items(name):
            if r['trn_no'][:3] in ('007','008','020'):act[(r['run_ymd'],r['trn_no'])][r['stn_nm']]=r
    prof=iv.itx_profiles_2024()
    up_itx_off={k[1]:v['YS'][0] for k,v in prof.items() if k[0]=='UP' and 'YS' in v}  # CR dep -> YS arr, by pattern
    rows=[]
    for (d,no),a in act.items():
        cls='ITX' if no[:3]=='020' else 'KTX';wd=dt.date(int(d[:4]),int(d[4:6]),int(d[6:])).weekday()
        g=lambda st,k:iv.tod(a[st][k],d) if st in a and a[st].get(k) else None
        base=dict(date=d,train_no=no,cls=cls,weekday=wd)
        if cls=='KTX' and '서울' in a and '청량리' in a:
            if (d,no) in pd_seoul and g('서울','trn_dptre_dt') is not None:  # DN
                e=g('서울','trn_dptre_dt')-pd_seoul[(d,no)];x=(g('청량리','trn_arvl_dt')-(pd_seoul[(d,no)]+iv.KTX_DN_CR_AFTER_SEOUL)) if g('청량리','trn_arvl_dt') is not None else None
                rows.append(dict(base,direction='DN',hour=int(pd_seoul[(d,no)]//3600),entry_delay=e,exit_delay=x,exit_est=True))
            elif (d,no) in pa_seoul and g('청량리','trn_dptre_dt') is not None:  # UP
                e=g('청량리','trn_dptre_dt')-(pa_seoul[(d,no)]-iv.ktx_up_offset(no));x=(g('서울','trn_arvl_dt')-pa_seoul[(d,no)]) if g('서울','trn_arvl_dt') is not None else None
                rows.append(dict(base,direction='UP',hour=int(pa_seoul[(d,no)]//3600),entry_delay=e,exit_delay=x,exit_est=False))
        if cls=='ITX':
            if (d,no) in pd_ys and g('용산','trn_dptre_dt') is not None:
                pat='|'.join(c for c,n in (('YS','용산'),('OS','옥수'),('WS','왕십리'),('CR','청량리')) if n in a)
                rows.append(dict(base,direction='DN',pattern=pat,hour=int(pd_ys[(d,no)]//3600),entry_delay=g('용산','trn_dptre_dt')-pd_ys[(d,no)],exit_delay=None,exit_est=None))
            elif (d,no) in pa_ys and g('청량리','trn_dptre_dt') is not None and g('용산','trn_arvl_dt') is not None:
                pat='|'.join(c for c,n in (('CR','청량리'),('WS','왕십리'),('OS','옥수'),('YS','용산')) if n in a)
                off=up_itx_off.get(pat)
                if off is None:continue
                rows.append(dict(base,direction='UP',pattern=pat,hour=int(pa_ys[(d,no)]//3600),entry_delay=g('청량리','trn_dptre_dt')-(pa_ys[(d,no)]-off),exit_delay=g('용산','trn_arvl_dt')-pa_ys[(d,no)],exit_est=False))
    return rows

if __name__=='__main__':
    import statistics as S
    rows=observed_delays();out=Path(__file__).parent.parent/'v424_work'/'p5';out.mkdir(parents=True,exist_ok=True)
    with open(out/'observed_delays_2026.csv','w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
    def q(v,p):v=sorted(v);return v[int(p*(len(v)-1))]
    for cls in ('KTX','ITX'):
        for d in ('DN','UP'):
            for col in ('entry_delay','exit_delay'):
                v=[r[col] for r in rows if r['cls']==cls and r['direction']==d and r[col] is not None and r['weekday']<5]
                if not v:continue
                print(cls,d,col,'n',len(v),'mean',round(S.mean(v),1),'P50',q(v,.5),'P90',q(v,.9),'P95',q(v,.95),'>=3m',round(sum(x>=180 for x in v)/len(v),3),'>=5m',round(sum(x>=300 for x in v)/len(v),3),'<0',round(sum(x<0 for x in v)/len(v),3))
