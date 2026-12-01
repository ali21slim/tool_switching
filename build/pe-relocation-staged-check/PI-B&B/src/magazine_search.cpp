#include "magazine_search.hpp"
#include "initial_solution.hpp"
#include "ktns.hpp"
#include "multistart.hpp"
#include "research_initializer.hpp"
#include <cmath>
#include <iomanip>
#include <sstream>
#include <algorithm>
#include <chrono>
#include <map>
#include <numeric>
#include <set>
#include <stdexcept>
#include <tuple>

namespace {
using Clock = std::chrono::steady_clock;
double elapsed(Clock::time_point start) {
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}
void score(magazine_detail::State& s) {
    s.h = 0;
    for (std::size_t t = 0; t < s.demand.size(); ++t) s.h += s.demand[t] > 0 && !s.magazine[t];
}
void validate_state(const Instance& in, const magazine_detail::State& s) {
    if (std::count(s.magazine.begin(), s.magazine.end(), char(1)) != in.c)
        throw std::logic_error("magazine size invariant");
    for (int t = 0; t < in.m; ++t)
        if (in.requirements[s.order.back()][t] && !s.magazine[t])
            throw std::logic_error("job requirement invariant");
}
}

namespace magazine_detail {
bool ranked_before(const State& a, const State& b, bool use_h) {
    int sa = a.g + (use_h ? a.h : 0), sb = b.g + (use_h ? b.h : 0);
    if (sa != sb) return sa < sb;
    if (a.order.size() != b.order.size()) return a.order.size() > b.order.size();
    if (a.g != b.g) return a.g < b.g;
    if (a.order != b.order) return a.order < b.order;
    return a.magazine < b.magazine;
}
void rank_frontier(std::vector<State>& frontier, bool use_h, int cap, InitializerResult& r) {
    std::map<std::pair<std::string, std::string>, std::size_t> keys;
    std::vector<State> unique;
    for (auto& state : frontier) {
        auto entry = keys.emplace(std::make_pair(state.visited, state.magazine), unique.size());
        if (entry.second) unique.push_back(std::move(state));
        else {
            ++r.deduplicated_states;
            auto& old = unique[entry.first->second];
            if (state.g < old.g || (state.g == old.g && state.order < old.order)) old = std::move(state);
        }
    }
    std::sort(unique.begin(), unique.end(), [=](const State& a, const State& b) { return ranked_before(a,b,use_h); });
    if (unique.size() > static_cast<std::size_t>(cap)) {
        r.discarded_frontier_states += unique.size() - cap;
        unique.resize(cap);
    }
    r.maximum_frontier_size = std::max(r.maximum_frontier_size, static_cast<std::uint64_t>(unique.size()));
    frontier = std::move(unique);
}
std::vector<State> initial_states(const Instance& in) {
    std::vector<int> frequency(in.m,0), sizes(in.n,0);
    for (int j=0;j<in.n;++j) for (int t=0;t<in.m;++t) {
        frequency[t] += in.requirements[j][t]; sizes[j] += in.requirements[j][t];
    }
    std::vector<State> seeds;
    for (int j=0;j<in.n;++j) {
        State base;
        base.visited.assign(in.n,0); base.visited[j]=1; base.order={j};
        base.magazine.assign(in.m,0); base.demand=frequency;
        for (int t=0;t<in.m;++t) if (in.requirements[j][t]) { base.magazine[t]=1; --base.demand[t]; }
        std::vector<int> tools(in.m); std::iota(tools.begin(),tools.end(),0);
        auto frequency_before = [&](int a,int b) { return base.demand[a]!=base.demand[b] ? base.demand[a]>base.demand[b] : a<b; };
        std::sort(tools.begin(),tools.end(),frequency_before);
        auto fill = [&](State& s) {
            int loaded=static_cast<int>(std::count(s.magazine.begin(),s.magazine.end(),char(1)));
            for (int t:tools) if (loaded<in.c && !s.magazine[t]) { s.magazine[t]=1; ++loaded; }
            score(s); validate_state(in,s);
        };
        State f=base; fill(f); seeds.push_back(f);
        int partner=-1, missing_best=in.m+1;
        for (int k=0;k<in.n;++k) if (k!=j) {
            int missing=0;
            for(int t=0;t<in.m;++t) missing += in.requirements[k][t] && !base.magazine[t];
            if (partner<0 || std::make_tuple(missing,-sizes[k],k)<std::make_tuple(missing_best,-sizes[partner],partner)) {
                partner=k; missing_best=missing;
            }
        }
        if (partner>=0) {
            State p=base; int loaded=sizes[j];
            for(int t:tools) if (loaded<in.c && in.requirements[partner][t] && !p.magazine[t]) { p.magazine[t]=1; ++loaded; }
            fill(p);
            if (p.magazine!=f.magazine) seeds.push_back(std::move(p));
        }
    }
    return seeds;
}
std::vector<State> successors(const Instance& in, const std::vector<std::vector<int>>& required,
                              const State& parent, int j, int limit) {
    State next=parent; next.visited[j]=1; next.order.push_back(j);
    std::vector<int> missing, eligible;
    for (int t:required[j]) { --next.demand[t]; if (!parent.magazine[t]) missing.push_back(t); }
    if (missing.empty()) { score(next); validate_state(in,next); return {std::move(next)}; }
    for (int t=0;t<in.m;++t) if (parent.magazine[t] && !in.requirements[j][t]) eligible.push_back(t);
    const auto count=missing.size();
    next.g+=static_cast<int>(count);
    std::vector<std::vector<int>> proposals;
    auto add = [&](std::vector<int> choices) {
        choices.resize(count); std::sort(choices.begin(),choices.end());
        if (std::find(proposals.begin(),proposals.end(),choices)==proposals.end() && static_cast<int>(proposals.size())<limit)
            proposals.push_back(std::move(choices));
    };
    auto frequency_before=[&](int a,int b) { return next.demand[a]!=next.demand[b] ? next.demand[a]<next.demand[b] : a>b; };
    std::sort(eligible.begin(),eligible.end(),frequency_before); add(eligible);
    std::sort(eligible.begin(),eligible.end(),std::greater<int>()); add(eligible);
    int partner=-1, best=in.m+1;
    for(int k=0;k<in.n;++k) if(!next.visited[k]) {
        int absent=0;
        for(int t:required[k]) absent += !parent.magazine[t] && !in.requirements[j][t];
        if (absent<best) { best=absent; partner=k; }
    }
    if(partner>=0) {
        std::sort(eligible.begin(),eligible.end(),[&](int a,int b) {
            if(in.requirements[partner][a]!=in.requirements[partner][b]) return in.requirements[partner][a]<in.requirements[partner][b];
            return frequency_before(a,b);
        }); add(eligible);
    }
    std::vector<State> children;
    for(const auto& evicted:proposals) {
        State child=next;
        for(int t:evicted) child.magazine[t]=0;
        for(int t:missing) child.magazine[t]=1;
        score(child); validate_state(in,child); children.push_back(std::move(child));
    }
    return children;
}
std::vector<State> terminal_states(const std::vector<State>& frontier) {
    auto sorted=frontier;
    std::sort(sorted.begin(),sorted.end(),[](const State& a,const State& b){ return ranked_before(a,b,true); });
    std::vector<State> selected;
    for(std::size_t i=0;i<std::min(std::size_t(4),sorted.size());++i) selected.push_back(sorted[i]);
    std::sort(sorted.begin(),sorted.end(),[](const State& a,const State& b){
        if(a.order.size()!=b.order.size()) return a.order.size()>b.order.size();
        return ranked_before(a,b,true);
    });
    for(std::size_t i=0;i<std::min(std::size_t(4),sorted.size());++i) selected.push_back(sorted[i]);
    std::set<std::vector<int>> seen;
    std::vector<State> unique;
    for(auto& s:selected) if(seen.insert(s.order).second) unique.push_back(std::move(s));
    return unique;
}
bool completion_due(int expansion,int depth,int stride,std::vector<bool>& milestones) {
    bool due=expansion==1 || expansion%stride==0;
    if(depth%5==0 && !milestones.at(depth/5)) { milestones[depth/5]=true; due=true; }
    return due;
}
bool consider_candidate(InitializerResult& r,const std::vector<int>& p,int cost,const std::string& source) {
    // User clarification: retain the first discovery on ALL cost ties.
    if(r.method_raw_U>=0 && cost>=r.method_raw_U) return false;
    r.method_raw_U=cost; r.method_raw_permutation=p; r.method_best_permutation=p; r.method_best_source=source; return true;
}
}

