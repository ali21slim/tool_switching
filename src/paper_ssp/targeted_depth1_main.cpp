#include "online_depth1.hpp"
#include "targeted_rollout.hpp"
#include <cmath>
#include <iostream>
#include <optional>
#ifndef _WIN32
#include <sys/resource.h>
#endif
#ifdef __linux__
#include <csignal>
#include <sys/prctl.h>
#include <unistd.h>
#endif

namespace {
using namespace paper_ssp;
using Existing = online_depth1::Context;
using diagnostic_json::ints;

void emit(const J& event) {
    std::cout << event.dump() << '\n' << std::flush;
    if (!std::cout) throw std::runtime_error("targeted worker output failed");
}

P checked_jobs(const J& value, int n, bool complete = false) {
    P order = ints(value);
    S distinct(order.begin(), order.end());
    if (distinct.size() != order.size() || (complete && order.size() != static_cast<std::size_t>(n))
        || (!distinct.empty() && (*distinct.begin() < 0 || *distinct.rbegin() >= n))) {
        throw std::invalid_argument("invalid original job IDs");
    }
    return order;
}

void restore_incumbent(Engine& engine, const J& state) {
    engine.best = checked_jobs(state.at("incumbent_solution"), engine.model.in.n, true);
    engine.U = state.at("U").i();
    if (engine.model.iga(engine.best) != engine.U) {
        throw std::invalid_argument("incumbent objective does not match witness");
    }
}

J snapshot(const Engine& engine, const P& prefix, const P& rest, const P& bounds) {
    return J::object({
        {"prefix", ints(prefix)}, {"remaining", ints(rest)}, {"remaining_n", static_cast<int>(rest.size())},
        {"U", engine.U}, {"incumbent_solution", ints(engine.best)}, {"state_visit_id", engine.nodes},
        {"depth", static_cast<int>(prefix.size()) - 2}, {"bounds", ints(bounds)},
        {"PI_job", engine.model.job(prefix)}, {"trajectory_policy", "published_PI"}
    });
}

J discover(Engine& engine, const J& request, int minimum, int maximum, bool optimized) {
    // A LIFO frontier with reverse pushes visits exactly ascending insertion
    // positions. Checkpoint only between nodes, including incumbent improvements.
    std::vector<P> frontier{engine.model.seed()};
    const int initial = engine.U;
    const auto& prior = request.at("checkpoint");
    if (prior.type != J::Null) {
        restore_incumbent(engine, prior);
        engine.nodes = prior.at("state_visit_id").u();
        frontier.clear();
        for (const auto& prefix : prior.at("frontier").a) {
            frontier.push_back(checked_jobs(prefix, engine.model.in.n));
        }
    }
    J states = J::array();
    const auto available = request.at("batch_size").u();
    const auto node_limit = request.o.count("node_limit") ? request.at("node_limit").u()
                                                         : std::numeric_limits<U64>::max();
    const auto start_nodes = engine.nodes;
    std::string reason = "BATCH_LIMIT";
    std::optional<targeted_depth1::Rollout> rollout;
    while (!frontier.empty() && states.a.size() < available) {
        try {
            if (engine.nodes - start_nodes >= node_limit) {
                reason = "NODE_LIMIT";
                break;
            }
            Existing::safety(engine);
            if (optimized && !rollout) rollout.emplace(engine);
            const P& prefix = frontier.back();
            const int remaining = engine.model.in.n - static_cast<int>(prefix.size());
            const bool in_window = remaining >= minimum && remaining <= maximum;
            P bounds;
            bool pruned = false;
            if (remaining) {
                // Candidate-window snapshots retain every diagnostic bound.
                if (!rollout || in_window) {
                    bounds = engine.bounds(prefix);
                    pruned = bounds.back() >= engine.U;
                } else {
                    pruned = rollout->pruned(prefix);
                }
            }
            engine.nodes = add(engine.nodes, 1);
            if (!remaining) {
                const int objective = rollout ? rollout->objective(prefix) : engine.model.iga(prefix);
                if (objective < engine.U) {
                    engine.U = objective;
                    engine.best = prefix;
                }
                frontier.pop_back();
                continue;
            }
            if (pruned) {
                frontier.pop_back();
                continue;
            }
            if (in_window) {
                states.a.push_back(snapshot(engine, prefix, engine.model.rest(prefix), bounds));
            }
            const int job = engine.model.job(prefix);
            P current = std::move(frontier.back());
            frontier.pop_back();
            for (int position = static_cast<int>(current.size()); position >= 0; --position) {
                frontier.push_back(Engine::insert(current, job, position));
            }
        } catch (const Limit& error) {
            reason = error.what();
            break;
        }
    }
    J pending = J::array();
    for (const auto& prefix : frontier) pending.a.push_back(ints(prefix));
    return J::object({
        {"status", "DISCOVERY"}, {"reason", frontier.empty() ? "SOURCE_EXHAUSTED" : reason},
        {"snapshots", states}, {"initial_incumbent", initial},
        {"checkpoint", J::object({{"frontier", pending}, {"U", engine.U},
                                  {"incumbent_solution", ints(engine.best)}, {"state_visit_id", engine.nodes}})}
    });
}

J evaluate(Engine& engine, const J& request, int minimum, int maximum, bool optimized) {
    const auto& state = request.at("snapshot");
    restore_incumbent(engine, state);
    const auto prefix = checked_jobs(state.at("prefix"), engine.model.in.n);
    const auto remaining = engine.model.rest(prefix);
    const int r = static_cast<int>(remaining.size());
    if (r < minimum || r > maximum || remaining != ints(state.at("remaining"))
        || r != state.at("remaining_n").i() || engine.model.job(prefix) != state.at("PI_job").i()) {
        throw std::invalid_argument("invalid or off-window snapshot");
    }
    const auto begun = depth1::Clock::now();
    std::vector<std::pair<int, U64>> exact;
    std::string reason;
    std::optional<targeted_depth1::Rollout> rollout;
    if (optimized) rollout.emplace(engine);
    for (const int job : remaining) {
        U64 counted = 0;
        U64 cost = 0;
        try {
            Existing::safety(engine);
            if (rollout) {
                try {
                    cost = rollout->count(prefix, job);
                } catch (...) {
                    counted = engine.nodes;
                    throw;
                }
            } else {
                Engine probe(engine.model.in);
                probe.start = engine.start;
                probe.seconds = engine.seconds;
                probe.maxmemo = engine.maxmemo;
                probe.U = engine.U;
                probe.best = engine.best;
                probe.nodes = 1; // The forced choice's root, as in online Depth-1.
                try {
                    for (int position = 0; position <= static_cast<int>(prefix.size()); ++position) {
                        Existing::continuation(probe, Engine::insert(prefix, job, position));
                    }
                    probe.check();
                } catch (...) {
                    counted = probe.nodes;
                    throw;
                }
                cost = probe.nodes;
            }
            exact.emplace_back(job, cost);
            emit(J::object({{"status", "CANDIDATE_COMPLETE"}, {"job", job}, {"Q1", cost},
                            {"probe_seconds", depth1::real(depth1::seconds(begun))}}));
        } catch (const Limit& error) {
            reason = error.what();
        } catch (const std::bad_alloc&) {
            reason = "MEMORY_LIMIT";
        } catch (const std::overflow_error&) {
            reason = "OVERFLOW";
        }
        if (!reason.empty()) {
            J result = J::object({{"status", "CENSORED"}, {"failure_reason", reason},
                                  {"probe_seconds", depth1::real(depth1::seconds(begun))}});
            // Counted nodes are a prefix of the deterministic, root-included
            // continuation with this candidate's own incumbent and siblings.
            if (counted) result["lower_bound"] = J::object({
                {"job", job}, {"nodes", counted}, {"certification", "counted_online_continuation_nodes"}
            });
            return result;
        }
    }
    auto result = depth1::decision_json(depth1::choose(exact, engine.model.job(prefix)));
    result["features"] = mlp::matrix_json(mlp::features(engine.model, prefix));
    result["feature_names"] = J::array();
    for (const auto& name : mlp::names) result["feature_names"].a.emplace_back(name);
    engine.check(); // A complete record must fit inside the whole-vector clock.
    result["status"] = "COMPLETE";
    if (optimized) result["evaluator"] = "optimized";
    result["probe_seconds"] = depth1::real(depth1::seconds(begun));
    return result;
}
} // namespace

