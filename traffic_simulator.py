"""Deterministic offline traffic replay; no optimization or real signaling authority.
Fixed input routes, immutable earlier reservations, conservative FIFO on common blocks.
The complete movement is reserved atomically (not a live dispatch/ATP implementation).
"""
from dataclasses import dataclass, field, replace, asdict
from collections import defaultdict
import math
import yongsan_cheongnyangni_model_v4_6 as m
EPS=1e-7

@dataclass(frozen=True)
class Policy:
    headway: m.HeadwayPolicy=field(default_factory=m.HeadwayPolicy)
    route_setup_s: float=0 # additional sensitivity only; inherited clearance already included
    mode: str='station' # station, speed, signal, hybrid
    max_delay_s: float=14400
    max_iterations: int=600
    def __post_init__(self):
        if self.mode not in ('station','speed','signal','hybrid') or not math.isfinite(self.route_setup_s) or self.route_setup_s<0 or not math.isfinite(self.max_delay_s) or self.max_delay_s<=0 or self.max_iterations<1: raise ValueError('invalid policy')

@dataclass(frozen=True)
class Request:
    train: m.Train
    route: list[str]
    entry_s: float
    signal_candidates: tuple[str,...]=() # research-only positions, never auto inferred

@dataclass(frozen=True)
class Cause:
    resource: str
    blocker_resource: str
    blocker: str
    reason: str
    requested_s: float
    allowed_s: float
    required_delay_s: float

@dataclass
class Result:
    request: Request
    plan: m.Plan
    trace: list=field(default_factory=list) # revision log, NOT additive accounting
    @property
    def entry_delay(self): return self.plan.entry_s-self.request.entry_s
    @property
    def holding(self): return sum(self.plan.waits_s.values())
    @property
    def motion_delay(self):
        p=self.plan; r=self.request
        return sum(m.nominal_times(p.route,p.train.service,p.train))-sum(m.nominal_times(r.route,r.train.service,r.train))
    @property
    def completion_delay(self): return self.entry_delay+self.holding+self.motion_delay

class Infeasible(RuntimeError): pass

ADJ=defaultdict(set)
for a,b in m.CONFLICTS: ADJ[a].add(b); ADJ[b].add(a)

def reservations(p,policy):
    # Reserve approach and tail as v4.5; optional setup lead time, not a new travel duration.
    return [replace(x,start=x.start-policy.route_setup_s) if m.R[x.resource].kind in ('route','link') else x for x in m.occupancies(p)]

def comparable(a,b): return a.resource==b.resource or b.resource in ADJ[a.resource]

def after(a,b,policy):
    """Earliest reservation start for b AFTER a; max, not sum, of independent restrictions."""
    g=a.end+m.following_gap(a,b); h=m.operational_headway(a,b,policy.headway)
    return max(g,a.start+h) if h else g

def reason(a,b,policy):
    h=m.operational_headway(a,b,policy.headway)
    if h and a.start+h>=a.end+m.following_gap(a,b): return 'HEADWAY'
    if a.resource!=b.resource or m.R[b.resource].kind in ('route','link'): return 'JUNCTION_CONFLICT'
    if m.R[b.resource].kind=='track': return 'PLATFORM_OCCUPIED'
    return 'BLOCK_OCCUPIED'

def issues(p, prior, policy, fifo=True, precedence=None):
    """All violations; common directional blocks follow insertion order, except external occupancy.
    For other resources either temporal order is allowed if intervals fit.
    """
    found=[]
    for b in reservations(p,policy):
        for a in prior.get(b.resource,[]) + [x for rid in ADJ[b.resource] for x in prior.get(rid,[])]:
            if a.owner==b.owner: continue
            if precedence is not None and a.train_id is not None:
                decision=precedence.get((a.owner,a.resource,b.owner,b.resource))
                if decision is False: continue
                if decision is True:
                    allowed=after(a,b,policy)
                    if b.start<allowed-EPS: found.append(Cause(b.resource,a.resource,a.owner,reason(a,b,policy),b.start,allowed,allowed-b.start))
                    continue
            force=fifo and a.train_id is not None and a.resource==b.resource and m.R[b.resource].kind=='block'
            if not force and a.start>=after(b,a,policy)-EPS: continue
            allowed=after(a,b,policy)
            if b.start<allowed-EPS:
                found.append(Cause(b.resource,a.resource,a.owner,reason(a,b,policy) if a.train_id is not None else 'EXTERNAL_TRAFFIC',b.start,allowed,allowed-b.start))
    return sorted(found,key=lambda x:(x.requested_s,-x.required_delay_s,x.resource,x.blocker,x.blocker_resource))

