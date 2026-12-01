#include "branching.hpp"
#include "bounds.hpp"
#include "solver.hpp"
#include "ktns.hpp"
#include "mlsb_diagnostic.hpp"
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <numeric>
#include <tuple>

void check(bool,const char*);
namespace {
// Frozen independent historical scorer. No production candidate-ranking or score helpers.
struct RefCandidate {int job;long double tsb;std::vector<InsertionChild> children;};
using Cache=std::map<std::vector<int>,int>;
std::vector<InsertionChild> ref_children(const Instance& in,const std::vector<int>& p,int j,Cache& cache,std::uint64_t& probes) {
    std::vector<InsertionChild> result;
    for(std::size_t pos=0;pos<=p.size();++pos){auto q=p;q.insert(q.begin()+pos,j);auto it=cache.find(q);int b;
        if(it!=cache.end())b=it->second;else{b=lower_bound(in,q);++probes;cache.emplace(q,b);}result.push_back({q,b});}
    return result;
}
long double ref_log_add(long double a,long double b){
    auto neg=-std::numeric_limits<long double>::infinity();if(a==neg)return b;if(b==neg)return a;if(a<b)std::swap(a,b);return a+std::log1p(std::exp(b-a));
}
std::vector<RefCandidate> ref_rank(const Instance& in,const std::vector<int>& p,const std::vector<int>& remaining,int parent,int upper,Cache& cache,std::uint64_t& probes) {
    std::vector<RefCandidate> result;
    for(int j:remaining){auto children=ref_children(in,p,j,cache,probes);std::vector<int> gains;
        for(const auto& c:children)if(c.bound<upper)gains.push_back(std::max(1,c.bound-parent));
        std::vector<long double> dp(upper-parent+1,-std::numeric_limits<long double>::infinity());
        for(int g=1;g<=upper-parent;++g){long double v=0;for(int gain:gains)v=ref_log_add(v,dp[std::max(0,g-gain)]);dp[g]=v;}
        result.push_back({j,dp.back(),children});}
    std::sort(result.begin(),result.end(),[](const RefCandidate& a,const RefCandidate& b){return a.tsb!=b.tsb?a.tsb<b.tsb:a.job<b.job;});return result;
}
struct Reference {std::vector<int> ranks;std::vector<mlsb_scoring::Statistics> stats;std::uint64_t probes=0;};
Reference frozen(const Instance& in,const std::vector<int>& p,int upper,std::size_t shortlist=3) {
    Reference result;Cache cache;int parent=lower_bound(in,p);cache.emplace(p,parent);std::vector<int> remaining;
    for(int j=0;j<in.n;++j)if(std::find(p.begin(),p.end(),j)==p.end())remaining.push_back(j);
    auto ranked=ref_rank(in,p,remaining,parent,upper,cache,result.probes);for(const auto& c:ranked)result.ranks.push_back(c.job);
    for(std::size_t k=0;k<std::min(shortlist,ranked.size());++k){const auto& candidate=ranked[k];mlsb_scoring::Statistics s;s.job=candidate.job;s.tsb=candidate.tsb;
        std::vector<int> rest;for(int j:remaining)if(j!=candidate.job)rest.push_back(j);
        for(const auto& child:candidate.children){if(child.bound>=upper || child.order.size()==std::size_t(in.n))continue;++s.n1;
            std::vector<InsertionChild> grandchildren;
            if(rest.size()==1)grandchildren=ref_children(in,child.order,rest.front(),cache,result.probes);
            else grandchildren=ref_rank(in,child.order,rest,child.bound,upper,cache,result.probes).front().children;
            for(const auto& q:grandchildren)if(q.bound<upper && q.order.size()<std::size_t(in.n)){auto g=std::uint64_t(upper-q.bound);++s.n2;s.l1+=g;s.l2+=g*g;}
        }result.stats.push_back(s);
    }return result;
}

Instance fixture(int,int,std::initializer_list<std::vector<int>>);
void test_mlsb_width5_impl() {
    using namespace mlsb_scoring;
    const auto check_state=[](const Instance& in,const std::vector<int>& prefix,int upper,int expected_count,int expected_quad){
        std::vector<int> remaining;for(int j=0;j<in.n;++j)if(std::find(prefix.begin(),prefix.end(),j)==prefix.end())remaining.push_back(j);
        if(remaining.size()==1){std::uint64_t probes=0;check(choose_next_job(in,prefix,remaining,upper,BranchPolicy::MLSBW5Count,probes)==remaining.front() && probes==0,"W5 singleton fast path");check(choose_next_job(in,prefix,remaining,upper,BranchPolicy::MLSBW5Quadratic,probes)==remaining.front() && probes==0,"W5 quadratic singleton fast path");return;}
        auto reference=frozen(in,prefix,upper,5);
        check(reference.ranks.size()==remaining.size() && reference.stats.size()==std::min(std::size_t(5),remaining.size()),"W5 all-job TSB ranking and shortlist size");
        auto count=*std::min_element(reference.stats.begin(),reference.stats.end(),[](const Statistics& a,const Statistics& b){return std::tie(a.n2,a.l1,a.n1,a.tsb,a.job)<std::tie(b.n2,b.l1,b.n1,b.tsb,b.job);});
        auto quad=*std::min_element(reference.stats.begin(),reference.stats.end(),[](const Statistics& a,const Statistics& b){return std::tie(a.l2,a.l1,a.n2,a.n1,a.tsb,a.job)<std::tie(b.l2,b.l1,b.n2,b.n1,b.tsb,b.job);});
        std::uint64_t cp=0,qp=0;
        check(choose_next_job(in,prefix,remaining,upper,BranchPolicy::MLSBW5Count,cp)==count.job && cp==reference.probes,"W5 count independent score/probe reproduction");
        check(choose_next_job(in,prefix,remaining,upper,BranchPolicy::MLSBW5Quadratic,qp)==quad.job && qp==reference.probes,"W5 quadratic independent score/probe reproduction");
        if(expected_count>=0)check(count.job==expected_count,"W5 archived count choice");
        if(expected_quad>=0)check(quad.job==expected_quad,"W5 archived quadratic choice");
    };
    std::vector<Instance> tiny={fixture(6,3,{{0,1},{1,2},{2,3},{3,4},{0,5}}),fixture(7,3,{{0,1},{0,2},{1,3},{2,4},{3,5},{4,6}}),fixture(8,4,{{0,1,2},{1,3},{2,4},{3,5},{4,6},{5,7},{0,6}})};
    for(const auto& in:tiny)for(int length=0;length<in.n;++length){std::vector<int> prefix(length);std::iota(prefix.begin(),prefix.end(),0);int upper=lower_bound(in,prefix)+2;check_state(in,prefix,upper,-1,-1);}
    const auto repository=std::filesystem::path(FIXTURE_DIR).parent_path().parent_path();
    auto yanasse=load_instance((repository/"data/normalized/Yanasse/Tabela3/L1-5.ssp").string());
    std::vector<int> p1={0,13,4,11,1,10,5,6};check(lower_bound(yanasse,p1)==15,"W5 archived quadratic parent bound");
    auto r1=frozen(yanasse,p1,18,5);check((std::vector<int>(r1.ranks.begin(),r1.ranks.begin()+5)==std::vector<int>{12,3,2,8,14}),"W5 archived TSB ranks");
    check(r1.stats[4].job==14 && r1.stats[4].n1==8 && r1.stats[4].n2==4 && r1.stats[4].l1==4 && r1.stats[4].l2==4,"W5 archived rank-5 quadratic statistics");
    check_state(yanasse,p1,18,12,14);
    auto yanasse2=load_instance((repository/"data/normalized/Yanasse/Tabela4/L13-7.ssp").string());
    std::vector<int> p2={4,3,2,1,0};check(lower_bound(yanasse2,p2)==10,"W5 archived count parent bound");
    auto r2=frozen(yanasse2,p2,16,5);check(r2.stats[4].job==9 && r2.stats[4].n2==42 && r2.stats[4].l1==246,"W5 archived rank-5 count statistics");
    check_state(yanasse2,p2,16,9,-1);
    auto max=std::numeric_limits<std::uint64_t>::max();bool overflow=false;try{Statistics s;s.l2=max;add_gap(s,1);}catch(const std::overflow_error&){overflow=true;}check(overflow,"W5 checked gap overflow");
    auto order_file=std::filesystem::temp_directory_path()/"ssp_width5_tiny_order.txt";
    for(const auto& in:tiny){std::vector<int> order(in.n);std::iota(order.begin(),order.end(),0);int optimum=std::numeric_limits<int>::max();
        do{optimum=std::min(optimum,ktns_cost(in,order));}while(std::next_permutation(order.begin(),order.end()));
        std::iota(order.begin(),order.end(),0);{std::ofstream out(order_file);for(int j:order)out<<j<<' ';out<<'\n';}
        for(auto policy:{BranchPolicy::Baseline,BranchPolicy::MLSB,BranchPolicy::MLSBQuadratic,BranchPolicy::MLSBW5Count,BranchPolicy::MLSBW5Quadratic}){
            SolveOptions options;options.policy=policy;options.time_limit_s=0;options.initial_order_file=order_file.string();auto result=solve(in,options);
            check(result.status=="OPTIMAL" && result.objective==optimum && ktns_cost(in,result.permutation)==optimum,"W5 and Top-3 tiny exact optimum");
        }
    }
    std::filesystem::remove(order_file);
    std::cout<<"W5: independent 3/5 shortlist comparisons, archived rank-5 winners, exact probes and overflow passed\n";
}
bool independent_before(const mlsb_scoring::Statistics& a,const mlsb_scoring::Statistics& b,BranchPolicy policy,std::uint64_t G) {
    if(policy==BranchPolicy::MLSB)return std::tie(a.n2,a.l1,a.n1,a.tsb,a.job)<std::tie(b.n2,b.l1,b.n1,b.tsb,b.job);
    if(policy==BranchPolicy::MLSBLinear)return std::tie(a.l1,a.n2,a.n1,a.tsb,a.job)<std::tie(b.l1,b.n2,b.n1,b.tsb,b.job);
    if(policy==BranchPolicy::MLSBQuadratic)return std::tie(a.l2,a.l1,a.n2,a.n1,a.tsb,a.job)<std::tie(b.l2,b.l1,b.n2,b.n1,b.tsb,b.job);
    return std::make_tuple(a.n2*G*G+a.l2,a.n2,a.l1,a.n1,a.tsb,a.job)<std::make_tuple(b.n2*G*G+b.l2,b.n2,b.l1,b.n1,b.tsb,b.job);
}
Instance fixture(int m,int c,std::initializer_list<std::vector<int>> sets){Instance in;in.n=int(sets.size());in.m=m;in.c=c;for(const auto& tools:sets){std::vector<int> row(m);for(int t:tools)row[t]=1;in.requirements.push_back(row);}return in;}
mlsb_scoring::Statistics from_gaps(std::initializer_list<int> gaps,int job){mlsb_scoring::Statistics s;s.job=job;for(int g:gaps)mlsb_scoring::add_gap(s,g);return s;}
}

