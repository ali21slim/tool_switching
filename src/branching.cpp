#include "branching.hpp"
#include "bounds.hpp"
#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <tuple>

std::vector<InsertionChild> insertion_children(const Instance& instance,
                                             const std::vector<int>& partial_order, int job,
                                             std::uint64_t* expert_probe_nodes,
                                             std::map<std::vector<int>, int>* local_bounds) {
    std::vector<InsertionChild> children;
    for (std::size_t pos = 0; pos <= partial_order.size(); ++pos) {
        auto order = partial_order;
        order.insert(order.begin() + static_cast<std::ptrdiff_t>(pos), job);
        int bound;
        auto found = local_bounds ? local_bounds->find(order) : std::map<std::vector<int>, int>::iterator{};
        if (local_bounds && found != local_bounds->end()) bound = found->second;
        else {
            bound = lower_bound(instance, order);
            if (expert_probe_nodes) ++*expert_probe_nodes;
            if (local_bounds) local_bounds->emplace(order, bound);
        }
        children.push_back({std::move(order), bound});
    }
    return children;
}
namespace {
struct Candidate {
    int job;
    long double score;
    std::vector<InsertionChild> children;
};
long double log_add(long double a, long double b) {
    const auto negative_infinity = -std::numeric_limits<long double>::infinity();
    if (a == negative_infinity) return b;
    if (b == negative_infinity) return a;
    if (a < b) std::swap(a, b);
    return a + std::log1p(std::exp(b - a));
}
long double tree_score(const std::vector<InsertionChild>& children, int parent_bound, int upper) {
    int gap = std::max(0, upper - parent_bound);
    if (!gap) throw std::logic_error("expert called on a pruned state");
    std::vector<int> gains;
    for (const auto& child : children)
        if (child.bound < upper) gains.push_back(std::max(1, child.bound - parent_bound));
    // Specified multiway self-similar approximation, not SCIP's binary SVTS.
    // Artificial positive gains belong only to this model, never to pruning.
    std::vector<long double> log_tree(gap + 1, -std::numeric_limits<long double>::infinity());
    for (int g = 1; g <= gap; ++g) {
        long double value = 0; // log(1), the model's current node
        for (int gain : gains) value = log_add(value, log_tree[std::max(0, g - gain)]);
        log_tree[g] = value;
    }
    return log_tree[gap];
}
std::vector<Candidate> rank_candidates(const Instance& instance, const std::vector<int>& order,
                                      const std::vector<int>& remaining, int parent_bound,
                                      int upper, std::uint64_t& probes,
                                      std::map<std::vector<int>, int>& local_bounds) {
    std::vector<Candidate> candidates;
    for (int job : remaining) {
        auto children = insertion_children(instance, order, job, &probes, &local_bounds);
        auto score = tree_score(children, parent_bound, upper);
        candidates.push_back({job, score, std::move(children)});
    }
    std::sort(candidates.begin(), candidates.end(), [](const Candidate& a, const Candidate& b) {
        return a.score != b.score ? a.score < b.score : a.job < b.job;
    });
    return candidates;
}
}

int choose_next_job(const Instance& instance, const std::vector<int>& partial_order,
                    const std::vector<int>& remaining_jobs, int incumbent_cost,
                    BranchPolicy policy, std::uint64_t& expert_probe_nodes) {
    if (remaining_jobs.empty()) throw std::invalid_argument("no remaining job");
    if (remaining_jobs.size() == 1) return remaining_jobs.front();
    if (policy == BranchPolicy::TSB || policy == BranchPolicy::MLSB) {
        // Exact ordered-state bounds are reused only within this decision.
        // This is not subset-state memoization or a search/dominance cache.
        std::map<std::vector<int>, int> local_bounds;
        int parent_bound = lower_bound(instance, partial_order);
        local_bounds.emplace(partial_order, parent_bound);
        auto candidates = rank_candidates(instance, partial_order, remaining_jobs,
                                          parent_bound, incumbent_cost, expert_probe_nodes, local_bounds);
        if (policy == BranchPolicy::TSB) return candidates.front().job;
        using Score = std::tuple<std::uint64_t, std::uint64_t, std::uint64_t, long double, int>;
        Score best;
        bool have_best = false;
        int best_job = -1;
        for (std::size_t k = 0; k < std::min<std::size_t>(3, candidates.size()); ++k) {
            const auto& candidate = candidates[k];
            std::uint64_t live_two = 0, residual_gap = 0, live_one = 0;
            std::vector<int> remaining;
            for (int job : remaining_jobs) if (job != candidate.job) remaining.push_back(job);
            for (const auto& child : candidate.children) {
                if (child.bound >= incumbent_cost || child.order.size() == static_cast<std::size_t>(instance.n)) continue;
                ++live_one;
                std::vector<InsertionChild> second_children;
                if (remaining.size() == 1) {
                    second_children = insertion_children(instance, child.order, remaining.front(),
                                                         &expert_probe_nodes, &local_bounds);
                } else {
                    auto ranked = rank_candidates(instance, child.order, remaining, child.bound,
                                                  incumbent_cost, expert_probe_nodes, local_bounds);
                    // Reuse the chosen job's already evaluated children.
                    second_children = std::move(ranked.front().children);
                }
                for (const auto& grandchild : second_children) {
                    if (grandchild.bound < incumbent_cost && grandchild.order.size() < static_cast<std::size_t>(instance.n)) {
                        ++live_two;
                        residual_gap += static_cast<std::uint64_t>(incumbent_cost - grandchild.bound);
                    }
                }
            }
            Score score{live_two, residual_gap, live_one, candidate.score, candidate.job};
            if (!have_best || score < best) { best = score; best_job = candidate.job; have_best = true; }
        }
        return best_job;
    }
    if (policy != BranchPolicy::Baseline) throw std::invalid_argument("invalid branching policy");
    int best = remaining_jobs.front();
    int best_count = -1;
    for (int job : remaining_jobs) {
        int count = std::accumulate(instance.requirements[job].begin(), instance.requirements[job].end(), 0);
        if (count > best_count) { best = job; best_count = count; }
    }
    return best;
}
