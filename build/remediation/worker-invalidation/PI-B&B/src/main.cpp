#include "solver.hpp"
#include "ktns.hpp"
#include "mlsb_diagnostic.hpp"
#include "mlsb_capture.hpp"
#include <filesystem>
#include <memory>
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
    std::string path, policy = "baseline", diagnostic_path, capture_path;
    try {
        SolveOptions options;
        bool have_instance = false;
        for (int i = 1; i < argc; ++i) {
            std::string key = argv[i];
            if (key == "--help") {
                std::cout << "Usage: ssp_solver --instance FILE [--policy baseline|tsb|mlsb|mlsb_linear|mlsb_quadratic|mlsb_balanced|mlsb_w5_count|mlsb_w5_quadratic] [--time-limit-s 60] [--node-limit 0] [--initial-order-file PATH]\n";
                std::cout << "Optional: --diagnose-mlsb-scoring OUTPUT.jsonl (only with --policy mlsb)\n";
                std::cout << "Optional: --capture-mlsb-states OUTPUT.jsonl (mlsb, external initial order, no other diagnostic)\n";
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
                else if (value == "mlsb_linear") options.policy = BranchPolicy::MLSBLinear;
                else if (value == "mlsb_quadratic") options.policy = BranchPolicy::MLSBQuadratic;
                else if (value == "mlsb_balanced") options.policy = BranchPolicy::MLSBBalanced;
                else if (value == "mlsb_w5_count") options.policy = BranchPolicy::MLSBW5Count;
                else if (value == "mlsb_w5_quadratic") options.policy = BranchPolicy::MLSBW5Quadratic;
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
            } else if(key=="--initial-order-file") options.initial_order_file=value;
            else if(key=="--diagnose-mlsb-scoring") {if(value.empty() || value.rfind("--",0)==0)throw std::invalid_argument("missing MLSB diagnostic trace path");diagnostic_path=value;}
            else if(key=="--capture-mlsb-states") {if(value.empty() || value.rfind("--",0)==0)throw std::invalid_argument("missing MLSB capture path");capture_path=value;}
            else throw std::invalid_argument("unknown option: " + key);
        }
        if (!have_instance) throw std::invalid_argument("--instance is required");
        if(!diagnostic_path.empty() && options.policy!=BranchPolicy::MLSB)throw std::invalid_argument("--diagnose-mlsb-scoring requires --policy mlsb");
        if(!capture_path.empty() && (options.policy!=BranchPolicy::MLSB || options.initial_order_file.empty() || !diagnostic_path.empty()))throw std::invalid_argument("capture requires mlsb, external initial order and no other diagnostic mode");
        auto instance=load_instance(path);
        std::unique_ptr<MlsbScoringDiagnostic> diagnostic;
        std::unique_ptr<MlsbStateCapture> capture;
        if(!capture_path.empty()){std::filesystem::path normalized(path);auto table=normalized.parent_path(),family=table.parent_path();std::string id=family.filename().string()+"__"+table.filename().string()+"__"+normalized.stem().string();capture=std::make_unique<MlsbStateCapture>(capture_path,id);options.mlsb_capture=capture.get();}
        if(!diagnostic_path.empty()){
            std::filesystem::path normalized(path);std::string id=normalized.stem().string();
            auto table=normalized.parent_path(),family=table.parent_path();
            if(!family.filename().empty())id=family.filename().string()+"__"+table.filename().string()+"__"+id;
            diagnostic=std::make_unique<MlsbScoringDiagnostic>(diagnostic_path,id);options.mlsb_diagnostic=diagnostic.get();
        }
        auto result = solve(instance, options);
        if(diagnostic)diagnostic->finish();
        if(capture)capture->finish();
        if(result.initial_order_loaded && ktns_cost(instance,result.permutation)!=result.objective)throw std::logic_error("warm-start result KTNS mismatch");
        std::cout << "{\"instance\":" << json_string(path) << ",\"policy\":" << json_string(policy)
                  << ",\"status\":" << json_string(result.status) << ",\"objective\":" << result.objective << ",\"permutation\":[";
        for (std::size_t i = 0; i < result.permutation.size(); ++i) {
            if (i) std::cout << ',';
            std::cout << result.permutation[i];
        }
        std::cout << "],\"search_nodes\":" << result.search_nodes << ",\"search_leaves\":" << result.search_leaves
                  << ",\"bound_prunes\":" << result.bound_prunes << ",\"expert_probe_nodes\":" << result.expert_probe_nodes
                  << ",\"branch_decisions\":" << result.branch_decisions << ",\"elapsed_ms\":"
                  << std::setprecision(12) << result.elapsed_ms;
        if(result.initial_order_loaded)std::cout<<",\"initial_objective\":"<<result.initial_objective<<",\"initial_order_loaded\":true";
        if(diagnostic)std::cout<<",\"mlsb_scoring_diagnostic\":"<<diagnostic->json();
        if(capture)std::cout<<",\"mlsb_state_capture\":{\"schema_version\":1,\"eligible_state_count\":"<<capture->count()<<'}';
        std::cout<<"}\n";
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
