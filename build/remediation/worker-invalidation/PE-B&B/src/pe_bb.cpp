#include "pe_bb.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <ctime>
#include <numeric>
#include <stdexcept>
#include <type_traits>
#include <utility>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace paper_ssp::pe {
namespace detail {
using Word = std::uint64_t;
using Bits = std::vector<Word>;
using Clock = std::chrono::steady_clock;
struct Stop { Status status; };

static double cpu_seconds() {
#ifdef _WIN32
    FILETIME creation, exit, kernel, user;
    if (!GetProcessTimes(GetCurrentProcess(), &creation, &exit, &kernel, &user)) return 0;
    const auto ticks = [](FILETIME time) {
        return (std::uint64_t(time.dwHighDateTime) << 32) | time.dwLowDateTime;
    };
    return (ticks(kernel) + ticks(user)) * 1e-7;
#elif defined(CLOCK_THREAD_CPUTIME_ID)
    timespec time{};
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &time) == 0) return time.tv_sec + time.tv_nsec * 1e-9;
    return double(std::clock()) / CLOCKS_PER_SEC;
#else
    return double(std::clock()) / CLOCKS_PER_SEC;
#endif
}

static std::uint64_t cpu_cycles() {
#ifdef _WIN32
    ULONG64 ticks = 0;
    if (QueryThreadCycleTime(GetCurrentThread(), &ticks)) return ticks;
#endif
    return 0;
}

static std::size_t words(int count) { return (std::size_t(count) + 63) / 64; }
static Word bit(int index) { return Word{1} << (index % 64); }

static int popcount(Word value) {
#if defined(__POPCNT__) || ((defined(__GNUC__) || defined(__clang__)) && defined(__aarch64__))
    return __builtin_popcountll(value);
#else
    value -= (value >> 1) & 0x5555555555555555ULL;
    value = (value & 0x3333333333333333ULL) + ((value >> 2) & 0x3333333333333333ULL);
    value = (value + (value >> 4)) & 0x0f0f0f0f0f0f0f0fULL;
    return static_cast<int>((value * 0x0101010101010101ULL) >> 56);
#endif
}

static int low_bit(Word value) {
#if defined(__GNUC__) || defined(__clang__)
    return __builtin_ctzll(value);
#else
    int index = 0;
    while ((value & 1) == 0) {
        ++index;
        value >>= 1;
    }
    return index;
#endif
}

struct Model {
    explicit Model(Instance input) : instance(std::move(input)) {
        instance.validate();
        tool_words = words(instance.m);
        masks.resize(std::size_t(instance.n) * tool_words);
        frequency.resize(instance.m);
        tools.resize(instance.n);
        offsets.reserve(instance.n);
        for (int size : {instance.n, instance.m, instance.c}) {
            for (unsigned shift = 0; shift < 32; shift += 8)
                hash_byte(static_cast<unsigned>(size) >> shift);
        }
        for (int j = 0; j < instance.n; ++j) {
            offsets.push_back(occurrences);
            for (int t = 0; t < instance.m; ++t) {
                const int required = instance.requirements[j][t];
                hash_byte(required);
                if (!required) continue;
                tools[j].push_back(t);
                masks[std::size_t(j) * tool_words + t / 64] |= bit(t);
                ++frequency[t];
                ++occurrences;
            }
        }
        root_bound = std::max(0, static_cast<int>(std::count_if(
            frequency.begin(), frequency.end(), [](int count) { return count != 0; })) - instance.c);
    }
    const Word* mask(int job) const { return masks.data() + std::size_t(job) * tool_words; }

    Instance instance;
    std::size_t tool_words = 0, occurrences = 0;
    Bits masks;
    std::vector<Sequence> tools;
    std::vector<int> frequency;
    std::vector<std::size_t> offsets;
    Objective root_bound = 0;
    Word fingerprint = 14695981039346656037ULL;

private:
    void hash_byte(unsigned value) {
        fingerprint = (fingerprint ^ (value & 255)) * 1099511628211ULL;
    }
};