def group(xs):
    d=defaultdict(list)
    for x in xs:d[x.resource].append(x)
    return d

def holds_before(p,c,signal_candidates=()):
    s=m.effective(p.train); out=[]
    for i,(rid,a,b) in enumerate(m.plan_events(p)):
        r=m.R[rid]
        if b>c.requested_s+EPS or rid==c.resource or i==len(p.route)-1:continue
        if r.kind=='track' and (r.platform and r.station in s.stops or rid.startswith('WS-TB')):out.append((i,rid,'station'))
        if rid in signal_candidates and r.kind=='block' and i+1<len(p.route) and m.R[p.route[i+1]].kind=='block':out.append((i,rid,'signal'))
    return out

def try_speed(p,c,prior,policy,precedence=None):
    # Deterministic reaction: cap at successive 10 km/h reductions in last up-to-three
    # consecutive blocks before conflict. Accept only if it eliminates that violation
    # and introduces no violation at/before that time. Not calibrated driving behavior.
    i=p.route.index(c.resource)
    candidates=[]
    for rid,a,b in reversed(m.plan_events(p)[:i]):
        if b>c.requested_s+EPS: continue
        if m.R[rid].kind!='block': break
        if rid in p.train.signal_stop_after: break
        candidates.append(rid)
        if len(candidates)==3:break
    if not candidates:return None
    base=m.route_speed_caps(p.route,p.train.service,p.train)
    for cap in (80,70,60,50,40,30,20):
        caps=dict(p.train.traffic_caps_kmh)
        for rid in candidates:caps[rid]=min(caps.get(rid,math.inf),base[rid],cap)
        if caps==p.train.traffic_caps_kmh:continue
        q=replace(p,train=replace(p.train,traffic_caps_kmh=caps))
        try: new=issues(q,prior,policy,precedence=precedence)
        except ValueError:continue
        if any(x.resource==c.resource and x.blocker==c.blocker for x in new):continue
        if any(x.requested_s<c.requested_s-EPS for x in new):continue
        return q
    return None

def resolve(req,prior,policy,initial=None,precedence=None):
    p=initial or m.Plan(req.train,list(req.route),req.entry_s); trace=[]
    if len(set(req.signal_candidates))!=len(req.signal_candidates):raise ValueError('duplicate signal candidate')
    for rid in req.signal_candidates:
        if rid not in p.route or m.R[rid].kind!='block' or p.route.index(rid)+1>=len(p.route) or m.R[p.route[p.route.index(rid)+1]].kind!='block':raise ValueError('invalid signal candidate')
    m.plan_events(p)
    for _ in range(policy.max_iterations):
        if m.plan_events(p)[-1][2]-m.plan_events(m.Plan(req.train,req.route,req.entry_s))[-1][2]>policy.max_delay_s:raise Infeasible(f'{req.train.id}: delay limit')
        bad=issues(p,prior,policy,precedence=precedence)
        if not bad:return Result(req,p,trace)
        c=bad[0]
        if policy.mode in ('speed','hybrid') and m.R[c.resource].kind=='block':
            q=try_speed(p,c,prior,policy,precedence)
            if q is not None:
                p=q;trace.append(dict(action='SPEED_REGULATION',**asdict(c)));continue
        hs=holds_before(p,c,req.signal_candidates if policy.mode in ('signal','hybrid') else ())
        # If a previously added hold itself creates occupancy conflict, move it upstream.
        # Discard downstream holds when backing up; retained speed caps are conservative.
        if hs:
            i,rid,kind=hs[-1]; waits={k:v for k,v in p.waits_s.items() if p.route.index(k)<=i}
            if kind=='signal' and rid not in p.train.signal_stop_after:
                p=replace(p,train=replace(p.train,signal_stop_after=tuple((*p.train.signal_stop_after,rid))))
                trace.append(dict(action='BRAKE_TO_SIGNAL',hold_resource=rid,**asdict(c)));continue
            waits[rid]=waits.get(rid,0)+c.required_delay_s
            p=replace(p,waits_s=waits)
            trace.append(dict(action='SIGNAL_HOLD' if kind=='signal' else 'STATION_HOLD',hold_resource=rid,**asdict(c)))
        else:
            # Boundary queue is OUTSIDE modeled resources; no invisible onboard waiting.
            p=replace(p,entry_s=p.entry_s+c.required_delay_s,waits_s={})
            trace.append(dict(action='BOUNDARY_HOLD',hold_resource='OUTSIDE',**asdict(c)))
    raise Infeasible(f'{req.train.id}: iteration limit; no partial movement committed')

