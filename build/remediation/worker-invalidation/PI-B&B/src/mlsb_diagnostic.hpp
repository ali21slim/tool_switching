#pragma once
#include "branching.hpp"
#include <array>
#include <fstream>
#include <map>
#include <string>

struct MlsbDiagnosticCounts {
    std::uint64_t decisions=0, all_agree=0, any_disagreement=0;
    std::array<std::uint64_t,4> shortlist_size{}, unique_choices{};
    std::array<std::uint64_t,6> disagreements{};
    std::array<std::uint64_t,4> primary_best_tie{}, all_primary_equal{}, primary_unique_best{};
    std::array<std::array<std::uint64_t,4>,4> ranks{}, distinct_primary_scores{};
    std::array<std::uint64_t,3> strict_primary{}, tie_broken{}, original_not_primary_best{};
    std::array<std::map<int,std::uint64_t>,4> selected_job_ids;
};
// Observations only: no access to bounds, KTNS or DFS.
class MlsbScoringDiagnostic {
public:
    MlsbScoringDiagnostic(const std::string& path,const std::string& instance_id);
    void record(const std::vector<int>& prefix,const std::vector<int>& remaining,
                int upper,int parent_bound,const std::vector<mlsb_scoring::Statistics>& candidates,int actual_job);
    void finish();
    std::string json() const;
    const MlsbDiagnosticCounts& counts() const { return total_; }
    const std::vector<mlsb_scoring::Statistics>& last_candidates() const { return last_; }
    std::uint64_t sample_lines() const { return sample_lines_; }
private:
    std::string instance_id_;
    std::ofstream trace_;
    MlsbDiagnosticCounts total_;
    std::array<MlsbDiagnosticCounts,5> depths_;
    std::uint64_t sample_lines_=0;
    std::vector<mlsb_scoring::Statistics> last_; // only three records; no states retained
};
