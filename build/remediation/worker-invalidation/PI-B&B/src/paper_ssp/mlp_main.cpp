#include "mlp.hpp"
#include <iostream>
#include <memory>
#include <functional>
using namespace paper_ssp;
int main(){try{std::string line;std::getline(std::cin,line);J req=diagnostic_json::parse(line);auto mode=req.at("mode").s();std::unique_ptr<mlp::Network>net;if(req.o.count("model")){std::ifstream f(req.at("model").s());if(!f)throw std::invalid_argument("model load failure");std::string s((std::istreambuf_iterator<char>(f)),{});net=std::make_unique<mlp::Network>(diagnostic_json::parse(s));}
 if(mode=="scores"){if(!net)throw std::invalid_argument("model required");mlp::V scores;for(auto&r:req.at("features").a){mlp::V x;for(auto&v:r.a)x.push_back(std::stod(v.text));if(x.size()!=mlp::names.size())throw std::invalid_argument("score dimension");scores.push_back(net->score(x));}std::cout<<J::object({{"status","COMPLETE"},{"scores",mlp::vector_json(scores)}}).dump()<<'\n';return 0;}
 Instance in=load_instance(req.at("instance").s());Engine e(in);e.U=req.at("U").i();e.seconds=req.o.count("seconds")?diagnostic_json::parse_seconds(req.at("seconds")):2700.;e.maxmemo=10000000;P root=req.o.count("prefix")?diagnostic_json::ints(req.at("prefix")):e.model.seed();validate_jobs(root,in.n);auto seed=e.model.seed();if(!is_subsequence(seed,root))throw std::invalid_argument("missing or reversed PI seed");
 J out=J::object({{"status","COMPLETE"},{"U",e.U},{"prefix",diagnostic_json::ints(root)},{"original_seed",diagnostic_json::ints(seed)},{"tree_nodes",J()}});std::ofstream trace;if(req.o.count("trace")){trace.open(req.at("trace").s());if(!trace)throw std::invalid_argument("trace open");}
 U64 terminal=0,pruned=0,active=0,scored=0;double feature_s=0,inference_s=0;J captures=J::array();std::map<int,int>counts;int capture_limit=req.o.count("capture_limit")?req.at("capture_limit").i():200;U64 visit_limit=50000;
 auto state=[&](const P&p){auto start=depth1::Clock::now();auto x=mlp::features(e.model,p);feature_s+=depth1::seconds(start);return x;};
 if(mode=="features"){auto x=state(root);out["features"]=mlp::matrix_json(x);out["remaining"]=diagnostic_json::ints(e.model.rest(root));out["PI_job"]=e.model.rest(root).empty()?J():J(e.model.job(root));out["bounds"]=diagnostic_json::ints(e.bounds(root));}
 else if(mode=="baseline"||mode=="capture"||mode=="pi_mlp_online"){
  if(mode=="pi_mlp_online"&&!net)throw std::invalid_argument("model required");
  std::function<void(const P&)>walk=[&](const P&p){e.check();if(mode=="capture"&&(e.nodes>=visit_limit||int(captures.a.size())>=capture_limit))return;e.nodes=add(e.nodes,1);if(int(p.size())==in.n){++terminal;if(e.model.iga(p)<e.U)throw std::logic_error("certified optimum violated");return;}if(e.bounds(p)[3]>=e.U){++pruned;return;}++active;int r=in.n-int(p.size());if(mode=="capture"&&r>=7&&r<=12&&counts[r]<(capture_limit+5)/6){captures.a.push_back(J::object({{"prefix",diagnostic_json::ints(p)},{"remaining_n",r},{"visit",e.nodes}}));++counts[r];}int job=e.model.job(p);mlp::V scores;std::vector<mlp::V>x;
   if(mode=="pi_mlp_online"||trace.is_open())x=state(p);
   if(mode=="pi_mlp_online"){auto start=depth1::Clock::now();job=net->choose(e.model.rest(p),x,job,scores);inference_s+=depth1::seconds(start);scored=add(scored,x.size());}
   if(trace.is_open()){J row=J::object({{"prefix",diagnostic_json::ints(p)},{"remaining",diagnostic_json::ints(e.model.rest(p))},{"features",mlp::matrix_json(x)},{"PI_job",e.model.job(p)},{"selected_job",job},{"scores",mlp::vector_json(scores)},{"state_visit_id",e.nodes}});trace<<row.dump()<<'\n';}
   for(int k=0;k<=int(p.size());++k)walk(Engine::insert(p,job,k));};
  try{if(e.bounds(root)[3]<e.U)walk(root);out["tree_nodes"]=mode=="capture"?J():J(e.nodes);}catch(const Limit&ex){out["status"]=std::string(ex.what())=="TIME_LIMIT"?"TIMEOUT":"MEMO_LIMIT";}
 }else throw std::invalid_argument("unknown mode");
 out["captures"]=captures;out["partial_nodes"]=e.nodes;out["terminal_nodes"]=terminal;out["pruned_nodes"]=pruned;out["active_nodes"]=active;out["candidate_scores"]=scored;out["feature_seconds"]=depth1::real(feature_s);out["inference_seconds"]=depth1::real(inference_s);out["elapsed_seconds"]=depth1::real(e.elapsed());out["lower_bound_evaluations"]=e.bound_evals;out["mst_evaluations"]=e.mst_evals;std::cout<<out.dump()<<'\n';return out.at("status").s()=="COMPLETE"?0:2;
 }catch(const std::exception&ex){std::cout<<J::object({{"status","INVALID"},{"error",ex.what()}}).dump()<<'\n';return 4;}}
