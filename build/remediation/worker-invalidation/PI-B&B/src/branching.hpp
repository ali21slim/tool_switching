#pragma once
#include "instance.hpp"
#include <cstdint>
#include <map>

enum class BranchPolicy { Baseline, TSB, MLSB, MLSBLinear, MLSBQuadratic, MLSBBalanced, MLSBW5Count, MLSBW5Quadratic };
namespace mlsb_scoring {
struct Statistics {
    std::uint64_t n2=0,l1=0,l2=0,n1=0;
    long double tsb=0;
    int job=-1;
};
std::uint64_t checked_add(std::uint64_t,std::uint64_t);
std::uint64_t checked_multiply(std::uint64_t,std::uint64_t);
void add_gap(Statistics&,std::uint64_t);
std::uint64_t balanced(const Statistics&,std::uint64_t parent_gap);
bool before(const Statistics&,const Statistics&,BranchPolicy,std::uint64_t parent_gap);
// Read-only test access to the unchanged first-level ranking; not used by solve().
std::vector<int> ranked_job_ids(const Instance&,const std::vector<int>&,const std::vector<int>&,int);
}
struct InsertionChild {
    std::vector<int> order;
    int bound;
};
std::vector<InsertionChild> insertion_children(const Instance& instance,
                                             const std::vector<int>& partial_order, int job,
                                             std::uint64_t* expert_probe_nodes = nullptr,
                                             std::map<std::vector<int>, int>* local_bounds = nullptr);
class MlsbScoringDiagnostic;
class MlsbStateCapture;
int choose_next_job(const Instance& instance,
                    const std::vector<int>& partial_order,
                    const std::vector<int>& remaining_jobs,
                    int incumbent_cost,
                    BranchPolicy policy,
                    std::uint64_t& expert_probe_nodes,
                    MlsbScoringDiagnostic* diagnostic = nullptr,
                    MlsbStateCapture* capture = nullptr);
namespace mlsb_scoring { long double probe_tree_score(const std::vector<InsertionChild>&,int,int); }
