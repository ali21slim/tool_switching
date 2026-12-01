#pragma once
#include "branching.hpp"
#include <fstream>
#include <string>
class MlsbStateCapture {
    std::ofstream stream_;std::string instance_id_;std::uint64_t records_=0,ordinal_=0;
public:
    MlsbStateCapture(const std::string& path,const std::string& instance_id);
    void decision(const std::vector<int>& prefix,const std::vector<int>& remaining,int upper,int parent_bound,
        const std::vector<mlsb_scoring::Statistics>& candidates,const std::vector<std::pair<int,long double>>& top5,int chosen,std::uint64_t probes);
    void finish();
    std::uint64_t count()const{return records_;}
};
std::string mlsb_long_double(long double);
