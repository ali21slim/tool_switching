#include "pe_bb.hpp"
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
    std::signal(SIGINT, interrupt);
    pe::Result result;
    pe::Options options;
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
        result = pe::Solver(load_instance(request.at("instance").s())).solve(options, initial);
    } catch (const std::exception& error) {
        result.error = error.what();
    }
    std::cout << encode(result, options.profile).dump() << '\n';
    if (result.status == pe::Status::Proven) return 0;
    return result.status == pe::Status::Error ? 4 : 2;
}
