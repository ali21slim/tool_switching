"""Independent set, magazine-DP and exhaustive checks for the paper modes."""
import functools,itertools,json,random,subprocess,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXE=ROOT/'build/ssp_paper.exe'
def write_instance(path,jobs,m,c):
    path.write_text('SSP1\n'+f'{len(jobs)} {m} {c}\n'+'\n'.join(' '.join(str(int(t in s)) for t in range(m)) for s in jobs)+'\n',encoding='ascii')
def invoke(path,mode,**kwargs):
    p=subprocess.run([str(EXE)],input=json.dumps(dict(instance=str(path),mode=mode,**kwargs))+'\n',capture_output=True,text=True,timeout=60)
    v=json.loads(p.stdout);assert p.returncode==0,(v,p.stderr);return v
def dp(jobs,m,c,order):
    magazines=[sum(1<<t for t in s) for s in itertools.combinations(range(m),c)]
    states={x:0 for x in magazines}
    for j in order:
        required=sum(1<<t for t in jobs[j]);states={x:min(v+(x&~y).bit_count() for y,v in states.items()) for x in magazines if x&required==required}
    return min(states.values(),default=0)
def independent_ktns(jobs,m,c,order):
    if not order:return 0
    nextuse=lambda t,k:next((i for i in range(k,len(order)) if t in jobs[order[i]]),len(order))
    loaded=set(sorted(range(m),key=lambda t:(nextuse(t,0),t))[:c]);cost=0
    for k,j in enumerate(order):
        for t in sorted(jobs[j]-loaded):
            victim=max(loaded-jobs[j],key=lambda x:(nextuse(x,k+1),x));loaded.remove(victim);loaded.add(t);cost+=1
    return cost
def independent_bounds(jobs,m,c,p):
    z=independent_ktns(jobs,m,c,p);used=set().union(*(jobs[j] for j in p));remaining=sorted(set(range(len(jobs)))-set(p));one=z+min(m-len(used),m-c);two=z
    for pos,j in enumerate(p):
        left=set().union(*(jobs[k] for k in p[:pos+1]));right=set().union(*(jobs[k] for k in p[pos:]));gamma=max(0,len((left&right)-jobs[j])-(z-len(used)+c))
        for size in range(3):
            for omega in itertools.combinations(remaining,size):
                values=[]
                for bits in itertools.product((0,1),repeat=size):
                    a=set().union(*(jobs[k] for k,b in zip(omega,bits) if b));b=set().union(*(jobs[k] for k,b in zip(omega,bits) if not b));values.append(len((a&right)-left)+len((b&left)-right)+len((a&b)-used))
                two=max(two,z+max(0,len(jobs[j])+min(values)+gamma-c))
    return one,two
def spanning_bound(jobs,c,p):
    remaining=sorted(set(range(len(jobs)))-set(p));best=0
    while True:
      vertices=list(p)+remaining;pos={j:k for k,j in enumerate(p)}
      edges=sorted((max(0,len(jobs[a]|jobs[b])-c),a,b) for a,b in itertools.combinations(sorted(vertices),2) if not(a in pos and b in pos and abs(pos[a]-pos[b])!=1))
      trees=[]
      for candidate in itertools.combinations(edges,max(0,len(vertices)-1)):
        reached={vertices[0]} if vertices else set()
        for _ in vertices:
          for w,a,b in candidate:
            if a in reached or b in reached:reached.update((a,b))
        if len(reached)==len(vertices):trees.append((sum(e[0] for e in candidate),candidate))
      weight,tree=min(trees) if trees else (0,());best=max(best,weight)
      if not remaining:return best
      if not tree:remaining.pop(0);continue
      star=min(w for w,a,b in tree if a in remaining or b in remaining)
      remove=min(remaining,key=lambda j:(-sum(w==star and j in (a,b) for w,a,b in tree),j));remaining.remove(remove)
