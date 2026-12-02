"""Research hybrid traffic simulator, not a signalling/ATP implementation.
Fixed route, local requests, no optimization. Spatial motion is analytic within
constant-cap pieces; requests/releases on a configurable common simulation clock.
200m model cells are not real signal sections. See config/report for assumptions.
"""
from dataclasses import dataclass,field,replace
from collections import defaultdict
import math,random,bisect
import yongsan_cheongnyangni_model_v4_6 as m
import traffic_simulator as old
from dwell_model import MODES, Phases, stop_process
from vehicle_dynamics import Vehicle, vehicle_for, MODES as DYNAMICS_MODES
EPS=1e-6
@dataclass(frozen=True)
class Config:
    group_blocks:int=3
    dt:float=1.0
    lookahead_m:float=200.
    station_clear_s:float=20.
    max_delay_s:float=7200.
    headway:m.HeadwayPolicy=field(default_factory=m.HeadwayPolicy)
    stochastic_enabled:bool=False
    seed:int=42
    entry_jitter_max_s:float=0.
    dwell_jitter_max_s:float=0.
    station_mode:str="procedural"
    dynamics_mode:str="traction"
    phase_overrides:dict=field(default_factory=dict)
    yongsan_target_kmh:float|None=None
    yongsan_target_extent_m:float=1900.
    yongsan_services:tuple=('ITX','KTX')
    ws_cr_target_kmh:float|None=None
    ws_cr_extent_m:float=600.
    ws_cr_services:tuple=('ITX','KTX')
    sb_target_dn_kmh:float|None=None
    sb_target_up_kmh:float|None=None
    sb_extent_m:float=800.
    sb_services:tuple=('ITX','KTX')
    line_targets:tuple=() # (line, YS cap, YS extent, WS cap, WS extent, SB DN, SB UP, SB extent)
    eb_targets:tuple=() # (line, direction, target km/h, extent from WS in m)
    dwell_floors:tuple=() # (line, station, empirical total ready-time floor seconds)
    prescribed_passes:tuple=() # (loop train, main train), externally specified
    headway_scope:str='all_blocks' # experimental alternatives: section_entry; none (v4.24: physical occupancy/clearance only)
    driving_mode:str='off'
    arrival_targets:dict=field(default_factory=dict)
    slack_fraction:float=.5
    timetable_mode:str='off'
    departure_targets:dict=field(default_factory=dict)
    yard_jobs:tuple=() # (id, ready_s, duration_s, resources), boundary-only proxy
    vehicle_links:tuple=() # (predecessor, successor, minimum turnaround)
    coupled_train_ids:tuple=() # explicit two-unit KTX consists; one physical request
    dispatch_policy:object=None # v4.24: optional dispatch_policy.Policy (order/hold hypotheses); None = v4.23 FCFS
    def __post_init__(self):
        if self.headway_scope not in ('all_blocks','section_entry','none'):raise ValueError('invalid headway scope')
        if self.driving_mode not in ('off','pace','coast','refined','waypoint') or not 0<=self.slack_fraction<=1:raise ValueError('invalid driving config')
        if any(not math.isfinite(v) for v in self.arrival_targets.values()):raise ValueError('invalid arrival target')
        if self.timetable_mode not in ('off','hold','recover'):raise ValueError('invalid timetable mode')
        if any(not isinstance(k,tuple) or len(k)!=2 or not math.isfinite(v) for k,v in self.departure_targets.items()):raise ValueError('invalid departure target')
        seen_eb=set();seen_dwell=set()
        for line,direction,cap,extent in self.eb_targets:
            if line not in {v.line for v in m.SERVICES.values()} or direction not in ('DN','UP') or (line,direction) in seen_eb or not math.isfinite(cap) or not 0<cap<=90 or not math.isfinite(extent) or not 0<extent<=1400:raise ValueError('invalid EB target')
            seen_eb.add((line,direction))
        for line,station,seconds in self.dwell_floors:
            if line not in {v.line for v in m.SERVICES.values()} or station not in m.STATIONS or (line,station) in seen_dwell or not math.isfinite(seconds) or seconds<0:raise ValueError('invalid dwell floor')
            seen_dwell.add((line,station))
        seen=set()
        for row in self.line_targets:
            if not isinstance(row,tuple) or len(row)!=8:raise ValueError('invalid line target row')
            line,ys,ye,ws,we,sd,su,se=row
            if line not in {v.line for v in m.SERVICES.values()} or line in seen:raise ValueError('invalid or duplicate line')
            seen.add(line)
            if any(v is not None and (not math.isfinite(v) or not 0<v<=90) for v in (ys,ws,sd,su)):raise ValueError('invalid line cap')
            if any(not math.isfinite(v) or not 0<v<=limit for v,limit in ((ye,1900),(we,1200),(se,1900))):raise ValueError('invalid extent')
        for v in (self.sb_target_dn_kmh,self.sb_target_up_kmh):
            if v is not None and (not math.isfinite(v) or not 0<v<=90):raise ValueError('invalid SB target')
        if not math.isfinite(self.sb_extent_m) or not 0<self.sb_extent_m<=1900:raise ValueError('invalid SB extent')
        if any(not isinstance(p,tuple) or len(p)!=2 or p[0]==p[1] for p in self.prescribed_passes):raise ValueError('invalid prescribed pass')
        if self.ws_cr_target_kmh is not None and (not math.isfinite(self.ws_cr_target_kmh) or not 0<self.ws_cr_target_kmh<=90):raise ValueError('invalid WS-CR target')
        if not math.isfinite(self.ws_cr_extent_m) or not 0<self.ws_cr_extent_m<=1200:raise ValueError('invalid WS-CR extent')
        if self.yongsan_target_kmh is not None and (not math.isfinite(self.yongsan_target_kmh) or not 0<self.yongsan_target_kmh<=90):raise ValueError('invalid operational target')
        if not math.isfinite(self.yongsan_target_extent_m) or not 0<self.yongsan_target_extent_m<=1900:raise ValueError('invalid target extent')
        if self.dynamics_mode not in DYNAMICS_MODES:raise ValueError("invalid dynamics mode")
        if self.station_mode not in MODES or any(not isinstance(v,Phases) for v in self.phase_overrides.values()):raise ValueError('invalid station config')
        if not isinstance(self.group_blocks,int) or self.group_blocks<1 or not 0<self.dt<=2 or any(not math.isfinite(v) or v<0 for v in (self.lookahead_m,self.station_clear_s,self.entry_jitter_max_s,self.dwell_jitter_max_s)) or not math.isfinite(self.max_delay_s) or self.max_delay_s<=0:raise ValueError('invalid config')
