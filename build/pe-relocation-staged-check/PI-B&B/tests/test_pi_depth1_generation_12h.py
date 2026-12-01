"""Campaign tests: mocked clocks/processes and tiny synthetic loader fixtures only."""
from __future__ import annotations
import contextlib
import copy
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import pi_depth1_generation_12h as gen
import run_pi_depth1_online_data_v1 as online


class Clock:
    def __init__(self):self.value=100.
    def monotonic(self):return self.value
    def epoch(self):return 1900000000.+self.value
    def advance(self,seconds):self.value+=seconds


def parent(n=10,family='Yanasse',ident='fixture',variant=0):
    p=dict(parent_id=ident,family=family,n=n,m=5,c=2,
           requirements=[[int(t in {(j+variant)%5,(j+variant+1)%5}) for t in range(5)] for j in range(n)],
           parent_sha='fixture',path='fixture.ssp',normalized_path='fixture.ssp',pool=gen.pool_for(n))
    p['canonical_parent_id']=gen.canonical(p)
    return p


def decision(p,ordinal=1,t=1.,censored=False,terminal=False):
    prefix=list(range(p['n']-2));remaining=list(range(p['n']-2,p['n']))
    row=dict(prefix=prefix,remaining=remaining,remaining_n=2,depth=len(prefix)-2,U=10,
             incumbent_solution=list(range(p['n'])),status='CENSORED' if censored else 'COMPLETE',
             fallback=censored and not terminal,PI_job=remaining[0],selected_job=remaining[0],
             decision_ordinal=ordinal,state_visit_id=ordinal,online_wall_seconds=t,probe_seconds=.1,
             initial_incumbent=10,mixed_trajectory_before_decision=False,mixed_trajectory=censored and not terminal,
             features=[],source='online_depth1_trajectory',incumbent_mode='evolving',
             failure_reason='TIME_LIMIT' if censored else '')
    if not censored:
        row.update(Q1=[dict(job=remaining[0],Q1=5),dict(job=remaining[1],Q1=8)],
                   Q1_min=5,minimizing_jobs=[remaining[0]],tie_count=1)
    if terminal:row['trajectory_ended']=True
    return row


