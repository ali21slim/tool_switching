#include "enriched_hgs.hpp"
#include "learned_order.hpp"
#include <iostream>
#ifndef _WIN32
#include <sys/resource.h>
#endif
#ifdef __linux__
#include <csignal>
#include <sys/prctl.h>
#include <unistd.h>
#endif

namespace {
using namespace ssp_router;

double cap(const J& request, const char* name) {
    return diagnostic_json::parse_seconds(request.at(name), false);
}

Instance instance(const J& encoded) {
    Instance result{encoded.at("n").i(), encoded.at("m").i(), encoded.at("c").i(), {}};
    const auto& matrix = encoded.at("requirements");
    if (matrix.type != J::Array) throw std::invalid_argument("Requirements matrix required");
    for (const auto& row : matrix.a) result.requirements.push_back(ints(row));
    result.validate();
    return result;
}

void emit(J value, const char* event) {
    value["event"] = event;
    std::cout << value.dump() << '\n' << std::flush;
}

hgs::Options hgs_options(const J& request) {
    const auto& config = request.at("hgs");
    const auto seed = config.at("seed").u();
    if (seed > std::numeric_limits<unsigned>::max()) throw std::invalid_argument("HGS seed exceeds uint32");
    hgs::Options options{config.at("population").i(), config.at("offspring_batch").i(), config.at("elite").i(),
                         config.at("closest").i(), config.at("no_improvement").i(), static_cast<unsigned>(seed)};
    options.validate();
    return options;
}

J hgs_diagnostics(const hgs::Result& result, const Incumbent& seed, const hgs::Options& config, int n) {
    const auto& profile = result.profile;
    return J::object({
        {"status", result.status}, {"wall_seconds", seconds_json(result.wall_seconds)},
        {"initial_UB", seed.upper}, {"initial_witness", ints(seed.order)},
        {"UB", result.value.switches}, {"witness", ints(result.best)},
        {"best_secondary", std::isfinite(result.value.zero_blocks) ?
                               seconds_json(static_cast<double>(result.value.zero_blocks)) : J()},
        {"seed", U64(config.seed)}, {"no_improvement_limit", config.no_improvement ?
             U64(config.no_improvement) : 20 * U64(n)},
        {"seed_injected", result.seed_injected}, {"initial_population_size", result.initial_population_size},
        {"full_population_size", result.full_population_size}, {"survivor_population_size", result.survivor_population_size},
        {"offspring", profile.offspring}, {"iga_evaluations", profile.iga_calls},
        {"local_search_evaluations", profile.local_evaluations}, {"accepted_moves", profile.accepted_moves},
        {"cache_hits", profile.cache_hits}, {"valid_LB_promoted", false}, {"certified_LB", J()},
        {"profile_seconds", J::object({{"IGA", seconds_json(profile.iga)}, {"zero_blocks", seconds_json(profile.zero_blocks)},
                      {"local_search_inclusive", seconds_json(profile.local_search)}, {"crossover", seconds_json(profile.crossover)},
                      {"diversity", seconds_json(profile.diversity)}, {"survivor_selection_inclusive", seconds_json(profile.survivors)}})}
    });
}

hgs::Result enrich(const Model& model, const Incumbent& seed, const hgs::Options& options,
                   Clock::time_point start, double total) {
    verify(model, seed);
    auto check = [=] { if (elapsed(start) >= total) throw Limit("TIME_LIMIT"); };
    hgs::Solver solver(model, options, check);
    auto result = solver.run(seed);
    verify(model, {result.best, result.value.switches});
    return result;
}

J preprocess(const J& request, const Instance& original, Clock::time_point start, double total,
             std::size_t memo_limit, bool use_hgs) {
    Engine bounds(original);
    bounds.start = start;
    bounds.seconds = total;
    bounds.check();
    Preprocessing state;
    state.lower = bounds.l3({});
    const int initial_lower = state.lower;
    bounds.check();
    const double short_cap = cap(request, "t_max");
    const auto pe = search(original, Algorithm::PE, state.incumbent, start, total, short_cap, memo_limit);
    state.accept("PE_short", pe);
    emit(state.json(), "PE_short");
    const char* proving_stage = state.proven() ? "PE_short" : nullptr;
    bool pih_timeout = false;
    bool pih_nonexact = false;
    bool hgs_timeout = false;
    bool error = pe.status == "ERROR";
    std::string reason;
    if (!state.proven() && !error && elapsed(start) < total) {
        const auto pih = search(original, Algorithm::PI_H, state.incumbent, start, total, short_cap, memo_limit);
        state.accept("PIH_short", pih);
        emit(state.json(), "PIH_short");
        pih_timeout = pih.status == "TIME_LIMIT";
        pih_nonexact = pih.nonexact_prunes != 0;
        proving_stage = state.proven() ? "PIH_short" : nullptr;
        error = pih.status == "ERROR";
    }
    if (use_hgs && !state.proven() && !error && pih_timeout && elapsed(start) < total) {
        if (state.incumbent.order.empty()) {
            error = true;
            reason = "NO_VERIFIED_PREPROCESS_INCUMBENT";
        } else {
            const auto config = hgs_options(request);
            const double hgs_cpu = thread_cpu_seconds();
            const auto hgs = enrich(bounds.model, state.incumbent, config, start, total);
            J stage = hgs_diagnostics(hgs, state.incumbent, config, original.n);
            stage["cpu_seconds"] = cpu_time_since(hgs_cpu);
            state.improve({hgs.best, hgs.value.switches});
            if (state.lower > state.incumbent.upper) throw std::logic_error("HGS incumbent below certified LB");
            stage["closes_existing_bound"] = state.proven();
            state.stages["HGS"] = std::move(stage);
            proving_stage = state.proven() ? "HGS" : nullptr;
            hgs_timeout = hgs.status == "TIME_LIMIT";
            emit(state.json(), "HGS");
        }
    }
    auto result = state.json();
    result["root_L3_empty"] = initial_lower;
    result["PIH_TIMED_OUT"] = pih_timeout;
    result["PIH_NONEXACT_RULE_USED"] = pih_nonexact;
    result["proving_stage"] = proving_stage ? J(proving_stage) : J();
    result["status"] = state.proven() ? "PREPROCESS_PROVEN" : error ? "ERROR" :
                       hgs_timeout || elapsed(start) >= total ? "TIME_LIMIT" : "PREPROCESS_COMPLETE";
    if (!reason.empty()) result["termination_reason"] = reason;
    result["native_preprocess_seconds"] = seconds_json(elapsed(start));
    return result;
}

J hgs_pilot(const J& request, const Instance& instance, Clock::time_point start, double total) {
    Model model(instance);
    const Incumbent seed{ints(request.at("witness")), request.at("UB").i()};
    const auto config = hgs_options(request);
    return hgs_diagnostics(enrich(model, seed, config, start, total), seed, config, instance.n);
}

J solve(const J& request, const Instance& original, Clock::time_point start, double total,
        std::size_t memo_limit) {
    if (request.o.count("U") || request.o.count("cutoff") || request.o.count("prefix") ||
        request.o.count("order"))
        throw std::invalid_argument("Router solve takes a verified snapshot and searches the full instance");
    const auto& snapshot = request.at("snapshot");
    if (snapshot.at("status").s() != "ROUTE_ELIGIBLE") throw std::invalid_argument("Snapshot is not route-eligible");
    const auto algorithm = request.at("algorithm").s();
    if (algorithm != "PI" && algorithm != "PE") throw std::invalid_argument("Unknown exact algorithm");
    const auto restore_start = Clock::now();
    Engine validation(original);
    validation.start = start;
    validation.seconds = total;
    const Incumbent seed{ints(snapshot.at("witness")), snapshot.at("UB").i()};
    verify(validation.model, seed);
    const int lower = snapshot.at("LB").i();
    if (lower >= seed.upper) throw std::invalid_argument("Snapshot has an inconsistent routing gap");
    int provable = std::max(validation.l3({}), validation.l4({}));
    if (lower > provable) provable = validation.bounds(validation.model.seed()).back();
    if (lower > provable) throw std::invalid_argument("Snapshot lower bound lacks verifiable root evidence");
    const double restore_seconds = elapsed(restore_start);
    students::Accounting stats;
    std::array<U64, 3> bucket_counts{};
    std::array<double, 3> bucket_features{}, bucket_inference{};
    if (request.o.count("strict_learned")) stats.strict = request.at("strict_learned").b();
    std::unique_ptr<students::Predictor> predictor;
    std::function<void(Engine&)> configure;
    std::string policy;
    if (request.o.count("model_path") || request.o.count("branching_policy")) {
        policy = request.at("branching_policy").s();
        configure = [&](Engine& engine) {
            const auto setup = Clock::now();
            predictor = stats.or_published([&]{
                return std::make_unique<students::Predictor>(policy, request.at("model_path").s(),
                    algorithm == "PE" ? pe::students::names : mlp::names);
            }, []{return std::unique_ptr<students::Predictor>{};});
            stats.setup_seconds = elapsed(setup);
            if (!predictor) return;
            if (algorithm == "PE") {
                engine.pe_student_first = [&](const Model& model, const P& prefix, const P& remaining,
                                               int lower, int upper) {
                    return stats.or_published([&] {
                        const auto began = Clock::now();
                        const auto features = pe_order_features(model, prefix, remaining, lower, upper);
                        const auto inference = Clock::now();
                        const auto scores = predictor->scores(features);
                        const int first = students::select(remaining, scores, remaining.front(), predictor->higher());
                        stats.feature_seconds += std::chrono::duration<double>(inference - began).count();
                        stats.inference_seconds += elapsed(inference);
                        ++stats.scored_nodes;
                        return first;
                    }, [&]{return remaining.front();});
                };
            } else {
                engine.student_job = [&](const Model& model, const P& prefix) {
                    return stats.or_published([&] {
                        const auto prior_count = stats.scored_nodes;
                        const double prior_feature = stats.feature_seconds, prior_inference = stats.inference_seconds;
                        const int job = stats.choose(*predictor, model, prefix);
                        if (stats.scored_nodes != prior_count) {
                            const auto r = static_cast<std::size_t>(model.in.n) - prefix.size();
                            const int band = r <= 9 ? 0 : r <= 13 ? 1 : 2;
                            ++bucket_counts[band];
                            bucket_features[band] += stats.feature_seconds - prior_feature;
                            bucket_inference[band] += stats.inference_seconds - prior_inference;
                        }
                        return job;
                    },
                                              [&]{return model.job(prefix);});
                };
            }
        };
    }
    const auto result = search(original, algorithm == "PE" ? Algorithm::PE : Algorithm::PI, seed, start,
                               total, cap(request, "final_cap"), memo_limit, configure);
    const bool proven = result.status == "TREE_COMPLETE";
    auto output = result.json();
    output["snapshot_restore_seconds"] = seconds_json(restore_seconds);
    output["inference_bands"] = J::array();
    const char* names[] = {"2-9", "10-13", ">13"};
    for (int i = 0; i < 3; ++i) {
        output["inference_bands"].a.push_back(J::object({
            {"remaining", names[i]}, {"scored_decisions", bucket_counts[i]},
            {"feature_seconds", seconds_json(bucket_features[i])},
            {"inference_seconds", seconds_json(bucket_inference[i])}}));
    }
    output["native_search_seconds"] = seconds_json(result.native_search_seconds);
    output["status"] = proven ? "PROVEN" : result.status.c_str();
    output["optimality_proven"] = proven;
    output["search_scope"] = "global";
    output["search_complete"] = proven;
    output["global_optimality_proven"] = proven;
    output["optimal_objective"] = proven ? J(result.incumbent.upper) : J();
    output["valid_LB"] = std::max(lower, result.certified_lower);
    output["initial_UB"] = seed.upper;
    output["initial_LB"] = lower;
    output["initial_witness"] = ints(seed.order);
    output["snapshot_sha256"] = snapshot.at("sha256").s();
    output["algorithm"] = algorithm;
    if (configure) {
        output["branching_policy"] = policy;
        output["feature_seconds"] = seconds_json(stats.feature_seconds);
        output["inference_seconds"] = seconds_json(stats.inference_seconds);
        output["model_load_setup_seconds"] = seconds_json(stats.setup_seconds);
        output["scored_decisions"] = stats.scored_nodes;
        stats.record(output);
    }
    return output;
}
}

