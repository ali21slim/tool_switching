#pragma once
#include "instance.hpp"
#include <cstdint>
enum class KtnsPhase { Baseline, Prefix, Completion, Goal, Refinement, Verification };
struct KtnsCounts {
    std::uint64_t baseline=0, prefix=0, completion=0, goal=0, refinement=0, verification=0, total=0;
};
// Scoped, optional telemetry; the evaluator's objective logic is unchanged.
class KtnsScope {
    KtnsCounts* previous;
    KtnsPhase previous_phase;
public:
    KtnsScope(KtnsCounts&, KtnsPhase);
    ~KtnsScope();
    KtnsScope(const KtnsScope&)=delete;
    KtnsScope& operator=(const KtnsScope&)=delete;
};
int ktns_cost(const Instance& instance, const std::vector<int>& permutation);