class SelectionAndBudgetTests(unittest.TestCase):
    def test_size_caps_and_all_vector_deadlines(self):
        self.assertIsNone(gen.pool_for(7));self.assertEqual(gen.pool_for(10),'SMALL')
        self.assertEqual(gen.pool_for(11),'MEDIUM');self.assertIsNone(gen.pool_for(16))
        self.assertEqual(gen.launch_cap('SMALL',10000,{},False),60.)
        self.assertEqual(gen.launch_cap('MEDIUM',10000,{},False),900.)
        for r in range(2,30):
            self.assertEqual(gen.vector_cap(r),30 if r<=8 else 60 if r==9 else 120 if r<=11 else 180)
        self.assertEqual(gen.launch_cap('MEDIUM',80,{},False),20.)
        self.assertEqual(gen.launch_cap('SMALL',60,{},False),0.)
        self.assertEqual(gen.launch_cap('MEDIUM',10000,{'MEDIUM':30235},True),5.)
        self.assertEqual(gen.launch_cap('MEDIUM',10000,{'MEDIUM':30235},False),900.)

    def test_family_pool_order_and_no_legacy_parent_quota(self):
        parents=[parent(n,f,f'{f}_{n}_{i:02}',i) for n in (10,11) for f in gen.FAMILIES for i in range(20)]
        # Make all test identities distinct while retaining deterministic metadata order.
        for p in parents:p['canonical_parent_id']=p['parent_id']
        attempts=[];spent=dict(SMALL=0.,MEDIUM=0.)
        first,both=gen.choose_parent(parents,attempts,spent)
        self.assertEqual((first['pool'],first['family'],first['parent_id']),('MEDIUM','Yanasse','Yanasse_11_00'))
        self.assertTrue(both);attempts.append(first);spent['MEDIUM']=900.
        second,_=gen.choose_parent(parents,attempts,spent)
        self.assertEqual((second['pool'],second['family']),('SMALL','Yanasse'))
        attempts.append(second);spent['SMALL']=5000.;spent['MEDIUM']=0.
        third,_=gen.choose_parent(parents,attempts,spent)
        self.assertEqual((third['pool'],third['family']),('MEDIUM','Crama'))
        while True:
            p,_=gen.choose_parent(parents,attempts,spent)
            if p is None:break
            attempts.append(p);spent[p['pool']]+=gen.PARENT_CAPS[p['pool']]
        self.assertEqual(len(attempts),120)
        self.assertEqual(len({p['canonical_parent_id'] for p in attempts}),120)
        self.assertIsNone(gen.choose_parent(parents,attempts,spent)[0])

    def test_complete_catalog_dedup_and_historical_exclusion(self):
        catalog=[];records={}
        for i in range(35):
            n=10 if i%2 else 11;p=parent(n,ident=f'fixture{i:02}',variant=i)
            # Distinct tool matrices, while allowing the intended explicit duplicate.
            p['requirements'][0]=[int(t in {i%5,(i//5)%5}) for t in range(5)]
            records[p['parent_id']]=p
            catalog.append(dict(instance_id=p['parent_id'],family='Yanasse',n_jobs=str(n),n_tools='5',capacity='2',normalized_path=p['parent_id'],canonical_sha256='untrusted-catalog-name'))
        alias=dict(catalog[0],instance_id='alias');records['alias']=dict(records[catalog[0]['instance_id']],parent_id='alias')
        catalog.append(alias)
        excluded={gen.canonical(records['fixture01'])}
        with mock.patch.object(online,'parent',side_effect=lambda m:dict(records[m['instance_id']])) as load:
            selected,audit=gen.prepare_pool(catalog,excluded)
        self.assertEqual(load.call_count,len(catalog))
        self.assertGreater(len(selected),24)
        self.assertEqual(len({p['canonical_parent_id'] for p in selected}),len(selected))
        self.assertFalse(excluded & {p['canonical_parent_id'] for p in selected})
        self.assertGreaterEqual(audit['counts']['duplicate_normalized_parents'],1)
        self.assertTrue(any(p['parent_id']=='fixture02' for p in selected))

    def test_budget_allocation_resume_and_unclean_recovery(self):
        clock=Clock()
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder, \
             mock.patch.object(gen.time,'monotonic',clock.monotonic),mock.patch.object(gen.time,'time',clock.epoch):
            out=Path(folder);budget=gen.CampaignBudget(out)
            self.assertEqual(budget.data['limit_seconds'],43200.)
            self.assertEqual(budget.data['allocated_pool_seconds'],{'SMALL':12960.,'MEDIUM':30240.})
            budget.set_pool('MEDIUM');clock.advance(100);budget.tick()
            self.assertEqual(budget.data['pool_seconds']['MEDIUM'],100.)
            budget.finish('INTERRUPTED');clock.advance(50000)
            resumed=gen.CampaignBudget(out)
            self.assertEqual(resumed.data['charged_seconds'],100.)
            self.assertEqual(resumed.remaining(),43100.)
            resumed.set_pool('SMALL');resumed.data['operation']=dict(cap=20.,elapsed=5.);resumed.tick()
            clock.advance(50000)
            recovered=gen.CampaignBudget(out)
            self.assertEqual(recovered.data['charged_seconds'],117.)
            self.assertEqual(recovered.data['pool_seconds']['SMALL'],17.)
            self.assertEqual(recovered.data['pool_seconds']['MEDIUM'],100.)

    def test_historical_index_uses_attempts_and_online_records_only(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            pilot=Path(folder)/'pilot';cal=Path(folder)/'cal';p=parent(10)
            for out in (pilot,cal):
                gen.a1.jsonl(out/'parents.jsonl',[p])
                gen.a1.jsonl(out/'completed_labels.jsonl',[dict(source='online_depth1_trajectory',incumbent_mode='evolving',Q1=[],fallback=False,state_sha256='same')])
            gen.a1.save(pilot/'raw/fixture/online/request.json',{})
            excluded,index=gen.historical_index([pilot,cal])
            self.assertEqual(excluded,{gen.canonical(p)})
            self.assertEqual(index['unique_complete_states'],1)
            self.assertEqual([s['complete_labels'] for s in index['sources']],[1,1])
            self.assertEqual(index['sources'][1]['attempted_distinct_parents'],0)
            self.assertEqual(index['fixed_optimum_labels_included'],0)


class StreamingTests(unittest.TestCase):
    def test_append_only_dedup_and_transaction_recovery(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            out=Path(folder);p=parent();store=gen.LabelStore(out)
            first=decision(p);store.append(p,[first],[])
            prefix=(out/'completed_labels.jsonl').read_bytes()
            duplicate=dict(first,decision_ordinal=2)
            different=dict(first,decision_ordinal=3,U=9)
            other_solution=dict(first,decision_ordinal=4,incumbent_solution=list(reversed(first['incumbent_solution'])))
            store.append(p,[duplicate,different,other_solution],[])
            self.assertTrue((out/'completed_labels.jsonl').read_bytes().startswith(prefix))
            self.assertEqual(len(gen.committed_rows(out,'completed_labels.jsonl')),3)
            committed=(out/'completed_labels.jsonl').read_bytes()
            with (out/'completed_labels.jsonl').open('ab') as f:f.write(b'{"uncommitted":')
            recovered=gen.LabelStore(out)
            self.assertEqual((out/'completed_labels.jsonl').read_bytes(),committed)
            recovered.append(p,[first,different,other_solution],[])
            self.assertEqual((out/'completed_labels.jsonl').read_bytes(),committed)

    def test_partial_trajectory_censor_and_external_inflight_attempt(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            out=Path(folder);p=parent();store=gen.LabelStore(out)
            collector=gen.TraceCollector(out,p,store,[])
            gen.a1.jsonl(collector.directory/'decisions.jsonl',[decision(p),decision(p,2,t=2,censored=True)])
            gen.a1.jsonl(collector.directory/'decision_starts.jsonl',[decision(p,3,t=3)])
            # A start log never contains a completed Q1 vector in native output.
            starts=gen.a1.lines(collector.directory/'decision_starts.jsonl')
            for row in starts:row.pop('Q1',None)
            gen.a1.jsonl(collector.directory/'decision_starts.jsonl',starts)
            raw=dict(output=dict(status='TIME_LIMIT'),external_wall_seconds=4.)
            collector.finish(raw)
            self.assertEqual(len(gen.committed_rows(out,'completed_labels.jsonl')),1)
            cuts=gen.committed_rows(out,'censored.jsonl')
            self.assertEqual(len(cuts),2)
            self.assertTrue(cuts[0]['fallback']);self.assertFalse(cuts[1]['fallback'])
            self.assertTrue(cuts[1]['trajectory_ended'])
            self.assertTrue(all('Q1' not in r for r in cuts))
            before=(out/'completed_labels.jsonl').read_bytes()
            collector.finish(raw)
            self.assertEqual((out/'completed_labels.jsonl').read_bytes(),before)
            self.assertEqual(len(gen.committed_rows(out,'censored.jsonl')),2)


class ControllerTests(unittest.TestCase):
    @contextlib.contextmanager
    def campaign(self,numbers=(10,11,8)):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            root=Path(folder);out=root/'output';build=root/'binary';clock=Clock();catalog=[]
            for i,n in enumerate(numbers):
                p=parent(n,gen.FAMILIES[i%3],f'fixture{i}',i)
                instance=root/(p['parent_id']+'.ssp')
                instance.write_text(f"SSP1\n{n} 5 2\n"+''.join(' '.join(map(str,row))+'\n' for row in p['requirements']))
                catalog.append(dict(instance_id=p['parent_id'],family=p['family'],n_jobs=n,n_tools=5,capacity=2,normalized_path=str(instance)))
            (root/'data').mkdir()
            with (root/'data/catalog.csv').open('w',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=list(catalog[0]));writer.writeheader();writer.writerows(catalog)
            build.mkdir();(build/'ssp_pi_depth1_online.exe').write_bytes(b'fixture binary, never executed')
            calls=[];mode={'partial':False,'root':False,'interrupt':False}
            def invoke(directory,command,cap,request=None,budget=None,**kwargs):
                directory=Path(directory)
                if (directory/'result.json').exists():return gen.a1.read(directory/'result.json')
                if request is None:raise AssertionError('Unexpected solver recovery/relaunch')
                self.assertEqual(request['memo_limit'],10000000)
                self.assertTrue(request['campaign_deadlines'])
                self.assertNotIn('U',request);self.assertNotIn('prefix',request)
                calls.append(request);directory.mkdir(parents=True,exist_ok=True)
                p=next(p for p in gen.a1.lines(out/'catalog_pool.jsonl') if str(gen.ROOT/p['path'])==request['instance'])
                gen.a1.save(directory/'request.json',dict(stdin=request,seconds=cap))
                rows=[] if mode['root'] else [decision(p,t=min(.1,cap/2))]
                if rows:gen.a1.jsonl(directory/'decisions.jsonl',rows)
                cost=cap if mode['partial'] else .25
                clock.advance(cost)
                status='INTERRUPTED' if mode['interrupt'] else 'TIME_LIMIT' if mode['partial'] else 'COMPLETE'
                native=dict(status=status,complete=status=='COMPLETE',objective=5,initial_incumbent=10,
                            incumbent_changes=1,actual_dfs_nodes=0 if mode['root'] else 41,probe_nodes=500,
                            decision_count=len(rows),fallback_count=0)
                raw=dict(output=native,external_wall_seconds=cost)
                gen.a1.save(directory/'result.json',raw)
                if budget:budget.tick()
                return raw
            with mock.patch.object(gen,'ROOT',root),mock.patch.object(gen,'BUILD',build), \
                 mock.patch.object(gen,'source_identifiers',return_value={'fixture':'stable'}), \
                 mock.patch.object(gen,'historical_index',return_value=(set(),dict(sources=[],unique_complete_states=0))), \
                 mock.patch.object(online,'build'),mock.patch.object(gen.a2,'invoke',side_effect=invoke), \
                 mock.patch.object(gen.time,'monotonic',clock.monotonic),mock.patch.object(gen.time,'time',clock.epoch):
                # The real feature schema is read-only; fixture root needs a copy.
                header=root/'src/paper_ssp/mlp.hpp';header.parent.mkdir(parents=True)
                header.write_text((ROOT/'src/paper_ssp/mlp.hpp').read_text())
                yield out,clock,calls,mode

    def test_generate_source_exhaustion_and_read_only_report_status(self):
        with self.campaign() as (out,clock,calls,mode):
            gen.generate(out=out)
            self.assertEqual(len(calls),3)
            self.assertEqual(gen.a1.read(out/'budget.json')['stop_reason'],'SOURCE_EXHAUSTED')
            before={str(p):p.read_bytes() for p in (out/'per_parent').glob('*.json')}
            committed=(out/'completed_labels.jsonl').read_bytes();manifest=(out/'manifest.json').read_bytes()
            clock.advance(50000);gen.generate(out=out)
            self.assertEqual(len(calls),3)
            self.assertEqual(committed,(out/'completed_labels.jsonl').read_bytes())
            self.assertEqual(manifest,(out/'manifest.json').read_bytes())
            self.assertEqual(before,{str(p):p.read_bytes() for p in (out/'per_parent').glob('*.json')})
            budget=(out/'budget.json').read_bytes()
            with mock.patch.object(gen.a2,'invoke',side_effect=AssertionError('No solver from report/status')), \
                 mock.patch.object(online,'build',side_effect=AssertionError('No build from report/status')):
                data=gen.report_saved(out)
                with contextlib.redirect_stdout(io.StringIO()):gen.status_saved(out)
            self.assertEqual(budget,(out/'budget.json').read_bytes())
            self.assertEqual(data['complete_unique_labels'],3)
            self.assertEqual(data['distinct_parents'],3)
            self.assertTrue((out/'REPORT.md').exists())

    def test_partial_parent_budget_stop_and_original_remaining_budget(self):
        with self.campaign((11,)) as (out,clock,calls,mode):
            out.mkdir()
            seed=gen.CampaignBudget(out);seed.data['charged_seconds']=gen.TOTAL-gen.RESERVE-10
            seed.finish('PREPARED_FIXTURE');mode['partial']=True
            gen.generate(out=out)
            self.assertEqual(len(calls),1)
            self.assertAlmostEqual(calls[0]['seconds'],9.5)
            self.assertEqual(len(gen.committed_rows(out,'completed_labels.jsonl')),1)
            summary=gen.a1.lines(out/'parents.jsonl')[0]
            self.assertEqual(summary['status'],'TIME_LIMIT')
            self.assertIsNone(summary['objective']);self.assertIsNone(summary['actual_dfs_nodes'])
            used=gen.a1.read(out/'budget.json')['charged_seconds'];self.assertAlmostEqual(used,gen.TOTAL-gen.RESERVE)
            clock.advance(60000);gen.generate(out=out)
            self.assertEqual(len(calls),1)
            self.assertEqual(gen.a1.read(out/'budget.json')['charged_seconds'],used)

    def test_root_pruned_parent_counted_with_zero_labels(self):
        with self.campaign((10,)) as (out,clock,calls,mode):
            mode['root']=True;gen.generate(out=out)
            summary=gen.report_data(out)
            self.assertEqual(summary['distinct_parents'],1)
            self.assertEqual(summary['complete_unique_labels'],0)
            self.assertEqual(summary['parents'][0]['status'],'ROOT_PRUNED')
            self.assertEqual(summary['parents'][0]['actual_dfs_nodes'],0)

    def test_interrupted_parent_is_not_restarted(self):
        with self.campaign((10,)) as (out,clock,calls,mode):
            mode['interrupt']=True;gen.generate(out=out)
            summary=gen.a1.lines(out/'parents.jsonl')[0]
            self.assertEqual(summary['status'],'INTERRUPTED')
            prefix=(out/'completed_labels.jsonl').read_bytes()
            mode['interrupt']=False;clock.advance(5000);gen.generate(out=out)
            self.assertEqual(len(calls),1)
            self.assertEqual(prefix,(out/'completed_labels.jsonl').read_bytes())

    def test_unclean_reservation_without_process_is_skipped_on_resume(self):
        with self.campaign((10,11)) as (out,clock,calls,mode):
            mode['interrupt']=True;gen.generate(out=out)
            self.assertEqual(len(calls),1)
            attempted={p['canonical_parent_id'] for p in gen.attempts_saved(out)}
            pending=next(p for p in gen.a1.lines(out/'catalog_pool.jsonl') if p['canonical_parent_id'] not in attempted)
            pending=dict(pending,attempt_ordinal=2,parent_online_cap_seconds=60.,started_utc='fixture')
            gen.a1.save(out/'attempts'/(pending['canonical_parent_id']+'.json'),pending)
            mode['interrupt']=False;clock.advance(10000);gen.generate(out=out)
            self.assertEqual(len(calls),1)
            summaries=gen.report_data(out)['parents']
            self.assertEqual(len(summaries),2)
            self.assertTrue(all(p['status']=='INTERRUPTED' for p in summaries))
            last=summaries[-1]
            self.assertTrue((ROOT/last['raw_output']).exists())

    def test_reserve_prevents_any_parent_launch_but_still_writes_report(self):
        with self.campaign((10,)) as (out,clock,calls,mode):
            out.mkdir();budget=gen.CampaignBudget(out)
            budget.data['charged_seconds']=gen.TOTAL-gen.RESERVE+5;budget.finish('FIXTURE')
            gen.generate(out=out)
            self.assertEqual(calls,[])
            self.assertEqual(gen.a1.read(out/'budget.json')['stop_reason'],'TOTAL_BUDGET')
            self.assertEqual(gen.report_data(out)['complete_unique_labels'],0)
            for filename in ('manifest.json','budget.json','parents.jsonl','completed_labels.jsonl','censored.jsonl','REPORT.md'):
                self.assertTrue((out/filename).exists(),filename)

    def test_cli_dispatch_is_only_a_mock(self):
        with mock.patch.object(gen,'generate') as run:
            online.main(['generate','--duration-hours','12'])
            run.assert_called_once_with(duration_hours=12.)
        with mock.patch.object(gen,'generate') as run:
            with self.assertRaises(ValueError):online.main(['generate','--duration-hours','7'])
            run.assert_not_called()
        for command,fn in [('report','report_saved'),('status','status_saved')]:
            with mock.patch.object(gen,fn) as action:
                online.main([command,'--campaign','generation_12h_v1']);action.assert_called_once_with()


class NativeDeadlineSmokeTests(unittest.TestCase):
    def test_expired_parent_does_not_start_vector_or_fallback(self):
        binary=gen.BUILD/'ssp_pi_depth1_online.exe'
        if not binary.exists():self.skipTest('Build generation binary for native fixture test')
        gen.a1.tools_env()
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            directory=Path(folder);instance=directory/'tiny.ssp'
            instance.write_text('SSP1\n4 4 2\n1 1 0 0\n0 1 1 0\n0 0 1 1\n1 0 0 1\n')
            request=dict(instance=str(instance),trace=str(directory/'decisions.jsonl'),seconds=0.,
                         campaign_deadlines=True,timing_metadata=True,decision_starts=str(directory/'starts.jsonl'))
            result=subprocess.run([str(binary)],input=json.dumps(request),capture_output=True,text=True,timeout=5)
            output=json.loads(result.stdout)
            self.assertEqual(output['status'],'TIME_LIMIT')
            self.assertEqual(output['decision_count'],0);self.assertEqual(output['fallback_count'],0)
            self.assertEqual(online.trace_rows(directory/'decisions.jsonl'),[])
            self.assertEqual(online.trace_rows(directory/'starts.jsonl'),[])

    def test_native_vector_truncation_and_timeout_fallback(self):
        binary=gen.BUILD/'ssp_pi_depth1_online.exe'
        if not binary.exists():self.skipTest('Build generation binary for native fixture test')
        gen.a1.tools_env()
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            directory=Path(folder);instance=directory/'tiny.ssp'
            tools=[{0,1,2},{3,4,5},{0,1,6},{2,3,4},{0,5,6},{1,2,3}]
            instance.write_text('SSP1\n6 7 3\n'+''.join(' '.join(str(int(t in job)) for t in range(7))+'\n' for job in tools))
            for cap in (30.,0.):
                trace=directory/f'{cap}.jsonl'
                request=dict(instance=str(instance),trace=str(trace),seconds=5.,small_cap=cap,
                             campaign_deadlines=True,timing_metadata=True,decision_starts=str(directory/f'{cap}_starts.jsonl'))
                result=subprocess.run([str(binary)],input=json.dumps(request),capture_output=True,text=True,timeout=10)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                rows=online.trace_rows(trace);self.assertTrue(rows)
                for row in rows:
                    self.assertLessEqual(row['effective_vector_cap_seconds'],5.)
                    if cap:
                        self.assertEqual(row['label_cap_seconds'],30.)
                        self.assertEqual(row['status'],'COMPLETE')
                    else:
                        self.assertEqual(row['status'],'CENSORED')
                        self.assertTrue(row['fallback']);self.assertNotIn('Q1',row)
                        self.assertTrue(row['mixed_trajectory'])


if __name__=='__main__':unittest.main()
