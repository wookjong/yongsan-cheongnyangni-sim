"""Fit normal operating target on Nov 1–3 only; test Nov 4–6. Not a true speed limit."""
from pathlib import Path
import pandas as pd
import numpy as np
import calibrated_simulator as sim
from functools import lru_cache
m=sim.m
NAMES=[m.STATIONS[x][0] for x in m.ORDER]; codes=dict(zip(NAMES,m.ORDER))
P=Path(__file__).parent
p=pd.read_csv(P/'corridor_comparison.csv',dtype={'train_id':str}); s=pd.read_csv(P/'segment_comparison.csv',dtype={'train_id':str})
keys=['date','train_id','service','direction','stops']
s=s.merge(p[keys],on=keys); s=s[s.date.between('2024-11-01','2024-11-06')].copy()
s['split']=np.where(s.date<='2024-11-03','fit','holdout')
s['section']=s.apply(lambda r:'–'.join(sorted([r.from_station,r.to_station],key=NAMES.index)),axis=1)
y=s[s.section.isin(['용산–이촌','이촌–서빙고'])].copy()
z=y.groupby(keys+['split']).agg(observed_s=('observed_s','sum'),planned_s=('planned_s','sum'),model_s=('model_s','sum'),n=('section','size')).reset_index(); z=z[z.n==2].copy()
assert len(z)==len(p)-1
@lru_cache(None)
def model(service,direction,stops,cap,extent):
    t=m.Train('solo',service,direction,stops_override=tuple(codes[x] for x in stops.split('|')),allowance_scenario='distance4')
    q=sim.old.Request(t,m.candidate_routes(service,direction,t)[0],0)
    r=sim.run([q],sim.Config(yongsan_target_kmh=cap,yongsan_target_extent_m=extent),record=True)
    if r.status!='ok' or r.violations:raise RuntimeError((service,direction,stops,cap,extent,r.status,r.violations))
    st=r.states[0]; times={}
    for e in r.events:
        if e['event']=='FRONT_ENTER' and m.R[e['resource']].kind=='track':
            name=m.STATIONS[m.R[e['resource']].station][0];times[name]=[e['time_s'],e['time_s']]
    for v in st.stop_records.values():times[m.STATIONS[v['station']][0]]=[v['arrival_s'],v['departure_s']]
    times[NAMES[0 if direction=='DN' else -1]][1]=st.departure
    times[NAMES[-1 if direction=='DN' else 0]][0]=st.arrived
    return times

def predict(row,cap,extent,a,b):
    times=model(row.service,row.direction,row.stops,cap,extent)
    if row.direction=='UP':a,b=b,a
    return times[b][0]-times[a][1]

def attach(df,cap,extent,a,b):return df.apply(lambda r:predict(r,cap,extent,a,b),axis=1)
# q=.1 pinball loss, equal weight for four service/direction groups.
fit=z[z.split=='fit'].copy(); results=[]
for extent in [800.,1900.]:
    for cap in [None,*range(20,91,5)]:
        pred=attach(fit,cap,extent,'용산','서빙고'); residual=fit.observed_s-pred
        loss=np.maximum(.1*residual,-.9*residual)
        group_loss=loss.groupby([fit.service,fit.direction]).mean().mean()
        results.append(dict(extent_m=extent,target_kmh=cap if cap is not None else 0,fit_quantile_loss=group_loss,fit_mae=(residual.abs()).mean(),fit_mean_prediction=pred.mean()))
    print('done',extent,flush=True)
grid=pd.DataFrame(results);grid.to_csv(P/'calibration_grid.csv',index=False)
selected={str(int(e)):g.sort_values(['fit_quantile_loss','target_kmh'],ascending=[True,False]).iloc[0] for e,g in grid.groupby('extent_m')}
scenarios={'baseline':(None,1900.),**{f'zone{k}':(float(v.target_kmh) or None,float(k)) for k,v in selected.items()}}
rows=[]
for name,(cap,extent) in scenarios.items():
    for a,b,df in [('용산','이촌',y[y.section=='용산–이촌']),('이촌','서빙고',y[y.section=='이촌–서빙고']),('용산','서빙고',z),('용산','청량리',p[p.date.between('2024-11-01','2024-11-06')].assign(split=lambda x:np.where(x.date<='2024-11-03','fit','holdout')))]:
        t=df[keys+['split','observed_s','planned_s','model_s']].copy();t['scenario']=name;t['section']=a+'–'+b;t['prediction_s']=attach(df,cap,extent,a,b).values;t['error_s']=t.prediction_s-t.observed_s;rows.append(t)
allrows=pd.concat(rows,ignore_index=True);allrows.to_csv(P/'calibration_predictions.csv',index=False,encoding='utf-8-sig')
assert (allrows[allrows.scenario=='baseline'].prediction_s==allrows[allrows.scenario=='baseline'].model_s).all()
summary=allrows.assign(ae=lambda x:x.error_s.abs()).groupby(['scenario','split','section']).agg(n=('error_s','size'),observed_mean=('observed_s','mean'),observed_p10=('observed_s',lambda x:x.quantile(.1)),model_mean=('prediction_s','mean'),bias=('error_s','mean'),mae=('ae','mean')).reset_index();summary.to_csv(P/'calibration_summary.csv',index=False,encoding='utf-8-sig')
by=allrows.assign(ae=lambda x:x.error_s.abs()).groupby(['scenario','split','section','service','direction']).agg(n=('error_s','size'),observed_mean=('observed_s','mean'),observed_p10=('observed_s',lambda x:x.quantile(.1)),model_mean=('prediction_s','mean'),bias=('error_s','mean'),mae=('ae','mean')).reset_index();by.to_csv(P/'calibration_by_service_direction.csv',index=False,encoding='utf-8-sig')
print('selected',scenarios); print(summary.round(2).to_string(index=False));print(by[(by.split=='holdout') & (by.section=='용산–서빙고')].round(2).to_string(index=False))
