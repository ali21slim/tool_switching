#include "enriched_hgs.hpp"

using namespace ssp_router;
using namespace ssp_router::hgs;

void require(bool condition, const char* description) {
    if (!condition) throw std::logic_error(description);
}

bool permutation(P jobs) {
    std::sort(jobs.begin(), jobs.end());
    for (std::size_t i = 0; i < jobs.size(); ++i) {
        if (jobs[i] != static_cast<int>(i)) return false;
    }
    return true;
}

void iga_tests() {
    std::mt19937 random(170);
    for (int sample = 0; sample < 72; ++sample) {
        const int n = 3 + sample % 8, m = 4 + sample % 7, c = 1 + sample % (m - 1);
        Instance instance{n, m, c, std::vector<P>(n, P(m))};
        P tools(m), order(n);
        std::iota(tools.begin(), tools.end(), 0);
        std::iota(order.begin(), order.end(), 0);
        for (auto& job : instance.requirements) {
            std::shuffle(tools.begin(), tools.end(), random);
            const int count = 1 + random() % c;
            for (int k = 0; k < count; ++k) job[tools[k]] = 1;
        }
        Model model(instance);
        for (int trial = 0; trial < 12; ++trial) {
            std::shuffle(order.begin(), order.end(), random);
            std::vector<S> partial;
            const int iga = model.iga(order, &partial);
            const auto [ktns, full] = model.ktns(order);
            require(static_cast<int>(partial.size()) == n, "IGA trace has wrong number of columns");
            require(iga == model.iga(order) && iga == ktns, "IGA scalar differs from KTNS");
            int counted = 0;
            for (int k = 0; k < n; ++k) {
                require(subset(model.tools[order[k]], partial[k]) && sz(partial[k]) <= c,
                        "IGA trace omits required tools or exceeds capacity");
                if (k) counted += sz(minus(full[k], full[k - 1]));
            }
            require(iga == counted, "Exact scalar differs from transitions in the independent full schedule");
        }
    }
    ZeroBlocks blocks(6, 3);
    const std::vector<S> columns{{0}, {1}, {2}, {0, 1}, {1}, {2}};
    // Tool 0 has a length-two block, tool 1 a length-one block and tool 2 a length-two block.
    require(std::abs(blocks.score(columns) - (2 * std::sqrt(2.L) + 1)) < 1e-12L, "Wrong 0-block objective");
    require(blocks.score({{0}, {0}, {}, {}, {}, {1}}) == 0., "Leading and trailing zeros are not 0-blocks");
}

void operators_and_population() {
    const P a{0, 1, 2, 3, 4}, b{4, 1, 3, 0, 2};
    require(order_crossover(a, b, 1, 2) == P{3, 1, 2, 0, 4}, "Unexpected ordered crossover");
    for (int i = 0; i < 5; ++i) {
        for (int j = i + 1; j < 5; ++j) {
            require(permutation(order_crossover(a, b, i, j)), "OX lost a job");
            for (const auto kind : {Neighborhood::Reverse, Neighborhood::Relocate, Neighborhood::Swap}) {
                auto copy = a;
                move(copy, kind, i, j);
                require(permutation(copy), "Neighborhood move lost a job");
            }
        }
    }
    require(broken_pairs(signature(a), signature(P{4, 3, 2, 1, 0})) == 0, "Reversal shares every undirected edge");
    require(broken_pairs(signature(a), signature(b)) == 4, "Unexpected broken-pairs distance");
    Profile profile;
    Options options;
    Population population(options, profile);
    P order{0, 1, 2, 3, 4, 5};
    for (int i = 0; i < 60; ++i) {
        population.add(order, {i, 0.});
        std::next_permutation(order.begin(), order.end());
    }
    require(population.size() == 60, "Population did not fill the offspring batch");
    const auto before = population.rank();
    require(Population::tournament(0, 59, before) ==
            (before.fitness[0] <= before.fitness[59] ? 0 : 59), "Tournament did not compare biased fitness");
    population.select_survivors([] {});
    require(population.size() == 20, "Survivor population size is incorrect");
    for (int cost = 0; cost < 10; ++cost) {
        bool kept = false;
        for (int j = 0; j < population.size(); ++j) kept |= population[j].value.switches == cost;
        require(kept, "Survivor selection discarded an elite quality rank");
    }
    Options small{2, 2, 1, 1, 1, 42};
    Population duplicates(small, profile);
    duplicates.add(a, {0, 0.});
    duplicates.add(a, {1, 0.});
    duplicates.add(b, {2, 0.});
    require(duplicates.has_better_clone(1, duplicates.rank()), "Identical sequence was not marked as a clone");
    duplicates.select_survivors([] {});
    require(duplicates[1].order == b, "Clone should be removed before a unique individual");
}

void search_tests() {
    Model model(Instance{6, 5, 2, {{1, 1, 0, 0, 0}, {0, 0, 1, 1, 0}, {1, 0, 1, 0, 0},
                                   {0, 1, 0, 1, 0}, {0, 1, 0, 0, 1}, {0, 0, 1, 0, 1}}});
    const P identity{0, 1, 2, 3, 4, 5};
    const Incumbent seed{identity, model.iga(identity)};
    ZeroBlocks blocks(6, 5);
    const auto score = [&](const P& jobs) {
        std::vector<S> trace;
        return Score{model.iga(jobs, &trace), blocks.score(trace)};
    };
    Options options;
    options.no_improvement = 45;
    Solver local(model, options, [] {});
    auto order = identity;
    auto objective = score(order);
    for (const auto neighborhood : {Neighborhood::Reverse, Neighborhood::Relocate, Neighborhood::Swap}) {
        const auto before = objective;
        objective = local.exhaust(order, objective, neighborhood);
        require(!(before < objective) && permutation(order), "Local search worsened the objective");
        for (int from = 0; from < 6; ++from) {
            for (int to = neighborhood == Neighborhood::Relocate ? 0 : from + 1; to < 6; ++to) {
                if (from == to) continue;
                auto candidate = order;
                move(candidate, neighborhood, from, to);
                require(!(score(candidate) < objective), "Completed neighborhood retained an improving move");
            }
        }
    }
    Solver first(model, options, [] {}), second(model, options, [] {});
    const auto a = first.run(seed), b = second.run(seed);
    require(a.seed_injected && a.initial.switches == seed.upper && a.initial_population_size == 20,
            "HGS seed injection or initialization changed");
    require(a.full_population_size == 60 && a.survivor_population_size == 20, "HGS survivor batch never reached");
    require(a.best == b.best && a.value.switches == b.value.switches && a.value.zero_blocks == b.value.zero_blocks &&
            a.profile.offspring == b.profile.offspring && a.profile.iga_calls == b.profile.iga_calls,
            "Fixed seed did not reproduce HGS");
    ++options.seed;
    Solver other(model, options, [] {});
    const auto c = other.run(seed);
    for (const auto* result : {&a, &b, &c}) {
        require(permutation(result->best) && model.iga(result->best) == result->value.switches &&
                result->value.switches <= seed.upper, "HGS returned an invalid or worsening incumbent");
        require(result->profile.local_evaluations > 0 && result->profile.cache_hits > 0,
                "HGS search or evaluation caching was not exercised");
    }
}

int main() {
    iga_tests();
    operators_and_population();
    search_tests();
}
