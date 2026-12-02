import unittest
import seobinggo_simulator as s
import bottleneck_simulator as b
from replay import req
class SeobinggoTests(unittest.TestCase):
 def test_default_regression(self):
  for dr in ('DN','UP'):
   for svc in ('GJ','ITX','KTX','BD'):
    q=req('t',svc,dr);a=b.run([q],record=False);z=s.run([q],record=False);self.assertEqual(a.states[0].completion,z.states[0].completion);self.assertEqual(a.violations,z.violations)
 def test_direction_and_scope(self):
  for dr in ('DN','UP'):
   for svc in ('GJ','ITX','KTX','BD'):
    q=req('t',svc,dr);a=s.geometry(q,s.Config());z=s.geometry(q,s.Config(sb_target_dn_kmh=55,sb_target_up_kmh=40,sb_extent_m=800));self.assertEqual(a.groups,z.groups)
    if svc not in ('ITX','KTX'):self.assertEqual(a.pieces,z.pieces);continue
    sec=[p for p in a.spans if s.m.R[p.rid].parent_section in ('SB>HN','HN>SB')];lo=min(p.lo for p in sec);hi=max(p.hi for p in sec)
    for l,h,v in z.pieces:
     mid=(l+h)/2;old=next(c for x,y,c in a.pieces if x<=mid<y);inside=lo<=mid<=lo+800 if dr=='DN' else hi-800<=mid<=hi;self.assertAlmostEqual(v,min(old,(55 if dr=='DN' else 40)/3.6) if inside else old)
 def test_prescribed_pass(self):
  for dr in ('DN','UP'):
   for h in (120,180,240):
    qs=[req('local','GJ',dr,idx=1),req('fast','KTX',dr,entry=350)];r=s.run(qs,s.Config(headway=s.m.HeadwayPolicy(fixed_s=h),prescribed_passes=(('local','fast'),)))
    self.assertEqual(r.status,'ok');self.assertFalse(r.violations);out='SB>HN:B01' if dr=='DN' else 'SB>IC:B01';ev=[e for e in r.events if e['event']=='FRONT_ENTER' and e['resource']==out];self.assertEqual([e['train_id'] for e in ev],['fast','local']);self.assertGreaterEqual(ev[1]['time_s']-ev[0]['time_s'],h)
 def test_invalid_pass(self):
  for qs in ([req('local','GJ'),req('fast','KTX',entry=350)],[req('local','GJ',idx=1),req('fast','KTX','UP',entry=350)],[req('local','GJ',idx=1)]):
   with self.assertRaises(ValueError):s.run(qs,s.Config(prescribed_passes=(('local','fast'),)))
 def test_bad_parameters(self):
  for v in (0,-1,91,float('nan')):
   with self.assertRaises(ValueError):s.Config(sb_target_dn_kmh=v)
  for v in (0,1901,float('inf')):
   with self.assertRaises(ValueError):s.Config(sb_extent_m=v)
 def test_gate_keeps_loop_occupied(self):
  r=s.run([req('local','GJ',idx=1),req('fast','KTX',entry=350)],s.Config(prescribed_passes=(('local','fast'),)));a=next(l for l in r.locks if l.owner=='local' and l.rid=='SB-DN-LOOP');t=next(e['time_s'] for e in r.events if e['train_id']=='fast' and e['event']=='FRONT_ENTER' and e['resource']=='SB>HN:B01');self.assertLess(a.start,t);self.assertGreater(a.end,t);self.assertTrue(any(e['event']=='DENIED' and e['reason']=='PRESCRIBED_PASS' for e in r.events))
if __name__=='__main__':unittest.main()