static void validate_order(const Model& model, const Sequence& order, bool full) {
    const auto n = static_cast<std::size_t>(model.instance.n);
    if ((full && order.size() != n) || order.size() > n)
        throw std::invalid_argument("invalid job sequence length");
    std::vector<bool> seen(n);
    for (int job : order) {
        if (job < 0 || std::size_t(job) >= n || seen[job])
            throw std::invalid_argument("invalid or repeated job ID");
        seen[job] = true;
    }
}

class Workspace {
public:
    explicit Workspace(const Model& model)
        : model(model), use_positions(model.instance.n <= 64),
          remaining_counts(model.frequency), prefix_counts(use_positions ? 0 : model.instance.m),
          remaining_tools(model.tool_words), prefix_tools(model.tool_words),
          magazines(std::size_t(model.instance.n) * model.tool_words),
          positions(use_positions ? model.instance.m : 0),
          next(use_positions ? 0 : model.instance.m), after(use_positions ? 0 : model.occurrences),
          loaded(model.tool_words),
          suffix(model.tool_words) {
        for (int t = 0; t < model.instance.m; ++t)
            if (remaining_counts[t]) remaining_tools[t / 64] |= bit(t);
        victims.reserve(model.instance.c);
    }

    void push(int job, int position) {
        if (use_positions) {
            const Word position_bit = bit(position);
            for (int t : model.tools[job]) {
                if (!positions[t]) prefix_tools[t / 64] |= bit(t);
                positions[t] |= position_bit;
                if (--remaining_counts[t] == 0) remaining_tools[t / 64] ^= bit(t);
            }
            return;
        }
        for (int t : model.tools[job]) {
            if (++prefix_counts[t] == 1) prefix_tools[t / 64] |= bit(t);
            if (--remaining_counts[t] == 0) remaining_tools[t / 64] ^= bit(t);
        }
    }

    void pop(int job, int position) {
        if (use_positions) {
            const Word position_bit = bit(position);
            for (int t : model.tools[job]) {
                positions[t] ^= position_bit;
                if (!positions[t]) prefix_tools[t / 64] ^= bit(t);
                if (++remaining_counts[t] == 1) remaining_tools[t / 64] |= bit(t);
            }
            return;
        }
        for (int t : model.tools[job]) {
            if (--prefix_counts[t] == 0) prefix_tools[t / 64] ^= bit(t);
            if (++remaining_counts[t] == 1) remaining_tools[t / 64] |= bit(t);
        }
    }

    // Evaluate the initial witness while the traversal workspace is empty.
    Objective witness_cost(const Sequence& order) {
        const int length = static_cast<int>(order.size());
        for (int p = 0; p < length; ++p) push(order[p], p);
        const Objective cost = ktns(order);
        for (int p = length - 1; p >= 0; --p) pop(order[p], p);
        return cost;
    }

