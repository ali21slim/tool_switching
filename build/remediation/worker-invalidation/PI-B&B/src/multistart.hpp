#pragma once
#include "instance.hpp"
#include <cstdint>
#include <set>

struct PrefixGenerator {
    std::uint64_t q=0, examined=0, duplicates=0, emitted=0;
    bool exhausted=false;
    std::set<std::vector<int>> seen;
    bool next(const Instance&,std::vector<int>& prefix);
};
// Shared between production and fake-clock tests; stop only after a completed candidate.
bool multistart_stop(std::uint64_t completed,int target_count,double target_ms,double elapsed_ms,bool& safety_cap_hit);
