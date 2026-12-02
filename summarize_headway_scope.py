"""Compare fixed timetable replays by operational headway scope."""
import pandas as pd
from pathlib import Path
P=Path(__file__).parent
D=['2024','2024-11-05','2024-11-06']; rows=[]; out=[]
for mode,tag in [('all_blocks',''),('section_entry','_section_entry')]:
    ds=[]
    for d in ['2026']+D:
        p=f'{d}_coast_0.5{tag}'
        a=pd.read_csv(P/(p+'_summary.csv'))
        original=pd.read_csv(P/(f'{d}_coast_0.5_summary.csv'))
        assert a.input_hash.equals(original.input_hash), 'input mismatch'
        assert (a.completed==a.n).all() and (a.violations==0).all(), 'invalid replay'
        a['headway_scope']=mode;rows.append(a)
        if d!='2026':ds.append(pd.read_csv(P/(p+'_trains.csv')))
    t=pd.concat(ds);t=t[t.actual_run.notna()].copy()
    t['run_error']=t.sim_run-t.actual_run;t['arr_error']=t.sim_arr-t.actual_arr
    t['terminal_delay']=t.sim_arr-t.planned_arr;t['actual_terminal_delay']=t.actual_arr-t.planned_arr
    for line in ['ALL','ITX','KTX']:
        u=t if line=='ALL' else t[t.line==line]
        out.append(dict(scope=mode,line=line,n=len(u),run_mae=u.run_error.abs().mean(),run_bias=u.run_error.mean(),arrival_mae=u.arr_error.abs().mean(),p90_abs_error=u.run_error.abs().quantile(.9),p95_delay=u.terminal_delay.quantile(.95),actual_p95_delay=u.actual_terminal_delay.quantile(.95)))
pd.concat(rows).to_csv(P/'headway_scope_comparison.csv',index=False,encoding='utf-8-sig')
pd.DataFrame(out).to_csv(P/'headway_scope_actual195.csv',index=False,encoding='utf-8-sig')