    Objective ktns(const Sequence& prefix) {
        if (prefix.empty()) return 0;
        distinct = 0;
        for (Word w : prefix_tools) distinct += popcount(w);
        shared_magazine = distinct <= model.instance.c;
        if (shared_magazine) {
            // KTNS preloads every used tool when they fit. Its unused fillers
            // have equal next use and are selected by increasing tool ID.
            std::copy(prefix_tools.begin(), prefix_tools.end(), magazines.begin());
            int free = model.instance.c - distinct;
            for (std::size_t w = 0; free; ++w) {
                for (Word fillers = ~prefix_tools[w]; fillers && free; fillers &= fillers - 1) {
                    magazines[w] |= Word{1} << low_bit(fillers);
                    --free;
                }
            }
            return 0;
        }
        if (use_positions) return ktns_schedule<true>(prefix);
        return ktns_schedule<false>(prefix);
    }

private:
    template<bool WithPositions>
    Objective ktns_schedule(const Sequence& prefix) {
        const int length = static_cast<int>(prefix.size());
        if constexpr (!WithPositions) {
            std::fill(next.begin(), next.end(), length);
            for (int p = length - 1; p >= 0; --p) {
                const int job = prefix[p];
                auto slot = model.offsets[job];
                for (int t : model.tools[job]) {
                    after[slot++] = next[t];
                    next[t] = p;
                }
            }
        }

        // Free initial loading in (first use, tool ID) order, then unused fillers.
        std::fill(loaded.begin(), loaded.end(), 0);
        int free = model.instance.c;
        for (int p = 0; p < length && free; ++p) {
            for (int t : model.tools[prefix[p]]) {
                if constexpr (WithPositions) {
                    if (positions[t] & (bit(p) - 1)) continue;
                } else {
                    if (next[t] != p) continue;
                }
                loaded[t / 64] |= bit(t);
                if (--free == 0) break;
            }
        }
        for (int t = 0; free; ++t) {
            if constexpr (WithPositions) {
                if (positions[t]) continue;
            } else {
                if (next[t] != length) continue;
            }
            loaded[t / 64] |= bit(t);
            --free;
        }

        Objective cost = 0;
        for (int p = 0; p < length; ++p) {
            const int job = prefix[p];
            const Word* required = model.mask(job);
            int missing = 0;
            for (std::size_t w = 0; w < model.tool_words; ++w)
                missing += popcount(required[w] & ~loaded[w]);

            if constexpr (!WithPositions) {
                auto slot = model.offsets[job];
                for (int t : model.tools[job]) next[t] = after[slot++];
            }

            if (missing) {
                // Discard the current and earlier occurrences. The first
                // remaining bit encodes the next-use priority directly.
                const Word future = WithPositions ? (~Word{0} << p) << 1 : 0;
                const auto priority = [&](int tool) -> Word {
                    if constexpr (WithPositions) {
                        const Word uses = positions[tool] & future;
                        return uses ? uses & (Word{0} - uses) : ~Word{0};
                    } else {
                        return next[tool];
                    }
                };
                const auto later = [&](int left, int right) {
                    const Word a = priority(left), b = priority(right);
                    return a != b ? a > b : left > right;
                };
                auto for_each_candidate = [&](auto visit) {
                    for (std::size_t w = 0; w < model.tool_words; ++w) {
                        for (Word candidates = loaded[w] & ~required[w]; candidates;
                             candidates &= candidates - 1)
                            visit(static_cast<int>(w * 64) + low_bit(candidates));
                    }
                };
                if (missing == 1) {
                    int victim = -1;
                    Word worst = 0;
                    for_each_candidate([&](int t) {
                        const Word candidate = priority(t);
                        if (victim < 0 || candidate > worst || (candidate == worst && t > victim)) {
                            victim = t;
                            worst = candidate;
                        }
                    });
                    loaded[victim / 64] ^= bit(victim);
                } else {
                    victims.clear();
                    for_each_candidate([&](int t) { victims.push_back(t); });
                    if (missing < static_cast<int>(victims.size()))
                        std::nth_element(victims.begin(), victims.begin() + missing, victims.end(), later);
                    for (int k = 0; k < missing; ++k) {
                        const int victim = victims[k];
                        loaded[victim / 64] ^= bit(victim);
                    }
                }
                cost += missing;
                for (std::size_t w = 0; w < model.tool_words; ++w) loaded[w] |= required[w];
            }
            std::copy(loaded.begin(), loaded.end(), magazines.data() + p * model.tool_words);
        }
        return cost;
    }

public:
    Objective l4(const Sequence& prefix, Objective cost) const {
        if (prefix.empty()) return model.root_bound;
        const Word* last = model.mask(prefix.back());
        int active = 0, overlap = 0;
        for (std::size_t w = 0; w < model.tool_words; ++w) {
            const Word a = last[w] | remaining_tools[w];
            active += popcount(a);
            overlap += popcount(prefix_tools[w] & a);
        }
        const int capacity = model.instance.c;
        const int s = overlap + std::max(capacity - distinct, 0);
        return cost + active - std::min(capacity, s);
    }

    bool dominance5(const Sequence& prefix) const {
        const auto l = prefix.size();
        if (l < 2 || prefix[l - 2] <= prefix[l - 1]) return false;
        const Word* before = magazine(l - 2);
        return std::equal(before, before + model.tool_words, magazine(l - 1));
    }

