import unittest,math
from vehicle_dynamics import *
import dynamics_simulator as d
import station_simulator as old
from replay import req
class DynamicsTests(unittest.TestCase):
    def test_itx_formula(self):
        v=VEHICLES['ITX'];self.assertAlmostEqual(v.resistance_n(90/3.6),G*360*(1.2334602+.0138498*90+.0001909*90**2))
    def test_limits(self):
        for v in VEHICLES.values():
            for speed in range(1,91):
                u=speed/3.6;f=v.force_n(u);self.assertLessEqual(f*u,v.efficiency*v.power_kw*1000+1e-6);self.assertLessEqual(f,v.adhesion_n(u)+1e-6);self.assertLessEqual(v.acceleration(u),v.start_accel_kmh_s/3.6+1e-7)
    def test_decay(self):
        for v in VEHICLES.values():self.assertGreater(v.acceleration(0),v.acceleration(90/3.6));self.assertLess(v.coasting_acceleration(20),0)
    def test_legacy(self):
        qs=[req('a','GJ'),req('b','ITX',entry=200)];a=d.run(qs,d.Config(dynamics_mode='legacy'));b=old.run(qs);self.assertEqual(a.events,b.events)
    def test_length(self):
        self.assertEqual(d.geometry(req('a','BD'),d.Config()).req.train.length_override_m,120)
        self.assertEqual(d.geometry(req('a','KTX'),d.Config()).req.train.length_override_m,150.5)
    def test_solo_all(self):
        for k in ('GJ','GJX','ITX','KTX','BD','FRT'):
            r=d.run([req('a',k)],d.Config(dynamics_mode='traction_freight'));self.assertEqual(r.status,'ok',k);self.assertFalse(r.violations)
    def test_follow(self):
        r=d.run([req('a','GJ'),req('b','ITX',entry=200)]);self.assertEqual(r.status,'ok');self.assertFalse(r.violations)
    def test_freight_option(self):
        self.assertIsNone(vehicle_for('FRT','traction'));self.assertEqual(vehicle_for('FRT','traction_freight').mass_t,1000)
    def test_line1(self):
        v=vehicle_for('GJ','traction_line1');self.assertAlmostEqual(v.resistance_n(90/3.6),1000*.8*(.0016*90**2+.14*90+11))
    def test_disabled_noise(self):
        q=req('a','ITX');self.assertEqual(d.run([q]).events,d.run([q],d.Config(seed=10,entry_jitter_max_s=100)).events)
if __name__=='__main__':unittest.main()