@dataclass
class Span:
    rid:str; lo:float; hi:float; i:int
@dataclass
class Lock:
    owner:str; service:str; rid:str; start:float; end:float=math.inf
@dataclass
class State:
    req:old.Request; spans:list; groups:list; pieces:list; stops:dict; ends:list; length:float; a:float; b:float; vmax:float
    x:float=0.; v:float=0.; group:int=-1; authority:float=0.; entered:set=field(default_factory=set)
    locks:dict=field(default_factory=dict); ready:float=0.; dwell_until:float=-math.inf; done:bool=False; arrived:float|None=None
    departure:float|None=None; admitted:float|None=None; completion:float|None=None; request_since:float|None=None
    stationary_s:float=0.; samples:list=field(default_factory=list); last_reason:str=''; last_blocker:str=''; last_request_group:int=-1; last_stop:int=-1; last_blocked_resource:str=''; last_requested_resource:str=''
    timetable_hold_s:float=0.
    vehicle:Vehicle|None=None
    base_pieces:list=field(default_factory=list)
    drive_legs:list=field(default_factory=list)
    drive_leg:int=-1
    passage_positions:tuple=()
    coast_enabled:bool=False
    coast_start:float=math.inf
    coast_active:bool=False
    coast_done:bool=False
    phase_s:dict=field(default_factory=lambda:defaultdict(float))
    drive_records:list=field(default_factory=list)
    stop_details:dict=field(default_factory=dict); stop_records:dict=field(default_factory=dict); ready_logged:set=field(default_factory=set)
    stop_times:dict=field(default_factory=dict); primary_s:float=0.; moving_s:float=0.; signal_hold_s:float=0.; station_hold_s:float=0.; boundary_speed_in:float=0.; boundary_speed_out:float=0.
@dataclass
class Result:
    states:list; events:list; locks:list; entries:list; status:str; reason:str=''; violations:list=field(default_factory=list)