    std::optional<std::size_t> dominance6(const Sequence& prefix) {
        if (prefix.size() < 2) return {};
        std::fill(suffix.begin(), suffix.end(), 0);
        // right is the paper's p - 1. Include the right job in its suffix.
        for (std::size_t right = prefix.size() - 1; right > 0; --right) {
            const Word* current = model.mask(prefix[right]);
            for (std::size_t w = 0; w < model.tool_words; ++w) suffix[w] |= current[w];
            const int left_job = prefix[right - 1];
            if (left_job <= prefix[right]) continue;
            const Word* previous = model.mask(left_job);
            const Word* current_magazine = magazine(right);
            std::size_t w = 0;
            for (; w < model.tool_words; ++w)
                if (previous[w] & ~(current_magazine[w] & suffix[w])) break;
            if (w == model.tool_words) return right;
        }
        return {};
    }

    Sequence magazine_tools(std::size_t p) const {
        Sequence tools;
        tools.reserve(model.instance.c);
        for (std::size_t w = 0; w < model.tool_words; ++w)
            for (Word bits = magazine(p)[w]; bits; bits &= bits - 1)
                tools.push_back(static_cast<int>(w * 64) + low_bit(bits));
        return tools;
    }

    CandidateFeatures features(const Snapshot& state) const {
        const auto& in = model.instance;
        const auto& prefix = state.prefix();
        const auto& remaining = state.remaining();
        const auto* last = prefix.empty() ? nullptr : model.mask(prefix.back());
        const auto* current = prefix.empty() ? nullptr : magazine(prefix.size() - 1);
        CandidateFeatures rows;
        rows.reserve(remaining.size());
        for (std::size_t rank = 0; rank < remaining.size(); ++rank) {
            const int job = remaining[rank];
            const auto* required = model.mask(job);
            int last_overlap = 0, prefix_overlap = 0, magazine_overlap = 0;
            for (std::size_t w = 0; w < model.tool_words; ++w) {
                if (last) last_overlap += popcount(required[w] & last[w]);
                prefix_overlap += popcount(required[w] & prefix_tools[w]);
                if (current) magazine_overlap += popcount(required[w] & current[w]);
            }
            Objective shared_uses = 0;
            for (int tool : model.tools[job]) shared_uses += remaining_counts[tool] - 1;
            const int cardinality = static_cast<int>(model.tools[job].size());
            rows.push_back({in.n, in.m, in.c, static_cast<int>(prefix.size()),
                static_cast<int>(remaining.size()), cardinality, last_overlap, prefix_overlap,
                magazine_overlap, cardinality - magazine_overlap, static_cast<int>(rank), shared_uses,
                state.prefix_objective(), state.lower_bound(), state.incumbent().objective, model.root_bound});
        }
        return rows;
    }

private:
    const Word* magazine(std::size_t p) const {
        return magazines.data() + (shared_magazine ? 0 : p * model.tool_words);
    }

    const Model& model;
    const bool use_positions;
    std::vector<int> remaining_counts, prefix_counts;
    Bits remaining_tools, prefix_tools, magazines;
    Bits positions;
    std::vector<int> next, after;
    Bits loaded, suffix;
    Sequence victims;
    int distinct = 0;
    bool shared_magazine = false;
};

class Search {
public:
    Search(std::shared_ptr<const Model> input, const Options& options, Clock::time_point start)
        : model(std::move(input)), work(*model), options(options), start(start),
          remaining_ranks(words(model->instance.n)), rank(model->instance.n),
          order_seen(options.child_order ? model->instance.n : 0) {
        prefix.reserve(model->instance.n);
    }

