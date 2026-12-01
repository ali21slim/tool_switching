#include "instance.hpp"
#include "ktns.hpp"
#include <algorithm>
#include <iostream>
#include <numeric>
#include <random>
#include <sstream>
#include <stdexcept>

#ifndef FIXTURE_DIR
#define FIXTURE_DIR "tests/fixtures"
#endif

void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

// Independent magazine-state DP: no production cost function or eviction logic.
int magazine_oracle(const Instance& instance, const std::vector<int>& order) {
    auto bits = [](unsigned value) {
        int count = 0;
        while (value) { count += value & 1U; value >>= 1U; }
        return count;
    };
    std::vector<unsigned> magazines;
    for (unsigned mask = 0; mask < (1U << instance.m); ++mask)
        if (bits(mask) == instance.c) magazines.push_back(mask);
    std::vector<int> dp(magazines.size(), 0);
    for (int job : order) {
        unsigned required = 0;
        for (int t = 0; t < instance.m; ++t) if (instance.requirements[job][t]) required |= 1U << t;
        std::vector<int> next(magazines.size(), 1000000);
        for (std::size_t to = 0; to < magazines.size(); ++to) {
            if ((magazines[to] & required) != required) continue;
            for (std::size_t from = 0; from < magazines.size(); ++from)
                next[to] = std::min(next[to], dp[from] + bits(magazines[to] & ~magazines[from]));
        }
        dp = std::move(next);
    }
    return *std::min_element(dp.begin(), dp.end());
}

Instance random_instance(std::mt19937& rng, int max_n) {
    Instance instance;
    instance.n = 1 + static_cast<int>(rng() % max_n);
    instance.m = 1 + static_cast<int>(rng() % 6);
    instance.c = 1 + static_cast<int>(rng() % instance.m);
    instance.requirements.assign(instance.n, std::vector<int>(instance.m, 0));
    for (auto& row : instance.requirements) {
        std::vector<int> tools(instance.m);
        std::iota(tools.begin(), tools.end(), 0);
        std::shuffle(tools.begin(), tools.end(), rng);
        int count = static_cast<int>(rng() % (instance.c + 1));
        for (int i = 0; i < count; ++i) row[tools[i]] = 1;
    }
    return instance;
}

void test_ktns() {
    std::mt19937 rng(20261030);
    for (int k = 0; k < 300; ++k) {
        auto instance = random_instance(rng, 6);
        std::vector<int> order(instance.n);
        std::iota(order.begin(), order.end(), 0);
        std::shuffle(order.begin(), order.end(), rng);
        check(ktns_cost(instance, order) == magazine_oracle(instance, order), "KTNS disagrees with independent DP");
        order.resize(rng() % (order.size() + 1));
        check(ktns_cost(instance, order) == magazine_oracle(instance, order), "subsequence KTNS mismatch");
    }
    for (const char* name : {"zero_switch.ssp", "repeated_tools.ssp"}) {
        auto instance = load_instance(std::string(FIXTURE_DIR) + "/" + name);
        std::vector<int> order(instance.n);
        std::iota(order.begin(), order.end(), 0);
        check(ktns_cost(instance, order) == magazine_oracle(instance, order), "fixture KTNS mismatch");
    }
    bool rejected = false;
    try { load_instance(std::string(FIXTURE_DIR) + "/invalid_capacity.ssp"); }
    catch (const std::invalid_argument&) { rejected = true; }
    check(rejected, "invalid capacity accepted");
    for (const auto& text : std::vector<std::string>{
            "SSP1\n1 2 1\n1\n", "SSP1\n1 2 1\n2 0\n", "SSP1\n1 2 3\n0 0\n",
            "SSP1\n2 2 1\n0 0\n", "SSP1\n1 2 1\n0 0\nextra\n", "SSP1\n1 2 1\n0 0\n\n",
            "SSP1\n1 2 1\n0 0x\n"}) {
        rejected = false;
        try { std::istringstream stream(text); read_instance(stream); }
        catch (const std::invalid_argument&) { rejected = true; }
        check(rejected, "malformed canonical input accepted");
    }
    Instance all{1, 3, 3, {{1, 1, 1}}};
    check(ktns_cost(all, {0}) == 0 && ktns_cost(all, {}) == 0, "one-job/all-tools cost");
    Instance empty{2, 2, 1, {{0, 0}, {0, 0}}};
    check(ktns_cost(empty, {0, 1}) == 0, "empty requirements cost");
    Instance one_slot{3, 2, 1, {{1, 0}, {0, 1}, {1, 0}}};
    check(ktns_cost(one_slot, {0, 1, 2}) == 2 && magazine_oracle(one_slot, {0, 1, 2}) == 2,
          "capacity-one insertion cost");
    for (const auto& order : std::vector<std::vector<int>>{{0, 0}, {-1}, {1}}) {
        rejected = false;
        try { ktns_cost(all, order); } catch (const std::invalid_argument&) { rejected = true; }
        check(rejected, "invalid subsequence accepted");
    }
    std::cout << "KTNS: 300 seeded cases plus subsequences, fixtures, validation passed\n";
}

