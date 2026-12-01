#pragma once

#include "pe_students.hpp"

namespace ssp_router {
inline std::vector<paper_ssp::mlp::V> pe_order_features(const paper_ssp::Model& model,
        const paper_ssp::P& prefix, const paper_ssp::P& remaining, int lower, int upper) {
    using namespace paper_ssp;
    const auto& in = model.in;
    const auto past = model.used(prefix);
    const auto magazine = model.ktns(prefix, MagazineUniverse::AllDeclaredTools);
    const S empty;
    const auto& last = prefix.empty() ? empty : model.tools[prefix.back()];
    const auto& loaded = prefix.empty() ? empty : magazine.second.back();
    std::vector<int> frequency(in.m);
    for (int j : remaining) for (int tool : model.tools[j]) ++frequency[tool];
    std::vector<mlp::V> rows;
    for (int j : remaining) {
        const auto& tools = model.tools[j];
        int shared = 0;
        for (int tool : tools) shared += frequency[tool] - 1;
        rows.emplace_back(mlp::V{
            double(in.n), double(in.m), double(in.c), double(prefix.size()), double(remaining.size()),
            double(tools.size()), double(meet(tools, last).size()), double(meet(tools, past).size()),
            double(meet(tools, loaded).size()), double(minus(tools, loaded).size()),
            double(rows.size()), double(shared), double(magazine.first), double(lower), double(upper),
            double(std::max(0, sz(model.all) - in.c))});
    }
    return rows;
}
} // namespace ssp_router
