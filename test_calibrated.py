import unittest
import calibrated_simulator as c
import dynamics_simulator as d
from replay import req
class CalibrationTests(unittest.TestCase):
 def test_default_identical(self):
  for service in ('ITX','KTX','GJ','BD'):
   for direction in ('DN','UP'):
    q=req('test',service,direction)
    a=c.run([q],c.Config(),record=False);b=d.run([q],d.Config(),record=False)
    self.assertEqual(a.states[0].completion,b.states[0].completion);self.assertEqual(a.violations,b.violations)
 def test_scope(self):
  for svc in ('ITX','KTX','GJ','BD'):
   for direction in ('DN','UP'):
    q=req('test',svc,direction);a=c.geometry(q,c.Config());b=c.geometry(q,c.Config(yongsan_target_kmh=30,yongsan_target_extent_m=800))
    self.assertEqual(a.length,b.length);self.assertEqual(a.groups,b.groups)
    if svc in ('GJ','BD'):self.assertEqual(a.pieces,b.pieces);continue
    for lo,hi,cap in b.pieces:
     mid=(lo+hi)/2;chain=mid if direction=='DN' else b.length-mid
     prev=next(v for l,h,v in a.pieces if l<=mid<h)
     self.assertAlmostEqual(cap,min(prev,30/3.6) if chain<800 else prev)
 def test_slow_both_directions(self):
  for svc in ('ITX','KTX'):
   for dr in ('DN','UP'):
    q=req('test',svc,dr);a=c.run([q],record=False);b=c.run([q],c.Config(yongsan_target_kmh=30,yongsan_target_extent_m=800),record=False)
    self.assertEqual(b.status,'ok');self.assertFalse(b.violations);self.assertGreater(b.states[0].completion,a.states[0].completion)
 def test_config(self):
  for v in (0,-1,91,float('nan')):
   with self.assertRaises(ValueError):c.Config(yongsan_target_kmh=v)
  with self.assertRaises(ValueError):c.Config(yongsan_target_extent_m=1901)
if __name__=='__main__':unittest.main()
