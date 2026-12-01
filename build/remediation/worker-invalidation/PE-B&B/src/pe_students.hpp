#pragma once

#include "pe_bb.hpp"
#include "paper_ssp/students.hpp"

namespace paper_ssp::pe::students {
inline const std::vector<std::string> names = {
    "n", "m", "c", "prefix_length", "r", "tool_count", "last_job_overlap",
    "prefix_union_overlap", "last_magazine_overlap", "missing_tools", "reference_rank",
    "remaining_shared_uses", "prefix_objective", "parent_l4", "incumbent_objective", "root_l4"
};

using paper_ssp::students::Predictor;
using paper_ssp::students::Accounting;

inline std::vector<mlp::V> matrix(const CandidateFeatures& features) {
    std::vector<mlp::V> result;
    result.reserve(features.size());
    for (const auto& row : features) result.emplace_back(row.begin(), row.end());
    return result;
}

inline Sequence order(const Predictor& predictor, Accounting& stats, const Solver& solver,
                      const Snapshot& state) {
    auto result = state.remaining();
    if (result.size() < 2) return result;
    const auto start = depth1::Clock::now();
    const auto features = matrix(solver.candidate_features(state));
    const auto middle = depth1::Clock::now();
    const auto scores = predictor.scores(features);
    const auto selected = paper_ssp::students::select(result, scores, result.front(), predictor.higher());
    const auto first = std::find(result.begin(), result.end(), selected);
    std::rotate(result.begin(), first, std::next(first));
    stats.feature_seconds += std::chrono::duration<double>(middle - start).count();
    stats.inference_seconds += depth1::seconds(middle);
    ++stats.scored_nodes;
    return result;
}
} // namespace paper_ssp::pe::students

// fingerprint regression fixture
