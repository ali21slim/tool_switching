#include "paper_ssp/online_depth1.hpp"
#include "paper_ssp/targeted_rollout.hpp"
#include <iostream>
#include <random>
using namespace paper_ssp;
void need(bool ok){if(!ok)throw std::runtime_error("online correctness assertion failed");}
void check_optimized_objective() {
 std::mt19937 rng(42);
 for (int trial=0;trial<80;++trial) {
  const int n=2+int(rng()%24),m=1+int(rng()%125),c=1+int(rng()%m);
  Instance instance{n,m,c,{}};
  P tools(m);
  std::iota(tools.begin(),tools.end(),0);
  for (int job=0;job<n;++job) {
   std::shuffle(tools.begin(),tools.end(),rng);
   P row(m);
   const int count=trial%5==0?c:int(rng()%(c+1));
   for (int i=0;i<count;++i) row[tools[i]]=1;
   instance.requirements.push_back(std::move(row));
  }
  Engine engine(std::move(instance));
  targeted_depth1::Rollout rollout(engine);
  P order(n);
  std::iota(order.begin(),order.end(),0);
  for (int sample=0;sample<32;++sample) {
   std::shuffle(order.begin(),order.end(),rng);
   const P prefix(order.begin(),order.begin()+rng()%(n+1));
   need(rollout.objective(prefix)==engine.model.iga(prefix));
  }
 }
}
int main(){try{
 check_optimized_objective();
 std::mt19937 rng(4902026);int vectors=0,improved=0,censored=0;S sizes;
 for(int trial=0;trial<30;++trial){
  Instance in;in.n=6;in.m=7;in.c=3;
  for(int j=0;j<in.n;++j){P row(in.m,0),tools(in.m);std::iota(tools.begin(),tools.end(),0);std::shuffle(tools.begin(),tools.end(),rng);for(int k=0;k<3;++k)row[tools[k]]=1;in.requirements.push_back(row);}
  online_depth1::Context c(in);auto best=c.actual.best;int u=c.actual.U;
  c.emit=[&](const J&r){need(!r.at("fallback").b());sizes.insert(r.at("remaining_n").i());++vectors;
   auto p=diagnostic_json::ints(r.at("prefix"));
   Engine optimized(in);optimized.U=r.at("U").i();optimized.best=diagnostic_json::ints(r.at("incumbent_solution"));
   targeted_depth1::Rollout rollout(optimized);
   for(auto&q:r.at("Q1").a){Engine independent(in);independent.U=r.at("U").i();independent.best=diagnostic_json::ints(r.at("incumbent_solution"));
    const int job=q.at("job").i();independent.nodes=1;for(int k=0;k<=int(p.size());++k)independent.dfs(Engine::insert(p,job,k),"paper_pi");need(independent.nodes==q.at("Q1").u());
    need(rollout.count(p,job)==independent.nodes&&optimized.U==independent.U&&optimized.best==independent.best);}
   need(optimized.bounds_cache.empty());
   online_depth1::Context repeat(in);repeat.actual.U=r.at("U").i();repeat.actual.best=diagnostic_json::ints(r.at("incumbent_solution"));auto snapshot=repeat.actual.best;int saved=repeat.actual.U;
   auto other=repeat.select(p);need(other.at("Q1").dump()==r.at("Q1").dump());need(other.at("selected_job").dump()==r.at("selected_job").dump());need(other.at("minimizing_jobs").dump()==r.at("minimizing_jobs").dump());need(repeat.actual.U==saved&&repeat.actual.best==snapshot);
  };
  auto result=c.run();need(result.at("complete").b());improved+=c.changes;
  Engine pi(in);pi.U=u;pi.best=best;auto root=pi.model.seed();if(pi.bounds(root)[3]<pi.U)pi.dfs(root,"paper_pi");need(pi.U==c.actual.U);
  int exhaustive=100;P perm=best;do{exhaustive=std::min(exhaustive,pi.model.iga(perm));}while(std::next_permutation(perm.begin(),perm.end()));need(exhaustive==c.actual.U);
  need(c.changes==c.improvements.a.size());for(auto&change:c.improvements.a)need(pi.model.iga(diagnostic_json::ints(change.at("solution")))==change.at("after").i());
  online_depth1::Context timeout(in);timeout.options.small_cap=0;timeout.emit=[&](const J&r){++censored;need(r.at("fallback").b()&&!r.o.count("Q1")&&r.at("PI_job").i()==r.at("selected_job").i());};
  auto t=timeout.run();need(t.at("complete").b()&&timeout.actual.U==pi.U&&timeout.actual.nodes==pi.nodes);
 }
 // Exercise the exact set fallback with more than 64 used tools.
 Instance wide{6,72,18,{}};
 for(int j=0;j<wide.n;++j){
  P row(wide.m,0);
  for(int t=0;t<wide.c;++t)row[(13*j+t)%wide.m]=1;
  wide.requirements.push_back(row);
 }
 online_depth1::Context wide_context(wide);
 const auto prefix=wide_context.actual.model.seed();
 try{
  wide_context.actual.model.prepare_pair_costs([checks=0]() mutable {
   if(++checks==3)throw Limit("TIME_LIMIT");
  });
  need(false);
 }catch(const Limit& ex){need(std::string(ex.what())=="TIME_LIMIT");}
 need(wide_context.actual.model.pair_unions.empty()&&wide_context.actual.model.sorted_edges.empty());
 const auto remaining=wide_context.actual.model.rest(prefix);
 const auto expected_mst=wide_context.actual.mst(prefix,remaining);
 const auto result=wide_context.select(prefix);
 need(result.at("status").s()=="COMPLETE");
 targeted_depth1::Rollout wide_rollout(wide_context.actual);
 need(wide_context.actual.mst(prefix,remaining)==expected_mst);
 for(const auto& q:result.at("Q1").a)need(wide_rollout.count(prefix,q.at("job").i())==q.at("Q1").u());
 wide_context.actual.seconds=0;
 try{wide_rollout.count(prefix,result.at("PI_job").i());need(false);}
 catch(const Limit& ex){need(std::string(ex.what())=="TIME_LIMIT");}
 need(vectors>0&&sizes.size()>1&&*sizes.begin()<7&&improved>0&&censored>0);
 need(depth1::choose({{1,5},{2,5}},2).chosen==2);need(depth1::choose({{1,5},{2,6},{3,5}},2).chosen==1);
 std::cout<<J::object({{"passed",true},{"verified_vectors",vectors},{"forced_censored",censored},{"incumbent_improvements",improved},{"remaining_sizes",diagnostic_json::ints(P(sizes.begin(),sizes.end()))}}).dump()<<'\n';return 0;
 }catch(const std::exception&ex){std::cerr<<ex.what()<<'\n';return 1;}}
