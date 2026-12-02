import unittest
from dataclasses import replace
from rolling_simulator import *
from replay import req
class RollingTests(unittest.TestCase):
    def good(self,r):
        self.assertEqual(r.status,'ok',r.reason);self.assertFalse(r.violations)
        for s in r.states:
            self.assertTrue(s.done);self.assertEqual(len(s.entered),len(s.spans));self.assertAlmostEqual(s.x,s.length)
            for t,x,v,a in s.samples:self.assertLessEqual(x,a+EPS);self.assertGreaterEqual(v,0)
            for a,b in zip(s.samples,s.samples[1:]):
                self.assertGreaterEqual(b[1]+EPS,a[1]);self.assertLessEqual(b[2]-a[2],s.a*3.6*(b[0]-a[0])+1e-3);self.assertLessEqual(a[2]-b[2],s.b*3.6*(b[0]-a[0])+1e-3)
    def test_single(self):self.good(run([req('a','GJ')]))
    def test_short_authority(self):
        r=run([req('a','ITX')]);self.good(r);g=[e for e in r.events if e['event']=='GRANT'];self.assertGreater(len(g),10);self.assertLess(g[1]['authority_m'],2000)
    def test_follow(self):
        r=run([req('a','GJ'),req('b','ITX',entry=200)]);self.good(r);self.assertTrue(any(e['event']=='DENIED' and e['train_id']=='b' for e in r.events))
    def test_headways(self):
        for h in (120,180,240):self.good(run([req('a','GJ'),req('b','GJ',entry=100)],Config(headway=m.HeadwayPolicy(fixed_s=h))))
    def test_matrix(self):self.good(run([req('a','GJ'),req('b','ITX',entry=100)],Config(headway=m.HeadwayPolicy(mode='matrix'))))
    def test_directions(self):self.good(run([req('a','GJ'),req('b','GJ',d='UP')]))
    def test_merge(self):self.good(run([req('a','GJ'),req('b','BD',entry=300)]))
    def test_external(self):self.good(run([req('a','BD')],external=[m.Occupancy('J_WS:UP>GJ',0,180,'ext','GJ')]))
    def test_disturbance(self):
        qs=[req('a','GJ'),req('b','GJ',entry=180)];r=run(qs);z=run(qs,disturbances={('a','OS-DN'):300});self.good(z);self.assertGreater(z.states[1].completion,r.states[1].completion)
    def test_disabled_rng(self):
        q=[req('a','GJ')];a=run(q);b=run(q,Config(seed=12,entry_jitter_max_s=300,dwell_jitter_max_s=300));self.assertEqual(a.events,b.events);self.assertEqual(a.states[0].completion,b.states[0].completion)
    def test_enabled_rng(self):
        q=[req('a','GJ')];cfg=Config(stochastic_enabled=True,entry_jitter_max_s=30,dwell_jitter_max_s=20);a=run(q,cfg);b=run(q,cfg);self.good(a);self.assertEqual(a.events,b.events);self.assertGreater(a.states[0].primary_s,0)
    def test_causal(self):
        a=req('a','GJ');x=run([a]);y=run([a,req('b','ITX',entry=500)]);self.good(y);self.assertEqual([e for e in x.events if e['time_s']<500],[e for e in y.events if e['time_s']<500])
    def test_through(self):
        r=run([req('a','FRT')]);self.good(r);self.assertGreater(r.states[0].v,0)
    def test_dt(self):self.good(run([req('a','GJ'),req('b','ITX',entry=200)],Config(dt=.5)))
    def test_fixed_route(self):
        q=req('a','GJ',idx=1);r=run([q]);self.good(r);self.assertEqual([s.rid for s in r.states[0].spans],q.route)
    def test_validate_mutation(self):
        r=run([req('a','GJ')]);a=next(l for l in r.locks if m.R[l.rid].kind=='block');r.locks.append(Lock('fake','GJ',a.rid,a.start,a.end));self.assertTrue(validate(r.locks,r.entries,Config()))
if __name__=='__main__':unittest.main(verbosity=2)
