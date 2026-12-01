#include "mlsb_capture.hpp"
#include "diagnostic_json.hpp"
#include <iomanip>
#include <limits>
#include <locale>
#include <sstream>
#include <stdexcept>
std::string mlsb_long_double(long double x){std::ostringstream s;s.imbue(std::locale::classic());s<<std::setprecision(std::numeric_limits<long double>::max_digits10)<<x;return s.str();}
MlsbStateCapture::MlsbStateCapture(const std::string& path,const std::string& instance_id):stream_(path),instance_id_(instance_id){if(!stream_)throw std::invalid_argument("cannot open MLSB capture path: "+path);stream_.exceptions(std::ios::badbit|std::ios::failbit);}
void MlsbStateCapture::finish(){stream_.flush();stream_.close();}
void MlsbStateCapture::decision(const std::vector<int>& prefix,const std::vector<int>& remaining,int upper,int parent_bound,const std::vector<mlsb_scoring::Statistics>& candidates,const std::vector<std::pair<int,long double>>& top5,int chosen,std::uint64_t probes){
    using diagnostic_json::J;++ordinal_;if(remaining.size()<5)return;
    if(candidates.size()!=3 || top5.size()!=5 || upper<=parent_bound)throw std::logic_error("invalid capture state");
    auto best=candidates.front();for(const auto& c:candidates)if(mlsb_scoring::before(c,best,BranchPolicy::MLSB,upper-parent_bound))best=c;
    if(best.job!=chosen)throw std::logic_error("capture changed original MLSB choice");
    J r=J::object({{"schema_version",1},{"instance_id",instance_id_},{"decision_ordinal",ordinal_},{"depth",int(prefix.size())},{"prefix",diagnostic_json::ints(prefix)},{"remaining",diagnostic_json::ints(remaining)},{"incumbent_U",upper},{"parent_LB",parent_bound},{"original_chosen_job",chosen},{"original_expert_probe_nodes_after_decision",probes}});
    r["tsb_top5_ids"]=J::array();r["tsb_top5_scores"]=J::array();for(auto [job,score]:top5){r["tsb_top5_ids"].a.emplace_back(job);r["tsb_top5_scores"].a.emplace_back(mlsb_long_double(score));}
    r["top3_records"]=J::array();for(const auto& c:candidates)r["top3_records"].a.push_back(J::object({{"id",c.job},{"N1",c.n1},{"N2",c.n2},{"L1",c.l1},{"L2",c.l2},{"TSB",mlsb_long_double(c.tsb)}}));
    stream_<<r.dump()<<'\n';++records_;
}
