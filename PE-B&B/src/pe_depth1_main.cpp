#include "pe_bb.hpp"
#include "diagnostic_json.hpp"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <charconv>
#include <cmath>
#include <csignal>
#include <iostream>

namespace {
namespace pe = paper_ssp::pe;
using diagnostic_json::J;
using diagnostic_json::ints;
using Clock = std::chrono::steady_clock;
static_assert(std::atomic<bool>::is_always_lock_free);
std::atomic<bool> interrupted{false};
void interrupt(int) { interrupted.store(true, std::memory_order_relaxed); }
bool stopped() { return interrupted.load(std::memory_order_relaxed); }
double elapsed(Clock::time_point begin) {
    return std::chrono::duration<double>(Clock::now() - begin).count();
}
J real(double value) {
    char buffer[64];
    const auto encoded = std::to_chars(buffer, buffer + sizeof(buffer), value,
                                       std::chars_format::general, std::numeric_limits<double>::max_digits10);
    if (encoded.ec != std::errc{}) throw std::runtime_error("cannot encode timing");
    J out;
    out.type = J::Number;
    out.text.assign(buffer, encoded.ptr);
    return out;
}
double seconds(const J& value) {
    if (value.type != J::Number) throw std::invalid_argument("expected seconds");
    std::size_t parsed = 0;
    const auto limit = std::stod(value.text, &parsed);
    if (parsed != value.text.size() || !std::isfinite(limit) || limit < 0)
        throw std::invalid_argument("invalid wall cap");
    return limit;
}
void append_string(std::string& out, std::string_view value) {
    constexpr char hex[] = "0123456789abcdef";
    out += '"';
    for (unsigned char ch : value) {
        if (ch < 32) {
            out += "\\u00";
            out += hex[ch >> 4];
            out += hex[ch & 15];
        } else {
            if (ch == '"' || ch == '\\') out += '\\';
            out += static_cast<char>(ch);
        }
    }
    out += '"';
}

void append_json(std::string& out, const J& row) {
    if (row.type == J::String) {
        append_string(out, row.text);
    } else if (row.type == J::Array || row.type == J::Object) {
        const bool array = row.type == J::Array;
        out += array ? '[' : '{';
        const auto opening_end = out.size();
        if (array) {
            for (const auto& field : row.a) {
                if (out.size() != opening_end) out += ',';
                append_json(out, field);
            }
        } else {
            for (const auto& [key, field] : row.o) {
                if (out.size() != opening_end) out += ',';
                append_string(out, key);
                out += ':';
                append_json(out, field);
            }
        }
        out += array ? ']' : '}';
    } else {
        out += row.type == J::Null ? "null" : row.text;
    }
}

void emit(const J& row) {
    static std::string buffer;
    buffer.clear();
    append_json(buffer, row);
    buffer += '\n';
    std::cout << buffer << std::flush;
}

J snapshot(const pe::Snapshot& state) {
    return J::object({
        {"prefix", ints(state.prefix())}, {"remaining", ints(state.remaining())},
        {"reference_order", ints(state.reference_order())},
        {"incumbent_witness", ints(state.incumbent().sequence)},
        {"incumbent_objective", std::uint64_t(state.incumbent().objective)},
        {"prefix_objective", std::uint64_t(state.prefix_objective())},
        {"parent_bound", std::uint64_t(state.lower_bound())},
        {"visit_index", state.visit_index()}, {"native_instance_fingerprint", state.instance_fingerprint()},
        {"dominance5", state.dominance().proposition5}, {"dominance6", state.dominance().proposition6},
        {"policy", std::string(pe::depth1_policy)}, {"reference_policy", std::string(pe::ordering)},
        {"node_convention", std::string(pe::node_convention)}, {"feature_version", std::string(pe::feature_version)}
    });
}

pe::Snapshot restore(const pe::Solver& solver, const J& saved,
                     pe::CandidateFeatures& features, double& feature_s) {
    const auto value = saved.at("incumbent_objective").u();
    if (value > std::uint64_t(std::numeric_limits<pe::Objective>::max()))
        throw std::invalid_argument("invalid objective");
    if (saved.at("policy").s() != pe::depth1_policy || saved.at("reference_policy").s() != pe::ordering ||
        saved.at("node_convention").s() != pe::node_convention || saved.at("feature_version").s() != pe::feature_version)
        throw std::invalid_argument("unsupported snapshot policy or schema");
    auto state = solver.restore(ints(saved.at("prefix")),
        {ints(saved.at("incumbent_witness")), static_cast<pe::Objective>(value)},
        ints(saved.at("reference_order")), {saved.at("dominance5").b(), saved.at("dominance6").b()},
        &features, &feature_s);
    if (state.remaining() != ints(saved.at("remaining")) ||
        std::uint64_t(state.prefix_objective()) != saved.at("prefix_objective").u() ||
        std::uint64_t(state.lower_bound()) != saved.at("parent_bound").u() ||
        state.instance_fingerprint() != saved.at("native_instance_fingerprint").u())
        throw std::invalid_argument("saved snapshot differs from restored PE state");
    return state;
}

void collect(const pe::Solver& solver, const pe::Sequence& sizes, int n, const J& request,
             Clock::time_point invocation_start) {
    pe::Options opts;
    const auto begin = Clock::now();
    opts.limits.seconds = seconds(request.at("seconds"));
    opts.limits.invocation_start = invocation_start;
    if (request.o.count("search_seconds"))
        opts.limits.seconds = std::min(opts.limits.seconds,
                                      elapsed(invocation_start) + seconds(request.at("search_seconds")));
    if (request.o.count("node_limit")) opts.limits.nodes = request.at("node_limit").u();
    const auto quota = request.at("per_r").i();
    if (!quota) throw std::invalid_argument("per_r must be positive");
    std::vector<int> slots(n + 1);
    std::size_t buckets = 0;
    for (int r : sizes) {
        if (r >= 2 && r <= n && slots[r] == 0) {
            slots[r] = quota;
            ++buckets;
        }
    }
    std::vector<pe::Snapshot> saved;
    if (request.o.count("after_visit")) opts.capture_after_visit = request.at("after_visit").u();
    std::size_t filled = 0;
    opts.limits.stop_requested = [&] { return stopped() || filled == buckets; };
    opts.capture_if = [&](const auto& prefix) {
        return slots[n - prefix.size()] > 0;
    };
    opts.profile_snapshots = true;
    opts.on_snapshot = [&](const auto& state) {
        saved.push_back(state);
        if (--slots[state.remaining().size()] == 0) ++filled;
    };
    auto result = solver.solve(opts);
    const auto serialize = Clock::now();
    for (const auto& state : saved)
        emit(J::object({{"event", "snapshot"}, {"snapshot", snapshot(state)}}));
    emit(J::object({{"event", "collection"}, {"status", filled == buckets ? "QUOTA" : pe::status_name(result.status)},
        {"nodes", result.search_nodes}, {"snapshots", std::uint64_t(saved.size())},
        {"search_wall_s", real(result.elapsed_wall_s)}, {"snapshot_s", real(result.profile.snapshot_s)},
        {"serialize_s", real(elapsed(serialize))}, {"wall_s", real(elapsed(begin))}, {"error", result.error}}));
}

bool equivalent(const pe::VectorReplay& a, const pe::VectorReplay& b) {
    if (a.trials.size() != b.trials.size()) return false;
    for (std::size_t i = 0; i < a.trials.size(); ++i) {
        const auto& x = a.trials[i];
        const auto& y = b.trials[i];
        if (x.job != y.job || x.result.status != y.result.status ||
            x.result.search_nodes != y.result.search_nodes ||
            x.result.best.objective != y.result.best.objective ||
            x.result.best.sequence != y.result.best.sequence) return false;
    }
    return true;
}

bool proven(const pe::VectorReplay& vector, std::size_t r) {
    return vector.trials.size() == r && vector.trials.back().result.status == pe::Status::SubtreeComplete;
}

void evaluate(const pe::Solver& solver, const J& request, Clock::time_point batch_start) {
    const bool parity = request.o.count("parity") && request.at("parity").b();
    const bool expanded = request.o.count("expanded_timing") && request.at("expanded_timing").b();
    const double candidate_seconds = seconds(request.at("candidate_seconds"));
    const double batch_cap = request.o.count("seconds") ? seconds(request.at("seconds")) : 900;
    const auto& states = request.at("states");
    if (states.type != J::Array) throw std::invalid_argument("states must be an array");
    for (const auto& row : states.a) {
        const auto begun = Clock::now();
        const double batch_remaining = batch_cap - elapsed(batch_start);
        if (batch_remaining <= 0 || stopped()) break;
        const auto key = row.at("state_id").s();
        emit(J::object({{"event", "started"}, {"state_id", key}}));
        try {
            pe::CandidateFeatures features;
            double feature_s = 0;
            const auto state = restore(solver, row.at("snapshot"), features, feature_s);
            pe::Limits cap;
            const double requested_cap = seconds(row.at("seconds"));
            cap.seconds = std::max(0., std::min(requested_cap, batch_remaining) - elapsed(begun));
            cap.stop_requested = stopped;
            const auto result = solver.depth1(state, cap, candidate_seconds);
            const auto total_wall_s = elapsed(begun);
            auto candidates = J::array();
            double search_s = 0;
            const bool all_proven = proven(result, state.remaining().size());
            const bool complete = all_proven && (!expanded || total_wall_s < std::min(requested_cap, batch_remaining));
            std::string reason;
            if (all_proven && !complete)
                reason = batch_remaining < requested_cap ? "NATIVE_BATCH_TIME_LIMIT" : "VECTOR_TIME_LIMIT";
            pe::Sequence ties;
            auto best = std::numeric_limits<std::uint64_t>::max();
            for (std::size_t index = 0; index < result.trials.size(); ++index) {
                const auto& trial = result.trials[index];
                const auto& run = trial.result;
                search_s += run.elapsed_wall_s;
                auto entry = J::object({{"job", trial.job}, {"proof_status", pe::status_name(run.status)},
                    {"wall_s", real(run.elapsed_wall_s)}});
                if (run.status == pe::Status::SubtreeComplete) {
                    entry["Q_PE"] = run.search_nodes;
                    entry["final_objective"] = std::uint64_t(run.best.objective);
                    entry["final_witness"] = ints(run.best.sequence);
                    if (run.search_nodes < best) {
                        best = run.search_nodes;
                        ties.clear();
                    }
                    if (run.search_nodes == best) ties.push_back(trial.job);
                } else {
                    reason = pe::status_name(run.status);
                    if (run.status == pe::Status::TimeLimit)
                        reason = !trial.vector_limited ? "CANDIDATE_TIME_LIMIT" :
                            batch_remaining < requested_cap ? "NATIVE_BATCH_TIME_LIMIT" : "VECTOR_TIME_LIMIT";
                    entry["partial_nodes"] = run.search_nodes;
                }
                auto values = J::array();
                for (auto value : features[index]) values.a.emplace_back(std::uint64_t(value));
                entry["features"] = std::move(values);
                candidates.a.push_back(std::move(entry));
            }
            auto out = J::object({{"event", "vector"}, {"state_id", key}, {"status", complete ? "COMPLETE" : "CENSORED"},
                {"failure_reason", reason}, {"baseline_job", state.remaining().front()},
                {"candidates", std::move(candidates)}, {"feature_s", real(feature_s)},
                {"native_search_cpu_s", real(result.search_cpu_s)}, {"native_search_wall_s", real(search_s)},
                {"native_vector_wall_s", real(result.elapsed_wall_s)}});
            if (expanded) {
                out["native_vector_total_wall_s"] = real(total_wall_s);
                if (result.search_cpu_cycles)
                    out["native_search_cpu_cycles"] = result.search_cpu_cycles;
                // CPU time accounting can stay flat for a short replay.
                if (!result.search_cpu_s) out["native_search_cpu_s"] = J{};
                if (!complete && !result.trials.empty()) out["stopped_candidate"] = result.trials.back().job;
            }
            if (complete) {
                const auto baseline = state.remaining().front();
                std::sort(ties.begin(), ties.end());
                out["minimizers"] = ints(ties);
                out["teacher_job"] = std::binary_search(ties.begin(), ties.end(), baseline) ? baseline : ties.front();
                if (parity) {
                    cap.seconds = std::max(0., std::min(requested_cap, batch_remaining) - elapsed(begun));
                    const auto naive = solver.depth1(state, cap, candidate_seconds, {}, false);
                    if (proven(naive, state.remaining().size())) {
                        out["parity"] = equivalent(result, naive);
                        out["naive_wall_s"] = real(naive.elapsed_wall_s);
                    } else {
                        out["parity_status"] = pe::status_name(naive.trials.back().result.status);
                    }
                }
            }
            out["worker_vector_wall_s"] = real(elapsed(begun));
            emit(std::move(out));
        } catch (const std::exception& error) {
            emit(J::object({{"event", "vector"}, {"state_id", key}, {"status", "CENSORED"},
                {"failure_reason", "NATIVE_ERROR"}, {"error", error.what()}}));
        }
        if (stopped()) break;
    }
}
}

int main() {
    const auto invocation_start = Clock::now();
    std::signal(SIGINT, interrupt);
    std::ios::sync_with_stdio(false);
    try {
        std::string line;
        std::getline(std::cin, line);
        const auto request = diagnostic_json::parse(line);
        auto instance = load_instance(request.at("instance").s());
        const int n = instance.n;
        pe::Solver solver(std::move(instance));
        const auto mode = request.at("mode").s();
        if (mode == "collect") collect(solver, ints(request.at("remaining_sizes")), n, request, invocation_start);
        else if (mode == "evaluate") evaluate(solver, request, invocation_start);
        else throw std::invalid_argument("unknown worker mode");
    } catch (const std::exception& error) {
        emit(J::object({{"event", "error"}, {"error", error.what()}}));
        return 4;
    }
}
