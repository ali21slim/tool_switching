#pragma once
#include "instance.hpp"
#include <cstdint>
#include <functional>
#include <stdexcept>
enum class KtnsPhase { Baseline, Prefix, Completion, Goal, Refinement, Verification, PrefixScoring };
struct KtnsCounts {
    std::uint64_t baseline=0, prefix=0, completion=0, goal=0, refinement=0, verification=0, prefix_scoring=0, total=0;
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
struct DeadlineExpired : std::runtime_error { DeadlineExpired():std::runtime_error("initializer deadline expired"){} };
// Optional scoped checkpoints around individual evaluator calls. Old modes do not enable them.
class KtnsDeadline {
    KtnsDeadline* previous;
public:
    std::function<double()> elapsed;
    double limit;
    bool* inflight;
    bool enforce;
    KtnsDeadline(std::function<double()> clock,double budget,bool& exceeded_inflight,bool enforce_checks=true);
    ~KtnsDeadline();
    KtnsDeadline(const KtnsDeadline&)=delete;
};
void ktns_deadline_checkpoint();
int ktns_cost(const Instance& instance, const std::vector<int>& permutation);
