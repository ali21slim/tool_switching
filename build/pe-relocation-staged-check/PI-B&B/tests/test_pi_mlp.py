"""Independent native feature, score, fixed-U tree and leakage checks."""
import itertools,json,random,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'));sys.path.insert(0,str(ROOT/'.campaign_deps'))
import pi_mlp_training as training
from test_paper_ssp import write_instance,independent_ktns,invoke
EXE=ROOT/'build/ssp_pi_mlp.exe'
def call(req):
 p=subprocess.run([str(EXE)],input=json.dumps(req),capture_output=True,text=True,timeout=60);return json.loads(p.stdout)
def model(seed=42):
 rng=random.Random(seed);dimensions=[len(training.FEATURE_NAMES),64,64,1]
 return dict(schema_version=1,feature_names=training.FEATURE_NAMES,mean=[0.]*dimensions[0],scale=[1.]*dimensions[0],layers=[dict(weight=[[rng.uniform(-.1,.1) for _ in range(a)] for _ in range(b)],bias=[rng.uniform(-.1,.1) for _ in range(b)]) for a,b in zip(dimensions,dimensions[1:])])
class MlpTests(unittest.TestCase):
 def test_all_budget_stages_and_exhaustion(self):
  import run_pi_depth1_mlp_campaign_v1 as c
  from unittest.mock import patch
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   with patch.object(c,'OUT',Path(folder)):
    for stage in ['policy','screening','certification','baseline']:self.assertTrue(c.available(stage))
    b=c.budget();b['certification']=2700;c.save(c.OUT/'execution_clock.json',b);self.assertFalse(c.available('certification'));self.assertTrue(c.available('baseline'))
    b['seconds']=28800;c.save(c.OUT/'execution_clock.json',b);self.assertFalse(c.available())
 def test_optimizer_fixed_seed_repeatability(self):
  import torch,hashlib
  torch.set_num_threads(1);generator=torch.Generator().manual_seed(4902026);x=torch.randn(32,4,31,generator=generator,dtype=torch.float64);target=torch.tensor([[.5,.5,0.,0.]]*32,dtype=torch.float64)
  def run():
   torch.manual_seed(42);net=torch.nn.Sequential(torch.nn.Linear(31,64),torch.nn.ReLU(),torch.nn.Linear(64,64),torch.nn.ReLU(),torch.nn.Linear(64,1)).double();opt=torch.optim.AdamW(net.parameters(),lr=.001,weight_decay=.0001);rng=random.Random(42)
   for epoch in range(3):
    order=list(range(32));rng.shuffle(order)
    for start in range(0,32,16):
     idx=order[start:start+16];loss=-(target[idx]*torch.log_softmax(net(x[idx]).squeeze(-1),dim=1)).sum(1).mean();opt.zero_grad();loss.backward();opt.step()
   return hashlib.sha256(json.dumps({k:v.tolist() for k,v in net.state_dict().items()},sort_keys=True).encode()).hexdigest()
  self.assertEqual(run(),run())
 def test_completed_campaign_features_normalization_and_job_parity(self):
  import torch
  torch.set_num_threads(1);out=ROOT/'results/pi_depth1_mlp_campaign_v1'
  if not (out/'models/frozen.json').exists():self.skipTest('Completed campaign checkpoint not present')
  parents=json.loads((out/'parents.json').read_text());allrows={}
  for fold in ['train','val','test']:
   rows=[json.loads(s) for s in (out/'data'/(fold+'_decisions.jsonl')).read_text().splitlines()];allrows[fold]=rows
   for row in rows:
    parent=parents[row['parent_sha']];expected=training.features(parent['jobs'],parent['m'],parent['c'],row['prefix']);self.assertEqual(len(expected),len(row['features']))
    for a,b in zip(expected,row['features']):self.assertLess(max(abs(x-y) for x,y in zip(a,b)),1e-12)
  sets={f:{r['parent_sha'] for r in rows} for f,rows in allrows.items()};self.assertFalse(sets['train']&sets['val'] or sets['train']&sets['test'] or sets['val']&sets['test'])
  export=json.loads((out/'models/selected.json').read_text());trainx=torch.tensor([x for r in allrows['train'] for x in r['features']],dtype=torch.float64);mean=trainx.mean(0);scale=trainx.std(0,unbiased=False);scale=torch.where(scale<1e-12,torch.ones_like(scale),scale)
  self.assertLess(max(abs(a-b) for a,b in zip(mean.tolist(),export['mean'])),1e-12);self.assertLess(max(abs(a-b) for a,b in zip(scale.tolist(),export['scale'])),1e-12)
  rows=allrows['val'][:100];self.assertEqual(len(rows),100);vectors=[x for r in rows for x in r['features']];native=call(dict(mode='scores',model=str(out/'models/selected.json'),features=vectors))['scores'];x=(torch.tensor(vectors,dtype=torch.float64)-mean)/scale
  for k,layer in enumerate(export['layers']):
   x=x@torch.tensor(layer['weight'],dtype=torch.float64).T+torch.tensor(layer['bias'],dtype=torch.float64)
   if k<2:x=torch.relu(x)
  expected=x[:,0].tolist();self.assertLess(max(abs(a-b) for a,b in zip(native,expected)),1e-8);offset=0
  for row in rows:
   n=len(row['remaining'])
   def choose(scores):
    best=max(scores);ties=[j for j,s in zip(row['remaining'],scores) if best-s<=1e-8];return row['PI_job'] if row['PI_job'] in ties else min(ties)
   self.assertEqual(choose(native[offset:offset+n]),choose(expected[offset:offset+n]));offset+=n
 def test_100_feature_and_torch_score_parity(self):
  import torch
  torch.set_num_threads(1);rng=random.Random(42)
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   path=Path(folder)/'instance.ssp';vectors=[]
   for n,m,c in [(4,5,2),(6,6,3),(5,4,2),(4,2,1)]:
    jobs=[set(rng.sample(range(m),rng.randint(0,c))) for _ in range(n)];jobs[1]=set(jobs[0]);write_instance(path,jobs,m,c);seed=invoke(path,'fixed',U=0)['seed']
    for count in range(n-len(seed)+1):
     p=seed+[j for j in range(n) if j not in seed][:count];expected=training.features(jobs,m,c,p);o=call(dict(mode='features',instance=str(path),prefix=p,U=0));self.assertEqual(o['status'],'COMPLETE')
     for a,b in zip(o['features'],expected):
      self.assertEqual(len(a),len(training.FEATURE_NAMES));self.assertLess(max(abs(x-y) for x,y in zip(a,b)),1e-12);vectors.append(a)
   export=model();mp=Path(folder)/'model.json';mp.write_text(json.dumps(export));vectors=(vectors*100)[:100];o=call(dict(mode='scores',model=str(mp),features=vectors));x=torch.tensor(vectors,dtype=torch.float64)
   for k,layer in enumerate(export['layers']):
    x=x@torch.tensor(layer['weight'],dtype=torch.float64).T+torch.tensor(layer['bias'],dtype=torch.float64)
    if k<2:x=torch.relu(x)
   self.assertLess(max(abs(a-b) for a,b in zip(o['scores'],x[:,0].tolist())),1e-12)
   self.assertEqual(call(dict(mode='scores',model=str(mp)+'missing',features=vectors))['status'],'INVALID')
 def test_fixed_U_policy_trees_and_limits(self):
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   path=Path(folder)/'tiny.ssp';jobs=[{0,1},{1,2},{2,3},{3,4},{0,4},{1,3}];write_instance(path,jobs,5,2);U=min(independent_ktns(jobs,5,2,p) for p in itertools.permutations(range(6)));root=invoke(path,'fixed',U=U)['seed'];mp=Path(folder)/'model.json';export=model()
   for layer in export['layers']:layer['weight']=[[0. for _ in row] for row in layer['weight']];layer['bias']=[0. for _ in layer['bias']]
   mp.write_text(json.dumps(export));req=dict(instance=str(path),prefix=root,U=U);b=call(dict(req,mode='baseline'));s=call(dict(req,mode='pi_mlp_online',model=str(mp)));reference=invoke(path,'frozen_dfs',U=U,prefix=root)
   self.assertEqual(b['tree_nodes'],reference['tree_nodes']);self.assertEqual(s['tree_nodes'],b['tree_nodes']);self.assertEqual(s['tree_nodes'],s['terminal_nodes']+s['pruned_nodes']+s['active_nodes']);self.assertEqual(call(dict(req,mode='baseline',seconds=0))['status'],'TIMEOUT');self.assertEqual(call(dict(req,mode='baseline',U=0))['tree_nodes'],0)
 def test_split_and_regret_arithmetic(self):
  import run_pi_depth1_mlp_campaign_v1 as c
  from unittest.mock import patch
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   out=Path(folder);(out/'splits').mkdir();rows=[dict(case_id=str(i),state_key=str(i),parent_sha=str(i//2),family=c.FAMILIES[(i//2)%4],remaining_n=7+i%6,difficulty_bin='12-49') for i in range(40)]
   # rel() needs paths inside ROOT; it is safe in this temporary build directory.
   c.save(out/'parents.json',{});
   with patch.object(c,'OUT',out):
    c.split(rows,{},set());first=(out/'split_manifest.json').read_bytes();c.split(rows,{},set());self.assertEqual(first,(out/'split_manifest.json').read_bytes());c.validate_splits()
  row=dict(state_key='a',parent_sha='p',family='x',split='VALIDATION',remaining=[0,1],Q1=[dict(job=0,Q1=10),dict(job=1,Q1=5)],Q1_min=5,minimizing_jobs=[1],PI_job=0,selected_job=1,PI_regret=5,tie_count=1)
  d,_=training.diagnostics([row],[1]);self.assertEqual(d['regret'],0);self.assertEqual(d['deviation_precision'],1);self.assertEqual(d['deviation_recall'],1)
 def test_features_have_no_recursive_dependencies(self):
  import inspect
  source=inspect.getsource(training.features)
  for forbidden in ['Q1','Engine','value(','oracle','Hgs','subprocess']:self.assertNotIn(forbidden,source)
  h=(ROOT/'src/paper_ssp/mlp.hpp').read_text();f=h.split('inline std::vector<V> features')[1].split('inline J vector_json')[0]
  for forbidden in ['Engine','value(','bounds(','select(','Q1']:self.assertNotIn(forbidden,f)
 def test_report_is_process_free_and_handles_empty_results(self):
  import run_pi_depth1_mlp_campaign_v1 as c
  from unittest.mock import patch
  with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
   with patch.object(c,'OUT',Path(folder)),patch('subprocess.Popen',side_effect=AssertionError('Solver launched by report')):
    c.report();first=(c.OUT/'REPORT.md').read_bytes();c.report();self.assertEqual(first,(c.OUT/'REPORT.md').read_bytes());self.assertIn(b'INCONCLUSIVE',first)
 def test_retention_excludes_teacher_ties_and_is_not_clipped(self):
  from pi_mlp_report import summarize
  rows=[dict(status='COMPLETE',parent_sha='a',B=10,H=5,S=15),dict(status='COMPLETE',parent_sha='b',B=20,H=20,S=10),dict(status='INCOMPLETE',parent_sha='c',B=100,H=None,S=None)]
  result=summarize(rows);self.assertEqual(result['completed'],2);self.assertEqual(result['retention_cases'],1);self.assertEqual(result['aggregate_retention'],-1);self.assertEqual(result['B_total'],30)
if __name__=='__main__':unittest.main()
