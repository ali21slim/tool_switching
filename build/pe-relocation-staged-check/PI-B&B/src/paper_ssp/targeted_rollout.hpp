#pragma once

#include "core.hpp"
#include <bitset>
#include <type_traits>

namespace paper_ssp::targeted_depth1 {

using paper_ssp::join;
using paper_ssp::meet;
using paper_ssp::minus;
using paper_ssp::sz;

using ToolBits = std::bitset<64>;
inline ToolBits join(const ToolBits& a, const ToolBits& b) { return a | b; }
inline ToolBits meet(const ToolBits& a, const ToolBits& b) { return a & b; }
inline ToolBits minus(const ToolBits& a, const ToolBits& b) { return a & ~b; }
inline int sz(const ToolBits& a) { return static_cast<int>(a.count()); }

// Same L2 bound as Engine::bounds, with a compact tool-set representation
// and early exit once the running maximum is enough to prune.
template<class Tools>
int insertion_bound(const P& prefix, const P& remaining, const std::vector<Tools>& tools,
                    int objective, const Tools& used, int capacity, int cutoff) {
    int bound = objective;
    const Tools empty;
    for (std::size_t pivot = 0; pivot < prefix.size(); ++pivot) {
        Tools left, right;
        for (std::size_t k = 0; k <= pivot; ++k) left = join(left, tools[prefix[k]]);
        for (std::size_t k = pivot; k < prefix.size(); ++k) right = join(right, tools[prefix[k]]);
        const auto& pivot_tools = tools[prefix[pivot]];
        const int gamma = std::max(0, sz(minus(meet(left, right), pivot_tools)) -
                                      (objective - sz(used) + capacity));
        auto update = [&](int cost) {
            bound = std::max(bound, objective + std::max(0, sz(pivot_tools) + cost + gamma - capacity));
        };
        auto cross_cost = [&](const Tools& a, const Tools& b) {
            return sz(minus(meet(a, right), left)) + sz(minus(meet(b, left), right)) + sz(minus(meet(a, b), used));
        };
        update(0);
        if (bound >= cutoff) return bound;
        for (std::size_t i = 0; i < remaining.size(); ++i) {
            const auto& a = tools[remaining[i]];
            update(std::min(cross_cost(a, empty), cross_cost(empty, a)));
            if (bound >= cutoff) return bound;
            for (std::size_t j = i + 1; j < remaining.size(); ++j) {
                const auto& b = tools[remaining[j]];
                const auto both = join(a, b);
                update(std::min({cross_cost(both, empty), cross_cost(empty, both), cross_cost(a, b), cross_cost(b, a)}));
                if (bound >= cutoff) return bound;
            }
        }
    }
    return bound;
}

class Rollout {
    Engine& engine;
    const int initial_u;
    const P initial_best;
    std::vector<ToolBits> job_masks;
    ToolBits all_tools;
    P previous_tool_position;
    P magazine_sizes;

public:
    int objective(const P& prefix) {
        const auto& model = engine.model;
        std::fill(previous_tool_position.begin(), previous_tool_position.end(), -1);
        for (std::size_t pos = 0; pos < prefix.size(); ++pos) {
            magazine_sizes[pos] = static_cast<int>(model.tools[prefix[pos]].size());
        }
        int last_full = -1, intervals = 0, requirements = 0, distinct_tools = 0;
        for (int end = 0; end < static_cast<int>(prefix.size()); ++end) {
            for (int tool : model.tools[prefix[end]]) {
                ++requirements;
                const int start = previous_tool_position[tool];
                if (start < 0) {
                    ++distinct_tools;
                } else if (last_full <= start) {
                    ++intervals;
                    // Consecutive demands for this tool have disjoint interiors.
                    // The tool is absent at these positions until this interval is filled.
                    for (int pos = start + 1; pos < end; ++pos) {
                        if (++magazine_sizes[pos] == model.in.c) last_full = pos;
                    }
                }
                previous_tool_position[tool] = end;
            }
            if (magazine_sizes[end] == model.in.c) last_full = end;
        }
        return requirements - intervals - std::min(model.in.c, distinct_tools);
    }

    bool pruned(const P& prefix) {
        const auto& model = engine.model;
        const int switches = objective(prefix);
        const auto reaches_cutoff = [&](const auto& tools, const auto& all) {
            using Tools = typename std::decay_t<decltype(tools)>::value_type;
            Tools used;
            for (int job : prefix) used = join(used, tools[job]);
            const int missing = sz(all) - sz(used);
            const int first = switches + std::min(missing, std::max(0, sz(all) - model.in.c));
            return first >= engine.U ||
                   insertion_bound(prefix, model.rest(prefix), tools, switches, used,
                                   model.in.c, engine.U) >= engine.U;
        };
        const bool lower_bound_prunes = job_masks.empty()
            ? reaches_cutoff(model.tools, model.all)
            : reaches_cutoff(job_masks, all_tools);
        return lower_bound_prunes || engine.l3(prefix, engine.U) >= engine.U;
    }

private:
    void visit(P& prefix) {
        engine.check();
        engine.nodes = add(engine.nodes, 1);
        if (prefix.size() == static_cast<std::size_t>(engine.model.in.n)) {
            const int switches = objective(prefix);
            if (switches < engine.U) {
                engine.U = switches;
                engine.best = prefix;
            }
            return;
        }
        if (!pruned(prefix)) expand(prefix, engine.model.job(prefix));
    }

    void expand(P& prefix, int job) {
        // Moving the new job one slot at a time preserves ascending insertion
        // order and lets all positions share the candidate's incumbent.
        prefix.insert(prefix.begin(), job);
        for (std::size_t position = 0; position + 1 < prefix.size(); ++position) {
            visit(prefix);
            std::swap(prefix[position], prefix[position + 1]);
        }
        visit(prefix);
        prefix.pop_back();
    }

public:
    explicit Rollout(Engine& probe)
        : engine(probe), initial_u(probe.U), initial_best(probe.best),
          previous_tool_position(probe.model.in.m), magazine_sizes(probe.model.in.n) {
        engine.model.prepare_pair_costs([&] { engine.check(); });
        const auto& model = engine.model;
        if (model.all.size() <= all_tools.size()) {
            job_masks.resize(model.in.n);
            std::size_t bit = 0;
            for (int tool : model.all) {
                for (std::size_t job = 0; job < job_masks.size(); ++job) {
                    if (model.tools[job].count(tool)) job_masks[job].set(bit);
                }
                all_tools.set(bit++);
            }
        }
    }

    U64 count(P prefix, int job) {
        engine.U = initial_u;
        engine.best = initial_best;
        engine.nodes = 1;
        prefix.reserve(engine.model.in.n);
        // Once siblings disagree on the order of two placed jobs, later
        // insertions cannot reconcile their prefixes. No bounds cache is needed.
        expand(prefix, job);
        engine.check();
        return engine.nodes;
    }
};

} // namespace paper_ssp::targeted_depth1
