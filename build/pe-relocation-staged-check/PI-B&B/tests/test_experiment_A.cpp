#include "magazine_search.hpp"
#include "multistart.hpp"
#include "initial_solution.hpp"
#include <algorithm>
#include <numeric>
#include <iostream>
#include <set>
#include <tuple>

void check(bool,const char*);
namespace {
auto exploration(const InitializerResult& r) {
    return std::make_tuple(r.pop_digest,r.expansions,r.popped_states,r.goal_states_found,r.generated_successors,
                          r.deduplicated_states,r.discarded_frontier_states,r.maximum_frontier_size,r.zero_cost_successors);
}
std::vector<int> reference_prefix(const Instance& in,std::uint64_t q) {
    int step=2; while(std::gcd(step,in.n)!=1) ++step;
    std::vector<int> p={int((in.n/2+step*(q%in.n))%in.n)};
    int lengths[]={1,2,3,5,8,13}; auto round=q/in.n;
    int length=std::min(in.n,lengths[round%6]); int forced=(round/6)%3;
    while(int(p.size())<length) {
        std::vector<std::pair<int,int>> scored;
        for(int j=0;j<in.n;++j) if(std::find(p.begin(),p.end(),j)==p.end()) {
            auto trial=p; trial.push_back(j); scored.emplace_back(ktns_cost(in,trial),j);
        }
        std::sort(scored.begin(),scored.end());
        p.push_back(scored[int(p.size())==length-1?std::min(forced,int(scored.size())-1):0].second);
    }
    return p;
}
}
void test_experiment_A() {
    Instance fixture{6,4,2,{{1,0,0,0},{0,1,0,0},{0,0,1,0},{0,0,0,1},{1,1,0,0},{0,0,1,1}}};
    for(const auto& core:{std::string("dijkstra"),std::string("astar")}) {
        InitializerOptions o; o.method=core+"_full"; o.max_expansions=75; o.frontier_cap=16;
        auto full=run_initializer(fixture,o);
        o.method=core+"_no_anytime"; auto no=run_initializer(fixture,o);
        o.method=core+"_goal_only"; auto goal=run_initializer(fixture,o);
        check(exploration(full)==exploration(no) && exploration(no)==exploration(goal),"ablation pop/exploration invariance");
        check(full.terminal_prefixes==no.terminal_prefixes,"terminal prefix invariance");
        check(no.anytime_greedy_completions==0 && no.anytime_greedy_best_U<0 && no.anytime_greedy_improvements==0,"no anytime truth");
        check(goal.anytime_greedy_completions==0 && goal.terminal_greedy_completions==0 && goal.completion_elapsed_ms==0,"goal only truth");
        check(full.ktns.goal==no.ktns.goal && no.ktns.goal==goal.ktns.goal && goal.ktns.completion==0,"ablation telemetry");
        check(goal.pop_digest.size()==16,"FNV hex encoding");
        for(auto r:{full,no,goal}) {
            auto k=r.ktns;
            check(k.total==k.baseline+k.prefix+k.completion+k.goal+k.refinement+k.verification,"phase calls sum");
        }
    }
    InitializerOptions o; o.method="dijkstra_goal_only"; o.max_expansions=1;
    auto no_goal=run_initializer(fixture,o);
    check(no_goal.goal_states_found==0 && no_goal.used_emergency_fallback && no_goal.method_raw_U<0 && no_goal.method_best_permutation.empty() &&
          no_goal.returned_permutation==no_goal.baseline_permutation && no_goal.ktns.completion==0 && no_goal.ktns.refinement==0,"missing goal fallback");
    for(int n:{1,2,8,15}) {
        Instance in{n,3,2,std::vector<std::vector<int>>(n,std::vector<int>(3,0))};
        for(int j=0;j<n;++j) in.requirements[j][j%3]=1;
        PrefixGenerator a,b; std::set<std::vector<int>> seen;
        std::uint64_t q=0; std::vector<int> actual,duplicate;
        int wanted=n==1?1:n==2?4:30;
        for(int count=0;count<wanted;++count) {
            std::vector<int> expected;
            do { expected=reference_prefix(in,q++); } while(!seen.insert(expected).second);
            check(a.next(in,actual) && b.next(in,duplicate) && actual==expected && duplicate==actual,"prefix exact enumeration and determinism");
            std::set<int> jobs(actual.begin(),actual.end());
            check(jobs.size()==actual.size() && actual.size()<=std::size_t(n),"distinct prefix jobs");
            auto completed=greedy_complete(in,actual);
            check(std::equal(actual.begin(),actual.end(),completed.begin()),"shared completion prefix");
        }
        if(n==1 || n==2) check(!a.next(in,actual) && a.exhausted && a.duplicates>=20000,"generator exhaustion");
    }
    o.method="ms_count_dijkstra"; o.target_completions=4;
    auto ms=run_initializer(fixture,o);
    check(ms.multistart_completions==4 && ms.unique_prefixes_emitted==4 && ms.goal_states_found==0 && ms.expansions==0 && ms.pop_digest.empty(),"count match");
    o.target_completions=0; auto zero=run_initializer(fixture,o);
    check(zero.multistart_completions==0 && zero.prefix_candidates_examined==0 && zero.used_emergency_fallback,"zero completion target");
    // Injected fake clock values and fake whole-candidate durations, with no sleeps.
    bool cap=false; double fake_clock=0; std::uint64_t completed=0;
    while(!multistart_stop(completed,-1,5.0,fake_clock,cap)) { fake_clock+=3.0; ++completed; }
    check(completed==2 && fake_clock==6 && !cap,"time stop between candidates");
    check(!multistart_stop(0,-1,0.001,20,cap),"first candidate despite exceeded deadline");
    check(multistart_stop(10000,-1,1e12,1,cap) && cap,"time safety cap");
    KtnsCounts counts;
    { KtnsScope phase(counts,KtnsPhase::Prefix); ktns_cost(fixture,{0});
      { KtnsScope phase2(counts,KtnsPhase::Completion); ktns_cost(fixture,{0,1}); }
      ktns_cost(fixture,{1}); }
    check(counts.total==3 && counts.prefix==2 && counts.completion==1,"scoped telemetry restoration");
    std::cout << "Experiment A: ablations, FNV, prefix enumeration, exhaustion, counts, fake-clock budgets and telemetry passed\n";
}