def final_validate(plans,policy,external=()):
    errors=m.validate_schedule(plans,external=external,headway_policy=policy.headway)
    # Independent verification of optional route setup windows, in addition to base model.
    xs=[x for p in plans for x in reservations(p,policy)]+list(external)
    by=group(xs)
    for a in xs:
        for b in by[a.resource]+[y for rid in ADJ[a.resource] for y in by[rid]]:
            if a.owner>=b.owner:continue
            if b.start<after(a,b,policy)-1e-8 and a.start<after(b,a,policy)-1e-8:
                errors.append(f'Reservation conflict {a.owner}/{b.owner}: {a.resource} vs {b.resource}')
    return errors

def simulate(requests,policy=Policy(),external=()):
    """Caller order is the exogenous reservation order; no train/route reordering.
    Validate each full plan before commit. Explicit vehicle turns are not inferred.
    """
    requests=list(requests); external=list(external)
    if len({r.train.id for r in requests})!=len(requests):raise ValueError('duplicate train id')
    if set(r.train.id for r in requests)&set(x.owner for x in external):raise ValueError('external owner collision')
    if m.validate_schedule([],external=external,headway_policy=policy.headway):raise Infeasible('invalid external reservations')
    prior=group(external); results=[]
    for req in requests:
        r=resolve(req,prior,policy)
        for x in reservations(r.plan,policy):prior[x.resource].append(x)
        results.append(r)
    errors=final_validate([r.plan for r in results],policy,external)
    if errors:raise Infeasible('final validation: '+str(errors[:3]))
    return results

