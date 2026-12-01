"""Dataset identity, censored-vector exclusion, and immutable pilot resume checks."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import run_pi_depth1_online_data_v1 as online


class OnlineDatasetTests(unittest.TestCase):
    def test_identity_and_collection(self):
        p=dict(n=4,m=3,c=2,requirements=[[1,0,0]]*4,parent_id='tiny',parent_sha='hash',family='tiny')
        row=dict(prefix=[0,1],remaining=[2,3],remaining_n=2,U=3,incumbent_solution=[0,1,2,3],
                 fallback=False,Q1=[dict(job=2,Q1=4),dict(job=3,Q1=5)])
        changed=copy.deepcopy(row);changed['U']=2
        other_solution=copy.deepcopy(row);other_solution['incumbent_solution']=[1,0,2,3]
        self.assertNotEqual(online.state_key(p,row),online.state_key(p,changed))
        self.assertNotEqual(online.state_key(p,row),online.state_key(p,other_solution))
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            out=Path(folder);trace=out/'raw/tiny/online/decisions.jsonl';trace.parent.mkdir(parents=True)
            online.a1.save(out/'feature_names.json',[])
            censored=copy.deepcopy(row);censored.pop('Q1');censored['fallback']=True
            online.a1.jsonl(trace,[row,row,changed,other_solution,censored])
            complete,cuts=online.collect(out,[p])
            self.assertEqual(len(complete),3);self.assertEqual(len(cuts),1)
            before=(out/'completed_labels.jsonl').read_bytes()
            online.collect(out,[p]);self.assertEqual(before,(out/'completed_labels.jsonl').read_bytes())
            incomplete=copy.deepcopy(row);incomplete['Q1'].pop()
            online.a1.jsonl(trace,[incomplete])
            with self.assertRaises(ValueError):online.collect(out,[p])

    def test_pilot_artifacts_and_resume(self):
        out=online.OUT
        if not (out/'manifest.json').exists():self.skipTest('Pilot has not been executed')
        parents=online.a1.lines(out/'parents.jsonl')
        self.assertEqual({p['family'] for p in parents},{'Yanasse','Crama','Catanzaro'})
        raw={str(p):online.a1.sha(p) for p in (out/'raw').rglob('*') if p.is_file()}
        original=(out/'completed_labels.jsonl').read_bytes()
        complete,cuts=online.collect(out,parents)
        self.assertEqual(original,(out/'completed_labels.jsonl').read_bytes())
        self.assertEqual(raw,{str(p):online.a1.sha(p) for p in (out/'raw').rglob('*') if p.is_file()})
        self.assertTrue(complete)
        for p in parents:
            b=online.a1.read(out/'raw'/p['parent_id']/'baseline/result.json')['output']
            o=online.a1.read(out/'raw'/p['parent_id']/'online/result.json')['output']
            self.assertEqual(b['status'],'COMPLETE');self.assertTrue(o['complete'])
            self.assertEqual(b['objective'],o['objective'])
        self.assertTrue(any(r['remaining_n']<7 for r in complete))
        self.assertEqual(len({r['state_sha256'] for r in complete}),len(complete))
        self.assertTrue(all(r['source']=='online_depth1_trajectory' and r['incumbent_mode']=='evolving' for r in complete))


if __name__=='__main__':unittest.main()