def geometry(req,cfg):
    vehicle=vehicle_for(m.effective(req.train).line,cfg.dynamics_mode)
    if req.train.id in cfg.coupled_train_ids:
        if m.effective(req.train).line!='KTX' or vehicle is None:raise ValueError('coupled train requires KTX traction vehicle')
        if req.train.length_override_m is not None:raise ValueError('coupled length override conflict')
        vehicle=replace(vehicle,name=vehicle.name+' x2',mass_t=vehicle.mass_t*2,powered_t=vehicle.powered_t*2,cars=vehicle.cars*2,length_m=vehicle.length_m*2,power_kw=vehicle.power_kw*2,max_force_kn=None if vehicle.max_force_kn is None else vehicle.max_force_kn*2)
    if vehicle and req.train.length_override_m is None:
        req=replace(req,train=replace(req.train,length_override_m=vehicle.length_m))
    t=req.train;s=m.effective(t)
    for line,ys,ye,ws,we,sd,su,se in cfg.line_targets:
        if line==s.line:
            cfg=replace(cfg,line_targets=(),yongsan_target_kmh=ys,yongsan_target_extent_m=ye,yongsan_services=(line,),ws_cr_target_kmh=ws,ws_cr_extent_m=we,ws_cr_services=(line,),sb_target_dn_kmh=sd,sb_target_up_kmh=su,sb_extent_m=se,sb_services=(line,))
            break
    m.plan_events(m.Plan(t,req.route,req.entry_s))
    if t.signal_stop_after:raise ValueError('forced signal stops not supported by rolling engine')
    if not any(m.R[r].kind=='block' for r in req.route):raise ValueError('zero-distance turnaround legs remain in legacy model')
    if t.junction_scenario!='reference' or t.speed_scenario=='legacy':raise ValueError('rolling engine supports reference junction model and nonlegacy caps')
    spans=[];x=0.;stops={};details={};dur=m.min_times(req.route,t.service,t)
    for i,rid in enumerate(req.route):
        q=m.R[rid];l=q.length_km*1000 if q.kind=='block' else 0.;spans.append(Span(rid,x,x+l,i))
        if q.kind=='track' and q.station in s.stops:
            details[i]=stop_process(t,rid,dur[i],cfg.station_mode,cfg.phase_overrides.get((t.id,q.station)))
            floor=next((sec for line,station,sec in cfg.dwell_floors if line==s.line and station==q.station),0.)
            # Empirical stop-to-ready proxy, not passenger time or a second signal hold.
            extra=max(0.,floor-details[i]['required_s'])
            details[i]['empirical_ready_extra_s']=extra
            details[i]['required_s']+=extra
            stops[i]=details[i]['required_s']
        x+=l
    # Preserve fixed route choice. Cut only between consecutive blocks or at scheduled stops.
    # Each station is a point storage abstraction; no invented extra route distance.
    groups=[];g=[];n=0
    for i,p in enumerate(spans):
        g.append(i);n+=m.R[p.rid].kind=='block'
        if i in stops or i==len(spans)-1 or (n>=cfg.group_blocks and m.R[p.rid].kind=='block' and m.R[spans[i+1].rid].kind=='block'):
            groups.append(g);g=[];n=0
    # Route approach protection: acquire a route marker before entering any of its
    # protected blocks. Merge groups that would split its approach, except at a
    # scheduled stop (departure route then belongs to the outgoing movement).
    index={p.rid:p.i for p in spans}
    zones=m.approach_zones(req.route,t.service,t)
    pairs=[]
    for z in zones:
        if z['kind']=='junction':pairs.append((index[z['resource']],index[z['block']]))
    k=0
    while k<len(groups)-1:
        cut=groups[k][-1]
        if cut not in stops and any(min(a,b)<=cut<max(a,b) for a,b in pairs):groups[k]+=groups.pop(k+1)
        else:k+=1
    # Junctions reserve over the union of their marker and protected blocks.
    for z in zones:
        if z['kind']=='junction':
            a=spans[index[z['resource']]];b=spans[index[z['block']]];a.lo=min(a.lo,b.lo);a.hi=max(a.hi,b.hi)
    # Analytical speed pieces, including static cap zones and scheduled stop boundaries.
    # Planning margin becomes a transparent slower speed cap approximation, not a second dwell.
    margin=m.running_allowance_times(req.route,t.service,t);pieces=[]
    for p in m.motion_profile(req.route,t.service,t):
        i=index[p['block']];sp=spans[i];factor=dur[i]/(dur[i]+margin[i]) if dur[i]>0 else 1
        pieces.append((sp.lo+p['start_m'],sp.lo+p['end_m'],p['cap_kmh']/3.6*factor))
    # Empirical driver target AFTER allowance conversion, not an official limit.
    # Mirror physical chainage in UP; keep graph and interlocking unchanged.
    if cfg.yongsan_target_kmh is not None and s.line in cfg.yongsan_services:
        section=[p for p in spans if m.R[p.rid].kind=='block' and m.R[p.rid].parent_section in ('YS>IC','IC>YS')]
        if section:
            lo0=min(p.lo for p in section);hi0=max(p.hi for p in section)
            zone=(lo0,min(hi0,lo0+cfg.yongsan_target_extent_m)) if t.direction=='DN' else (max(lo0,hi0-cfg.yongsan_target_extent_m),hi0)
            revised=[]
            for lo,hi,cap in pieces:
                edges=sorted({lo,hi,*[b for b in zone if lo<b<hi]})
                for a,b in zip(edges,edges[1:]):
                    revised.append((a,b,min(cap,cfg.yongsan_target_kmh/3.6) if zone[0] <= (a+b)/2 <= zone[1] else cap))
            pieces=revised
    # Optional empirical target on each end of WS-CR, not a physical limit.
    if cfg.ws_cr_target_kmh is not None and s.line in cfg.ws_cr_services:
        section=[p for p in spans if m.R[p.rid].kind=='block' and m.R[p.rid].parent_section in ('WS>CR','CR>WS')]
        if section:
            lo=min(p.lo for p in section);hi=max(p.hi for p in section)
            extent=min(cfg.ws_cr_extent_m,(hi-lo)/2)
            zones=[(lo,lo+extent),(hi-extent,hi)]
            revised=[]
            for a,b,cap in pieces:
                edges=sorted({a,b,*[v for z in zones for v in z if a<v<b]})
                for l,h in zip(edges,edges[1:]):
                    mid=(l+h)/2
                    revised.append((l,h,min(cap,cfg.ws_cr_target_kmh/3.6) if any(u<=mid<=v for u,v in zones) else cap))
            pieces=revised
    # Empirical operating cap on SB-HN, measured from SB, mirrored by direction.
    target=cfg.sb_target_dn_kmh if t.direction=='DN' else cfg.sb_target_up_kmh
    if target is not None and s.line in cfg.sb_services:
        section=[p for p in spans if m.R[p.rid].kind=='block' and m.R[p.rid].parent_section in ('SB>HN','HN>SB')]
        if section:
            lo=min(p.lo for p in section);hi=max(p.hi for p in section)
            zone=(lo,min(hi,lo+cfg.sb_extent_m)) if t.direction=='DN' else (max(lo,hi-cfg.sb_extent_m),hi)
            revised=[]
            for a,b,cap in pieces:
                edges=sorted({a,b,*[v for v in zone if a<v<b]})
                for l,h in zip(edges,edges[1:]):revised.append((l,h,min(cap,target/3.6) if zone[0]<=(l+h)/2<=zone[1] else cap))
            pieces=revised
    # EB–WS operating target on the WS side only; distinct from WS–CR and signal authority.
    target=next(((cap,extent) for line,direction,cap,extent in cfg.eb_targets if line==s.line and direction==t.direction),None)
    if target is not None:
        section=[p for p in spans if m.R[p.rid].kind=='block' and m.R[p.rid].parent_section in ('EB>WS','WS>EB')]
        if section:
            cap,extent=target;lo=min(p.lo for p in section);hi=max(p.hi for p in section)
            zone=(max(lo,hi-extent),hi) if t.direction=='DN' else (lo,min(hi,lo+extent))
            revised=[]
            for a,b,c in pieces:
                edges=sorted({a,b,*[v for v in zone if a<v<b]})
                for l,h in zip(edges,edges[1:]):revised.append((l,h,min(c,cap/3.6) if zone[0]<=(l+h)/2<=zone[1] else c))
            pieces=revised
    ends=[p[1] for p in pieces]
    st=State(req,spans,groups,pieces,stops,ends,x,s.accel_kmh_s/3.6,s.brake_kmh_s/3.6,s.vmax_kmh/3.6,ready=req.entry_s)
    st.vehicle=vehicle
    st.stop_details=details
    prof=m.motion_profile(req.route,t.service,t)
    st.boundary_speed_in=min(pieces[0][2],prof[0]['entry_kmh']/3.6) if 0 not in stops else 0.
    st.boundary_speed_out=min(pieces[-1][2],prof[-1]['exit_kmh']/3.6) if len(spans)-1 not in stops else 0.
    st.base_pieces=list(pieces)
    loc=0.; pass_positions=[]; anchors=[(0.,m.R[req.route[0]].station)]
    for i,rid in enumerate(req.route):
        if m.R[rid].kind=='track' and i not in stops and EPS<loc<x-EPS:pass_positions.append((loc,m.R[rid].station))
        if i in stops and loc>EPS and loc<x-EPS:anchors.append((loc,m.R[rid].station))
        if m.R[rid].kind=='block':loc+=m.R[rid].length_km*1000
    anchors.append((x,m.R[req.route[-1]].station))
    st.passage_positions=tuple(pass_positions)
    st.drive_legs=[(a,b,station) for (a,_),(b,station) in zip(anchors,anchors[1:])]
    return st

