"""Deterministic station process model; research assumptions, not local measurements.
All planned dwell values are stop-to-start durations, not passenger-only times.
"""
from dataclasses import dataclass,asdict
import math
import yongsan_cheongnyangni_model_v4_6 as m

MODES=('legacy','planned','procedural','busy')
@dataclass(frozen=True)
class Phases:
    settle_s:float=2
    open_s:float=3
    passenger_s:float=12
    warning_s:float=3
    close_s:float=3
    check_s:float=4
    def __post_init__(self):
        if any(not math.isfinite(v) or v<0 for v in asdict(self).values()):raise ValueError('invalid station phase')
    @property
    def total(self):return sum(asdict(self).values())

def profile(line,station,mode):
    hub=station in m.TRANSFER_STATIONS
    if line in ('GJ','GJX','BD','BD_TURN'):
        # Door close initiation after 20s regular, 35s hub, 45s busy hub.
        passenger=12 if mode=='planned' or not hub else (37 if mode=='busy' else 27)
        if mode=='busy' and not hub:passenger=22
        return Phases(passenger_s=passenger)
    if line=='ITX':return Phases(2,3,65 if mode=='busy' else 35,5,4,4)
    if line=='KTX':return Phases(3,4,90 if mode=='busy' else 35,5,4,5)
    return Phases(0,0,0,0,0,0)

def stop_process(train,rid,legacy_s,mode='procedural',override=None):
    if mode not in MODES:raise ValueError('unknown station mode')
    s=m.effective(train);station=m.R[rid].station
    planned=m.scheduled_dwell_s(train,station)
    if mode=='legacy':
        return dict(planned_s=planned,procedure_s=0.,schedule_slack_s=0.,process_overrun_s=0.,legacy_extra_s=legacy_s-planned,required_s=legacy_s,**{k:0. for k in asdict(Phases())})
    p=override if override is not None else profile(s.line,station,mode)
    if not isinstance(p,Phases):raise ValueError('invalid phases override')
    # Planned dwell includes the procedure; no blanket extra 5s / 10s track proxy.
    req=max(planned,p.total)
    return dict(planned_s=planned,procedure_s=p.total,schedule_slack_s=max(0,planned-p.total),process_overrun_s=max(0,p.total-planned),legacy_extra_s=0.,required_s=req,**asdict(p))
