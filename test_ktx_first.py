"""Phase 7d: KTXFirstAtMerge (--ktx-first) keeps a KTX planned first ahead of a local that would leave CR first."""
import csv,json,copy,tempfile,unittest
from pathlib import Path
import simulate_timetable as TT,noise_model as NM
from test_timetable_input import write

def gj_up(tid,t0):
    """A KRIC weekday GJ UP all-stop train starting at 청량리, shifted so it arrives at 청량리 at t0 (s)."""
    with open(TT.P/'station_events.csv',encoding='utf-8-sig') as f:
        ev=[r for r in csv.DictReader(f) if r['era']=='2026-KRIC' and r['direction']=='UP' and r['line']=='GJ']
    first=next(r['train_id'] for r in ev if r['station']=='CR' and r['event_type']=='stop' and r['arrival_s'])
    rows=[r for r in ev if r['train_id']==first];base=float(next(r['arrival_s'] for r in rows if r['station']=='CR'))
    out=[]
    for r in rows:
        a=float(r['arrival_s'])-base+t0 if r['arrival_s'] else None;d=float(r['departure_s'])-base+t0 if r['departure_s'] else None
        out.append([tid,'완행','상행',TT.CODE2NAME[r['station']],TT.fmt_time(a),TT.fmt_time(d),'정차' if r['event_type']=='stop' else '통과','',''])
    return out

T0=8*3600
# KTX planned first (CR 08:00-08:02) but arrives 300 s late (fixed noise); the local (CR 08:04-08:05) is held at entry
# by PlannedOrder until the KTX has entered, then dwells only 1 min and would leave CR before the KTX
ROWS=[['K1','KTX','상행','청량리','08:00:00','08:02:00','정차','',''],['K1','KTX','상행','용산','08:16:00','','통과','','']]+gj_up('L1',T0+240)
def late_ktx_params(d):
    p=copy.deepcopy(NM.load());p['day_sigma']=0.;p['entry_by_train']['enabled']=False;p['ktx_cr_dwell']['enabled']=False
    for k,c in p['entry'].items():c['enabled']=False
    p['entry']['KTX_UP_arrival'].update(enabled=True,p0=0.,median_s=300.,sigma=0.)
    for g in p['dwell'].values():g['enabled']=False
    f=Path(d)/'p.json';f.write_text(json.dumps(p),encoding='utf-8');return f

class KTXFirstTest(unittest.TestCase):
    def run_tt(self,d,name,**kw):
        summ,_=TT.simulate(write(ROWS,d),Path(d)/name,order=900,quiet=True,seed=1,delays='noise',noise_params=late_ktx_params(d),**kw)
        with open(Path(d)/name/'trains.csv',encoding='utf-8-sig') as f:tr={r['train_id']:r for r in csv.DictReader(f)}
        return summ,tr

    def test_ktx_leaves_first_and_local_waits(self):
        with tempfile.TemporaryDirectory() as d:
            s0,base=self.run_tt(d,'a');s1,kf=self.run_tt(d,'b',ktx_first=600)
            self.assertEqual(s0['violations'],0);self.assertEqual(s1['violations'],0)
            self.assertGreater(float(base['K1']['exit_delay_s']),60.)          # follows the local
            self.assertLess(float(kf['K1']['exit_delay_s']),float(base['K1']['exit_delay_s'])-60.)
            self.assertGreater(float(kf['L1']['exit_delay_s']),float(base['L1']['exit_delay_s']))

    def test_short_horizon_does_not_hold(self):
        # the KTX is ready well over 10 s after the local could leave: beyond the horizon, so nothing changes
        with tempfile.TemporaryDirectory() as d:
            _,base=self.run_tt(d,'a');_,kf=self.run_tt(d,'b',ktx_first=10)
            self.assertEqual(base['K1']['exit_delay_s'],kf['K1']['exit_delay_s']);self.assertEqual(base['L1']['exit_delay_s'],kf['L1']['exit_delay_s'])

    def test_requires_order(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(TT.TimetableError):TT.simulate(write(ROWS,d),Path(d)/'c',quiet=True,ktx_first=180)

if __name__=='__main__':unittest.main()
