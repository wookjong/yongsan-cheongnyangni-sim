"""v4.24 Phase 2a tests: restored traffic is well-formed and actually interacts with other trains."""
import unittest,csv,collections
from dataclasses import replace
from pathlib import Path
import driving_simulator as s
from fixed_inputs import profile,m,metro
import inputs_v424 as iv

DATA_OK=(iv.OBS/'korail_raw'/'plan_dep_서울_20260901_20261231.json').exists()

def base_cfg():
    cfg=s.Config(**vars(profile('transfer_integrated_low',dt=2)))
    return replace(cfg,timetable_mode='hold',driving_mode='refined',slack_fraction=1.,headway=m.HeadwayPolicy(fixed_s=180))

class KricEra(unittest.TestCase):
    def setUp(self):
        self.ti=[r for r in iv.read(iv.P/'train_inputs.csv') if r['era']==iv.ERA]
        self.ev=[r for r in iv.read(iv.P/'station_events.csv') if r['era']==iv.ERA]
    def test_counts_and_provenance(self):
        self.assertEqual(len(self.ti),196)
        labels=collections.Counter(r['source_label'] for r in self.ti if r['service']!='BD')
        self.assertTrue(set(labels)<={'KRIC-identical','KRIC-shift','KRIC-rebuilt','KRIC-template'})
        self.assertNotIn('K5114',{r['train_id'] for r in self.ti})  # not in KRIC
        self.assertIn('K5168',{r['train_id'] for r in self.ti})     # only in KRIC
    def test_no_negative_or_inverted_times(self):
        for r in self.ev:
            for c in ('arrival_s','departure_s'):
                if r[c]:self.assertGreaterEqual(float(r[c]),0,r)
            if r['arrival_s'] and r['departure_s']:self.assertGreaterEqual(float(r['departure_s']),float(r['arrival_s']),r)
    def test_engine_accepts_all_requests(self):
        rs,_=metro(iv.ERA,'평일',base_cfg(),True)
        self.assertEqual(len(rs),196)
        for q in rs:self.assertGreaterEqual(q.entry_s,q.train.earliest_entry_s)

@unittest.skipUnless(DATA_OK,'rail_observation raw data not present')
class Intercity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg=base_cfg()
        cls.reqs,cls.refs,cls.dep,cls.arr,cls.coupled,cls.meta=iv.intercity_2026('20261130',cls.cfg,'planned',m,s)
    def test_ktx_and_freight_present(self):
        kinds=collections.Counter(r['kind'] for r in self.refs.values())
        self.assertEqual(kinds['FRT'],6)
        self.assertGreater(kinds['KTX'],20)
    def test_coupling_from_planned_only(self):
        for tid in self.coupled:
            ids=self.refs[tid]['ids'].split('+');self.assertEqual(len(ids),2)
        # coupled consist doubles train length in the engine
        q=next(q for q in self.reqs if q.train.id in self.coupled)
        one=s.geometry(q,self.cfg).req.train.length_override_m
        two=s.geometry(q,replace(self.cfg,coupled_train_ids=self.coupled)).req.train.length_override_m
        self.assertAlmostEqual(two,2*one)
    def test_planned_entry_uses_no_actuals(self):
        for tid,r in self.refs.items():
            if r['kind']=='KTX' and r['direction']=='DN':self.assertAlmostEqual(r['entry'],r['plan_seoul']+iv.KTX_DN_YS_AFTER_SEOUL)
    def test_freight_crew_change_stop(self):
        for q in self.reqs:
            if q.train.service=='FRT':self.assertGreater(q.train.dwell_override_s['CR'],0)