def move(st,dt,stop_x,end_speed=0.):
    """Exact acceleration/cruise/brake phases over the current constant-cap piece.
    Recompute backwards envelope at each piece/clock step. Return elapsed time used.
    """
    used=0.
    while dt>1e-9 and st.x<stop_x-EPS:
        j=bisect.bisect_right(st.ends,st.x+EPS)
        if j>=len(st.pieces):break
        lo,hi,c=st.pieces[j];end=min(hi,stop_x);d=end-st.x
        if d<=EPS:st.x=end;continue
        # Speed admissible at end of current piece, given all downstream caps and authority.
        ve2=end_speed**2+2*st.b*(stop_x-end)
        for l,h,cap in st.pieces[j+1:]:
            if l>=stop_x-EPS:break
            ve2=min(ve2,cap*cap+2*st.b*max(0,l-end))
        ve=min(c,math.sqrt(max(0,ve2)))
        # Maximum feasible peak in the current piece.
        v=st.v
        if v*v>ve*ve+2*st.b*d+1e-3 or v>c+1e-3:raise AssertionError(f'infeasible braking envelope {st.req.train.id} {st.x} {v} {ve} {c} {d}')
        # Freeze a conservative lower bound of the net available traction acceleration
        # over this substep. The force envelope decreases monotonically with speed.
        a=st.a if st.vehicle is None else min(st.a,st.vehicle.acceleration(min(c,v+st.a*dt)))
        if a<=0:raise ValueError('insufficient traction for configured speed envelope')
        peak=min(c,math.sqrt(max(0,(2*a*st.b*d+st.b*v*v+a*ve*ve)/(a+st.b))))
        if peak>v+1e-7:acc=a;phase=(peak-v)/acc
        elif v>peak+1e-7:acc=-st.b;phase=(v-ve)/st.b
        else:
            brake_d=max(0,(v*v-ve*ve)/(2*st.b))
            if d>brake_d+1e-6 and v>EPS:acc=0.;phase=(d-brake_d)/v
            elif v>ve+1e-7:acc=-st.b;phase=(v-ve)/st.b
            else:
                if v<EPS:raise AssertionError('zero speed with positive distance')
                acc=0.;phase=d/v
        # Zero traction: resistance slows the train. Braking always has priority.
        coasting=False
        if st.coast_enabled and st.vehicle and not st.coast_done and st.x>=st.coast_start-EPS and acc>=0:
            if not st.coast_active and v>=.90*c:st.coast_active=True
            if st.coast_active:
                floor=max(5.,.65*c)
                if v>floor+1e-5:
                    acc=st.vehicle.coasting_acceleration(v)
                    phase=min(phase,dt,(v-floor)/max(-acc,EPS));coasting=True
                else:st.coast_done=True;st.coast_active=False
        if acc<0 and not coasting:st.coast_done=True;st.coast_active=False
        # Do not cross the piece boundary during a phase.
        if abs(acc)<EPS:cross=d/max(v,EPS)
        else:
            disc=v*v+2*acc*d
            cross=2*d/(v+math.sqrt(max(0,disc))) if disc>=-1e-5 and v+math.sqrt(max(0,disc))>EPS else math.inf
        h=min(dt,phase,cross)
        if h<1e-9:raise AssertionError('motion stalled')
        regime='coast' if coasting else 'traction' if acc>EPS else 'cruise' if acc>=-EPS else 'brake'
        st.phase_s[regime]+=h
        st.x+=v*h+.5*acc*h*h;st.v=max(0,v+acc*h);used+=h;dt-=h
        if end-st.x<EPS:st.x=end
    if abs(st.x-stop_x)<EPS:st.x=stop_x;st.v=min(st.v,end_speed)
    return used

from functools import lru_cache
from types import SimpleNamespace

def capped(pieces,lo,hi,cap):
    out=[]
    for a,b,c in pieces:
        edges=sorted({a,b,*[x for x in (lo,hi) if a<x<b]})
        for l,h in zip(edges,edges[1:]):out.append((l,h,min(c,cap) if lo<=(l+h)/2<hi else c))
    return out

@lru_cache(maxsize=10000)
def nominal_candidates(vehicle,a,b,pieces,dist,vin,vout,dt,coast):
    results=[]
    for kmh in (None,80,75,70,65,60,55,50,45,40,35,30,25):
        cap=math.inf if kmh is None else max(kmh/3.6,vin,vout)
        pp=capped(pieces,0.,dist,cap)
        t=SimpleNamespace(x=0.,v=vin,a=a,b=b,vehicle=vehicle,pieces=pp,ends=[p[1] for p in pp],coast_enabled=coast and kmh is not None,coast_start=.65*dist,coast_active=False,coast_done=False,phase_s=defaultdict(float),req=SimpleNamespace(train=SimpleNamespace(id='forecast')))
        elapsed=0.
        while t.x<dist-EPS:
            u=move(t,dt,dist,vout);elapsed+=u
            if u<EPS or elapsed>5000:raise AssertionError('forecast stalled')
        results.append((elapsed,cap,coast and kmh is not None))
    return tuple(results)

@lru_cache(maxsize=30000)
def forecast_profile(vehicle,a,b,pieces,dist,vin,vout,dt,markers=()):
    """Pace-only prediction; marker time interpolated inside a <=dt step.
    A marker never acts as a stop or changes the braking boundary.
    """
    t=SimpleNamespace(x=0.,v=vin,a=a,b=b,vehicle=vehicle,pieces=pieces,ends=[p[1] for p in pieces],coast_enabled=False,coast_start=math.inf,coast_active=False,coast_done=False,phase_s=defaultdict(float),req=SimpleNamespace(train=SimpleNamespace(id='forecast')))
    elapsed=0.;times=[];i=0
    try:
        while t.x<dist-EPS:
            x=t.x;u=move(t,dt,dist,vout)
            if u<EPS or elapsed>5000:return None
            while i<len(markers) and markers[i]<=t.x+EPS:
                times.append(elapsed+u*max(0.,min(1.,(markers[i]-x)/max(t.x-x,EPS))));i+=1
            elapsed+=u
    except (AssertionError,ValueError):return None # infeasible candidate, not a relaxed motion constraint
    return elapsed,tuple(times)

