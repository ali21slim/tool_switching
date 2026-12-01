#pragma once

// Independent implementation of the procedures in Mecler et al. Sections 3–4
// and the two HGS changes in Locatelli et al. Section 7.
#include "cbb.hpp"
#include <random>
#include <unordered_map>

namespace ssp_router::hgs {
struct Options {
    int population = 20, offspring_batch = 40, elite = 10, closest = 3;
    int no_improvement = 0;  // Zero selects the project default of 20n.
    unsigned seed = 42;

    void validate() const {
        if (population < 2 || offspring_batch < 1 || elite < 1 || elite > population ||
            closest < 1 || no_improvement < 0 || population > 1000 || offspring_batch > 1000) {
            throw std::invalid_argument("Invalid HGS population or termination parameters");
        }
    }
};

struct Profile {
    double iga = 0., zero_blocks = 0., local_search = 0., crossover = 0., diversity = 0., survivors = 0.;
    U64 iga_calls = 0, local_evaluations = 0, accepted_moves = 0, cache_hits = 0, offspring = 0;
};

struct Timer {
    double& total;
    Clock::time_point began = Clock::now();
    ~Timer() { total += elapsed(began); }
};

struct Score {
    int switches = std::numeric_limits<int>::max();
    long double zero_blocks = std::numeric_limits<long double>::infinity();
    bool operator<(const Score& other) const {
        return std::tie(switches, zero_blocks) < std::tie(other.switches, other.zero_blocks);
    }
};

// The reusable work arrays count bounded runs of zeros in the IGA partial trace.
class ZeroBlocks {
    P last, lengths;
    std::vector<long double> square_roots;
public:
    ZeroBlocks(int jobs, int tools) : last(tools), lengths(jobs), square_roots(jobs) {
        for (int k = 1; k < jobs; ++k) square_roots[k] = std::sqrt(static_cast<long double>(k));
    }

    long double score(const std::vector<S>& columns) {
        std::fill(last.begin(), last.end(), -1);
        std::fill(lengths.begin(), lengths.end(), 0);
        for (int position = 0; position < static_cast<int>(columns.size()); ++position) {
            for (const int tool : columns[position]) {
                const int prior = last[tool];
                if (prior >= 0 && position > prior + 1) ++lengths[position - prior - 1];
                last[tool] = position;
            }
        }
        long double objective = 0.;
        for (std::size_t k = 1; k < lengths.size(); ++k) objective += lengths[k] * square_roots[k];
        return objective;
    }
};

using Edges = std::vector<U64>;
inline Edges signature(const P& order) {
    Edges edges;
    edges.reserve(order.size());
    for (std::size_t i = 1; i < order.size(); ++i) {
        const int a = order[i - 1], b = order[i];
        edges.push_back(U64(std::min(a, b)) * order.size() + std::max(a, b));
    }
    std::sort(edges.begin(), edges.end());
    return edges;
}

inline int broken_pairs(const Edges& left, const Edges& right) {
    std::size_t a = 0, b = 0;
    int common = 0;
    while (a < left.size() && b < right.size()) {
        if (left[a] == right[b]) { ++a; ++b; ++common; }
        else if (left[a] < right[b]) ++a;
        else ++b;
    }
    return static_cast<int>(left.size()) - common;
}

inline P order_crossover(const P& first, const P& second, int left, int right) {
    const int n = static_cast<int>(first.size());
    P child(n, -1);
    std::vector<bool> present(n);
    for (int k = left; k <= right; ++k) {
        child[k] = first[k];
        present[first[k]] = true;
    }
    int target = (right + 1) % n;
    for (int step = 1; step <= n; ++step) {
        const int job = second[(right + step) % n];
        if (!present[job]) {
            child[target] = job;
            target = (target + 1) % n;
        }
    }
    return child;
}

enum class Neighborhood { Reverse, Relocate, Swap };

inline void move(P& order, Neighborhood kind, int from, int to) {
    switch (kind) {
        case Neighborhood::Reverse:
            std::reverse(order.begin() + from, order.begin() + to + 1);
            break;
        case Neighborhood::Relocate:
            if (from < to) std::rotate(order.begin() + from, order.begin() + from + 1, order.begin() + to + 1);
            else std::rotate(order.begin() + to, order.begin() + from, order.begin() + from + 1);
            break;
        case Neighborhood::Swap:
            std::swap(order[from], order[to]);
            break;
    }
}

struct PermutationHash {
    std::size_t operator()(const P& jobs) const {
        std::size_t hash = 0;
        for (const int job : jobs) hash ^= std::size_t(job + 1) + 0x9e3779b9u + (hash << 6) + (hash >> 2);
        return hash;
    }
};

struct Individual {
    P order;
    Score value;
    Edges edges;
    U64 serial;
};

struct Ranks {
    P by_quality;
    std::vector<int> quality_rank;
    std::vector<std::int64_t> fitness;
};

class Population {
    std::vector<Individual> items;
    std::vector<P> distances;
    U64 serial = 0;
    const Options& options;
    Profile& profile;

public:
    Population(const Options& config, Profile& stats) : options(config), profile(stats) {}
    int size() const { return static_cast<int>(items.size()); }
    const Individual& operator[](int index) const { return items[index]; }

