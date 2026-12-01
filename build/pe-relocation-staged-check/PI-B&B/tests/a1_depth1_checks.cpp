// A1-only independent, nonmemoized PI DFS checks. No production solver edits.
#include "paper_ssp/depth1.hpp"
#include <functional>
#include <iostream>
#include <random>
using namespace paper_ssp;
int main() { try {
  std::mt19937 rng(4902026); J cases=J::array(); bool ties=false,disagreement=false;
  for(int trial=0;trial<1000 && (cases.a.size()<6 || !ties || !disagreement);++trial) {
    int n=6+trial%2,m=7,c=3;
    Instance in{n,m,c,std::vector<std::vector<int>>(n,std::vector<int>(m))};
    for(auto& row:in.requirements){int k=2+int(rng()%2);while(k){int t=int(rng()%m);if(!row[t]){row[t]=1;--k;}}}
    Engine plain(in); plain.seconds=60; P order(n);std::iota(order.begin(),order.end(),0);int optimum=100000;
    do{optimum=std::min(optimum,plain.model.iga(order));}while(std::next_permutation(order.begin(),order.end()));
    plain.U=optimum; P root=plain.model.seed(); if(plain.bounds(root)[3]>=optimum)continue;
    std::function<U64(const P&)> dfs=[&](const P&p)->U64 {
      if(int(p.size())==n || plain.bounds(p)[3]>=optimum)return 1;
      U64 v=1;int j=plain.model.job(p);for(int k=0;k<=int(p.size());++k)v=add(v,dfs(Engine::insert(p,j,k)));return v;
    };
    std::vector<std::pair<int,U64>> q;
    for(int j:plain.model.rest(root)){U64 v=1;for(int k=0;k<=int(root.size());++k)v=add(v,dfs(Engine::insert(root,j,k)));q.emplace_back(j,v);}
    auto expected=depth1::choose(q,plain.model.job(root));
    depth1::Context native(in,root,optimum,"A1_tiny","A1_tiny","pi_depth1_q1",60,10000000);auto result=native.run();
    if(!result.at("complete").b() || result.at("root_decision").dump()!=depth1::decision_json(expected).dump() || expected.baseline!=dfs(root))throw std::logic_error("A1 independent Q1 mismatch");
    if(plain.memo.size()!=0)throw std::logic_error("Independent DFS used B memoization");
    bool tied=expected.ties.size()>1, different=expected.chosen!=expected.pi;
    if(cases.a.size()<6 || (tied&&!ties) || (different&&!disagreement)) {
      J jobs=J::array();for(auto&row:in.requirements)jobs.a.push_back(diagnostic_json::ints(row));
      cases.a.push_back(J::object({{"trial",trial},{"n",n},{"m",m},{"c",c},{"requirements",jobs},{"U",optimum},{"prefix",diagnostic_json::ints(root)},{"plain_B",expected.baseline},{"decision",depth1::decision_json(expected)},{"plain_B_memo_entries",U64(plain.memo.size())}}));
      ties=ties||tied;disagreement=disagreement||different;
    }
  }
  if(cases.a.size()<6 || !ties || !disagreement)throw std::logic_error("Insufficient independent tiny coverage");
  std::cout<<J::object({{"passed",true},{"nonmemoized_PI_DFS",true},{"ties",ties},{"PI_disagreement",disagreement},{"cases",cases}}).dump()<<'\n';return 0;
} catch(const std::exception&ex){std::cerr<<ex.what()<<'\n';return 1;} }
