"""v4.24 Phase 4 — dispatching (control) policies, separate from the engine and from any optimizer.

Every policy here is a HYPOTHESIS about how the controller might decide, not a verified Korail rule.
The engine calls, per simulation step, for every train requesting movement authority:
    sort_key(state, request_since, train_id, now) -> tuple (first element >= 0)  # order of processing
    hold(state, now, states) -> None | (reason, blocker_id, blocked_resource, requested_resource)
A hold only DELAYS a grant; all physical/occupancy/headway checks still apply afterwards.
cfg.dispatch_policy=None reproduces the v4.23 behaviour (first come, first served by request time, then id).
"""
import math
import yongsan_cheongnyangni_model_v4_6 as m

CLASS_RANK={'KTX':0,'ITX':1,'GJX':2,'GJ':3,'BD':3,'BD_TURN':3,'FRT':4}

class Policy:
    name='fcfs'
    def sort_key(self,s,since,tid,now):return (0,since,tid)
    def hold(self,s,now,states):return None
    def describe(self):return self.name

class ClassPriority(Policy):
    """Among simultaneous requests, higher class first (KTX > ITX > GJX > GJ/BD > FRT). Hypothesis."""
    name='class_priority'
    def __init__(self,rank=None):self.rank=dict(CLASS_RANK if rank is None else rank)
    def sort_key(self,s,since,tid,now):return (self.rank.get(m.effective(s.req.train).line,9),since,tid)

class PlannedOrder(Policy):
    """Keep the timetable order at the corridor entry: a train may not take its first block while another
    train merging onto the same first main-line block (v4.24 fix: was same boundary track), with an EARLIER planned entry, has not entered yet and is expected
    within `horizon_s` (ready time). Hypothesis of 'maintain sequence' control; no merges inside the corridor."""
    name='planned_order'
    def __init__(self,planned,horizon_s=300.):self.planned=dict(planned);self.h=float(horizon_s)
    def sort_key(self,s,since,tid,now):return (0,self.planned.get(tid,since),tid)
    @staticmethod
    def merge_block(s):
        # first main-line block: trains from different boundary tracks (e.g. CR-5 / CR-6) merge here
        return next((r for r in s.req.route if m.R[r].kind=='block'),s.req.route[0])
    def hold(self,s,now,states):
        if s.group>=0:return None
        tid=s.req.train.id;p=self.planned.get(tid)
        if p is None:return None
        mb=self.merge_block(s)
        for o in states:
            if o is s or o.done or o.group>=0 or self.merge_block(o)!=mb:continue
            q=self.planned.get(o.req.train.id)
            if q is not None and q<p and o.ready<=now+self.h:
                return ('POLICY_ORDER',o.req.train.id,mb,s.req.route[0])
        return None
    def describe(self):return f'{self.name}(h={self.h:.0f})'

class KTXFirstAtMerge(PlannedOrder):
    """PlannedOrder + (Phase 7d hypothesis) the planned order also holds at the first main-line block when trains are
    ALREADY in the corridor start station: a non-KTX train may not take the merge block while a KTX planned before it
    on the same merge block has not been granted it yet and will be ready to leave within `ktx_h_s`.
    Why: PlannedOrder only orders the corridor ENTRY. A late KTX UP enters CR first, but the local held behind it
    has a 1-min dwell and leaves CR first, so the KTX follows it through the corridor (Oct, very late KTX: model
    +198 s in the corridor, observed +7 s)."""
    name='ktx_first_at_merge'
    def __init__(self,planned,horizon_s=300.,ktx_h_s=180.):super().__init__(planned,horizon_s);self.kh=float(ktx_h_s)
    @staticmethod
    def _gi(s,rid):
        return next((g for g,grp in enumerate(s.groups) if any(s.spans[i].rid==rid for i in grp)),None)
    def hold(self,s,now,states):
        r=super().hold(s,now,states)
        if r or s.group<0 or m.effective(s.req.train).line=='KTX':return r
        tid=s.req.train.id;p=self.planned.get(tid);mb=self.merge_block(s)
        if p is None or self._gi(s,mb)!=s.group+1:return None
        for o in states:
            if o is s or o.done or m.effective(o.req.train).line!='KTX' or self.merge_block(o)!=mb:continue
            q=self.planned.get(o.req.train.id);g=self._gi(o,mb)
            if q is None or q>=p or g is None or o.group>=g:continue
            ready=max(o.ready,o.dwell_until) if o.group>=0 else o.ready
            if ready<=now+self.kh:return ('POLICY_KTX_FIRST',o.req.train.id,mb,s.req.route[0])
        return None
    def describe(self):return f'{self.name}(h={self.h:.0f},ktx_h={self.kh:.0f})'

