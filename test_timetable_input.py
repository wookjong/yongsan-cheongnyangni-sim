"""Tests for simulate_timetable.py (user timetable CSV -> simulation)."""
import csv,json,tempfile,unittest
from pathlib import Path
import simulate_timetable as TT

HDR=TT.HEADER
def write(rows,d):
    p=Path(d)/'tt.csv'
    with open(p,'w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(HDR);w.writerows(rows)
    return p
def gj_dn(tid,t0):
    """A KRIC weekday GJ DN all-stop train, shifted so it leaves 용산 at t0 (s)."""
    with open(TT.P/'station_events.csv',encoding='utf-8-sig') as f:
        ev=[r for r in csv.DictReader(f) if r['era']=='2026-KRIC' and r['direction']=='DN' and r['line']=='GJ']
    first=next(r['train_id'] for r in ev if r['station']=='YS' and r['event_type']=='stop')
    rows=[r for r in ev if r['train_id']==first];base=float(next(r['departure_s'] for r in rows if r['station']=='YS'))
    out=[]
    for r in rows:
        a=float(r['arrival_s'])-base+t0 if r['arrival_s'] else None;d=float(r['departure_s'])-base+t0 if r['departure_s'] else None
        out.append([tid,'완행','하행',TT.CODE2NAME[r['station']],TT.fmt_time(a),TT.fmt_time(d),'정차' if r['event_type']=='stop' else '통과','',''])
    return out

class TimetableInputTest(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(TT.parse_time('07:05'),25500.);self.assertEqual(TT.parse_time('25:10:30'),90630.)
        self.assertIsNone(TT.parse_time(''));self.assertEqual(TT.fmt_time(90630),'25:10:30')
        with self.assertRaises(TT.TimetableError):TT.parse_time('7:75')

    def test_rejects_bad_rows(self):
        bad={'type':[['A','전철','하행','용산','','08:00','정차','','']],
             'station':[['A','완행','하행','서울','','08:00','정차','','']],
             'order':[['A','완행','하행','용산','','08:10','정차','',''],['A','완행','하행','이촌','08:05','08:06','정차','','']],
             'coupled':[['A','완행','하행','용산','','08:00','정차','Y','']]}
        with tempfile.TemporaryDirectory() as d:
            for k,rows in bad.items():
                with self.subTest(k),self.assertRaises(TT.TimetableError):TT.load_timetable(write(rows,d))

    def test_itx_must_stop_at_its_corridor_terminal(self):
        # ITX DN starts at 용산: a timetable that passes 용산 has no route -> clear error, not a crash
        with tempfile.TemporaryDirectory() as d:
            p=write([['I1','ITX','하행','용산','','08:00','통과','',''],['I1','ITX','하행','청량리','08:16','','정차','','']],d)
            cfg=TT.s.Config(**vars(TT.profile('transfer_integrated_low',dt=2)))
            with self.assertRaises(TT.TimetableError):TT.build(TT.load_timetable(p),cfg)

    def test_rows_sorted_by_direction_and_targets(self):
        with tempfile.TemporaryDirectory() as d:
            p=write([['U','ITX','상행','용산','08:16','','정차','',''],['U','ITX','상행','청량리','','08:00','정차','','']],d)
            t=TT.load_timetable(p)[0];self.assertEqual([e['st'] for e in t['rows']],['CR','YS'])
            cfg=TT.s.Config(**vars(TT.profile('transfer_integrated_low',dt=2)))
            reqs,dep_t,arr_t,info=TT.build([t],cfg)
            self.assertEqual(dep_t,{('U','CR'):28800.});self.assertEqual(arr_t,{('U','YS'):29760.})
            self.assertEqual(info['U']['planned_exit'],29760.)

    def test_itx_behind_local_is_delayed_not_alone(self):
        itx=lambda tid:[[tid,'ITX','하행','용산','','08:02:00','정차','',''],[tid,'ITX','하행','청량리','08:18:00','','정차','','']]
        with tempfile.TemporaryDirectory() as d:
            alone,_=TT.simulate(write(itx('I1'),d),Path(d)/'a',quiet=True)
            mixed,_=TT.simulate(write(gj_dn('G1',8*3600)+itx('I1'),d),Path(d)/'b',quiet=True)
            self.assertEqual(alone['violations'],0);self.assertEqual(mixed['violations'],0)
            self.assertLess(alone['exit_delay_by_type']['ITX']['mean_s'],1.)
            self.assertGreater(mixed['exit_delay_by_type']['ITX']['mean_s'],60.)   # stuck behind the all-stop local
            with open(Path(d)/'b'/'trains.csv',encoding='utf-8-sig') as f:tr={r['train_id']:r for r in csv.DictReader(f)}
            self.assertGreater(float(tr['I1']['lost_stop_by_others_s'])+float(tr['I1']['other_loss_s']),60.)
            for f in ('trains.csv','stations.csv','waits.csv','summary.json'):self.assertTrue((Path(d)/'b'/f).exists())

if __name__=='__main__':unittest.main()
