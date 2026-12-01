#pragma once
#include "core.hpp"
#include <fstream>
#include <iomanip>
namespace paper_ssp::depth1 {
using Clock=std::chrono::steady_clock;
inline double seconds(Clock::time_point start){return std::chrono::duration<double>(Clock::now()-start).count();}
inline J real(double value){J j;j.type=J::Number;std::ostringstream s;s<<std::setprecision(17)<<value;j.text=s.str();return j;}
struct Decision {int pi=-1,chosen=-1;U64 minimum=0,baseline=0;std::vector<std::pair<int,U64>> q;P ties;};
inline Decision choose(const std::vector<std::pair<int,U64>>&q,int pi){
 if(q.empty())throw std::invalid_argument("empty Q1 vector");Decision d;d.pi=pi;d.q=q;d.minimum=std::min_element(q.begin(),q.end(),[](auto a,auto b){return a.second<b.second;})->second;
 bool found=false;for(auto [j,v]:q){if(v==d.minimum)d.ties.push_back(j);if(j==pi){d.baseline=v;found=true;}}
 if(!found)throw std::logic_error("Q1 omitted published PI candidate");std::sort(d.ties.begin(),d.ties.end());d.chosen=std::find(d.ties.begin(),d.ties.end(),pi)!=d.ties.end()?pi:d.ties.front();return d;
}
inline J decision_json(const Decision&d){J q=J::array();for(auto[j,v]:d.q)q.a.push_back(J::object({{"job",j},{"Q1",v}}));return J::object({{"PI_job",d.pi},{"selected_job",d.chosen},{"Q1_min",d.minimum},{"B_PI",d.baseline},{"Q1",q},{"minimizing_jobs",diagnostic_json::ints(d.ties)},{"tie_count",int(d.ties.size())}});}
class Context {
public:
 Engine engine;P root;std::string instance_id,case_id,mode;
 U64 main_nodes=0,terminal=0,pruned=0,expanded=0,decisions=0,candidate_attempts=0,candidate_complete=0;
 double probe_seconds=0,main_seconds=0;Decision root_decision;bool have_root=false;
private:
 std::ofstream trace;const int frozen_u;Instance original;U64 event_id=0;
 struct Snapshot {U64 calls,hits,states,bounds,bound_hits,mst;};
 Snapshot snapshot()const{return {engine.pi_value_calls,engine.pi_value_cache_hits,U64(engine.memo.size()),engine.bound_calls,engine.bound_cache_hits,engine.mst_evals};}
 J delta(const Snapshot&a)const{auto b=snapshot();return J::object({{"probe_B_calls",b.calls-a.calls},{"probe_B_cache_hits",b.hits-a.hits},{"probe_B_unique_states",b.states-a.states},{"lower_bound_calls",b.bounds-a.bounds},{"lower_bound_cache_hits",b.bound_hits-a.bound_hits},{"mst_evaluations",b.mst-a.mst}});}
 J root_delta;
 Decision select(const P&p,J&work){auto before=snapshot();auto begin=Clock::now();try{
   std::vector<std::pair<int,U64>> q;for(int j:engine.model.rest(p)){engine.check();candidate_attempts=add(candidate_attempts,1);U64 cost=1;for(int pos=0;pos<=int(p.size());++pos)cost=add(cost,engine.value(Engine::insert(p,j,pos),false,true));q.emplace_back(j,cost);candidate_complete=add(candidate_complete,1);}
   auto result=choose(q,engine.model.job(p));decisions=add(decisions,1);work=delta(before);double duration=seconds(begin);work["candidate_Q1_evaluations"]=U64(q.size());work["probe_wall_seconds"]=real(duration);probe_seconds+=duration;return result;
  }catch(...){probe_seconds+=seconds(begin);throw;}}
 void emit(const P&p,const Decision&d,const J&work){
  if(!trace.is_open())return;
  J row=decision_json(d);row["schema_version"]=1;row["label_kind"]="DEPTH1_PI_CONTINUATION_APPROXIMATION_TO_GLOBAL_ORACLE";row["case_id"]=case_id;row["instance_id"]=instance_id;row["original_n"]=engine.model.in.n;row["m"]=engine.model.in.m;row["c"]=engine.model.in.c;row["U"]=frozen_u;row["prefix"]=diagnostic_json::ints(p);row["remaining"]=diagnostic_json::ints(engine.model.rest(p));row["relative_depth"]=int(p.size()-root.size());row["state_visit_id"]=main_nodes;row["decision_ordinal"]=++event_id;row["is_root"]=p==root;row["probe_delta"]=work;
  trace<<row.dump()<<'\n'<<std::flush;if(!trace)throw std::runtime_error("decision trace write failed");
 }
 void walk(const P&p,bool online){
  engine.check();main_nodes=add(main_nodes,1);
  if(int(p.size())==engine.model.in.n){terminal=add(terminal,1);return;}
  if(engine.bounds(p)[3]>=frozen_u){pruned=add(pruned,1);return;}
  expanded=add(expanded,1);int job;
  if(p==root){job=root_decision.chosen;emit(p,root_decision,root_delta);}
  else if(online){J work;auto d=select(p,work);job=d.chosen;emit(p,d,work);}
  else job=engine.model.job(p);
  for(int k=0;k<=int(p.size());++k)walk(Engine::insert(p,job,k),online);
 }
 void invariant()const{if(engine.U!=frozen_u || engine.model.in.n!=original.n || engine.model.in.m!=original.m || engine.model.in.c!=original.c || engine.model.in.requirements!=original.requirements)throw std::logic_error("depth-1 mutated frozen U or instance");}
public:
 Context(Instance in,P prefix,int u,std::string source,std::string case_name,std::string execution_mode,double limit,std::size_t memo_limit,const std::string&trace_path=""):
  engine(in),root(std::move(prefix)),instance_id(std::move(source)),case_id(std::move(case_name)),mode(std::move(execution_mode)),frozen_u(u),original(std::move(in)){
  if(u<0)throw std::invalid_argument("negative U");S seen;for(int j:root)if(j<0||j>=original.n||!seen.insert(j).second)throw std::invalid_argument("invalid original-job prefix");auto seed=engine.model.seed();for(int j:seed)if(!seen.count(j))throw std::invalid_argument("prefix omitted original PI seed");if(seed.size()==2&&std::find(root.begin(),root.end(),seed[0])>std::find(root.begin(),root.end(),seed[1]))throw std::invalid_argument("prefix reversed PI seed");
  engine.U=u;engine.seconds=limit;engine.maxmemo=memo_limit;engine.profile_pi_continuations=true;
  if(mode!="pi_depth1_root_only"&&mode!="pi_depth1_online"&&mode!="pi_depth1_q1")throw std::invalid_argument("invalid depth-1 mode");
  if(!trace_path.empty()){if(mode!="pi_depth1_online")throw std::invalid_argument("decision trace requires online mode");trace.open(trace_path);if(!trace)throw std::invalid_argument("cannot open online decision trace");}
 }
 J run(){auto begin=Clock::now();std::string status="COMPLETE";bool root_proof=false;std::vector<int> root_bounds;try{
   root_bounds=engine.bounds(root);root_proof=root_bounds[3]>=frozen_u;
   if(!root_proof&&int(root.size())<original.n){root_decision=select(root,root_delta);have_root=true;
    if(mode!="pi_depth1_q1"){double probes_before=probe_seconds;auto traversal=Clock::now();try{walk(root,mode=="pi_depth1_online");}catch(...){main_seconds=seconds(traversal)-(probe_seconds-probes_before);throw;}main_seconds=seconds(traversal)-(probe_seconds-probes_before);if(mode=="pi_depth1_root_only"&&main_nodes!=root_decision.minimum)throw std::logic_error("root-only actual DFS differs from Q1 minimum");}
   }else if(!root_proof&&mode!="pi_depth1_q1"){main_nodes=1;terminal=1;}
  }catch(const Limit& ex){status=std::string(ex.what())=="TIME_LIMIT"?"TIMEOUT":"MEMO_LIMIT";}catch(const std::overflow_error&){status="OVERFLOW";}
  invariant();if(trace.is_open()){trace.flush();if(!trace)throw std::runtime_error("trace flush failed");}
  bool complete=status=="COMPLETE";J out=J::object({{"schema_version",1},{"mode",mode},{"case_id",case_id},{"instance_id",instance_id},{"original_n",original.n},{"m",original.m},{"c",original.c},{"U",frozen_u},{"prefix",diagnostic_json::ints(root)},{"remaining",diagnostic_json::ints(engine.model.rest(root))},{"root_bounds",diagnostic_json::ints(root_bounds)},{"status",status},{"complete",complete},{"root_proof",root_proof},{"tree_nodes",complete&&mode!="pi_depth1_q1"?J(main_nodes):J()},{"partial_main_tree_nodes",main_nodes},{"terminal_main_nodes",terminal},{"pruned_main_nodes",pruned},{"expanded_main_nodes",expanded},{"decision_count",decisions},{"candidate_Q1_evaluations",candidate_attempts},{"candidate_Q1_complete",candidate_complete},{"probe_B_unique_states",U64(engine.memo.size())},{"probe_B_calls",engine.pi_value_calls},{"probe_B_cache_hits",engine.pi_value_cache_hits},{"probe_B_logical_node_sum",engine.pi_value_logical_sum},{"max_B_cache_entries",U64(engine.memo.size())},{"lower_bound_calls",engine.bound_calls},{"lower_bound_cache_hits",engine.bound_cache_hits},{"lower_bound_evaluations",engine.bound_evals},{"mst_evaluations",engine.mst_evals},{"probe_wall_seconds",real(probe_seconds)},{"main_dfs_wall_seconds",real(main_seconds)},{"total_wall_seconds",real(seconds(begin))},{"root_decision",have_root?decision_json(root_decision):J()},{"frozen_instance_verified",true},{"B_PI",have_root?J(root_decision.baseline):complete?J(root_proof?0:1):J()},{"V1_root_only",have_root?J(root_decision.minimum):complete?J(root_proof?0:1):J()},{"root_only_actual_DFS_verified",complete&&mode=="pi_depth1_root_only"}});
  return out;
 }
};
}
