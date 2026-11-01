#include "magazine_search.hpp"
#include "ktns.hpp"
#include <iomanip>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <cmath>

namespace {
std::string json_string(const std::string& s) {
    std::ostringstream out; out << '"';
    for(unsigned char ch:s) {
        if(ch=='"' || ch=='\\') out << '\\' << ch;
        else if(ch<32) out << "\\u" << std::hex << std::setw(4) << std::setfill('0') << int(ch) << std::dec;
        else out << ch;
    }
    return out.str()+'"';
}
void array(const char* key,const std::vector<int>& p) {
    std::cout << ",\"" << key << "\":[";
    for(std::size_t i=0;i<p.size();++i) { if(i) std::cout << ','; std::cout << p[i]; }
    std::cout << ']';
}
int integer(const std::string& s,bool allow_zero=false) {
    if(s.empty() || s.find_first_not_of("0123456789")!=std::string::npos) throw std::invalid_argument("expected positive integer");
    auto value=std::stoull(s);
    if((!allow_zero && value<1) || value>std::numeric_limits<int>::max()) throw std::invalid_argument("integer outside supported range");
    return static_cast<int>(value);
}
void nullable(const char* key,int value) {
    std::cout << ",\"" << key << "\":";
    if(value<0) std::cout << "null"; else std::cout << value;
}
}
int main(int argc,char** argv) {
    std::string path;
    try {
        InitializerOptions options;
        for(int i=1;i<argc;++i) {
            std::string key=argv[i];
            if(key=="--help") {
                std::cout << "Usage: ssp_initializer --instance FILE --method baseline|dijkstra|astar|hybrid|{dijkstra,astar}_{full,no_anytime,goal_only}|ms_{count,time}_{dijkstra,astar} [--max-expansions 3000] [--frontier-cap 256] [--eviction-limit 3] [--hybrid-warmup-expansions 500] [--greedy-completion-stride 100] [--target-completions K | --target-search-ms MS]\n";
                return 0;
            }
            if(i+1>=argc) throw std::invalid_argument("missing value for "+key);
            std::string value=argv[++i];
            if(key=="--instance") path=value;
            else if(key=="--method") options.method=value;
            else if(key=="--max-expansions") options.max_expansions=integer(value);
            else if(key=="--frontier-cap") options.frontier_cap=integer(value);
            else if(key=="--eviction-limit") options.eviction_limit=integer(value);
            else if(key=="--hybrid-warmup-expansions") options.hybrid_warmup_expansions=integer(value);
            else if(key=="--greedy-completion-stride") options.greedy_completion_stride=integer(value);
            else if(key=="--target-completions") options.target_completions=integer(value,true);
            else if(key=="--target-search-ms") {
                std::size_t used=0; options.target_search_ms=std::stod(value,&used);
                if(used!=value.size() || !std::isfinite(options.target_search_ms) || options.target_search_ms<=0)
                    throw std::invalid_argument("time target must be a positive finite decimal");
            }
            else throw std::invalid_argument("unknown option: "+key);
        }
        if(path.empty()) throw std::invalid_argument("--instance is required");
        auto in=load_instance(path); auto r=run_initializer(in,options);
        KtnsScope verification(r.ktns,KtnsPhase::Verification);
        if(r.returned_permutation.size()!=static_cast<std::size_t>(in.n) || ktns_cost(in,r.returned_permutation)!=r.returned_U)
            throw std::logic_error("returned permutation validation failed");
        if(!r.used_emergency_fallback && (r.method_best_permutation.size()!=static_cast<std::size_t>(in.n) ||
           ktns_cost(in,r.method_best_permutation)!=r.method_refined_U)) throw std::logic_error("method permutation validation failed");
        if(!r.used_emergency_fallback && ktns_cost(in,r.method_raw_permutation)!=r.method_raw_U)
            throw std::logic_error("raw permutation validation failed");
        std::cout << std::setprecision(17) << "{\"instance\":" << json_string(path) << ",\"method\":" << json_string(options.method) << ",\"status\":\"COMPLETED\""
                  << ",\"n_jobs\":" << in.n << ",\"n_tools\":" << in.m << ",\"capacity\":" << in.c;
#define FIELD(name) std::cout << ",\"" #name "\":" << r.name
        FIELD(baseline_U); FIELD(returned_U); FIELD(baseline_elapsed_ms); FIELD(search_elapsed_ms); FIELD(total_elapsed_ms);
        FIELD(expansions); FIELD(popped_states); FIELD(generated_successors); FIELD(deduplicated_states);
        FIELD(discarded_frontier_states); FIELD(maximum_frontier_size); FIELD(goal_states_found);
        FIELD(anytime_greedy_completions); FIELD(anytime_greedy_improvements); FIELD(terminal_greedy_completions);
        FIELD(frontier_completion_candidates); FIELD(completion_elapsed_ms); FIELD(maximum_popped_depth); FIELD(zero_cost_successors);
        FIELD(multistart_completions); FIELD(multistart_improvements); FIELD(prefix_candidates_examined);
        FIELD(prefix_duplicates_skipped); FIELD(unique_prefixes_emitted); FIELD(candidate_generation_elapsed_ms); FIELD(time_budget_overrun_ms);
#undef FIELD
        nullable("method_raw_U",r.method_raw_U); nullable("method_refined_U",r.method_refined_U);
        nullable("anytime_greedy_best_U",r.anytime_greedy_best_U); nullable("hybrid_switched_at_expansion",r.hybrid_switched_at_expansion);
        array("baseline_permutation",r.baseline_permutation); array("returned_permutation",r.returned_permutation);
        if(r.used_emergency_fallback) std::cout << ",\"method_best_permutation\":null,\"method_raw_permutation\":null";
        else { array("method_best_permutation",r.method_best_permutation); array("method_raw_permutation",r.method_raw_permutation); }
        nullable("target_completions",options.target_completions);
        std::cout << ",\"target_search_ms\":";
        if(options.target_search_ms<0) std::cout << "null"; else std::cout << options.target_search_ms;
        std::cout << ",\"pop_digest\":" << (r.pop_digest.empty()?"null":json_string(r.pop_digest));
        std::cout << ",\"prefix_generator_exhausted\":" << (r.prefix_generator_exhausted?"true":"false")
                  << ",\"safety_cap_hit\":" << (r.safety_cap_hit?"true":"false");
        std::cout << ",\"terminal_prefixes\":[";
        for(std::size_t i=0;i<r.terminal_prefixes.size();++i) {
            if(i) std::cout << ',';
            std::cout << '[';
            for(std::size_t j=0;j<r.terminal_prefixes[i].size();++j) { if(j) std::cout << ','; std::cout << r.terminal_prefixes[i][j]; }
            std::cout << ']';
        }
        std::cout << ']';
#define COUNT(name,member) std::cout << ",\"" name "\":" << r.ktns.member
        COUNT("baseline_ktns_calls",baseline); COUNT("prefix_ktns_calls",prefix); COUNT("completion_ktns_calls",completion);
        COUNT("goal_ktns_calls",goal); COUNT("refinement_ktns_calls",refinement); COUNT("verification_ktns_calls",verification);
        COUNT("total_ktns_calls",total);
#undef COUNT
        std::cout << ",\"method_best_source\":" << json_string(r.method_best_source)
                  << ",\"used_emergency_fallback\":" << (r.used_emergency_fallback?"true":"false") << "}\n";
        return 0;
    } catch(const std::invalid_argument& e) {
        std::cout << "{\"status\":\"INVALID_INPUT\",\"instance\":" << json_string(path) << ",\"error\":" << json_string(e.what()) << "}\n"; return 4;
    } catch(const std::out_of_range& e) {
        std::cout << "{\"status\":\"INVALID_INPUT\",\"instance\":" << json_string(path) << ",\"error\":" << json_string(e.what()) << "}\n"; return 4;
    } catch(const std::exception& e) {
        std::cout << "{\"status\":\"ERROR\",\"instance\":" << json_string(path) << ",\"error\":" << json_string(e.what()) << "}\n"; return 5;
    }
}
