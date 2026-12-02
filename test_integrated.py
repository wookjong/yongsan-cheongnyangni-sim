import unittest
from dataclasses import replace
import fleet_simulator as old
import integrated_simulator as s
from integrated_profiles import profile
from fleet_profiles import profile as prev
from replay import req
class IntegratedTests(unittest.TestCase):
 def test_regression(self):
  for k in ('GJ','GJX','ITX','KTX','BD','FRT'):
   for d in ('DN','UP'):
    q=req('t',k,d);a=old.geometry(q,prev());b=s.geometry(q,profile());self.assertEqual((a.pieces,a.stops,a.groups),(b.pieces,b.stops,b.groups))
 def test_eb_only_and_direction(self):
  for d in ('DN','UP'):
   q=req('t','GJ',d);a=s.geometry(q,profile());b=s.geometry(q,profile(eb_targets=(('GJ',d,30,400),)))
   section=[p for p in a.spans if s.m.R[p.rid].parent_section in ('EB>WS','WS>EB')];lo=min(p.lo for p in section);hi=max(p.hi for p in section);changes=[]
   for l,h,v in b.pieces:
    mid=(l+h)/2;before=next(c for x,y,c in a.pieces if x<=mid<y);self.assertLessEqual(v,before+1e-9)
    if v<before-1e-9:changes.append(mid);self.assertTrue(hi-400<=mid<=hi if d=='DN' else lo<=mid<=lo+400)
   self.assertTrue(changes)
   self.assertEqual(a.groups,b.groups)
 def test_floor_max_and_no_extra_at_pass(self):
  q=req('t','ITX');t=replace(q.train,stops_override=('YS','OS','CR'),dwell_override_s={'OS':150});q=replace(q,train=t,route=s.m.candidate_routes('ITX','DN',t)[0]);a=s.geometry(q,profile('dwell_typical'));os=next(v for v in a.stop_details.values() if v['planned_s']==150);self.assertEqual(os['required_s'],150);self.assertEqual(os['empirical_ready_extra_s'],0)
  q=req('t','KTX');a=s.geometry(q,profile());b=s.geometry(q,profile(dwell_floors=(('KTX','OS',240),)));self.assertEqual(a.stops,b.stops)
 def test_floor_separate_from_procedure_and_hold(self):
  q=req('t','ITX');t=replace(q.train,stops_override=('YS','OS','CR'));q=replace(q,train=t,route=s.m.candidate_routes('ITX','DN',t)[0]);r=s.run([q],profile('dwell_low'));self.assertEqual(r.status,'ok');self.assertFalse(r.violations)
  st=r.states[0];v=next(v for v in st.stop_records.values() if v['station']=='OS');self.assertEqual(v['empirical_ready_extra_s'],60);self.assertEqual(v['required_s'],120);self.assertEqual(v['departure_s']-v['ready_s'],0);self.assertEqual(v['procedure_s'],53)
 def test_terminal_dwell_not_corridor(self):
  q=req('t','KTX');a=s.run([q],profile()).states[0];b=s.run([q],profile('dwell_typical')).states[0];self.assertEqual(a.arrived,b.arrived);self.assertEqual(b.completion-a.completion,60)
 def test_invalid_parameters(self):
  for kw in (dict(eb_targets=(('GJ','DN',45,1401),)),dict(eb_targets=(('GJ','bad',45,400),)),dict(dwell_floors=(('ITX','OS',-1),))):
   with self.assertRaises(ValueError):s.Config(**kw)
 def test_transfer_no_unmeasured_dwell(self):
  for k in ('GJ','GJX','BD','FRT'):
   q=req('t',k);a=s.geometry(q,profile('transfer_integrated_typical'));self.assertTrue(all(v['empirical_ready_extra_s']==0 for v in a.stop_details.values()))
if __name__=='__main__':unittest.main()
