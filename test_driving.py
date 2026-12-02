import unittest,math
from dataclasses import replace
from collections import defaultdict
from types import SimpleNamespace
import driving_simulator as s
import timetable_simulator as old
from replay import req

class DrivingTests(unittest.TestCase):
 def test_off_regression(self):
  q=req('a','GJ');a=old.run([q]).states[0];b=s.run([q]).states[0]
  self.assertEqual((a.arrived,a.departure,a.completion),(b.arrived,b.departure,b.completion))
 def test_constant_acceleration(self):
  t=SimpleNamespace(x=0.,v=0.,a=1.,b=1.,vehicle=None,pieces=[(0.,1000.,50.)],ends=[1000.],coast_enabled=False,coast_start=math.inf,coast_active=False,coast_done=False,phase_s=defaultdict(float),req=SimpleNamespace(train=SimpleNamespace(id='test')))
  u=s.move(t,10.,1000.);self.assertAlmostEqual(u,10.);self.assertAlmostEqual(t.x,50.);self.assertAlmostEqual(t.v,10.)
 def test_cruise(self):
  t=SimpleNamespace(x=0.,v=20.,a=1.,b=1.,vehicle=None,pieces=[(0.,1000.,20.)],ends=[1000.],coast_enabled=False,coast_start=math.inf,coast_active=False,coast_done=False,phase_s=defaultdict(float),req=SimpleNamespace(train=SimpleNamespace(id='test')))
  s.move(t,10.,1000.);self.assertAlmostEqual(t.x,200.);self.assertAlmostEqual(t.v,20.)
 def test_brake(self):
  t=SimpleNamespace(x=0.,v=20.,a=1.,b=1.,vehicle=None,pieces=[(0.,200.,50.)],ends=[200.],coast_enabled=False,coast_start=math.inf,coast_active=False,coast_done=False,phase_s=defaultdict(float),req=SimpleNamespace(train=SimpleNamespace(id='test')))
  self.assertAlmostEqual(s.move(t,20.,200.),20.);self.assertAlmostEqual(t.x,200.);self.assertAlmostEqual(t.v,0.)
 def test_zero_traction(self):
  v=s.vehicle_for('GJ','traction');t=SimpleNamespace(x=0.,v=20.,a=1.,b=1.,vehicle=v,pieces=[(0.,1000.,20.)],ends=[1000.],coast_enabled=True,coast_start=0.,coast_active=False,coast_done=False,phase_s=defaultdict(float),req=SimpleNamespace(train=SimpleNamespace(id='test')))
  a=v.coasting_acceleration(20.);self.assertLess(a,0);s.move(t,1.,1000.);self.assertAlmostEqual(t.v,20+a);self.assertAlmostEqual(t.x,20+a/2);self.assertAlmostEqual(t.phase_s['coast'],1.)
 def test_coast_forecast_and_cap(self):
  q=req('a','GJ');g=s.geometry(q,s.Config());p=s.capped(g.pieces,0,1900,40/3.6)
  for a,b,c in p:self.assertLessEqual(c,next(z[2] for z in g.pieces if z[0]<=(a+b)/2<z[1])+1e-9)
  r=s.run([q],s.Config(driving_mode='coast',arrival_targets={('a','IC'):400},slack_fraction=.5));self.assertEqual(r.status,'ok');self.assertGreater(r.states[0].phase_s['coast'],0.)
 def test_late_no_extra_pacing(self):
  q=req('a','GJ');r=s.run([q],s.Config(driving_mode='coast',arrival_targets={('a','IC'):1}));p=r.states[0].drive_records[0];self.assertEqual(p['fastest_s'],p['forecast_s']);self.assertFalse(p['coast'])
 def test_tick_sensitivity(self):
  q=req('a','GJ');cfg=s.Config(driving_mode='coast',arrival_targets={('a','IC'):240});a=s.run([q],replace(cfg,dt=1));b=s.run([q],replace(cfg,dt=2));self.assertEqual(a.status,b.status);self.assertLess(abs(a.states[0].arrived-b.states[0].arrived),30)
if __name__=='__main__':unittest.main()