InitializerResult run_initializer(const Instance& in,const InitializerOptions& options) {
    const auto start=Clock::now(); in.validate();
    std::string core=options.method;
    bool research=research_method(core);
    bool ms=core.rfind("ms_",0)==0;
    bool count_match=core=="ms_count_dijkstra" || core=="ms_count_astar";
    bool time_match=core=="ms_time_dijkstra" || core=="ms_time_astar" || core=="ms_corrected_time_dijkstra" || core=="ms_corrected_time_astar";
    bool anytime=true, terminal=true;
    for(const auto& suffix:{std::string("_full"),std::string("_no_anytime"),std::string("_goal_only")}) {
        if(core=="dijkstra"+suffix || core=="astar"+suffix) {
            anytime=suffix=="_full"; terminal=suffix!="_goal_only";
            core=core.substr(0,core.find('_')); break;
        }
    }
    if(core!="baseline" && core!="dijkstra" && core!="astar" && core!="hybrid" && !count_match && !time_match && !research)
        throw std::invalid_argument("unknown initializer method");
    if((count_match && (options.target_completions<0 || options.target_search_ms!=-1)) ||
       (time_match && (options.target_completions!=-1 || !std::isfinite(options.target_search_ms) || options.target_search_ms<=0)) ||
       (!ms && (options.target_completions!=-1 || options.target_search_ms!=-1)))
        throw std::invalid_argument("missing, wrong or inapplicable multistart target");
    if(options.max_expansions<1 || options.frontier_cap<1 || options.eviction_limit<1 || options.eviction_limit>3 ||
       options.hybrid_warmup_expansions<1 || options.greedy_completion_stride<1) throw std::invalid_argument("invalid initializer limits");
    if(research && (options.max_expansions!=3000 || options.frontier_cap!=256 || options.eviction_limit!=3 || options.greedy_completion_stride!=100))
        throw std::invalid_argument("research configurations have fixed budgets");
    InitializerResult r;
    KtnsScope baseline_count(r.ktns,KtnsPhase::Baseline);
    auto baseline_start=Clock::now();
    r.baseline_permutation=greedy_initial_solution(in); r.baseline_U=ktns_cost(in,r.baseline_permutation);
    r.baseline_elapsed_ms=elapsed(baseline_start);
    r.returned_permutation=r.baseline_permutation; r.returned_U=r.baseline_U;
    if(options.method=="baseline") {
        r.method_raw_U=r.method_refined_U=r.baseline_U; r.method_best_permutation=r.baseline_permutation; r.method_raw_permutation=r.baseline_permutation;
        r.total_elapsed_ms=elapsed(start); return r;
    }
    const auto search_start=Clock::now();
    auto finish=[&]() {
        if(r.method_raw_U<0) r.used_emergency_fallback=true;
        else {
            KtnsScope count(r.ktns,KtnsPhase::Refinement);
            r.method_best_permutation=refine_relocations(in,r.method_best_permutation);
            r.method_refined_U=ktns_cost(in,r.method_best_permutation);
            if(r.method_refined_U<r.baseline_U) { r.returned_U=r.method_refined_U; r.returned_permutation=r.method_best_permutation; }
        }
        r.search_elapsed_ms=elapsed(search_start); r.total_elapsed_ms=elapsed(start);
        if(time_match) r.time_budget_overrun_ms=std::max(0.0,r.search_elapsed_ms-options.target_search_ms);
    };
    if(research) {research_generate(in,options,r,search_start);finish();return r;}
    if(ms) {
        PrefixGenerator generator;
        while(!multistart_stop(r.multistart_completions,options.target_completions,options.target_search_ms,elapsed(search_start),r.safety_cap_hit)) {
            std::vector<int> prefix;
            { KtnsScope count(r.ktns,KtnsPhase::Prefix); if(!generator.next(in,prefix)) break; }
            auto completion_start=Clock::now();
            KtnsScope count(r.ktns,KtnsPhase::Completion);
            auto order=greedy_complete(in,prefix); int cost=ktns_cost(in,order);
            r.completion_elapsed_ms+=elapsed(completion_start);
            ++r.multistart_completions;
            r.multistart_improvements+=magazine_detail::consider_candidate(r,order,cost,"multistart");
        }
        r.candidate_generation_elapsed_ms=elapsed(search_start);
        r.prefix_candidates_examined=generator.examined; r.prefix_duplicates_skipped=generator.duplicates;
        r.unique_prefixes_emitted=generator.emitted; r.prefix_generator_exhausted=generator.exhausted;
        finish(); return r;
    }
    std::vector<std::vector<int>> required(in.n);
    for(int j=0;j<in.n;++j) for(int t=0;t<in.m;++t) if(in.requirements[j][t]) required[j].push_back(t);
    auto goal=[&](const magazine_detail::State& s) {
        ++r.goal_states_found; KtnsScope count(r.ktns,KtnsPhase::Goal); int cost=ktns_cost(in,s.order);
        if(cost>s.g) throw std::logic_error("KTNS exceeds goal route cost");
        if(magazine_detail::consider_candidate(r,s.order,cost,"goal"))r.method_best_prefix=s.order;
    };
    auto complete=[&](const magazine_detail::State& s,bool anytime) {
        auto completion_start=Clock::now();
        KtnsScope count(r.ktns,KtnsPhase::Completion);
        auto p=greedy_complete(in,s.order); int cost=ktns_cost(in,p);
        r.completion_elapsed_ms+=elapsed(completion_start);
        bool improved=magazine_detail::consider_candidate(r,p,cost,anytime?"anytime":"terminal");
        if(improved)r.method_best_prefix=s.order;
        r.completion_prefixes.push_back(s.order);r.completion_orders.push_back(p);r.completion_sources.push_back(anytime?"anytime":"terminal");++r.completed_prefix_count;
        if(anytime) {
            ++r.anytime_greedy_completions; r.anytime_greedy_improvements+=improved;
            if(r.anytime_greedy_best_U<0 || cost<r.anytime_greedy_best_U) r.anytime_greedy_best_U=cost;
        } else ++r.terminal_greedy_completions;
    };
    std::vector<magazine_detail::State> frontier;
    r.per_depth_pops.assign(in.n+1,0);r.per_depth_waiting_max.assign(in.n+1,0);
    auto waiting_stats=[&](){std::vector<std::uint64_t> counts(in.n+1,0);for(const auto& s:frontier)++counts[s.order.size()];for(int d=0;d<=in.n;++d)r.per_depth_waiting_max[d]=std::max(r.per_depth_waiting_max[d],counts[d]);};
    for(auto& seed:magazine_detail::initial_states(in)) {
        if(in.n==1) goal(seed); else frontier.push_back(std::move(seed));
    }
    bool use_h=core=="astar";
    magazine_detail::rank_frontier(frontier,use_h,options.frontier_cap,r);
    waiting_stats();
    std::vector<bool> milestones(in.n/5+1,false);
    while(!frontier.empty() && r.expansions<static_cast<std::uint64_t>(options.max_expansions)) {
        auto s=std::move(frontier.front()); frontier.erase(frontier.begin());
        auto hash_byte=[&](unsigned char byte) { r.pop_hash^=byte; r.pop_hash*=1099511628211ULL; };
        auto hash_integer=[&](std::uint64_t value,int bytes) { for(int i=0;i<bytes;++i) hash_byte(static_cast<unsigned char>(value>>(i*8))); };
        hash_integer(s.order.size(),4);
        for(unsigned char byte:s.visited) hash_byte(byte);
        for(unsigned char byte:s.magazine) hash_byte(byte);
        hash_integer(s.g,8);
        for(int j:s.order) hash_integer(j,4);
        int expansion=static_cast<int>(r.expansions)+1;
        if(anytime && magazine_detail::completion_due(expansion,static_cast<int>(s.order.size()),options.greedy_completion_stride,milestones)) complete(s,true);
        ++r.popped_states; ++r.expansions;
        ++r.per_depth_pops[s.order.size()];
        r.maximum_popped_depth=std::max(r.maximum_popped_depth,static_cast<int>(s.order.size()));
        for(int j=0;j<in.n;++j) if(!s.visited[j]) {
            auto children=magazine_detail::successors(in,required,s,j,options.eviction_limit);
            for(auto& child:children) {
                ++r.generated_successors; r.zero_cost_successors+=child.g==s.g;
                if(child.order.size()==static_cast<std::size_t>(in.n)) goal(child);
                else frontier.push_back(std::move(child));
            }
        }
        magazine_detail::rank_frontier(frontier,use_h,options.frontier_cap,r);
        waiting_stats();
        if(core=="hybrid" && r.expansions==static_cast<std::uint64_t>(options.hybrid_warmup_expansions)) {
            use_h=true; r.hybrid_switched_at_expansion=static_cast<int>(r.expansions);
            magazine_detail::rank_frontier(frontier,use_h,options.frontier_cap,r);
        }
    }
    if(terminal) {
        auto selected=magazine_detail::terminal_states(frontier);
        r.frontier_completion_candidates=selected.size();
        for(const auto& s:selected) { r.terminal_prefixes.push_back(s.order); complete(s,false); }
    }
    std::ostringstream digest; digest << std::hex << std::setw(16) << std::setfill('0') << r.pop_hash;
    r.pop_digest=digest.str();
    r.pops=r.popped_states;
    finish(); return r;
}
