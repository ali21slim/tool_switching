#pragma once

#include "paper_ssp/core.hpp"
#include <cmath>
#include <ctime>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace ssp_router {
using namespace paper_ssp;
using Clock = std::chrono::steady_clock;
using diagnostic_json::ints;

inline double elapsed(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

inline J seconds_json(double seconds) {
    J value;
    value.type = J::Number;
    std::ostringstream number;
    number << std::setprecision(15) << seconds;
    value.text = number.str();
    return value;
}

inline double thread_cpu_seconds() {
#ifdef _WIN32
    FILETIME created{}, exited{}, kernel{}, user{};
    if (!GetThreadTimes(GetCurrentThread(), &created, &exited, &kernel, &user)) return -1.;
    const auto ticks = [](FILETIME value) {
        return (U64(value.dwHighDateTime) << 32) | value.dwLowDateTime;
    };
    return (ticks(kernel) + ticks(user)) * 1e-7;
#elif defined(CLOCK_THREAD_CPUTIME_ID)
    timespec time{};
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &time) != 0) return -1.;
    return time.tv_sec + time.tv_nsec * 1e-9;
#else
    return -1.;
#endif
}

inline J cpu_time_since(double began) {
    const double ended = thread_cpu_seconds();
    return began >= 0. && ended >= began ? seconds_json(ended - began) : J();
}

struct Incumbent {
    P order;
    int upper = std::numeric_limits<int>::max();
};

inline J upper_json(const Incumbent& witness) {
    return witness.order.empty() ? J() : J(witness.upper);
}

inline void verify(const Model& model, const Incumbent& witness) {
    verify_incumbent(model, witness.order, witness.upper);
}

inline const char* threshold_route(int upper, int m, int c, int delta) {
    return upper - (m - c) <= delta ? "PE" : "PI";
}

enum class Algorithm { PE, PI_H, PI };

struct Search {
    Incumbent incumbent;
    std::string status;
    std::string reason;
    int root_lower = -1;
    int certified_lower = -1;
    U64 nodes = 0;
    U64 bounds = 0, mst = 0, memo_hits = 0, decisions = 0;
    double search_setup_seconds = 0., root_bound_seconds = 0., witness_verification_seconds = 0.;
    U64 nonexact_prunes = 0;
    double wall_seconds = 0.;
    double native_search_seconds = 0.;
    J cpu_seconds;
    int first_candidate_upper = -1;
    double first_candidate_seconds = 0.;

    J json() const {
        return J::object({
            {"bound_evaluations", bounds}, {"mst_evaluations", mst},
            {"memo_hits", memo_hits}, {"branching_decisions", decisions},
            {"search_setup_seconds", seconds_json(search_setup_seconds)},
            {"root_bound_seconds", seconds_json(root_bound_seconds)},
            {"final_witness_verification_seconds", seconds_json(witness_verification_seconds)},
            {"status", status}, {"termination_reason", reason}, {"UB", upper_json(incumbent)},
            {"witness", ints(incumbent.order)}, {"nodes", nodes}, {"nonexact_prunes", nonexact_prunes},
            {"root_LB", root_lower < 0 ? J() : J(root_lower)},
            {"certified_LB", certified_lower < 0 ? J() : J(certified_lower)},
            {"first_candidate", first_candidate_upper < 0 ? J() : J::object({
                {"policy", "PE_INPUT_ORDER"}, {"UB", first_candidate_upper},
                {"wall_seconds", seconds_json(first_candidate_seconds)}
            })},
            {"wall_seconds", seconds_json(wall_seconds)}, {"cpu_seconds", cpu_seconds}
        });
    }
};

