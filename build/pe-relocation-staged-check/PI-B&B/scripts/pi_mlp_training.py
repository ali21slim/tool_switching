"""Deterministic CPU training; TEST data is never read by this module."""
import collections,json,math,random,statistics,time
from pathlib import Path
FEATURE_NAMES=['n','r','prefix_length','m','capacity','capacity_over_m','r_over_n','prefix_tools_over_m','remaining_tools_over_m','remaining_count_mean_over_m','remaining_count_min_over_m','remaining_count_max_over_m','candidate_count_over_m','candidate_count_over_capacity','prefix_overlap_over_m','prefix_union_over_m','prefix_jaccard','first_overlap_over_m','first_jaccard','last_overlap_over_m','last_jaccard','other_overlap_min_over_m','other_overlap_mean_over_m','other_overlap_max_over_m','other_union_mean_over_m','candidate_tool_frequency','absent_count_over_m','absent_fraction','PI_score_over_m','PI_rank_fraction','PI_margin_over_m']
def features(jobs,m,c,prefix):
 """Independent cheap specification for parity tests; no solver/label inputs."""
 n=len(jobs);jobs=list(map(set,jobs));rem=[j for j in range(n) if j not in prefix];used=set().union(*(jobs[i] for i in prefix));remaining=set().union(*(jobs[i] for i in rem));div=lambda a,b:a/b if b else 0.;sizes=[len(jobs[i]) for i in rem];freq=collections.Counter(t for i in rem for t in jobs[i]);scores={j:min([len(jobs[i]|jobs[j]) for i in prefix] or [m]) for j in rem};best=max(scores.values(),default=0);rows=[]
 for j in rem:
  t=jobs[j];first=jobs[prefix[0]] if prefix else set();last=jobs[prefix[-1]] if prefix else set();other=[k for k in rem if k!=j];over=[len(t&jobs[k]) for k in other];unions=[len(t|jobs[k]) for k in other];absent=len(t-used)
  rows.append([n,len(rem),len(prefix),m,c,div(c,m),div(len(rem),n),div(len(used),m),div(len(remaining),m),div(div(sum(sizes),len(sizes)),m),div(min(sizes,default=0),m),div(max(sizes,default=0),m),div(len(t),m),div(len(t),c),div(len(t&used),m),div(len(t|used),m),div(len(t&used),len(t|used)),div(len(t&first),m),div(len(t&first),len(t|first)),div(len(t&last),m),div(len(t&last),len(t|last)),div(min(over,default=0),m),div(div(sum(over),len(over)),m),div(max(over,default=0),m),div(div(sum(unions),len(unions)),m),div(sum(div(freq[x],len(rem)) for x in t),len(t)),div(absent,m),div(absent,len(t)),div(scores[j],m),div(sum(v>scores[j] for v in scores.values()),len(rem)-1),div(best-scores[j],m)])
 return rows
def weighted_median(values,weights):
 pairs=sorted(zip(values,weights));half=sum(weights)/2;acc=0
 for v,w in pairs:
  acc+=w
  if acc>=half:return v
 return None
def export_model(model,mean,scale,seed):
 layers=[layer for layer in model if hasattr(layer,'weight')]
 return dict(schema_version=1,feature_names=FEATURE_NAMES,mean=mean.tolist(),scale=scale.tolist(),score_direction='higher_preference',tie_tolerance=1e-8,training_seed=seed,layers=[dict(weight=x.weight.detach().tolist(),bias=x.bias.detach().tolist()) for x in layers])
def predict(model,rows,mean,scale,torch):
 result=[]
 with torch.no_grad():
  for row in rows:
   scores=model((torch.tensor(row['features'],dtype=torch.float64)-mean)/scale).squeeze(-1).tolist();best=max(scores);ties=[j for j,s in zip(row['remaining'],scores) if best-s<=1e-8];pi=row['PI_job'];result.append(pi if pi in ties else min(ties))
 return result
