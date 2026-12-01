#include "mlsb_diagnostic.hpp"
#include <algorithm>
#include <iomanip>
#include <limits>
#include <locale>
#include <set>
#include <sstream>
#include <stdexcept>

namespace {
constexpr const char* policies[]={"original","linear","quadratic","balanced"};
constexpr const char* pairs[]={"original_vs_linear","original_vs_quadratic","original_vs_balanced","linear_vs_quadratic","linear_vs_balanced","quadratic_vs_balanced"};
constexpr int left[]={0,0,0,1,1,2},right[]={1,2,3,2,3,3};
constexpr const char* buckets[]={"0-2","3-5","6-8","9-11","12+"};
constexpr BranchPolicy bp[]={BranchPolicy::MLSB,BranchPolicy::MLSBLinear,BranchPolicy::MLSBQuadratic,BranchPolicy::MLSBBalanced};
std::string quote(const std::string& value) {
    std::ostringstream s;s<<'"';
    for(unsigned char c:value) {if(c=='"' || c=='\\')s<<'\\'<<c;else if(c<32)s<<"\\u"<<std::hex<<std::setw(4)<<std::setfill('0')<<int(c)<<std::dec;else s<<c;}
    s<<'"';return s.str();
}
template<class Values> void array(std::ostream& s,const Values& values) {
    s<<'[';bool first=true;for(const auto& v:values){if(!first)s<<',';first=false;s<<v;}s<<']';
}
std::string counters(const MlsbDiagnosticCounts& c) {
    std::ostringstream s;s<<"{\"total_scored_decisions\":"<<c.decisions<<",\"all_agree\":"<<c.all_agree<<",\"any_disagreement\":"<<c.any_disagreement<<",\"shortlist_size\":";array(s,c.shortlist_size);
    s<<",\"four_distinct_choice_count\":";array(s,c.unique_choices);
    s<<",\"pairwise_disagreements\":{";
    for(int p=0;p<6;++p){if(p)s<<',';s<<quote(pairs[p])<<':'<<c.disagreements[p];}
    s<<"},\"policies\":{";
    for(int p=0;p<4;++p){if(p)s<<',';s<<quote(policies[p])<<":{\"primary_best_tie\":"<<c.primary_best_tie[p]<<",\"all_primary_equal\":"<<c.all_primary_equal[p]<<",\"primary_unique_best\":"<<c.primary_unique_best[p]<<",\"selected_tsb_ranks\":";array(s,c.ranks[p]);s<<",\"distinct_primary_scores\":";array(s,c.distinct_primary_scores[p]);s<<",\"selected_job_ids\":{";bool first=true;for(auto [job,n]:c.selected_job_ids[p]){if(!first)s<<',';first=false;s<<quote(std::to_string(job))<<':'<<n;}s<<"}}";}
    s<<"},\"alternatives\":{";
    for(int p=1;p<4;++p){if(p>1)s<<',';s<<quote(policies[p])<<":{\"strict_primary_preference\":"<<c.strict_primary[p-1]<<",\"primary_tie_broken_differently\":"<<c.tie_broken[p-1]<<",\"original_not_primary_best\":"<<c.original_not_primary_best[p-1]<<'}';}
    s<<"}}";return s.str();
}
}
MlsbScoringDiagnostic::MlsbScoringDiagnostic(const std::string& path,const std::string& instance_id):instance_id_(instance_id),trace_(path) {
    if(!trace_)throw std::invalid_argument("cannot open MLSB diagnostic trace: "+path);
    trace_.exceptions(std::ios::badbit|std::ios::failbit);trace_.imbue(std::locale::classic());
}
void MlsbScoringDiagnostic::finish(){trace_.flush();trace_.close();}
void MlsbScoringDiagnostic::record(const std::vector<int>& prefix,const std::vector<int>& remaining,int upper,int parent_bound,const std::vector<mlsb_scoring::Statistics>& candidates,int actual_job) {
    using namespace mlsb_scoring;
    if(upper<=parent_bound || remaining.size()<2 || candidates.empty() || candidates.size()>3)throw std::logic_error("invalid MLSB diagnostic state");
    const auto G=static_cast<std::uint64_t>(upper-parent_bound);const auto K=candidates.size();
    std::array<std::size_t,4> chosen{};std::array<std::array<std::uint64_t,3>,4> primary{};
    std::array<int,4> ids{},ties{},distinct{};
    for(std::size_t k=0;k<K;++k){const auto& c=candidates[k];primary[0][k]=c.n2;primary[1][k]=c.l1;primary[2][k]=c.l2;primary[3][k]=balanced(c,G);}
    for(int p=0;p<4;++p){
        for(std::size_t k=1;k<K;++k)if(before(candidates[k],candidates[chosen[p]],bp[p],G))chosen[p]=k;
        ids[p]=candidates[chosen[p]].job;std::set<std::uint64_t> values;
        for(std::size_t k=0;k<K;++k){values.insert(primary[p][k]);ties[p]+=primary[p][k]==primary[p][chosen[p]];}
        distinct[p]=static_cast<int>(values.size());
    }
    if(ids[0]!=actual_job)throw std::logic_error("diagnostic shadow original differs from actual MLSB choice");
    std::array<bool,6> mismatch{};for(int p=0;p<6;++p)mismatch[p]=ids[left[p]]!=ids[right[p]];
    auto unique=std::set<int>(ids.begin(),ids.end()).size();bool any=unique>1;std::array<std::string,3> classification{};
    for(int p=1;p<4;++p)if(ids[p]!=ids[0]){
        auto a=primary[p][chosen[p]],b=primary[p][chosen[0]];if(a>b)throw std::logic_error("shadow selection has worse primary score");
        classification[p-1]=a<b?"strict_primary_preference":"primary_tie_broken_differently";
    }
    auto accumulate=[&](MlsbDiagnosticCounts& c){
        ++c.decisions;++c.shortlist_size[K];++c.unique_choices[unique];if(any)++c.any_disagreement;else ++c.all_agree;
        for(int p=0;p<6;++p)c.disagreements[p]+=mismatch[p];
        for(int p=0;p<4;++p){c.primary_best_tie[p]+=ties[p]>=2;c.primary_unique_best[p]+=ties[p]==1;c.all_primary_equal[p]+=ties[p]==int(K);++c.ranks[p][chosen[p]+1];++c.distinct_primary_scores[p][distinct[p]];++c.selected_job_ids[p][ids[p]];}
        for(int p=1;p<4;++p){c.strict_primary[p-1]+=classification[p-1]=="strict_primary_preference";c.tie_broken[p-1]+=classification[p-1]=="primary_tie_broken_differently";c.original_not_primary_best[p-1]+=primary[p][chosen[0]]>primary[p][chosen[p]];}
    };
    accumulate(total_);accumulate(depths_[std::min<std::size_t>(4,prefix.size()/3)]);last_=candidates;
    if(any && sample_lines_<100){
        trace_<<"{\"schema_version\":1,\"instance_id\":"<<quote(instance_id_)<<",\"decision_ordinal\":"<<total_.decisions<<",\"depth\":"<<prefix.size()<<",\"prefix_job_ids\":";array(trace_,prefix);
        trace_<<",\"U\":"<<upper<<",\"LB_parent\":"<<parent_bound<<",\"gap_G\":"<<G<<",\"remaining_job_ids\":";array(trace_,remaining);
        trace_<<",\"top3_candidate_ids\":[";for(std::size_t k=0;k<K;++k){if(k)trace_<<',';trace_<<candidates[k].job;}trace_<<"],\"candidates\":[";
        for(std::size_t k=0;k<K;++k){if(k)trace_<<',';auto c=candidates[k];std::ostringstream tsb;tsb.imbue(std::locale::classic());tsb<<std::setprecision(std::numeric_limits<long double>::max_digits10)<<c.tsb;trace_<<"{\"job_id\":"<<c.job<<",\"N1\":"<<c.n1<<",\"N2\":"<<c.n2<<",\"L1\":"<<c.l1<<",\"L2\":"<<c.l2<<",\"B\":"<<primary[3][k]<<",\"TSB\":"<<quote(tsb.str())<<'}';}
        trace_<<"],\"selected_job_ids\":{";for(int p=0;p<4;++p){if(p)trace_<<',';trace_<<quote(policies[p])<<':'<<ids[p];}trace_<<"},\"pairwise_disagreement\":{";for(int p=0;p<6;++p){if(p)trace_<<',';trace_<<quote(pairs[p])<<':'<<(mismatch[p]?"true":"false");}trace_<<"},\"primary_best_tie_counts\":{";for(int p=0;p<4;++p){if(p)trace_<<',';trace_<<quote(policies[p])<<':'<<ties[p];}trace_<<"},\"disagreement_classification\":{";for(int p=1;p<4;++p){if(p>1)trace_<<',';trace_<<quote(policies[p])<<':'<<(classification[p-1].empty()?"null":quote(classification[p-1]));}trace_<<"}}\n";++sample_lines_;
    }
}
std::string MlsbScoringDiagnostic::json() const {
    std::ostringstream s;s<<"{\"schema_version\":1,\"total_scored_decisions\":"<<total_.decisions<<",\"skipped_singleton_decisions\":0,\"sample_lines\":"<<sample_lines_<<",\"totals\":"<<counters(total_)<<",\"depth_buckets\":{";
    for(int d=0;d<5;++d){if(d)s<<',';s<<quote(buckets[d])<<':'<<counters(depths_[d]);}s<<"}}";return s.str();
}
