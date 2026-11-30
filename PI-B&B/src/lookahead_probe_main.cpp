#include "lookahead_probe.hpp"
#include <fstream>
#include <iostream>
#include <map>
#include <stdexcept>
int main(int argc,char** argv){
    try {
        std::map<std::string,std::string> args;for(int i=1;i<argc;++i){std::string key=argv[i];if(i+1>=argc)throw std::invalid_argument("missing probe option value");if(!args.emplace(key,argv[++i]).second)throw std::invalid_argument("duplicate probe option");}
        const std::vector<std::string> keys={"--instance","--states-jsonl","--output-jsonl","--width-budget-per-state","--depth-budget-per-state","--state-time-limit-s","--global-misses-remaining"};
        if(args.size()!=keys.size())throw std::invalid_argument("unknown/missing probe option");for(const auto& k:keys)if(!args.count(k))throw std::invalid_argument("missing probe option: "+k);
        auto in=load_instance(args.at("--instance"));LookaheadSettings settings;settings.width_budget=diagnostic_json::parse(args.at("--width-budget-per-state")).u();settings.depth_budget=diagnostic_json::parse(args.at("--depth-budget-per-state")).u();settings.seconds=diagnostic_json::parse_seconds(args.at("--state-time-limit-s"));auto global=std::uint64_t(diagnostic_json::parse(args.at("--global-misses-remaining")).u());
        if(settings.seconds<0)throw std::invalid_argument("negative state time limit");
        std::ifstream input(args.at("--states-jsonl"));std::ofstream output(args.at("--output-jsonl"),std::ios::app);if(!input||!output)throw std::invalid_argument("cannot open probe input/output");output.exceptions(std::ios::badbit|std::ios::failbit);
        std::string line,previous;while(std::getline(input,line)){auto state=diagnostic_json::parse(line);auto id=state.at("state_id").s();if(!previous.empty()&&id<=previous)throw std::invalid_argument("probe states must be sorted unique state_id");previous=id;auto result=probe_lookahead_state(in,state,settings,global);output<<result.dump()<<'\n';output.flush();}
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 4;}
}
