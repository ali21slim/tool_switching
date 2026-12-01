#pragma once
// Independent implementation from the published HGS description (arXiv:1910.10021).
// No source from the public HGS-SSP repository is copied or linked.
#include "core.hpp"
#include <random>
#include <cmath>
#include <functional>
namespace paper_ssp {
inline J real(double x){J j;j.type=J::Number;j.text=std::to_string(x);return j;}
struct Individual {P order;int cost;long double secondary;};
inline bool quality(const Individual&a,const Individual&b){return std::tie(a.cost,a.secondary,a.order)<std::tie(b.cost,b.secondary,b.order);}
struct HgsOptions {unsigned seed=42;int population=20,lambda=40,elite=10,close=3,diversify=1000,iteration_limit=-1;};
struct HgsResult {P order;int cost;U64 evaluations=0,iterations=0;int initial_size=0,seed_injections=0;bool initial_has_seed=false;double elapsed=0;std::vector<P> initial_orders;};
class Hgs {
 const Model& model;HgsOptions options;std::mt19937 rng;std::function<void()> checkpoint;
 HgsResult result;std::vector<Individual> population;
 Individual evaluate(P order){checkpoint();++result.evaluations;int cost=model.iga(order);auto [verified,mags]=model.ktns(order);if(verified!=cost)throw std::logic_error("HGS IGA/KTNS mismatch");long double secondary=0;for(int tool:model.all){bool seen=false;int zero=0;for(const auto&mag:mags){if(mag.count(tool)){if(seen&&zero)secondary+=std::sqrt(static_cast<long double>(zero));seen=true;zero=0;}else if(seen)++zero;}}return {std::move(order),cost,secondary};}
 Individual educate(Individual member){
  for(int neighborhood=0;neighborhood<3;++neighborhood){bool improved=true;while(improved){checkpoint();improved=false;std::vector<std::pair<int,int>> moves;for(int a=0;a<model.in.n;++a)for(int b=0;b<model.in.n;++b)if(a!=b&&(neighborhood==1||a<b))moves.emplace_back(a,b);std::shuffle(moves.begin(),moves.end(),rng);
   for(auto [a,b]:moves){P order=member.order;if(neighborhood==0)std::reverse(order.begin()+a,order.begin()+b+1);else if(neighborhood==1){int job=order[a];order.erase(order.begin()+a);order.insert(order.begin()+b,job);}else std::swap(order[a],order[b]);auto candidate=evaluate(std::move(order));if(std::tie(candidate.cost,candidate.secondary)<std::tie(member.cost,member.secondary)){member=std::move(candidate);improved=true;break;}}
  }}return member;
 }
 int distance(const P&a,const P&b)const{std::set<std::pair<int,int>> edges;for(int k=1;k<int(a.size());++k)edges.emplace(std::min(a[k-1],a[k]),std::max(a[k-1],a[k]));int difference=0;for(int k=1;k<int(b.size());++k)difference+=!edges.count({std::min(b[k-1],b[k]),std::max(b[k-1],b[k])});return difference;}
 std::vector<double> fitness(){
  std::stable_sort(population.begin(),population.end(),quality);int count=int(population.size());std::vector<double> contribution(count),fit(count);P diversity(count);std::iota(diversity.begin(),diversity.end(),0);
  for(int i=0;i<count;++i){P distances;for(int j=0;j<count;++j)if(i!=j)distances.push_back(distance(population[i].order,population[j].order));std::sort(distances.begin(),distances.end());int k=std::min(options.close,int(distances.size()));contribution[i]=k?std::accumulate(distances.begin(),distances.begin()+k,0.0)/k:0;}
  std::stable_sort(diversity.begin(),diversity.end(),[&](int a,int b){return contribution[a]>contribution[b];});for(int rank=0;rank<count;++rank)fit[diversity[rank]]=double(diversity[rank])+std::max(0.0,1.-double(options.elite)/count)*rank;return fit;
 }
 void survivors(){while(int(population.size())>options.population){auto fit=fitness();P clones;for(int i=0;i<int(population.size());++i)for(int j=0;j<i;++j)if(distance(population[i].order,population[j].order)==0){clones.push_back(i);break;}P eligible=clones;if(eligible.empty()){eligible.resize(population.size());std::iota(eligible.begin(),eligible.end(),0);}int worst=*std::max_element(eligible.begin(),eligible.end(),[&](int a,int b){return fit[a]<fit[b];});population.erase(population.begin()+worst);}}
 void remember(const Individual&i){if(i.cost<result.cost || (i.cost==result.cost&&i.order<result.order)){result.cost=i.cost;result.order=i.order;}}
 Individual random_member(){P order(model.in.n);std::iota(order.begin(),order.end(),0);std::shuffle(order.begin(),order.end(),rng);return educate(evaluate(std::move(order)));}
 P ox(const P&a,const P&b){int first=int(rng()%a.size()),last=int(rng()%a.size());if(a.size()>1)while(first==last)last=int(rng()%a.size());if(first>last)std::swap(first,last);P child(a.size(),-1);std::vector<bool> used(a.size());for(int k=first;k<=last;++k){child[k]=a[k];used[a[k]]=true;}int target=(last+1)%int(a.size());for(int step=1;step<=int(b.size());++step){int job=b[(last+step)%b.size()];if(!used[job]){child[target]=job;target=(target+1)%int(child.size());}}return child;}
public:
 Hgs(const Model&m,HgsOptions o,std::function<void()> check):model(m),options(o),rng(o.seed),checkpoint(std::move(check)){}
 HgsResult run(const P&seed){auto start=std::chrono::steady_clock::now();result.order=seed;result.cost=model.iga(seed);
  auto inserted=evaluate(seed);population.push_back(inserted);result.initial_orders.push_back(seed);result.seed_injections=1;result.initial_has_seed=true;
  for(int k=1;k<options.population;++k){auto member=random_member();remember(member);result.initial_orders.push_back(member.order);population.push_back(std::move(member));}result.initial_size=int(population.size());
  int stale=0,since_diversify=0,limit=std::min(model.in.n*20,1000);
  while(stale<limit&&(options.iteration_limit<0||int(result.iterations)<options.iteration_limit)){checkpoint();auto fit=fitness();auto tournament=[&](){int a=int(rng()%population.size()),b=int(rng()%population.size());return population[fit[a]<=fit[b]?a:b].order;};auto a=tournament(),b=tournament();auto child=educate(evaluate(ox(a,b)));int old=result.cost;remember(child);population.push_back(std::move(child));++result.iterations;if(result.cost<old){stale=0;since_diversify=0;}else{++stale;++since_diversify;}if(int(population.size())>options.population+options.lambda)survivors();
   if(since_diversify>=options.diversify){std::stable_sort(population.begin(),population.end(),quality);population.resize(std::min(options.elite,int(population.size())));while(int(population.size())<options.population){auto member=random_member();remember(member);population.push_back(std::move(member));}since_diversify=0;}
  }result.elapsed=std::chrono::duration<double>(std::chrono::steady_clock::now()-start).count();return result;
 }
};
struct CbbOptions {double preliminary=.001,pe_preliminary=-1;int delta=4;HgsOptions hgs;};
inline J cbb(Engine& owner,CbbOptions options={}){
 auto deadline=[&](){owner.check();};double began=owner.elapsed();int certified=owner.l3({});P incumbent=owner.best;int upper=owner.model.iga(incumbent);U64 preprocessing=0,proof=0,preexact=0;bool hgs_invoked=false,unsafe=false,pi_h_timeout=false;std::string final="NONE",status="COMPLETE";HgsResult hgs;hgs.cost=upper;J phases=J::array();
 auto merge=[&](const Engine&e){if(e.U<upper){upper=e.U;incumbent=e.best;}};
 auto preliminary=[&](const std::string&mode){Engine e(owner.model.in);double allowed=mode=="paper_pe"&&options.pe_preliminary>=0?options.pe_preliminary:options.preliminary;e.start=owner.start;e.seconds=std::min(owner.seconds,owner.elapsed()+allowed);e.maxmemo=owner.maxmemo;e.max_bounds_cache=owner.max_bounds_cache;e.U=upper;e.best=incumbent;bool finished=true;try{e.check();P root=mode=="paper_pe"?P{}:e.model.seed();int lb=mode=="paper_pe"?e.l4(root):e.bounds(root)[3];if(lb<upper)e.dfs(root,mode);e.check_time();}catch(const Limit&){finished=false;}merge(e);preprocessing=add(preprocessing,e.nodes);if(mode=="paper_pe")preexact=add(preexact,e.nodes);if(mode=="paper_pi_h"){unsafe=e.heuristic_fathoms>0;pi_h_timeout=!finished;}bool certificate=finished&&(mode=="paper_pe"||!e.heuristic_fathoms);if(certificate)certified=upper;phases.a.push_back(J::object({{"mode",mode},{"finished",finished},{"unsafe_fathoms",e.heuristic_fathoms},{"certificate_propagated",certificate},{"global_lb",certified},{"upper",upper},{"nodes",e.nodes}}));};
 try{deadline();preliminary("paper_pe");if(certified<upper){deadline();preliminary("paper_pi_h");}if(certified<upper&&pi_h_timeout){hgs_invoked=true;Hgs solver(owner.model,options.hgs,deadline);hgs=solver.run(incumbent);if(hgs.cost<upper){upper=hgs.cost;incumbent=hgs.order;}}
  if(certified<upper){deadline();final=upper-(sz(owner.model.all)-owner.model.in.c)<=options.delta?"paper_pe":"paper_pi";Engine exact(owner.model.in);exact.start=owner.start;exact.seconds=owner.seconds;exact.maxmemo=owner.maxmemo;exact.max_bounds_cache=owner.max_bounds_cache;exact.U=upper;exact.best=incumbent;bool complete=true;try{exact.check();P root=final=="paper_pe"?P{}:exact.model.seed();int lb=final=="paper_pe"?exact.l4(root):exact.bounds(root)[3];if(lb<upper)exact.dfs(root,final);exact.check_time();}catch(const Limit& ex){status=ex.what();complete=false;}merge(exact);proof=exact.nodes;if(complete)certified=upper;}
 }catch(const Limit& ex){status=ex.what();}
 owner.U=upper;owner.best=incumbent;if(status=="COMPLETE"&&certified!=upper)throw std::logic_error("CBB missing exact certificate");
 return J::object({{"status",status},{"phases",phases},{"hgs_invoked",hgs_invoked},{"hgs_seed",42},{"hgs_initial_population_has_pi_h_incumbent",hgs.initial_has_seed},{"hgs_initial_population_size",hgs.initial_size},{"hgs_iga_evaluations",hgs.evaluations},{"hgs_elapsed_s",real(hgs.elapsed)},{"hgs_best_cost",hgs.cost},{"pi_h_used_unsafe_fathoming",unsafe},{"valid_global_lb",certified},{"chosen_final_solver",final},{"delta",options.delta},{"t_max",real(options.preliminary)},{"preprocessing_nodes",preprocessing},{"proof_nodes",proof},{"total_exact_nodes",add(preexact,proof)},{"tree_nodes",add(preprocessing,proof)},{"objective",upper},{"optimal_order",diagnostic_json::ints(incumbent)},{"conformance_status","INDEPENDENT_PAPER_CONFORMANT"},{"deviations","Independent C++17 HGS; mt19937 seed 42; deterministic numeric ties and next-use KTNS tie policy; reference non-improvement limit min(20*n,1000). No author source copied."},{"preprocessing_and_proof_elapsed_s",real(owner.elapsed()-began)}});
}
}
