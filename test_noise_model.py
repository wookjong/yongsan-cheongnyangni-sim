"""Tests for noise_model.py and the noise mode of simulate_timetable.py."""
import csv,tempfile,unittest,copy
from pathlib import Path
import noise_model as NM
import simulate_timetable as TT
from test_timetable_input import write,gj_dn

class NoiseModelTest(unittest.TestCase):
    def setUp(self):
        self.p=NM.load();self.p['ktx_cr_dwell']['enabled']=True   # off in noise_params.json; tests exercise it

    def test_reproducible_and_nonnegative(self):
        a=NM.Noise(self.p,'k|1');b=NM.Noise(self.p,'k|1');c=NM.Noise(self.p,'k|2')
        va=[a.entry('KTX','UP') for _ in range(200)];vb=[b.entry('KTX','UP') for _ in range(200)]
        self.assertEqual(va,vb);self.assertTrue(all(v>=0 for v in va))
        self.assertNotEqual(va,[c.entry('KTX','UP') for _ in range(200)])

    def test_ktx_up_arrival_source_has_more_on_time(self):
        # fitted: the CR arrival delay is zero more often than the CR departure delay (dwell absorbs lateness)
        e=self.p['entry'];self.assertGreater(e['KTX_UP_arrival']['p0'],e['KTX_UP_departure']['p0'])

    def test_disabled_components_give_zero(self):
        p=copy.deepcopy(self.p);p['dwell']['metro']['enabled']=False;p['entry']['metro']['enabled']=False
        n=NM.Noise(p,1);self.assertEqual(n.dwell('T','GJ','WS',8),0.);self.assertEqual(n.entry('GJ','DN'),0.)
        self.assertEqual(NM.Noise(self.p,1).dwell('T','KTX','CR',8),0.)

    def test_scale_zero_removes_noise(self):
        n=NM.Noise(self.p,3,scale=0.)
        self.assertEqual(sum(n.entry('ITX','UP') for _ in range(50)),0.)
        self.assertEqual(sum(n.dwell('T','GJ','WS',8) for _ in range(50)),0.)

    def test_dwell_noise_reaches_engine_and_delays_train(self):
        p=copy.deepcopy(self.p);g=p['dwell']['metro']
        for grp in ('minor','major'):
            for per in ('peak','offpeak'):g[grp][per]=dict(mean_s=200.,p_event=0.)
        with tempfile.TemporaryDirectory() as d:
            pp=Path(d)/'p.json';import json;pp.write_text(json.dumps(p),encoding='utf-8')
            base,_=TT.simulate(write(gj_dn('G1',8*3600),d),Path(d)/'a',quiet=True)
            nz,_=TT.simulate(write(gj_dn('G1',8*3600),d),Path(d)/'b',seed=1,delays='noise',noise_params=pp,quiet=True)
            self.assertEqual(nz['violations'],0);self.assertGreater(nz['dwell_noise_total_s'],100.)
            self.assertGreater(nz['exit_delay_by_type']['완행']['mean_s'],base['exit_delay_by_type']['완행']['mean_s']+60.)

    def test_ktx_up_arrival_mode_keeps_departure_target(self):
        rows=[['K1','KTX','상행','청량리','08:00:00','08:03:00','정차','',''],['K1','KTX','상행','용산','08:17:00','','통과','','']]
        with tempfile.TemporaryDirectory() as d:
            cfg=TT.s.Config(**vars(TT.profile('transfer_integrated_low',dt=2)))
            reqs,dep_t,arr_t,info=TT.build(TT.load_timetable(write(rows,d)),cfg)
            p=copy.deepcopy(self.p);p['ktx_cr_dwell']['enabled']=False         # pre-7c rule: dwell may shrink to the minimum
            d2=dict(dep_t);r2,exo,_=TT.apply_noise(reqs,d2,arr_t,info,'x|5',0.,p,'arrival')
            self.assertEqual(d2[('K1','CR')],8*3600+180.)                    # planned departure unchanged
            self.assertEqual(r2[0].train.dwell_override_s['CR'],TT.KTX_MIN_DWELL_CR)
            self.assertAlmostEqual(r2[0].entry_s,reqs[0].entry_s+exo['K1'])

    def test_ktx_cr_dwell_moves_departure_target(self):
        rows=[['K1','KTX','상행','청량리','08:00:00','08:03:00','정차','',''],['K1','KTX','상행','용산','08:17:00','','통과','','']]
        with tempfile.TemporaryDirectory() as d:
            cfg=TT.s.Config(**vars(TT.profile('transfer_integrated_low',dt=2)))
            reqs,dep_t,arr_t,info=TT.build(TT.load_timetable(write(rows,d)),cfg)
            for k in range(20):
                d2=dict(dep_t);r2,exo,_=TT.apply_noise(reqs,d2,arr_t,info,f'x|{k}',0.,self.p,'arrival')
                y=NM.Noise(self.p,f'x|{k}').cr_extra(exo['K1'])                  # same seed -> same separate CR stream
                self.assertAlmostEqual(d2[('K1','CR')],8*3600+180.+max(0.,exo['K1']+y))
                self.assertEqual(r2[0].train.dwell_override_s['CR'],TT.KTX_FLOOR_DWELL_CR)

    def test_cr_dwell_off_by_default(self):
        self.assertFalse(NM.load()['ktx_cr_dwell']['enabled']);self.assertIsNone(NM.Noise(NM.load(),1).cr_extra(50.))

    def test_ktx_downstream_recovery(self):
        rows=[['K1','KTX','상행','청량리','08:00:00','08:03:00','정차','',''],['K1','KTX','상행','용산','08:17:00','','통과','','']]
        with tempfile.TemporaryDirectory() as d:
            cfg=TT.s.Config(**vars(TT.profile('transfer_integrated_low',dt=2)))
            reqs,dep_t,arr_t,info=TT.build(TT.load_timetable(write(rows,d)),cfg)
            ys=[k for k in arr_t if k[0]=='K1' and k[1]!='CR'];self.assertTrue(ys)
            for rec,keep in ((None,0.),(0.,1.),(0.5,.5)):
                p=copy.deepcopy(self.p)
                if rec is not None:p['ktx_cr_dwell']['downstream_recovery']=rec
                d2=dict(dep_t);a2=dict(arr_t);TT.apply_noise(reqs,d2,a2,info,'x|3',0.,p,'arrival')
                late=d2[('K1','CR')]-dep_t[('K1','CR')]
                for k in ys:self.assertAlmostEqual(a2[k]-arr_t[k],late*keep)

    def test_cr_extra_bins_and_stream(self):
        c=self.p['ktx_cr_dwell'];self.assertEqual(len(c['bins']),len(NM.CR_BINS)+1)
        self.assertEqual([NM.cr_bin(x) for x in (-5,0,60,120,200,300,301)],[0,0,1,1,2,2,3])
        # the CR stream does not change the entry draws (runs stay comparable with the pre-7c config)
        a=NM.Noise(self.p,'s|1');b=NM.Noise(self.p,'s|1')
        va=[];vb=[]
        for _ in range(30):va.append(a.entry('KTX','UP'));a.cr_extra(va[-1])
        for _ in range(30):vb.append(b.entry('KTX','UP'))
        self.assertEqual(va,vb)
        self.assertEqual(NM.Noise(self.p,'s|1',scale=0.).cr_extra(100.),0.)

    def test_entry_by_train_number(self):
        # a train always late in Sep-Oct (p0 0) draws > 0; an unknown number falls back to the class distribution
        p=copy.deepcopy(self.p);bt=p['entry_by_train'];self.assertTrue(bt['enabled'])
        late=[no for no,t in bt['ITX_UP'].items() if t['p0']==0.][0]
        n=NM.Noise(p,'t|1');self.assertTrue(all(n.entry('ITX','UP',train_no=late)>0 for _ in range(50)))
        a=NM.Noise(p,'t|2');b=NM.Noise(p,'t|2');p2=copy.deepcopy(p);p2['entry_by_train']['enabled']=False;c=NM.Noise(p2,'t|2')
        self.assertEqual([a.entry('ITX','UP',train_no='99999') for _ in range(30)],[c.entry('ITX','UP',train_no=late) for _ in range(30)])
        self.assertEqual(len(bt['KTX_UP_arrival']),len(bt['KTX_UP_departure']))

if __name__=='__main__':unittest.main()
