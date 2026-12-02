"""Transferred operating targets, never official infrastructure limits."""
from fleet_simulator import Config
BASE=dict(yongsan_target_kmh=30,yongsan_target_extent_m=800,ws_cr_target_kmh=45,ws_cr_extent_m=600)
LINES=('GJ','GJX','BD','FRT')
def profile(name='reference',**kwargs):
    if name=='physical': params={}
    elif name=='reference': params=BASE.copy()
    elif name in ('transfer_shared','transfer_mild','transfer_sb','transfer_freight'):
        params=BASE.copy();ys,ws=(45,60) if name=='transfer_mild' else (30,45)
        sb=70 if name=='transfer_sb' else None
        params['line_targets']=tuple((l,ys if l!='BD' else None,800,ws,600,sb if l!='BD' else None,sb if l!='BD' else None,800) for l in LINES)
        if name=='transfer_freight':params['dynamics_mode']='traction_freight'
    else:raise ValueError('unknown profile')
    params.update(kwargs);return Config(**params)
