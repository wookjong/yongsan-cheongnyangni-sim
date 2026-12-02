import unittest
from dataclasses import replace
import timetable_simulator as s
from replay import req
class TimetableTests(unittest.TestCase):
 def test_no_target_regression(self):
  import integrated_simulator as old
  q=req('a','GJ');a=old.run([q]).states[0];b=s.run([q]).states[0]
  self.assertEqual((a.arrived,a.departure,a.completion),(b.arrived,b.departure,b.completion))
 def test_early_departure_gate(self):
  q=req('a','GJ');base=s.run([q]).states[0];rec=next(v for v in base.stop_records.values() if v['station']=='IC');target=rec['departure_s']+60
  r=s.run([q],s.Config(timetable_mode='hold',departure_targets={('a','IC'):target}));v=next(v for v in r.states[0].stop_records.values() if v['station']=='IC')
  self.assertEqual(r.status,'ok');self.assertGreaterEqual(v['departure_s'],target);self.assertGreater(v['timetable_hold_s'],0)
 def test_late_recovery(self):
  q=req('a','GJ');q=replace(q,train=replace(q.train,dwell_override_s={'SB':300}));st=s.run([q]).states[0];a=next(v for v in st.stop_records.values() if v['station']=='SB')['arrival_s'];targets={('a','SB'):a+120}
  h=s.run([q],s.Config(timetable_mode='hold',departure_targets=targets)).states[0];r=s.run([q],s.Config(timetable_mode='recover',departure_targets=targets)).states[0]
  h=next(v for v in h.stop_records.values() if v['station']=='SB');r=next(v for v in r.stop_records.values() if v['station']=='SB');self.assertLess(r['departure_s'],h['departure_s']);self.assertGreaterEqual(r['departure_s'],targets['a','SB']);self.assertGreaterEqual(r['effective_required_s'],r['procedure_s'])
 def test_terminal_not_gated(self):
  q=req('a','GJ');a=s.run([q]).states[0];b=s.run([q],s.Config(timetable_mode='hold',departure_targets={('a','CR'):100000})).states[0];self.assertEqual(a.completion,b.completion)
 def test_pass_not_gated(self):
  q=req('a','KTX');a=s.run([q]).states[0];b=s.run([q],s.Config(timetable_mode='hold',departure_targets={('a','SB'):100000})).states[0];self.assertEqual(a.arrived,b.arrived)
if __name__=='__main__':unittest.main()
