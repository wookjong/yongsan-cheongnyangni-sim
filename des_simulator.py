"""Causal, rolling movement-authority DES for research, not a real interlocking.
Fixed routes; FCFS by local request time; no optimization. Movement between planned
stops is committed atomically. No speed changes inside a committed segment.
Uses v4.6 nominal trajectory and conservative tail/route occupancy proxies.
"""
from dataclasses import dataclass, field, replace
from collections import defaultdict
import math
import yongsan_cheongnyangni_model_v4_6 as m
import traffic_simulator as old
EPS=1e-6
@dataclass
class State:
    request: old.Request
    plan: m.Plan
    cuts: list[int]
    cursor: int=-1
    ready: float=0.
    retry: float=0.
    booked: list=field(default_factory=list)
    done: bool=False
    events: list=field(default_factory=list)
    disturbances: dict=field(default_factory=dict)
    trace: list=field(default_factory=list)

@dataclass
class Simulation:
    states: list
    events: list
    status: str
    reason: str=''
    @property
    def plans(self): return [s.plan for s in self.states if s.done]


def cuts_for(req):
    p=req.route; s=m.effective(req.train)
    return [i for i,r in enumerate(p) if (m.R[r].kind=='track' and (m.R[r].station in s.stops and m.R[r].platform or r.startswith('WS-TB'))) or r in req.train.signal_stop_after or i==len(p)-1]