def refined_profile(st,cfg,lo,hi,now,target,vout,pp):
    dist=hi-lo;vin=st.v;markers=tuple((x-lo,n) for x,n in st.passage_positions if lo+EPS<x<hi-EPS and (st.req.train.id,n) in cfg.arrival_targets) if cfg.driving_mode=='waypoint' else ()
    xs=tuple(x for x,n in markers);ts=tuple(cfg.arrival_targets[st.req.train.id,n]-now for x,n in markers)
    def calc(p):return forecast_profile(st.vehicle,st.a,st.b,tuple(p),dist,vin,vout,cfg.dt,xs)
    f=calc(pp)
    if f is None:raise AssertionError('base trajectory infeasible')
    fastest=f[0];budget=fastest+cfg.slack_fraction*max(0.,target-now-fastest)
    # Uniform pace: bracket the slowest feasible speed without exceeding the budget.
    # Never lower an imposed physical limit or force a minimum actual speed.
    low=max(25/3.6,vin,vout);high=max(max(p[2] for p in pp),low);best=(pp,f,high)
    for _ in range(11):
        c=(low+high)/2;ps=tuple(capped(pp,0,dist,c));r=calc(ps)
        if r is not None and r[0]<=budget+EPS:best=(ps,r,c);high=c
        else:low=c
    ps,r,c=best;initial=r
    # Soft waypoint objectives. Adjust caps on spatial intervals, evaluating the
    # whole continuous leg after each trial, including downstream braking.
    # No observed actual times or stop constraints at pass-through stations.
    usable=xs and len(ts)==len(xs) and all(0<t<target-now for t in ts) and all(a<b for a,b in zip(ts,ts[1:])) and target-now>fastest
    if usable:
        goals=tuple(a+cfg.slack_fraction*max(0.,b-a) for a,b in zip(f[1],ts));edges=(0.,)+xs+(dist,);caps=[c]*(len(edges)-1)
        def score(r):return abs(r[0]-budget)+sum(abs(a-b) for a,b in zip(r[1],goals))/len(goals)
        def build(caps):
            p=pp
            for i,cc in enumerate(caps):p=capped(p,edges[i],edges[i+1],cc)
            return tuple(p)
        best_score=score(r)
        for delta in (10/3.6,5/3.6,2/3.6):
            for i in range(len(caps)):
                for sign in (-1,1):
                    cs=caps.copy();cs[i]=min(max(max(25/3.6,vin if i==0 else 0.,vout if i==len(caps)-1 else 0.),cs[i]+sign*delta),max(max(p[2] for p in pp),vin,vout))
                    if abs(cs[i]-caps[i])<EPS:continue
                    p=build(cs);trial=calc(p)
                    if trial is not None and trial[0]<=budget+cfg.dt and score(trial)<best_score-EPS:
                        caps=cs;ps=p;r=trial;best_score=score(trial)
    # Merge the optimized profile into the original route, outside leg unchanged.
    outside=[]
    for a,b,cc in st.base_pieces:
        if a<lo:outside.append((a,min(b,lo),cc))
        if b>hi:outside.append((max(a,hi),b,cc))
    st.pieces=sorted(outside+[(a+lo,b+lo,cc) for a,b,cc in ps]);st.ends=[p[1] for p in st.pieces]
    st.drive_records.append(dict(station=st.drive_legs[st.drive_leg][2],start_s=now,target_s=target,fastest_s=fastest,forecast_s=r[0],cap_kmh=c*3.6,coast=False,waypoint_count=len(xs) if usable else 0,waypoint_forecast_mae=sum(abs(a-b) for a,b in zip(r[1],ts))/len(ts) if usable else None,uniform_forecast_s=initial[0]))

def prepare_leg(st,cfg,now):
    if cfg.driving_mode=='off':return
    j=next((i for i,(lo,hi,_) in enumerate(st.drive_legs) if lo-EPS<=st.x<hi-EPS),None)
    if j is None or j==st.drive_leg:return
    lo,hi,station=st.drive_legs[j];st.drive_leg=j
    st.pieces=list(st.base_pieces);st.ends=[p[1] for p in st.pieces]
    st.coast_active=False;st.coast_done=False;st.coast_enabled=False
    target=cfg.arrival_targets.get((st.req.train.id,station))
    if target is None or abs(st.x-lo)>EPS:return
    vout=st.boundary_speed_out if hi==st.length else 0.
    pp=tuple((max(a,lo)-lo,min(b,hi)-lo,c) for a,b,c in st.base_pieces if b>lo+EPS and a<hi-EPS)
    if cfg.driving_mode in ('refined','waypoint'):
        refined_profile(st,cfg,lo,hi,now,target,vout,pp);return
    candidates=nominal_candidates(st.vehicle,st.a,st.b,pp,hi-lo,st.v,vout,cfg.dt,cfg.driving_mode=='coast')
    fastest=candidates[0][0];budget=fastest+cfg.slack_fraction*max(0.,target-now-fastest)
    feasible=[z for z in candidates if fastest-EPS<=z[0]<=budget+EPS]
    elapsed,cap,coast=max(feasible,key=lambda z:z[0]) if feasible else candidates[0]
    st.pieces=capped(st.base_pieces,lo,hi,cap);st.ends=[p[1] for p in st.pieces]
    st.coast_enabled=coast;st.coast_start=lo+.65*(hi-lo)
    st.drive_records.append(dict(station=station,start_s=now,target_s=target,fastest_s=fastest,forecast_s=elapsed,cap_kmh=cap*3.6 if math.isfinite(cap) else None,coast=coast))

def entry_headway(leader,follower,cfg):
    """Operational spacing is distinct from reservation clearance.
    section_entry is a sensitivity scenario, not a verified signalling policy.
    """
    if cfg.headway_scope=='none':
        return 0.  # v4.24 sensitivity: no operational headway; occupancy, adjacency and clearance still apply
    if cfg.headway_scope=='section_entry' and m.R[leader.resource].block_index!=1:
        return 0.
    return m.operational_headway(leader,follower,cfg.headway)

