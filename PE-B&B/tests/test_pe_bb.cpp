#include "paper_ssp/core.hpp"
#include "paper_ssp/hgs_cbb.hpp"
#include "pe_bb.hpp"
#include "ktns.hpp"
#include "../../router/native/cbb.hpp"
#include "../../router/native/learned_order.hpp"

#include <iomanip>
#include <iostream>
#include <random>
#include <unordered_map>

namespace {
namespace pe = paper_ssp::pe;
using pe::Sequence;
using Clock = std::chrono::steady_clock;
using Mask = std::uint32_t;

void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

template<class Fn>
void rejects(Fn fn) {
    try {
        fn();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error("expected invalid_argument");
}

double elapsed(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

Instance make_instance(int tools, int capacity, const std::vector<Sequence>& jobs) {
    Instance in{static_cast<int>(jobs.size()), tools, capacity, {}};
    for (const auto& job : jobs) {
        in.requirements.emplace_back(tools);
        for (int tool : job) in.requirements.back().at(tool) = 1;
    }
    return in;
}

int count(Mask bits) {
    int total = 0;
    for (; bits; bits &= bits - 1) ++total;
    return total;
}

// Independent TRP DP over every full feasible magazine, including free initial loading.
struct Oracle {
    explicit Oracle(const Instance& input) : in(input), required(in.n), feasible(in.n) {
        require(in.m < 20, "oracle fixture too large");
        for (int job = 0; job < in.n; ++job)
            for (int t = 0; t < in.m; ++t)
                if (in.requirements[job][t]) required[job] |= Mask{1} << t;
        for (Mask mag = 0; mag < (Mask{1} << in.m); ++mag) {
            if (count(mag) != in.c) continue;
            for (int j = 0; j < in.n; ++j)
                if ((mag & required[j]) == required[j]) feasible[j].push_back(mag);
        }
    }

    Sequence advance(int previous, int job, const Sequence& costs) const {
        Sequence next(feasible[job].size(), 0);
        if (previous < 0) return next;
        for (std::size_t x = 0; x < next.size(); ++x) {
            next[x] = infinity;
            for (std::size_t y = 0; y < costs.size(); ++y)
                next[x] = std::min(next[x], costs[y] + count(feasible[job][x] & ~feasible[previous][y]));
        }
        return next;
    }

    int minimum(const Sequence& costs) const {
        return costs.empty() ? 0 : *std::min_element(costs.begin(), costs.end());
    }

    int cost(const Sequence& order) const {
        Sequence costs;
        int previous = -1;
        for (int j : order) {
            costs = advance(previous, j, costs);
            previous = j;
        }
        return minimum(costs);
    }

    void check_witness(const pe::Incumbent& witness, int optimum) const {
        auto order = witness.sequence;
        std::sort(order.begin(), order.end());
        Sequence valid(in.n);
        std::iota(valid.begin(), valid.end(), 0);
        require(order == valid, "invalid best permutation");
        require(witness.objective == optimum && cost(witness.sequence) == optimum,
                "incorrect witness objective");
    }

    std::vector<Mask> check_prefix(const pe::PrefixEvaluation& actual, const Sequence& prefix,
                                   Mask used, Mask remaining, int optimum) const {
        require(actual.objective == optimum, "KTNS disagrees with independent TRP DP");
        require(actual.magazines.size() == prefix.size(), "missing KTNS magazines");
        Mask previous = 0;
        int switches = 0;
        std::vector<Mask> magazines;
        magazines.reserve(prefix.size());
        for (std::size_t p = 0; p < prefix.size(); ++p) {
            Mask mag = 0;
            for (int t : actual.magazines[p]) {
                require(t >= 0 && t < in.m, "invalid tool ID");
                mag |= Mask{1} << t;
            }
            require(count(mag) == in.c && actual.magazines[p].size() == std::size_t(in.c),
                    "incorrect magazine capacity");
            require((mag & required[prefix[p]]) == required[prefix[p]], "job tools missing");
            if (p) switches += count(mag & ~previous);
            previous = mag;
            magazines.push_back(mag);
        }
        require(switches == optimum, "incorrect magazine transition cost");
        const Mask active = prefix.empty() ? remaining : (remaining | required[prefix.back()]);
        const auto expected = prefix.empty() ? std::max(0, count(active) - in.c)
            : optimum + count(active) - std::min(in.c, count(used & active) + std::max(0, in.c - count(used)));
        require(actual.l4 == expected, "L4 formula mismatch");
        return magazines;
    }

    std::uint64_t key(const Sequence& prefix) const {
        std::uint64_t value = 0;
        for (int job : prefix) value = value * (in.n + 1) + job + 1;
        return value;
    }

    void check_dominance(const pe::PrefixEvaluation& actual, const Sequence& prefix,
                         const std::vector<Mask>& magazines, int optimum) {
        const auto check_swap = [&](std::size_t right) {
            auto swapped = prefix;
            std::swap(swapped[right - 1], swapped[right]);
            // The oracle visits smaller siblings first, so a descending pair's
            // representative already has an independently computed optimum.
            const auto representative = completion_optima.find(key(swapped));
            require(representative != completion_optima.end() && representative->second <= optimum,
                    "dominance swap worsens the best completion");
            ++dominance_swaps;
        };
        bool five = false;
        std::optional<std::size_t> six;
        for (std::size_t right = 1; right < prefix.size(); ++right) {
            const int left_job = prefix[right - 1];
            if (left_job <= prefix[right]) continue;
            if (right + 1 == prefix.size() && magazines[right - 1] == magazines[right]) {
                five = true;
                check_swap(right);
            }
            const Mask need = required[left_job];
            if ((need & magazines[right]) != need) continue;
            Mask used_later = 0;
            for (std::size_t p = right; p < prefix.size(); ++p) used_later |= required[prefix[p]];
            if ((need & used_later) == need) {
                six = right;
                check_swap(right);
            }
        }
        require(actual.dominance5 == five && actual.dominance6_right == six,
                "dominance condition mismatch");
        completion_optima.emplace(key(prefix), optimum);
    }

    // Direct next-use scans check the exact tie behavior of the optimized
    // implementation independently of the DP's objective and bound checks.
    void check_canonical(const pe::PrefixEvaluation& actual, const Sequence& prefix) const {
        if (prefix.empty()) return;
        const auto priority = [&](int t, std::size_t from) {
            while (from < prefix.size() && !(required[prefix[from]] & (Mask{1} << t))) ++from;
            return std::make_pair(from, t);
        };
        Sequence tools(in.m);
        std::iota(tools.begin(), tools.end(), 0);
        std::sort(tools.begin(), tools.end(), [&](int a, int b) { return priority(a, 0) < priority(b, 0); });
        Sequence loaded(tools.begin(), tools.begin() + in.c);
        for (std::size_t p = 0; p < prefix.size(); ++p) {
            const Mask needs = required[prefix[p]];
            for (int t = 0; t < in.m; ++t) {
                if (!(needs & (Mask{1} << t)) || std::find(loaded.begin(), loaded.end(), t) != loaded.end())
                    continue;
                auto victim = loaded.end();
                for (auto tool = loaded.begin(); tool != loaded.end(); ++tool)
                    if (!(needs & (Mask{1} << *tool)) &&
                        (victim == loaded.end() || priority(*victim, p + 1) < priority(*tool, p + 1)))
                        victim = tool;
                require(victim != loaded.end(), "reference KTNS found no victim");
                *victim = t;
            }
            std::sort(loaded.begin(), loaded.end());
            require(loaded == actual.magazines[p], "canonical KTNS magazine differs");
        }
    }

    // Enumerate every ordering once, sharing DP work only across identical prefixes.
    // Every return value is the best completion of that exact ordered prefix.
    int enumerate(const pe::Solver* solver, Sequence& prefix, Mask used, Mask jobs,
                  const Sequence& costs) {
        const int previous = prefix.empty() ? -1 : prefix.back();
        const int prefix_cost = minimum(costs);
        int best = jobs ? infinity : prefix_cost;
        Mask remaining = 0;
        for (int j = 0; j < in.n; ++j) {
            const Mask bit = Mask{1} << j;
            if (!(jobs & bit)) continue;
            remaining |= required[j];
            prefix.push_back(j);
            best = std::min(best, enumerate(solver, prefix, used | required[j], jobs ^ bit,
                                            advance(previous, j, costs)));
            prefix.pop_back();
        }
        if (solver) {
            const auto actual = solver->evaluate_prefix(prefix);
            const auto magazines = check_prefix(actual, prefix, used, remaining, prefix_cost);
            check_dominance(actual, prefix, magazines, best);
            if (in.n <= 6 || prefix_checks % 64 == 0) check_canonical(actual, prefix);
            require(actual.l4 <= best, "L4 exceeds the best prefix completion");
            ++prefix_checks;
        }
        return best;
    }

    int enumerate(const pe::Solver* solver = nullptr) {
        Sequence prefix;
        return enumerate(solver, prefix, 0, (Mask{1} << in.n) - 1, {});
    }

    void check_paper(paper_ssp::Engine& engine, const pe::Solver& solver, int optimum) {
        using namespace paper_ssp;
        Sequence order(in.n);
        std::iota(order.begin(), order.end(), 0);
        std::vector<Sequence> samples{{}, engine.model.seed(), {order.back()}};
        std::vector<int> constrained(samples.size(), infinity);
        do {
            const int objective = cost(order);
            for (std::size_t k = 0; k < samples.size(); ++k)
                if (is_subsequence(samples[k], order)) constrained[k] = std::min(constrained[k], objective);
        } while (std::next_permutation(order.begin(), order.end()));
        for (std::size_t k = 0; k < samples.size(); ++k) {
            const auto& prefix = samples[k];
            for (int bound : engine.bounds(prefix))
                require(bound <= constrained[k], "PI bound exceeds constrained oracle optimum");
            const auto full = engine.model.ktns(prefix, MagazineUniverse::AllDeclaredTools);
            const auto reduced = engine.model.ktns(prefix);
            const auto optimized = solver.evaluate_prefix(prefix);
            require(full.first == cost(prefix) && reduced.first == full.first,
                    "paper KTNS disagrees with magazine DP");
            for (std::size_t j = 0; j < full.second.size(); ++j)
                require(Sequence(full.second[j].begin(), full.second[j].end()) == optimized.magazines[j],
                        "full-universe paper and optimized PE magazine states differ");
            const int upper = cost(order);
            if (in.n - int(prefix.size()) >= 2 && std::max(optimized.l4, solver.evaluate_prefix({}).l4) < upper &&
                !optimized.dominance5 && !optimized.dominance6_right) {
                pe::CandidateFeatures features;
                const auto restored = solver.restore(prefix, {order, upper}, order, {}, &features);
                const auto routed = ssp_router::pe_order_features(
                    engine.model, prefix, restored.remaining(), optimized.l4, upper);
                require(pe::students::matrix(features) == routed, "PE teacher and router student features differ");
                ++feature_checks;
            }
        }
        for (int policy = 0; policy < 3; ++policy) {
            Engine trial(in);
            trial.best = order;
            trial.U = cost(order);
            trial.max_bounds_cache = policy == 1 ? 0 : trial.max_bounds_cache;
            if (policy == 1) trial.student_job = [](const Model& model, const P& prefix) {
                return model.rest(prefix).back();
            };
            if (policy == 2) trial.student_job = [](const Model& model, const P& prefix) {
                const auto candidates = model.rest(prefix);
                return candidates[(prefix.size() * 73 + prefix.back()) % candidates.size()];
            };
            const auto root = trial.model.seed();
            if (trial.bounds(root).back() < trial.U) trial.dfs(root, "paper_pi");
            check_witness({trial.best, trial.U}, optimum);
            if (policy == 1) require(trial.bounds_cache.empty(), "disabled cache grew");
        }
        engine.best = order;
        engine.U = cost(order);
        if (engine.l4({}) < engine.U) engine.dfs({}, "paper_pe");
        check_witness({engine.best, engine.U}, optimum);
    }

    static constexpr int infinity = 100000;
    const Instance& in;
    std::vector<Mask> required;
    std::vector<std::vector<Mask>> feasible;
    std::uint64_t prefix_checks = 0;
    std::uint64_t dominance_swaps = 0;
    std::uint64_t feature_checks = 0;
    std::unordered_map<std::uint64_t, int> completion_optima;
};

int pi_objective(const Instance& in, double& wall, std::uint64_t& nodes) {
    const auto start = Clock::now();
    paper_ssp::Engine pi(in);
    pi.seconds = 3;
    pi.best.resize(in.n);
    std::iota(pi.best.begin(), pi.best.end(), 0);
    pi.U = pi.model.iga(pi.best);
    const auto root = pi.model.seed();
    if (pi.bounds(root)[3] < pi.U) pi.dfs(root, "paper_pi");
    wall = elapsed(start);
    nodes = pi.nodes;
    return pi.U;
}

void row(const std::string& name, const Instance& in, const pe::Result& pe,
         int optimum, std::uint64_t prefix_checks, double oracle_s,
         int pi, double pi_s, std::uint64_t pi_nodes, std::uint64_t dominance_swaps = 0,
         std::uint64_t feature_checks = 0) {
    const auto& p = pe.profile;
    std::cout << name << ',' << in.n << ',' << in.m << ',' << in.c << ',';
    if (optimum >= 0) std::cout << optimum;
    std::cout << ',' << pe.best.objective << ',' << pi << ',' << prefix_checks
              << ',' << pe.search_nodes << ',' << pi_nodes << ',' << pe.bound_prunes
              << ',' << pe.dominance5_prunes << ',' << pe.dominance6_prunes << ',';
    if (optimum >= 0) std::cout << oracle_s;
    std::cout << ',' << pe.elapsed_wall_s << ',' << pi_s << ',' << p.ktns_s
              << ',' << p.bound_s << ',' << p.dominance_s << ',' << p.state_s
              << ',' << p.snapshot_s << ',' << p.snapshots << ',' << dominance_swaps << ',' << feature_checks << '\n';
}

void parity(const std::string& name, const Instance& in) {
    pe::Solver solver(in);
    Oracle oracle(in);
    const auto start = Clock::now();
    const int optimum = oracle.enumerate();
    const double oracle_s = elapsed(start);
    require(oracle.enumerate(&solver) == optimum, "prefix-enumeration optimum changed");
    double pi_s;
    std::uint64_t pi_nodes;
    const int pi = pi_objective(in, pi_s, pi_nodes);
    require(pi == optimum, "PI disagrees with independent oracle");
    Sequence input(in.n);
    std::iota(input.begin(), input.end(), 0);
    const ssp_router::Incumbent seed{input, oracle.cost(input)};
    for (const auto algorithm : {ssp_router::Algorithm::PI, ssp_router::Algorithm::PE}) {
        const auto trial = ssp_router::search(in, algorithm, seed, Clock::now(), 3., 3., 100000);
        require(trial.status == "TREE_COMPLETE" && trial.certified_lower == optimum,
                "router exact arm lacks oracle-backed proof");
        oracle.check_witness({trial.incumbent.order, trial.incumbent.upper}, optimum);
    }
    paper_ssp::Engine combination(in);
    combination.best = input;
    combination.U = seed.upper;
    const auto combined = paper_ssp::cbb(combination, {});
    require(combined.at("status").s() == "COMPLETE" && combined.at("valid_global_lb").i() == optimum,
            "paper C-B&B lacks oracle-backed proof");
    oracle.check_witness({combination.best, combination.U}, optimum);
    if (in.n <= 6) {
        paper_ssp::Engine engine(in);
        oracle.check_paper(engine, solver, optimum);
    }
    for (int toggles = 0; toggles < 4; ++toggles) {
        pe::Options options;
        options.dominance = {bool(toggles & 1), bool(toggles & 2)};
        options.profile = toggles == 3;
        const auto result = solver.solve(options);
        require(result.optimality_proven && result.status == pe::Status::Proven, "missing PE proof");
        oracle.check_witness(result.best, optimum);
        require(result.search_nodes == result.leaves + result.branched_nodes + result.bound_prunes
                                     + result.dominance5_prunes + result.dominance6_prunes,
                "inconsistent node accounting");
        if (!options.dominance.proposition5) require(!result.dominance5_prunes, "Prop. 5 disabled");
        if (!options.dominance.proposition6) require(!result.dominance6_prunes, "Prop. 6 disabled");
        if (toggles == 3)
            row(name, in, result, optimum, oracle.prefix_checks, oracle_s, pi, pi_s, pi_nodes,
                oracle.dominance_swaps, oracle.feature_checks);
    }
    Sequence reverse(in.n);
    std::iota(reverse.rbegin(), reverse.rend(), 0);
    pe::Options reversed;
    reversed.child_order = [](const pe::Snapshot& state) {
        return Sequence(state.remaining().rbegin(), state.remaining().rend());
    };
    const auto reordered = solver.solve(reversed, pe::Incumbent{reverse, oracle.cost(reverse)});
    require(reordered.optimality_proven, "reordered PE did not prove optimality");
    oracle.check_witness(reordered.best, optimum);
    if (in.n <= 5) {
        // Every full reference order also serves as a validated warm start. This
        // exercises dominance with its lexicographic dominator visited later.
        Sequence order(in.n);
        std::iota(order.begin(), order.end(), 0);
        do {
            oracle.check_witness(solver.solve({}, pe::Incumbent{order, oracle.cost(order)}).best, optimum);
        } while (std::next_permutation(order.begin(), order.end()));
    }
}

void propositions() {
    const pe::Solver simple(make_instance(3, 2, {{1}, {0}, {2}}));
    require(simple.evaluate_prefix({}).l4 == 1, "root bound");
    require(simple.evaluate_prefix({1}).l4 == 1, "singleton bound");
    const auto swap = simple.evaluate_prefix({1, 0});
    require(swap.dominance5 && !swap.dominance6_right && swap.l4 == 1, "Prop. 5 positive / Prop. 6 suffix negative");
    require(!simple.evaluate_prefix({0, 1}).dominance5, "Prop. 5 ID negative");
    require(!pe::Solver(make_instance(3, 1, {{1}, {0}, {2}})).evaluate_prefix({1, 0}).dominance5,
            "Prop. 5 magazine negative");
    require(pe::Solver(make_instance(5, 5, {{1}, {0}})).evaluate_prefix({1, 0}).l4 == -3,
            "signed raw L4 at a full prefix");
    require(pe::Solver(make_instance(4, 2, {{0, 1}, {2}, {1, 3}})).evaluate_prefix({0, 1}).l4 == 2,
            "L4 charges an inactive prefix tool");

    const auto in = make_instance(6, 3, {{1, 2}, {0, 3}, {0}, {3, 4, 5}});
    const auto interior = pe::Solver(in).evaluate_prefix({3, 2, 0, 1});
    require(interior.dominance6_right == 2 && !interior.dominance5, "Prop. 6 interior");
    require(interior.magazines[1] != interior.magazines[2], "Prop. 6 differing magazines");
    require(!pe::Solver(make_instance(4, 2, {{1, 2}, {0, 3}, {0}}))
                .evaluate_prefix({2, 0, 1}).dominance6_right, "Prop. 6 magazine negative");
    require(!pe::Solver(make_instance(3, 2, {{0}, {0}, {1}}))
                .evaluate_prefix({0, 1, 2}).dominance6_right, "Prop. 6 ID negative");

    const pe::Solver tie(make_instance(5, 3, {{4}, {2}, {3}, {1}}));
    require(tie.evaluate_prefix({0}).magazines == std::vector<Sequence>({{0, 1, 4}}), "initial tie");
    require(tie.evaluate_prefix({0, 1, 2, 3}).magazines.back() == Sequence({1, 2, 3}),
            "eviction tie");
    require(tie.evaluate_prefix({0}).magazines.front() !=
            tie.evaluate_prefix({0, 1, 2}).magazines.front(), "prefix schedule unexpectedly reused");
}

void controls() {
    const auto in = make_instance(2, 1, {{0}, {1}, {0}, {1}});
    const pe::Solver solver(in);
    const Oracle oracle(in);
    const pe::Incumbent strong{{0, 2, 1, 3}, 1}, weak{{3, 2, 1, 0}, 3};
    pe::Options options;
    Sequence root_children;
    std::optional<pe::Snapshot> root, inner;
    pe::Objective latest_upper = weak.objective;
    options.on_visit = [&](const Sequence& prefix) {
        if (prefix.size() == 1) root_children.push_back(prefix.front());
    };
    options.on_snapshot = [&](const pe::Snapshot& state) {
        require(state.reference_order() == weak.sequence, "reference changed after UB update");
        require(state.lower_bound() < state.incumbent().objective, "captured bound-pruned state");
        require(state.instance().requirements == in.requirements, "snapshot model mismatch");
        require(state.prefix_objective() == oracle.cost(state.prefix()), "snapshot feature mismatch");
        require(state.incumbent().objective <= latest_upper, "snapshot incumbent regressed");
        latest_upper = state.incumbent().objective;
        if (state.prefix().empty()) {
            require(root_children.empty(), "snapshot captured after branching");
            root = state;
        } else if (!inner && state.remaining().size() == 2) {
            inner = state;
        }
    };
    const auto baseline = solver.solve(options, weak);
    require(baseline.optimality_proven && baseline.incumbent_updates > 0, "weak warm start not improved");
    oracle.check_witness(baseline.best, 1);
    require(root_children == weak.sequence, "baseline child/reference order");
    require(root && inner && root->remaining() == weak.sequence && root->visit_index() == 1,
            "missing prebranch snapshots");
    const auto uncaptured = solver.solve({}, weak);
    require(uncaptured.best.sequence == baseline.best.sequence && uncaptured.search_nodes == baseline.search_nodes,
            "capture changed the baseline");
    const auto tight = solver.solve({}, strong);
    require(tight.optimality_proven && tight.search_nodes == 1 && tight.bound_prunes == 1
            && tight.search_nodes < baseline.search_nodes, "strong incumbent should prune root");

    options.on_snapshot = {};
    options.child_order = [](const pe::Snapshot& state) { return state.remaining(); };
    root_children.clear();
    const auto identity = solver.solve(options, weak);
    require(identity.optimality_proven && identity.search_nodes == baseline.search_nodes
            && identity.best.sequence == baseline.best.sequence && root_children == weak.sequence,
            "identity override changed decisions");
    options.child_order = [](const pe::Snapshot& state) {
        auto order = state.remaining();
        if (state.prefix().empty()) std::reverse(order.begin(), order.end());
        return order;
    };
    root_children.clear();
    const auto reversed = solver.solve(options, weak);
    require(root_children == Sequence({0, 1, 2, 3}), "override dropped or misordered root branches");
    oracle.check_witness(reversed.best, 1);
    const auto replay = solver.resume(*root, root_children);
    require(replay.status == pe::Status::SubtreeComplete && !replay.optimality_proven
            && replay.search_nodes == reversed.search_nodes && replay.best.sequence == reversed.best.sequence,
            "root continuation differs from normal replay");
    pe::Limits replay_budget;
    replay_budget.nodes = replay.search_nodes;
    require(solver.resume(*root, root_children, replay_budget).status == pe::Status::SubtreeComplete,
            "completed replay should fit an exact node budget");
    --replay_budget.nodes;
    const auto partial = solver.resume(*root, root_children, replay_budget);
    require(partial.status == pe::Status::NodeLimit && !partial.optimality_proven
            && partial.search_nodes == replay_budget.nodes, "replay exceeded its node budget");
    auto reverse_inner = inner->remaining();
    std::reverse(reverse_inner.begin(), reverse_inner.end());
    for (const auto& order : {inner->remaining(), reverse_inner}) {
        std::uint64_t visits = 0;
        pe::Options direct;
        const auto matches = [&](const Sequence& prefix) {
            return prefix.size() >= inner->prefix().size() &&
                   std::equal(inner->prefix().begin(), inner->prefix().end(), prefix.begin());
        };
        direct.on_visit = [&](const Sequence& prefix) { if (matches(prefix)) ++visits; };
        direct.child_order = [&](const pe::Snapshot& state) {
            return state.prefix() == inner->prefix() ? order : state.remaining();
        };
        require(solver.solve(direct, weak).optimality_proven, "direct subtree control failed");
        const auto continued = pe::Solver(in).resume(*inner, order);
        require(continued.status == pe::Status::SubtreeComplete && continued.search_nodes == visits,
                "interior replay does not match native visits");
    }
    require(solver.resume(*inner, {}).status == pe::Status::Error, "invalid replay order accepted");
    for (const auto* captured : {&*root, &*inner}) {
        pe::CandidateFeatures features;
        const auto parent = solver.restore(captured->prefix(), captured->incumbent(),
                                           captured->reference_order(), captured->dominance(), &features);
        require(features == solver.candidate_features(*captured),
                "prepared feature extraction differs from live snapshot features");
        require(parent.remaining() == captured->remaining() &&
                parent.lower_bound() == captured->lower_bound(), "serialized snapshot restoration");
        std::vector<Sequence> baseline_trace, forced_trace, batch_trace, cold_trace;
        const auto ordinary = solver.continue_parent(parent, {}, [&](const auto& p) { baseline_trace.push_back(p); });
        const auto forced = solver.resume(parent, parent.remaining(), {}, false,
                                          [&](const auto& p) { forced_trace.push_back(p); });
        require(ordinary.search_nodes == forced.search_nodes && ordinary.best.sequence == forced.best.sequence &&
                ordinary.best.objective == forced.best.objective && baseline_trace == forced_trace,
                "baseline force changed the parent continuation");
        const auto batch = solver.depth1(parent, {}, 5., {}, true, [&](const auto& p) { batch_trace.push_back(p); });
        const auto cold = solver.depth1(parent, {}, 5., {}, false, [&](const auto& p) { cold_trace.push_back(p); });
        require(batch_trace == cold_trace && batch.trials.size() == parent.remaining().size(),
                "prepared replay reordered or dropped a descendant");
        std::size_t cursor = 0;
        for (const auto& trial : batch.trials) {
            require(batch_trace.at(cursor) == parent.prefix(), "replay did not count the captured parent");
            Sequence expected_children{trial.job};
            for (int job : parent.remaining())
                if (job != trial.job) expected_children.push_back(job);
            Sequence actual_children;
            const auto end = cursor + trial.result.search_nodes;
            for (++cursor; cursor < end; ++cursor) {
                const auto& visit = batch_trace.at(cursor);
                if (visit.size() == parent.prefix().size() + 1) actual_children.push_back(visit.back());
            }
            require(actual_children == expected_children, "override did not visit first child once, then frozen siblings");
        }
        require(cursor == batch_trace.size(), "node counts do not partition the complete replay trace");
        auto reversed_trials = parent.remaining();
        std::reverse(reversed_trials.begin(), reversed_trials.end());
        const auto reverse_batch = solver.depth1(parent, {}, 5., reversed_trials);
        require(reverse_batch.trials.size() == batch.trials.size(), "reverse candidate vector incomplete");
        auto order = parent.remaining();
        std::sort(order.begin(), order.end());
        auto expected = parent.incumbent().objective;
        do {
            auto sequence = parent.prefix();
            sequence.insert(sequence.end(), order.begin(), order.end());
            expected = std::min<pe::Objective>(expected, oracle.cost(sequence));
        } while (std::next_permutation(order.begin(), order.end()));
        for (std::size_t i = 0; i < batch.trials.size(); ++i) {
            const auto& current = batch.trials[i];
            const auto& other = reverse_batch.trials[batch.trials.size() - i - 1];
            require(current.result.status == pe::Status::SubtreeComplete && current.job == other.job &&
                    current.result.search_nodes == other.result.search_nodes &&
                    current.result.search_nodes == cold.trials[i].result.search_nodes &&
                    current.result.best.sequence == other.result.best.sequence,
                    "trial order leaked incumbent or workspace state");
            oracle.check_witness(current.result.best, static_cast<int>(ordinary.best.objective));
        }
        // Published dominance can redirect an interior completion to an
        // ancestor sibling. Check the unrestricted local optimum separately.
        const auto unrestricted = solver.restore(parent.prefix(), parent.incumbent(),
                                                  parent.reference_order(), {false, false});
        const auto exact = solver.depth1(unrestricted, {}, 5.);
        for (const auto& trial : exact.trials) {
            require(trial.result.status == pe::Status::SubtreeComplete, "unrestricted oracle replay interrupted");
            oracle.check_witness(trial.result.best, static_cast<int>(expected));
        }
        if (parent.prefix().empty())
            oracle.check_witness(ordinary.best, static_cast<int>(expected));
        require(batch.trials.front().result.search_nodes == ordinary.search_nodes,
                "optimized baseline count differs");
        pe::Limits zero;
        zero.seconds = 0.;
        const auto timed = solver.depth1(parent, zero, 5.);
        require(timed.trials.size() == 1 && timed.trials.front().vector_limited &&
                timed.trials.front().result.status == pe::Status::TimeLimit, "vector cap did not censor");
        const auto candidate_timed = solver.depth1(parent, {}, 0.);
        require(candidate_timed.trials.size() == 1 && !candidate_timed.trials.front().vector_limited &&
                candidate_timed.trials.front().result.status == pe::Status::TimeLimit, "candidate cap did not censor");
        pe::Limits cancelled;
        cancelled.stop_requested = [] { return true; };
        require(solver.depth1(parent, cancelled, 5.).trials.front().result.status == pe::Status::Cancelled,
                "cancelled trial marked complete");
    }
    rejects([&] { solver.restore({}, strong, weak.sequence, {}); });
    rejects([&] { solver.restore({0, 1, 2}, weak, weak.sequence, {}); });
    const pe::Solver all_fit(make_instance(4, 4, {{}, {}, {}}));
    rejects([&] { all_fit.restore({0}, {{0, 1, 2}, 0}, {0, 1, 2}, {}); });
    std::vector<Sequence> isolated;
    pe::Options isolated_options;
    isolated_options.on_visit = [&](const auto& p) { isolated.push_back(p); };
    isolated_options.on_snapshot = [&](const auto& p) {
        if (p.remaining().size() >= 2) solver.depth1(p, {}, 5.);
    };
    const auto isolated_run = solver.solve(isolated_options, weak);
    std::vector<Sequence> unmodified;
    isolated_options.on_snapshot = {};
    isolated_options.on_visit = [&](const auto& p) { unmodified.push_back(p); };
    solver.solve(isolated_options, weak);
    require(isolated == unmodified && isolated_run.best.sequence == baseline.best.sequence,
            "label computation perturbed the live trajectory");
    require(pe::Solver(make_instance(2, 1, {{1}, {0}, {0}, {1}}))
                .resume(*root, root_children).status == pe::Status::Error, "wrong instance accepted");
    options.child_order = [](const pe::Snapshot& state) { return Sequence(state.remaining().size(), 0); };
    require(solver.solve(options).status == pe::Status::Error, "duplicate callback child accepted");
    pe::Options filtered;
    filtered.capture_if = [](const Sequence& prefix) { return prefix.empty(); };
    filtered.on_snapshot = [](const pe::Snapshot& state) {
        require(state.prefix().empty(), "capture predicate allowed an unwanted branch snapshot");
    };
    const auto filtered_result = solver.solve(filtered, weak);
    require(filtered_result.optimality_proven && filtered_result.profile.snapshots == 1
            && filtered_result.search_nodes == baseline.search_nodes, "capture filter changed decisions");
    for (const pe::Incumbent& bad : {pe::Incumbent{{0, 2, 1, 3}, 0}, {{0, 0, 1, 3}, 1},
                                   {{0, 1, 2, 4}, 1}, {{0, 1, 2}, 1}}) {
        const auto result = solver.solve({}, bad);
        require(result.status == pe::Status::Error && !result.optimality_proven, "invalid incumbent accepted");
    }
    rejects([&] { solver.evaluate_prefix({0, 0}); });

    pe::Options limited;
    limited.limits.seconds = 0;
    auto stopped = solver.solve(limited, weak);
    require(stopped.status == pe::Status::TimeLimit && !stopped.optimality_proven
            && stopped.elapsed_wall_s < 1 && stopped.search_nodes == 0, "zero timeout");
    oracle.check_witness(stopped.best, weak.objective);
    limited.limits.seconds = 1;
    limited.limits.nodes = 2;
    stopped = solver.solve(limited, weak);
    require(stopped.status == pe::Status::NodeLimit && stopped.search_nodes == 2, "node budget");
    limited.limits.nodes = 1000;
    bool cancelled = false;
    limited.limits.stop_requested = [&] { return cancelled; };
    limited.on_visit = [&](const Sequence& prefix) { if (prefix.size() == 1) cancelled = true; };
    stopped = solver.solve(limited, weak);
    require(stopped.status == pe::Status::Cancelled && stopped.search_nodes == 2
            && !stopped.optimality_proven && stopped.elapsed_wall_s < 1, "external cancellation");
    oracle.check_witness(stopped.best, weak.objective);
    require(solver.solve({}, weak).search_nodes == baseline.search_nodes, "cancelled run corrupted solver");
}

void wide() {
    auto in = make_instance(131, 4, {{1, 64, 127}, {0, 65, 130}, {1, 130}, {64, 65}});
    const Sequence order{1, 3, 2, 0};
    const pe::Solver solver(in);
    const auto result = solver.evaluate_prefix(order);
    require(result.objective == ktns_cost(in, order), "multiword tools KTNS");
    require(result.magazines[0] == Sequence({0, 64, 65, 130}), "multiword initial magazine");
    require(solver.solve().optimality_proven, "multiword tools solver");
    std::vector<Sequence> jobs(70, {64});
    jobs[1] = {65};
    const pe::Solver many(make_instance(66, 1, jobs));
    pe::Options options;
    const Sequence input_order = [] { Sequence ids(70); std::iota(ids.begin(), ids.end(), 0); return ids; }();
    auto order_seen = Sequence{};
    options.on_visit = [&](const Sequence& prefix) {
        if (prefix.size() == 1) order_seen.push_back(prefix[0]);
    };
    options.limits.nodes = 5000;
    options.child_order = [](const pe::Snapshot& state) {
        auto order = state.remaining();
        const auto special = std::find(order.begin(), order.end(), 1);
        if (!state.prefix().empty() && state.prefix().front() == 0 && special != order.end())
            std::rotate(special, special + 1, order.end());
        return order;
    };
    const auto proof = many.solve(options);
    require(proof.optimality_proven && proof.best.objective == 1 && order_seen == input_order,
            "multiword reference enumeration");

    // Use the highest position bit for a real tool miss. Compare the same
    // prefix against the general schedule on a 65-job instance as well.
    std::vector<Sequence> boundary_jobs(65);
    for (int j = 0; j < 63; ++j)
        boundary_jobs[j] = {j % 6, (j + 2) % 6, (j + 4) % 6};
    boundary_jobs[63] = {1, 6};
    boundary_jobs[64] = {0, 2};
    Sequence boundary_order(boundary_jobs.size());
    std::iota(boundary_order.begin(), boundary_order.end(), 0);
    const auto general = make_instance(7, 3, boundary_jobs);
    const pe::Solver general_solver(general);
    for (int n : {63, 64}) {
        const auto short_instance = make_instance(7, 3, {boundary_jobs.begin(), boundary_jobs.begin() + n});
        const Sequence prefix(boundary_order.begin(), boundary_order.begin() + n);
        const auto parallel = pe::Solver(short_instance).evaluate_prefix(prefix);
        const auto sparse = general_solver.evaluate_prefix(prefix);
        require(parallel.objective == ktns_cost(general, prefix) &&
                parallel.objective == sparse.objective && parallel.magazines == sparse.magazines,
                "64-job boundary schedule mismatch");
        Oracle(short_instance).check_canonical(parallel, prefix);
    }
    const auto full = general_solver.evaluate_prefix(boundary_order);
    require(full.objective == ktns_cost(general, boundary_order), "65-job schedule objective");
    Oracle(general).check_canonical(full, boundary_order);
}

void catalog(const std::string& name, const std::string& relative_path, bool sample_snapshots = false) {
    const auto in = load_instance(std::string(PE_CATALOG_ROOT) + "/" + relative_path);
    pe::Solver solver(in);
    pe::Options options;
    options.profile = true;
    options.limits.seconds = 3;
    double pi_s;
    std::uint64_t nodes;
    const int pi = pi_objective(in, pi_s, nodes);
    const auto result = solver.solve(options);
    require(result.optimality_proven && result.best.objective == pi
            && ktns_cost(in, result.best.sequence) == pi, "catalog PE/PI disagreement");
    row(name, in, result, -1, 0, 0, pi, pi_s, nodes);
    if (sample_snapshots) {
        options.on_snapshot = [](const pe::Snapshot&) {};
        const auto sampled = solver.solve(options);
        require(sampled.optimality_proven && sampled.search_nodes == result.search_nodes
                && sampled.best.sequence == result.best.sequence
                && sampled.profile.snapshots == result.branched_nodes, "profiled capture changed search");
        row(name + "_capture_all", in, sampled, -1, 0, 0, pi, pi_s, nodes);
        options.limits.seconds = 0.0002;
        const auto timeout = solver.solve(options);
        require(timeout.status == pe::Status::TimeLimit && !timeout.optimality_proven &&
                timeout.elapsed_wall_s < 1 &&
                ktns_cost(in, timeout.best.sequence) == timeout.best.objective, "active wall timeout");
    }
}
}

int main() {
    try {
        std::cout << std::setprecision(10)
                  << "case,n,m,c,oracle_objective,pe_objective,pi_objective,prefix_checks,"
                     "pe_nodes,pi_nodes,pe_bound_prunes,pe_dominance5_prunes,pe_dominance6_prunes,"
                     "oracle_s,pe_profiled_s,pi_s,ktns_s,bound_s,dominance_s,state_s,snapshot_s,snapshots,"
                     "dominance_swaps_checked,feature_checks\n";
        propositions();
        controls();
        wide();
        parity("empty_jobs", make_instance(4, 4, {{}, {}, {}}));
        parity("singleton", make_instance(3, 2, {{2}}));
        parity("ties", make_instance(5, 3, {{0}, {1}, {2}, {3}, {4}}));
        parity("disjoint", make_instance(8, 2, {{0, 1}, {2, 3}, {4, 5}, {6, 7}}));
        parity("identical", make_instance(5, 3, {{1, 2}, {1, 2}, {1, 2}, {1, 2}, {1, 2}}));
        parity("near_full", make_instance(6, 5, {{0, 1, 2, 3, 4}, {1, 2, 3, 4, 5},
                                                {0, 2, 3, 4, 5}, {0, 1, 3, 4, 5}, {0, 1, 2, 4, 5}}));
        parity("symmetric_groups", make_instance(6, 3, {{0, 1}, {2, 3}, {4, 5}, {2, 3}, {0, 1}, {4, 5}}));
        std::mt19937 rng(473976U);
        for (int i = 0; i < 350; ++i) {
            const int n = i == 24 ? 8 : 2 + i % 5, m = 3 + i % 5, c = 1 + ((i / 5) % m);
            std::vector<Sequence> jobs(n);
            for (auto& job : jobs) {
                Sequence tools(m);
                std::iota(tools.begin(), tools.end(), 0);
                // Use engine outputs directly for a reproducible permutation across STL implementations.
                for (int t = m - 1; t > 0; --t) std::swap(tools[t], tools[rng() % (t + 1)]);
                job.assign(tools.begin(), tools.begin() + (rng() % (c + 1)));
            }
            parity("seeded_" + std::to_string(i), make_instance(m, c, jobs));
        }
        catalog("Catanzaro_datA1", "Catanzaro/Tabela1/datA1.ssp");
        catalog("Crama_s1n001", "Crama/Tabela1/s1n001.ssp");
        parity("overlap_8", make_instance(7, 4, {{0, 1, 2}, {0, 4, 6}, {1, 3, 5, 6}, {0, 1, 4, 5},
                                                 {2, 3, 4}, {1, 2, 3, 5}, {2, 4, 5, 6}, {3, 4, 6}}));
        catalog("Yanasse_L2_1", "Yanasse/Tabela3/L2-1.ssp", true);
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