def diagnostics(rows,pred):
 counts=collections.Counter(r['parent_sha'] for r in rows);den=len(counts);metrics=collections.Counter();records=[]
 for row,j in zip(rows,pred):
  q={q['job']:q['Q1'] for q in row['Q1']};regret=q[j]-row['Q1_min'];w=1/(den*counts[row['parent_sha']]);needed=row['PI_regret']>0;deviated=j!=row['PI_job'];metrics['regret']+=w*regret;metrics['tie_aware']+=w*(j in row['minimizing_jobs']);metrics['log_regret']+=w*(math.log1p(q[j])-math.log1p(row['Q1_min']));metrics['PI_tie_aware']+=w*(row['PI_job'] in row['minimizing_jobs']);metrics['unique_weight']+=w*(row['tie_count']==1);metrics['unique_correct']+=w*(row['tie_count']==1 and j in row['minimizing_jobs']);metrics['tp']+=w*(needed and deviated);metrics['fp']+=w*(not needed and deviated);metrics['fn']+=w*(needed and not deviated)
  records.append(dict(state_key=row['state_key'],split=row['split'],parent_sha=row['parent_sha'],family=row['family'],remaining_jobs=len(row['remaining']),student_job=j,PI_job=row['PI_job'],teacher_job=row['selected_job'],tie_count=row['tie_count'],tie_aware=j in row['minimizing_jobs'],strict_job=j==row['selected_job'],student_Q1_regret=regret,PI_Q1_regret=row['PI_regret'],deviation_needed=needed,deviated=deviated,parent_state_weight=w))
 metrics['unique_best_accuracy']=metrics['unique_correct']/metrics['unique_weight'] if metrics['unique_weight'] else None;metrics['deviation_precision']=metrics['tp']/(metrics['tp']+metrics['fp']) if metrics['tp']+metrics['fp'] else None;metrics['deviation_recall']=metrics['tp']/(metrics['tp']+metrics['fn']) if metrics['tp']+metrics['fn'] else None
 return dict(metrics),records
