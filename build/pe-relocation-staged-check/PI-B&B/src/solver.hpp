#pragma once
#include "branching.hpp"
#include <cstdint>
#include <string>

struct SolveOptions {
    BranchPolicy policy = BranchPolicy::Baseline;
    double time_limit_s = 60;
    std::uint64_t node_limit = 0;
    std::string initial_order_file = {};
    MlsbScoringDiagnostic* mlsb_diagnostic = nullptr;
    MlsbStateCapture* mlsb_capture = nullptr;
};
struct SolveResult {
    std::string status = "OPTIMAL";
    int objective = 0;
    std::vector<int> permutation;
    std::uint64_t search_nodes = 0, search_leaves = 0, bound_prunes = 0;
    std::uint64_t expert_probe_nodes = 0, branch_decisions = 0;
    double elapsed_ms = 0;
    int initial_objective=0;
    bool initial_order_loaded=false;
};
std::vector<int> read_initial_order(const Instance&,const std::string&);
SolveResult solve(const Instance& instance, const SolveOptions& options = {});
