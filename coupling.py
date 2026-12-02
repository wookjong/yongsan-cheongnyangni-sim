"""Explicit candidate compound KTX services in Nov 2024.
Pair list supported by matching schedules and Korail's 2023 announcement of
Jungang/Gangneung coupled operations. Pair detection uses ONLY planned inputs.
"""
from dataclasses import replace
PAIRS=(('702','804'),('704','808'),('705','807'),('707','843'),('708','814'),('711','845'),('712','816'),('713','847'))
def collapse(requests,refs,events):
 by={q.train.id:q for q in requests};aliases={};removed=set()
 for a,b in PAIRS:
  if a not in by or b not in by:continue
  x,y=by[a],by[b]
  if (x.train.service,x.train.direction,x.route,x.train.stops_override,x.train.dwell_override_s,x.entry_s)!=(y.train.service,y.train.direction,y.route,y.train.stops_override,y.train.dwell_override_s,y.entry_s):continue
  ea={k[1]:v for k,v in events.items() if k[0]==a};eb={k[1]:v for k,v in events.items() if k[0]==b}
  if len(ea)!=8 or ea!=eb:continue
  if any(refs[a][k]!=refs[b][k] for k in ('planned_dep','planned_arr','planned_run')):continue
  aliases[a]=b;removed.add(b)
 return [q for q in requests if q.train.id not in removed],aliases
