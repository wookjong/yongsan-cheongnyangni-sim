"""Fit EB–WS targets on Nov 1–3; compare previously inspected Nov 4–6 holdout.
Station dwell is an empirical total stop-to-ready floor, separately evaluated.
"""
from pathlib import Path
from functools import lru_cache
from dataclasses import replace
import pandas as pd,numpy as np,json
import integrated_simulator as sim
from integrated_profiles import profile
m=sim.m;P=Path(__file__).parent
NAMES=[m.STATIONS[x][0] for x in m.ORDER];codes=dict(zip(NAMES,m.ORDER));keys=['date','train_id','service','direction','stops']
p=pd.read_csv(P/'corridor_comparison.csv',dtype={'train_id':str});p=p[p.date.between('2024-11-01','2024-11-06')].copy();p['split']=np.where(p.date<='2024-11-03','fit','holdout')
s=pd.read_csv(P/'segment_comparison.csv',dtype={'train_id':str}).merge(p[keys+['split']],on=keys,validate='many_to_one');s['section']=s.apply(lambda r:'–'.join(sorted([r.from_station,r.to_station],key=NAMES.index)),axis=1)
eb=s[s.section=='응봉–왕십리'].copy();ws=s[s.section=='왕십리–청량리'].copy();assert len(eb)==len(ws)==len(p)==446
@lru_cache(None)
def times(service,direction,stops,targets,floors,planned_cr=None):
    t=m.Train('solo',service,direction,stops_override=tuple(codes[x] for x in stops.split('|')),allowance_scenario='distance4',dwell_override_s={'CR':planned_cr} if planned_cr is not None else {})
    q=sim.old.Request(t,m.candidate_routes(service,direction,t)[0],0)
    cfg=profile('reference',eb_targets=targets,dwell_floors=floors)
    r=sim.run([q],cfg,record=True);assert r.status=='ok' and not r.violations
    st=r.states[0];d={};dw={}
    for e in r.events:
        if e['event']=='FRONT_ENTER' and m.R[e['resource']].kind=='track':
            name=m.STATIONS[m.R[e['resource']].station][0];d[name]=[e['time_s'],e['time_s']]
    for v in st.stop_records.values():
        name=m.STATIONS[v['station']][0];d[name]=[v['arrival_s'],v['departure_s']];dw[name]=v['required_s']
    d[NAMES[0 if direction=='DN' else -1]][1]=st.departure;d[NAMES[-1 if direction=='DN' else 0]][0]=st.arrived
    return d,dw

def pred(df,targets=(),floors=()):
    def one(r):
        d,_=times(r.service,r.direction,r.stops,targets,floors);return d[r.to_station][0]-d[r.from_station][1]
    return df.apply(one,axis=1)

def combined(a,b):
    z=a.merge(b[keys+['observed_s','planned_s','prediction_s']],on=keys,suffixes=('','_b'),validate='one_to_one')
    for c in ('observed_s','planned_s','prediction_s'):z[c]+=z.pop(c+'_b')
    z['section']='응봉–청량리(정차 제외)';return z

def loss(z):
    e=z.observed_s-z.prediction_s;return np.maximum(.1*e,-.9*e).groupby([z.service,z.direction,z.section]).mean().mean()

def main():
    fit=eb[eb.split=='fit'];w=ws[ws.split=='fit'];grid=[]
    for ext in (400,800,1400):
        for cap in (None,40,45,50,55,60,65,70,80):
            tar=tuple((l,d,cap,ext) for l in ('ITX','KTX') for d in ('DN','UP')) if cap else ()
            a=fit.assign(prediction_s=pred(fit,tar));b=w.assign(prediction_s=pred(w,tar));z=pd.concat([a,combined(a,b)])
            grid.append(dict(extent_m=ext,cap_kmh=cap or 0,loss=loss(z),dn_loss=loss(z[z.direction=='DN']),up_loss=loss(z[z.direction=='UP'])))
        print('grid',ext,flush=True)
    g=pd.DataFrame(grid);g['tie']=g.cap_kmh.replace(0,999);g.to_csv(P/'eb_grid.csv',index=False)
    pick=g.sort_values(['loss','tie','extent_m'],ascending=[True,False,True]).iloc[0];cap=int(pick.cap_kmh);ext=int(pick.extent_m)
    targets=tuple((l,d,cap,ext) for l in ('ITX','KTX') for d in ('DN','UP')) if cap else ()
    (P/'eb_selected.json').write_text(json.dumps(dict(targets=targets,transfer=[(d,cap,ext) for d in ('DN','UP')] if cap else [],selection='fit-only shared cap, equally weighted class/direction/section pinball loss'),indent=2))
    rows=[]
    for name in ('reference','approach','dwell_low','dwell_typical','integrated_low','integrated_typical'):
        cfg=profile(name);a=eb.assign(prediction_s=pred(eb,cfg.eb_targets,cfg.dwell_floors));b=ws.assign(prediction_s=pred(ws,cfg.eb_targets,cfg.dwell_floors));c=p.assign(section='용산–청량리',prediction_s=pred(p,cfg.eb_targets,cfg.dwell_floors))
        z=pd.concat([a,b,combined(a,b),c]);z['scenario']=name;z['error_s']=z.prediction_s-z.observed_s;rows.append(z[keys+['split','section','scenario','observed_s','planned_s','prediction_s','error_s']])
    z=pd.concat(rows);z.to_csv(P/'integrated_predictions.csv',index=False,encoding='utf-8-sig');z['ae']=z.error_s.abs();summary=z.groupby(['scenario','split','section']).agg(n=('ae','size'),actual=('observed_s','mean'),model=('prediction_s','mean'),bias=('error_s','mean'),mae=('ae','mean')).reset_index();summary.to_csv(P/'integrated_summary.csv',index=False,encoding='utf-8-sig');print(summary[summary.split=='holdout'].round(2).to_string(index=False))
    # Evaluate dwell independently, using each observed planned dwell, not fixed 120 for all KTX.
    dw=pd.read_csv(P/'dwell_estimates.csv',dtype={'train_id':str});dw=dw[dw.date.between('2024-11-01','2024-11-06')].copy();dw['split']=np.where(dw.date<='2024-11-03','fit','holdout');rows=[]
    for name in ('reference','dwell_low','dwell_typical'):
        cfg=profile(name);z=dw.copy();floor={(l,st):sec for l,st,sec in cfg.dwell_floors};z['prediction_s']=[max(v,floor.get((l,codes[st]),0)) for l,st,v in zip(z.service,z.station,z.planned_s)];z['scenario']=name;z['error_s']=z.prediction_s-z.observed_s;rows.append(z)
    z=pd.concat(rows);z.to_csv(P/'dwell_predictions_v4_15.csv',index=False,encoding='utf-8-sig');z['ae']=z.error_s.abs();d=z.groupby(['scenario','split','service','station']).agg(n=('ae','size'),actual=('observed_s','mean'),planned=('planned_s','mean'),model=('prediction_s','mean'),bias=('error_s','mean'),mae=('ae','mean')).reset_index();d.to_csv(P/'dwell_summary_v4_15.csv',index=False,encoding='utf-8-sig');print(d[d.split=='holdout'].round(2).to_string(index=False))
if __name__=='__main__':main()
