#include "solver.hpp"
#include "ktns.hpp"
#include "bounds.hpp"
#include <iostream>
// Verification only: no solve(), initializer, lookahead or experimental execution.
int main(int argc,char** argv) {
    try {
        if(argc!=3)throw std::invalid_argument("usage: ssp_gap_verify INSTANCE ORDER_FILE");
        auto in=load_instance(argv[1]);auto order=read_initial_order(in,argv[2]);
        int objective=ktns_cost(in,order),bound=lower_bound(in,{});
        if(objective<bound)throw std::logic_error("objective below root bound");
        std::cout<<"{\"objective\":"<<objective<<",\"root_lower_bound\":"<<bound<<",\"permutation\":[";
        for(std::size_t i=0;i<order.size();++i){if(i)std::cout<<',';std::cout<<order[i];}
        std::cout<<"]}\n";return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 4;}
}
