#include "magazine_search.hpp"
#include "initial_solution.hpp"
#include "ktns.hpp"
#include <algorithm>
#include <iostream>
#include <numeric>
#include <random>
#include <set>

void check(bool,const char*);
Instance random_instance(std::mt19937&,int);
using namespace magazine_detail;

namespace {
void valid(const Instance& in,const InitializerResult& r) {
    auto p=r.returned_permutation; std::sort(p.begin(),p.end());
    std::vector<int> expected(in.n); std::iota(expected.begin(),expected.end(),0);
    check(p==expected,"initializer permutation membership");
    check(ktns_cost(in,r.returned_permutation)==r.returned_U && r.returned_U<=r.baseline_U,"initializer fallback/objective");
    check(ktns_cost(in,r.method_best_permutation)==r.method_refined_U && r.method_refined_U<=r.method_raw_U,"initializer refinement");
    check(r.popped_states==r.expansions && r.expansions<=3000 && r.maximum_frontier_size<=256,"initializer limits");
    check(r.completion_elapsed_ms<=r.search_elapsed_ms,"completion timing");
}
// Frozen original initializer, to verify the extraction independently.
std::vector<int> original(const Instance& in) {
    std::vector<int> p; std::vector<bool> used(in.n,false);
    while(int(p.size())<in.n) {
        int best=-1,cost=1000000000;
        for(int j=0;j<in.n;++j) if(!used[j]) {
            auto q=p; q.push_back(j); int value=ktns_cost(in,q);
            if(value<cost) { best=j; cost=value; }
        }
        p.push_back(best); used[best]=true;
    }
    int cost=ktns_cost(in,p);
    for(int accepted=0;accepted<3;++accepted) {
        bool improved=false;
        for(int a=0;a<in.n && !improved;++a) for(int b=0;b<in.n;++b) {
            auto q=p; int j=q[a]; q.erase(q.begin()+a); q.insert(q.begin()+b,j);
            int value=ktns_cost(in,q);
            if(value<cost) { p=q; cost=value; improved=true; break; }
        }
        if(!improved) break;
    }
    return p;
}
}
void test_initializer() {
    State shallow,deep,cheaper;
    shallow.g=deep.g=2; cheaper.g=1;
    shallow.order={0}; deep.order={0,1}; cheaper.order={2};
    shallow.visited="100"; deep.visited="110"; cheaper.visited="001";
    shallow.magazine=deep.magazine=cheaper.magazine="10";
    deep.h=99;
    check(ranked_before(deep,shallow,false) && ranked_before(cheaper,deep,false),"Dijkstra g/depth priority");
    InitializerResult counters; std::vector<State> frontier{shallow,deep,cheaper};
    rank_frontier(frontier,false,2,counters);
    check(frontier.size()==2 && frontier[0].g==1 && frontier[1].order.size()==2 && counters.discarded_frontier_states==1,"truncation ranking");
    State other=shallow; other.magazine="01"; State lower=shallow; lower.g=0;
    State lexical=shallow; lexical.order={2};
    frontier={shallow,other,lower,lexical}; rank_frontier(frontier,false,256,counters);
    check(frontier.size()==2 && frontier[0].g==0,"dedup magazine key/lower g");
    frontier={shallow,lexical}; rank_frontier(frontier,false,256,counters);
    check(frontier.size()==1 && frontier[0].order==shallow.order,"dedup equal g lex order");
    std::vector<bool> milestones(20,false); std::vector<int> triggered;
    for(int e=1;e<=3000;++e) if(completion_due(e,e==2?5:e==100?10:1,100,milestones)) triggered.push_back(e);
    check(triggered.size()==32 && triggered[0]==1 && triggered[1]==2 && triggered[2]==100 && triggered.back()==3000,"completion schedule/overlap");
    check(!completion_due(7,5,100,milestones),"milestone repeated");
    InitializerResult candidate;
    check(consider_candidate(candidate,{1,0},4,"anytime"),"first incumbent");
    check(!consider_candidate(candidate,{0,1},4,"goal") && candidate.method_best_source=="anytime" && candidate.method_best_permutation==std::vector<int>({1,0}),"user equal-cost first source");
    check(consider_candidate(candidate,{0,1},3,"terminal"),"strict improvement");
    frontier.clear();
    for(int i=0;i<10;++i) { State s; s.order={i}; s.g=i; frontier.push_back(s); }
    auto terminal=terminal_states(frontier);
    check(terminal.size()==4 && terminal.back().order==std::vector<int>({3}),"terminal independent selection no refill");
    auto retained=candidate.method_best_permutation;
    rank_frontier(frontier,false,1,candidate);
    check(candidate.method_best_permutation==retained,"best ever survives truncation");

    Instance eviction{4,4,2,{{1,1,0,0},{0,0,1,0},{0,1,0,0},{0,0,0,1}}};
    auto seeds=initial_states(eviction);
    auto first=*std::find_if(seeds.begin(),seeds.end(),[](const State& s){return s.order==std::vector<int>({0});});
    std::vector<std::vector<int>> req={{0,1},{2},{1},{3}};
    auto children=successors(eviction,req,first,1,3);
    check(children.size()==2 && children[0].magazine!=children[1].magazine,"distinct legal eviction proposals");
    for(const auto& s:children) check(s.g==1 && s.magazine[2] && std::count(s.magazine.begin(),s.magazine.end(),char(1))==2,"transition insertion/count");
    check(successors(eviction,req,first,1,1).size()==1,"eviction limit");

    std::vector<Instance> fixed={
        {1,3,2,{{0,0,0}}}, {3,3,3,{{1,0,0},{0,1,0},{0,0,0}}},
        {6,2,1,{{1,0},{1,0},{0,0},{1,0},{0,1},{0,1}}}, eviction};
    Instance wide{71,70,70,std::vector<std::vector<int>>(71,std::vector<int>(70,0))};
    wide.requirements[70][69]=1;
    fixed.push_back(wide);
    for(const auto& in:fixed) for(const auto& method:{"dijkstra","astar","hybrid"}) {
        InitializerOptions o; o.method=method; o.max_expansions=20; o.frontier_cap=16; o.hybrid_warmup_expansions=3;
        auto a=run_initializer(in,o),b=run_initializer(in,o); valid(in,a);
        check(a.returned_permutation==b.returned_permutation && a.method_best_permutation==b.method_best_permutation &&
              a.expansions==b.expansions && a.generated_successors==b.generated_successors && a.goal_states_found==b.goal_states_found &&
              a.anytime_greedy_completions==b.anytime_greedy_completions && a.method_best_source==b.method_best_source &&
              a.deduplicated_states==b.deduplicated_states && a.discarded_frontier_states==b.discarded_frontier_states,"initializer determinism");
        check((a.hybrid_switched_at_expansion==3)==(o.method=="hybrid" && a.expansions>=3),"hybrid warmup");
        if(in.n==1) check(a.goal_states_found==1 && a.expansions==0 && a.anytime_greedy_completions==0,"one job goal");
        else check(a.anytime_greedy_completions>=1,"first anytime completion");
        auto prefix=std::vector<int>{in.n-1}; auto p=greedy_complete(in,prefix);
        check(p.front()==in.n-1 && p.size()==static_cast<std::size_t>(in.n),"rollout preserves prefix");
    }
    std::mt19937 rng(20261030);
    for(int i=0;i<30;++i) {
        auto in=random_instance(rng,6);
        check(greedy_initial_solution(in)==original(in),"greedy extraction changed behavior");
        for(const auto& method:{"dijkstra","astar","hybrid"}) {
            InitializerOptions o; o.method=method; o.max_expansions=40; o.frontier_cap=16;
            valid(in,run_initializer(in,o));
        }
        // Follow every sampled route on tiny instances, checking route costs and incremental demand.
        auto active=initial_states(in);
        std::vector<std::vector<int>> requirements(in.n);
        for(int j=0;j<in.n;++j) for(int t=0;t<in.m;++t) if(in.requirements[j][t]) requirements[j].push_back(t);
        for(int depth=1;depth<in.n;++depth) {
            std::vector<State> next;
            for(const auto& s:active) for(int j=0;j<in.n;++j) if(!s.visited[j]) {
                int missing=0; for(int t:requirements[j]) missing+=!s.magazine[t];
                for(auto& child:successors(in,requirements,s,j,3)) {
                    check(child.g==s.g+missing && child.order.size()==s.order.size()+1,"route transition cost/depth");
                    for(int t=0;t<in.m;++t) {
                        int demand=0; for(int k=0;k<in.n;++k) if(!child.visited[k]) demand+=in.requirements[k][t];
                        check(demand==child.demand[t],"incremental demand");
                    }
                    if(int(child.order.size())==in.n) check(ktns_cost(in,child.order)<=child.g,"goal KTNS route bound");
                    else if(next.size()<100) next.push_back(std::move(child));
                }
            }
            active=std::move(next);
        }
    }
    std::cout << "Initializer: priorities, transitions, seeds, rollout schedule, source ties, determinism and extraction passed\n";
}
