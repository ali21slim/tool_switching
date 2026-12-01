"""No real benchmark solver runs: handcrafted traces and isolated fixtures only."""
from __future__ import annotations
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import pi_depth1_instance_calibration as cal
import run_pi_depth1_online_data_v1 as online


def row(n=4,t=10.,fallback=False):
    value=dict(prefix=[0,1],remaining=list(range(2,n)),remaining_n=n-2,U=3,
               incumbent_solution=list(range(n)),fallback=fallback,state_visit_id=1,
               initial_incumbent=3,cumulative_probe_seconds=t/2,online_wall_seconds=t,
               source='online_depth1_trajectory',incumbent_mode='evolving')
    if not fallback:
        value['Q1']=[dict(job=j,Q1=j+3) for j in range(2,n)]
    return value


class CalibrationTests(unittest.TestCase):
    def test_catalog_only_selection(self):
        catalog=[]
        for family in ('Yanasse','Crama','Catanzaro','Mecler'):
            for n in ([20] if family=='Mecler' else [10,15,20]):
                for i in range(10):
                    ident=f'{family}_{n}_{i:02}'
                    catalog.append(dict(instance_id=ident,family=family,n_jobs=str(n),n_tools='20',capacity='4',canonical_sha256=ident))
        selected,metadata=cal.select_parents(catalog)
        self.assertEqual(selected,cal.select_parents(list(reversed(catalog)))[0])
        self.assertEqual(len(selected),24)
        self.assertEqual(set(metadata['family_counts'].values()),{6})
        self.assertEqual(metadata['band_counts'],dict(small=6,medium=6,large=12))
        self.assertIn('Mecler/small',metadata['missing_cells'])
        self.assertEqual(len({p['canonical_sha256'] for p in selected}),24)
        few,shortfall=cal.select_parents(catalog[:2])
        self.assertEqual(len(few),2);self.assertEqual(shortfall['selected'],2)

    def test_cutoffs_and_censoring(self):
        runs=[dict(parent_id='A',family='Yanasse',band='small',attempted=True,complete=True,
                   right_censored=False,online_seconds=45.,baseline_seconds=5.),
              dict(parent_id='B',family='Crama',band='medium',attempted=True,complete=False,
                   right_censored=True,online_seconds=900.,baseline_seconds=10.),
              dict(parent_id='C',family='Catanzaro',band='large',attempted=False,complete=False,
                   right_censored=False,online_seconds=0.,baseline_seconds=0.)]
        labels=[dict(parent_id=p,family=f,online_wall_seconds=t,remaining_n=r)
                for p,f,t,r in [('A','Yanasse',10,8),('A','Yanasse',35,2),('B','Crama',20,12),
                                 ('B','Crama',100,7),('B','Crama',800,2)]]
        result=cal.cutoff_analysis(runs,labels)
        overall={r['cutoff_seconds']:r for r in result['aggregate'] if r['scope']=='overall'}
        self.assertEqual(overall[30]['retained_labels'],2)
        self.assertEqual(overall[30]['retained_percent'],40.)
        self.assertEqual(overall[30]['online_wall_seconds_used'],60.)
        self.assertEqual(overall[30]['labels_per_hour'],120.)
        self.assertEqual(overall[60]['completed_parents'],1)
        self.assertEqual(overall[60]['unfinished_parents'],1)
        self.assertEqual(overall[900]['right_censored_observed'],1)
        self.assertEqual(overall[900]['online_wall_seconds_used'],945.)
        self.assertEqual(overall[30]['labels_by_r'],{8:1,12:1})
        self.assertEqual(result['decision_aids'],dict(smallest_90_percent_cutoff=900,throughput_maximizing_cutoff=30))
        self.assertEqual(len(result['per_parent']),21)
        empty=cal.cutoff_analysis(runs,[])
        self.assertIsNone(empty['decision_aids']['smallest_90_percent_cutoff'])
        self.assertIsNone(empty['decision_aids']['throughput_maximizing_cutoff'])

    def test_timeline_and_complete_vectors(self):
        cal.validate_timing([row(t=1),row(t=2,fallback=True)])
        with self.assertRaises(ValueError):cal.validate_timing([row(t=2),row(t=1)])
        broken=row();broken['Q1'].pop()
        with self.assertRaises(ValueError):cal.validate_timing([broken])
        broken=row(fallback=True);broken['Q1']=[]
        with self.assertRaises(ValueError):cal.validate_timing([broken])
        broken=row();broken['online_wall_seconds']=float('nan')
        with self.assertRaises(ValueError):cal.validate_timing([broken])

    def test_conservative_policy_and_usable_sample(self):
        runs=[dict(parent_id=str(i),family='Yanasse',band='small',attempted=True,complete=True,
                   right_censored=False,online_seconds=150.,baseline_seconds=2.) for i in range(24)]
        labels=[dict(parent_id=str(i),family='Yanasse',online_wall_seconds=t,remaining_n=r)
                for i in range(24) for t,r in [(10,8),(100,2)]]
        analysis=cal.cutoff_analysis(runs,labels)
        self.assertEqual(cal.RECOMMENDATION_POLICY,'conservative')
        self.assertEqual(cal.recommend(analysis,runs,labels,'measurements_only')['status'],'INCONCLUSIVE')
        recommendation=cal.recommend(analysis,runs,labels,'conservative')
        self.assertEqual(recommendation['cap_seconds'],120)
        self.assertEqual(recommendation['retained_percent'],100.)
        self.assertEqual(recommendation['labels_by_r'],{2:24,8:24})
        self.assertEqual(cal.recommend(analysis,runs[:-1],labels,'conservative')['status'],'INCONCLUSIVE')

    def test_recommendation_maximizes_efficiency_among_feasible_cutoffs(self):
        runs=[dict(parent_id=str(i),family='Yanasse',band='small',attempted=True,complete=True,
                   right_censored=False,online_seconds=31.,baseline_seconds=2.) for i in range(24)]
        labels=[dict(parent_id=str(i),family='Yanasse',online_wall_seconds=t,remaining_n=2 if j%2 else 8)
                for i in range(24) for j,t in enumerate([10.]*9+[31.])]
        analysis=cal.cutoff_analysis(runs,labels)
        recommendation=cal.recommend(analysis,runs,labels)
        candidates={r['cutoff_seconds']:r for r in recommendation['candidate_evaluations']}
        self.assertEqual(analysis['decision_aids']['smallest_90_percent_cutoff'],30)
        self.assertTrue(candidates[30]['eligible'])
        self.assertTrue(candidates[60]['eligible'])
        self.assertGreater(candidates[60]['labels_per_hour'],candidates[30]['labels_per_hour'])
        self.assertEqual(recommendation['cap_seconds'],60)
        self.assertEqual(recommendation['online_wall_seconds_used'],24*31.)
        self.assertAlmostEqual(recommendation['labels_per_hour'],240*3600/(24*31.))

    def test_group_retention_counts_parents_and_requires_three_observations(self):
        for dimension in ('family','band'):
            for sparse in (False,True):
                with self.subTest(dimension=dimension,sparse=sparse):
                    small_count=2 if sparse else 3
                    runs=[];labels=[]
                    for i in range(24):
                        late=i<small_count
                        family='Crama' if dimension=='family' and late else 'Yanasse'
                        size='large' if dimension=='band' and late else 'small'
                        runs.append(dict(parent_id=str(i),family=family,band=size,attempted=True,complete=False,
                                         right_censored=True,status='TIME_LIMIT',online_seconds=900.,baseline_seconds=0.))
                        for _ in range(1 if late else 20):
                            labels.append(dict(parent_id=str(i),family=family,online_wall_seconds=800. if late else 10.,remaining_n=2))
                    analysis=cal.cutoff_analysis(runs,labels)
                    rec=cal.recommend(analysis,runs,labels)
                    name='Crama' if dimension=='family' else 'large'
                    group=next(g for g in rec['group_retention'] if g['dimension']==dimension and g['name']==name and g['cutoff_seconds']==30)
                    self.assertEqual(group['observations'],small_count)
                    self.assertEqual(group['retained_percent'],0.)
                    if sparse:
                        self.assertEqual(group['status'],'INSUFFICIENTLY_SAMPLED')
                        self.assertFalse(group['retention_required'])
                        self.assertEqual(rec['cap_seconds'],30)
                        self.assertTrue(rec['insufficiently_sampled_groups'])
                    else:
                        self.assertEqual(group['status'],'MEANINGFUL')
                        self.assertTrue(group['retention_required'])
                        self.assertEqual(rec['cap_seconds'],900)

    def test_remaining_job_coverage_cannot_be_sacrificed(self):
        runs=[dict(parent_id=str(i),family='Yanasse',band='small',attempted=True,complete=False,
                   right_censored=True,online_seconds=900.,baseline_seconds=0.) for i in range(24)]
        labels=[dict(parent_id=str(i),family='Yanasse',online_wall_seconds=t,remaining_n=r)
                for i in range(24) for t,r in [(10.,8)]*9+[(800.,2)]]
        rec=cal.recommend(cal.cutoff_analysis(runs,labels),runs,labels)
        first=rec['candidate_evaluations'][0]
        self.assertTrue(first['group_retention_passes'])
        self.assertFalse(first['coverage_preserved'])
        self.assertEqual(first['missing_remaining_job_counts'],[2])
        self.assertEqual(rec['cap_seconds'],900)
        self.assertEqual(rec['observed_remaining_job_counts'],[2,8])

    def test_at_least_24_usable_records_and_inconclusive_measurements(self):
        runs=[dict(parent_id=str(i),family='Yanasse',band='small',attempted=True,complete=True,
                   right_censored=False,online_seconds=20.,baseline_seconds=0.) for i in range(25)]
        labels=[dict(parent_id=str(i),family='Yanasse',online_wall_seconds=10.,remaining_n=2) for i in range(25)]
        runs[-1]['online_duration_is_lower_bound']=True
        rec=cal.recommend(cal.cutoff_analysis(runs,labels),runs,labels)
        self.assertEqual(rec['usable_timing_records'],24)
        self.assertEqual(rec['status'],'MEASURED_RECOMMENDATION')
        self.assertEqual(rec['excluded_parent_ids'],['24'])
        fewer=runs[1:]+[runs[1]]  # duplicate IDs cannot replace a missing observation
        rec=cal.recommend(cal.cutoff_analysis(fewer,labels),fewer,labels)
        self.assertEqual(rec['usable_timing_records'],23)
        self.assertEqual(rec['status'],'INCONCLUSIVE')
        self.assertEqual(len(rec['candidate_evaluations']),7)
        for candidate in rec['candidate_evaluations']:
            self.assertIsNotNone(candidate['retained_percent'])
            self.assertGreater(candidate['online_wall_seconds_used'],0)
            self.assertGreater(candidate['labels_per_hour'],0)
            self.assertFalse(candidate['eligible'])

    def test_cli_dispatch_without_execution(self):
        with mock.patch.object(cal,'calibrate') as run:
            online.main(['calibrate','--instances','24','--budget-hours','4'])
            run.assert_called_once_with(instances=24,budget_hours=4.,small_cap=30.,large_cap=180.)
        with mock.patch.object(cal,'calibrate') as run:
            with self.assertRaises(ValueError):online.main(['calibrate','--instances','1'])
            run.assert_not_called()

    def test_interrupted_transaction_never_launches(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            out=Path(folder)
            cal.a1.save(out/'request.json',dict(memory_limit_bytes=1024))
            cal.a1.save(out/'heartbeat.json',dict(elapsed=2.,peak=1))
            with mock.patch.object(cal.a2.subprocess,'Popen',side_effect=AssertionError('No rerun allowed')):
                result=cal.a2.invoke(out,[sys.executable],10,memory=1024)
                again=cal.a2.invoke(out,[sys.executable],10,memory=1024)
            self.assertEqual(result,again)
            self.assertEqual(result['output']['status'],'INTERRUPTED')
            self.assertTrue(result['elapsed_is_lower_bound'])

    def test_fixture_orchestration_and_resume(self):
        # Inject all solver calls and all selected records. No benchmark is loaded.
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            out=Path(folder)/'calibration';fixture=Path(folder)/'fixture.ssp'
            fixture.write_text('SSP1\n4 4 2\n1 1 0 0\n0 1 1 0\n0 0 1 1\n1 0 0 1\n')
            selected=[dict(instance_id=f'fixture{i}',family=['Yanasse','Crama','Catanzaro'][i%3],
                           n_jobs='4',n_tools='4',capacity='2',normalized_path=cal.a1.rel(fixture)) for i in range(24)]
            def parent(meta):
                return dict(parent_id=meta['instance_id'],family=meta['family'],n=4,m=4,c=2,
                            requirements=[[1,1,0,0],[0,1,1,0],[0,0,1,1],[1,0,0,1]],
                            path=cal.a1.rel(fixture),parent_sha=cal.a1.sha(fixture))
            calls=[]
            def invoke(directory,command,cap,request=None,budget=None,**kwargs):
                directory=Path(directory)
                if (directory/'result.json').exists():return cal.a1.read(directory/'result.json')
                calls.append(directory);directory.mkdir(parents=True,exist_ok=True)
                cal.a1.save(directory/'request.json',dict(stdin=request,seconds=cap))
                native=dict(status='COMPLETE',complete=True,objective=2,initial_incumbent=3,
                            online_wall_seconds=20.,actual_dfs_nodes=5,decision_count=2,
                            fallback_count=1,probe_seconds=10.,probe_nodes=20,main_dfs_seconds=10.)
                if directory.name=='online':
                    events=[row(t=10),row(t=15,fallback=True)]
                    # Distinct incumbent contexts must remain distinct labels.
                    for event in events:event['U']+=int(directory.parent.name.replace('fixture',''))
                    cal.a1.jsonl(directory/'decisions.jsonl',events)
                else:
                    native=dict(status='COMPLETE',objective=2,tree_nodes=5)
                result=dict(output=native,external_wall_seconds=20. if directory.name=='online' else 2.)
                cal.a1.save(directory/'result.json',result)
                if budget:budget.tick()
                return result
            with mock.patch.object(cal,'select_parents',return_value=(selected,dict(selected=24))), \
                 mock.patch.object(online,'parent',side_effect=parent), \
                 mock.patch.object(online,'build'),mock.patch.object(cal.a2,'invoke',side_effect=invoke):
                cal.calibrate(out=out)
                self.assertEqual(len(calls),48)
                before={str(p):cal.a1.sha(p) for p in (out/'raw').rglob('*') if p.is_file()}
                first=(out/'timestamped_label_counts.jsonl').read_bytes()
                cal.calibrate(out=out)
                self.assertEqual(len(calls),48)
            self.assertEqual(before,{str(p):cal.a1.sha(p) for p in (out/'raw').rglob('*') if p.is_file()})
            self.assertEqual(first,(out/'timestamped_label_counts.jsonl').read_bytes())
            self.assertEqual(len(cal.a1.lines(out/'completed_labels.jsonl')),24)
            self.assertEqual(len(cal.a1.lines(out/'censored.jsonl')),24)
            report=(out/'REPORT.md').read_text()
            self.assertIn('practical screening criteria, not statistical guarantees',report)
            recommendation=cal.a1.read(out/'cutoff_analysis.json')['recommendation']
            self.assertEqual(recommendation['status'],'MEASURED_RECOMMENDATION')
            self.assertEqual(recommendation['cap_seconds'],30)
            self.assertTrue((out/'cutoff_comparison.csv').exists())
            self.assertTrue((out/'recommendation_candidates.csv').exists())
            self.assertTrue((out/'group_retention.csv').exists())

    def test_budget_stop_load_failure_and_prefix_resume(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            out=Path(folder)/'calibration';fixture=Path(folder)/'synthetic.ssp';fixture.write_text('fixture')
            selected=[dict(instance_id=name,family='Yanasse',n_jobs=str(n),n_tools='4',capacity='2')
                      for name,n in [('unloadable_large',20),('interrupted_small',4),('unattempted',4)]]
            def parent(meta):
                if meta['instance_id']=='unloadable_large':raise OSError('fixture loading failure')
                return dict(parent_id=meta['instance_id'],family='Yanasse',n=4,m=4,c=2,
                            requirements=[[1,1,0,0]]*4,path=cal.a1.rel(fixture),parent_sha=cal.a1.sha(fixture))
            stopped=[False];calls=[]
            def invoke(directory,command,cap,request=None,budget=None,**kwargs):
                directory=Path(directory)
                if (directory/'result.json').exists():return cal.a1.read(directory/'result.json')
                calls.append(directory.name);directory.mkdir(parents=True,exist_ok=True)
                cal.a1.save(directory/'request.json',dict(stdin=request,seconds=cap))
                if directory.name=='online':
                    cal.a1.jsonl(directory/'decisions.jsonl',[row(t=10),row(t=15,fallback=True)])
                    result=dict(output=dict(status='TIME_LIMIT',complete=False),external_wall_seconds=20.)
                    stopped[0]=True
                else:
                    result=dict(output=dict(status='COMPLETE',objective=2),external_wall_seconds=2.)
                cal.a1.save(directory/'result.json',result);return result
            with mock.patch.object(cal,'select_parents',return_value=(selected,dict(selected=3))), \
                 mock.patch.object(online,'parent',side_effect=parent),mock.patch.object(online,'build'), \
                 mock.patch.object(cal.a2,'invoke',side_effect=invoke), \
                 mock.patch.object(cal.ObservedBudget,'remaining',side_effect=lambda:0. if stopped[0] else 1000.):
                cal.calibrate(out=out)
                first=(out/'completed_labels.jsonl').read_bytes()
                cal.calibrate(out=out)
                self.assertEqual(first,(out/'completed_labels.jsonl').read_bytes())
            self.assertEqual(calls,['baseline','online'])
            summaries=cal.a1.lines(out/'per_parent_results.jsonl')
            self.assertEqual(summaries[0]['status'],'LOAD_ERROR')
            self.assertTrue(summaries[1]['right_censored'])
            self.assertFalse(summaries[1]['complete'])
            self.assertEqual(summaries[1]['complete_labels'],1)
            self.assertFalse(summaries[2]['attempted'])
            self.assertEqual(cal.a1.read(out/'manifest.json')['stop_reason'],'TOTAL_BUDGET')


class NativeTimingSmokeTests(unittest.TestCase):
    def test_synthetic_logging_repeatability_and_whole_vector_timeout(self):
        binary=cal.BUILD/'ssp_pi_depth1_online.exe'
        if not binary.exists():self.skipTest('Build calibration targets before native smoke test')
        cal.a1.tools_env()
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            directory=Path(folder);instance=directory/'synthetic.ssp'
            tools=[{0,1,2},{3,4,5},{0,1,6},{2,3,4},{0,5,6},{1,2,3}]
            instance.write_text('SSP1\n6 7 3\n'+''.join(' '.join(str(int(t in job)) for t in range(7))+'\n' for job in tools))
            vectors=[];objectives=[]
            for i,cap in enumerate([30.,30.,0.]):
                trace=directory/f'trace{i}.jsonl'
                request=dict(instance=str(instance),trace=str(trace),seconds=5,small_cap=cap,
                             memo_limit=1000000,timing_metadata=True,timing_start_path=str(directory/f'start{i}.json'))
                result=subprocess.run([str(binary)],input=json.dumps(request),text=True,capture_output=True,timeout=10)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                rows=online.trace_rows(trace);self.assertTrue(rows);cal.validate_timing(rows)
                output=json.loads(result.stdout)
                objectives.append(output['objective'])
                self.assertGreaterEqual(output['online_wall_seconds'],rows[-1]['online_wall_seconds'])
                if cap:
                    vectors.append([(r['prefix'],r['U'],r['Q1']) for r in rows])
                else:
                    self.assertTrue(all(r['fallback'] and 'Q1' not in r for r in rows))
                    self.assertEqual(output['fallback_count'],len(rows))
            self.assertEqual(vectors[0],vectors[1])
            self.assertEqual(len(set(objectives)),1)


if __name__=='__main__':unittest.main()