def prescribed_overtake(local,fast,policy=Policy()):
    """Replay an explicitly ordered SB pass (two trains only). No route selection.
    Slow train first upstream, fast train first downstream. Delay fast outside, slow at loop.
    """
    d=local.train.direction; loop=f'SB-{d}-LOOP'; main=f'SB-{d}-MAIN'
    if fast.train.direction!=d or loop not in local.route or main not in fast.route or 'SB' not in m.effective(local.train).stops:raise ValueError('invalid prescribed overtake')
    a=m.Plan(local.train,local.route,local.entry_s); b=m.Plan(fast.train,fast.route,fast.entry_s)
    la=local.route.index(loop); fb=fast.route.index(main); trace_a=[];trace_b=[]
    for _ in range(policy.max_iterations):
        if a.entry_s-local.entry_s+sum(a.waits_s.values())>policy.max_delay_s or b.entry_s-fast.entry_s>policy.max_delay_s:raise Infeasible("overtake delay limit")
        da=db=0.; ca=cb=None
        for x in reservations(a,policy):
            for y in reservations(b,policy):
                if not comparable(x,y):continue
                i=local.route.index(x.resource); j=fast.route.index(y.resource)
                if i<la and j<=fb:
                    need=after(x,y,policy)-y.start
                    if need>db:db=need;cb=(x,y)
                elif i>la and j>=fb:
                    need=after(y,x,policy)-x.start
                    if need>da:da=need;ca=(y,x)
                else:
                    # No invented crossing order for unexpected topology.
                    if y.start<after(x,y,policy)-EPS and x.start<after(y,x,policy)-EPS:raise Infeasible('unexpected overlap during prescribed pass')
        if db>EPS:
            b=replace(b,entry_s=b.entry_s+db);trace_b.append(dict(action='BOUNDARY_HOLD',reason='OVERTAKING_PRECEDENCE',required_delay_s=db,resource=cb[1].resource));continue
        if da>EPS:
            a=replace(a,waits_s={loop:a.waits_s.get(loop,0)+da});trace_a.append(dict(action='STATION_HOLD',reason='OVERTAKING',required_delay_s=da,resource=ca[1].resource,hold_resource=loop));continue
        if final_validate([a,b],policy):raise Infeasible('prescribed overtake failed validation')
        return Result(local,a,trace_a),Result(fast,b,trace_b)
    raise Infeasible('overtake iteration limit')

def nominal_precedence(requests,policy):
    """Exogenous local order at each common corridor entry, based on unimpeded plans.
    Not live FCFS: no order optimization, no dynamic priority. No pass unless explicitly replayed.
    A common directional block order is preserved over all shared blocks of a train pair.
    Other conflicting resources follow nominal request times (including approach reservation).
    """
    ps=[m.Plan(r.train,r.route,r.entry_s) for r in requests]
    occ=[reservations(p,policy) for p in ps]; decisions={}
    for i,a in enumerate(occ):
        for b in occ[i+1:]:
            bmap={y.resource:y for y in b}
            common=next(((x,bmap[x.resource]) for x in a if m.R[x.resource].kind=='block' and x.resource in bmap),None)
            def key(x):return (x.start,x.owner)
            same_order=key(common[0])<=key(common[1]) if common else None
            for x in a:
                for rid in (x.resource,*ADJ[x.resource]):
                    y=bmap.get(rid)
                    if y is None:continue
                    # Same corridor order on same directional blocks; other resources use nominal order.
                    first=same_order if x.resource==y.resource and m.R[x.resource].kind=='block' else key(x)<=key(y)
                    decisions[x.owner,x.resource,y.owner,y.resource]=first
                    decisions[y.owner,y.resource,x.owner,x.resource]=not first
    return decisions

def simulate_local(requests,policy=Policy(),external=(),max_rounds=60):
    """Fixed local precedence replay with repeated forward propagation.
    No search over train order/routes; if precedence creates a cycle, report infeasibility.
    Full-route lookahead is a planning abstraction, not a live signaling controller.
    """
    requests=list(requests); external=list(external)
    if len({r.train.id for r in requests})!=len(requests):raise ValueError('duplicate train id')
    if set(r.train.id for r in requests)&set(x.owner for x in external):raise ValueError('external owner collision')
    if m.validate_schedule([],external=external,headway_policy=policy.headway):raise Infeasible('invalid external reservations')
    decisions=nominal_precedence(requests,policy)
    results=[Result(r,m.Plan(r.train,r.route,r.entry_s)) for r in requests]
    for _ in range(max_rounds):
        changed=False
        for i,r in enumerate(results):
            prior=group(external+[x for j,q in enumerate(results) if j!=i for x in reservations(q.plan,policy)])
            q=resolve(r.request,prior,policy,initial=r.plan,precedence=decisions)
            if q.trace:
                changed=True;results[i]=Result(r.request,q.plan,r.trace+q.trace)
        if not changed:
            err=final_validate([r.plan for r in results],policy,external)
            if err:raise Infeasible('final validation: '+str(err[:3]))
            return results
    raise Infeasible('local precedence did not converge; possible cycle; no partial result returned')