inline Search search(const Instance& original, Algorithm algorithm, const Incumbent& seed,
                     Clock::time_point invocation_start, double total, double cap, std::size_t memo_limit,
                     const std::function<void(Engine&)>& configure = {}) {
    const auto stage_start = Clock::now();
    const auto stage_cpu = thread_cpu_seconds();
    const double stage_offset = std::chrono::duration<double>(stage_start - invocation_start).count();
    const double cutoff = std::min(total, stage_offset + cap);
    Engine engine(original);
    engine.start = invocation_start;
    engine.seconds = cutoff;
    engine.maxmemo = memo_limit;
    engine.best = seed.order;
    engine.U = seed.upper;
    Search result;
    result.status = "TREE_COMPLETE";
    result.reason = "TREE_COMPLETE";
    auto search_start = Clock::time_point{};
    try {
        if (configure) configure(engine);
        engine.check();
        const bool pe = algorithm == Algorithm::PE;
        P root;
        if (pe) {
            engine.reference_order = seed.order;
            if (engine.reference_order.empty()) {
                engine.reference_order.resize(original.n);
                std::iota(engine.reference_order.begin(), engine.reference_order.end(), 0);
                // Evaluate the reference permutation as PE's first feasible candidate.
                // Algorithm 2 still enters preliminary PE with an empty incumbent.
                const int candidate = engine.model.iga(engine.reference_order);
                const double found = elapsed(invocation_start);
                if (found >= cutoff) throw Limit("TIME_LIMIT");
                engine.best = engine.reference_order;
                engine.U = candidate;
                result.first_candidate_upper = candidate;
                result.first_candidate_seconds = found - stage_offset;
            }
        } else {
            root = engine.model.seed();
        }
        search_start = Clock::now();
        result.search_setup_seconds = std::chrono::duration<double>(search_start - stage_start).count();
        result.root_lower = pe ? engine.l4(root) : engine.bounds(root).back();
        engine.check();
        result.root_bound_seconds = elapsed(search_start);
        if (result.root_lower < engine.U) {
            const char* mode = pe ? "paper_pe" : algorithm == Algorithm::PI_H ? "paper_pi_h" : "paper_pi";
            engine.dfs(root, mode);
        }
        engine.check();
    } catch (const Limit& error) {
        result.reason = error.what();
        result.status = result.reason == "TIME_LIMIT" ? "TIME_LIMIT" : "ERROR";
    } catch (const std::bad_alloc&) {
        result.status = "ERROR";
        result.reason = "MEMORY_LIMIT";
    }
    if (search_start != Clock::time_point{}) result.native_search_seconds = elapsed(search_start);
    result.incumbent = {std::move(engine.best), engine.U};
    const auto verify_start = Clock::now();
    if (!result.incumbent.order.empty()) verify(engine.model, result.incumbent);
    result.witness_verification_seconds = elapsed(verify_start);
    result.bounds = engine.bound_evals;
    result.mst = engine.mst_evals;
    result.memo_hits = engine.cache_hits;
    result.decisions = engine.job_selection_count;
    result.nodes = engine.nodes;
    result.nonexact_prunes = engine.heuristic_fathoms;
    if (result.nonexact_prunes == 0 && result.status != "ERROR") {
        result.certified_lower = result.root_lower;
        if (result.status == "TREE_COMPLETE" && !result.incumbent.order.empty()) {
            result.certified_lower = result.incumbent.upper;
        }
    }
    result.wall_seconds = elapsed(stage_start);
    result.cpu_seconds = cpu_time_since(stage_cpu);
    return result;
}

struct Preprocessing {
    Incumbent incumbent;
    int lower = -1;
    J stages = J::object();

    void improve(const Incumbent& candidate) {
        if (candidate.upper < incumbent.upper) incumbent = candidate;
    }

    void accept(const char* name, const Search& result) {
        improve(result.incumbent);
        const int old_bound = lower;
        if (result.nonexact_prunes == 0) lower = std::max(lower, result.certified_lower);
        if (!incumbent.order.empty() && lower > incumbent.upper) {
            throw std::logic_error("Certified lower bound exceeds a verified incumbent");
        }
        J stage = result.json();
        stage["valid_LB_promoted"] = lower > old_bound;
        stage["proves_optimality"] = proven();
        stages[name] = std::move(stage);
    }

    bool proven() const { return !incumbent.order.empty() && lower == incumbent.upper; }

    J json() const {
        return J::object({{"LB", lower < 0 ? J() : J(lower)}, {"UB", upper_json(incumbent)},
                          {"witness", ints(incumbent.order)}, {"stages", stages}});
    }
};
}