class DelayedFirst(Policy):
    """Among simultaneous requests, the train most behind its planned entry first. Hypothesis."""
    name='delayed_first'
    def __init__(self,planned):self.planned=dict(planned)
    def sort_key(self,s,since,tid,now):
        p=self.planned.get(tid);delay=(now-p) if p is not None else 0.
        return (0,-delay,since,tid)

def build(name,planned=None,**kw):
    if name in (None,'none','fcfs'):return None
    if name=='class_priority':return ClassPriority()
    if name=='planned_order':return PlannedOrder(planned or {},**kw)
    if name=='delayed_first':return DelayedFirst(planned or {})
    raise ValueError('unknown policy '+str(name))

# ---------------------------------------------------------------- dynamic Seobinggo passing (hypothesis rule)
FAST=('ITX','KTX');LOCAL=('GJ',)

def _sb_time(st):
    """Simulated time at Seobinggo: stop arrival, else interpolated passage (needs record=True samples)."""
    for r in st.stop_records.values():
        if r['station']=='SB':return r['arrival_s']
    x=next((loc for loc,n in st.passage_positions if n=='SB'),None)
    if x is None:return None
    for (t0,x0,_,_),(t1,x1,_,_) in zip(st.samples,st.samples[1:]):
        if x0<=x<=x1 and x1>x0:return t0+(t1-t0)*(x-x0)/(x1-x0)
    return None

def sb_pass_candidates(res,line_of,window_s=300.,min_wait_s=60.,existing=()):
    """Pairs (local, fast): the fast train waited >= min_wait_s for authority behind that local, both run the
    same direction, the local stops at SB and entered first, and the fast train reaches SB within window_s
    after the local arrives there. HYPOTHESIS of a controller rule, not a verified Korail procedure."""
    st={s.req.train.id:s for s in res.states};wait={};pend={}
    for e in res.events:
        if e['event'] not in ('DENIED','GRANT'):continue
        k=(e['train_id'],e['group']);p=pend.pop(k,None)
        if p is not None and p.get('blocker'):wait[(p['blocker'],e['train_id'])]=wait.get((p['blocker'],e['train_id']),0.)+e['time_s']-p['time_s']
        if e['event']=='DENIED':pend[k]=e
    used_local={a for a,b in existing};used_fast={b for a,b in existing};out=[]
    for (L,F),w in sorted(wait.items(),key=lambda kv:-kv[1]):
        if w<min_wait_s or L not in st or F not in st:continue
        a,b=st[L],st[F]
        if line_of(a) not in LOCAL or line_of(b) not in FAST or a.req.train.direction!=b.req.train.direction:continue
        if L in used_local or F in used_fast or L in used_fast or F in used_local:continue
        if a.req.entry_s>b.req.entry_s or 'SB' not in (a.req.train.stops_override or ()):continue
        ta,tb=_sb_time(a),_sb_time(b)
        if ta is None or tb is None or not 0<=tb-ta<=window_s:continue
        out.append((L,F));used_local.add(L);used_fast.add(F)
    return out

def apply_sb_passing(reqs,cfg,run,line_of,candidate_routes,window_s=300.,min_wait_s=60.,max_iter=3):
    """Iterate: simulate -> add pass pairs -> re-simulate with the local on the SB loop route.
    Returns (result, passes, iterations). Physical/headway checks are untouched; the engine's prescribed-pass
    gate keeps the local on the loop until the fast train has entered the outbound block."""
    from dataclasses import replace
    passes=tuple(cfg.prescribed_passes);reqs=list(reqs);it=0;orig={q.train.id:q.route for q in reqs};banned=()
    res=run(reqs,cfg)
    while it<max_iter:
        new=sb_pass_candidates(res,line_of,window_s,min_wait_s,passes+banned)
        if not new:break
        locals_={a for a,b in new}
        reqs=[replace(q,route=candidate_routes(q.train.service,q.train.direction,q.train)[1]) if q.train.id in locals_ else q for q in reqs]
        passes=passes+tuple(new);cfg=replace(cfg,prescribed_passes=passes);it+=1
        res=run(reqs,cfg)
        # v4.24 Phase 7 guard: a pass chosen from the previous iteration can deadlock when another train has slipped
        # between the pair (local waits on the loop for a fast train that is stuck behind the intruder). Cancel the
        # passes whose trains did not finish and re-run; runs that already finished are unaffected.
        for _ in range(5):
            if res.status=='ok':break
            stuck={st.req.train.id for st in res.states if not st.done}
            drop=tuple(pr for pr in passes if pr[0] in stuck or pr[1] in stuck)
            if not drop:break
            passes=tuple(pr for pr in passes if pr not in drop);banned=banned+drop
            keep_loop={a for a,b in passes}
            reqs=[replace(q,route=orig[q.train.id]) if q.train.id in {a for a,b in drop} and q.train.id not in keep_loop else q for q in reqs]
            cfg=replace(cfg,prescribed_passes=passes);res=run(reqs,cfg)
    return res,passes,it
