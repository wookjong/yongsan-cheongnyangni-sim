import unittest
from dataclasses import replace
import driving_simulator as s
from replay import req

class HeadwayScopeTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(s.Config().headway_scope,'all_blocks')
    def test_invalid(self):
        with self.assertRaises(ValueError): s.Config(headway_scope='invalid')
    def test_scoped_headway(self):
        for r in ('YS>IC:B01','YS>IC:B02','CR>WS:B01','CR>WS:B02'):
            a=s.m.Occupancy(r,0,1,'a','GJ'); b=s.m.Occupancy(r,120,121,'b','GJ')
            c=s.Config(headway_scope='section_entry')
            self.assertEqual(s.entry_headway(a,b,c),180 if r.endswith('B01') else 0)
            self.assertEqual(s.entry_headway(a,b,s.Config()),180)
    def test_clearance_still_checked(self):
        r='YS>IC:B02'; a=s.Lock('a','GJ',r,0,40); b=s.Lock('b','GJ',r,30,60)
        self.assertTrue(any(v[0]=='reservation' for v in s.validate([a,b],[],s.Config(headway_scope='section_entry'))))
    def test_validator_scoped(self):
        for idx in (1,2):
            r=f'YS>IC:B0{idx}';a=s.Lock('a','GJ',r,0,10);b=s.Lock('b','GJ',r,120,130)
            entries=[s.m.Occupancy(r,0,0,'a','GJ'),s.m.Occupancy(r,120,120,'b','GJ')]
            self.assertTrue(any(v[0]=='headway' for v in s.validate([a,b],entries,s.Config())))
            self.assertEqual(bool(s.validate([a,b],entries,s.Config(headway_scope='section_entry'))),idx==1)
    def test_mixed(self):
        requests=[req('a','GJ'),req('b','ITX',entry=120)]
        for scope in ('all_blocks','section_entry'):
            r=s.run(requests,s.Config(headway_scope=scope))
            self.assertEqual(r.status,'ok');self.assertFalse(r.violations)
    def test_external_guard(self):
        with self.assertRaises(ValueError):
            s.run([],s.Config(headway_scope='section_entry'),external=[s.m.Occupancy('YS>IC:B01',0,1,'ext','GJ')])
