"""Recommended explicit scenario selector; no parameter fitting to validation dates."""
import argparse
from experiments import run
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('date',choices=['2026','2024-11-04','2024-11-05','2024-11-06'])
p.add_argument('--profile',choices=['reference','traffic_candidate','observed_diagnostic','dt1_check'],default='reference')
a=p.parse_args()
if a.profile=='reference':s='reference'
elif a.profile=='traffic_candidate':s='yard' if a.date=='2026' else 'bd'
elif a.profile=='dt1_check':s='dt1'
else:
 if a.date=='2026':p.error('no observed intercity records for 2026')
 s='bd_unknown_ktx_link_observed' if a.date=='2024-11-05' else 'bd_link_observed'
run(a.date,s)
