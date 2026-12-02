import unittest
import bottleneck_simulator as b
import calibrated_simulator as c
from replay import req
class BottleneckTests(unittest.TestCase):
 def test_default_matches(self):
  for svc in ('GJ','ITX','KTX','BD'):
   q=req('t',svc);a=c.run([q],c.Config(yongsan_target_kmh=30,yongsan_target_extent_m=800),record=False);z=b.run([q],b.Config(yongsan_target_kmh=30,yongsan_target_extent_m=800),record=False)
   self.assertEqual(a.states[0].completion,z.states[0].completion);self.assertEqual(a.violations,z.violations)
 def test_zone_scope(self):
  for svc in ('ITX','KTX','BD','GJ'):
   for dr in ('UP','DN'):
    q=req('t',svc,dr);a=b.geometry(q,b.Config());z=b.geometry(q,b.Config(ws_cr_target_kmh=45,ws_cr_extent_m=600))
    self.assertEqual(a.groups,z.groups);self.assertEqual(a.length,z.length)
    if svc not in ('ITX','KTX'):self.assertEqual(a.pieces,z.pieces);continue
    sec=[p for p in a.spans if b.m.R[p.rid].kind=='block' and b.m.R[p.rid].parent_section in ('WS>CR','CR>WS')];lo=min(p.lo for p in sec);hi=max(p.hi for p in sec)
    for l,h,v in z.pieces:
     mid=(l+h)/2;prev=next(v0 for l0,h0,v0 in a.pieces if l0<=mid<h0);inside=lo<=mid<=lo+600 or hi-600<=mid<=hi
     self.assertAlmostEqual(v,min(prev,45/3.6) if inside else prev)
 def test_whole_section(self):
  for dr in ('DN','UP'):
   q=req('t','ITX',dr);a=b.geometry(q,b.Config(ws_cr_target_kmh=55,ws_cr_extent_m=1200));self.assertTrue(all(v<=55/3.6+1e-8 for l,h,v in a.pieces if (l+h)/2>=a.length-2400 if dr=='DN')) if dr=='DN' else self.assertTrue(all(v<=55/3.6+1e-8 for l,h,v in a.pieces if (l+h)/2<=2400))
 def test_config(self):
  for v in (0,-1,91,float('nan')):
   with self.assertRaises(ValueError):b.Config(ws_cr_target_kmh=v)
  for v in (0,1201,float('inf')):
   with self.assertRaises(ValueError):b.Config(ws_cr_extent_m=v)
 def test_merge(self):
  q=[req('GJ','GJ'),req('BD','BD',entry=849),req('KTX','KTX',entry=250)];z=b.run(q,b.Config(ws_cr_target_kmh=45),record=True)
  self.assertEqual(z.status,'ok');self.assertFalse(z.violations);self.assertTrue(any(e['event']=='DENIED' for e in z.events))
if __name__=='__main__':unittest.main()
