#pragma once
#include "instance.hpp"
#include "ktns.hpp"
#include <cstdint>
#include <string>

struct InitializerOptions {
    std::string method = "hybrid";
    int max_expansions = 3000, frontier_cap = 256, eviction_limit = 3;
    int hybrid_warmup_expansions = 500, greedy_completion_stride = 100;
    int target_completions = -1;
    double target_search_ms = -1;
};
struct InitializerResult {
    int baseline_U = 0, method_raw_U = -1, method_refined_U = -1, returned_U = 0;
    std::vector<int> baseline_permutation, method_best_permutation, returned_permutation;
    double baseline_elapsed_ms = 0, search_elapsed_ms = 0, total_elapsed_ms = 0, completion_elapsed_ms = 0;
    std::uint64_t expansions = 0, popped_states = 0, generated_successors = 0, deduplicated_states = 0;
    std::uint64_t discarded_frontier_states = 0, maximum_frontier_size = 0, goal_states_found = 0;
    std::uint64_t anytime_greedy_completions = 0, anytime_greedy_improvements = 0;
    std::uint64_t terminal_greedy_completions = 0, frontier_completion_candidates = 0;
    int anytime_greedy_best_U = -1, hybrid_switched_at_expansion = -1;
    std::string method_best_source = "none";
    bool used_emergency_fallback = false;
    // Descriptive progress counters; these are not B&B nodes.
    int maximum_popped_depth = 0;
    std::uint64_t zero_cost_successors = 0;
    KtnsCounts ktns;
    std::vector<int> method_raw_permutation;
    std::vector<std::vector<int>> terminal_prefixes;
    std::string pop_digest;
    std::uint64_t pop_hash=14695981039346656037ULL;
    std::uint64_t multistart_completions=0, multistart_improvements=0;
    std::uint64_t prefix_candidates_examined=0, prefix_duplicates_skipped=0, unique_prefixes_emitted=0;
    bool prefix_generator_exhausted=false, safety_cap_hit=false;
    double candidate_generation_elapsed_ms=0, time_budget_overrun_ms=0;
    int depth_limit=0, width_limit=0;
    std::uint64_t pops=0, cutoff_pops=0, cutoff_greedy_completions=0, completed_prefix_count=0;
    std::uint64_t reject_depth=0, reject_pop_quota=0, discard_width=0, discard_global_frontier=0, dominated=0, discard_pop_quota=0;
    std::uint64_t prefix_cache_hits=0, interrupted_rollouts=0, aborted_prefixes=0;
    bool budget_exceeded_while_inflight=false;
    std::vector<std::uint64_t> per_depth_pops, per_depth_waiting_max;
    std::vector<std::vector<int>> completion_prefixes, completion_orders;
    std::vector<std::string> completion_sources;
    std::vector<int> method_best_prefix;
};
InitializerResult run_initializer(const Instance&, const InitializerOptions&);

// Implementation helpers exposed only for direct invariant/ordering tests.
namespace magazine_detail {
struct State {
    std::string visited, magazine;
    std::vector<int> order, demand;
    int g = 0, h = 0;
    std::uint64_t serial=0;
};
bool ranked_before(const State&, const State&, bool use_h);
void rank_frontier(std::vector<State>&, bool use_h, int cap, InitializerResult&);
std::vector<State> initial_states(const Instance&);
std::vector<State> successors(const Instance&, const std::vector<std::vector<int>>&, const State&, int job, int limit);
std::vector<State> terminal_states(const std::vector<State>&);
bool completion_due(int expansion, int depth, int stride, std::vector<bool>& milestones);
bool consider_candidate(InitializerResult&, const std::vector<int>&, int cost, const std::string& source);
}
