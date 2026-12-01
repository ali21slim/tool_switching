#include "ktns.hpp"
#include <algorithm>
#include <cstdint>
#include <limits>
#include <numeric>
#include <stdexcept>

namespace {
thread_local KtnsCounts* active_counts=nullptr;
thread_local KtnsPhase active_phase=KtnsPhase::Baseline;
thread_local KtnsDeadline* active_deadline=nullptr;
int checked_result(int value) {
    if(active_deadline && active_deadline->elapsed()>=active_deadline->limit) {
        *active_deadline->inflight=true;if(active_deadline->enforce)throw DeadlineExpired();
    }
    return value;
}
}
KtnsDeadline::KtnsDeadline(std::function<double()> clock,double budget,bool& flag,bool enforce_checks):previous(active_deadline),elapsed(std::move(clock)),limit(budget),inflight(&flag),enforce(enforce_checks) { active_deadline=this; }
KtnsDeadline::~KtnsDeadline() { active_deadline=previous; }
void ktns_deadline_checkpoint() {
    if(active_deadline && active_deadline->enforce && active_deadline->elapsed()>=active_deadline->limit) throw DeadlineExpired();
}
KtnsScope::KtnsScope(KtnsCounts& counts,KtnsPhase phase): previous(active_counts), previous_phase(active_phase) {
    active_counts=&counts; active_phase=phase;
}
KtnsScope::~KtnsScope() { active_counts=previous; active_phase=previous_phase; }
int ktns_cost(const Instance& instance, const std::vector<int>& permutation) {
    ktns_deadline_checkpoint();
    if(active_counts) {
        ++active_counts->total;
        switch(active_phase) {
            case KtnsPhase::Baseline: ++active_counts->baseline; break;
            case KtnsPhase::Prefix: ++active_counts->prefix; break;
            case KtnsPhase::Completion: ++active_counts->completion; break;
            case KtnsPhase::Goal: ++active_counts->goal; break;
            case KtnsPhase::Refinement: ++active_counts->refinement; break;
            case KtnsPhase::Verification: ++active_counts->verification; break;
            case KtnsPhase::PrefixScoring: ++active_counts->prefix_scoring; break;
        }
    }
    std::vector<std::uint8_t> seen(instance.n, 0);
    for (int job : permutation) {
        if (job < 0 || job >= instance.n || seen[job]) throw std::invalid_argument("invalid or repeated job ID");
        seen[job] = 1;
    }
    if (permutation.empty()) return checked_result(0);
    const int length = static_cast<int>(permutation.size());
    const int infinity = std::numeric_limits<int>::max();
    // next[p][t] is the first use at or after p; next[p+1] is strictly after p.
    std::vector<std::vector<int>> next(length + 1, std::vector<int>(instance.m, infinity));
    for (int p = length - 1; p >= 0; --p) {
        next[p] = next[p + 1];
        for (int t = 0; t < instance.m; ++t)
            if (instance.requirements[permutation[p]][t]) next[p][t] = p;
    }
    std::vector<int> tools(instance.m);
    std::iota(tools.begin(), tools.end(), 0);
    std::sort(tools.begin(), tools.end(), [&](int a, int b) {
        return next[0][a] != next[0][b] ? next[0][a] < next[0][b] : a < b;
    });
    std::vector<std::uint8_t> loaded(instance.m, 0);
    for (int k = 0; k < instance.c; ++k) loaded[tools[k]] = 1;
    int cost = 0;
    for (int p = 0; p < length; ++p) {
        const auto& required = instance.requirements[permutation[p]];
        for (int t = 0; t < instance.m; ++t) {
            if (!required[t] || loaded[t]) continue;
            int victim = -1;
            for (int u = 0; u < instance.m; ++u) {
                if (!loaded[u] || required[u]) continue;
                if (victim < 0 || next[p + 1][u] > next[p + 1][victim] ||
                    (next[p + 1][u] == next[p + 1][victim] && u > victim)) victim = u;
            }
            if (victim < 0) throw std::logic_error("no legal eviction; invalid instance");
            loaded[victim] = 0;
            loaded[t] = 1;
            ++cost;
        }
    }
    return checked_result(cost);
}
