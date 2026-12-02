import unittest
from dataclasses import replace
from dwell_model import *
from station_simulator import Config,run,geometry
from replay import req
class StationTests(unittest.TestCase):
    def test_planned_floor(self):
        d=stop_process(m.Train('x','ITX','DN'),'YS-TERM',65)
        self.assertEqual(d['required_s'],60);self.assertEqual(d['procedure_s'],53)
    def test_hub_overrun(self):
        d=stop_process(m.Train('x','GJ','DN'),'OS-DN',35)
        self.assertEqual(d['required_s'],42);self.assertEqual(d['process_overrun_s'],12)
    def test_regular(self):
        self.assertEqual(stop_process(m.Train('x','GJ','DN'),'HN-DN',35)['required_s'],30)
    def test_legacy(self):
        self.assertEqual(stop_process(m.Train('x','GJ','DN'),'HN-DN',35,'legacy')['required_s'],35)
    def test_override(self):
        q=req('a','GJ');r=run([q],Config(phase_overrides={('a','OS'):Phases(passenger_s=60)}));self.assertEqual(r.status,'ok');s=r.states[0];z=next(z for z in s.stop_records.values() if z['station']=='OS');self.assertEqual(z['required_s'],75);self.assertGreaterEqual(z['departure_s'],z['ready_s'])
    def test_no_passenger_stop(self):
        q=req('a','ITX');s=geometry(q,Config());self.assertEqual(set(m.R[s.spans[i].rid].station for i in s.stops),set(m.effective(q.train).stops))
    def test_hold_separate(self):
        r=run([req('a','GJ'),req('b','ITX',entry=200)]);self.assertEqual(r.status,'ok');self.assertFalse(r.violations)
        for s in r.states:
            for z in s.stop_records.values():
                if z['departure_s'] is not None:self.assertGreaterEqual(z['departure_s']+1e-6,z['ready_s'])
    def test_disabled(self):
        q=req('a','GJ');a=run([q]);b=run([q],Config(seed=9,dwell_jitter_max_s=200));self.assertEqual(a.events,b.events)
    def test_freight(self):
        self.assertFalse(geometry(req('a','FRT'),Config()).stops)
    def test_bad_override(self):
        with self.assertRaises(ValueError):run([req('a','ITX')],Config(phase_overrides={('a','HN'):Phases()}))
if __name__=='__main__':unittest.main()
