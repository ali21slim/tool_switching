#include "research_initializer.hpp"
#include "initial_solution.hpp"
#include "solver.hpp"
#include "multistart.hpp"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <numeric>
#include <tuple>
void check(bool,const char*);
namespace {
auto counters(const SolveResult& r){return std::make_tuple(r.objective,r.status,r.search_nodes,r.search_leaves,r.bound_prunes,r.expert_probe_nodes,r.branch_decisions);}
}
void test_research_v2() {
    InitializerResult qr;qr.per_depth_pops.assign(7,0);qr.per_depth_waiting_max.assign(7,0);
    ResearchQueue q{{},3,2,false,false,0,qr};
    for(int j=0;j<5;++j){magazine_detail::State s;s.order={j};s.visited=std::string(6,0);s.visited[j]=1;s.magazine="10";s.g=j;q.push(s);}
    check(q.waiting.size()==2 && qr.discard_width==3,"per-depth waiting cap");
    auto first=q.pop();check(first.g==0,"global smallest score");
    magazine_detail::State deep;deep.order={0,1};deep.visited="110000";deep.magazine="10";deep.g=9;q.push(deep);
    check(q.pop().g==1 && qr.per_depth_pops[1]==2,"shallower low-g before deeper high-g");
    check(q.waiting.size()==1,"quota purge excludes other depths");
    first.g=0;q.push(first);check(qr.reject_pop_quota==1,"spent quota rejects rediscovery");
    Instance in{6,4,2,{{1,0,0,0},{0,1,0,0},{0,0,1,0},{0,0,0,1},{1,1,0,0},{0,0,1,1}}};
    for(const auto& method:{"d_depth_k03","a_width_w16","d_combo_k03_w16","a_combo_k03_w16","p_ktns_k03_w16","ms40"}) {
        InitializerOptions o;o.method=method;auto a=run_initializer(in,o),b=run_initializer(in,o);
        check(a.returned_permutation==b.returned_permutation && a.pop_digest==b.pop_digest,"new mode deterministic");
        check(a.completed_prefix_count<=40 && a.completion_prefixes.size()==a.completed_prefix_count,"completion cap");
        check(a.returned_U==ktns_cost(in,a.returned_permutation) && a.returned_U<=a.baseline_U,"new method objective");
        check(a.method_refined_U<=a.method_raw_U,"single final refinement");
        if(a.depth_limit==3)check(a.maximum_popped_depth<=3 && a.cutoff_pops>0 && a.pops==a.expansions+a.cutoff_pops,"depth cutoffs and pop accounting");
        if(a.width_limit)for(auto x:a.per_depth_pops)check(x<=static_cast<std::uint64_t>(a.width_limit),"depth pop quota");
        for(std::size_t i=0;i<a.completion_prefixes.size();++i)check(std::equal(a.completion_prefixes[i].begin(),a.completion_prefixes[i].end(),a.completion_orders[i].begin()),"preserved completed prefix");
        auto c=a.ktns;check(c.total==c.baseline+c.prefix+c.prefix_scoring+c.completion+c.goal+c.refinement+c.verification,"all KTNS phases counted");
    }
    // Fake clocks: no sleeps; a call finishing on/after deadline is charged then discarded.
    KtnsCounts counts;bool inflight=false;int ticks=0;
    try {KtnsScope phase(counts,KtnsPhase::Completion);KtnsDeadline deadline([&](){return double(ticks++);},1.0,inflight);ktns_cost(in,{0});check(false,"expired return retained");}
    catch(const DeadlineExpired&){}
    check(inflight && counts.completion==1,"inflight call counted before interruption");
    inflight=false;
    try {KtnsDeadline deadline([](){return 10.0;},1.0,inflight);ktns_cost(in,{0});check(false,"expired call started");}
    catch(const DeadlineExpired&){}
    check(!inflight && counts.total==1,"no call after deadline");
    Instance eight{8,3,2,std::vector<std::vector<int>>(8,std::vector<int>(3,0))};
    for(int j=0;j<8;++j)eight.requirements[j][j%3]=1;
    InitializerOptions fixed;fixed.method="ms40";auto forty=run_initializer(eight,fixed);
    PrefixGenerator original;std::vector<int> p;
    for(int i=0;i<40;++i)check(original.next(eight,p) && p==forty.completion_prefixes[i],"original multistart first 40 prefixes");
    auto file=std::filesystem::temp_directory_path()/"ssp_research_warm_fixture.txt";
    auto baseline=greedy_initial_solution(in);
    {std::ofstream out(file);for(int j:baseline)out<<j<<' ';out<<'\n';}
    for(auto policy:{BranchPolicy::Baseline,BranchPolicy::MLSB}) {
        SolveOptions o;o.policy=policy;o.time_limit_s=0;
        auto cold=solve(in,o);o.initial_order_file=file.string();auto warm=solve(in,o);
        check(counters(cold)==counters(warm),"baseline warm-start exact counters");
        check(warm.initial_order_loaded && warm.initial_objective==ktns_cost(in,baseline),"warm incumbent verified");
    }
    {std::ofstream out(file);out<<"0 0 1 2 3 4\n";}
    bool rejected=false;try{read_initial_order(in,file.string());}catch(const std::invalid_argument&){rejected=true;}
    check(rejected,"duplicate warm-start accepted");std::filesystem::remove(file);
    Instance repeated{4,3,2,{{1,1,0},{0,1,1},{1,1,0},{0,1,1}}};
    for(auto policy:{BranchPolicy::Baseline,BranchPolicy::MLSB}) {
        SolveOptions o;o.policy=policy;o.time_limit_s=0;o.initial_order_file=file.string();
        {std::ofstream out(file);out<<"0 1 2 3\n";}auto poorer=solve(repeated,o);
        {std::ofstream out(file);out<<"0 2 1 3\n";}auto better=solve(repeated,o);
        check(poorer.objective==1 && better.objective==1 && better.initial_objective<poorer.initial_objective,"better warm start preserves tiny optimum");
    }
    std::filesystem::remove(file);
    std::cout<<"Research V2: queue quotas, cutoffs, completion caps, deadlines, deterministic modes and warm-start counters passed\n";
}