int main() {
    const auto start = ssp_router::Clock::now();
    try {
#ifdef __linux__
        const auto parent = getppid();
        if (parent == 1 || prctl(PR_SET_PDEATHSIG, SIGKILL) != 0 || getppid() != parent)
            throw std::runtime_error("Cannot bind Router worker lifetime to its controller");
#endif
        std::string line;
        std::getline(std::cin, line);
        const auto request = diagnostic_json::parse(line);
        const auto memory_bytes = request.at("memory_bytes").u();
        if (!memory_bytes) throw std::invalid_argument("Positive worker memory budget required");
#ifndef _WIN32
        const auto bytes = static_cast<rlim_t>(memory_bytes);
        if (static_cast<std::uint64_t>(bytes) != memory_bytes) throw std::invalid_argument("Worker memory budget out of range");
        const rlimit memory{bytes, bytes};
        if (setrlimit(RLIMIT_AS, &memory) != 0) throw std::runtime_error("Cannot set native memory limit");
#endif
        const double total = cap(request, "native_seconds");
        const auto loading = Clock::now();
        const auto original = instance(request.at("instance"));
        const auto instance_seconds = elapsed(loading);
        const auto memo_limit = request.at("memo_limit").u();
        const auto mode = request.at("mode").s();
        J result;
        if (mode == "preprocess" || mode == "preprocess_without_hgs")
            result = preprocess(request, original, start, total, memo_limit, mode == "preprocess");
        else if (mode == "solve") result = solve(request, original, start, total, memo_limit);
        else if (mode == "hgs_pilot") result = hgs_pilot(request, original, start, total);
        else throw std::invalid_argument("Unknown native Router mode");
        result["instance_loading_seconds"] = seconds_json(instance_seconds);
        result["total_wall_seconds"] = seconds_json(elapsed(start));
        emit(std::move(result), "result");
        return 0;
    } catch (const ssp_router::Limit& error) {
        const std::string reason = error.what();
        emit(J::object({{"status", reason == "TIME_LIMIT" ? "TIME_LIMIT" : "ERROR"},
                        {"termination_reason", reason}}), "result");
        return 0;
    } catch (const std::bad_alloc&) {
        emit(J::object({{"status", "ERROR"}, {"termination_reason", "MEMORY_LIMIT"}}), "result");
    } catch (const std::exception& error) {
        emit(J::object({{"status", "ERROR"}, {"termination_reason", error.what()}}), "result");
    }
    return 2;
}
