import unittest, csv
from dataclasses import replace
import traffic_simulator as s
import yongsan_cheongnyangni_model_v4_6 as m

class TrafficTests(unittest.TestCase):
    def req(self,id,k='GJ',d='DN',entry=0,idx=0,signals=False,**kw):
        t=m.Train(id,k,d,allowance_scenario='distance4',**kw);r=m.candidate_routes(k,d,t)[idx]
        sig=tuple(x for x,y in zip(r,r[1:]) if m.R[x].kind==m.R[y].kind=='block') if signals else ()
        return s.Request(t,r,entry,sig)
    def test_single_reproduce(self):
        r=self.req('a');p=s.simulate_local([r])[0];self.assertEqual(p.completion_delay,0);self.assertEqual(p.plan,m.Plan(r.train,r.route,r.entry_s))
    def test_equal_type_headway(self):
        for h in [120,180,240]:
            a,b=self.req('a'),self.req('b',entry=100)
            rs=s.simulate_local([a,b],s.Policy(headway=m.HeadwayPolicy(fixed_s=h)))
            self.assertAlmostEqual(rs[1].completion_delay,h-100,places=5);self.assertFalse(s.final_validate([x.plan for x in rs],s.Policy(headway=m.HeadwayPolicy(fixed_s=h))))
    def test_no_unnecessary_hold(self):
        a,b=self.req('a'),self.req('b',entry=600);self.assertEqual(s.simulate_local([a,b])[1].completion_delay,0)
    def test_speed_and_signal(self):
        a=self.req('a');b=self.req('b','ITX',entry=200,signals=True)
        for mode in ['station','speed','signal','hybrid']:
            policy=s.Policy(mode=mode); rs=s.simulate_local([a,b],policy);p=rs[1].plan
            self.assertFalse(s.final_validate([x.plan for x in rs],policy));self.assertGreater(rs[1].completion_delay,0)
            if mode=='speed':self.assertTrue(p.train.traffic_caps_kmh)
            if mode=='signal':
                self.assertTrue(p.train.signal_stop_after)
                for rid in p.train.signal_stop_after:
                    pieces=m.motion_profile(p.route,p.train.service,p.train)
                    self.assertEqual([z for z in pieces if z['block']==rid][-1]['exit_kmh'],0)
                    self.assertGreaterEqual(next(o.end-o.start for o in m.occupancies(p) if o.resource==rid),next(b-a for r,a,b in m.plan_events(p) if r==rid)-1e-7)
            self.assertAlmostEqual(m.plan_events(p)[-1][2]-(b.entry_s+sum(m.nominal_times(b.route,b.train.service,b.train))),rs[1].completion_delay,places=5)
    def test_no_arbitrary_signals(self):
        a=self.req('a'); b=self.req('b','ITX',entry=200)
        r=s.simulate_local([a,b],s.Policy(mode='signal'))[1]
        self.assertFalse(r.plan.train.signal_stop_after)
    def test_invalid_signal(self):
        a=self.req('a');a=replace(a,signal_candidates=('YS-GJ-DN',))
        with self.assertRaises(ValueError):s.simulate_local([a])
    def test_external_and_setup(self):
        a=self.req('a','BD'); e=m.Occupancy('J_WS:UP>GJ',0,180,'ext','GJ')
        pol=s.Policy(route_setup_s=5);p=s.simulate_local([a],pol,[e])[0]
        self.assertGreater(p.completion_delay,0);self.assertFalse(s.final_validate([p.plan],pol,[e]));self.assertTrue(any(t['reason']=='EXTERNAL_TRAFFIC' for t in p.trace))
    def test_merge_order_local_not_origin(self):
        a=self.req('a','GJ');b=self.req('b','BD',entry=300)
        # BD enters shared block before GJ although boundary entry is later.
        rs=s.simulate_local([a,b]); x,y=[next(t[1] for t in m.plan_events(r.plan) if t[0]=='WS>CR:B01') for r in rs];self.assertLess(y,x)
        self.assertFalse(s.final_validate([r.plan for r in rs],s.Policy()))
    def test_pass_explicit(self):
        a=self.req('a',idx=1);b=self.req('b','KTX',entry=350)
        rs=s.prescribed_overtake(a,b)
        for rid,expected in [('YS>IC:B01',True),('SB>HN:B01',False)]:
            x,y=[next(t[1] for t in m.plan_events(r.plan) if t[0]==rid) for r in rs];self.assertEqual(x<y,expected)
        self.assertGreater(rs[0].holding,0);self.assertFalse(s.final_validate([r.plan for r in rs],s.Policy()))
    def test_delay_limit(self):
        with self.assertRaises(s.Infeasible):s.simulate_local([self.req('a'),self.req('b',entry=1)],s.Policy(max_delay_s=10))
    def test_opposite_independent_blocks(self):
        a,b=self.req('a'),self.req('b',d='UP');rs=s.simulate_local([a,b]);self.assertEqual(sum(r.completion_delay for r in rs),0)
    def test_allowance_unchanged_by_traffic(self):
        a=self.req('a');t=replace(a.train,traffic_caps_kmh={'YS>IC:B02':30},signal_stop_after=('YS>IC:B03',));self.assertEqual(m.running_allowance_times(a.route,a.train.service,a.train),m.running_allowance_times(a.route,t.service,t))
    def test_no_unmodeled_wait(self):
        a=self.req('a');p=m.Plan(a.train,a.route,0,{'YS>IC:B01':60});self.assertRaises(ValueError,m.plan_events,p)
    def test_conflict_before_holding(self):
        a=self.req('a');b=self.req('b','BD',entry=300);pol=s.Policy();rs=s.simulate_local([a,b],pol)
        self.assertFalse(s.final_validate([r.plan for r in rs],pol))
if __name__=='__main__':unittest.main(verbosity=2)