    Result run(const std::optional<Incumbent>& initial, const Snapshot* parent = nullptr,
               const Sequence* replay_order = nullptr) {
        try {
            if (!std::isfinite(options.limits.seconds) || options.limits.seconds < 0)
                throw std::invalid_argument("seconds must be finite and nonnegative");
            if (parent) {
                result.best = parent->incumbent();
                reference = parent->reference_order();
                order_seen.resize(rank.size());
                if (replay_order) validate_children(*replay_order, parent->remaining());
            } else if (initial) {
                validate_order(*model, initial->sequence, true);
                if (work.witness_cost(initial->sequence) != initial->objective)
                    throw std::invalid_argument("incumbent objective does not match its sequence");
                result.best = *initial;
                reference = initial->sequence;
            } else {
                reference.resize(model->instance.n);
                std::iota(reference.begin(), reference.end(), 0);
                result.best = {reference, work.witness_cost(reference)};
            }
            for (int k = 0; k < model->instance.n; ++k) {
                rank[reference[k]] = k;
                remaining_ranks[k / 64] |= bit(k);
            }
            if (parent)
                for (int job : parent->prefix()) push(job);

            dfs(replay_order);
            // Observe a stop even if it arrived during the last node's evaluation.
            check_stop();
            if (!parent && work.witness_cost(result.best.sequence) != result.best.objective)
                throw std::logic_error("final PE incumbent objective mismatch");
            result.status = parent ? Status::SubtreeComplete : Status::Proven;
            result.optimality_proven = !parent;
        } catch (const Stop& stop) {
            result.status = stop.status;
        } catch (const std::bad_alloc&) {
            result.error = "MEMORY_LIMIT";
        } catch (const std::exception& error) {
            result.error = error.what();
        } catch (...) {
            result.error = "unexpected PE search error";
        }
        result.elapsed_wall_s = elapsed();
        return std::move(result);
    }

    void prepare_parent(const Snapshot& parent) {
        prepared = model->instance.n <= 64 && model->instance.m <= 64;
        reference = parent.reference_order();
        for (int k = 0; k < model->instance.n; ++k) {
            rank[reference[k]] = k;
            remaining_ranks[k / 64] |= bit(k);
        }
        for (int job : parent.prefix()) push(job);
    }

    Result replay_prepared(const Snapshot& parent, int first, Clock::time_point begun) {
        start = begun;
        result = {};
        result.best = parent.incumbent();
        try {
            check_stop();
            if (!options.limits.nodes) throw Stop{Status::NodeLimit};
            // The saved parent already passed KTNS, L4 and dominance with
            // this incumbent. Its visit and branch still count.
            ++result.search_nodes;
            ++result.branched_nodes;
            if (options.on_visit) options.on_visit(prefix);
            const auto visit = [&](int job) {
                push(job);
                dfs();
                pop(job);
            };
            visit(first);
            for (int job : parent.remaining())
                if (job != first) visit(job);
            check_stop();
            result.status = Status::SubtreeComplete;
        } catch (const Stop& stop) {
            // An interrupted vector ends immediately. Its workspace is discarded.
            result.status = stop.status;
        }
        result.elapsed_wall_s = elapsed();
        return std::move(result);
    }

private:
    double elapsed() const { return std::chrono::duration<double>(Clock::now() - start).count(); }

    void check_stop() const {
        if (options.limits.stop_requested && options.limits.stop_requested()) throw Stop{Status::Cancelled};
        const auto origin = options.limits.invocation_start.value_or(start);
        if (std::chrono::duration<double>(Clock::now() - origin).count() >= options.limits.seconds)
            throw Stop{Status::TimeLimit};
    }

    template<class Fn>
    auto measure(double& seconds, Fn&& call) {
        if (!options.profile) return call();
        const auto begin = Clock::now();
        if constexpr (std::is_void_v<decltype(call())>) {
            call();
            seconds += std::chrono::duration<double>(Clock::now() - begin).count();
        } else {
            auto value = call();
            seconds += std::chrono::duration<double>(Clock::now() - begin).count();
            return value;
        }
    }

    void push(int job) {
        work.push(job, static_cast<int>(prefix.size()));
        prefix.push_back(job);
        remaining_ranks[rank[job] / 64] ^= bit(rank[job]);
    }

