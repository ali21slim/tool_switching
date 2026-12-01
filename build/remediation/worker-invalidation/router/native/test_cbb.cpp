#include "cbb.hpp"
#include "learned_order.hpp"

using namespace ssp_router;

void require(bool condition, const char* description) {
    if (!condition) throw std::logic_error(description);
}

int main() {
    const Instance disjoint{2, 2, 1, {{1, 0}, {0, 1}}};
    constexpr double stage_cap = .5;
    const auto pe = search(disjoint, Algorithm::PE, {}, Clock::now(), 2., stage_cap, 10000);
    require(pe.first_candidate_upper == 1 && pe.first_candidate_seconds < stage_cap &&
            pe.incumbent.order == P{0, 1} && pe.certified_lower == 1,
            "Preliminary PE did not produce its input-order incumbent inside its budget");
    const auto expired = search(disjoint, Algorithm::PE, {},
                                Clock::now() - std::chrono::seconds(1), .5, stage_cap, 10000);
    require(expired.status == "TIME_LIMIT" && expired.incumbent.order.empty() &&
            expired.certified_lower == -1, "Expired parent deadline allowed a proof or witness");
    const auto seeded = search(disjoint, Algorithm::PE, {{1, 0}, 1}, Clock::now(), 2., 1., 10000);
    require(seeded.first_candidate_upper == -1 && seeded.incumbent.order == P{1, 0},
            "Final PE changed the supplied witness on a tie");
    const auto exact = search(disjoint, Algorithm::PI_H, {}, Clock::now(), 2., 1., 10000);
    require(exact.status == "TREE_COMPLETE" && exact.nonexact_prunes == 0 &&
            exact.incumbent.upper == 1 && exact.certified_lower == 1, "PI-H exact proof did not propagate");
    Preprocessing state;
    state.lower = 0;
    state.accept("PIH_short", exact);
    require(state.proven(), "A safely exhausted PI-H tree must close the proof");

    // Section 6.3 counterexample, converted to zero-based job and tool IDs.
    const Instance counterexample{5, 4, 3, {{0, 1, 1, 0}, {1, 0, 1, 0}, {1, 1, 0, 0},
                                          {0, 0, 1, 1}, {1, 0, 0, 1}}};
    Engine engine(counterexample);
    engine.seconds = 2.;
    engine.U = std::numeric_limits<int>::max();
    engine.dfs({3, 0, 1, 2}, "paper_pi_h");
    require(engine.heuristic_fathoms == 1, "PI-H failed to exercise the non-exact paper counterexample");

    Preprocessing gated;
    gated.lower = 0;
    Search unsafe = exact;
    unsafe.nonexact_prunes = 1;
    gated.accept("PIH_short", unsafe);
    require(gated.lower == 0 && !gated.proven(), "An unsafe PI-H stage may contribute a witness only");
    // Exercise the acceptance boundary for a feasible heuristic improvement with no certificate.
    Preprocessing heuristic;
    heuristic.lower = 0;
    heuristic.incumbent = {{0, 1, 2, 3, 4}, 3};
    Search improved;
    improved.incumbent = {{3, 4, 0, 1, 2}, 1};
    improved.certified_lower = -1;
    heuristic.accept("HGS", improved);
    require(heuristic.incumbent.upper == 1 && !heuristic.proven(), "A heuristic objective alone is no proof");
    heuristic.improve({{2, 1, 0, 4, 3}, 1});
    require(heuristic.incumbent.order == improved.incumbent.order && heuristic.lower == 0,
            "An equal heuristic objective changed the preprocessing incumbent or lower bound");

    require(std::string(threshold_route(7, 8, 5, 4)) == "PE" &&
            std::string(threshold_route(8, 8, 5, 4)) == "PI", "Incorrect threshold partition");

    const Instance with_unused{4, 6, 3, {{0, 1, 0, 0, 0, 0}, {0, 0, 1, 1, 0, 0},
                                        {0, 1, 0, 0, 0, 0}, {0, 0, 0, 1, 1, 0}}};
    const auto features = pe_order_features(Model(with_unused), {2, 0}, {3, 1}, 1, 2);
    require(features == std::vector<mlp::V>{
        {4, 6, 3, 2, 2, 2, 0, 0, 0, 2, 0, 1, 0, 1, 2, 1},
        {4, 6, 3, 2, 2, 2, 0, 0, 1, 1, 1, 1, 0, 1, 2, 1}},
        "PE student features must use the full tool universe and supplied reference order");

    const P order{0, 3, 2, 4, 1};
    const Incumbent initial{order, Model(counterexample).iga(order)};
    for (auto algorithm : {Algorithm::PE, Algorithm::PI}) {
        const auto baseline = search(counterexample, algorithm, initial, Clock::now(), 2., 1., 10000);
        int decisions = 0;
        const auto alternative = search(counterexample, algorithm, initial, Clock::now(), 2., 1., 10000,
            [&](Engine& alternate) {
                alternate.pe_student_first = [&](const Model&, const P&, const P& remaining, int, int) {
                    ++decisions;
                    return remaining.back();
                };
                alternate.student_job = [&](const Model& model, const P& prefix) {
                    ++decisions;
                    return model.rest(prefix).back();
                };
            });
        require(decisions > 0 && alternative.status == "TREE_COMPLETE" &&
                baseline.status == "TREE_COMPLETE" && baseline.incumbent.upper == alternative.incumbent.upper,
                "Changing final branching must preserve the exact objective");
    }
}
