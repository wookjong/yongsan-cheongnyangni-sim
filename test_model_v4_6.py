import unittest, json, math
from pathlib import Path
import yongsan_cheongnyangni_model_v4_6 as m

class ModelTests(unittest.TestCase):
    def plan(self,k,d,id,t=0,i=0,wait=None,**kw):
        tr=m.Train(id,k,d,**kw)
        return m.Plan(tr,m.candidate_routes(k,d,tr)[i],t,wait or {})
    def test_graph(self):
        self.assertEqual(set(m.R),set(m.NEXT))
        self.assertTrue(all(y in m.R for ys in m.NEXT.values() for y in ys))
        self.assertTrue(all(len(c)==2 and c<=set(m.R) for c in m.CONFLICTS))
        for section,ids in m.SECTION_LAYOUT.items():
            a,b=section.split('>'); self.assertAlmostEqual(sum(m.R[x].length_km for x in ids),abs(m.STATIONS[a][1]-m.STATIONS[b][1]))
        self.assertEqual(len(m.SECTION_LAYOUT['WS>CR']),12)
        self.assertEqual(len(m.SECTION_LAYOUT['CR>WS']),12)
        for k in m.SERVICES:
            for d in ('DN','UP'):
                for r in m.candidate_routes(k,d):
                    self.assertTrue(all(y in m.NEXT[x] for x,y in zip(r,r[1:])))
                    self.assertTrue(all(d in m.R[x].directions and m.SERVICES[k].line in m.R[x].lines for x in r))
                    self.assertTrue(all(t>=0 for t in m.min_times(r,k,m.Train('_',k,d))))
    def test_source_profile(self):
        for k,v,ref in [('GJ',0,[21.91,9.09,8,8.57,20.28]),('BD',0,[21.91,9.09,8,8.57,20.28]),('KTX',60,[10.25,8.25,8,9.57,23.09]),('ITX_WS_PASS',60,[10.25,8.25,8,9.09,21.91])]:
            s=m.SERVICES[k]; ts=m.block_profile([200]*12,v,0,90,s.accel_kmh_s,s.brake_kmh_s)
            self.assertEqual([round(ts[i],2) for i in [0,1,2,-2,-1]],ref)
    def test_nonstop_positive_and_tail(self):
        p=self.plan('KTX','DN','K'); e=m.plan_events(p); o=m.occupancies(p)
        self.assertGreater(next(b-a for r,a,b in e if r=='IC-DN'),0)
        self.assertGreater(o[2].end,e[2][2]); self.assertTrue(all(x.end>x.start for x in o))
    def test_collision_and_headway(self):
        a=self.plan('GJ','DN','a'); b=self.plan('KTX','DN','b')
        self.assertTrue(m.validate_schedule([a,b])); self.assertFalse(m.validate_schedule([a]))
        self.assertFalse(m.validate_schedule([a,self.plan('KTX','DN','c',2000)]))
        rid='WS>CR:B01'; leader=m.Occupancy(rid,0,20,'a','GJ'); f=m.Occupancy(rid,40,60,'b','KTX'); g=m.Occupancy(rid,40,60,'b','GJ')
        self.assertGreater(m.following_gap(leader,f),m.following_gap(leader,g))
        self.assertTrue(m.validate_schedule([],external=[leader,m.Occupancy(rid,21,30,'x','GJ')]))
    def test_overtake(self):
        a=self.plan('GJ','DN','local',0,1,{'SB-DN-LOOP':800}); b=self.plan('KTX','DN','fast',350)
        self.assertFalse(m.validate_schedule([a,b]))
        self.assertFalse(m.validate_schedule([a,b],headway_policy=m.HeadwayPolicy('matrix')))
        x=next(e for e in m.plan_events(a) if e[0]=='SB-DN-LOOP'); y=next(e for e in m.plan_events(b) if e[0]=='SB-DN-MAIN')
        self.assertTrue(x[1]<y[1]<x[2]); self.assertLess(m.plan_events(b)[-1][2],m.plan_events(a)[-1][2])
        self.assertTrue(m.validate_schedule([self.plan('GJ','DN','main',0,0,{'SB-DN-MAIN':800}),b]))
    def test_parallel_blocks(self):
        a=self.plan('GJ','DN','a'); b=self.plan('GJ','DN','b',120)
        self.assertFalse(m.validate_schedule([a,b],headway_policy=m.HeadwayPolicy(fixed_s=120)))
        self.assertTrue(m.validate_schedule([a,b]))
        def bounds(p):
            e=[x for x in m.plan_events(p) if x[0].startswith('WS>CR:')]; return e[0][1],e[-1][2]
        x,y=bounds(a),bounds(b); self.assertLess(max(x[0],y[0]),min(x[1],y[1]))
    def test_operational_fixed_boundaries(self):
        rid='WS>CR:B01'
        a=m.Occupancy(rid,0,20,'a','GJ')
        for h in (120,180,240):
            pol=m.HeadwayPolicy(fixed_s=h)
            for t in (h-0.01,h,h+100):
                b=m.Occupancy(rid,t,t+20,'b','KTX')
                self.assertEqual(bool(m.validate_schedule([],external=[a,b],headway_policy=pol)),t<h)
        self.assertTrue(m.validate_schedule([],external=[a,m.Occupancy(rid,179,199,'b','KTX')]))
        for h in (119,241,float('nan')):
            with self.assertRaises(ValueError): m.HeadwayPolicy(fixed_s=h)
    def test_ordered_matrix_and_variants(self):
        pol=m.HeadwayPolicy('matrix'); rid='WS>CR:B01'
        for lead,follow,h in [('GJ','KTX',240),('KTX','GJ',120),('GJ_TERM','ITX_WS_PASS',240),('GJX_TERM','BD',150),('FRT','BD',240),(None,'BD',240)]:
            a=m.Occupancy(rid,0,20,'a',lead)
            self.assertEqual(m.operational_headway(a,m.Occupancy(rid,h,h+20,'b',follow),pol),h)
            for t in (h-0.01,h):
                b=m.Occupancy(rid,t,t+20,'b',follow)
                self.assertEqual(bool(m.validate_schedule([],external=[a,b],headway_policy=pol)),t<h)
    def test_physical_gap_remains_and_direction_scope(self):
        a=m.Occupancy('WS>CR:B01',0,170,'a','GJ')
        b=m.Occupancy(a.resource,180,200,'b','KTX')
        errs=m.validate_schedule([],external=[a,b])
        self.assertTrue(any(e.startswith('Conflict') for e in errs))
        self.assertFalse(any(e.startswith('Headway') for e in errs))
        self.assertFalse(m.validate_schedule([],external=[a,m.Occupancy('CR>WS:B01',0,20,'b','GJ')]))
        self.assertFalse(m.validate_schedule([],external=[m.Occupancy('J_WS:L>DN',0,20,'a','BD'),m.Occupancy('J_WS:UP>GJ',24,44,'b','GJ')]))
    def test_every_common_block_and_old_example(self):
        a=self.plan('GJ','DN','local',0,1,{'SB-DN-LOOP':400}); b=self.plan('KTX','DN','fast',185)
        errors=m.validate_schedule([a,b])
        self.assertTrue(any(e.startswith('Headway') and 'IC>SB:' in e for e in errors))
    def test_wait_invalid(self):
        p=self.plan('KTX','DN','K',wait={'IC-DN':30}); self.assertTrue(m.validate_schedule([p]))
        p=self.plan('GJ','DN','G',wait={'YS>IC:B01':30}); self.assertTrue(m.validate_schedule([p]))
    def test_turnback(self):
        a=self.plan('BD_TURN','DN','a'); b=self.plan('BD_TURN','UP','b',245)
        self.assertFalse(m.validate_schedule([a,b],[m.Turnaround('a','b')],require_turns=True))
        self.assertTrue(m.validate_schedule([a,self.plan('BD_TURN','UP','b',100)],[m.Turnaround('a','b')]))
        self.assertTrue(m.validate_schedule([a,self.plan('BD_TURN','UP','b',300,1)],[m.Turnaround('a','b')]))
        ext=m.Occupancy('WS-TB1',100,120,'other')
        self.assertTrue(m.validate_schedule([a,b],[m.Turnaround('a','b')],[ext]))
        self.assertTrue(m.validate_schedule([a],require_turns=True))
    def test_junction_conflict(self):
        a=m.Occupancy('J_WS:L>DN',0,20,'a','BD'); b=m.Occupancy('J_WS:UP>GJ',10,30,'b','GJ')
        self.assertTrue(m.validate_schedule([],external=[a,b]))
        a=m.Occupancy('J_WS:TB1_IN',0,20,'a','BD_TURN'); b=m.Occupancy('L_WS',10,30,'b','BD')
        self.assertTrue(m.validate_schedule([],external=[a,b]))
    def test_overrides(self):
        p=self.plan('ITX','DN','i',stops_override=('YS','OS','CR')); q=self.plan('ITX_WS_PASS','DN','q')
        self.assertAlmostEqual(m.plan_events(p)[-1][2],m.plan_events(q)[-1][2])
        self.assertTrue(all('YS-TERM' in r for r in m.candidate_routes('GJ_TERM','DN')))
    def test_json(self):
        path=Path(__file__).with_name('yongsan_cheongnyangni_network_v4_6.json'); d=json.loads(path.read_text())
        self.assertEqual(set(x['id'] for x in d['resources']),set(m.R)); self.assertEqual(d['next'],m.NEXT); self.assertEqual(d['headway_policy']['matrix_s'],m.HEADWAY_MATRIX); self.assertEqual(d['headway_policy']['default'],{'mode':'fixed','fixed_s':180})
        self.assertEqual({frozenset(c) for c in d['conflicts']},m.CONFLICTS)
        for k,ds in d['routes'].items():
            for direction,rs in ds.items(): self.assertEqual([r['resources'] for r in rs],m.candidate_routes(k,direction))
    def test_speed_inputs_unknown(self):
        self.assertEqual(len(m.SPEED_INPUTS),130)
        self.assertTrue(all(m.evidence_cap(row) is None for row in m.SPEED_INPUTS.values()))
    def test_curve_lookup_and_cant(self):
        self.assertEqual(m.curve_cap(400),75)
        self.assertEqual(m.curve_cap(400,True),45)
        self.assertEqual(m.curve_cap(699),80)
        self.assertEqual(m.curve_cap(700),100)
        self.assertAlmostEqual(m.evidence_cap({'radius_m':'400','cant_mm':'100','cant_deficiency_mm':'50'}),math.sqrt(400*150/11.8))
        self.assertEqual(m.evidence_cap({'official_limit_kmh':'65','osm_maxspeed_kmh':'90'}),65)
    def test_variable_caps_braking(self):
        ts,v=m.variable_block_profile([200,200,200],[90,35,90],0,0,3,3.5)
        self.assertLessEqual(max(v[1:3]),35)
        self.assertGreater(sum(ts),sum(m.block_profile([200]*3,0,0,90,3,3.5)))
        self.assertGreaterEqual(ts[1],200/(35/3.6)-1e-8)
        for i in range(3):
            self.assertLessEqual((v[i+1]/3.6)**2-(v[i]/3.6)**2,2*(3/3.6)*200+1e-8)
            self.assertLessEqual((v[i]/3.6)**2-(v[i+1]/3.6)**2,2*(3.5/3.6)*200+1e-8)
    def test_uniform_equivalence(self):
        a,v=m.variable_block_profile([200]*12,[90]*12,60,0,2,2.7)
        b=m.block_profile([200]*12,60,0,90,2,2.7)
        for x,y in zip(a,b): self.assertAlmostEqual(x,y,places=7)
    def test_route_specific_caps(self):
        for k,d,section,boundary,cap in [('ITX','DN','YS>IC',0,45),('ITX','UP','IC>YS',-1,45),('BD','DN','WS>CR',0,35),('BD','UP','CR>WS',-1,35)]:
            t=m.Train('_',k,d); r=m.candidate_routes(k,d,t)[0]; c=m.route_speed_caps(r,k,t)
            self.assertEqual(c[m.SECTION_LAYOUT[section][boundary]],cap)
            self.assertTrue(all(v<=m.SERVICES[k].vmax_kmh for v in c.values()))
        t=m.Train('_','GJ','DN'); a,b=m.candidate_routes('GJ','DN',t)
        self.assertEqual(m.route_speed_caps(a,'GJ',t)[m.SECTION_LAYOUT['IC>SB'][-1]],90)
        self.assertEqual(m.route_speed_caps(b,'GJ',t)[m.SECTION_LAYOUT['IC>SB'][-1]],40)
    def test_scenarios_and_json_caps(self):
        d=json.loads(Path(__file__).with_name('yongsan_cheongnyangni_network_v4_6.json').read_text())
        self.assertEqual(d['speed_policy']['default'],'reference')
        for k in m.SERVICES:
            for direction in ('DN','UP'):
                t=m.Train('_',k,direction); r=m.candidate_routes(k,direction,t)[0]
                from dataclasses import replace
                times=[sum(m.min_times(r,k,replace(t,speed_scenario=sc))) for sc in ('reference','sensitivity80','sensitivity70','sensitivity60')]
                self.assertTrue(all(x<=y+1e-7 for x,y in zip(times,times[1:])))
                self.assertEqual(d['routes'][k][direction][0]['block_speed_caps_kmh'],m.route_speed_caps(r,k,t))
    def test_motion_distance_continuity(self):
        from collections import defaultdict
        for k in m.SERVICES:
            for d in ('DN','UP'):
                t=m.Train('_',k,d)
                for r in m.candidate_routes(k,d,t):
                    ps=m.motion_profile(r,k,t); sums=defaultdict(float)
                    for x in ps:
                        sums[x['block']]+=x['end_m']-x['start_m']
                        self.assertGreater(x['time_s'],0)
                        self.assertLessEqual(max(x['entry_kmh'],x['exit_kmh']),x['cap_kmh']+1e-7)
                    for rid in r:
                        if m.R[rid].kind=='block': self.assertAlmostEqual(sums[rid],m.R[rid].length_km*1000)
                    for x,y in zip(ps,ps[1:]): self.assertAlmostEqual(x['exit_kmh'],y['entry_kmh'])
                    for dt,rid in zip(m.min_times(r,k,t),r):
                        if m.R[rid].kind in ('block','track'): self.assertGreater(dt,0)
    def test_route_marker_has_real_occupancy(self):
        p=self.plan('ITX','DN','i'); ev={x[0]:x[1:] for x in m.plan_events(p)}; occ={x.resource:x for x in m.occupancies(p)}
        rid='J_CR:DN>4'; bid=m.SECTION_LAYOUT['WS>CR'][-1]
        self.assertEqual(ev[rid][0],ev[rid][1])
        self.assertLessEqual(occ[rid].start,occ[bid].start)
        self.assertGreaterEqual(occ[rid].end,occ[bid].end)
        ext=m.Occupancy('J_CR:DN>3',occ[bid].start+1,occ[bid].start+2,'external')
        self.assertTrue(any(e.startswith('Conflict') for e in m.validate_schedule([p],external=[ext])))
    def test_retained_vs_reference(self):
        from dataclasses import replace
        for k in m.SERVICES:
            t=m.Train('_',k,'DN'); r=m.candidate_routes(k,'DN',t)[0]
            a=m.min_times(r,k,t); b=m.min_times(r,k,replace(t,junction_scenario='retained'))
            covered={z['resource'] for z in m.approach_zones(r,k,t) if z['kind']=='junction'}
            self.assertAlmostEqual(sum(b)-sum(a),sum(m.R[x].occupy_s for x in covered))
    def test_through_platform_finite_zone(self):
        p=self.plan('ITX','DN','i',stops_override=('YS','CR'))
        ps=m.motion_profile(p.route,p.train.service,p.train)
        bid=m.SECTION_LAYOUT['IC>SB'][0]
        xs=[x for x in ps if x['block']==bid]
        self.assertEqual([(x['start_m'],x['end_m'],x['cap_kmh']) for x in xs],[(0,100,60),(100,200,90)])
    def test_v42_exact_compatibility(self):
        import yongsan_cheongnyangni_model_v4_2 as old
        for k in m.SERVICES:
            for d in ('DN','UP'):
                t=m.Train('_',k,d,junction_scenario='v42',dwell_scenario='legacy'); q=old.Train('_',k,d)
                for r in m.candidate_routes(k,d,t): self.assertEqual(m.min_times(r,k,t),old.min_times(r,k,q))
    def test_turnback_without_blocks_preserved(self):
        p=self.plan('BD_TURN','DN','a'); self.assertEqual(m.approach_zones(p.route,p.train.service,p.train),[])
        self.assertEqual(m.min_times(p.route,p.train.service,p.train)[1],25)
    def test_dwell_nominal_legacy(self):
        for k,st,nom,old in [('GJ','WS',30,30),('ITX','WS',60,60),('KTX','CR',120,60),('BD','WS',30,30),('FRT','WS',0,0)]:
            self.assertEqual(m.scheduled_dwell_s(m.Train('_',k,'DN'),st),nom)
            self.assertEqual(m.scheduled_dwell_s(m.Train('_',k,'DN',dwell_scenario='legacy'),st),old)
    def test_dwell_peak_and_override(self):
        t=m.Train('_','GJ','DN',dwell_scenario='peak45',dwell_override_s={'OS':52})
        self.assertEqual(m.scheduled_dwell_s(t,'OS'),52)
        self.assertEqual(m.scheduled_dwell_s(t,'WS'),45)
        self.assertEqual(m.scheduled_dwell_s(t,'SB'),30)
        self.assertEqual(m.scheduled_dwell_s(m.Train('_','ITX','DN',dwell_scenario='peak60'),'WS'),60)
    def test_no_dwell_nonstop(self):
        self.assertEqual(m.scheduled_dwell_s(m.Train('_','ITX_WS_PASS','DN'),'WS'),0)
        p=self.plan('ITX_WS_PASS','DN','p',dwell_override_s={'WS':60})
        with self.assertRaises(ValueError): m.plan_events(p)
    def test_dwell_invalid(self):
        for value in [-1,float('nan'),float('inf')]:
            p=self.plan('ITX','DN','p',dwell_override_s={'WS':value})
            with self.assertRaises(ValueError): m.plan_events(p)
    def test_ktx_dwell_occupancy(self):
        from dataclasses import replace
        p=self.plan('KTX','DN','k'); q=m.Plan(replace(p.train,dwell_scenario='legacy'),p.route,0)
        a,b=m.plan_events(p),m.plan_events(q)
        self.assertEqual(a[:-1],b[:-1]); self.assertAlmostEqual(a[-1][2]-b[-1][2],60)
        self.assertAlmostEqual(m.occupancies(p)[-1].end-m.occupancies(q)[-1].end,60)
    def test_dwell_motion_unchanged(self):
        from dataclasses import replace
        t=m.Train('_','GJ','DN'); r=m.candidate_routes(t.service,t.direction,t)[0]
        q=replace(t,dwell_scenario='peak60')
        self.assertEqual(m.motion_profile(r,t.service,t),m.motion_profile(r,q.service,q))
        self.assertAlmostEqual(sum(m.min_times(r,t.service,q))-sum(m.min_times(r,t.service,t)),150)
    def test_v43_legacy_dwell_exact(self):
        import yongsan_cheongnyangni_model_v4_3 as old
        for k in m.SERVICES:
            for d in ('DN','UP'):
                t=m.Train('_',k,d,dwell_scenario='legacy'); q=old.Train('_',k,d)
                for r in m.candidate_routes(k,d,t): self.assertEqual(m.min_times(r,k,t),old.min_times(r,k,q))

    def test_allowance_formula(self):
        p=self.plan('GJ','DN','a'); r=p.route; t=p.train
        b=m.min_times(r,t.service,t); a=m.running_allowance_times(r,t.service,t,'distance4')
        self.assertAlmostEqual(sum(a),3.5*12.7+0.04*sum(x for k,x in zip(r,b) if m.R[k].kind=='block'))
        self.assertTrue(all(x==0 for k,x in zip(r,a) if m.R[k].kind!='block'))
    def test_allowance_percent_and_physical(self):
        from dataclasses import replace
        p=self.plan('ITX','DN','a'); t=p.train; q=replace(t,allowance_scenario='percent10')
        self.assertEqual(m.min_times(p.route,t.service,t),m.min_times(p.route,q.service,q))
        self.assertEqual(m.motion_profile(p.route,t.service,t),m.motion_profile(p.route,q.service,q))
        self.assertAlmostEqual(sum(m.running_allowance_times(p.route,t.service,t,'percent10')),2*sum(m.running_allowance_times(p.route,t.service,t,'percent5')))
    def test_allowance_plan_and_occupancy(self):
        from dataclasses import replace
        p=self.plan('ITX','DN','a'); q=m.Plan(replace(p.train,allowance_scenario='distance4'),p.route,0)
        e=m.plan_events(q); a=m.plan_events(p)
        self.assertAlmostEqual(e[-1][2]-a[-1][2],sum(m.running_allowance_times(q.route,q.train.service,q.train)))
        self.assertTrue(all(x[2]==y[1] for x,y in zip(e,e[1:])))
        self.assertAlmostEqual(m.occupancies(q)[-1].end-m.occupancies(p)[-1].end,e[-1][2]-a[-1][2])
        self.assertFalse(m.validate_schedule([q]))
    def test_allowance_no_blocks_invalid(self):
        p=self.plan('BD_TURN','DN','a',allowance_scenario='distance4')
        self.assertEqual(sum(m.running_allowance_times(p.route,p.train.service,p.train)),0)
        p=self.plan('GJ','DN','b',allowance_scenario='invalid')
        with self.assertRaises(ValueError): m.plan_events(p)
    def test_allowance_wait_separate(self):
        p=self.plan('GJ','DN','a',wait={'SB-DN-MAIN':90},allowance_scenario='distance4')
        self.assertAlmostEqual(m.plan_events(p)[-1][2],sum(m.nominal_times(p.route,p.train.service,p.train))+90)
    def test_allowance_json(self):
        d=json.loads(Path(__file__).with_name('yongsan_cheongnyangni_network_v4_6.json').read_text())
        r=d['routes']['ITX']['DN'][0]; self.assertAlmostEqual(r['nominal_total_s_by_scenario']['distance4'],r['total_s']+sum(r['allowance_s_by_scenario']['distance4']))
    def test_v44_default_reproduction(self):
        import yongsan_cheongnyangni_model_v4_4 as old
        for k in m.SERVICES:
            for d in ('DN','UP'):
                for r in m.candidate_routes(k,d):
                    self.assertEqual(m.nominal_times(r,k,m.Train('_',k,d)),old.min_times(r,k,old.Train('_',k,d)))

if __name__=='__main__': unittest.main(verbosity=2)