class Interaction(unittest.TestCase):
    def test_freight_delays_following_local(self):
        cfg=base_cfg()
        f=m.Train('F_TEST','FRT','DN',stops_override=('CR',),dwell_override_s={'CR':180.},allowance_scenario='distance4')
        g=m.Train('G_TEST','GJ','DN',stops_override=tuple(iv.ORDER),allowance_scenario='distance4')
        qf=s.old.Request(f,m.candidate_routes('FRT','DN',f)[0],1000.)
        qg=s.old.Request(g,m.candidate_routes('GJ','DN',g)[0],1030.)
        solo=s.run([qg],cfg,record=False).states[0].arrived
        mixed=s.run([qf,qg],cfg,record=True)
        self.assertEqual(mixed.status,'ok');self.assertEqual(len(mixed.violations),0)
        gj=next(st for st in mixed.states if st.req.train.id=='G_TEST')
        self.assertGreater(gj.arrived,solo+30)  # slower freight ahead must hold the local back
        blockers={e.get('blocker') for e in mixed.events if e['event']=='DENIED' and e['train_id']=='G_TEST'}
        self.assertIn('F_TEST',blockers)

class Pacing(unittest.TestCase):
    def test_2024_plan_profiles_cover_observed_patterns(self):
        prof=iv.itx_profiles_2024()
        for key in (('DN','YS|CR'),('DN','YS|WS|CR'),('DN','YS|OS|WS|CR'),('UP','CR|YS'),('UP','CR|WS|YS'),('UP','CR|WS|OS|YS')):
            self.assertIn(key,prof)
            last=key[1].split('|')[-1];self.assertIn(last,prof[key])
            offs=[a for a,b in prof[key].values()];self.assertTrue(all(x>0 for x in offs))
    def test_paced_itx_reaches_planned_stop_target(self):
        cfg=base_cfg();prof=iv.itx_profiles_2024()[('DN','YS|WS|CR')]
        t=m.Train('ITX_P','ITX','DN',stops_override=('YS','WS','CR'),allowance_scenario='distance4')
        q0=s.old.Request(t,m.candidate_routes('ITX','DN',t)[0],0.);g=s.geometry(q0,cfg);dep=20000.
        q=replace(q0,entry_s=dep-g.stops.get(0,0))
        free=s.run([q],replace(cfg,departure_targets={('ITX_P','YS'):dep}),record=False).states[0]
        tgt={('ITX_P',st):dep+a for st,(a,b) in prof.items()};dts={('ITX_P','YS'):dep,('ITX_P','WS'):dep+prof['WS'][1]}
        paced=s.run([q],replace(cfg,departure_targets=dts,arrival_targets=tgt),record=False).states[0]
        ws=lambda st:next(r['arrival_s'] for r in st.stop_records.values() if r['station']=='WS')
        self.assertGreater(ws(paced),ws(free)+60)          # pacing slows a free-running ITX
        self.assertLessEqual(abs(ws(paced)-tgt[('ITX_P','WS')]),cfg.dt*3)  # and meets the planned stop time
        self.assertGreaterEqual(min(r['departure_s'] for r in paced.stop_records.values() if r['station']=='WS'),dts[('ITX_P','WS')]-cfg.dt)

if __name__=='__main__':unittest.main()

class HeadwayRule(unittest.TestCase):
    """v4.24: operational headway and physical occupancy are separate; 'none' keeps occupancy/clearance."""
    def pair(self,cfg,gap):
        a=m.Train('HA','GJ','DN',stops_override=tuple(iv.ORDER),allowance_scenario='distance4')
        b=m.Train('HB','GJ','DN',stops_override=tuple(iv.ORDER),allowance_scenario='distance4')
        qa=s.old.Request(a,m.candidate_routes('GJ','DN',a)[0],1000.);qb=s.old.Request(b,m.candidate_routes('GJ','DN',b)[0],1000.+gap)
        r=s.run([qa,qb],cfg,record=True);self.assertEqual(r.status,'ok');self.assertEqual(len(r.violations),0)
        st={x.req.train.id:x for x in r.states};ia={l.rid:l.start for l in r.locks if l.owner=='HA'};ib={l.rid:l.start for l in r.locks if l.owner=='HB'}
        return min(ib[k]-ia[k] for k in ia if k in ib and m.R[k].kind=='block')
    def test_h180_enforces_front_entry_headway(self):
        cfg=replace(base_cfg(),driving_mode='off',timetable_mode='off')
        self.assertGreaterEqual(self.pair(cfg,60.),180-1e-6)
    def test_none_allows_closer_following_but_keeps_occupancy(self):
        cfg=replace(base_cfg(),driving_mode='off',timetable_mode='off',headway_scope='none')
        g=self.pair(cfg,60.)
        self.assertLess(g,180.)   # closer than the operational headway
        self.assertGreater(g,0.)  # but never simultaneous: occupancy/adjacency still separate the trains
    def test_invalid_scope_rejected(self):
        with self.assertRaises(ValueError):replace(base_cfg(),headway_scope='bogus')

