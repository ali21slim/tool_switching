#include "bounds.hpp"
#include "ktns.hpp"
#include <algorithm>

// Every insertion extension contains P as a subsequence. Removing jobs from
// any feasible full schedule cannot increase its optimal insertion cost:
// retain its magazine evolution between retained jobs, shortcutting omitted
// jobs; direct insertion distance is no greater than the intervening loads.
// KTNS optimizes the retained order, so KTNS(P) is a lower bound.
// Every distinct required tool must be loaded at least once; at most c are
// initially free. Thus distinct-c is a lower bound. Their maximum is valid.
int distinct_tool_bound(const Instance& instance) {
    int count = 0;
    for (int t = 0; t < instance.m; ++t) {
        bool used = false;
        for (const auto& row : instance.requirements) used = used || row[t];
        count += used;
    }
    return std::max(0, count - instance.c);
}
int lower_bound(const Instance& instance, const std::vector<int>& partial_order) {
    return std::max(ktns_cost(instance, partial_order), distinct_tool_bound(instance));
}
