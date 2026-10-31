#pragma once
#include "instance.hpp"
#include <cstdint>
#include <map>

enum class BranchPolicy { Baseline, TSB, MLSB };
struct InsertionChild {
    std::vector<int> order;
    int bound;
};
std::vector<InsertionChild> insertion_children(const Instance& instance,
                                             const std::vector<int>& partial_order, int job,
                                             std::uint64_t* expert_probe_nodes = nullptr,
                                             std::map<std::vector<int>, int>* local_bounds = nullptr);
int choose_next_job(const Instance& instance,
                    const std::vector<int>& partial_order,
                    const std::vector<int>& remaining_jobs,
                    int incumbent_cost,
                    BranchPolicy policy,
                    std::uint64_t& expert_probe_nodes);
