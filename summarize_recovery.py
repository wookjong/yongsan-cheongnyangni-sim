"""Phase 6b: in-corridor change of ITX UP delay (exit - max(entry,0)) simulated vs observed, by period and entry bin.
Metric is insensitive to which exogenous day was drawn, so recovery can be calibrated on Sep-Oct dates.
  python summarize_recovery.py <run_dir> [<run_dir> ...]   (dirs under ../v424_work)
"""
import sys,csv,glob,statistics as S
from pathlib import Path
from delay_trace import DISRUPTED_DATES,HOLIDAYS
W=Path(__file__).parent.parent/'v424_work'
def read(p):
    with open(p,encoding='utf-8-sig') as f:return list(csv.DictReader(f))
obs=read(W/'p5'/'observed_delays_2026.csv');hour={(r['date'],r['train_no']):int(r['hour']) for r in obs}
pk=lambda h:'peak' if h in (7,8,17,18) else 'offpeak'
BINS=(('on-time (<120 s)',lambda e:e<120),('late (>=120 s)',lambda e:e>=120))
def summarize(pairs):
    out={}
    for per in ('peak','offpeak'):
        for bl,f in BINS:
            g=[x-e for p,e,x in pairs if p==per and f(e)]
            out[(per,bl)]=(len(g),round(S.mean(g),1) if g else None)
    return out
def observed(months):
    return [(pk(int(r['hour'])),max(0.,float(r['entry_delay'])),float(r['exit_delay'])) for r in obs
            if r['cls']=='ITX' and r['direction']=='UP' and r['entry_delay'] and r['exit_delay'] and int(r['weekday'])<5
            and r['date'][4:6] in months and r['date'] not in DISRUPTED_DATES|HOLIDAYS]
def simulated(d):
    out=[]
    for f in glob.glob(str(W/d/'*_trace.csv')):
        date=Path(f).name[:8]
        if date in DISRUPTED_DATES|HOLIDAYS:continue
        for r in read(f):
            if r['kind']=='ITX' and r['direction']=='UP' and r['observable']=='True':
                h=hour.get((date,r['train_id'].split('_')[-1]))
                if h is not None:out.append((pk(h),float(r['entry_delay']),float(r['exit_delay'])))
    return out
if __name__=='__main__':
    rows=[('observed Sep-Oct',summarize(observed(('09','10')))),('observed Nov',summarize(observed(('11',))))]
    rows+=[(d,summarize(simulated(d))) for d in sys.argv[1:]]
    keys=list(rows[0][1])
    print('source'.ljust(22)+''.join(f'{p[:4]} {b[:7]}'.rjust(22) for p,b in keys))
    for name,s in rows:print(name[:22].ljust(22)+''.join(f'n{s[k][0]} {s[k][1]}'.rjust(22) for k in keys))
