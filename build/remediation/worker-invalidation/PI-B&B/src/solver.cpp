#include "solver.hpp"
#include "initial_solution.hpp"
#include "bounds.hpp"
#include "ktns.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <functional>
#include <limits>
#include <stdexcept>
#include <fstream>
#include <sstream>
#include <iterator>

std::vector<int> read_initial_order(const Instance& instance,const std::string& path) {
    std::ifstream input(path);
    if(!input)throw std::invalid_argument("cannot open initial order: "+path);
    std::string line;if(!std::getline(input,line))throw std::invalid_argument("missing initial order line");
    std::istringstream fields(line);std::vector<int> order;std::string token;
    while(fields>>token) {
        try {
            std::size_t used=0;auto job=std::stoll(token,&used);
            if(used!=token.size() || job<0 || job>=instance.n)throw std::invalid_argument("invalid initial-order integer");
            order.push_back(static_cast<int>(job));
        }catch(const std::exception&){throw std::invalid_argument("invalid initial-order integer");}
    }
    if(order.size()!=static_cast<std::size_t>(instance.n))throw std::invalid_argument("malformed initial order or count");
    std::vector<bool> seen(instance.n,false);
    for(int j:order){if(j<0 || j>=instance.n || seen[j])throw std::invalid_argument("invalid or duplicate initial-order ID");seen[j]=true;}
    for(char ch;input.get(ch);)if(ch!=' ' && ch!='\t' && ch!='\r' && ch!='\n' && ch!='\v' && ch!='\f')throw std::invalid_argument("extra initial-order tokens");
    return order;
}

SolveResult solve(const Instance& instance, const SolveOptions& options) {
    const auto start = std::chrono::steady_clock::now();
    instance.validate();
    if (!std::isfinite(options.time_limit_s) || options.time_limit_s < 0)
        throw std::invalid_argument("time limit must be finite and nonnegative");
    SolveResult result;
    if(options.initial_order_file.empty())result.permutation = greedy_initial_solution(instance);
    else {result.permutation=read_initial_order(instance,options.initial_order_file);result.initial_order_loaded=true;}
    result.objective = ktns_cost(instance, result.permutation);
    result.initial_objective=result.objective;
    auto elapsed = [&]() { return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count(); };
    // Root proof precedes DFS and all limit checks; DFS counters remain zero.
    if (lower_bound(instance, {}) < result.objective) {
        std::function<void(const std::vector<int>&)> dfs = [&](const std::vector<int>& order) {
            if (result.status != "OPTIMAL") return;
            if (options.time_limit_s > 0 && elapsed() >= options.time_limit_s * 1000) {
                result.status = "TIME_LIMIT"; return;
            }
            if (options.node_limit && result.search_nodes >= options.node_limit) {
                result.status = "NODE_LIMIT"; return;
            }
            ++result.search_nodes;
            if (order.size() == static_cast<std::size_t>(instance.n)) {
                ++result.search_leaves;
                int cost = ktns_cost(instance, order);
                if (cost < result.objective) { result.objective = cost; result.permutation = order; }
                return;
            }
            if (lower_bound(instance, order) >= result.objective) { ++result.bound_prunes; return; }
            std::vector<int> remaining;
            for (int j = 0; j < instance.n; ++j)
                if (std::find(order.begin(), order.end(), j) == order.end()) remaining.push_back(j);
            ++result.branch_decisions;
            int job = choose_next_job(instance, order, remaining, result.objective,
                                      options.policy, result.expert_probe_nodes, options.mlsb_diagnostic, options.mlsb_capture);
            for (const auto& child : insertion_children(instance, order, job)) {
                dfs(child.order);
                if (result.status != "OPTIMAL") break;
            }
        };
        dfs({});
    }
    result.elapsed_ms = elapsed();
    return result;
}