import dispatch_policy as DP
class DispatchPolicies(unittest.TestCase):
    def two(self):
        a=m.Train('PA','GJ','DN',stops_override=tuple(iv.ORDER),allowance_scenario='distance4')
        b=m.Train('PB','GJ','DN',stops_override=tuple(iv.ORDER),allowance_scenario='distance4')
        return [s.old.Request(a,m.candidate_routes('GJ','DN',a)[0],1000.),s.old.Request(b,m.candidate_routes('GJ','DN',b)[0],1120.)]
    def cfg(self,pol):return replace(base_cfg(),driving_mode='off',timetable_mode='off',dispatch_policy=pol)
    def test_fcfs_policy_equals_no_policy(self):
        r0=s.run(self.two(),self.cfg(None),record=False);r1=s.run(self.two(),self.cfg(DP.Policy()),record=False)
        self.assertEqual([x.arrived for x in r0.states],[x.arrived for x in r1.states])
    def test_planned_order_holds_later_planned_train(self):
        # PB is planned first (planned 900) but ready later (1120); PA planned 1000, ready 1000.
        pol=DP.PlannedOrder({'PA':1000.,'PB':900.},horizon_s=300.)
        r=s.run(self.two(),self.cfg(pol),record=True);self.assertEqual(len(r.violations),0)
        st={x.req.train.id:x for x in r.states}
        self.assertLess(st['PB'].admitted,st['PA'].admitted)  # order kept: PB enters first
        self.assertTrue(any(e['event']=='DENIED' and e.get('reason')=='POLICY_ORDER' and e['train_id']=='PA' for e in r.events))
    def test_planned_order_horizon_limits_hold(self):
        pol=DP.PlannedOrder({'PA':1000.,'PB':900.},horizon_s=60.)  # PB too far away -> no hold
        r=s.run(self.two(),self.cfg(pol),record=False);st={x.req.train.id:x for x in r.states}
        self.assertLess(st['PA'].admitted,st['PB'].admitted)
    def test_class_priority_key(self):
        k=DP.ClassPriority();self.assertLess(k.rank['KTX'],k.rank['GJ'])
        self.assertIsNone(DP.build('fcfs'));self.assertRaises(ValueError,DP.build,'x')

