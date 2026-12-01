#include "initial_solution.hpp"
#include "ktns.hpp"
#include <limits>

std::vector<int> greedy_complete(const Instance& instance, std::vector<int> order) {
    std::vector<bool> used(instance.n, false);
    for (int job : order) used.at(job) = true;
    while (order.size() < static_cast<std::size_t>(instance.n)) {
        int best = -1, best_cost = std::numeric_limits<int>::max();
        for (int job = 0; job < instance.n; ++job) {
            if (used[job]) continue;
            auto candidate = order;
            candidate.push_back(job);
            int cost = ktns_cost(instance, candidate);
            if (cost < best_cost) { best = job; best_cost = cost; }
        }
        order.push_back(best);
        used[best] = true;
    }
    return order;
}

std::vector<int> refine_relocations(const Instance& instance, std::vector<int> order) {
    int cost = ktns_cost(instance, order);
    for (int accepted = 0; accepted < 3; ++accepted) {
        bool improved = false;
        for (int old_pos = 0; old_pos < instance.n && !improved; ++old_pos) {
            for (int new_pos = 0; new_pos < instance.n; ++new_pos) {
                auto candidate = order;
                int job = candidate[old_pos];
                candidate.erase(candidate.begin() + old_pos);
                candidate.insert(candidate.begin() + new_pos, job);
                int candidate_cost = ktns_cost(instance, candidate);
                if (candidate_cost < cost) {
                    order = std::move(candidate);
                    cost = candidate_cost;
                    improved = true;
                    break;
                }
            }
        }
        if (!improved) break;
    }
    return order;
}

std::vector<int> greedy_initial_solution(const Instance& instance) {
    return refine_relocations(instance, greedy_complete(instance, {}));
}