class PaperTests(unittest.TestCase):
 def test_30_objective_and_baseline_fixtures(self):
    rng=random.Random(1942042)
    with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
      path=Path(folder)/'tiny.ssp'
      for case in range(30):
        n=3+case%3;m=5;c=3;jobs=[set(rng.sample(range(m),rng.randint(1,c))) for _ in range(n)]
        if set.union(*jobs)!=set(range(m)):jobs[0]|=set(range(m))-set.union(*jobs)
        if len(jobs[0])>c:jobs[0]=set(range(c));jobs[1]=set(range(c,m))
        write_instance(path,jobs,m,c)
        orders=list(itertools.permutations(range(n)));opt=min(dp(jobs,m,c,p) for p in orders)
        for p in ((),orders[0],orders[-1],orders[len(orders)//2]):
          r=invoke(path,'trp',order=p);self.assertEqual(r['iga'],dp(jobs,m,c,p));self.assertEqual(r['ktns'],r['iga'])
          for j,mag in zip(p,r['magazines']):self.assertEqual(len(mag),c);self.assertTrue(jobs[j]<=set(mag))
        for mode in ('paper_pi','paper_pe'):
          r=invoke(path,mode);self.assertEqual(r['objective'],opt)
        self.assertEqual(invoke(path,'paper_pe',dominance=False)['objective'],opt)
        a=invoke(path,'oracle',U=opt);b=invoke(path,'naive',U=opt);fixed=invoke(path,'fixed',U=opt);dfs=invoke(path,'frozen_dfs',U=opt)
        self.assertEqual(a['internal_value'],b['internal_value']);self.assertEqual(a['Q'],b['Q']);self.assertLessEqual(a['tree_nodes'],fixed['tree_nodes']);self.assertEqual(fixed['tree_nodes'],dfs['tree_nodes'])
 def test_all_tiny_partial_bounds(self):
    jobs=[{0,1},{1,2},{2,3},{0,4}];m=5;c=3;n=len(jobs)
    with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
      path=Path(folder)/'bounds.ssp';write_instance(path,jobs,m,c)
      permutations=list(itertools.permutations(range(n)));cost={p:dp(jobs,m,c,p) for p in permutations}
      for size in range(n+1):
        for p in itertools.permutations(range(n),size):
          r=invoke(path,'bounds',prefix=p);compatible=[q for q in permutations if tuple(j for j in q if j in p)==p];true=min(cost[q] for q in compatible)
          self.assertTrue(all(x<=true for x in r['bounds']), (p,r,true));self.assertEqual(tuple(r['bounds'][:2]),independent_bounds(jobs,m,c,p))
          self.assertEqual(r['bounds'][2],spanning_bound(jobs,c,p))
          extension=min(cost[q] for q in permutations if q[:len(p)]==p);self.assertLessEqual(r['L4'],extension)
 def test_independent_branching_recurrence(self):
    jobs=[{0,1},{1,2},{2,3},{0,4},{3,4}];m=5;c=3
    with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
      path=Path(folder)/'recurrence.ssp';write_instance(path,jobs,m,c)
      upper=4;result=invoke(path,'oracle',U=upper);seed=tuple(result['seed'])
      @functools.lru_cache(None)
      def bound(p):return invoke(path,'bounds',prefix=p)['bounds'][3]
      # Deliberately naive recursion, no value memo and no production recursion helper.
      def value(p):
        if len(p)==len(jobs) or bound(p)>=upper:return 1
        return min(q(p,j) for j in range(len(jobs)) if j not in p)
      def q(p,j):return 1+sum(value(p[:k]+(j,)+p[k:]) for k in range(len(p)+1))
      self.assertEqual(value(seed),result['internal_value'])
      self.assertEqual([{'job':j,'cost':q(seed,j)} for j in range(len(jobs)) if j not in seed],result['Q'])
      # Every permutation has exactly one representative under fixed seed orientation.
      permutations=list(itertools.permutations(range(len(jobs))))
      self.assertEqual(sum(p.index(seed[0])<p.index(seed[1]) for p in permutations),len(permutations)//2)
if __name__=='__main__':unittest.main()
