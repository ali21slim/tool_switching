#include "solver.hpp"
#include <cmath>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <stdexcept>

namespace {
std::string json_string(const std::string& value) {
    std::ostringstream out;
    out << '"';
    for (unsigned char ch : value) {
        if (ch == '"' || ch == '\\') out << '\\' << ch;
        else if (ch < 32) out << "\\u" << std::hex << std::setw(4) << std::setfill('0') << static_cast<int>(ch) << std::dec;
        else out << ch;
    }
    out << '"';
    return out.str();
}
}
int main(int argc, char** argv) {
    std::string path, policy = "baseline";
    try {
        SolveOptions options;
        bool have_instance = false;
        for (int i = 1; i < argc; ++i) {
            std::string key = argv[i];
            if (key == "--help") {
                std::cout << "Usage: ssp_solver --instance FILE [--policy baseline|tsb|mlsb] [--time-limit-s 60] [--node-limit 0]\n";
                return 0;
            }
            if (i + 1 >= argc) throw std::invalid_argument("missing value for " + key);
            std::string value = argv[++i];
            if (key == "--instance") { path = value; have_instance = true; }
            else if (key == "--policy") {
                policy = value;
                if (value == "baseline") options.policy = BranchPolicy::Baseline;
                else if (value == "tsb") options.policy = BranchPolicy::TSB;
                else if (value == "mlsb") options.policy = BranchPolicy::MLSB;
                else throw std::invalid_argument("unknown policy: " + value);
            } else if (key == "--time-limit-s") {
                std::size_t used = 0;
                options.time_limit_s = std::stod(value, &used);
                if (used != value.size() || !std::isfinite(options.time_limit_s) || options.time_limit_s < 0)
                    throw std::invalid_argument("invalid time limit");
            } else if (key == "--node-limit") {
                if (value.empty() || value.find_first_not_of("0123456789") != std::string::npos)
                    throw std::invalid_argument("invalid node limit");
                options.node_limit = std::stoull(value);
            } else throw std::invalid_argument("unknown option: " + key);
        }
        if (!have_instance) throw std::invalid_argument("--instance is required");
        auto result = solve(load_instance(path), options);
        std::cout << "{\"instance\":" << json_string(path) << ",\"policy\":" << json_string(policy)
                  << ",\"status\":" << json_string(result.status) << ",\"objective\":" << result.objective << ",\"permutation\":[";
        for (std::size_t i = 0; i < result.permutation.size(); ++i) {
            if (i) std::cout << ',';
            std::cout << result.permutation[i];
        }
        std::cout << "],\"search_nodes\":" << result.search_nodes << ",\"search_leaves\":" << result.search_leaves
                  << ",\"bound_prunes\":" << result.bound_prunes << ",\"expert_probe_nodes\":" << result.expert_probe_nodes
                  << ",\"branch_decisions\":" << result.branch_decisions << ",\"elapsed_ms\":"
                  << std::setprecision(12) << result.elapsed_ms << "}\n";
        return result.status == "TIME_LIMIT" ? 2 : result.status == "NODE_LIMIT" ? 3 : 0;
    } catch (const std::invalid_argument& error) {
        std::cout << "{\"status\":\"INVALID_INPUT\",\"error\":" << json_string(error.what()) << ",\"instance\":" << json_string(path) << "}\n";
        return 4;
    } catch (const std::out_of_range& error) {
        std::cout << "{\"status\":\"INVALID_INPUT\",\"error\":" << json_string(error.what()) << ",\"instance\":" << json_string(path) << "}\n";
        return 4;
    } catch (const std::exception& error) {
        std::cout << "{\"status\":\"ERROR\",\"error\":" << json_string(error.what()) << ",\"instance\":" << json_string(path) << "}\n";
        return 5;
    }
}
