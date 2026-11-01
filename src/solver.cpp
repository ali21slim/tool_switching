#include "solver.hpp"
#include "initial_solution.hpp"
#include "bounds.hpp"
#include "ktns.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <functional>
#include <limits>
#include <stdexcept>

SolveResult solve(const Instance& instance, const SolveOptions& options) {
    const auto start = std::chrono::steady_clock::now();
    instance.validate();
    if (!std::isfinite(options.time_limit_s) || options.time_limit_s < 0)
        throw std::invalid_argument("time limit must be finite and nonnegative");
    SolveResult result;
    result.permutation = greedy_initial_solution(instance);
    result.objective = ktns_cost(instance, result.permutation);
    auto elapsed = [&]() { return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count(); };
    // Root proof precedes DFS and all limit checks; DFS counters remain zero.
    if (lower_bound(instance, {}) < result.objective) {
        std::function<void(const std::vector<int>&)> dfs = [&](const std::vector<int>& order) {
            if (result.status != "OPTIMAL") return;
            if (options.time_limit_s > 0 && elapsed() >= options.time_limit_s * 1000) {
                result.status = "TIME_LIMIT"; return;
            }
            if (options.node_limit && result.search_nodes >= options.node_limit) {
                result.status = "NODE_LIMIT"; return;
            }
            ++result.search_nodes;
            if (order.size() == static_cast<std::size_t>(instance.n)) {
                ++result.search_leaves;
                int cost = ktns_cost(instance, order);
                if (cost < result.objective) { result.objective = cost; result.permutation = order; }
                return;
            }
            if (lower_bound(instance, order) >= result.objective) { ++result.bound_prunes; return; }
            std::vector<int> remaining;
            for (int j = 0; j < instance.n; ++j)
                if (std::find(order.begin(), order.end(), j) == order.end()) remaining.push_back(j);
            ++result.branch_decisions;
            int job = choose_next_job(instance, order, remaining, result.objective,
                                      options.policy, result.expert_probe_nodes);
            for (const auto& child : insertion_children(instance, order, job)) {
                dfs(child.order);
                if (result.status != "OPTIMAL") break;
            }
        };
        dfs({});
    }
    result.elapsed_ms = elapsed();
    return result;
}