    void add(P order, Score score) {
        Timer timing{profile.diversity};
        auto edges = signature(order);
        P row;
        for (int k = 0; k < size(); ++k) {
            const int distance = broken_pairs(edges, items[k].edges);
            distances[k].push_back(distance);
            row.push_back(distance);
        }
        row.push_back(0);
        distances.push_back(std::move(row));
        items.push_back({std::move(order), score, std::move(edges), serial++});
    }

    Ranks rank() const {
        Timer timing{profile.diversity};
        const int count = size(), closest = std::min(options.closest, count - 1);
        Ranks ranks{P(count), std::vector<int>(count), std::vector<std::int64_t>(count)};
        std::iota(ranks.by_quality.begin(), ranks.by_quality.end(), 0);
        const auto quality = [&](int i) {
            const auto& item = items[i];
            return std::tie(item.value.switches, item.value.zero_blocks, item.order, item.serial);
        };
        std::sort(ranks.by_quality.begin(), ranks.by_quality.end(),
                  [&](int a, int b) { return quality(a) < quality(b); });
        P nearby, diversity(count);
        nearby.reserve(count);
        for (int i = 0; i < count; ++i) {
            ranks.quality_rank[ranks.by_quality[i]] = i;
            nearby = distances[i];
            nearby.erase(nearby.begin() + i);
            if (closest < static_cast<int>(nearby.size())) {
                std::nth_element(nearby.begin(), nearby.begin() + closest, nearby.end());
            }
            diversity[i] = std::accumulate(nearby.begin(), nearby.begin() + closest, 0);
        }
        P by_diversity = ranks.by_quality;
        std::stable_sort(by_diversity.begin(), by_diversity.end(),
                         [&](int a, int b) { return diversity[a] > diversity[b]; });
        for (int rank = 0; rank < count; ++rank) {
            const int i = by_diversity[rank];
            // Integer numerator of the published fitness. Denominator is common to every member.
            ranks.fitness[i] = ranks.quality_rank[i] * std::int64_t(count) +
                               rank * std::int64_t(count - options.elite);
        }
        return ranks;
    }

    static int tournament(int a, int b, const Ranks& ranks) {
        return std::tie(ranks.fitness[a], ranks.quality_rank[a]) <=
               std::tie(ranks.fitness[b], ranks.quality_rank[b]) ? a : b;
    }

    bool has_better_clone(int member, const Ranks& ranks) const {
        for (int j = 0; j < size(); ++j) {
            if (!distances[member][j] && ranks.quality_rank[j] < ranks.quality_rank[member]) return true;
        }
        return false;
    }

    Ranks select_survivors(const std::function<void()>& check) {
        Timer timing{profile.survivors};
        auto ranks = rank();
        while (size() > options.population) {
            check();
            int worst = -1;
            bool worst_clone = false;
            for (int i = 0; i < size(); ++i) {
                if (ranks.quality_rank[i] < options.elite) continue;
                const bool clone = has_better_clone(i, ranks);
                if (worst < 0 || std::tie(clone, ranks.fitness[i], ranks.quality_rank[i]) >
                                 std::tie(worst_clone, ranks.fitness[worst], ranks.quality_rank[worst])) {
                    worst = i;
                    worst_clone = clone;
                }
            }
            items.erase(items.begin() + worst);
            distances.erase(distances.begin() + worst);
            for (auto& row : distances) row.erase(row.begin() + worst);
            ranks = rank();
        }
        return ranks;
    }
};

struct Result {
    P best;
    Score value;
    Score initial;
    Profile profile;
    std::string status = "COMPLETE";
    double wall_seconds = 0.;
    int initial_population_size = 0, full_population_size = 0, survivor_population_size = 0;
    bool seed_injected = false;
};

class Solver {
    const Model& model;
    Options options;
    std::function<void()> check;
    std::mt19937 rng;
    ZeroBlocks zero_blocks;
    Result result;
    Population population;
    std::unordered_map<P, Score, PermutationHash> cache;
    std::vector<S> matrix;
    std::vector<std::pair<int, int>> moves;