def run(requests,cfg=Config(),external=(),disturbances=None,record=True):
    requests=list(requests);external=list(external);disturbances=disturbances or {};rng=random.Random(cfg.seed)
    ids={q.train.id for q in requests}
    if len(ids)!=len(requests) or ids&{e.owner for e in external}:raise ValueError('duplicate train or external owner')
    if any(e.resource not in m.R or not math.isfinite(e.start) or not math.isfinite(e.end) or e.end<e.start for e in external):raise ValueError('invalid external interval')
    if external and cfg.headway_scope!='all_blocks':raise ValueError('experimental headway scope does not support external reservations')
    if m.validate_schedule([],external=external,headway_policy=cfg.headway):raise ValueError('conflicting external intervals')
    jobs=list(cfg.yard_jobs)
    if jobs and external:raise ValueError('yard jobs cannot be combined with legacy external reservations')
    pending=sorted(jobs,key=lambda j:(j[1],j[0])); running=[]; job_records=[]
    if len({j[0] for j in jobs})!=len(jobs) or ids&{j[0] for j in jobs}:raise ValueError('duplicate yard job')
    if any(not math.isfinite(t) or not math.isfinite(d) or d<=0 or not r or len(set(r))!=len(r) or any(x not in m.R or m.R[x].kind=='block' for x in r) for _,t,d,r in jobs):raise ValueError('invalid yard job')
    if any(a not in ids or b not in ids or a==b or not math.isfinite(t) or t<0 for a,b,t in cfg.vehicle_links) or len({b for a,b,t in cfg.vehicle_links})!=len(cfg.vehicle_links) or len({a for a,b,t in cfg.vehicle_links})!=len(cfg.vehicle_links):raise ValueError('invalid vehicle link')
    links={b:(a,t) for a,b,t in cfg.vehicle_links}
    for b in links:
        seen={b}; a=b
        while a in links:
            a=links[a][0]
            if a in seen:raise ValueError('vehicle link cycle')
            seen.add(a)
    states=[geometry(q,cfg) for q in requests];byid={s.req.train.id:s for s in states}
    for a,b,t in cfg.vehicle_links:
        x,y=byid[a],byid[b]
        if x.req.route[-1]!=y.req.route[0] or x.req.train.direction==y.req.train.direction:raise ValueError('link requires same terminal track and opposite direction')
    pass_gate={}
    for local,fast in cfg.prescribed_passes:
        if local not in byid or fast not in byid or local in pass_gate:raise ValueError('unknown or duplicate pass participant')
        a,b=byid[local],byid[fast];d=a.req.train.direction
        if d!=b.req.train.direction:raise ValueError('pass must share direction')
        loop=f'SB-{d}-LOOP';main=f'SB-{d}-MAIN';out='SB>HN:B01' if d=='DN' else 'SB>IC:B01'
        if not any(a.spans[i].rid==loop for i in a.stops) or main not in b.req.route or out not in a.req.route or out not in b.req.route or a.req.entry_s>b.req.entry_s:raise ValueError('pass requires earlier loop train with SB stop and later main train')
        pass_gate[local]=(fast,out)
    if set(pass_gate)&{v[0] for v in pass_gate.values()}:raise ValueError('chained prescribed passes not supported')
    for tid,station in cfg.phase_overrides:
        if tid not in byid or station not in [m.R[byid[tid].spans[i].rid].station for i in byid[tid].stops]:raise ValueError('phase override must refer to a scheduled stop')
    for (tid,rid),v in disturbances.items():
        if tid not in byid or rid not in [byid[tid].spans[i].rid for i in byid[tid].stops] or not math.isfinite(v) or v<0:raise ValueError('invalid disturbance')
    for s in states:
        if cfg.stochastic_enabled:
            s.primary_s=rng.uniform(0,cfg.entry_jitter_max_s);s.ready+=s.primary_s
    locks=[];active={};last_release={};last_entry={};entries=[];log=[]
    adj=old.ADJ
    def emit(now,event,s,**kw):
        if record:log.append(dict(time_s=now,event=event,train_id=s.req.train.id,**kw))
    def release(s,rid,now):
        l=s.locks[rid];l.end=now;active.pop(rid,None);last_release[rid]=l;emit(now,'RELEASE',s,resource=rid)
    def occ(l):return m.Occupancy(l.rid,l.start,l.end,l.owner,l.service)
    def grant(s,now):
        g=s.group+1;inds=s.groups[g];tid=s.req.train.id;svc=s.req.train.service
        # Do not reserve the shared exit until the specified passing train has entered
        # the outbound block. Existing release/headway checks still apply afterwards.
        if tid in pass_gate:
            fast,out=pass_gate[tid]
            if any(s.spans[i].rid==out for i in inds):
                if not any(p.rid==out and p.i in byid[fast].entered for p in byid[fast].spans):return 'PRESCRIBED_PASS',fast,out,out
        for i in inds:
            p=s.spans[i];r=p.rid;f=m.Occupancy(r,now,now,tid,svc)
            for q in [r,*sorted(adj[r])]:
                l=active.get(q)
                if l and l.owner!=tid:return 'OCCUPIED',l.owner,q,r
                l=last_release.get(q)
                if l and l.owner!=tid and now+EPS<l.end+m.following_gap(occ(l),f):return 'CLEARANCE',l.owner,q,r
                for e in external:
                    # Exogenous occupancy schedule: conservatively do not take a resource
                    # if a future external reservation exists, unless already released.
                    if e.resource==q and now<max(e.end+m.following_gap(e,f),e.start+entry_headway(e,f,cfg)):return 'EXTERNAL',e.owner,q,r
            l=last_entry.get(r)
            if l and l.owner!=tid:
                # Earliest possible front entry is bounded by distance / train speed.
                # The bound is deliberately conservative; never assume future releases.
                earliest=now+max(0,p.lo-s.x)/s.vmax
                if earliest+EPS<l.start+entry_headway(l,f,cfg):return 'HEADWAY',l.owner,r,r
        s.group=g;s.authority=max(s.authority,max(s.spans[i].hi for i in inds if m.R[s.spans[i].rid].kind=='block') if any(m.R[s.spans[i].rid].kind=='block' for i in inds) else s.x)
        for i in inds:
            p=s.spans[i];l=Lock(tid,svc,p.rid,now);locks.append(l);active[p.rid]=l;s.locks[p.rid]=l
        if g==0 and s.boundary_speed_in>0:
            # Boundary entry speed from legacy profile; cap by granted braking distance.
            v2=2*s.b*s.authority
            for lo,hi,cap in s.pieces:
                if lo>=s.authority-EPS:break
                v2=min(v2,cap*cap+2*s.b*lo)
            s.v=min(s.boundary_speed_in,math.sqrt(max(0,v2)))
        emit(now,'GRANT',s,group=g,authority_m=s.authority,resources='|'.join(s.spans[i].rid for i in inds))
        s.request_since=None;s.last_reason='';s.last_blocker='';s.last_request_group=-1;s.last_blocked_resource='';s.last_requested_resource=''
        return None
    # Resource front-entry markers use original coordinates, not extended route protection.
    coords={s.req.train.id:[] for s in states}
    for s in states:
        x=0.
        for p in s.spans:
            coords[s.req.train.id].append(x)
            if m.R[p.rid].kind=='block':x+=m.R[p.rid].length_km*1000
    def enter(s,now):
        tid=s.req.train.id
        if s.group<0:return
        for i in range(s.groups[s.group][-1]+1):
            if i in s.entered or coords[tid][i]>s.x+EPS:continue
            p=s.spans[i];s.entered.add(i)
            e=m.Occupancy(p.rid,now,now,tid,s.req.train.service);entries.append(e);last_entry[p.rid]=e
            emit(now,'FRONT_ENTER',s,resource=p.rid,position_m=s.x)
            if i in s.stops:
                # Stop positions are part of the braking envelope. Arrival cannot be moving.
                if s.v>1e-4:raise AssertionError('moving through scheduled stop')
                if s.admitted is None:s.admitted=now
                extra=disturbances.get((tid,p.rid),0.)
                if cfg.stochastic_enabled:extra+=rng.uniform(0,cfg.dwell_jitter_max_s)
                s.primary_s+=extra
                station=m.R[p.rid].station
                target=cfg.departure_targets.get((tid,station)) if cfg.timetable_mode!='off' and i<len(s.spans)-1 else None
                required=s.stops[i]
                if target is not None and cfg.timetable_mode=='recover':
                    d=s.stop_details[i];floor=next((sec for line,st,sec in cfg.dwell_floors if line==m.effective(s.req.train).line and st==station),0.)
                    required=min(required,max(d['procedure_s'],min(d['planned_s'],m.effective(s.req.train).dwell_s),floor))
                process_ready=now+required+extra
                s.dwell_until=max(process_ready,target) if target is not None else process_ready
                schedule_hold=max(0.,s.dwell_until-process_ready);s.timetable_hold_s+=schedule_hold
                s.last_stop=i;s.stop_times[i]=now
                s.stop_records[i]=dict(resource=p.rid,station=station,arrival_s=now,ready_s=s.dwell_until,departure_s=None,**s.stop_details[i],disturbance_s=extra,process_ready_s=process_ready,departure_target_s=target,timetable_hold_s=schedule_hold,effective_required_s=required)
                emit(now,'ARRIVE',s,resource=p.rid,dwell_s=s.stops[i],disturbance_s=extra,**s.stop_details[i])
        if s.admitted is None:s.admitted=now
        if len(s.entered)==len(s.spans) and s.arrived is None:
            s.arrived=now;s.dwell_until=max(s.dwell_until,now);emit(now,'DESTINATION',s)
    def clear(s,now):
        # No locks before admission; all locks must have been released by the first
        # tick at or after completion + clearance. Avoid scanning retired trains.
        if s.group<0 or (s.done and now>s.completion+cfg.station_clear_s+cfg.dt):return
        tid=s.req.train.id;L=m.effective(s.req.train).length_m
        for p in s.spans:
            l=s.locks.get(p.rid)
            if not l or math.isfinite(l.end) or p.i not in s.entered:continue
            # Point station storage proxy from v4.6: approach tail is inside platform after 20s.
            stored=any(i>p.i and coords[tid][i]+EPS>=p.hi and now>=t+cfg.station_clear_s and L<=400 for i,t in s.stop_times.items())
            if s.x>=p.hi+L-EPS or stored or (s.done and now>=s.completion+cfg.station_clear_s):release(s,p.rid,now)
    now=math.floor(min([s.ready for s in states]+[j[1] for j in jobs] or [0])/cfg.dt)*cfg.dt
    end=max((s.ready+sum(m.nominal_times(s.req.route,s.req.train.service,s.req.train))+sum(s.stops.values()) for s in states),default=now)+cfg.max_delay_s
    if jobs:end=max(end,max(j[1]+j[2] for j in jobs)+cfg.max_delay_s)
    def yard_grant(job,now):
        tid,t,d,resources=job
        for r in resources:
            f=m.Occupancy(r,now,now,tid,'BD_TURN')
            for q in [r,*sorted(adj[r])]:
                if q in active:return False
                l=last_release.get(q)
                if l and now+EPS<l.end+m.following_gap(occ(l),f):return False
        ls=[]
        for r in resources:
            l=Lock(tid,'BD_TURN',r,now);locks.append(l);active[r]=l;ls.append(l)
        running.append((now+d,ls));job_records.append(dict(train_id=tid,requested_s=t,start_s=now,wait_s=now-t,end_s=now+d,resources='|'.join(resources)))
        return True
    while now<=end+EPS:
        for finish,ls in list(running):
            if now+EPS>=finish:
                for l in ls:l.end=now;active.pop(l.rid,None);last_release[l.rid]=l
                running.remove((finish,ls))
        for s in states:
            clear(s,now)
            i=s.last_stop
            if i>=0 and i not in s.ready_logged and now+EPS>=s.dwell_until:
                s.ready_logged.add(i);emit(now,"STATION_READY",s,resource=s.spans[i].rid)
        if all(s.done for s in states) and not active and not pending:break
        eligible=[]
        for s in states:
            if s.done or now+EPS<s.ready or now+EPS<s.dwell_until or s.group+1>=len(s.groups):continue
            if s.group<0 and s.req.train.id in links:
                a,minimum=links[s.req.train.id];prev=byid[a]
                if prev.arrived is None or now+EPS<prev.arrived+minimum:continue
            # Do not reserve beyond the next scheduled stop before its dwell finishes.
            if s.group>=0 and s.groups[s.group][-1] in s.stops and s.groups[s.group][-1] not in s.entered:continue
            if s.group>=0 and s.authority-s.x>s.v*s.v/(2*s.b)+cfg.lookahead_m+EPS:continue
            if s.request_since is None:s.request_since=now
            eligible.append(s)
        ready_jobs=[j for j in pending if j[1]<=now+EPS]
        queue=[(z.request_since,z.req.train.id,False,z) for z in eligible]+[(j[1],j[0],True,j) for j in ready_jobs]
        pol=cfg.dispatch_policy
        qkey=(lambda z:(z[0],z[1])) if pol is None else (lambda z:pol.sort_key(z[3],z[0],z[1],now) if not z[2] else (0,z[0],z[1]))  # policy keys are (rank>=0, ...)
        for _,_,is_yard,s in sorted(queue,key=qkey):
            if is_yard:
                if yard_grant(s,now):pending.remove(s)
                continue
            bad=pol.hold(s,now,states) if pol is not None else None
            bad=bad or grant(s,now)
            if bad:
                if (bad[0],bad[1],s.group+1,bad[2],bad[3])!=(s.last_reason,s.last_blocker,s.last_request_group,s.last_blocked_resource,s.last_requested_resource):emit(now,'DENIED',s,reason=bad[0],blocker=bad[1],group=s.group+1,blocked_resource=bad[2],requested_resource=bad[3])
                s.last_reason,s.last_blocker,s.last_blocked_resource,s.last_requested_resource=bad;s.last_request_group=s.group+1
            else:enter(s,now)
        for s in states:
            if s.done or now+EPS<s.ready:continue
            if s.arrived is not None:
                if now+EPS>=s.dwell_until:s.done=True;s.completion=now;emit(now,'COMPLETE',s)
                continue
            if s.group<0 or now+EPS<s.dwell_until:continue
            # End of currently granted movement or next not-yet-entered scheduled stop.
            stop=min([s.authority]+[coords[s.req.train.id][i] for i in s.stops if i not in s.entered and i<=s.groups[s.group][-1]])
            if s.departure is None and stop>s.x+EPS:s.departure=now
            end_speed=s.boundary_speed_out if s.group==len(s.groups)-1 and stop==s.length else 0.
            was_at_station=s.last_stop>=0 and abs(s.x-coords[s.req.train.id][s.last_stop])<EPS
            prepare_leg(s,cfg,now)
            used=move(s,cfg.dt,stop,end_speed)
            if was_at_station and used>EPS and s.stop_records[s.last_stop]["departure_s"] is None:
                s.stop_records[s.last_stop]["departure_s"]=now
                emit(now,"STATION_DEPART",s,resource=s.spans[s.last_stop].rid,additional_hold_s=max(0,now-s.dwell_until))
            s.moving_s+=used
            if s.x>s.authority+EPS:raise AssertionError("authority exceeded")
            # Front-entry events quantized to end of current clock tick; stop arrivals exact
            # within motion step are intentionally rounded up for causal resource decisions.
            enter(s,now+cfg.dt)
            if used<cfg.dt-EPS and s.arrived is None and now+cfg.dt>=s.dwell_until-EPS:
                w=cfg.dt-used;s.stationary_s+=w
                if was_at_station and used<EPS:s.station_hold_s+=w
                else:s.signal_hold_s+=w
            if record and (int(round((now+cfg.dt)/cfg.dt))%max(1,round(5/cfg.dt))==0 or s.x==stop):s.samples.append((now+cfg.dt,s.x,s.v*3.6,s.authority))
        now+=cfg.dt
    status='ok' if all(s.done for s in states) and not active and not pending else 'limit'
    violations=validate(locks,entries,cfg,external)
    if violations:status='invalid'
    log.sort(key=lambda e:e["time_s"])
    result=Result(states,log,locks,entries,status,'' if status=='ok' else 'unfinished or conflicting resource history',violations)
    result.yard_records=job_records
    return result

