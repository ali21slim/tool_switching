#pragma once

#include "instance.hpp"
#include <chrono>
#include <cstdint>
#include <functional>
#include <limits>
#include <memory>
#include <optional>
#include <string_view>

namespace paper_ssp::pe {
using Sequence = std::vector<int>;
using Objective = std::int64_t;
inline constexpr std::string_view policy = "published_PE";
inline constexpr std::string_view ordering = "initial_incumbent_or_input_order";
inline constexpr std::string_view depth1_policy = "published_pe_depth1_v1";
inline constexpr std::string_view node_convention = "visited_parent_included_before_ktns_bound_or_dominance";
inline constexpr std::string_view feature_version = "pe_state_candidate_v1";

struct Incumbent {
    Sequence sequence;
    Objective objective;
};

struct Dominance {
    bool proposition5 = true;
    bool proposition6 = true;
};

struct PrefixEvaluation {
    Objective objective = 0;
    Objective l4 = 0;
    std::vector<Sequence> magazines;
    bool dominance5 = false;
    // Zero-based position of the right job in the rightmost qualifying pair.
    std::optional<std::size_t> dominance6_right;
};

namespace detail {
struct Model;
class Search;
}

class Snapshot {
public:
    const Sequence& prefix() const { return prefix_; }
    const Sequence& remaining() const { return remaining_; }
    const Incumbent& incumbent() const { return incumbent_; }
    const Sequence& reference_order() const { return reference_order_; }
    std::uint64_t instance_fingerprint() const;
    const Instance& instance() const;
    Dominance dominance() const { return dominance_; }
    Objective prefix_objective() const { return prefix_objective_; }
    Objective lower_bound() const { return lower_bound_; }
    std::uint64_t visit_index() const { return visit_index_; }

private:
    friend class Solver;
    friend class detail::Search;
    Snapshot() = default;

    std::shared_ptr<const detail::Model> model_;
    Sequence prefix_, remaining_, reference_order_;
    Incumbent incumbent_{{}, 0};
    Dominance dominance_;
    Objective prefix_objective_ = 0, lower_bound_ = 0;
    std::uint64_t visit_index_ = 0;
};

struct Limits {
    double seconds = 900;
    std::uint64_t nodes = std::numeric_limits<std::uint64_t>::max();
    std::function<bool()> stop_requested;
    std::optional<std::chrono::steady_clock::time_point> invocation_start;
};

struct Options {
    Limits limits;
    Dominance dominance;
    bool profile = false;
    bool profile_snapshots = false;
    // Filter on the current prefix before copying an owning snapshot.
    std::function<bool(const Sequence&)> capture_if;
    std::uint64_t capture_after_visit = 0;
    std::function<void(const Snapshot&)> on_snapshot;
    // Empty callback uses the baseline. A callback must return a full permutation
    // of remaining(). It receives the original reference order, regardless of UB updates.
    std::function<Sequence(const Snapshot&)> child_order;
    std::function<void(const Sequence&)> on_visit;
};

enum class Status { Proven, SubtreeComplete, TimeLimit, NodeLimit, Cancelled, Error };
const char* status_name(Status status);

struct Profile {
    double ktns_s = 0, bound_s = 0, dominance_s = 0;
    double state_s = 0, snapshot_s = 0;
    std::uint64_t snapshots = 0;
};

struct Result {
    Status status = Status::Error;
    bool optimality_proven = false;
    Incumbent best{{}, 0};
    double elapsed_wall_s = 0;
    std::uint64_t search_nodes = 0, branched_nodes = 0, leaves = 0, incumbent_updates = 0;
    std::uint64_t bound_prunes = 0, dominance5_prunes = 0, dominance6_prunes = 0;
    Profile profile;
    std::string error;
};

struct CandidateReplay {
    int job;
    Result result;
    bool vector_limited;
};

struct VectorReplay {
    std::vector<CandidateReplay> trials;
    double elapsed_wall_s = 0;
    double search_cpu_s = 0;
    std::uint64_t search_cpu_cycles = 0;
};

using CandidateFeatures = std::vector<std::vector<Objective>>;

class Solver {
public:
    explicit Solver(Instance instance);
    PrefixEvaluation evaluate_prefix(const Sequence& prefix) const;
    Result solve(const Options& options = {}, const std::optional<Incumbent>& initial = {}) const;
    // Replay the published search below the captured parent with the saved incumbent and
    // dominance settings. The order override applies only to that parent. A completed
    // replay makes no global proof and permits the same cross-subtree dominance as the
    // original global search.
    Result resume(const Snapshot& parent, const Sequence& child_order,
                  const Limits& limits = {}, bool profile = false,
                  const std::function<void(const Sequence&)>& on_visit = {}) const;
    Result continue_parent(const Snapshot& parent, const Limits& limits = {},
                           const std::function<void(const Sequence&)>& on_visit = {}) const;
    Snapshot restore(const Sequence& prefix, const Incumbent& incumbent,
                     const Sequence& reference, Dominance dominance,
                     CandidateFeatures* features = nullptr, double* feature_s = nullptr) const;
    CandidateFeatures candidate_features(const Snapshot& parent) const;
    VectorReplay depth1(const Snapshot& parent, const Limits& vector_limits,
                        double candidate_seconds, const Sequence& trial_order = {},
                        bool reuse_workspace = true,
                        const std::function<void(const Sequence&)>& on_visit = {}) const;

private:
    Result replay(const Snapshot& parent, const Sequence* order, const Limits& limits,
                  bool profile, const std::function<void(const Sequence&)>& on_visit) const;
    std::shared_ptr<const detail::Model> model_;
};
}
