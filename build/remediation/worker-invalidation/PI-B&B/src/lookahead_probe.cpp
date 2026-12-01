#include "lookahead_probe.hpp"
#include "branching.hpp"
#include "bounds.hpp"
#include "mlsb_capture.hpp"
#include <algorithm>
#include <chrono>
#include <limits>
#include <map>
#include <stdexcept>
#include <tuple>

namespace {
using diagnostic_json::J;
using Clock=std::chrono::steady_clock;
using Cache=std::map<std::vector<int>,int>;
struct Stop {std::string reason;};
struct Context {
    const Instance* instance;std::uint64_t* global;
    Cache cache;std::uint64_t requests=0,hits=0,misses=0,checkpoint_misses=0,budget=std::numeric_limits<std::uint64_t>::max();
    Clock::time_point started=Clock::now();double limit=45;bool inflight_overrun=false;
    double elapsed()const{return std::chrono::duration<double,std::milli>(Clock::now()-started).count();}
    void timecheck(){if(elapsed()>=limit*1000)throw Stop{"INCOMPLETE_TIME"};}
    int bound(const std::vector<int>& order){
        ++requests;auto it=cache.find(order);if(it!=cache.end()){++hits;return it->second;}
        timecheck();if(*global==0)throw Stop{"NOT_RUN_GLOBAL_BUDGET"};if(misses-checkpoint_misses>=budget)throw Stop{"INCOMPLETE_BUDGET"};
        int value=lower_bound(*instance,order);++misses;--*global;cache.emplace(order,value);
        if(elapsed()>=limit*1000){inflight_overrun=true;throw Stop{"INCOMPLETE_TIME"};}return value;
    }
    std::vector<InsertionChild> children(const std::vector<int>& p,int job){std::vector<InsertionChild> out;for(std::size_t pos=0;pos<=p.size();++pos){auto q=p;q.insert(q.begin()+pos,job);out.push_back({q,bound(q)});}return out;}
};
struct Candidate {int job;long double tsb;std::vector<InsertionChild> children;};
std::vector<Candidate> rank(Context& c,const std::vector<int>& p,const std::vector<int>& remaining,int parent,int upper){
    std::vector<Candidate> values;
    for(int j:remaining){auto children=c.children(p,j);auto score=mlsb_scoring::probe_tree_score(children,parent,upper);values.push_back({j,score,std::move(children)});}
    std::sort(values.begin(),values.end(),[](const Candidate& a,const Candidate& b){return a.tsb!=b.tsb?a.tsb<b.tsb:a.job<b.job;});return values;
}
struct Record {
    int job=-1;long double tsb=0;
    std::uint64_t n1=0,n2=0,l1=0,l2=0,n3=0,l3=0,l3sq=0;
    std::vector<InsertionChild> grandchildren;
};
void add(std::uint64_t& v,std::uint64_t x){v=mlsb_scoring::checked_add(v,x);}
void gap(std::uint64_t& n,std::uint64_t& sum,std::uint64_t& square,int value){if(value<=0)throw std::logic_error("nonpositive live gap");add(n,1);add(sum,value);add(square,mlsb_scoring::checked_multiply(value,value));}
Record second(Context& c,const Candidate& candidate,const std::vector<int>& remaining,int upper){
    Record r;r.job=candidate.job;r.tsb=candidate.tsb;
    std::vector<int> rest;for(int j:remaining)if(j!=candidate.job)rest.push_back(j);
    for(const auto& child:candidate.children){if(child.bound>=upper || child.order.size()==std::size_t(c.instance->n))continue;add(r.n1,1);
        auto children=rest.size()==1?c.children(child.order,rest.front()):rank(c,child.order,rest,child.bound,upper).front().children;
        for(const auto& q:children)if(q.bound<upper && q.order.size()<std::size_t(c.instance->n)){gap(r.n2,r.l1,r.l2,upper-q.bound);r.grandchildren.push_back(q);}
    }c.timecheck();return r;
}
void third(Context& c,Record& r,const std::vector<int>& remaining,int upper){
    for(const auto& q:r.grandchildren){std::vector<int> rest;for(int j:remaining)if(std::find(q.order.begin(),q.order.end(),j)==q.order.end())rest.push_back(j);
        if(rest.empty())throw std::logic_error("terminal grandchild expanded");
        auto children=rest.size()==1?c.children(q.order,rest.front()):rank(c,q.order,rest,q.bound,upper).front().children;
        for(const auto& z:children)if(z.bound<upper && z.order.size()<std::size_t(c.instance->n))gap(r.n3,r.l3,r.l3sq,upper-z.bound);
        c.timecheck();
    }c.timecheck();
}
J record_json(const Record& r,int rank_id){return J::object({{"job_id",r.job},{"tsb_rank",rank_id},{"TSB",mlsb_long_double(r.tsb)},{"N1",r.n1},{"N2",r.n2},{"L1",r.l1},{"L2",r.l2},{"N3",r.n3},{"L3",r.l3},{"L3sq",r.l3sq}});}
bool before(const Record& a,const Record& b,int selector){
    if(selector==0)return std::tie(a.n2,a.l1,a.n1,a.tsb,a.job)<std::tie(b.n2,b.l1,b.n1,b.tsb,b.job);
    if(selector==1)return std::tie(a.l2,a.l1,a.n2,a.n1,a.tsb,a.job)<std::tie(b.l2,b.l1,b.n2,b.n1,b.tsb,b.job);
    if(selector==2)return std::tie(a.n3,a.l3,a.n2,a.l1,a.n1,a.tsb,a.job)<std::tie(b.n3,b.l3,b.n2,b.l1,b.n1,b.tsb,b.job);
    return std::tie(a.l3sq,a.l3,a.n3,a.l2,a.l1,a.n2,a.n1,a.tsb,a.job)<std::tie(b.l3sq,b.l3,b.n3,b.l2,b.l1,b.n2,b.n1,b.tsb,b.job);
}
J selection(const std::vector<Record>& rs,int selector){
    std::size_t best=0;for(std::size_t k=1;k<rs.size();++k)if(before(rs[k],rs[best],selector))best=k;
    auto primary=[&](const Record& r){return selector==0?r.n2:selector==1?r.l2:selector==2?r.n3:r.l3sq;};
    std::map<std::uint64_t,int> histogram;for(const auto& r:rs)++histogram[primary(r)];
    const auto& r=rs[best];J key=J::array();auto push=[&](std::uint64_t x){key.a.emplace_back(x);};
    if(selector==0){push(r.n2);push(r.l1);push(r.n1);}else if(selector==1){push(r.l2);push(r.l1);push(r.n2);push(r.n1);}else if(selector==2){push(r.n3);push(r.l3);push(r.n2);push(r.l1);push(r.n1);}else{push(r.l3sq);push(r.l3);push(r.n3);push(r.l2);push(r.l1);push(r.n2);push(r.n1);}key.a.emplace_back(mlsb_long_double(r.tsb));key.a.emplace_back(r.job);
    J h=J::array();for(auto [value,count]:histogram)h.a.push_back(J::object({{"value",value},{"count",count}}));
    return J::object({{"selected_job",r.job},{"tsb_rank",int(best+1)},{"primary_min",primary(r)},{"best_tie_count",histogram.at(primary(r))},{"distinct_primary_values",int(histogram.size())},{"candidate_count",int(rs.size())},{"primary_histogram",h},{"selected_key",key}});
}
J arm(const Context& c,const std::vector<Record>& rs,bool depth,const std::string& status,std::uint64_t checkpoint){
    J out=J::object({{"status",status},{"reason",status=="COMPLETE"?J():J(status)},{"requests",c.requests},{"hits",c.hits},{"misses",c.misses},{"checkpoint_misses",checkpoint},{"incremental_misses",c.misses-checkpoint},{"elapsed_ms",J()},{"budget_exceeded_while_inflight",c.inflight_overrun},{"candidates",J()},{"selectors",J()}});
    out["elapsed_ms"].type=J::Number;out["elapsed_ms"].text=std::to_string(c.elapsed());
    if(status=="COMPLETE"){out["candidates"]=J::array();for(std::size_t k=0;k<rs.size();++k)out["candidates"].a.push_back(record_json(rs[k],k+1));out["selectors"]=J::object({{depth?"count3":"count2",selection(rs,depth?2:0)},{depth?"quad3":"quad2",selection(rs,depth?3:1)}});}
    return out;
}
J skipped(const std::string& status){return J::object({{"status",status},{"reason",status},{"requests",0},{"hits",0},{"misses",0},{"checkpoint_misses",0},{"incremental_misses",0},{"elapsed_ms",0},{"candidates",J()},{"selectors",J()},{"budget_exceeded_while_inflight",false}});}
}

