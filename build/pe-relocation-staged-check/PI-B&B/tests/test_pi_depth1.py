"""Independent forced-root and online-policy recurrences; no pilot scientific runs."""
import functools,itertools,json,subprocess,tempfile,unittest
from pathlib import Path
from test_paper_ssp import ROOT,invoke,write_instance,independent_ktns
EXE=ROOT/'build/ssp_pi_depth1.exe'
def depth(path,mode,prefix,U,trace=None,seconds=30,memo=1000000):
 argv=[str(EXE),'--mode',mode,'--instance',str(path),'--instance-id','unit_fixture','--case-id','unit_fixture','--U',str(U),'--prefix',json.dumps(prefix,separators=(',',':')),'--seconds',str(seconds),'--memo-limit',str(memo)]
 if trace:argv+=['--decisions-jsonl',str(trace)]
 p=subprocess.run(argv,capture_output=True,text=True,timeout=60);v=json.loads(p.stdout);assert p.returncode in (0,2),(v,p.stderr);return v
class DepthTests(unittest.TestCase):
 def test_independent_continuations_forced_jobs_and_online(self):
  fixtures=[([{0,1},{1,2},{2,3},{0,4}],5,3),([{0,1},{0,1},{2,3},{3,4},{1,4}],5,3),([{0,1},{1,2},{2,3},{3,4},{4,5},{0,5}],6,3)]
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   for index,(jobs,m,c) in enumerate(fixtures):
    path=Path(folder)/f'tiny{index}.ssp';write_instance(path,jobs,m,c);n=len(jobs);opt=min(independent_ktns(jobs,m,c,p) for p in itertools.permutations(range(n)));root=invoke(path,'fixed',U=opt)['seed'];upper=opt+1
    @functools.lru_cache(None)
    def lb(p):return invoke(path,'bounds',prefix=p)['bounds'][3]
    def pi(p):return min(set(range(n))-set(p),key=lambda j:(-min(len(jobs[j]|jobs[i]) for i in p),j))
    def children(p,j):return [p[:k]+(j,)+p[k:] for k in range(len(p)+1)]
    def B(p):
     if len(p)==n or lb(p)>=upper:return 1
     return 1+sum(B(q) for q in children(p,pi(p)))
    def Q(p):return [(j,1+sum(B(q) for q in children(p,j))) for j in sorted(set(range(n))-set(p))]
    def choose(p):
     values=Q(p);minimum=min(v for j,v in values);ties=[j for j,v in values if v==minimum];return pi(p) if pi(p) in ties else min(ties)
    def H(p):
     if len(p)==n or lb(p)>=upper:return 1
     return 1+sum(H(q) for q in children(p,choose(p)))
    extra=next(j for j in range(n) if j not in root);prefixes=[tuple(root),(extra,*root)]
    for prefix in prefixes:
     if lb(prefix)>=upper:continue
     root_only=depth(path,'pi_depth1_root_only',prefix,upper);trace=Path(folder)/'trace.jsonl';online=depth(path,'pi_depth1_online',prefix,upper,trace)
     self.assertEqual(root_only['B_PI'],B(prefix));self.assertEqual([(q['job'],q['Q1']) for q in root_only['root_decision']['Q1']],Q(prefix));self.assertEqual(root_only['tree_nodes'],min(v for j,v in Q(prefix)));self.assertEqual(online['tree_nodes'],H(prefix));self.assertEqual(root_only['root_decision']['selected_job'],choose(prefix))
     for j,q in Q(prefix):
      forced=1+sum(max(1,invoke(path,'frozen_dfs',prefix=child,U=upper)['tree_nodes']) for child in children(prefix,j));self.assertEqual(q,forced)
     oracle=invoke(path,'oracle',prefix=prefix,U=upper)['tree_nodes'];self.assertLessEqual(oracle,online['tree_nodes']);self.assertLessEqual(online['tree_nodes'],root_only['tree_nodes']);self.assertLessEqual(root_only['tree_nodes'],B(prefix));self.assertTrue(online['frozen_instance_verified'])
     rows=[json.loads(s) for s in trace.read_text().splitlines()];self.assertEqual(len(rows),online['decision_count']);self.assertEqual(len(rows),online['expanded_main_nodes']);self.assertEqual(online['tree_nodes'],online['terminal_main_nodes']+online['pruned_main_nodes']+online['expanded_main_nodes']);self.assertGreaterEqual(online['probe_B_cache_hits'],0)
     again=depth(path,'pi_depth1_online',prefix,upper,trace);rows2=[json.loads(s) for s in trace.read_text().splitlines()]
     for field in ('tree_nodes','B_PI','V1_root_only','root_decision','probe_B_calls','probe_B_cache_hits','probe_B_unique_states','candidate_Q1_evaluations'):self.assertEqual(again[field],online[field])
     for a,b in zip(rows,rows2,strict=True):a['probe_delta'].pop('probe_wall_seconds');b['probe_delta'].pop('probe_wall_seconds');self.assertEqual(a,b)
 def test_terminal_pruned_singleton_and_limits(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   path=Path(folder)/'tiny.ssp';jobs=[{0,1},{1,2},{2,3},{0,3}];write_instance(path,jobs,4,2);root=invoke(path,'fixed',U=10)['seed'];rest=[j for j in range(4) if j not in root]
   prefix=root+rest;terminal=depth(path,'pi_depth1_online',prefix,100);self.assertEqual(terminal['tree_nodes'],1);self.assertEqual(terminal['decision_count'],0)
   single=depth(path,'pi_depth1_online',root+rest[:1],100);self.assertEqual(single['root_decision']['tie_count'],1);self.assertEqual(single['tree_nodes'],5)
   pruned=depth(path,'pi_depth1_online',root,0);self.assertEqual(pruned['tree_nodes'],0);self.assertTrue(pruned['root_proof']);self.assertIsNone(pruned['root_decision'])
   limited=depth(path,'pi_depth1_root_only',root,100,memo=1);self.assertEqual(limited['status'],'MEMO_LIMIT');self.assertIsNone(limited['tree_nodes']);self.assertIsNone(limited['root_decision'])
   timed=depth(path,'pi_depth1_online',root,100,seconds=0);self.assertEqual(timed['status'],'TIMEOUT');self.assertIsNone(timed['tree_nodes'])
 def test_real_residual_original_universe(self):
  rows=[json.loads(x) for x in (ROOT/'results/paper_pi_oracle_phased_v1/phase_2/selected_states.jsonl').read_text().splitlines()];case=next(i for i in rows if i['instance_id']=='phase2_residual_n9_Yanasse_Yanasse__Tabela3__L1-10_p000003');path=ROOT/case['path']
  result=depth(path,'pi_depth1_q1',case['prefix'],case['U']);self.assertEqual(result['B_PI'],24);self.assertEqual(result['original_n'],15);self.assertEqual((result['m'],result['c']),(case['m'],case['c']));self.assertEqual(result['prefix'],case['prefix']);self.assertEqual(invoke(path,'frozen_dfs',prefix=case['prefix'],U=case['U'],order=case['optimal_order'])['tree_nodes'],24)
if __name__=='__main__':unittest.main()