    void pop(int job) {
        remaining_ranks[rank[job] / 64] ^= bit(rank[job]);
        prefix.pop_back();
        work.pop(job, static_cast<int>(prefix.size()));
    }

    template<class Visit>
    void for_each_remaining(Visit visit) const {
        for (std::size_t w = 0; w < remaining_ranks.size(); ++w)
            for (Word bits = remaining_ranks[w]; bits; bits &= bits - 1)
                visit(reference[w * 64 + low_bit(bits)]);
    }

    Snapshot snapshot(Objective cost, Objective bound) {
        Snapshot state;
        state.model_ = model;
        state.prefix_ = prefix;
        state.remaining_.reserve(reference.size() - prefix.size());
        for_each_remaining([&](int job) { state.remaining_.push_back(job); });
        state.reference_order_ = reference;
        state.incumbent_ = result.best;
        state.dominance_ = options.dominance;
        state.prefix_objective_ = cost;
        state.lower_bound_ = bound;
        state.visit_index_ = result.search_nodes;
        ++result.profile.snapshots;
        return state;
    }

    void validate_children(const Sequence& order, const Sequence& expected) {
        if (order.size() != expected.size()) throw std::invalid_argument("child order must cover all remaining jobs");
        for (int job : expected) order_seen[job] = true;
        for (int job : order) {
            if (job < 0 || std::size_t(job) >= rank.size() || !order_seen[job])
                throw std::invalid_argument("child order contains an invalid or repeated job");
            order_seen[job] = false;
        }
    }

    void dfs(const Sequence* replay_order = nullptr) {
        // Completed replays still check at exit. Sampling the clock in small
        // batches removes a system call from most nodes of the teacher hot path.
        if (!prepared || (result.search_nodes & 15) == 0) check_stop();
        if (result.search_nodes == options.limits.nodes) throw Stop{Status::NodeLimit};
        ++result.search_nodes;
        if (options.on_visit) options.on_visit(prefix);

        const Objective cost = measure(result.profile.ktns_s, [&] { return work.ktns(prefix); });
        if (prefix.size() == reference.size()) {
            ++result.leaves;
            if (cost < result.best.objective) {
                result.best.sequence = prefix;
                result.best.objective = cost;
                ++result.incumbent_updates;
            }
            return;
        }

        const Objective bound = measure(result.profile.bound_s, [&] { return work.l4(prefix, cost); });
        if (bound >= result.best.objective) {
            ++result.bound_prunes;
            return;
        }

        const int dominated = measure(result.profile.dominance_s, [&] {
            if (options.dominance.proposition5 && work.dominance5(prefix)) return 5;
            if (options.dominance.proposition6 && work.dominance6(prefix)) return 6;
            return 0;
        });
        if (dominated == 5) {
            ++result.dominance5_prunes;
            return;
        }
        if (dominated == 6) {
            ++result.dominance6_prunes;
            return;
        }

        ++result.branched_nodes;
        auto visit_child = [&](int job) {
            measure(result.profile.state_s, [&] { push(job); });
            dfs();
            measure(result.profile.state_s, [&] { pop(job); });
        };

        const bool capture = options.on_snapshot && result.search_nodes > options.capture_after_visit &&
            (!options.capture_if || options.capture_if(prefix));
        if (capture || options.child_order) {
            const auto begin = options.profile_snapshots ? Clock::now() : Clock::time_point{};
            const auto state = measure(result.profile.snapshot_s, [&] { return snapshot(cost, bound); });
            if (capture) options.on_snapshot(state);
            if (options.profile_snapshots && !options.profile)
                result.profile.snapshot_s += std::chrono::duration<double>(Clock::now() - begin).count();
            if (options.child_order) {
                const Sequence order = options.child_order(state);
                validate_children(order, state.remaining());
                for (int job : order) visit_child(job);
                return;
            }
        }
        if (replay_order) {
            for (int job : *replay_order) visit_child(job);
        } else {
            for_each_remaining(visit_child);
        }
    }

    std::shared_ptr<const Model> model;
    Workspace work;
    const Options& options;
    Clock::time_point start;
    Bits remaining_ranks;
    Sequence rank, prefix, reference;
    std::vector<bool> order_seen;
    Result result;
    bool prepared = false;
};
} // namespace detail

