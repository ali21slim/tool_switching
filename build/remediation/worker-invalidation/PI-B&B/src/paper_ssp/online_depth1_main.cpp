#include "online_depth1.hpp"
#include <iostream>
using namespace paper_ssp;
int main(){try{
 std::string line;std::getline(std::cin,line);auto req=diagnostic_json::parse(line);
 auto online_start=depth1::Clock::now();
 online_depth1::Context c(load_instance(req.at("instance").s()));
 bool timed=req.o.count("timing_metadata")&&req.at("timing_metadata").b();
 if(timed)c.actual.start=online_start;
 if(req.o.count("seconds"))c.actual.seconds=diagnostic_json::parse_seconds(req.at("seconds"));
 if(req.o.count("memo_limit"))c.actual.maxmemo=req.at("memo_limit").u();
 if(req.o.count("small_cap"))c.options.small_cap=diagnostic_json::parse_seconds(req.at("small_cap"));
 if(req.o.count("large_cap"))c.options.large_cap=diagnostic_json::parse_seconds(req.at("large_cap"));
 if(req.o.count("campaign_deadlines"))c.strict_parent_deadline=req.at("campaign_deadlines").b();
 std::ofstream trace(req.at("trace").s(),std::ios::app);if(!trace)throw std::runtime_error("trace open failed");
 const int initial=c.actual.U;
 std::ofstream starts;
 if(c.strict_parent_deadline&&req.o.count("decision_starts")){
  starts.open(req.at("decision_starts").s(),std::ios::app);if(!starts)throw std::runtime_error("decision start log open failed");
  c.starting_decision=[&](const P&p){
   J row=J::object({{"prefix",diagnostic_json::ints(p)},{"remaining",diagnostic_json::ints(c.actual.model.rest(p))},
    {"remaining_n",int(c.actual.model.rest(p).size())},{"depth",int(p.size()-c.actual.model.seed().size())},
    {"U",c.actual.U},{"incumbent_solution",diagnostic_json::ints(c.actual.best)},
    {"initial_incumbent",initial},{"PI_job",c.actual.model.job(p)},{"selected_job",c.actual.model.job(p)},
    {"decision_ordinal",c.decisions+1},{"state_visit_id",c.actual.nodes},
    {"online_wall_seconds",depth1::real(depth1::seconds(online_start))},
    {"mixed_trajectory_before_decision",c.mixed},{"mixed_trajectory",c.mixed},
    {"incumbent_mode","evolving"},{"source","online_depth1_trajectory"}});
   starts<<row.dump()<<'\n'<<std::flush;if(!starts)throw std::runtime_error("decision start log write failed");
  };
 }
 if(timed&&req.o.count("timing_start_path")){
  std::ofstream metadata(req.at("timing_start_path").s());
  metadata<<J::object({{"initial_incumbent",initial},{"clock_origin","before_instance_load"}}).dump()<<'\n'<<std::flush;
  if(!metadata)throw std::runtime_error("timing metadata write failed");
 }
 c.emit=[&](const J&r){J row=r;if(timed){
  row["online_wall_seconds"]=depth1::real(depth1::seconds(online_start));
  row["cumulative_probe_seconds"]=depth1::real(c.probe_seconds);
  row["initial_incumbent"]=initial;
 }trace<<row.dump()<<'\n'<<std::flush;if(!trace)throw std::runtime_error("trace write failed");};
 auto result=c.run();if(timed){
  result["online_wall_seconds"]=depth1::real(depth1::seconds(online_start));
  result["main_dfs_seconds"]=depth1::real(c.actual.elapsed()-c.probe_seconds);
 }std::cout<<result.dump()<<'\n';return result.at("complete").b()?0:2;
 }catch(const std::exception&ex){std::cout<<J::object({{"status","INVALID"},{"error",ex.what()}}).dump()<<'\n';return 4;}}
