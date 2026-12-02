"""v4.24 Phase-1 audit: solo segment times of the unchanged v4.23 engine vs
(a) Korail ITX-Cheongchun actual records 2026-09-01..11-30 (minute precision, +-60 s per value) and
(b) KRIC planned metro timetable (30 s precision; planned times include recovery allowance).
No parameters are changed or fitted here.

  python audit_segments_v424.py <rail_observation dir> <out.csv>
"""
import sys,json,glob,csv,statistics as S,datetime as dt
from pathlib import Path
from dataclasses import replace
import driving_simulator as s
from fixed_inputs import profile,m

NM={'용산':'YS','이촌':'IC','서빙고':'SB','한남':'HN','옥수':'OS','응봉':'EB','왕십리':'WS','청량리':'CR'}
ORDER=['YS','IC','SB','HN','OS','EB','WS','CR']
def q(v,p):
    a=sorted(v);k=(len(a)-1)*p;i=int(k);return a[i]+(a[min(i+1,len(a)-1)]-a[i])*(k-i)

def solo_segments(service,direction,stops,cfg):
    t=m.Train('AUDIT',service,direction,stops_override=stops,allowance_scenario='distance4')
    r0=s.old.Request(t,m.candidate_routes(service,direction,t)[0],0.)
    res=s.run([r0],cfg,record=True);st=res.states[0]
    recs=sorted(st.stop_records.values(),key=lambda r:r['arrival_s'])
    out=[]
    for r in recs:
        if r['departure_s'] is not None and r['arrival_s'] is not None and r['station'] not in (stops[0],):
            out.append(('dwell',r['station'],r['station'],r['departure_s']-r['arrival_s']))
    for a,b in zip(recs,recs[1:]):
        if a['departure_s'] is not None:out.append(('run',a['station'],b['station'],b['arrival_s']-a['departure_s']))
    return out

def korail_itx(obs_dir):
    rows=[]
    for f in glob.glob(str(Path(obs_dir)/'korail_raw'/'info_*.json')):
        d=json.load(open(f,encoding='utf-8'))
        for p in d['pages']:
            it=json.loads(p['response_text'])['response']['body']['items']['item'];rows+=it if isinstance(it,list) else [it]
    trips={}
    for r in rows:
        if r['mrnt_nm']=='경춘선' and r['stn_nm'] in NM:trips.setdefault((r['run_ymd'],r['trn_no']),{})[r['trn_run_sn']]=r
    P=lambda v:dt.datetime.strptime(v,'%Y-%m-%d %H:%M:%S.%f') if v else None
    seg={}
    for k,v in trips.items():
        v=[v[i] for i in sorted(v,key=int)];d='DN' if v[0]['uppln_dn_se_cd']=='D' else 'UP';pat='|'.join(NM[x['stn_nm']] for x in v)
        for x in v[1:-1]:
            if x['trn_arvl_dt'] and x['trn_dptre_dt']:seg.setdefault((d,pat,'dwell',NM[x['stn_nm']],NM[x['stn_nm']]),[]).append((P(x['trn_dptre_dt'])-P(x['trn_arvl_dt'])).total_seconds())
        for a,b in zip(v,v[1:]):
            if a['trn_dptre_dt'] and b['trn_arvl_dt']:seg.setdefault((d,pat,'run',NM[a['stn_nm']],NM[b['stn_nm']]),[]).append((P(b['trn_arvl_dt'])-P(a['trn_dptre_dt'])).total_seconds())
    return seg

def kric_plan(obs_dir):
    f=[x for x in sorted(glob.glob(str(Path(obs_dir)/'kric_raw'/'kric_*.json'))) if 'subwayTimetable' not in x][-1]
    code={'K110':'YS','K111':'IC','K112':'SB','K113':'HN','K114':'OS','K115':'EB'}
    def sec(t):
        if not t:return None
        h=int(t[:2]);return (h+24 if h<4 else h)*3600+int(t[2:4])*60+int(t[4:])
    tr={}
    for c in json.load(open(f,encoding='utf-8'))['calls']:
        try:b=json.loads(c['response_text']).get('body')
        except Exception:continue
        for it in (b if isinstance(b,list) else []):
            if it['dayCd']=='8' and it['stinCd'] in code:tr.setdefault(it['trnNo'],[]).append((code[it['stinCd']],sec(it.get('arvTm')),sec(it.get('dptTm'))))
    seg={}
    for no,v in tr.items():
        v.sort(key=lambda x:(x[2] or x[1]));idx=[ORDER.index(x[0]) for x in v]
        if len(v)<2:continue
        d='DN' if idx[-1]>idx[0] else 'UP'
        for x in v[1:-1]:
            if x[1] is not None and x[2] is not None:seg.setdefault((d,'dwell',x[0],x[0]),[]).append(x[2]-x[1])
        for a,b in zip(v,v[1:]):
            if a[2] is not None and b[1] is not None:seg.setdefault((d,'run',a[0],b[0]),[]).append(b[1]-a[2])
    return seg

def main(obs_dir,out):
    cfg=s.Config(**vars(profile('transfer_integrated_low',dt=2)));cfg=replace(cfg,driving_mode='refined',slack_fraction=1.,headway=m.HeadwayPolicy(fixed_s=180))
    rows=[]
    itx=korail_itx(obs_dir)
    for (d,pat,metric,a,b),v in sorted(itx.items()):
        if len(v)<20:continue
        stops=tuple(pat.split('|'))
        try:sim={(mm,x,y):val for mm,x,y,val in solo_segments('ITX',d,stops,cfg)}
        except Exception as e:sim={};print('sim fail',d,pat,type(e).__name__,e)
        sv=sim.get((metric,a,b))
        rows.append(dict(source='Korail ITX actual 2026-09..11 (minute)',service='ITX',direction=d,stop_pattern=pat,metric=metric,from_station=a,to_station=b,n=len(v),obs_min=min(v),obs_p10=q(v,.1),obs_median=q(v,.5),obs_mean=round(S.mean(v),1),obs_p90=q(v,.9),sim_solo_v423=sv,sim_minus_median=None if sv is None else round(sv-q(v,.5),1),sim_minus_p10=None if sv is None else round(sv-q(v,.1),1)))
    plan=kric_plan(obs_dir)
    for d in ('DN','UP'):
        stops=tuple(ORDER) if d=='DN' else tuple(reversed(ORDER))
        sim={(mm,x,y):val for mm,x,y,val in solo_segments('GJ',d,stops,cfg)}
        for (dd,metric,a,b),v in sorted(plan.items()):
            if dd!=d or len(v)<20:continue
            sv=sim.get((metric,a,b))
            rows.append(dict(source='KRIC planned weekday (30 s)',service='GJ',direction=d,stop_pattern='all stops',metric=metric,from_station=a,to_station=b,n=len(v),obs_min=min(v),obs_p10=q(v,.1),obs_median=q(v,.5),obs_mean=round(S.mean(v),1),obs_p90=q(v,.9),sim_solo_v423=sv,sim_minus_median=None if sv is None else round(sv-q(v,.5),1),sim_minus_p10=None if sv is None else round(sv-q(v,.1),1)))
    with open(out,'w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    for r in rows:print(r['service'],r['direction'],r['stop_pattern'][:22],r['metric'],r['from_station'],r['to_station'],'n',r['n'],'p10',r['obs_p10'],'med',r['obs_median'],'sim',r['sim_solo_v423'],'sim-med',r['sim_minus_median'])
if __name__=='__main__':main(sys.argv[1],sys.argv[2])