def run(requests,policy=old.Policy(),external=(),disturbances=None,limit=100000):
    """Disturbances: {(train_id, resource_id): seconds}, revealed at arrival/ready.
    External intervals are exogenous known bookings. Positive waits only at stops.
    Block signal stops must be explicitly configured on Train; not auto-invented.
    """
    if policy.route_setup_s!=0: raise ValueError('DES additional setup lead is not supported; inherited route approach/clearance proxies remain')
    if policy.mode!='station': raise ValueError('DES only supports fixed-profile station/explicit signal holding; use v4.6 for offline speed sensitivity')
    requests=list(requests); external=list(external); disturbances=disturbances or {}
    ids={r.train.id for r in requests}
    if len(ids)!=len(requests) or ids&{x.owner for x in external}: raise ValueError('duplicate owner')
    if m.validate_schedule([],external=external,headway_policy=policy.headway):raise ValueError('invalid external occupancy')
    states=[]; log=[]; seq=0
    def emit(now,kind,tid='',**kw):
        nonlocal seq
        seq+=1;log.append(dict(time_s=now,seq=seq,event=kind,train_id=tid,**kw))
    for r in requests:
        p=m.Plan(r.train,r.route,r.entry_s);m.plan_events(p)
        if not set(r.train.signal_stop_after)<=set(r.signal_candidates):raise ValueError('signal stops must be explicitly supplied as candidates')
        c=cuts_for(r); states.append(State(r,p,c,ready=r.entry_s,retry=r.entry_s))
    for (tid,rid),v in disturbances.items():
        st=next((s for s in states if s.request.train.id==tid),None)
        if st is None or rid not in [st.request.route[i] for i in st.cuts[:-1]] or not math.isfinite(v) or v<0:raise ValueError('invalid disturbance')
        st.disturbances[rid]=v
    # Finite bookings are immutable after grant; open destination locks are closed on departure.
    def candidate(st,now):
        target=st.cuts[0] if st.cursor<0 else st.cuts[st.cuts.index(st.cursor)+1]
        p=st.plan
        if st.cursor<0: q=replace(p,entry_s=now)
        else:
            rid=p.route[st.cursor];ev=m.plan_events(p);delta=now-ev[st.cursor][2]
            if delta<-EPS:raise AssertionError('departure before ready')
            q=replace(p,waits_s={**p.waits_s,rid:p.waits_s.get(rid,0)+delta}) if delta>EPS else p
        occ=old.reservations(q,policy)[:target+1]
        if target<len(q.route)-1:
            # Determine which approach/tail resources remain occupied if destination is held.
            rid=q.route[target]; hold=replace(q,waits_s={**q.waits_s,rid:q.waits_s.get(rid,0)+1e6})
            longer=old.reservations(hold,policy)[:target+1]
            occ=[replace(x,end=math.inf) if y.end>x.end+EPS or x.resource==rid else x for x,y in zip(occ,longer)]
        # Past grants cannot shift; finite clearance already promised cannot be extended.
        for a,b in zip(st.booked,occ):
            if abs(a.start-b.start)>EPS or (math.isfinite(a.end) and abs(a.end-b.end)>EPS):
                raise AssertionError(f'past reservation changed: {a.resource}, {a}, {b}')
        return q,target,occ
    def blockers(st,occ):
        other=defaultdict(list)
        for x in external:other[x.resource].append(x)
        for s in states:
            if s is not st:
                for x in s.booked:other[x.resource].append(x)
        out=[]
        for b in occ:
            for a in other[b.resource]+[x for rid in old.ADJ[b.resource] for x in other[rid]]:
                if a.start>=old.after(b,a,policy)-EPS or b.start>=old.after(a,b,policy)-EPS:continue
                out.append((a,b,old.after(a,b,policy)-b.start))
        return out
    now=min((s.ready for s in states),default=0.)
    for iteration in range(limit):
        if all(s.done for s in states):
            err=old.final_validate([s.plan for s in states],policy,external)
            return Simulation(states,sorted(log,key=lambda x:(x['time_s'],x['seq'])),'ok' if not err else 'invalid',str(err[:5]) if err else '')
        active=sorted((s for s in states if not s.done and s.ready<=now+EPS and s.retry<=now+EPS),key=lambda s:(s.ready,s.request.train.id))
        changed=False
        for st in active:
            tid=st.request.train.id
            if now-st.ready>policy.max_delay_s or now-st.request.entry_s>sum(m.nominal_times(st.plan.route,st.plan.train.service,st.plan.train))+policy.max_delay_s:
                return Simulation(states,log,'limit',f'{tid}: delay limit')
            emit(now,'REQUEST',tid,resource=st.plan.route[st.cuts[0] if st.cursor<0 else st.cuts[st.cuts.index(st.cursor)+1]])
            q,target,occ=candidate(st,now);bad=blockers(st,occ)
            if bad:
                # Infinite lock: retry on a subsequent grant/closure, not a fabricated release time.
                finite=[delta for _,_,delta in bad if math.isfinite(delta)]
                st.retry=math.inf if any(not math.isfinite(d) for _,_,d in bad) else now+max(EPS*10,max(finite))
                b=next(((a,b,d) for a,b,d in bad if not math.isfinite(d)),max(bad,key=lambda x:x[2]));a,x,d=b
                emit(now,'DENIED',tid,resource=x.resource,blocker=a.owner,blocker_resource=a.resource,reason=old.reason(a,x,policy),retry_s=st.retry if math.isfinite(st.retry) else None)
                st.trace.append((now,x.resource,a.owner));continue
            ev=m.plan_events(q); old_cursor=st.cursor
            if now>st.ready+EPS:emit(now,'HOLD_END',tid,resource=q.route[old_cursor] if old_cursor>=0 else 'OUTSIDE',wait_s=now-st.ready)
            emit(now,'GRANT',tid,resource=q.route[target],from_resource=q.route[old_cursor] if old_cursor>=0 else 'OUTSIDE')
            for i in range(old_cursor+1,target+1):
                rid,a,b=ev[i];emit(a,'FRONT_ENTER',tid,resource=rid)
                if i!=target:emit(b,'FRONT_EXIT',tid,resource=rid)
            if old_cursor>=0:emit(now,'FRONT_EXIT',tid,resource=q.route[old_cursor])
            for k,x in enumerate(occ):
                if k>=len(st.booked):
                    emit(now,'RESERVE',tid,resource=x.resource,reserved_start_s=x.start,reserved_end_s=x.end if math.isfinite(x.end) else None)
                    if math.isfinite(x.end):emit(x.end,'RELEASE',tid,resource=x.resource)
                elif not math.isfinite(st.booked[k].end) and math.isfinite(x.end):
                    emit(now,'CLOSE_RESERVATION',tid,resource=x.resource,reserved_end_s=x.end)
                    emit(x.end,'RELEASE',tid,resource=x.resource)
            st.plan=q;st.cursor=target;st.booked=occ;changed=True
            if target==len(q.route)-1:
                st.done=True;emit(ev[target][2],'FRONT_EXIT',tid,resource=q.route[target]);emit(ev[target][2],'COMPLETE',tid)
            else:
                rid=q.route[target];st.ready=ev[target][2];st.retry=st.ready
                emit(st.ready,'READY',tid,resource=rid)
                if rid in st.disturbances:
                    w=st.disturbances.pop(rid)
                    if w:
                        emit(st.ready,'DISTURBANCE',tid,resource=rid,wait_s=w)
                        st.ready+=w;st.retry=st.ready
            # Wake previous denied requests when another movement commits, even if finite retry was later.
            for s in states:
                if s is not st and not s.done and s.ready<=now+EPS:s.retry=now
        if changed:continue
        future=[max(s.ready,s.retry) for s in states if not s.done and max(s.ready,s.retry)>now+EPS and math.isfinite(max(s.ready,s.retry))]
        if not future:return Simulation(states,sorted(log,key=lambda x:(x['time_s'],x['seq'])),'blocked','No further finite event; open reservation wait cycle or blocked terminal')
        now=min(future)
    return Simulation(states,log,'limit','event iteration limit')