const char* status_name(Status status) {
    switch (status) {
        case Status::Proven: return "PROVEN";
        case Status::SubtreeComplete: return "SUBTREE_COMPLETE";
        case Status::TimeLimit: return "TIME_LIMIT";
        case Status::NodeLimit: return "NODE_LIMIT";
        case Status::Cancelled: return "CANCELLED";
        case Status::Error: return "ERROR";
    }
    return "ERROR";
}

std::uint64_t Snapshot::instance_fingerprint() const { return model_->fingerprint; }
const Instance& Snapshot::instance() const { return model_->instance; }

Solver::Solver(Instance instance) : model_(std::make_shared<detail::Model>(std::move(instance))) {}

PrefixEvaluation Solver::evaluate_prefix(const Sequence& prefix) const {
    detail::validate_order(*model_, prefix, false);
    detail::Workspace work(*model_);
    for (std::size_t p = 0; p < prefix.size(); ++p)
        work.push(prefix[p], static_cast<int>(p));
    PrefixEvaluation result;
    result.objective = work.ktns(prefix);
    result.l4 = work.l4(prefix, result.objective);
    result.dominance5 = work.dominance5(prefix);
    result.dominance6_right = work.dominance6(prefix);
    result.magazines.reserve(prefix.size());
    for (std::size_t p = 0; p < prefix.size(); ++p)
        result.magazines.push_back(work.magazine_tools(p));
    return result;
}

Result Solver::solve(const Options& options, const std::optional<Incumbent>& initial) const {
    const auto start = detail::Clock::now();
    return detail::Search(model_, options, start).run(initial);
}

Result Solver::resume(const Snapshot& parent, const Sequence& child_order,
                      const Limits& limits, bool profile,
                      const std::function<void(const Sequence&)>& on_visit) const {
    return replay(parent, &child_order, limits, profile, on_visit);
}

Result Solver::continue_parent(const Snapshot& parent, const Limits& limits,
                               const std::function<void(const Sequence&)>& on_visit) const {
    return replay(parent, nullptr, limits, false, on_visit);
}

Result Solver::replay(const Snapshot& parent, const Sequence* order, const Limits& limits,
                      bool profile, const std::function<void(const Sequence&)>& on_visit) const {
    const auto start = detail::Clock::now();
    if (!parent.model_) {
        Result result;
        result.error = "invalid snapshot";
        return result;
    }
    const auto& original = parent.instance();
    const auto& here = model_->instance;
    if (parent.model_ != model_ &&
        (parent.instance_fingerprint() != model_->fingerprint || original.n != here.n ||
         original.m != here.m || original.c != here.c || original.requirements != here.requirements)) {
        Result result;
        result.error = "snapshot belongs to a different instance";
        return result;
    }
    Options options;
    options.limits = limits;
    options.dominance = parent.dominance();
    options.profile = profile;
    options.on_visit = on_visit;
    return detail::Search(model_, options, start).run({}, &parent, order);
}