    int draw(int count) { return std::uniform_int_distribution<int>(0, count - 1)(rng); }

    Score evaluate(const P& order) {
        check();
        const auto cached = cache.find(order);
        if (cached != cache.end()) {
            ++result.profile.cache_hits;
            return cached->second;
        }
        Score score;
        {
            Timer timing{result.profile.iga};
            score.switches = model.iga(order, &matrix);
            ++result.profile.iga_calls;
        }
        {
            Timer timing{result.profile.zero_blocks};
            score.zero_blocks = zero_blocks.score(matrix);
        }
        if (score < result.value) {
            result.best = order;
            result.value = score;
        }
        if (cache.size() < 50000) cache.emplace(order, score);
        return score;
    }

public:
    Solver(const Model& instance, Options config, std::function<void()> checkpoint)
        : model(instance), options(config), check(std::move(checkpoint)), rng(options.seed),
          zero_blocks(model.in.n, model.in.m), population(options, result.profile) {
        options.validate();
    }

    Score exhaust(P& order, Score score, Neighborhood kind) {
        const int n = static_cast<int>(order.size());
        P candidate(n);
        moves.clear();
        for (int a = 0; a < n; ++a) {
            for (int b = kind == Neighborhood::Relocate ? 0 : a + 1; b < n; ++b) {
                if (a != b) moves.emplace_back(a, b);
            }
        }
        for (;;) {
            check();
            bool improved = false;
            std::shuffle(moves.begin(), moves.end(), rng);
            for (const auto& [a, b] : moves) {
                candidate = order;
                move(candidate, kind, a, b);
                ++result.profile.local_evaluations;
                const Score value = evaluate(candidate);
                if (value < score) {
                    order.swap(candidate);
                    score = value;
                    ++result.profile.accepted_moves;
                    improved = true;
                    break;
                }
            }
            if (!improved) return score;
        }
    }

    Score local_search(P& order, Score score) {
        Timer timing{result.profile.local_search};
        for (const auto kind : {Neighborhood::Reverse, Neighborhood::Relocate, Neighborhood::Swap}) {
            score = exhaust(order, score, kind);
        }
        return score;
    }

    Result run(const Incumbent& incumbent) {
        const auto started = Clock::now();
        result.best = incumbent.order;
        result.value.switches = incumbent.upper;
        try {
            result.initial = evaluate(incumbent.order);
            if (result.initial.switches != incumbent.upper) throw std::logic_error("HGS seed objective mismatch");
            population.add(incumbent.order, result.initial);
            result.seed_injected = true;
            for (int i = 1; i < options.population; ++i) {
                P permutation(model.in.n);
                std::iota(permutation.begin(), permutation.end(), 0);
                std::shuffle(permutation.begin(), permutation.end(), rng);
                const auto score = local_search(permutation, evaluate(permutation));
                population.add(std::move(permutation), score);
            }
            result.initial_population_size = population.size();
            auto ranks = population.rank();
            const auto parents = [&]() {
                const int a = draw(population.size()), b = draw(population.size());
                return Population::tournament(a, b, ranks);
            };
            const std::int64_t limit = options.no_improvement ? options.no_improvement : 20LL * model.in.n;
            for (std::int64_t stale = 0; stale < limit;) {
                check();
                const Score before = result.value;
                const int p = parents(), q = parents();
                P child;
                {
                    Timer timing{result.profile.crossover};
                    const int n = model.in.n;
                    int left = draw(n), right = draw(std::max(1, n - 1));
                    if (n > 1 && right >= left) ++right;
                    if (left > right) std::swap(left, right);
                    child = order_crossover(population[p].order, population[q].order, left, right);
                }
                ++result.profile.offspring;
                const auto score = local_search(child, evaluate(child));
                population.add(std::move(child), score);
                if (population.size() == options.population + options.offspring_batch) {
                    result.full_population_size = population.size();
                    ranks = population.select_survivors(check);
                    result.survivor_population_size = population.size();
                } else {
                    ranks = population.rank();
                }
                stale = result.value < before ? 0 : stale + 1;
            }
        } catch (const Limit& error) {
            result.status = error.what();
        }
        result.wall_seconds = elapsed(started);
        return result;
    }
};
}
