#pragma once
#include "mlp.hpp"
#include <functional>

namespace paper_ssp::online_depth1 {
// No frozen-U recurrence or prefix-only memo is valid with evolving incumbents.
// Each rollout owns its incumbent, solution, and bound cache for all siblings.
struct Options {
 double small_cap=30,large_cap=180;
 std::map<int,double> caps={{7,30},{8,30},{9,60},{10,120},{11,120},{12,180}};
 double cap(int r)const{return r<7?small_cap:r>12?large_cap:caps.at(r);}
};
struct Context {
 Engine actual; Options options; std::function<void(const J&)> emit;
 // Campaign-only deadline/logging controls; pilot/calibration defaults are unchanged.
 bool strict_parent_deadline=false;std::function<void(const P&)> starting_decision;
 U64 probe_nodes=0,fallbacks=0,decisions=0,changes=0;double probe_seconds=0;
 bool mixed=false;J improvements=J::array();
 explicit Context(Instance in):actual(std::move(in)){
  actual.best.resize(actual.model.in.n);std::iota(actual.best.begin(),actual.best.end(),0);
  actual.U=actual.model.iga(actual.best);
 }
 static void safety(Engine&e){e.check();if(e.bounds_cache.size()>=e.maxmemo)throw Limit("MEMORY_LIMIT");}
 static void continuation(Engine&e,const P&p){
  safety(e);e.nodes=add(e.nodes,1);
  if(int(p.size())==e.model.in.n){int z=e.model.iga(p);if(z<e.U){e.U=z;e.best=p;}return;}
  if(e.bounds(p)[3]>=e.U)return;
  int j=e.model.job(p);for(int k=0;k<=int(p.size());++k)continuation(e,Engine::insert(p,j,k));
 }
 J select(const P&p){
  if(strict_parent_deadline)actual.check();
  int saved_u=actual.U;P saved_best=actual.best;auto saved_bounds=actual.bounds(p);
  auto begin=depth1::Clock::now();double cap=options.cap(int(actual.model.rest(p).size()));
  double deadline=std::min(actual.seconds,actual.elapsed()+cap);
  double effective_cap=std::max(0.,deadline-actual.elapsed());
  U64 work=0;std::vector<std::pair<int,U64>>q;std::string failure;
  try{
   for(int j:actual.model.rest(p)){
    Engine probe(actual.model.in);probe.start=actual.start;probe.seconds=deadline;probe.maxmemo=actual.maxmemo;
    probe.U=saved_u;probe.best=saved_best;probe.nodes=1;
    try{for(int k=0;k<=int(p.size());++k)continuation(probe,Engine::insert(p,j,k));}
    catch(...){work=add(work,probe.nodes);throw;}
    work=add(work,probe.nodes);q.emplace_back(j,probe.nodes);
   }
   actual.check();if(actual.elapsed()>=deadline)throw Limit("TIME_LIMIT");
  }catch(const Limit&ex){failure=ex.what();}
   catch(const std::overflow_error&){failure="OVERFLOW";}
   catch(const std::bad_alloc&){failure="MEMORY_LIMIT";}
   catch(const std::exception&ex){if(!strict_parent_deadline)throw;failure=std::string("PROBE_ERROR: ")+ex.what();}
  if(actual.U!=saved_u||actual.best!=saved_best)throw std::logic_error("probe changed real incumbent");
  double elapsed=depth1::seconds(begin);probe_seconds+=elapsed;probe_nodes=add(probe_nodes,work);++decisions;
  bool fallback=!failure.empty();int pi=actual.model.job(p);
  J row=fallback?J::object({{"PI_job",pi},{"selected_job",pi}}):depth1::decision_json(depth1::choose(q,pi));
  row["status"]=fallback?"CENSORED":"COMPLETE";row["fallback"]=fallback;row["failure_reason"]=failure;
  row["incumbent_mode"]="evolving";row["source"]="online_depth1_trajectory";
  row["U"]=saved_u;row["incumbent_solution"]=diagnostic_json::ints(saved_best);
  row["prefix"]=diagnostic_json::ints(p);row["remaining"]=diagnostic_json::ints(actual.model.rest(p));
  row["remaining_n"]=int(actual.model.rest(p).size());row["depth"]=int(p.size()-actual.model.seed().size());
  row["state_visit_id"]=actual.nodes;row["decision_ordinal"]=decisions;
  row["mixed_trajectory_before_decision"]=mixed;row["probe_nodes"]=work;row["probe_seconds"]=depth1::real(elapsed);
  row["label_cap_seconds"]=depth1::real(cap);row["features"]=mlp::matrix_json(mlp::features(actual.model,p));
  if(strict_parent_deadline)row["effective_vector_cap_seconds"]=depth1::real(effective_cap);
  row["bounds"]=diagnostic_json::ints(saved_bounds);
  if(strict_parent_deadline&&actual.elapsed()>=actual.seconds){
   row["status"]="CENSORED";row["fallback"]=false;row["trajectory_ended"]=true;
   row["failure_reason"]="PARENT_DEADLINE";row.o.erase("Q1");fallback=false;
  }
  if(fallback){++fallbacks;mixed=true;}
  row["mixed_trajectory"]=mixed;return row;
 }
 void walk(const P&p){
  safety(actual);actual.nodes=add(actual.nodes,1);
  if(int(p.size())==actual.model.in.n){int z=actual.model.iga(p);if(z<actual.U){
   improvements.a.push_back(J::object({{"visit",actual.nodes},{"before",actual.U},{"after",z},{"solution",diagnostic_json::ints(p)}}));
   actual.U=z;actual.best=p;++changes;}return;}
  if(actual.bounds(p)[3]>=actual.U){++actual.prunes;return;}
  int job=actual.model.job(p);
  if(actual.model.rest(p).size()>=2){
   if(strict_parent_deadline)actual.check();
   if(starting_decision)starting_decision(p);
   auto row=select(p);job=row.at("selected_job").i();if(emit)emit(row);
   if(row.o.count("trajectory_ended"))throw Limit("TIME_LIMIT");
  }
  for(int k=0;k<=int(p.size());++k)walk(Engine::insert(p,job,k));
 }
 J run(){std::string status="COMPLETE";int initial=actual.U;try{
  auto root=actual.model.seed();if(actual.bounds(root)[3]<actual.U)walk(root);
 }catch(const Limit&ex){status=ex.what();}
  return J::object({{"status",status},{"complete",status=="COMPLETE"},{"objective",actual.U},{"initial_incumbent",initial},
   {"optimal_order",diagnostic_json::ints(actual.best)},{"actual_dfs_nodes",actual.nodes},{"probe_nodes",probe_nodes},
   {"probe_seconds",depth1::real(probe_seconds)},{"total_seconds",depth1::real(actual.elapsed())},
   {"decision_count",decisions},{"fallback_count",fallbacks},{"incumbent_changes",changes},{"improvements",improvements}});
 }
};
}
