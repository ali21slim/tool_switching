#pragma once
#include "instance.hpp"
#include "diagnostic_json.hpp"
#include <algorithm>
#include <chrono>
#include <functional>
#include <map>
#include <set>
#include <numeric>
#include <limits>
#include <tuple>
#include <stdexcept>
namespace paper_ssp {
using S=std::set<int>;using P=std::vector<int>;using J=diagnostic_json::J;using U64=std::uint64_t;
inline S join(S a,const S& b){a.insert(b.begin(),b.end());return a;}
inline S meet(const S&a,const S&b){S r;std::set_intersection(a.begin(),a.end(),b.begin(),b.end(),std::inserter(r,r.end()));return r;}
inline S minus(const S&a,const S&b){S r;std::set_difference(a.begin(),a.end(),b.begin(),b.end(),std::inserter(r,r.end()));return r;}
inline bool subset(const S&a,const S&b){return std::includes(b.begin(),b.end(),a.begin(),a.end());}
inline int sz(const S&s){return int(s.size());}
inline U64 add(U64 a,U64 b){if(a>std::numeric_limits<U64>::max()-b)throw std::overflow_error("tree count overflow");return a+b;}
struct Limit:std::runtime_error{using std::runtime_error::runtime_error;};
inline void validate_jobs(const P& jobs, int n, bool complete = false) {
 if(jobs.size()>std::size_t(n)||(complete&&jobs.size()!=std::size_t(n)))
  throw std::invalid_argument(complete?"Incomplete incumbent permutation":"Prefix exceeds instance size");
 std::vector<bool> seen(n);
 for(int job:jobs){
  if(job<0||job>=n||seen[job])throw std::invalid_argument("Job index out of range or duplicated");
  seen[job]=true;
 }
}
inline bool is_subsequence(const P& prefix, const P& order) {
 auto next=prefix.begin();
 for(int job:order)if(next!=prefix.end()&&job==*next)++next;
 return next==prefix.end();
}
enum class MagazineUniverse { InstanceUsedTools, AllDeclaredTools };
struct Model {
 Instance in;std::vector<S> tools;S all;
 std::vector<int> pair_unions;
 std::vector<std::tuple<int,int,int>> sorted_edges;
 explicit Model(Instance input):in(std::move(input)){for(auto&r:in.requirements){S s;for(int t=0;t<in.m;++t)if(r[t])s.insert(t);tools.push_back(s);all=join(all,s);}}
 P rest(const P&p)const{P r;for(int j=0;j<in.n;++j)if(std::find(p.begin(),p.end(),j)==p.end())r.push_back(j);return r;}
 S used(const P&p)const{S r;for(int j:p)r=join(r,tools[j]);return r;}
 // The optional trace contains required tools and IGA's inserted pipes.
 // Unused slots remain empty. This does not run the ToFullMag phase.
 int iga(const P&p,std::vector<S>* trace=nullptr)const{
  if(p.empty()){if(trace)trace->clear();return 0;}std::vector<S> mag;for(int j:p)mag.push_back(tools[j]);std::map<int,int> prev;int full=-1,intervals=0,total=0;
  for(int e=0;e<int(p.size());++e){for(int t:tools[p[e]]){++total;auto it=prev.find(t);if(it!=prev.end() && full<=it->second){++intervals;for(int k=it->second+1;k<e;++k){mag[k].insert(t);if(sz(mag[k])==in.c)full=k;}}prev[t]=e;}if(sz(mag[e])==in.c)full=e;}
  if(trace)*trace=std::move(mag);
  return total-intervals-std::min(in.c,sz(used(p)));
 }
 std::pair<int,std::vector<S>> ktns(const P&p,MagazineUniverse universe=MagazineUniverse::InstanceUsedTools)const{
  if(p.empty())return {0,{}};P labels(all.begin(),all.end());for(int t=0;sz(S(labels.begin(),labels.end()))<in.c;++t)if(!all.count(t))labels.push_back(t);
  if(universe==MagazineUniverse::AllDeclaredTools){labels.resize(in.m);std::iota(labels.begin(),labels.end(),0);}
  auto next=[&](int t,int pos){for(int k=pos;k<int(p.size());++k)if(tools[p[k]].count(t))return k;return int(p.size());};
  std::sort(labels.begin(),labels.end(),[&](int a,int b){return std::make_pair(next(a,0),a)<std::make_pair(next(b,0),b);});S loaded(labels.begin(),labels.begin()+in.c);int cost=0;std::vector<S> mags;
  for(int k=0;k<int(p.size());++k){for(int t:tools[p[k]])if(!loaded.count(t)){int victim=-1;for(int u:loaded)if(!tools[p[k]].count(u) && (victim<0 || std::make_pair(next(u,k+1),u)>std::make_pair(next(victim,k+1),victim)))victim=u;if(victim<0)throw std::logic_error("KTNS no victim");loaded.erase(victim);loaded.insert(t);++cost;}mags.push_back(loaded);}return {cost,mags};
 }
 P seed()const{if(in.n<2)return {0};int best=-1;P p;for(int a=0;a<in.n;++a)for(int b=a+1;b<in.n;++b){int v=sz(minus(tools[a],tools[b]))+sz(minus(tools[b],tools[a]));if(v>best){best=v;p={a,b};}}return p;}
 int union_size(int i,int j)const{
  return pair_unions.empty()?sz(join(tools[i],tools[j])):pair_unions[std::size_t(i)*in.n+j];
 }
 template<class Check>
 void prepare_pair_costs(Check check){
  if(!pair_unions.empty())return;
  check();
  std::vector<int> unions(std::size_t(in.n)*in.n);
  std::vector<std::tuple<int,int,int>> edges;
  edges.reserve(std::size_t(in.n)*(in.n-1)/2);
  for(int i=0;i<in.n;++i){
   check();
   for(int j=0;j<=i;++j){
    const int count=sz(join(tools[i],tools[j]));
    unions[std::size_t(i)*in.n+j]=unions[std::size_t(j)*in.n+i]=count;
    if(j<i)edges.emplace_back(std::max(0,count-in.c),j,i);
   }
  }
  std::sort(edges.begin(),edges.end());
  check();
  pair_unions.swap(unions);
  sorted_edges.swap(edges);
 }
 int job(const P&p)const{int best=-1,value=-1;for(int j:rest(p)){int score=std::numeric_limits<int>::max();for(int i:p)score=std::min(score,union_size(i,j));if(score>value){best=j;value=score;}}return best;}
};

inline void verify_incumbent(const Model& model, const P& order, int objective) {
 validate_jobs(order,model.in.n,true);
 if(objective<0||model.iga(order)!=objective||model.ktns(order).first!=objective)
  throw std::invalid_argument("Incumbent objective does not match IGA and KTNS");
}

struct Engine {
 Model model;std::map<P,std::vector<int>> bounds_cache;std::map<P,U64> memo;std::map<P,std::vector<std::pair<int,U64>>> labels;
 U64 bound_evals=0,mst_evals=0,cache_hits=0,nodes=0,prunes=0,dom5=0,dom6=0,heuristic_fathoms=0;
 U64 job_selection_count=0;
 std::function<int(const Model&,const P&)> student_job;
 std::function<int(const Model&,const P&,const P&,int,int)> pe_student_first;
 // Optional depth-1 probe instrumentation; the recurrence and returned values are unchanged.
 bool profile_pi_continuations=false;
 U64 pi_value_calls=0,pi_value_cache_hits=0,pi_value_logical_sum=0,bound_calls=0,bound_cache_hits=0;
 U64 note_pi_value(U64 v){if(profile_pi_continuations)pi_value_logical_sum=add(pi_value_logical_sum,v);return v;}
 P reference_order;J captured=J::array();std::map<int,int> captured_counts;
 std::chrono::steady_clock::time_point start=std::chrono::steady_clock::now();double seconds=900;std::size_t maxmemo=5000000;int U=0;P best;
 std::size_t max_bounds_cache=5000000;
 explicit Engine(Instance i):model(std::move(i)){}
 double elapsed()const{return std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();}
 void check_time()const{if(elapsed()>=seconds)throw Limit("TIME_LIMIT");}
 void check(){check_time();if(memo.size()>=maxmemo)throw Limit("MEMORY_LIMIT");}
 std::pair<int,std::vector<std::tuple<int,int,int>>> mst(const P&p,const P&omega){
  if(!model.pair_unions.empty()){
   ++mst_evals;
   const std::size_t count=p.size()+omega.size();
   if(count<2)return {0,{}};
   // Prefix positions are nonnegative. -1 marks an eligible remaining job.
   P positions(model.in.n,-2);
   for(std::size_t i=0;i<p.size();++i)positions[p[i]]=static_cast<int>(i);
   for(int job:omega)positions[job]=-1;
   P parent(model.in.n);
   std::iota(parent.begin(),parent.end(),0);
   auto root=[&](int x){while(parent[x]!=x)x=parent[x];return x;};
   std::vector<std::tuple<int,int,int>> chosen;
   chosen.reserve(count-1);
   int weight=0;
   std::size_t scanned=0;
   for(auto [w,u,v]:model.sorted_edges){
    if((scanned++&255)==0)check_time();
    if(positions[u]==-2||positions[v]==-2)continue;
    if(positions[u]>=0&&positions[v]>=0&&std::abs(positions[u]-positions[v])!=1)continue;
    const int a=root(u),b=root(v);
    if(a==b)continue;
    parent[a]=b;
    weight+=w;
    chosen.emplace_back(w,u,v);
    if(chosen.size()==count-1)return {weight,std::move(chosen)};
   }
   throw std::logic_error("disconnected MST");
  }
  ++mst_evals;P vertices=p;vertices.insert(vertices.end(),omega.begin(),omega.end());if(vertices.size()<2)return {0,{}};std::map<int,int> pos;for(int k=0;k<int(p.size());++k)pos[p[k]]=k;
  std::vector<std::tuple<int,int,int>> edges,chosen;for(int u:vertices){check_time();for(int v:vertices)if(u<v){if(pos.count(u)&&pos.count(v)&&std::abs(pos[u]-pos[v])!=1)continue;edges.emplace_back(std::max(0,model.union_size(u,v)-model.in.c),u,v);}}std::sort(edges.begin(),edges.end());check_time();P parent(model.in.n);std::iota(parent.begin(),parent.end(),0);auto root=[&](int x){while(parent[x]!=x)x=parent[x];return x;};int weight=0;for(auto [w,u,v]:edges){int a=root(u),b=root(v);if(a!=b){parent[a]=b;weight+=w;chosen.emplace_back(w,u,v);}}if(chosen.size()+1!=vertices.size())throw std::logic_error("disconnected MST");return {weight,chosen};
 }
 int l3(const P&p,int cutoff=std::numeric_limits<int>::max()){P omega=model.rest(p);int best=0;for(;;){auto [w,tree]=mst(p,omega);best=std::max(best,w);if(best>=cutoff||omega.empty())break;if(tree.empty()){omega.erase(omega.begin());continue;}int star=std::numeric_limits<int>::max();for(auto [v,a,b]:tree)if(std::find(omega.begin(),omega.end(),a)!=omega.end()||std::find(omega.begin(),omega.end(),b)!=omega.end())star=std::min(star,v);int chosen=omega.front(),delta=-1;for(int j:omega){int d=0;for(auto [v,a,b]:tree)if(v==star&&(a==j||b==j))++d;if(d>delta){delta=d;chosen=j;}}omega.erase(std::find(omega.begin(),omega.end(),chosen));}return best;}
 std::vector<int> bounds(const P&p){
  bound_calls=add(bound_calls,1);check();auto it=bounds_cache.find(p);if(it!=bounds_cache.end()){++cache_hits;bound_cache_hits=add(bound_cache_hits,1);return it->second;}++bound_evals;int z=model.iga(p),c=model.in.c;S used=model.used(p);int one=z+std::min(sz(minus(model.all,used)),std::max(0,sz(model.all)-c)),two=z;P rem=model.rest(p);std::vector<P> subsets(1);for(int j:rem)subsets.push_back({j});for(std::size_t a=0;a<rem.size();++a)for(std::size_t b=a+1;b<rem.size();++b)subsets.push_back({rem[a],rem[b]});
  for(int pivot=0;pivot<int(p.size());++pivot){check_time();S left,right;for(int k=0;k<=pivot;++k)left=join(left,model.tools[p[k]]);for(int k=pivot;k<int(p.size());++k)right=join(right,model.tools[p[k]]);int gamma=std::max(0,sz(minus(meet(left,right),model.tools[p[pivot]]))-(z-sz(used)+c));std::size_t checked=0;for(const auto& omega:subsets){if((checked++&255)==0)check_time();int minimum=std::numeric_limits<int>::max();for(unsigned mask=0;mask<(1u<<omega.size());++mask){S a,b;for(unsigned k=0;k<omega.size();++k){if(mask&(1u<<k))a=join(a,model.tools[omega[k]]);else b=join(b,model.tools[omega[k]]);}minimum=std::min(minimum,sz(minus(meet(a,right),left))+sz(minus(meet(b,left),right))+sz(minus(meet(a,b),used)));}two=std::max(two,z+std::max(0,sz(model.tools[p[pivot]])+minimum+gamma-c));}}
  int three=l3(p);std::vector<int> r={one,two,three,std::max({one,two,three})};
  if(bounds_cache.size()<std::min(maxmemo,max_bounds_cache))bounds_cache.emplace(p,r);
  return r;
 }
 int l4(const P&p){if(p.empty())return std::max(0,sz(model.all)-model.in.c);int z=model.ktns(p).first;S a=model.tools[p.back()];for(int j:model.rest(p))a=join(a,model.tools[j]);S used=model.used(p);int s=sz(meet(used,a))+std::max(model.in.c-sz(used),0);return z+sz(a)-std::min(model.in.c,s);}
 bool dominated(const P&p,const std::vector<S>&m,bool five=true,bool six=true){if(p.size()<2)return false;if(five&&m[m.size()-2]==m.back()&&p[p.size()-2]>p.back()){++dom5;return true;}if(six)for(int k=1;k<int(p.size());++k){S suffix;for(int j=k;j<int(p.size());++j)suffix=join(suffix,model.tools[p[j]]);if(p[k-1]>p[k]&&subset(model.tools[p[k-1]],m[k])&&subset(model.tools[p[k-1]],suffix)){++dom6;return true;}}return false;}
 static P insert(P p,int j,int pos){p.insert(p.begin()+pos,j);return p;}
 U64 value(const P&p,bool optimal,bool usememo=true){if(profile_pi_continuations)pi_value_calls=add(pi_value_calls,1);check();if(usememo){auto it=memo.find(p);if(it!=memo.end()){++cache_hits;if(profile_pi_continuations)pi_value_cache_hits=add(pi_value_cache_hits,1);return note_pi_value(it->second);}}U64 v=1;if(int(p.size())<model.in.n&&bounds(p)[3]<U){P remaining=optimal?model.rest(p):P{model.job(p)};U64 minimum=std::numeric_limits<U64>::max();std::vector<std::pair<int,U64>> q;for(int j:remaining){U64 cost=1;for(int pos=0;pos<=int(p.size());++pos)cost=add(cost,value(insert(p,j,pos),optimal,usememo));q.emplace_back(j,cost);minimum=std::min(minimum,cost);}v=minimum;if(optimal){if(!labels.count(p)&&labels.size()>=maxmemo)throw Limit("MEMORY_LIMIT");labels[p]=std::move(q);}}if(usememo){if(!memo.count(p)&&memo.size()>=maxmemo)throw Limit("MEMORY_LIMIT");memo[p]=v;}return note_pi_value(v);}
 void capture(const P&p,U64 node_limit=30000){check();if(nodes>=node_limit)throw Limit("NODE_LIMIT");++nodes;if(int(p.size())==model.in.n)return;auto b=bounds(p);if(b[3]>=U)return;int remaining=model.in.n-int(p.size());if((remaining==9||remaining==10)&&captured_counts[remaining]<100){captured.a.push_back(J::object({{"prefix",diagnostic_json::ints(p)},{"remaining_n",remaining},{"visit_index",nodes},{"bounds",diagnostic_json::ints(b)}}));++captured_counts[remaining];}int j=model.job(p);for(int k=0;k<=int(p.size());++k)capture(insert(p,j,k),node_limit);}
 void dfs(const P&p,const std::string& mode,bool freeze=false,bool dominance=true){check();if(reference_order.empty())reference_order=best;nodes=add(nodes,1);if(int(p.size())==model.in.n){int z=model.iga(p);if(!freeze&&z<U){best=p;U=z;}return;}bool pe=mode=="paper_pe",h=mode=="paper_pi_h";const int lower=pe?l4(p):bounds(p)[3];if(lower>=U){++prunes;return;}auto km=model.ktns(p);if(pe&&dominance&&dominated(p,km.second))return;
  if(h){for(int k=1;k<int(p.size());++k)if(p[k-1]>p[k]&&subset(model.tools[p[k-1]],km.second[k])){++heuristic_fathoms;return;}P complete=p;bool covered=true;for(int j:model.rest(p)){int where=-1;for(int k=0;k<int(p.size());++k)if(subset(model.tools[j],km.second[k])){where=int(std::find(complete.begin(),complete.end(),p[k])-complete.begin())+1;break;}if(where<0){covered=false;break;}complete=insert(complete,j,where);}if(covered){int z=model.iga(complete);if(z<U){best=complete;U=z;}++prunes;return;}}
  if(pe){P order=reference_order.empty()?model.rest(p):reference_order;
   if(pe_student_first && p.size()+1<order.size()){
    order.erase(std::remove_if(order.begin(),order.end(),[&](int j){return std::find(p.begin(),p.end(),j)!=p.end();}),order.end());
    if(order.size()>1){
     const auto first=std::find(order.begin(),order.end(),pe_student_first(model,p,order,lower,U));
     if(first==order.end())throw std::logic_error("PE student chose an illegal child");
     check_time();
     std::rotate(order.begin(),first,std::next(first));
    }
   }
   for(int j:order)if(std::find(p.begin(),p.end(),j)==p.end()){P child=p;child.push_back(j);dfs(child,mode,freeze,dominance);}
  }
  else{int j=student_job?student_job(model,p):model.job(p);if(j<0||j>=model.in.n||std::find(p.begin(),p.end(),j)!=p.end())throw std::logic_error("PI student chose an illegal job");check_time();++job_selection_count;P positions(p.size()+1);std::iota(positions.begin(),positions.end(),0);if(h){int chosen=0,score=std::numeric_limits<int>::max();for(int k:positions){S left=k?km.second[k-1]:model.all,right=k<int(p.size())?km.second[k]:model.all;int s=std::min(sz(join(left,model.tools[j])),sz(join(right,model.tools[j])));if(s<score){score=s;chosen=k;}}std::rotate(positions.begin(),std::find(positions.begin(),positions.end(),chosen),std::find(positions.begin(),positions.end(),chosen)+1);}for(int k:positions)dfs(insert(p,j,k),mode,freeze,dominance);}
 }
};
}

// fingerprint regression fixture