diagnostic_json::J probe_lookahead_state(const Instance& in,const J& state,const LookaheadSettings& settings,std::uint64_t& global){
    const auto started=global;auto prefix=diagnostic_json::ints(state.at("prefix"));auto remaining=diagnostic_json::ints(state.at("remaining"));
    std::vector<bool> seen(in.n,false);for(int j:prefix){if(j<0||j>=in.n||seen[j])throw std::invalid_argument("invalid probe prefix");seen[j]=true;}
    std::vector<int> expected;for(int j=0;j<in.n;++j)if(!seen[j])expected.push_back(j);
    if(remaining!=expected || remaining.size()<5 || int(prefix.size())!=state.at("depth").i())throw std::invalid_argument("invalid remaining/depth");
    int U=state.at("incumbent_U").i();bool depth=state.at("depth_selected").b();
    J out=J::object({{"schema_version",1},{"state_id",state.at("state_id")},{"capture_state_id",state.at("state_id")},{"instance_id",state.at("instance_id")},{"source_checksum",state.at("source_checksum")},{"original_U",U},{"LB",state.at("parent_LB")},{"depth",int(prefix.size())},{"remaining_count",int(remaining.size())},{"original_selected",state.at("original_chosen_job")},{"depth_selected",depth},{"arms",J::object()}});
    auto& arms=out["arms"];if(global==0){for(const auto& name:{"D2W3","D2W5","D3W3"})arms[name]=skipped(std::string(name)=="D3W3"&&!depth?"NOT_SELECTED":"NOT_RUN_GLOBAL_BUDGET");out["new_misses"]=0;return out;}
    Context base{&in,&global};base.limit=settings.seconds;std::vector<Candidate> ranked;std::vector<Record> rs;
    try {
        int parent=base.bound(prefix);if(parent!=state.at("parent_LB").i() || U<=parent)throw std::invalid_argument("captured parent bound/incumbent mismatch");
        ranked=rank(base,prefix,remaining,parent,U);
        for(int k=0;k<5;++k){if(ranked[k].job!=state.at("tsb_top5_ids").a.at(k).i() || ranked[k].tsb!=std::stold(state.at("tsb_top5_scores").a.at(k).s()))throw std::invalid_argument("captured first-level TSB mismatch");}
        for(int k=0;k<3;++k)rs.push_back(second(base,ranked[k],remaining,U));
        for(int k=0;k<3;++k){const auto& r=rs[k];const auto& s=state.at("top3_records").a.at(k);if(r.job!=s.at("id").i()||r.n1!=s.at("N1").u()||r.n2!=s.at("N2").u()||r.l1!=s.at("L1").u()||r.l2!=s.at("L2").u()||r.tsb!=std::stold(s.at("TSB").s()))throw std::invalid_argument("D2W3 captured statistics mismatch");}
        if(selection(rs,0).at("selected_job").i()!=state.at("original_chosen_job").i())throw std::invalid_argument("D2W3 original job mismatch");
        arms["D2W3"]=arm(base,rs,false,"COMPLETE",0);
    }catch(const Stop& e){if(e.reason!="NOT_RUN_GLOBAL_BUDGET")throw std::runtime_error("mandatory D2W3 feasibility blocker: "+state.at("state_id").s());arms["D2W3"]=arm(base,rs,false,e.reason,0);arms["D2W5"]=skipped(e.reason);arms["D3W3"]=skipped(depth?e.reason:"NOT_SELECTED");out["new_misses"]=started-global;return out;}
    auto checkpoint=base.misses;
    for(bool is_depth:{false,true}){
        std::string name=is_depth?"D3W3":"D2W5";if(is_depth&&!depth){arms[name]=skipped("NOT_SELECTED");continue;}if(global==0){arms[name]=skipped("NOT_RUN_GLOBAL_BUDGET");continue;}
        Context c=base;c.started=Clock::now();c.checkpoint_misses=checkpoint;c.budget=is_depth?settings.depth_budget:settings.width_budget;c.inflight_overrun=false;
        auto records=rs;std::string status="COMPLETE";
        try{if(is_depth){for(auto& r:records)third(c,r,remaining,U);}else for(int k=3;k<5;++k)records.push_back(second(c,ranked[k],remaining,U));c.timecheck();}
        catch(const Stop& e){status=e.reason;}
        arms[name]=arm(c,records,is_depth,status,checkpoint);
    }
    out["new_misses"]=started-global;out["global_misses_remaining"]=global;return out;
}
