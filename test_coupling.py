import unittest
from dataclasses import replace
import driving_simulator as s
from replay import req
from coupling import collapse

class CouplingTests(unittest.TestCase):
 def inputs(self):
  a=req('707','KTX');b=replace(a,train=replace(a.train,id='843')); refs={i:dict(planned_dep=0,planned_arr=840,planned_run=840) for i in ('707','843')};ev={(i,sta):(k*120,k*120) for i in refs for k,sta in enumerate(s.m.STATIONS)}
  return a,b,refs,ev
 def test_identical_planned_pair(self):
  a,b,r,e=self.inputs();qs,aliases=collapse([a,b],r,e);self.assertEqual(len(qs),1);self.assertEqual(aliases,{'707':'843'})
 def test_not_merge_if_different_timing(self):
  a,b,r,e=self.inputs();e['843','IC']=(121,121);self.assertEqual(len(collapse([a,b],r,e)[0]),2)
 def test_no_implicit_merge(self):
  a,b,r,e=self.inputs();b=replace(b,train=replace(b.train,id='not_a_known_pair'));self.assertEqual(len(collapse([a,b],r,e)[0]),2)
 def test_geometry_doubles_consist(self):
  q=req('707','KTX');a=s.geometry(q,s.Config());b=s.geometry(q,s.Config(coupled_train_ids=('707',)));self.assertEqual(b.vehicle.cars,12);self.assertEqual(b.vehicle.length_m,301);self.assertEqual(b.vehicle.mass_t,2*a.vehicle.mass_t);self.assertEqual(b.vehicle.power_kw,2*a.vehicle.power_kw);self.assertEqual(s.m.effective(b.req.train).length_m,301)
 def test_compound_runs_without_second_reservation(self):
  q=req('707','KTX');r=s.run([q],s.Config(coupled_train_ids=('707',),dt=2));self.assertEqual(r.status,'ok');self.assertFalse(r.violations);self.assertEqual({l.owner for l in r.locks},{'707'})
if __name__=='__main__':unittest.main()
