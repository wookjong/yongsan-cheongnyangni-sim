import unittest
from dataclasses import replace
from des_simulator import run,old,m
from replay import req

class DESTests(unittest.TestCase):
    def validate(self,r,policy=old.Policy(),external=()):
        self.assertEqual(r.status,'ok',r.reason)
        self.assertFalse(old.final_validate(r.plans,policy,external))
    def test_single(self):
        a=req('a','GJ');r=run([a]);self.validate(r);self.assertEqual(r.plans[0],m.Plan(a.train,a.route,a.entry_s))
    def test_headway(self):
        for h in [120,180,240]:
            pol=old.Policy(headway=m.HeadwayPolicy(fixed_s=h));r=run([req('a','GJ'),req('b','GJ',entry=100)],pol);self.validate(r,pol);self.assertGreaterEqual(sum(r.plans[1].waits_s.values())+r.plans[1].entry_s-100+1e-5,h-100)
    def test_independent_directions(self):
        r=run([req('a','GJ'),req('b','GJ',d='UP')]);self.validate(r);self.assertEqual(sum(sum(p.waits_s.values())+p.entry_s for p in r.plans),0)
    def test_local_merge(self):
        r=run([req('a','GJ'),req('b','BD',entry=300)]);self.validate(r);t=[next(a for rid,a,b in m.plan_events(p) if rid=='WS>CR:B01') for p in r.plans];self.assertLess(t[1],t[0])
    def test_follow(self):
        r=run([req('a','GJ'),req('b','ITX',entry=200)]);self.validate(r);self.assertGreater(sum(r.plans[1].waits_s.values()),0)
    def test_future_input_cannot_rewrite_past(self):
        a=req('a','GJ');r=run([a]);q=run([a,req('b','ITX',entry=500)]);self.validate(q)
        def early(x):return [{k:v for k,v in e.items() if k!='seq'} for e in x.events if e['time_s']<500 and e['train_id']=='a']
        self.assertEqual(early(r),early(q))
    def test_late_disturbance(self):
        a=req('a','GJ');b=req('b','GJ',entry=180);r=run([a,b]);q=run([a,b],disturbances={('a','OS-DN'):300});self.validate(q)
        self.assertGreaterEqual(q.plans[0].waits_s['OS-DN'],300);self.assertGreater(sum(q.plans[1].waits_s.values())+q.plans[1].entry_s, sum(r.plans[1].waits_s.values())+r.plans[1].entry_s)
        t=next(e['time_s'] for e in q.events if e['event']=='DISTURBANCE');
        def early(x):return [{k:v for k,v in e.items() if k!='seq'} for e in x.events if e['time_s']<t]
        self.assertEqual(early(r),early(q))
    def test_external(self):
        a=req('a','BD');e=m.Occupancy('J_WS:UP>GJ',0,180,'ext','GJ');r=run([a],external=[e]);self.validate(r,external=[e]);self.assertGreater(sum(r.plans[0].waits_s.values()),0)
    def test_explicit_signal(self):
        a=req('a','GJ',signals=True);rid=a.signal_candidates[3];a=replace(a,train=replace(a.train,signal_stop_after=(rid,)));r=run([a]);self.validate(r);z=[x for x in m.motion_profile(a.route,a.train.service,a.train) if x['block']==rid];self.assertAlmostEqual(z[-1]['exit_kmh'],0)
        self.assertTrue(any(e['event']=='READY' and e['resource']==rid for e in r.events))
    def test_reject_implicit_signal(self):
        a=req('a','GJ',signals=True);a=replace(a,train=replace(a.train,signal_stop_after=(a.signal_candidates[0],)),signal_candidates=());self.assertRaises(ValueError,run,[a])
    def test_lock_release(self):
        a=req('a','GJ');r=run([a]);self.validate(r);self.assertTrue(any(e['event']=='RESERVE' and e['resource']=='IC-DN' and e['reserved_end_s'] is None for e in r.events));self.assertTrue(any(e['event']=='CLOSE_RESERVATION' and e['resource']=='IC-DN' for e in r.events));self.assertEqual(len([e for e in r.events if e['event']=='RELEASE']),len(a.route))
    def test_limit(self):
        a=req('a','GJ');b=req('b','GJ',entry=100);r=run([a,b],old.Policy(max_delay_s=10));self.assertEqual(r.status,'limit')
    def test_disturbance_invalid(self):
        self.assertRaises(ValueError,run,[req('a','GJ')],disturbances={('a','wrong'):30})
    def test_no_optimization(self):
        a=req('a','GJ',idx=1);r=run([a]);self.validate(r);self.assertEqual(r.plans[0].route,a.route)
if __name__=='__main__': unittest.main(verbosity=2)
