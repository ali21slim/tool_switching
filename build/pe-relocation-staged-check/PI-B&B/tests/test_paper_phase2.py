"""Phase 2 conformance fixtures; no scientific sample selection or writes to Phase 1."""
import functools,itertools,json,subprocess,tempfile,unittest
from pathlib import Path
from test_paper_ssp import ROOT,EXE,write_instance,invoke,independent_ktns,dp
PHASE1=ROOT/'results/paper_pi_oracle_phased_v1/phase_1'
class Phase2Tests(unittest.TestCase):
 def fixture(self,folder):
  i=json.loads((PHASE1/'selection.json').read_text())['instances'][0];path=Path(folder)/'fixture.ssp';write_instance(path,list(map(set,i['jobs'])),i['m'],i['c']);return path,i
 def test_hgs_iteration_reproducibility_and_seed(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   path,i=self.fixture(folder);order=list(range(i['n']));a=invoke(path,'hgs_test',test_fixture=True,iterations=3,order=order);b=invoke(path,'hgs_test',test_fixture=True,iterations=3,order=order)
   for field in ('optimal_order','objective','initial_orders','hgs_iga_evaluations','hgs_iterations'):self.assertEqual(a[field],b[field])
   self.assertEqual(a['seed_injections'],1);self.assertTrue(a['initial_has_seed']);self.assertEqual(a['initial_orders'][0],order);self.assertEqual(len(a['initial_orders']),20)
   for p in a['initial_orders']+[a['optimal_order']]:self.assertEqual(sorted(p),order)
   self.assertGreater(a['hgs_iga_evaluations'],20);self.assertEqual(a['objective'],independent_ktns(list(map(set,i['jobs'])),i['m'],i['c'],a['optimal_order']));self.assertLessEqual(a['objective'],independent_ktns(list(map(set,i['jobs'])),i['m'],i['c'],order))
 def test_cbb_paths_and_certificates(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   path,i=self.fixture(folder)
   for delta,expected in ((-1,'paper_pi'),(4,'paper_pe')):
    r=invoke(path,'paper_cbb',test_fixture=True,preliminary=0,iterations=1,delta=delta)
    self.assertTrue(r['hgs_invoked']);self.assertTrue(r['hgs_initial_population_has_pi_h_incumbent']);self.assertEqual(r['hgs_initial_population_size'],20);self.assertEqual(r['chosen_final_solver'],expected);self.assertEqual(r['objective'],i['U']);self.assertEqual(r['valid_global_lb'],i['U']);self.assertGreater(r['proof_nodes'],0)
   poor=(0,3,1,2,4,5)
   r=invoke(path,'paper_cbb',test_fixture=True,pre_pe=0,preliminary=1,iterations=1,order=poor)
   self.assertEqual(r['phases'][0]['mode'],'paper_pe');self.assertFalse(r['phases'][0]['finished']);self.assertEqual(r['phases'][1]['mode'],'paper_pi_h')
   self.assertTrue(r['pi_h_used_unsafe_fathoming']);self.assertFalse(r['phases'][1]['certificate_propagated']);self.assertLess(r['phases'][1]['upper'],r['phases'][0]['upper']);self.assertEqual(r['phases'][1]['global_lb'],r['phases'][0]['global_lb'])
   self.assertEqual(r['objective'],i['U']);self.assertEqual(r['valid_global_lb'],i['U'])
   p=subprocess.run([str(EXE)],input=json.dumps(dict(instance=str(path),mode='paper_cbb',seconds=0))+'\n',text=True,capture_output=True);r=json.loads(p.stdout);self.assertEqual(p.returncode,2);self.assertEqual(r['status'],'TIME_LIMIT')
   write_instance(path,[{0},{1},{2}],3,3);r=invoke(path,'paper_cbb');self.assertEqual(r['objective'],0);self.assertEqual(r['chosen_final_solver'],'NONE');self.assertFalse(r['hgs_invoked']);self.assertEqual(len(r['phases']),1)
 def test_cbb_bruteforce_tiny(self):
  import random
  rng=random.Random(42)
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   for k in range(8):
    jobs=[set(rng.sample(range(6),rng.randint(1,3))) for _ in range(5+k%2)];path=Path(folder)/'tiny.ssp';write_instance(path,jobs,6,3)
    optimum=min(independent_ktns(jobs,6,3,p) for p in itertools.permutations(range(len(jobs))))
    r=invoke(path,'paper_cbb');self.assertEqual(r['objective'],optimum);self.assertEqual(r['valid_global_lb'],optimum)
 def test_phase1_regression_and_residual_context(self):
  for i in json.loads((PHASE1/'selection.json').read_text())['instances']:
   path=ROOT/i['path'];a=invoke(path,'fixed',U=i['U'],order=i['optimal_order']);b=invoke(path,'oracle',U=i['U'],order=i['optimal_order']);old=json.loads((PHASE1/'runs'/(i['instance_id']+'__oracle.json')).read_text())['output']
   self.assertEqual(a['tree_nodes'],i['baseline_nodes']);self.assertEqual(b['tree_nodes'],old['tree_nodes']);self.assertEqual(b['Q'],old['Q'])
  i=json.loads((PHASE1/'selection.json').read_text())['instances'][1];path=ROOT/i['path'];root=invoke(path,'fixed',U=i['U'])['seed'];j=next(x for x in range(i['n']) if x not in root);prefix=(j,*root);upper=i['U']+1
  @functools.lru_cache(None)
  def bound(p):return invoke(path,'bounds',prefix=p)['bounds'][3]
  def v(p):
   if len(p)==i['n'] or bound(p)>=upper:return 1
   return min(q(p,j) for j in range(i['n']) if j not in p)
  def q(p,j):return 1+sum(v(p[:k]+(j,)+p[k:]) for k in range(len(p)+1))
  a=invoke(path,'oracle',prefix=prefix,U=upper);self.assertEqual(a['internal_value'],v(prefix));self.assertEqual(a['prefix'],list(prefix));self.assertEqual(a['remaining_n'],i['n']-len(prefix));self.assertEqual(a['original_seed'],root)
  self.assertEqual(a['Q'],[dict(job=j,cost=q(prefix,j)) for j in range(i['n']) if j not in prefix])
  self.assertEqual(invoke(path,'fixed',prefix=prefix,U=upper)['tree_nodes'],invoke(path,'frozen_dfs',prefix=prefix,U=upper)['tree_nodes'])
  reverse=(root[1],root[0],j);p=subprocess.run([str(EXE)],input=json.dumps(dict(instance=str(path),mode='oracle',prefix=reverse,U=upper))+'\n',text=True,capture_output=True);self.assertEqual(p.returncode,4)
if __name__=='__main__':unittest.main()
