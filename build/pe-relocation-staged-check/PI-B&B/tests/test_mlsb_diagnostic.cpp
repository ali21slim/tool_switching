#include "mlsb_diagnostic.hpp"
#include "ktns.hpp"
#include "solver.hpp"
#include "bounds.hpp"
#include <algorithm>
#include <numeric>
#include <filesystem>
#include <fstream>
#include <limits>

void check(bool,const char*);
void test_mlsb_diagnostic() {
    using mlsb_scoring::Statistics;
    auto path=std::filesystem::temp_directory_path()/"ssp_diagnostic_algebra.jsonl";
    MlsbScoringDiagnostic d(path.string(),"synthetic");
    std::vector<Statistics> ab={{3,27,243,1,0,0},{4,4,4,1,0,1},{5,50,500,1,0,2}};
    for(int i=0;i<120;++i)d.record({}, {0,1,2},10,0,ab,0);
    check(d.counts().selected_job_ids[0].at(0)==120,"fixed original ID");
    for(int p=1;p<4;++p)check(d.counts().selected_job_ids[p].at(1)==120,"fixed shadow ID");
    d.record({}, {1,2},1,0,{{0,0,0,0,0,2},{0,0,0,0,0,1}},1);
    d.record({}, {0,1},1,0,{{2,4,8,2,0,0},{2,4,10,1,0,1}},1);
    check(d.counts().selected_job_ids[0].at(1)==2 && d.counts().selected_job_ids[1].at(1)==122,"tied primary secondary keys and ascending ID");
    check(d.counts().selected_job_ids[2].at(0)==1 && d.counts().selected_job_ids[3].at(0)==1,"G=1 quadratic and balanced fixed ID");
    check(d.counts().decisions==122 && d.counts().all_agree==1 && d.counts().any_disagreement==121 && d.sample_lines()==100,"bounded disagreement-only trace");
    for(int p=0;p<4;++p)check(d.counts().primary_best_tie[p]+d.counts().primary_unique_best[p]==122,"primary count partition");
    for(int p=0;p<3;++p)check(d.counts().strict_primary[p]+d.counts().tie_broken[p]==d.counts().disagreements[p],"classification partition");
    bool overflow=false;try{Statistics s;s.l2=std::numeric_limits<std::uint64_t>::max();mlsb_scoring::add_gap(s,1);}catch(const std::overflow_error&){overflow=true;}check(overflow,"diagnostic L2 overflow");
    overflow=false;try{d.record({}, {0,1},2,0,{{std::numeric_limits<std::uint64_t>::max(),0,0,0,0,0},{1,1,1,1,0,1}},1);}catch(const std::overflow_error&){overflow=true;}check(overflow,"diagnostic balanced overflow");
    d.finish();std::ifstream f(path);std::string line;int lines=0;while(std::getline(f,line)){++lines;check(line.find("\"decision_ordinal\":"+std::to_string(lines)+",")!=std::string::npos,"sample visitation order");}check(lines==100,"trace cap");f.close();std::filesystem::remove(path);
    auto initial=std::filesystem::temp_directory_path()/"ssp_diagnostic_initial.txt";
    Instance in{5,6,3,{{1,1,0,0,0,0},{0,1,1,0,0,0},{0,0,1,1,0,0},{0,0,0,1,1,0},{1,0,0,0,0,1}}};
    std::vector<int> permutation={0,1,2,3,4},worst;int upper=-1;
    do{int cost=ktns_cost(in,permutation);if(cost>upper){upper=cost;worst=permutation;}}while(std::next_permutation(permutation.begin(),permutation.end()));
    check(upper>lower_bound(in,{}),"feasible nontrivial diagnostic incumbent");
    {std::ofstream s(initial);for(int j:worst)s<<j<<' ';s<<'\n';}
    SolveOptions options;options.policy=BranchPolicy::MLSB;options.time_limit_s=0;options.initial_order_file=initial.string();auto a=solve(in,options);
    MlsbScoringDiagnostic full(path.string(),"tiny");options.mlsb_diagnostic=&full;auto b=solve(in,options);full.finish();
    check(a.status==b.status && a.objective==b.objective && a.permutation==b.permutation && a.search_nodes==b.search_nodes && a.search_leaves==b.search_leaves && a.bound_prunes==b.bound_prunes && a.branch_decisions==b.branch_decisions && a.expert_probe_nodes==b.expert_probe_nodes,"tiny whole tree exact invariance");
    check(a.search_nodes>0 && full.counts().decisions>0,"nontrivial whole tree exercised");
    std::filesystem::remove(initial);std::filesystem::remove(path);
}
