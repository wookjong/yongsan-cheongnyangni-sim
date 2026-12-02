"""Opt-in empirical profiles. No changes to legal limits, no stochastic runs by default."""
from dataclasses import asdict,fields
from fleet_profiles import profile as fleet_profile
from integrated_simulator import Config
import json
from pathlib import Path
P=Path(__file__).parent

def profile(name='reference',**kwargs):
    names=('reference','approach','dwell_low','dwell_typical','integrated_low','integrated_typical','transfer_integrated_low','transfer_integrated_typical')
    if name not in names:raise ValueError('unknown integrated profile')
    old=fleet_profile('transfer_shared' if name.startswith('transfer_') else 'reference')
    params={f.name:getattr(old,f.name) for f in fields(old)}
    if name not in ('reference','dwell_low','dwell_typical'):
        data=json.loads((P/'eb_selected.json').read_text());rows=tuple(tuple(r) for r in data['targets'])
        if name.startswith('transfer_'):
            rows+=tuple((line,d,cap,extent) for line in ('GJ','GJX','FRT') for d,cap,extent in data['transfer'])
        params['eb_targets']=rows
    if name.endswith('low') or name.endswith('typical'):
        # Fit-period lower quantile or median; no transfer of numerical dwell floors to other services.
        params['dwell_floors']=(('ITX','OS',120.),('ITX','CR',60. if name.endswith('low') else 120.),('KTX','CR',120. if name.endswith('low') else 180.))
    params.update(kwargs);return Config(**params)