def validate(locks,entries,cfg,external=()):
    errors=[];by=defaultdict(list)
    for l in locks:by[l.rid].append(l)
    for e in external:by[e.resource].append(Lock(e.owner,e.service,e.resource,e.start,e.end))
    seen=set()
    for r,ls in list(by.items()):
        for q in [r,*old.ADJ[r]]:
            for a in ls:
                for b in by[q]:
                    if a.owner==b.owner or (id(a),id(b)) in seen or (id(b),id(a)) in seen:continue
                    seen.add((id(a),id(b)));x,y=sorted((a,b),key=lambda z:z.start)
                    if y.start+EPS<x.end+m.following_gap(m.Occupancy(x.rid,x.start,x.end,x.owner,x.service),m.Occupancy(y.rid,y.start,y.end,y.owner,y.service)):errors.append(('reservation',x.owner,y.owner,x.rid,y.rid))
    by=defaultdict(list)
    owned={(l.owner,l.rid):l for l in locks}
    for e in entries:
        l=owned.get((e.owner,e.resource))
        if l is None or not l.start-EPS<=e.start<=l.end+EPS:errors.append(("unreserved_entry",e.owner,e.resource))
        if m.R[e.resource].kind=='block':by[e.resource].append(e)
    for e in external:
        if m.R[e.resource].kind=="block":by[e.resource].append(e)
    for r,ls in list(by.items()):
        ls.sort(key=lambda e:e.start)
        for a,b in zip(ls,ls[1:]):
            if b.start+EPS<a.start+entry_headway(a,b,cfg):errors.append(('headway',a.owner,b.owner,r))
    return errors
