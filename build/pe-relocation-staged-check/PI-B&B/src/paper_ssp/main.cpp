#include "core.hpp"
#include "hgs_cbb.hpp"
#include "students.hpp"
#include <fstream>
#include <iostream>
#include <memory>
using namespace paper_ssp;
int main(){const auto wall_start=depth1::Clock::now();try{std::string line;std::getline(std::cin,line);auto request=diagnostic_json::parse(line);auto mode=request.at("mode").s();Instance in=load_instance(request.at("instance").s());Engine e(in);if(request.o.count("seconds"))e.seconds=std::stod(request.at("seconds").text);if(request.o.count("memo_limit"))e.maxmemo=request.at("memo_limit").u();P order(in.n);std::iota(order.begin(),order.end(),0);if(request.o.count("order"))order=diagnostic_json::ints(request.at("order"));{auto sorted=order;std::sort(sorted.begin(),sorted.end());P valid(in.n);std::iota(valid.begin(),valid.end(),0);if(mode!="trp"&&sorted!=valid)throw std::invalid_argument("invalid full incumbent permutation");if(mode=="trp"){S seen;for(int j:order)if(j<0||j>=in.n||!seen.insert(j).second)throw std::invalid_argument("invalid TRP subsequence");}}e.best=order;e.U=e.model.iga(order);if(request.o.count("U"))e.U=request.at("U").i();P original_seed=e.model.seed(),seed=original_seed;if(request.o.count("prefix")&&mode!="bounds"&&mode!="trp"){seed=diagnostic_json::ints(request.at("prefix"));S seen;for(int j:seed){if(j<0||j>=in.n||!seen.insert(j).second)throw std::invalid_argument("invalid residual prefix");}for(int j:original_seed)if(!seen.count(j))throw std::invalid_argument("residual omitted PI seed");if(original_seed.size()==2&&std::find(seed.begin(),seed.end(),original_seed[0])>std::find(seed.begin(),seed.end(),original_seed[1]))throw std::invalid_argument("reversed PI seed orientation");}J out=J::object({{"mode",mode},{"hgs_seed",42},{"status","COMPLETE"},{"original_seed",diagnostic_json::ints(original_seed)},{"prefix",diagnostic_json::ints(seed)},{"original_n",in.n},{"remaining_n",in.n-int(seed.size())}});std::string status="COMPLETE";
 const auto policy=request.o.count("branching_policy")?request.at("branching_policy").s():"pi";
 if(std::find(students::policies.begin(),students::policies.end(),policy)==students::policies.end())
  throw std::invalid_argument("unknown branching policy");
 if(policy!="pi"&&mode!="paper_pi"&&mode!="student_validate")
  throw std::invalid_argument("student branching is supported only by paper_pi");
 students::Accounting student_stats;
 std::unique_ptr<students::Predictor> student;
 if(policy!="pi"){
  const auto setup=depth1::Clock::now();
  student=std::make_unique<students::Predictor>(policy,request.at("model_path").s());
  student_stats.setup_seconds=depth1::seconds(setup);
  if(mode=="paper_pi")e.student_job=[&](const Model& model,const P& prefix){return student_stats.choose(*student,model,prefix);};
 }
 const int initial_objective=e.U;
 try{
 if(mode=="trp"){auto result=e.model.ktns(order);out["iga"]=e.model.iga(order);out["ktns"]=result.first;out["magazines"]=J::array();for(auto&s:result.second)out["magazines"].a.push_back(diagnostic_json::ints(P(s.begin(),s.end())));}
 else if(mode=="bounds"){P prefix=diagnostic_json::ints(request.at("prefix"));out["bounds"]=diagnostic_json::ints(e.bounds(prefix));out["L4"]=e.l4(prefix);}
 else if(mode=="certify"||mode=="screen"){if(in.n>8)throw std::invalid_argument("exhaustive certification limited to n<=8");int optimum=std::numeric_limits<int>::max();P permutation(in.n);std::iota(permutation.begin(),permutation.end(),0);do{e.check();int z=e.model.iga(permutation);if(z<optimum){optimum=z;order=permutation;}}while(std::next_permutation(permutation.begin(),permutation.end()));e.U=optimum;e.best=order;out["optimal_order"]=diagnostic_json::ints(order);if(mode=="screen"){auto b=e.bounds(seed);out["root_bounds"]=diagnostic_json::ints(b);out["baseline_nodes"]=b[3]>=e.U?U64(0):e.value(seed,false);}}
 else if(mode=="oracle"||mode=="naive"||mode=="fixed"){bool optimal=mode!="fixed";auto b=e.bounds(seed);out["root_bounds"]=diagnostic_json::ints(b);U64 v=e.value(seed,optimal,mode!="naive");out["internal_value"]=v;out["tree_nodes"]=b[3]>=e.U?U64(0):v;out["root_proof"]=b[3]>=e.U;out["Q"]=J::array();if(e.labels.count(seed)){for(auto [j,q]:e.labels[seed])out["Q"].a.push_back(J::object({{"job",j},{"cost",q}}));}}
 else if(mode=="student_validate"){
  out["states"]=J::array();
  for(const auto& state:request.at("states").a){
   const auto prefix=diagnostic_json::ints(state);
   S unique(prefix.begin(),prefix.end());
   if(unique.size()!=prefix.size()||(!unique.empty()&&*unique.rbegin()>=in.n)||int(prefix.size())>=in.n)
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
 else if(mode=="paper_cbb"){CbbOptions options;if(request.o.count("test_fixture")){if(in.n>7||!request.at("test_fixture").b())throw std::invalid_argument("invalid CBB unit controls");if(request.o.count("preliminary"))options.preliminary=std::stod(request.at("preliminary").text);if(request.o.count("pre_pe"))options.pe_preliminary=std::stod(request.at("pre_pe").text);if(request.o.count("delta"))options.delta=std::stoi(request.at("delta").text);if(request.o.count("iterations"))options.hgs.iteration_limit=request.at("iterations").i();}auto result=cbb(e,options);for(auto&[key,value]:result.o)out[key]=value;status=result.at("status").s();}
 else if(mode=="paper_pi"||mode=="paper_pe"||mode=="paper_pi_h"||mode=="frozen_dfs"){P root=mode=="paper_pe"?P{}:seed;bool freeze=mode=="frozen_dfs";bool dominance=!request.o.count("dominance")||request.at("dominance").b();int rootlb=mode=="paper_pe"?e.l4(root):e.bounds(root)[3];if(rootlb<e.U)e.dfs(root,mode,freeze,dominance);out["tree_nodes"]=e.nodes;out["optimal_order"]=diagnostic_json::ints(e.best);out["exact"]=mode!="paper_pi_h";}
 else throw std::invalid_argument("unknown paper mode");
 }catch(const Limit& ex){status=ex.what();out["status"]=status;if(mode=="oracle"||mode=="naive")out["tree_nodes"]=J();}
 if(mode=="paper_pi"){
  out["branching_policy"]=policy;
  out["proven_optimal"]=status=="COMPLETE";
  out["termination_reason"]=status=="COMPLETE"?"PROVEN_OPTIMAL":status;
  out["tree_nodes"]=e.nodes;
  out["branching_decisions"]=e.job_selection_count;
  out["scored_decisions"]=student_stats.scored_nodes;
  out["feature_seconds"]=depth1::real(student_stats.feature_seconds);
  out["inference_seconds"]=depth1::real(student_stats.inference_seconds);
  out["model_load_setup_seconds"]=depth1::real(student_stats.setup_seconds);
  out["initial_objective"]=initial_objective;
  out["solver_wall_seconds"]=depth1::real(depth1::seconds(wall_start));
 }
 if(mode=="capture"){out["captures"]=e.captured;out["capture_visits"]=e.nodes;}
 if(mode=="oracle"&&status=="COMPLETE"){out["exact_labels"]=J::array();for(const auto& [p,qs]:e.labels){J row=J::object({{"prefix",diagnostic_json::ints(p)},{"Q",J::array()}});auto best=*std::min_element(qs.begin(),qs.end(),[](auto a,auto b){return std::make_pair(a.second,a.first)<std::make_pair(b.second,b.first);});row["winning_job"]=best.first;row["value"]=best.second;for(auto [j,q]:qs)row["Q"].a.push_back(J::object({{"job",j},{"cost",q}}));out["exact_labels"].a.push_back(row);}}
 out["objective"]=e.U;out["seed"]=diagnostic_json::ints(seed);out["PI_first_job"]=e.model.rest(seed).empty()?J():J(e.model.job(seed));out["bound_evals"]=e.bound_evals;out["MST_evals"]=e.mst_evals;out["cache_hits"]=e.cache_hits;out["unique_DP_states"]=U64(e.memo.size());out["label_states"]=U64(e.labels.size());out["prunes"]=e.prunes;out["dominance5"]=e.dom5;out["dominance6"]=e.dom6;out["heuristic_fathoms"]=e.heuristic_fathoms;out["elapsed_seconds"].type=J::Number;out["elapsed_seconds"].text=std::to_string(e.elapsed());std::cout<<out.dump()<<'\n';return status=="COMPLETE"?0:2;
 }catch(const std::exception& ex){std::cout<<J::object({{"status","INVALID"},{"error",ex.what()}}).dump()<<'\n';return 4;}}
