import unittest
from dataclasses import replace
import driving_simulator as s
from replay import req

class RefinedTests(unittest.TestCase):
 def test_refined_budget(self):
  q=req('a','GJ');c=s.Config(driving_mode='refined',arrival_targets={('a','IC'):230},slack_fraction=1)
  r=s.run([q],c);p=r.states[0].drive_records[0];self.assertEqual(r.status,'ok');self.assertGreater(p['forecast_s'],p['fastest_s']);self.assertLessEqual(p['forecast_s'],230-p['start_s']+1e-5)
 def test_no_forced_pass_stop(self):
  q=req('a','KTX');g=s.geometry(q,s.Config());self.assertTrue(g.passage_positions)
  targets={('a',n):x/14 for x,n in g.passage_positions};targets['a','CR']=1000
  c=s.Config(driving_mode='waypoint',arrival_targets=targets,slack_fraction=1)
  r=s.run([q],c);self.assertEqual(r.status,'ok');self.assertFalse(r.violations);self.assertTrue(r.states[0].drive_records[0]['waypoint_count']);self.assertEqual(len(r.states[0].stop_records),len(g.stops))
 def test_late_fastest(self):
  q=req('a','GJ');r=s.run([q],s.Config(driving_mode='refined',arrival_targets={('a','IC'):1},slack_fraction=1));p=r.states[0].drive_records[0];self.assertAlmostEqual(p['forecast_s'],p['fastest_s'])
 def test_refined_physical_cap(self):
  q=req('a','GJ');c=s.Config(driving_mode='refined',arrival_targets={('a','IC'):240},slack_fraction=1);g=s.geometry(q,c);s.prepare_leg(g,c,30)
  for a,b,v in g.pieces:self.assertLessEqual(v,next(z[2] for z in g.base_pieces if z[0]<=(a+b)/2<z[1])+1e-8)
 def test_invalid_waypoints_no_gate(self):
  q=req('a','KTX');r=s.run([q],s.Config(driving_mode='waypoint',arrival_targets={('a','IC'):800,('a','SB'):100,('a','CR'):1000},slack_fraction=1));self.assertEqual(r.status,'ok');self.assertEqual(r.states[0].drive_records[0]['waypoint_count'],0)
if __name__=='__main__':unittest.main()
