#include "core.hpp"
#include "hgs_cbb.hpp"
#include "students.hpp"
#include <fstream>
#include <iostream>
#include <memory>
using namespace paper_ssp;
int main(){
 const auto wall_start=depth1::Clock::now();
 try{
 std::string line;
 std::getline(std::cin,line);
 const auto request=diagnostic_json::parse(line);
 const auto mode=request.at("mode").s();
 const double seconds=request.o.count("seconds")?diagnostic_json::parse_seconds(request.at("seconds")):900.;
 const auto loading=depth1::Clock::now();
 const Instance in=load_instance(request.at("instance").s());
 const double instance_loading=depth1::seconds(loading);
 const auto preparing=depth1::Clock::now();
 Engine e(in);
 e.start=wall_start;
 e.seconds=seconds;
 if(request.o.count("memo_limit"))e.maxmemo=request.at("memo_limit").u();
 if(request.o.count("bounds_cache_limit"))e.max_bounds_cache=request.at("bounds_cache_limit").u();
 const auto preparing_incumbent=depth1::Clock::now();
 P order(in.n);
 std::iota(order.begin(),order.end(),0);
 if(request.o.count("order"))order=diagnostic_json::ints(request.at("order"));
 validate_jobs(order,in.n,mode!="trp");
 e.best=order;
 e.U=e.model.iga(order);
 const bool exact_search=mode=="paper_pi"||mode=="paper_pe";
 const bool optimization=exact_search||mode=="paper_pi_h"||mode=="paper_cbb";
 const bool probe=mode=="oracle"||mode=="naive"||mode=="fixed"||mode=="frozen_dfs"||mode=="capture";
 const bool has_cutoff=request.o.count("cutoff")!=0;
 if(has_cutoff&&(!exact_search||request.o.count("U")))
  throw std::invalid_argument("cutoff requires an exact PI/PE search without U");
 const int cutoff=has_cutoff?request.at("cutoff").i():0;
 if(request.o.count("U")){
  const int supplied=request.at("U").i();
  if(optimization&&supplied!=e.U)
   throw std::invalid_argument("U does not match the verified incumbent objective");
  if(probe){
   if(request.o.count("order")&&supplied!=e.U)
    throw std::invalid_argument("U does not match the supplied incumbent witness");
   e.U=supplied;
  }
 }
 if(optimization)verify_incumbent(e.model,order,e.U);
 double incumbent_seconds=depth1::seconds(preparing_incumbent);
 if(has_cutoff)e.U=std::min(e.U,cutoff);
 const P original_seed=e.model.seed();
 const std::string scope_name=mode=="paper_pe"?"prefix":"subsequence";
 if(request.o.count("magazine")||request.o.count("magazines"))
  throw std::invalid_argument("Magazine state is reconstructed from the sequence");
 P prefix;
 if(request.o.count("prefix")){
  prefix=diagnostic_json::ints(request.at("prefix"));
  validate_jobs(prefix,in.n);
 }
 const bool residual=!prefix.empty()&&(exact_search||mode=="paper_pi_h"||probe);
 if(!prefix.empty()&&mode=="paper_cbb")
  throw std::invalid_argument("paper_cbb requires a full instance");
 P seed=mode=="paper_pe"?prefix:original_seed;
 if(residual&&mode!="paper_pe"){
  if(!is_subsequence(original_seed,prefix))
   throw std::invalid_argument("Residual must contain the PI seed in its original orientation");
  seed=prefix;
 }
 if(residual&&exact_search&&!request.o.count("order")&&!request.o.count("U")){
  const auto extend_incumbent=depth1::Clock::now();
  order=prefix;
  const auto remaining=e.model.rest(prefix);
  order.insert(order.end(),remaining.begin(),remaining.end());
  const int objective=e.model.iga(order);
  verify_incumbent(e.model,order,objective);
  e.best=order;
  e.U=has_cutoff?std::min(objective,cutoff):objective;
  incumbent_seconds+=depth1::seconds(extend_incumbent);
 }
 const P& state_prefix=request.o.count("prefix")?prefix:seed;
 if(request.o.count("remaining")){
  P remaining=diagnostic_json::ints(request.at("remaining"));
  validate_jobs(remaining,in.n);
  std::sort(remaining.begin(),remaining.end());
  if(remaining!=e.model.rest(state_prefix))
   throw std::invalid_argument("remaining must be the complement of prefix");
 }
 if(request.o.count("remaining_n")&&request.at("remaining_n").i()!=in.n-int(state_prefix.size()))
  throw std::invalid_argument("remaining_n does not match prefix");
 const auto in_scope=[&](const P& candidate){
  if(!residual)return true;
  return mode=="paper_pe"?std::equal(prefix.begin(),prefix.end(),candidate.begin()):
                         is_subsequence(prefix,candidate);
 };
 const P& reported_prefix=mode=="bounds"?prefix:seed;
 J out=J::object({{"mode",mode},{"hgs_seed",42},{"status","COMPLETE"},
  {"original_seed",diagnostic_json::ints(original_seed)},
  {"prefix",diagnostic_json::ints(reported_prefix)},
  {"original_n",in.n},{"remaining_n",in.n-int(reported_prefix.size())}});
 std::string status="COMPLETE";
 const double initialization=depth1::seconds(preparing);
 const auto policy=request.o.count("branching_policy")?request.at("branching_policy").s():"pi";
 if(std::find(students::policies.begin(),students::policies.end(),policy)==students::policies.end())
  throw std::invalid_argument("unknown branching policy");
 if(policy!="pi"&&mode!="paper_pi"&&mode!="student_validate")
  throw std::invalid_argument("student branching is supported only by paper_pi");
 students::Accounting student_stats;
 if(request.o.count("strict_learned"))student_stats.strict=request.at("strict_learned").b();
 std::unique_ptr<students::Predictor> student;
 if(policy!="pi"){
  const auto setup=depth1::Clock::now();
  student=student_stats.or_published([&]{
   return std::make_unique<students::Predictor>(policy,request.at("model_path").s());
  },[]{return std::unique_ptr<students::Predictor>{};});
  student_stats.setup_seconds=depth1::seconds(setup);
  if(mode=="paper_pi"&&student)e.student_job=[&](const Model& model,const P& prefix){
   return student_stats.or_published([&]{return student_stats.choose(*student,model,prefix);},[&]{return model.job(prefix);});
  };
 }
 const int initial_objective=e.model.iga(order);
 const auto executing=depth1::Clock::now();
 try{
 if(mode=="trp"){auto result=e.model.ktns(order);out["iga"]=e.model.iga(order);out["ktns"]=result.first;out["magazines"]=J::array();for(auto&s:result.second)out["magazines"].a.push_back(diagnostic_json::ints(P(s.begin(),s.end())));}
 else if(mode=="bounds"){request.at("prefix");out["bounds"]=diagnostic_json::ints(e.bounds(prefix));out["L4"]=e.l4(prefix);}
 else if(mode=="certify"||mode=="screen"){if(in.n>8)throw std::invalid_argument("exhaustive certification limited to n<=8");int optimum=std::numeric_limits<int>::max();P permutation(in.n);std::iota(permutation.begin(),permutation.end(),0);do{e.check();int z=e.model.iga(permutation);if(z<optimum){optimum=z;order=permutation;}}while(std::next_permutation(permutation.begin(),permutation.end()));e.U=optimum;e.best=order;out["optimal_order"]=diagnostic_json::ints(order);if(mode=="screen"){auto b=e.bounds(seed);out["root_bounds"]=diagnostic_json::ints(b);out["baseline_nodes"]=b[3]>=e.U?U64(0):e.value(seed,false);}}
 else if(mode=="oracle"||mode=="naive"||mode=="fixed"){bool optimal=mode!="fixed";auto b=e.bounds(seed);out["root_bounds"]=diagnostic_json::ints(b);U64 v=e.value(seed,optimal,mode!="naive");out["internal_value"]=v;out["tree_nodes"]=b[3]>=e.U?U64(0):v;out["root_proof"]=b[3]>=e.U;out["Q"]=J::array();if(e.labels.count(seed)){for(auto [j,q]:e.labels[seed])out["Q"].a.push_back(J::object({{"job",j},{"cost",q}}));}}
 else if(mode=="student_validate"){
  out["states"]=J::array();
  if(request.at("states").type!=J::Array)throw std::invalid_argument("states must be an array");
  for(const auto& state:request.at("states").a){
   const auto prefix=diagnostic_json::ints(state);
   validate_jobs(prefix,in.n);
   if(int(prefix.size())>=in.n)
    throw std::invalid_argument("invalid student validation prefix");
   const auto rem=e.model.rest(prefix);const int pi=e.model.job(prefix);
   const auto x=mlp::features(e.model,prefix);
   J row=J::object({{"remaining",diagnostic_json::ints(rem)},{"PI_job",pi},{"features",mlp::matrix_json(x)},{"chosen",pi}});
   if(student){
    const auto scores=student->scores(x);
    row["scores"]=mlp::vector_json(scores);
    row["chosen"]=students::select(rem,scores,pi,student->higher());
   }
   out["states"].a.push_back(std::move(row));
  }
  out["synthetic_ties"]=diagnostic_json::ints({
   students::select({1,5,8},{2.,2.,1.},5,true),students::select({8,5,1},{3.,3.,2.},1,true),
   students::select({1,5,8},{2.,2.,3.},5,false),students::select({8,5,1},{2.,2.,3.},1,false),
   students::select({1,5},{1.,std::nextafter(1.,2.)},1,true)
  });
 }
 else if(mode=="capture"){e.capture(seed);}
 else if(mode=="hgs_test"){if(in.n>7||!request.at("test_fixture").b())throw std::invalid_argument("HGS direct mode is tiny-test only");HgsOptions options;options.iteration_limit=request.at("iterations").i();Hgs hgs(e.model,options,[&](){e.check();});auto result=hgs.run(order);e.U=result.cost;e.best=result.order;out["optimal_order"]=diagnostic_json::ints(result.order);out["initial_orders"]=J::array();for(auto&p:result.initial_orders)out["initial_orders"].a.push_back(diagnostic_json::ints(p));out["hgs_iga_evaluations"]=result.evaluations;out["hgs_iterations"]=result.iterations;out["seed_injections"]=result.seed_injections;out["initial_has_seed"]=result.initial_has_seed;}
 else if(mode=="paper_cbb"){e.check();CbbOptions options;if(request.o.count("test_fixture")){if(in.n>7||!request.at("test_fixture").b())throw std::invalid_argument("invalid CBB unit controls");if(request.o.count("preliminary"))options.preliminary=diagnostic_json::parse_seconds(request.at("preliminary"));if(request.o.count("pre_pe"))options.pe_preliminary=diagnostic_json::parse_seconds(request.at("pre_pe"));if(request.o.count("delta"))options.delta=std::stoi(request.at("delta").text);if(request.o.count("iterations"))options.hgs.iteration_limit=request.at("iterations").i();}auto result=cbb(e,options);for(auto&[key,value]:result.o)out[key]=value;status=result.at("status").s();}
 else if(exact_search||mode=="paper_pi_h"||mode=="frozen_dfs"){
  const bool pe=mode=="paper_pe";
  const bool freeze=mode=="frozen_dfs";
  // PE dominance may swap jobs across a fixed prefix boundary.
  const bool dominance=!(pe&&residual)&&(!request.o.count("dominance")||request.at("dominance").b());
  e.check();
  const int rootlb=pe?e.l4(seed):e.bounds(seed)[3];
  if(rootlb<e.U)e.dfs(seed,mode,freeze,dominance);
  e.check_time();
  out["tree_nodes"]=e.nodes;
  if(freeze)out["cutoff"]=e.U;
 }
 else throw std::invalid_argument("unknown paper mode");
 }catch(const Limit& ex){
  status=ex.what();
  if(probe&&mode!="capture")out["tree_nodes"]=J();
 }catch(const std::bad_alloc&){
  status="MEMORY_LIMIT";
 }
 const double operation_seconds=depth1::seconds(executing);
 out["status"]=status;
 if(optimization||mode=="certify"){
  const int objective=e.model.iga(e.best);
  verify_incumbent(e.model,e.best,objective);
  if(e.U!=objective&&(!has_cutoff||e.U!=cutoff||objective<cutoff))
   throw std::logic_error("Final incumbent and search bound disagree");
  const bool complete=status=="COMPLETE";
  const bool exact_method=mode!="paper_pi_h";
  const bool bound_has_witness=e.U==objective&&in_scope(e.best);
  const bool global=complete&&exact_method&&!residual&&bound_has_witness;
  const bool subtree=complete&&exact_method&&residual&&bound_has_witness;
  out["search_scope"]=residual?"residual_subtree":"global";
  if(residual)out["residual_constraint"]=scope_name;
  out["search_complete"]=complete;
  out["subtree_search_complete"]=complete&&residual&&exact_method;
  out["subtree_optimality_proven"]=subtree;
  out["global_optimality_proven"]=global;
  out["proven_optimal"]=global;
  out["exact"]=global;
  out["incumbent_in_scope"]=in_scope(e.best);
  out["no_improvement_proven"]=complete&&exact_method&&e.U==initial_objective&&objective==initial_objective;
  out["cutoff_certified"]=complete&&exact_method&&has_cutoff&&e.U==cutoff;
  if(has_cutoff)out["cutoff"]=cutoff;
  out["termination_reason"]=!complete?status:global?"PROVEN_OPTIMAL":
   subtree?"SUBTREE_OPTIMAL":out["cutoff_certified"].b()?"CUTOFF_CERTIFIED":
   exact_method&&residual?"SUBTREE_EXHAUSTED":"COMPLETE";
  out["optimal_order"]=diagnostic_json::ints(e.best);
  if(exact_search||mode=="paper_pi_h")out["tree_nodes"]=e.nodes;
  e.U=objective;
 }else if(probe){
  out["search_scope"]="fixed_bound_probe";
  out["search_complete"]=status=="COMPLETE";
  out["proven_optimal"]=false;
  out["exact"]=false;
  out["cutoff"]=e.U;
 }
 if(mode=="paper_pi"){
  out["branching_policy"]=policy;
  out["tree_nodes"]=e.nodes;
  out["branching_decisions"]=e.job_selection_count;
  out["scored_decisions"]=student_stats.scored_nodes;
  out["feature_seconds"]=depth1::real(student_stats.feature_seconds);
  out["inference_seconds"]=depth1::real(student_stats.inference_seconds);
  out["model_load_setup_seconds"]=depth1::real(student_stats.setup_seconds);
  out["initial_objective"]=initial_objective;
  out["solver_wall_seconds"]=depth1::real(depth1::seconds(wall_start));
 }
 if(mode=="paper_pi"||mode=="student_validate")student_stats.record(out);
 if(mode=="capture"){out["captures"]=e.captured;out["capture_visits"]=e.nodes;}
 if(mode=="oracle"&&status=="COMPLETE"){out["exact_labels"]=J::array();for(const auto& [p,qs]:e.labels){J row=J::object({{"prefix",diagnostic_json::ints(p)},{"Q",J::array()}});auto best=*std::min_element(qs.begin(),qs.end(),[](auto a,auto b){return std::make_pair(a.second,a.first)<std::make_pair(b.second,b.first);});row["winning_job"]=best.first;row["value"]=best.second;for(auto [j,q]:qs)row["Q"].a.push_back(J::object({{"job",j},{"cost",q}}));out["exact_labels"].a.push_back(row);}}
 out["instance_loading_seconds"]=depth1::real(instance_loading);
 out["initialization_including_incumbent_seconds"]=depth1::real(initialization);
 out["incumbent_construction_seconds"]=depth1::real(incumbent_seconds);
 if(exact_search||mode=="paper_pi_h")out["native_search_seconds"]=depth1::real(operation_seconds);
 if(mode=="paper_cbb")out["combined_search_and_preprocessing_seconds"]=depth1::real(operation_seconds);
 out["total_wall_seconds"]=depth1::real(depth1::seconds(wall_start));
 out["objective"]=e.U;out["seed"]=diagnostic_json::ints(seed);out["PI_first_job"]=e.model.rest(seed).empty()?J():J(e.model.job(seed));out["bound_evals"]=e.bound_evals;out["MST_evals"]=e.mst_evals;out["cache_hits"]=e.cache_hits;out["bounds_cache_entries"]=U64(e.bounds_cache.size());out["unique_DP_states"]=U64(e.memo.size());out["label_states"]=U64(e.labels.size());out["prunes"]=e.prunes;out["dominance5"]=e.dom5;out["dominance6"]=e.dom6;out["heuristic_fathoms"]=e.heuristic_fathoms;out["elapsed_seconds"].type=J::Number;out["elapsed_seconds"].text=std::to_string(e.elapsed());std::cout<<out.dump()<<'\n';return status=="COMPLETE"?0:2;
 }catch(const std::exception& ex){std::cout<<J::object({{"status","INVALID"},{"error",ex.what()}}).dump()<<'\n';return 4;}}