void test_mlsb_width5(){test_mlsb_width5_impl();}

void test_mlsb_gap() {
    using namespace mlsb_scoring;
    std::vector<BranchPolicy> policies={BranchPolicy::MLSB,BranchPolicy::MLSBLinear,BranchPolicy::MLSBQuadratic,BranchPolicy::MLSBBalanced};
    std::vector<Instance> fixtures={fixture(6,3,{{0,1},{1,2},{2,3},{3,4},{0,5}}),fixture(7,3,{{0,1},{0,2},{1,3},{2,4},{3,5},{4,6}}),fixture(8,4,{{0,1,2},{1,3},{2,4},{3,5},{4,6},{5,7},{0,6}})};
    std::vector<std::vector<std::vector<int>>> prefixes={{{},{0},{0,2},{0,2,4}},{{},{3},{3,1},{3,1,5}},{{},{6},{6,0},{6,0,3}}};
    std::vector<int> changed(3,0);
    for(std::size_t f=0;f<fixtures.size();++f)for(const auto& p:prefixes[f]){
        const auto& in=fixtures[f];int parent=lower_bound(in,p),upper=parent+2;auto reference=frozen(in,p,upper);std::vector<int> remaining;
        for(int j=0;j<in.n;++j)if(std::find(p.begin(),p.end(),j)==p.end())remaining.push_back(j);
        check(ranked_job_ids(in,p,remaining,upper)==reference.ranks,"T5 unchanged full TSB ranking");
        auto old=*std::min_element(reference.stats.begin(),reference.stats.end(),[&](const Statistics& a,const Statistics& b){return independent_before(a,b,BranchPolicy::MLSB,2);});
        auto diagnostic_file=std::filesystem::temp_directory_path()/"ssp_diagnostic_decision_test.jsonl";
        MlsbScoringDiagnostic diagnostic(diagnostic_file.string(),"tiny");
        std::uint64_t diagnostic_probes=0,plain_probes=0;KtnsCounts plain_calls,diagnostic_calls;int plain_job,diagnostic_job;
        {KtnsScope scope(plain_calls,KtnsPhase::Baseline);plain_job=choose_next_job(in,p,remaining,upper,BranchPolicy::MLSB,plain_probes);}
        {KtnsScope scope(diagnostic_calls,KtnsPhase::Baseline);diagnostic_job=choose_next_job(in,p,remaining,upper,BranchPolicy::MLSB,diagnostic_probes,&diagnostic);}
        check(plain_job==diagnostic_job && plain_probes==diagnostic_probes && plain_calls.total==diagnostic_calls.total,"diagnostic decision/probe/KTNS invariance");
        const auto& captured=diagnostic.last_candidates();check(captured.size()==reference.stats.size(),"diagnostic shortlist length");
        for(std::size_t k=0;k<captured.size();++k){const auto& a=captured[k];const auto& b=reference.stats[k];check(a.job==b.job && a.n1==b.n1 && a.n2==b.n2 && a.l1==b.l1 && a.l2==b.l2 && a.tsb==b.tsb && balanced(a,2)==a.n2*4+a.l2,"diagnostic frozen shortlist statistics");}
        for(std::size_t i=0;i<policies.size();++i){auto expected=*std::min_element(reference.stats.begin(),reference.stats.end(),[&](const Statistics& a,const Statistics& b){return independent_before(a,b,policies[i],2);});check(diagnostic.counts().selected_job_ids[i].count(expected.job)==1,"diagnostic independent tuple argmin");}
        diagnostic.finish();std::filesystem::remove(diagnostic_file);
        for(std::size_t i=0;i<policies.size();++i){auto policy=policies[i];std::uint64_t probes=0;
            int actual=choose_next_job(in,p,remaining,upper,policy,probes);
            auto expected=*std::min_element(reference.stats.begin(),reference.stats.end(),[&](const Statistics& a,const Statistics& b){return independent_before(a,b,policy,2);});
            check(actual==expected.job,"T1/T5 exact scorer decision");check(probes==reference.probes,"T1/T5 exact historical probe count");
            check(std::find(reference.ranks.begin(),reference.ranks.begin()+std::min(std::size_t(3),reference.ranks.size()),actual)!=reference.ranks.begin()+std::min(std::size_t(3),reference.ranks.size()),"T5 selected outside shortlist");
            if(i)changed[i-1]+=actual!=old.job;
        }
    }
    auto a=from_gaps({9,9,9},0),b=from_gaps({1,1,1,1},1);
    check(before(a,b,BranchPolicy::MLSB,10),"T2 old N2 primary");
    for(auto policy:{BranchPolicy::MLSBLinear,BranchPolicy::MLSBQuadratic,BranchPolicy::MLSBBalanced})check(before(b,a,policy,10),"T2 gap-aware primary");
    check(a.l1==27 && a.l2==243 && balanced(a,10)==543 && balanced(b,10)==404,"T2 exact squared/balanced algebra");
    Statistics empty;check(empty.n2==0 && empty.l1==0 && empty.l2==0 && balanced(empty,10)==0,"T2 empty grandchildren");
    auto c=from_gaps({2,2},0),d=from_gaps({1,3},1);check(c.l1==d.l1 && before(c,d,BranchPolicy::MLSBQuadratic,10),"T2 equal L1 different squares");
    // Exhaustive small statistic combinations independently exercise every key and tie breaker.
    std::vector<Statistics> stats;
    for(int n2=0;n2<3;++n2)for(int l1=0;l1<3;++l1)for(int l2=0;l2<3;++l2)for(int n1=0;n1<2;++n1)for(int tsb=0;tsb<2;++tsb)for(int job=0;job<2;++job)stats.push_back({std::uint64_t(n2),std::uint64_t(l1),std::uint64_t(l2),std::uint64_t(n1),static_cast<long double>(tsb),job});
    for(auto policy:policies)for(const auto& x:stats)for(const auto& y:stats)check(before(x,y,policy,2)==independent_before(x,y,policy,2),"T2 tie-break tuple order");
    check((static_cast<long double>(a.n2)+static_cast<long double>(a.l2)/100)>(static_cast<long double>(b.n2)+static_cast<long double>(b.l2)/100),"T2 normalized balanced equivalence");
    auto max=std::numeric_limits<std::uint64_t>::max();int overflows=0;
    try{checked_add(max,1);}catch(const std::overflow_error&){++overflows;}
    try{checked_multiply(max,2);}catch(const std::overflow_error&){++overflows;}
    try{Statistics s;s.l2=max;add_gap(s,1);}catch(const std::overflow_error&){++overflows;}
    try{Statistics s;add_gap(s,max);}catch(const std::overflow_error&){++overflows;}
    try{Statistics s;s.n2=max;balanced(s,2);}catch(const std::overflow_error&){++overflows;}
    try{Statistics s;balanced(s,max);}catch(const std::overflow_error&){++overflows;}
    check(overflows==6,"T2 checked overflow paths");
    bool zero_rejected=false;try{before(a,b,BranchPolicy::MLSBLinear,0);}catch(const std::logic_error&){zero_rejected=true;}check(zero_rejected,"T2 zero parent gap");
    auto file=std::filesystem::temp_directory_path()/"ssp_gap_tiny_initial.txt";
    std::vector<Instance> integration={load_instance(std::string(FIXTURE_DIR)+"/repeated_tools.ssp"),fixture(3,3,{{0},{1},{2}}),fixtures[0]};
    for(const auto& in:integration){std::vector<int> order(in.n);std::iota(order.begin(),order.end(),0);int optimum=std::numeric_limits<int>::max();
        do{optimum=std::min(optimum,ktns_cost(in,order));}while(std::next_permutation(order.begin(),order.end()));
        {std::ofstream out(file);for(int j:order)out<<j<<' ';out<<'\n';}
        for(auto policy:{BranchPolicy::MLSBLinear,BranchPolicy::MLSBQuadratic,BranchPolicy::MLSBBalanced}){SolveOptions options;options.policy=policy;options.time_limit_s=0;options.initial_order_file=file.string();auto result=solve(in,options);
            check(result.status=="OPTIMAL" && result.objective==optimum && ktns_cost(in,result.permutation)==result.objective && result.objective<=result.initial_objective,"T3 tiny exact integration");
            if(in.c==in.m)check(result.search_nodes==0 && result.branch_decisions==0 && result.expert_probe_nodes==0,"T3 new policy root proof counters");
            auto sorted=result.permutation;std::sort(sorted.begin(),sorted.end());check(sorted==order,"T3 complete permutation");}
    }
    std::filesystem::remove(file);
    std::cout<<"Gap MLSB T1-T5: 12 historical states, exact shortlist/probe lock, key algebra/overflow, tiny optimal solves passed; changed fixture decisions linear/quadratic/balanced="<<changed[0]<<'/'<<changed[1]<<'/'<<changed[2]<<"\n";
}
