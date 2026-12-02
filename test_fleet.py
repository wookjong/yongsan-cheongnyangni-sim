import unittest
from dataclasses import replace
import fleet_simulator as s
import seobinggo_simulator as prior
from fleet_profiles import profile,BASE
from replay import req
class FleetTests(unittest.TestCase):
 def test_reference_regression(self):
  for k in ('GJ','GJX','BD','FRT','ITX','KTX'):
   for d in ('DN','UP'):
    q=req('t',k,d);a=prior.geometry(q,prior.Config(**BASE));b=s.geometry(q,profile());self.assertEqual(a.pieces,b.pieces);self.assertEqual(a.groups,b.groups)
 def test_transfer_scope_and_no_speed_increase(self):
  for k in ('GJ','GJX','BD','FRT','ITX','KTX'):
   for d in ('DN','UP'):
    q=req('t',k,d);a=s.geometry(q,profile());b=s.geometry(q,profile('transfer_shared'));self.assertEqual(a.groups,b.groups);self.assertEqual(a.stops,b.stops)
    for l,h,v in b.pieces:
     mid=(l+h)/2;old=next(c for x,y,c in a.pieces if x<=mid<y);self.assertLessEqual(v,old+1e-9)
     if k in ('ITX','KTX'):self.assertEqual(v,old)
     elif v<old-1e-9:
      span=next(p for p in a.spans if s.m.R[p.rid].kind=='block' and p.lo<=mid<p.hi)
      self.assertIn(s.m.R[span.rid].parent_section,('YS>IC','IC>YS','WS>CR','CR>WS'))
 def test_bd_only_ws_cr(self):
  q=req('t','BD');a=s.geometry(q,profile('transfer_shared'));b=s.geometry(q,profile('transfer_shared',line_targets=(('BD',10,800,45,600,None,None,800),)));self.assertEqual(a.pieces,b.pieces)
 def test_invalid_line_config(self):
  for row in [('bad',30,800,45,600,None,None,800),('BD',30,800,0,600,None,None,800),('GJ',30,800,45,1300,None,None,800)]:
   with self.assertRaises(ValueError):s.Config(line_targets=(row,))
 def test_pass_for_gjx(self):
  a=req('a','GJX');t=replace(a.train,stops_override=tuple((*s.m.effective(a.train).stops,'SB')));a=replace(a,train=t,route=next(r for r in s.m.candidate_routes('GJX','DN',t) if 'SB-DN-LOOP' in r));b=req('b','KTX',entry=350)
  r=s.run([a,b],profile('transfer_shared',prescribed_passes=(('a','b'),)));self.assertEqual(r.status,'ok');self.assertFalse(r.violations);ev=[e for e in r.events if e['event']=='FRONT_ENTER' and e['resource']=='SB>HN:B01'];self.assertEqual([e['train_id'] for e in ev],['b','a']);self.assertGreaterEqual(ev[1]['time_s']-ev[0]['time_s'],180)
if __name__=='__main__':unittest.main()