Snapshot Solver::restore(const Sequence& prefix, const Incumbent& incumbent,
                         const Sequence& reference, Dominance dominance,
                         CandidateFeatures* features, double* feature_s) const {
    detail::validate_order(*model_, prefix, false);
    detail::validate_order(*model_, incumbent.sequence, true);
    detail::validate_order(*model_, reference, true);
    // Once the root lower bound is met, no reachable node is ready to branch.
    if (incumbent.objective <= model_->root_bound)
        throw std::invalid_argument("incumbent already meets the root bound");
    detail::Workspace work(*model_);
    if (work.witness_cost(incumbent.sequence) != incumbent.objective)
        throw std::invalid_argument("incumbent objective does not match its sequence");
    std::vector<bool> used(model_->instance.n);
    for (std::size_t i = 0; i < prefix.size(); ++i) {
        used[prefix[i]] = true;
        work.push(prefix[i], static_cast<int>(i));
    }
    Snapshot state;
    state.model_ = model_;
    state.prefix_ = prefix;
    state.incumbent_ = incumbent;
    state.reference_order_ = reference;
    state.dominance_ = dominance;
    state.remaining_.reserve(reference.size() - prefix.size());
    for (int job : reference)
        if (!used[job]) state.remaining_.push_back(job);
    if (state.remaining_.size() < 2) throw std::invalid_argument("parent has fewer than two choices");
    state.prefix_objective_ = work.ktns(prefix);
    state.lower_bound_ = work.l4(prefix, state.prefix_objective_);
    if (state.lower_bound_ >= incumbent.objective ||
        (dominance.proposition5 && work.dominance5(prefix)) ||
        (dominance.proposition6 && work.dominance6(prefix)))
        throw std::invalid_argument("parent is pruned");
    if (features) {
        const auto begun = feature_s ? detail::Clock::now() : detail::Clock::time_point{};
        *features = work.features(state);
        if (feature_s) *feature_s = std::chrono::duration<double>(detail::Clock::now() - begun).count();
    }
    return state;
}

CandidateFeatures Solver::candidate_features(const Snapshot& parent) const {
    if (parent.model_ != model_) throw std::invalid_argument("snapshot model mismatch");
    const auto& prefix = parent.prefix();
    detail::Workspace work(*model_);
    for (std::size_t i = 0; i < prefix.size(); ++i)
        work.push(prefix[i], static_cast<int>(i));
    if (!prefix.empty()) work.ktns(prefix);
    return work.features(parent);
}

VectorReplay Solver::depth1(const Snapshot& parent, const Limits& vector_limits,
                           double candidate_seconds, const Sequence& trial_order,
                           bool reuse_workspace,
                           const std::function<void(const Sequence&)>& on_visit) const {
    using detail::Clock;
    const auto start = Clock::now();
    const auto cpu = detail::cpu_seconds();
    const auto cycles = detail::cpu_cycles();
    if (parent.model_ != model_ || parent.remaining().size() < 2 ||
        !std::isfinite(vector_limits.seconds) || vector_limits.seconds < 0 ||
        !std::isfinite(candidate_seconds) || candidate_seconds < 0)
        throw std::invalid_argument("invalid depth-1 parent or limits");
    const auto& trials = trial_order.empty() ? parent.remaining() : trial_order;
    if (!trial_order.empty() && !std::is_permutation(trials.begin(), trials.end(),
                             parent.remaining().begin(), parent.remaining().end()))
        throw std::invalid_argument("trial order must cover all remaining jobs");
    const auto elapsed = [&] { return std::chrono::duration<double>(Clock::now() - start).count(); };
    VectorReplay vector;
    vector.trials.reserve(trials.size());
    Options options;
    options.dominance = parent.dominance();
    options.limits = vector_limits;
    options.on_visit = on_visit;
    std::optional<detail::Search> search;
    if (reuse_workspace) {
        search.emplace(model_, options, start);
        search->prepare_parent(parent);
    }
    for (int job : trials) {
        const auto begun = Clock::now();
        const auto remaining_seconds = std::max(0., vector_limits.seconds - elapsed());
        const bool vector_limited = remaining_seconds <= candidate_seconds;
        options.limits.seconds = std::min(candidate_seconds, remaining_seconds);
        Result result;
        if (search) {
            result = search->replay_prepared(parent, job, begun);
        } else {
            Sequence order{job};
            for (int other : parent.remaining())
                if (other != job) order.push_back(other);
            result = detail::Search(model_, options, begun).run({}, &parent, &order);
        }
        const bool complete = result.status == Status::SubtreeComplete;
        vector.trials.push_back({job, std::move(result), vector_limited});
        if (!complete) break;
    }
    vector.elapsed_wall_s = elapsed();
    vector.search_cpu_s = detail::cpu_seconds() - cpu;
    const auto end_cycles = detail::cpu_cycles();
    if (cycles && end_cycles >= cycles) vector.search_cpu_cycles = end_cycles - cycles;
    return vector;
}
} // namespace paper_ssp::pe
