#include "solver.hpp"
#include "bounds.hpp"
#include "ktns.hpp"
#include <algorithm>
#include <functional>
#include <iostream>
#include <numeric>
#include <random>
#include <set>
#include <stdexcept>
#include <tuple>

void check(bool, const char*);
void test_ktns();
void test_initializer();
void test_experiment_A();
void test_research_v2();
void test_mlsb_gap();
void test_mlsb_width5();
void test_mlsb_diagnostic();
int magazine_oracle(const Instance&, const std::vector<int>&);
Instance random_instance(std::mt19937&, int);

namespace {
// Small exact-integer recurrence independently checks the production log model
// and the entire MLSB tuple. Bound values come from the magazine DP oracle.
struct RefCandidate {
    int job;
    std::uint64_t tree;
    std::vector<std::pair<std::vector<int>, int>> children;
};
int oracle_bound(const Instance& instance, const std::vector<int>& order) {
    int distinct = 0;
    for (int tool = 0; tool < instance.m; ++tool) {
        bool used = false;
        for (const auto& row : instance.requirements) if (row[tool]) used = true;
        distinct += used;
    }
    return std::max(magazine_oracle(instance, order), std::max(0, distinct - instance.c));
}
std::vector<RefCandidate> reference_ranking(const Instance& instance, const std::vector<int>& order,
                                          const std::vector<int>& remaining, int upper,
                                          std::set<std::vector<int>>& evaluated) {
    int parent = oracle_bound(instance, order), gap = upper - parent;
    std::vector<RefCandidate> candidates;
    for (int job : remaining) {
        RefCandidate candidate{job, 0, {}};
        for (std::size_t pos = 0; pos <= order.size(); ++pos) {
            auto child = order;
            child.insert(child.begin() + static_cast<std::ptrdiff_t>(pos), job);
            evaluated.insert(child);
            candidate.children.push_back({child, oracle_bound(instance, child)});
        }
        std::vector<std::uint64_t> tree(gap + 1, 0);
        for (int g = 1; g <= gap; ++g) {
            tree[g] = 1;
            for (const auto& child : candidate.children) if (child.second < upper)
                tree[g] += tree[std::max(0, g - std::max(1, child.second - parent))];
        }
        candidate.tree = tree[gap];
        candidates.push_back(std::move(candidate));
    }
    std::sort(candidates.begin(), candidates.end(), [](const RefCandidate& a, const RefCandidate& b) {
        return std::tie(a.tree, a.job) < std::tie(b.tree, b.job);
    });
    return candidates;
}
void test_expert_scores() {
    std::mt19937 rng(20261030);
    for (int trial = 0; trial < 100; ++trial) {
        Instance instance;
        do { instance = random_instance(rng, 6); } while (instance.n < 3);
        std::vector<int> order(instance.n);
        std::iota(order.begin(), order.end(), 0);
        std::shuffle(order.begin(), order.end(), rng);
        order.resize(rng() % (instance.n - 1)); // at least two remaining jobs
        std::vector<int> remaining;
        for (int j = 0; j < instance.n; ++j)
            if (std::find(order.begin(), order.end(), j) == order.end()) remaining.push_back(j);
        int upper = oracle_bound(instance, order) + 1 + static_cast<int>(rng() % 4);
        std::set<std::vector<int>> evaluated;
        auto ranked = reference_ranking(instance, order, remaining, upper, evaluated);
        std::uint64_t probes = 0;
        int actual = choose_next_job(instance, order, remaining, upper, BranchPolicy::TSB, probes);
        check(actual == ranked.front().job, "TSB scoring/tie mismatch");
        check(probes == evaluated.size(), "TSB probe count mismatch");
        using Score = std::tuple<std::uint64_t, std::uint64_t, std::uint64_t, std::uint64_t, int>;
        std::set<Score> scores;
        for (std::size_t k = 0; k < std::min<std::size_t>(3, ranked.size()); ++k) {
            const auto& candidate = ranked[k];
            std::uint64_t live_two = 0, gap_sum = 0, live_one = 0;
            std::vector<int> second_remaining;
            for (int j : remaining) if (j != candidate.job) second_remaining.push_back(j);
            for (const auto& child : candidate.children) {
                if (child.second >= upper || child.first.size() == static_cast<std::size_t>(instance.n)) continue;
                ++live_one;
                auto second = reference_ranking(instance, child.first, second_remaining, upper, evaluated);
                for (const auto& grandchild : second.front().children) {
                    if (grandchild.second < upper && grandchild.first.size() < static_cast<std::size_t>(instance.n)) {
                        ++live_two;
                        gap_sum += upper - grandchild.second;
                    }
                }
            }
            scores.insert({live_two, gap_sum, live_one, candidate.tree, candidate.job});
        }
        probes = 0;
        actual = choose_next_job(instance, order, remaining, upper, BranchPolicy::MLSB, probes);
        check(actual == std::get<4>(*scores.begin()), "MLSB scoring/tie mismatch");
        check(probes == evaluated.size(), "MLSB cache/probe count mismatch");
        std::uint64_t unchanged = 17;
        check(choose_next_job(instance, order, {remaining.front()}, upper, BranchPolicy::MLSB, unchanged) == remaining.front()
              && unchanged == 17, "single remaining job performed expert simulation");
    }
    std::cout << "Experts: 100 independent integer-score and unique-probe comparisons passed\n";
}
void check_result(const Instance& instance, const SolveResult& result) {
    auto order = result.permutation;
    std::sort(order.begin(), order.end());
    check(order.size() == static_cast<std::size_t>(instance.n), "wrong permutation size");
    for (int j = 0; j < instance.n; ++j) check(order[j] == j, "not a full permutation");
    check(ktns_cost(instance, result.permutation) == result.objective, "incumbent cost mismatch");
}
void test_search(const std::vector<BranchPolicy>& policies) {
    std::mt19937 rng(20261030);
    for (int trial = 0; trial < 100; ++trial) {
        auto instance = random_instance(rng, 7);
        std::vector<int> order(instance.n);
        std::iota(order.begin(), order.end(), 0);
        std::vector<std::pair<std::vector<int>, int>> completions;
        int optimum = 1000000;
        do {
            int cost = magazine_oracle(instance, order);
            optimum = std::min(optimum, cost);
            completions.push_back({order, cost});
        } while (std::next_permutation(order.begin(), order.end()));
        for (auto policy : policies) {
            auto result = solve(instance, {policy, 0, 0});
            check(result.status == "OPTIMAL" && result.objective == optimum, "solver disagrees with complete-permutation DP oracle");
            check_result(instance, result);
            if (policy == BranchPolicy::Baseline) check(result.expert_probe_nodes == 0, "baseline probes");
            check(result.search_leaves + result.bound_prunes + result.branch_decisions == result.search_nodes,
                  "DFS states are not partitioned into leaves, prunes and decisions");
        }
        for (int sample = 0; sample < 5; ++sample) {
            std::shuffle(order.begin(), order.end(), rng);
            auto partial = order;
            partial.resize(rng() % (partial.size() + 1));
            int completion_optimum = 1000000;
            for (const auto& item : completions) {
                std::size_t next = 0;
                for (int job : item.first) if (next < partial.size() && job == partial[next]) ++next;
                if (next == partial.size()) completion_optimum = std::min(completion_optimum, item.second);
            }
            check(lower_bound(instance, partial) <= completion_optimum, "invalid insertion lower bound");
        }
    }
    // Test-only traversal deliberately ignores bound pruning.
    for (int n = 1; n <= 6; ++n) {
        Instance instance{n, 3, 2, {}};
        for (int j = 0; j < n; ++j) instance.requirements.push_back({j % 2, (j + 1) % 2, j % 3 == 0});
        for (auto policy : policies) {
            std::set<std::vector<int>> leaves;
            std::uint64_t probes = 0, total = 0;
            std::function<void(const std::vector<int>&)> traverse = [&](const std::vector<int>& partial) {
                if (partial.size() == static_cast<std::size_t>(n)) { ++total; leaves.insert(partial); return; }
                std::vector<int> remaining;
                for (int j = 0; j < n; ++j)
                    if (std::find(partial.begin(), partial.end(), j) == partial.end()) remaining.push_back(j);
                int job = choose_next_job(instance, partial, remaining, 10, policy, probes);
                for (const auto& child : insertion_children(instance, partial, job)) traverse(child.order);
            };
            traverse({});
            std::uint64_t factorial = 1;
            for (int k = 2; k <= n; ++k) factorial *= k;
            check(total == factorial && leaves.size() == factorial, "insertion traversal omitted or duplicated permutations");
        }
    }
    // Find a deterministic case whose root bound cannot prove the incumbent.
    Instance hard;
    bool found = false;
    for (int trial = 0; trial < 2000 && !found; ++trial) {
        auto candidate = random_instance(rng, 7);
        auto result = solve(candidate, {BranchPolicy::Baseline, 0, 1});
        if (result.status == "NODE_LIMIT") { hard = candidate; found = true; }
    }
    check(found, "no nontrivial limit fixture");
    for (auto policy : policies) {
        auto node = solve(hard, {policy, 0, 1});
        check(node.status == "NODE_LIMIT" && node.search_nodes == 1, "node limit semantics");
        check_result(hard, node);
        auto time = solve(hard, {policy, 1e-12, 1});
        check(time.status == "TIME_LIMIT" && time.search_nodes == 0, "expired time limit semantics");
        check_result(hard, time);
    }
    Instance root{3, 3, 3, {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}}};
    for (auto policy : policies) {
        auto result = solve(root, {policy, 1e-12, 1});
        check(result.status == "OPTIMAL" && result.objective == 0 && result.search_nodes == 0 &&
              result.search_leaves == 0 && result.bound_prunes == 0 && result.branch_decisions == 0 &&
              result.expert_probe_nodes == 0, "root proof counters");
        Instance repeated{4, 3, 2, {{1, 1, 0}, {0, 1, 1}, {1, 1, 0}, {0, 1, 1}}};
        check(solve(repeated, {policy, 0, 0}).objective == 1, "repeated-tools optimum");
    }
    std::cout << "Solver: 100 exhaustive DP comparisons, 500 bound checks, n<=6 insertion completeness, limits passed ("
              << policies.size() << " policies)\n";
}
}
int main() {
    try {
        test_ktns();
        test_initializer();
        test_experiment_A();
        test_research_v2();
        test_mlsb_gap();
        test_mlsb_width5();
        test_mlsb_diagnostic();
        test_expert_scores();
        test_search({BranchPolicy::Baseline, BranchPolicy::TSB, BranchPolicy::MLSB});
        return 0;
    } catch (const std::exception& error) { std::cerr << "FAIL: " << error.what() << '\n'; return 1; }
}