import delay_trace as DT
class DelayTrace(unittest.TestCase):
    def rows(self):
        mk=lambda d,no,v,h=8:dict(date=d,train_no=no,cls='KTX',direction='DN',weekday='0',hour=str(h),entry_delay=str(v),exit_delay='',exit_est='True')
        return [mk('20260907','00802',120),mk('20260907','00804',60),mk('20260914','00802',0),mk('20261102','00802',9999)]
    def test_sampler_uses_calibration_months_only(self):
        for seed in range(20):
            sp=DT.EntryDelaySampler(self.rows(),seed);self.assertIn(sp.day,('20260907','20260914'))
            self.assertLess(sp.delay('KTX','DN','00802',8),9999)
    def test_different_dates_draw_different_streams(self):
        rows=[dict(r,date=f'202609{d:02d}') for d in range(1,29) for r in self.rows()[:1]]
        days={DT.EntryDelaySampler(rows,1,f'202611{d:02d}').day for d in range(1,29)}
        self.assertGreater(len(days),5)  # same seed, different simulated dates -> different calibration days
        self.assertEqual(DT.EntryDelaySampler(rows,1,'20261103').day,DT.EntryDelaySampler(rows,1,'20261103').day)
    def test_holidays_and_disrupted_days_never_drawn(self):
        rows=[dict(r,date=d) for d in ('20260923','20260924','20260925','20261005','20261009','20261008') for r in self.rows()[:1]]
        for seed in range(40):
            self.assertNotIn(DT.EntryDelaySampler(rows,seed,'20261103').day,DT.HOLIDAYS)
    def test_itx_recovery_targets(self):
        import p5_propagation as P5
        prof={'CR':(0.,30.),'WS':(300.,330.),'YS':(900.,None)};stops=('CR','WS','YS')
        a0,d0=P5.itx_targets('T',1000.,200.,prof,stops,0.);a1,d1=P5.itx_targets('T',1000.,200.,prof,stops,.5)
        self.assertEqual(a0[('T','YS')],1000+200+900)   # no recovery: full entry delay kept
        self.assertEqual(a1[('T','YS')],1000+100+900)   # half recovered
        self.assertEqual(d1[('T','WS')],1000+100+330);self.assertNotIn(('T','YS'),d1)
    def test_day_block_keeps_same_day(self):
        sp=DT.EntryDelaySampler(self.rows(),0);sp.day='20260907'
        self.assertEqual(sp.delay('KTX','DN','00802',8),120);self.assertEqual(sp.delay('KTX','DN','00804',8),60)
        self.assertIn(sp.delay('KTX','DN','00999',8),(120,60))  # missing train -> same day, same 3-h bin
    def test_trace_separates_wait_and_lost_time(self):
        cfg=base_cfg()
        f=m.Train('F_TEST','FRT','DN',stops_override=('CR',),dwell_override_s={'CR':180.},allowance_scenario='distance4')
        g=m.Train('G_TEST','GJ','DN',stops_override=tuple(iv.ORDER),allowance_scenario='distance4')
        qf=s.old.Request(f,m.candidate_routes('FRT','DN',f)[0],1000.);qg=s.old.Request(g,m.candidate_routes('GJ','DN',g)[0],1030.)
        solo=s.run([qg],cfg,record=False).states[0].arrived
        r=s.run([qf,qg],cfg,record=True)
        rows,edges=DT.trace(r,{'G_TEST':0.},{'G_TEST':solo},lambda st:st.arrived)
        row=next(x for x in rows if x['train_id']=='G_TEST')
        self.assertGreater(row['endogenous'],0)
        self.assertGreaterEqual(row['request_wait']+1e-6,row['lost_stop_attributed'])
        self.assertTrue(all(b=='F_TEST' for (b,v) in edges if v=='G_TEST'))
        self.assertAlmostEqual(row['endogenous'],row['lost_stop_attributed']+row['unattributed'],places=1)

class SbPassingRule(unittest.TestCase):
    def setup(self,gap):
        cfg=replace(base_cfg(),headway=m.HeadwayPolicy(fixed_s=120))
        l=m.Train('L_GJ','GJ','DN',stops_override=tuple(iv.ORDER),allowance_scenario='distance4')
        k=m.Train('K_FAST','KTX','DN',stops_override=('CR',),dwell_override_s={'CR':60.},allowance_scenario='distance4')
        reqs=[s.old.Request(l,m.candidate_routes('GJ','DN',l)[0],1000.),s.old.Request(k,m.candidate_routes('KTX','DN',k)[0],1000.+gap)]
        return reqs,cfg
    def run_rule(self,gap):
        reqs,cfg=self.setup(gap);lo=lambda st:m.effective(st.req.train).line
        base=s.run(reqs,cfg,record=True)
        res,passes,it=DP.apply_sb_passing(reqs,cfg,lambda r,c:s.run(r,c,record=True),lo,m.candidate_routes)
        return base,res,passes
    def test_fast_train_overtakes_local_at_sb(self):
        base,res,passes=self.run_rule(240.)
        self.assertEqual(passes,(('L_GJ','K_FAST'),))
        self.assertEqual(len(res.violations),0)
        a={x.req.train.id:x for x in base.states};b={x.req.train.id:x for x in res.states}
        self.assertLess(b['K_FAST'].arrived,a['K_FAST'].arrived-30)  # fast train gains
        self.assertGreater(b['L_GJ'].arrived,a['L_GJ'].arrived)      # local pays a cost
        self.assertLess(b['K_FAST'].arrived,b['L_GJ'].arrived)       # order changed
    def test_no_pass_when_fast_train_far_behind(self):
        base,res,passes=self.run_rule(1500.)
        self.assertEqual(passes,())
