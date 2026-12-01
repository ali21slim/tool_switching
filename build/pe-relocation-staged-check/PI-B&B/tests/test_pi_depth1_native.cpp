#include "paper_ssp/depth1.hpp"
#include <iostream>
using namespace paper_ssp;
int main(){try{
 auto require=[](bool x){if(!x)throw std::runtime_error("depth-1 native test failed");};
 auto a=depth1::choose({{1,8},{2,8},{5,9}},2);require(a.chosen==2&&a.ties==P({1,2}));
 auto b=depth1::choose({{1,8},{2,9},{5,8}},2);require(b.chosen==1&&b.ties==P({1,5}));
 auto c=depth1::choose({{1,9},{2,7},{5,8}},5);require(c.chosen==2&&c.ties==P({2}));
 bool overflow=false;try{add(std::numeric_limits<U64>::max(),1);}catch(const std::overflow_error&){overflow=true;}require(overflow);
 Instance in{4,4,2,{{1,1,0,0},{0,1,1,0},{0,0,1,1},{1,0,0,1}}};Model model(in);P root=model.seed();depth1::Context context(in,root,20,"tiny","tiny","pi_depth1_q1",10,100000);
 depth1::Context reuse(in,root,20,"tiny","reuse","pi_depth1_q1",10,100000);auto cold=reuse.run();U64 hits=reuse.engine.pi_value_cache_hits;auto warm=reuse.run();require(cold.at("root_decision").dump()==warm.at("root_decision").dump()&&reuse.engine.pi_value_cache_hits>hits&&reuse.engine.U==20&&reuse.engine.model.in.requirements==in.requirements);
 // The selector must reject overflow while adding a cached continuation to Q1.
 int j=model.rest(root).front();context.engine.memo[Engine::insert(root,j,0)]=std::numeric_limits<U64>::max();auto result=context.run();require(result.at("status").s()=="OVERFLOW"&&result.at("root_decision").type==J::Null);require(context.engine.U==20&&context.engine.model.in.requirements==in.requirements);
 std::cout<<"Depth-1 native: PI-preserving ties, non-PI ties, unique minimum, checked overflow and immutable context passed\n";return 0;
 }catch(const std::exception&ex){std::cerr<<ex.what()<<'\n';return 1;}}