def train_campaign(c):
 import torch
 torch.set_num_threads(1);torch.set_num_interop_threads(1);torch.use_deterministic_algorithms(True)
 out=c.OUT;frozen=out/'models/frozen.json'
 if frozen.exists():c.need(c.sha(out/'models/selected.json')==c.read(frozen)['model_sha256'],'Frozen model corrupt');print('Model already frozen.',flush=True);return
 train=c.lines(out/'data/train_decisions.jsonl');val=c.lines(out/'data/val_decisions.jsonl');c.need(train and val,'Insufficient complete TRAIN/VALIDATION labels')
 assignments=c.read(out/'split_manifest.json')['parent_assignments']
 c.need(all(assignments[r['parent_sha']]=='TRAIN' and r['split']=='TRAIN' for r in train),'Training leakage');c.need(all(assignments[r['parent_sha']]=='VALIDATION' for r in val),'Validation leakage')
 allx=torch.tensor([x for r in train for x in r['features']],dtype=torch.float64);mean=allx.mean(0);scale=allx.std(0,unbiased=False);scale=torch.where(scale<1e-12,torch.ones_like(scale),scale)
 tc=collections.Counter(r['parent_sha'] for r in train);vc=collections.Counter(r['parent_sha'] for r in val)
 def batch(rows,counts):
  size=max(len(r['remaining']) for r in rows);x=torch.zeros((len(rows),size,len(FEATURE_NAMES)),dtype=torch.float64);mask=torch.zeros((len(rows),size),dtype=torch.bool);targets=torch.zeros((len(rows),size),dtype=torch.float64)
  for i,r in enumerate(rows):
   n=len(r['remaining']);x[i,:n]=(torch.tensor(r['features'],dtype=torch.float64)-mean)/scale;mask[i,:n]=True;targets[i,:n]=torch.tensor([1/len(r['minimizing_jobs']) if j in r['minimizing_jobs'] else 0 for j in r['remaining']],dtype=torch.float64)
  weight=torch.tensor([1/(len(counts)*counts[r['parent_sha']]) for r in rows],dtype=torch.float64);return x,mask,targets,weight
 def losses(model,rows,counts):
  x,mask,target,w=batch(rows,counts);scores=model(x).squeeze(-1).masked_fill(~mask,-1e100);loss=-(target*torch.log_softmax(scores,dim=1)).sum(1);return loss,w
 histories=[];candidates=[]
 for seed in [17,42,2027]:
  modelpath=out/'models'/f'seed_{seed}.json';histpath=out/'models'/f'seed_{seed}_history.json'
  torch.manual_seed(seed);model=torch.nn.Sequential(torch.nn.Linear(len(FEATURE_NAMES),64),torch.nn.ReLU(),torch.nn.Linear(64,64),torch.nn.ReLU(),torch.nn.Linear(64,1)).double()
  if modelpath.exists():
   export=c.read(modelpath)
   with torch.no_grad():
    for layer,stored in zip([x for x in model if hasattr(x,'weight')],export['layers']):layer.weight.copy_(torch.tensor(stored['weight'],dtype=torch.float64));layer.bias.copy_(torch.tensor(stored['bias'],dtype=torch.float64))
   history=c.read(histpath);bestloss=min(h['val_loss'] for h in history)
  else:
   start=time.perf_counter();optimizer=torch.optim.AdamW(model.parameters(),lr=.001,weight_decay=.0001);rng=random.Random(seed);bestloss=float('inf');patience=0;history=[];best=None
   for epoch in range(100):
    order=list(range(len(train)));rng.shuffle(order);model.train();trainloss=0
    for begin in range(0,len(order),16):
     rows=[train[i] for i in order[begin:begin+16]];loss,w=losses(model,rows,tc);trainloss+=float((loss.detach()*w).sum());objective=(loss*w).sum()*len(train)/len(rows);optimizer.zero_grad();objective.backward();optimizer.step()
    model.eval()
    with torch.no_grad():
     valloss=sum(float((loss*w).sum()) for loss,w in (losses(model,val[i:i+16],vc) for i in range(0,len(val),16)))
    metrics,_=diagnostics(val,predict(model,val,mean,scale,torch));record=dict(seed=seed,epoch=epoch+1,train_loss=trainloss,val_loss=valloss,**{'val_'+k:v for k,v in metrics.items()});history.append(record)
    if valloss<bestloss:bestloss=valloss;best={k:v.detach().clone() for k,v in model.state_dict().items()};patience=0
    else:patience+=1
    if patience>=12 or not c.available():break
   c.need(best is not None,'No trained checkpoint');model.load_state_dict(best);c.save(modelpath,export_model(model,mean,scale,seed));torch.save(dict(state_dict=best,mean=mean,scale=scale,seed=seed),out/'models'/f'seed_{seed}.pt');c.save(histpath,history);c.charge(time.perf_counter()-start,'training')
  histories+=history;pred=predict(model,val,mean,scale,torch);metric,_=diagnostics(val,pred)
  # Check native/framework scores on >=100 frozen TRAIN/VAL candidate vectors.
  vectors=[x for r in val for x in r['features']][:100]
  if len(vectors)<100:vectors=(vectors*math.ceil(100/len(vectors)))[:100]
  check=c.native(out/'checks'/f'framework_scores_{seed}.json',dict(mode='scores',model=str(modelpath),features=vectors));native=check['output']['scores']
  with torch.no_grad():expected=model((torch.tensor(vectors,dtype=torch.float64)-mean)/scale).squeeze(-1).tolist()
  error=max(abs(a-b) for a,b in zip(native,expected));c.need(error<=1e-8,'Native/framework score mismatch')
  validation=[]
  for s in c.validate_splits():
   if s['split']!='VALIDATION':continue
   w=c.policy(s,'pi_mlp_online',modelpath,tag=f'validation_seed_{seed}');validation.append(dict(case_id=s['case_id'],parent_sha=s['parent_sha'],B=s['B'],S=w['output'].get('tree_nodes'),status=w['output']['status'],inference_seconds=w['output'].get('inference_seconds')))
  info=dict(seed=seed,validation_loss=bestloss,decision_metrics=metric,score_max_error=error,validation_trees=validation);candidates.append(info);print('Trained seed',seed,'validation regret',metric['regret'],'val loss',bestloss,flush=True)
 common={r['case_id'] for r in candidates[0]['validation_trees'] if r['status']=='COMPLETE'}
 for candidate in candidates[1:]:common&={r['case_id'] for r in candidate['validation_trees'] if r['status']=='COMPLETE'}
 allval={r['case_id'] for r in candidates[0]['validation_trees']};parent_count=len({r['parent_sha'] for r in candidates[0]['validation_trees'] if r['case_id'] in common})
 # Require every scheduled validation root complete for every seed: censoring never rewards a model.
 use_trees=len(common)>=8 and parent_count>=3 and common==allval
 for candidate in candidates:
  v=[r for r in candidate['validation_trees'] if r['case_id'] in common];counts=collections.Counter(r['parent_sha'] for r in v);candidate['aggregate_savings']=sum(r['B']-r['S'] for r in v);candidate['parent_balanced_median_reduction']=weighted_median([1-r['S']/r['B'] for r in v],[1/counts[r['parent_sha']] for r in v])
  candidate['total_inference_seconds']=sum(r['inference_seconds'] or 0 for r in v)
 def selection(a):
  if use_trees:return (-a['aggregate_savings'],-a['parent_balanced_median_reduction'],a['decision_metrics']['regret'],a['total_inference_seconds'],a['seed'])
  return (a['decision_metrics']['regret'],a['validation_loss'],a['seed'])
 chosen=min(candidates,key=selection);source=out/'models'/f"seed_{chosen['seed']}.json";c.base.util.atomic(out/'models/selected.json',source.read_bytes());c.csvsave('train_history.csv',histories);c.save(out/'train_history.json',histories);c.save(out/'models/selection.json',dict(candidates=candidates,criterion='completed_validation_tree_savings' if use_trees else 'parent_weighted_validation_Q1_regret',common_cases=len(common),common_parents=parent_count,all_validation_complete=common==allval));c.save(frozen,dict(seed=chosen['seed'],model_sha256=c.sha(out/'models/selected.json'),selection_sha256=c.sha(out/'models/selection.json'),split_sha256=c.sha(out/'split_manifest.json'),TEST_accessed=False));print('Frozen selected model seed',chosen['seed'],flush=True)
