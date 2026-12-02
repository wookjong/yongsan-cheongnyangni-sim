import unittest
from dataclasses import replace
import driving_simulator as s
from replay import req
from experiments import yard_jobs

class OperationsTests(unittest.TestCase):
 def test_318_jobs(self):
  jobs=yard_jobs('yard');self.assertEqual(len(jobs),318);self.assertEqual(len(set(j[0] for j in jobs)),318)
 def test_future_job_no_block(self):
  q=req('BD1','BD');c=s.Config(dt=2);a=s.run([q],c);b=s.run([q],replace(c,yard_jobs=(('later',10000,25,('J_WS:TB1_IN',)),)));self.assertEqual(a.states[0].arrived,b.states[0].arrived);self.assertEqual(b.status,'ok');self.assertEqual(len(b.yard_records),1)
 def test_simultaneous_jobs_conflict(self):
  c=s.Config(dt=2,yard_jobs=(('A',0,25,('J_WS:TB1_IN',)),('B',0,25,('J_WS:TB2_OUT',))));r=s.run([],c);self.assertEqual(r.status,'ok');self.assertFalse(r.violations);self.assertGreaterEqual(r.yard_records[1]['start_s'],r.yard_records[0]['end_s']+3)
 def test_yard_link_competition(self):
  q=req('BD1','BD');c=s.Config(dt=2,yard_jobs=(('yard',0,300,('J_WS:TB1_IN',)),));r=s.run([q],c);self.assertEqual(r.status,'ok');self.assertFalse(r.violations);self.assertTrue(r.yard_records)
 def test_link_delay(self):
  a=req('A','BD',d='DN',entry=0);b=req('B','BD',d='UP',entry=30);c=s.Config(dt=2,vehicle_links=(('A','B',180),));r=s.run([a,b],c);self.assertEqual(r.status,'ok');d={x.req.train.id:x for x in r.states};self.assertGreaterEqual(d['B'].admitted,d['A'].arrived+180);self.assertFalse(r.violations)
 def test_link_cycle_rejected(self):
  a=req('A','BD',d='DN',entry=0);b=req('B','BD',d='UP',entry=30)
  with self.assertRaises(ValueError):s.run([a,b],s.Config(vehicle_links=(('A','B',180),('B','A',180))))
 def test_invalid_yard_block(self):
  with self.assertRaises(ValueError):s.run([],s.Config(yard_jobs=(('A',0,25,('YS>IC:B01',)),)))