int main() {
    try {
        const auto begun = paper_ssp::depth1::Clock::now();
#ifdef __linux__
        const auto parent = getppid();
        if (parent == 1 || prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent) return 4;
#endif
        std::string line;
        std::getline(std::cin, line);
        const auto request = diagnostic_json::parse(line);
#ifndef _WIN32
        const auto memory = static_cast<rlim_t>(request.at("memory_bytes").u());
        const rlimit limit{memory, memory};
        if (setrlimit(RLIMIT_AS, &limit)) throw std::runtime_error("cannot enforce worker memory limit");
#endif
        const auto mode = request.at("mode").s();
        if (mode == "capabilities") {
            J evaluators = J::array();
            evaluators.a.emplace_back("legacy");
            evaluators.a.emplace_back("optimized");
            emit(J::object({{"status", "CAPABILITIES"}, {"protocol", "targeted_depth1_v2"},
                            {"evaluators", evaluators}}));
            return 0;
        }
        const int low = request.at("min_remaining").i();
        const int high = request.at("max_remaining").i();
        if (low < 11 || low > high || high > 13) throw std::invalid_argument("invalid remaining-job window");
        Existing context(load_instance(request.at("instance").s()));
        auto& engine = context.actual;
        engine.start = begun;
        engine.seconds = std::stod(request.at("seconds").text);
        engine.maxmemo = request.at("memo_limit").u();
        if (!std::isfinite(engine.seconds) || engine.seconds <= 0) throw Limit("TIME_LIMIT");
        const auto evaluator = request.o.count("evaluator") ? request.at("evaluator").s() : "legacy";
        if (evaluator != "legacy" && evaluator != "optimized") {
            throw std::invalid_argument("unknown targeted evaluator");
        }
        if (mode == "discover") emit(discover(engine, request, low, high, evaluator == "optimized"));
        else if (mode == "evaluate") emit(evaluate(engine, request, low, high, evaluator == "optimized"));
        else throw std::invalid_argument("unknown targeted worker mode");
        return 0;
    } catch (const Limit& error) {
        emit(J::object({{"status", "CENSORED"}, {"failure_reason", error.what()}}));
    } catch (const std::bad_alloc&) {
        emit(J::object({{"status", "CENSORED"}, {"failure_reason", "MEMORY_LIMIT"}}));
    } catch (const std::exception& error) {
        emit(J::object({{"status", "ERROR"}, {"failure_reason", error.what()}}));
    }
    return 2;
}
