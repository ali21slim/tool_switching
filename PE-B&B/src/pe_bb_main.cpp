#include "pe_bb.hpp"
#include "pe_students.hpp"
#include "diagnostic_json.hpp"

#include <atomic>
#include <csignal>
#include <iostream>
#include <limits>

namespace {
namespace pe = paper_ssp::pe;
using diagnostic_json::J;
static_assert(std::atomic<bool>::is_always_lock_free);
std::atomic<bool> interrupted{false};

void interrupt(int) { interrupted.store(true, std::memory_order_relaxed); }

J real(double value) {
    std::ostringstream out;
    out << std::setprecision(12) << value;
    J json;
    json.type = J::Number;
    json.text = out.str();
    return json;
}

pe::Objective objective(const J& value) {
    const auto number = value.u();
    if (number > static_cast<std::uint64_t>(std::numeric_limits<pe::Objective>::max()))
        throw std::invalid_argument("incumbent objective out of range");
    return static_cast<pe::Objective>(number);
}

J encode(const pe::Result& result, bool profile) {
    J out = J::object({
        {"policy", std::string(pe::policy)}, {"status", pe::status_name(result.status)},
        {"optimality_proven", result.optimality_proven},
        {"global_optimality_proven", result.optimality_proven},
        {"search_scope", "global"}, {"search_complete", result.optimality_proven},
        {"best_objective", result.best.sequence.empty() ? J{} : J(std::uint64_t(result.best.objective))},
        {"best_sequence", diagnostic_json::ints(result.best.sequence)},
        {"elapsed_wall_s", real(result.elapsed_wall_s)}, {"search_nodes", result.search_nodes},
        {"branched_nodes", result.branched_nodes}, {"leaves", result.leaves},
        {"incumbent_updates", result.incumbent_updates}, {"bound_prunes", result.bound_prunes},
        {"dominance5_prunes", result.dominance5_prunes}, {"dominance6_prunes", result.dominance6_prunes}
    });
    if (!result.error.empty()) out["error"] = result.error;
    if (profile) {
        const auto& t = result.profile;
        out["profile"] = J::object({
            {"ktns_s", real(t.ktns_s)}, {"bound_s", real(t.bound_s)},
            {"dominance_s", real(t.dominance_s)}, {"state_s", real(t.state_s)},
            {"snapshot_s", real(t.snapshot_s)}, {"snapshots", t.snapshots}
        });
    }
    return out;
}
}

int main() {
    const auto invocation_start = std::chrono::steady_clock::now();
    std::signal(SIGINT, interrupt);
    pe::Result result;
    pe::Options options;
    options.limits.invocation_start = invocation_start;
    pe::students::Accounting student_stats;
    std::string branching = "pe";
    double instance_loading = 0., solver_setup = 0.;
    try {
        std::string line;
        std::getline(std::cin, line);
        const auto request = diagnostic_json::parse(line);
        if (request.o.count("policy") && request.at("policy").s() != pe::policy)
            throw std::invalid_argument("unknown PE policy");
        if (request.o.count("seconds")) {
            const auto& value = request.at("seconds");
            std::size_t parsed = 0;
            if (value.type != J::Number) throw std::invalid_argument("seconds must be a number");
            options.limits.seconds = std::stod(value.text, &parsed);
            if (parsed != value.text.size()) throw std::invalid_argument("invalid seconds");
        }
        if (request.o.count("node_limit")) options.limits.nodes = request.at("node_limit").u();
        if (request.o.count("dominance5")) options.dominance.proposition5 = request.at("dominance5").b();
        if (request.o.count("dominance6")) options.dominance.proposition6 = request.at("dominance6").b();
        if (request.o.count("profile")) options.profile = request.at("profile").b();
        options.limits.stop_requested = [] { return interrupted.load(std::memory_order_relaxed); };

        std::optional<pe::Incumbent> initial;
        if (request.o.count("incumbent")) {
            const auto& input = request.at("incumbent");
            initial = pe::Incumbent{diagnostic_json::ints(input.at("sequence")), objective(input.at("objective"))};
        }
        const auto loading = std::chrono::steady_clock::now();
        auto instance = load_instance(request.at("instance").s());
        instance_loading = paper_ssp::depth1::seconds(loading);
        const auto setup = std::chrono::steady_clock::now();
        const pe::Solver solver(std::move(instance));
        solver_setup = paper_ssp::depth1::seconds(setup);
        if (request.o.count("strict_learned")) student_stats.strict = request.at("strict_learned").b();
        if (request.o.count("branching_policy")) branching = request.at("branching_policy").s();
        std::unique_ptr<pe::students::Predictor> model;
        if (branching != "pe") {
            const auto start = paper_ssp::depth1::Clock::now();
            model = student_stats.or_published([&] {
                return std::make_unique<pe::students::Predictor>(branching, request.at("model_path").s(),
                                                                  pe::students::names);
            }, []{return std::unique_ptr<pe::students::Predictor>{};});
            student_stats.setup_seconds = paper_ssp::depth1::seconds(start);
            if (model) options.child_order = [&](const pe::Snapshot& state) {
                return student_stats.or_published([&] {
                    return pe::students::order(*model, student_stats, solver, state);
                }, [&]{return pe::Sequence(state.remaining());});
            };
        }
        if (request.o.count("validation_states")) {
            using namespace paper_ssp;
            J output = J::array();
            for (const auto& row : request.at("validation_states").a) {
                pe::CandidateFeatures features;
                const auto state = solver.restore(diagnostic_json::ints(row.at("prefix")),
                    {diagnostic_json::ints(row.at("incumbent_witness")), objective(row.at("incumbent_objective"))},
                    diagnostic_json::ints(row.at("reference_order")), options.dominance, &features);
                const auto matrix = pe::students::matrix(features);
                if (state.remaining().empty()) throw std::invalid_argument("validation state has no candidates");
                const int baseline = state.remaining().front();
                J item = J::object({{"remaining", diagnostic_json::ints(state.remaining())},
                                    {"features", mlp::matrix_json(matrix)}, {"chosen", baseline}});
                if (model) {
                    const auto scores = model->scores(matrix);
                    item["scores"] = mlp::vector_json(scores);
                    item["chosen"] = students::select(state.remaining(), scores, baseline, model->higher());
                }
                output.a.push_back(std::move(item));
            }
            std::cout << J::object({{"states", std::move(output)}, {"status", "COMPLETE"}}).dump() << '\n';
            return 0;
        }
        result = solver.solve(options, initial);
    } catch (const std::exception& error) {
        result.error = error.what();
    }
    auto output = encode(result, options.profile);
    output["branching_policy"] = branching;
    output["instance_loading_seconds"] = real(instance_loading);
    output["solver_setup_seconds"] = real(solver_setup);
    output["incumbent_construction_seconds"] = real(result.incumbent_seconds);
    output["native_search_seconds"] = real(result.search_seconds);
    output["total_wall_seconds"] = real(paper_ssp::depth1::seconds(invocation_start));
    if (branching != "pe") {
        output["feature_seconds"] = real(student_stats.feature_seconds);
        output["inference_seconds"] = real(student_stats.inference_seconds);
        output["model_load_setup_seconds"] = real(student_stats.setup_seconds);
        output["scored_decisions"] = student_stats.scored_nodes;
        student_stats.record(output);
    }
    std::cout << output.dump() << '\n';
    if (result.status == pe::Status::Proven) return 0;
    return result.status == pe::Status::Error ? 4 : 2;
}
