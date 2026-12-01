#pragma once
#include "diagnostic_json.hpp"
#include "instance.hpp"
#include <cstdint>
struct LookaheadSettings {std::uint64_t width_budget=50000,depth_budget=200000;double seconds=45;};
diagnostic_json::J probe_lookahead_state(const Instance&,const diagnostic_json::J&,const LookaheadSettings&,std::uint64_t& global_remaining);
