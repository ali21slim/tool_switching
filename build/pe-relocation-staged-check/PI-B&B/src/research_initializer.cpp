#include "research_initializer.hpp"
#include "initial_solution.hpp"
#include "multistart.hpp"
#include <algorithm>
#include <iomanip>
#include <map>
#include <memory>
#include <set>
#include <sstream>

using State=magazine_detail::State;
using Clock=std::chrono::steady_clock;
namespace {
double ms(Clock::time_point start) { return std::chrono::duration<double,std::milli>(Clock::now()-start).count(); }
void hash_pop(InitializerResult& r,const State& s) {
    auto byte=[&](unsigned char v){r.pop_hash^=v;r.pop_hash*=1099511628211ULL;};
    auto integer=[&](std::uint64_t v,int n){for(int i=0;i<n;++i)byte(static_cast<unsigned char>(v>>(8*i)));};
    integer(s.order.size(),4);for(unsigned char v:s.visited)byte(v);for(unsigned char v:s.magazine)byte(v);
    integer(s.g,8);for(int j:s.order)integer(j,4);
}
void remember(InitializerResult& r,const std::vector<int>& order,int cost,const std::string& source,const std::vector<int>& prefix) {
    if(magazine_detail::consider_candidate(r,order,cost,source)) r.method_best_prefix=prefix;
}
}
bool research_method(const std::string& m) {
    if(m=="ms40" || m=="ms_corrected_time_dijkstra" || m=="ms_corrected_time_astar")return true;
    for(char core:{'d','a'}) {
        for(int k:{3,5,8,12}) {
            std::ostringstream id;id<<core<<"_depth_k"<<std::setw(2)<<std::setfill('0')<<k;if(m==id.str())return true;
            for(int w:{16,32,64}) { std::ostringstream combo;combo<<core<<"_combo_k"<<std::setw(2)<<std::setfill('0')<<k<<"_w"<<w;if(m==combo.str())return true; }
        }
        for(int w:{16,32,64})if(m==std::string(1,core)+"_width_w"+std::to_string(w))return true;
    }
    for(int k:{3,5,8,12})for(int w:{16,32,64}) {
        std::ostringstream id;id<<"p_ktns_k"<<std::setw(2)<<std::setfill('0')<<k<<"_w"<<w;if(m==id.str())return true;
    }
    return false;
}
bool ResearchQueue::before(const State& a,const State& b) const {
    if(magazine_detail::ranked_before(a,b,astar))return true;
    if(magazine_detail::ranked_before(b,a,astar))return false;
    return a.serial<b.serial;
}
void ResearchQueue::push(State s) {
    int d=static_cast<int>(s.order.size());
    if(d>k){++result.reject_depth;return;}
    if(width && result.per_depth_pops[d]>=static_cast<std::uint64_t>(width)){++result.reject_pop_quota;return;}
    for(auto it=waiting.begin();it!=waiting.end();++it) {
        bool same=prefix ? it->order==s.order : it->visited==s.visited && it->magazine==s.magazine;
        if(!same)continue;
        ++result.dominated;++result.deduplicated_states;
        if(s.g>it->g || (s.g==it->g && s.order>=it->order))return;
        waiting.erase(it);break;
    }
    s.serial=serial++;waiting.push_back(std::move(s));
    std::sort(waiting.begin(),waiting.end(),[&](const State& a,const State& b){return before(a,b);});
    int count=0;
    for(auto it=waiting.begin();it!=waiting.end();) {
        if(static_cast<int>(it->order.size())==d && width && ++count>width){it=waiting.erase(it);++result.discard_width;}
        else ++it;
    }
    if(waiting.size()>256){waiting.pop_back();++result.discard_global_frontier;++result.discarded_frontier_states;}
    result.maximum_frontier_size=std::max(result.maximum_frontier_size,static_cast<std::uint64_t>(waiting.size()));
    std::uint64_t depth_count=0;for(const auto& state:waiting)depth_count+=static_cast<int>(state.order.size())==d;
    result.per_depth_waiting_max[d]=std::max(result.per_depth_waiting_max[d],depth_count);
}
State ResearchQueue::pop() {
    State s=std::move(waiting.front());waiting.erase(waiting.begin());
    auto d=s.order.size();++result.per_depth_pops[d];
    if(width && result.per_depth_pops[d]>=static_cast<std::uint64_t>(width)) {
        for(auto it=waiting.begin();it!=waiting.end();) {
            if(it->order.size()==d){it=waiting.erase(it);++result.discard_pop_quota;}else ++it;
        }
    }
    return s;
}
void research_generate(const Instance& in,const InitializerOptions& o,InitializerResult& r,Clock::time_point start) {
    if(o.method.rfind("ms",0)==0) {
        PrefixGenerator generator;
        bool timed=o.method!="ms40";
        while(r.multistart_completions<(timed?10000:40)) {
            bool guarded=timed && r.multistart_completions>0;
            if(guarded && ms(start)>=o.target_search_ms)break;
            std::unique_ptr<KtnsDeadline> deadline;
            if(timed)deadline=std::make_unique<KtnsDeadline>([&](){return ms(start);},o.target_search_ms,r.budget_exceeded_while_inflight,guarded);
            std::vector<int> p;
            try { KtnsScope count(r.ktns,KtnsPhase::Prefix);if(!generator.next(in,p))break; }
            catch(const DeadlineExpired&){++r.aborted_prefixes;break;}
            auto completion_start=Clock::now();
            try {
                KtnsScope count(r.ktns,KtnsPhase::Completion);
                auto order=greedy_complete(in,p);int cost=ktns_cost(in,order);
                r.completion_elapsed_ms+=ms(completion_start);++r.multistart_completions;
                bool improved=r.method_raw_U<0 || cost<r.method_raw_U;
                remember(r,order,cost,"multistart",p);r.multistart_improvements+=improved;
                r.completion_prefixes.push_back(p);r.completion_orders.push_back(order);r.completion_sources.push_back("multistart");
            } catch(const DeadlineExpired&) {r.completion_elapsed_ms+=ms(completion_start);++r.interrupted_rollouts;break;}
        }
        r.candidate_generation_elapsed_ms=ms(start);r.completed_prefix_count=r.multistart_completions;
        r.prefix_candidates_examined=generator.examined;r.prefix_duplicates_skipped=generator.duplicates;
        r.unique_prefixes_emitted=generator.emitted;r.prefix_generator_exhausted=generator.exhausted;
        r.safety_cap_hit=timed && r.multistart_completions==10000;
        return;
    }
    bool prefix=o.method[0]=='p',astar=o.method[0]=='a';
    int k=in.n,width=0;
    auto kp=o.method.rfind("_k");if(kp!=std::string::npos)k=std::stoi(o.method.substr(kp+2,2));
    auto wp=o.method.rfind("_w");if(wp!=std::string::npos)width=std::stoi(o.method.substr(wp+2));
    r.depth_limit=k;r.width_limit=width;
    r.per_depth_pops.assign(in.n+1,0);r.per_depth_waiting_max.assign(in.n+1,0);
    ResearchQueue queue{{},k,width,astar,prefix,0,r};
    std::map<std::vector<int>,int> cache;
    auto score=[&](const std::vector<int>& p) {
        auto found=cache.find(p);if(found!=cache.end()){++r.prefix_cache_hits;return found->second;}
        KtnsScope count(r.ktns,KtnsPhase::PrefixScoring);int cost=ktns_cost(in,p);cache.emplace(p,cost);return cost;
    };
    auto goal=[&](const State& state) {
        ++r.goal_states_found;
        int cost=state.g;
        if(!prefix){KtnsScope count(r.ktns,KtnsPhase::Goal);cost=ktns_cost(in,state.order);if(cost>state.g)throw std::logic_error("goal KTNS exceeds route cost");}
        remember(r,state.order,cost,"goal",state.order);
    };
    auto enqueue=[&](State state){if(state.order.size()==static_cast<std::size_t>(in.n))goal(state);else queue.push(std::move(state));};
    if(prefix) {
        for(int j=0;j<in.n;++j){State state;state.order={j};state.visited.assign(in.n,0);state.visited[j]=1;state.g=score(state.order);if(state.g!=0)throw std::logic_error("singleton KTNS nonzero");enqueue(std::move(state));}
    } else for(auto& state:magazine_detail::initial_states(in))enqueue(std::move(state));
    std::vector<std::vector<int>> required(in.n);
    if(!prefix)for(int j=0;j<in.n;++j)for(int t=0;t<in.m;++t)if(in.requirements[j][t])required[j].push_back(t);
    std::set<std::vector<int>> completed;
    auto complete=[&](const State& state,const std::string& source){
        if(completed.size()>=40 || !completed.insert(state.order).second)return;
        auto begin=Clock::now();KtnsScope count(r.ktns,KtnsPhase::Completion);
        auto order=greedy_complete(in,state.order);int cost=ktns_cost(in,order);r.completion_elapsed_ms+=ms(begin);
        bool improved=r.method_raw_U<0 || cost<r.method_raw_U;remember(r,order,cost,source,state.order);
        r.completion_prefixes.push_back(state.order);r.completion_orders.push_back(order);r.completion_sources.push_back(source);
        ++r.completed_prefix_count;
        if(source=="cutoff")++r.cutoff_greedy_completions;
        else if(source=="terminal")++r.terminal_greedy_completions;
        else{++r.anytime_greedy_completions;r.anytime_greedy_improvements+=improved;if(r.anytime_greedy_best_U<0 || cost<r.anytime_greedy_best_U)r.anytime_greedy_best_U=cost;}
    };
    std::vector<bool> milestones(in.n/5+1,false);
    while(!queue.waiting.empty() && r.pops<3000) {
        State state=queue.pop();++r.pops;++r.popped_states;hash_pop(r,state);
        r.maximum_popped_depth=std::max(r.maximum_popped_depth,static_cast<int>(state.order.size()));
        if(static_cast<int>(state.order.size())==k && k<in.n){++r.cutoff_pops;complete(state,"cutoff");continue;}
        if(magazine_detail::completion_due(static_cast<int>(r.pops),static_cast<int>(state.order.size()),100,milestones))complete(state,"anytime");
        ++r.expansions;
        for(int j=0;j<in.n;++j)if(!state.visited[j]) {
            if(prefix) {
                State child=state;child.order.push_back(j);child.visited[j]=1;child.g=score(child.order);
                if(child.g<state.g)throw std::logic_error("prefix KTNS monotonicity failure");
                ++r.generated_successors;r.zero_cost_successors+=child.g==state.g;enqueue(std::move(child));
            } else for(auto& child:magazine_detail::successors(in,required,state,j,3)) {
                ++r.generated_successors;r.zero_cost_successors+=child.g==state.g;enqueue(std::move(child));
            }
        }
    }
    auto sorted=queue.waiting;
    std::sort(sorted.begin(),sorted.end(),[&](const State& a,const State& b){return queue.before(a,b);});
    std::vector<State> selected;
    for(std::size_t i=0;i<std::min(std::size_t(4),sorted.size());++i)selected.push_back(sorted[i]);
    std::sort(sorted.begin(),sorted.end(),[&](const State& a,const State& b){return a.order.size()!=b.order.size()?a.order.size()>b.order.size():queue.before(a,b);});
    for(std::size_t i=0;i<std::min(std::size_t(4),sorted.size());++i)selected.push_back(sorted[i]);
    std::set<std::vector<int>> seen;
    for(const auto& state:selected)if(seen.insert(state.order).second){r.terminal_prefixes.push_back(state.order);if(completed.size()<40)complete(state,"terminal");}
    r.frontier_completion_candidates=r.terminal_prefixes.size();
    std::ostringstream digest;digest<<std::hex<<std::setw(16)<<std::setfill('0')<<r.pop_hash;r.pop_digest=digest.str();
}
