#pragma once
#include "instance.hpp"
int distinct_tool_bound(const Instance& instance);
int lower_bound(const Instance& instance, const std::vector<int>& partial_order);
