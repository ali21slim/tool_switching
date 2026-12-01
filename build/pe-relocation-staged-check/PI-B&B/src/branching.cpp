#include "branching.hpp"
#include "bounds.hpp"
#include "mlsb_diagnostic.hpp"
#include "mlsb_capture.hpp"
#include <memory>
#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <tuple>

namespace mlsb_scoring {
std::uint64_t checked_add(std::uint64_t a,std::uint64_t b) {
    if(a>std::numeric_limits<std::uint64_t>::max()-b)throw std::overflow_error("MLSB score uint64 addition overflow");
    return a+b;
}
std::uint64_t checked_multiply(std::uint64_t a,std::uint64_t b) {
    if(b && a>std::numeric_limits<std::uint64_t>::max()/b)throw std::overflow_error("MLSB score uint64 multiplication overflow");
    return a*b;
}
void add_gap(Statistics& s,std::uint64_t gap) {
    if(!gap)throw std::logic_error("MLSB surviving grandchild gap must be positive");
    s.n2=checked_add(s.n2,1);s.l1=checked_add(s.l1,gap);
    s.l2=checked_add(s.l2,checked_multiply(gap,gap));
}
std::uint64_t balanced(const Statistics& s,std::uint64_t gap) {
    if(!gap)throw std::logic_error("MLSB parent gap must be positive");
    return checked_add(checked_multiply(s.n2,checked_multiply(gap,gap)),s.l2);
}
bool before(const Statistics& a,const Statistics& b,BranchPolicy policy,std::uint64_t gap) {
    if(!gap)throw std::logic_error("MLSB parent gap must be positive");
    if(policy==BranchPolicy::MLSBLinear)return std::tie(a.l1,a.n2,a.n1,a.tsb,a.job)<std::tie(b.l1,b.n2,b.n1,b.tsb,b.job);
    if(policy==BranchPolicy::MLSBQuadratic || policy==BranchPolicy::MLSBW5Quadratic)return std::tie(a.l2,a.l1,a.n2,a.n1,a.tsb,a.job)<std::tie(b.l2,b.l1,b.n2,b.n1,b.tsb,b.job);
    if(policy==BranchPolicy::MLSBBalanced)return std::make_tuple(balanced(a,gap),a.n2,a.l1,a.n1,a.tsb,a.job)<std::make_tuple(balanced(b,gap),b.n2,b.l1,b.n1,b.tsb,b.job);
    if(policy==BranchPolicy::MLSB || policy==BranchPolicy::MLSBW5Count)return std::tie(a.n2,a.l1,a.n1,a.tsb,a.job)<std::tie(b.n2,b.l1,b.n1,b.tsb,b.job);
    throw std::invalid_argument("not an MLSB score policy");
}
}

std::vector<InsertionChild> insertion_children(const Instance& instance,
                                             const std::vector<int>& partial_order, int job,
                                             std::uint64_t* expert_probe_nodes,
                                             std::map<std::vector<int>, int>* local_bounds) {
    std::vector<InsertionChild> children;
    for (std::size_t pos = 0; pos <= partial_order.size(); ++pos) {
        auto order = partial_order;
        order.insert(order.begin() + static_cast<std::ptrdiff_t>(pos), job);
        int bound;
        auto found = local_bounds ? local_bounds->find(order) : std::map<std::vector<int>, int>::iterator{};
        if (local_bounds && found != local_bounds->end()) bound = found->second;
        else {
            bound = lower_bound(instance, order);
            if (expert_probe_nodes) ++*expert_probe_nodes;
            if (local_bounds) local_bounds->emplace(order, bound);
        }
        children.push_back({std::move(order), bound});
    }
    return children;
}
namespace {
struct Candidate {
    int job;
    long double score;
    std::vector<InsertionChild> children;
};
long double log_add(long double a, long double b) {
    const auto negative_infinity = -std::numeric_limits<long double>::infinity();
    if (a == negative_infinity) return b;
    if (b == negative_infinity) return a;
    if (a < b) std::swap(a, b);
    return a + std::log1p(std::exp(b - a));
}
long double tree_score(const std::vector<InsertionChild>& children, int parent_bound, int upper) {
    int gap = std::max(0, upper - parent_bound);
    if (!gap) throw std::logic_error("expert called on a pruned state");
    std::vector<int> gains;
    for (const auto& child : children)
        if (child.bound < upper) gains.push_back(std::max(1, child.bound - parent_bound));
    // Specified multiway self-similar approximation, not SCIP's binary SVTS.
    // Artificial positive gains belong only to this model, never to pruning.
    std::vector<long double> log_tree(gap + 1, -std::numeric_limits<long double>::infinity());
    for (int g = 1; g <= gap; ++g) {
        long double value = 0; // log(1), the model's current node
        for (int gain : gains) value = log_add(value, log_tree[std::max(0, g - gain)]);
        log_tree[g] = value;
    }
    return log_tree[gap];
}
std::vector<Candidate> rank_candidates(const Instance& instance, const std::vector<int>& order,
                                      const std::vector<int>& remaining, int parent_bound,
                                      int upper, std::uint64_t& probes,
                                      std::map<std::vector<int>, int>& local_bounds) {
    std::vector<Candidate> candidates;
    for (int job : remaining) {
        auto children = insertion_children(instance, order, job, &probes, &local_bounds);
        auto score = tree_score(children, parent_bound, upper);
        candidates.push_back({job, score, std::move(children)});
    }
    std::sort(candidates.begin(), candidates.end(), [](const Candidate& a, const Candidate& b) {
        return a.score != b.score ? a.score < b.score : a.job < b.job;
    });
    return candidates;
}
mlsb_scoring::Statistics score_candidate(const Instance& instance,const Candidate& candidate,
        const std::vector<int>& remaining_jobs,int incumbent_cost,std::uint64_t& expert_probe_nodes,
        std::map<std::vector<int>,int>& local_bounds) {
    mlsb_scoring::Statistics score;
    score.job=candidate.job;score.tsb=candidate.score;
    std::vector<int> remaining;
    for(int job:remaining_jobs)if(job!=candidate.job)remaining.push_back(job);
    for(const auto& child:candidate.children) {
        if(child.bound>=incumbent_cost || child.order.size()==static_cast<std::size_t>(instance.n))continue;
        score.n1=mlsb_scoring::checked_add(score.n1,1);
        std::vector<InsertionChild> second_children;
        if(remaining.size()==1)second_children=insertion_children(instance,child.order,remaining.front(),&expert_probe_nodes,&local_bounds);
        else second_children=std::move(rank_candidates(instance,child.order,remaining,child.bound,incumbent_cost,expert_probe_nodes,local_bounds).front().children);
        for(const auto& grandchild:second_children)
            if(grandchild.bound<incumbent_cost && grandchild.order.size()<static_cast<std::size_t>(instance.n))
                mlsb_scoring::add_gap(score,static_cast<std::uint64_t>(incumbent_cost-grandchild.bound));
    }
    return score;
}
}

std::vector<int> mlsb_scoring::ranked_job_ids(const Instance& instance,const std::vector<int>& order,const std::vector<int>& remaining,int upper) {
    std::uint64_t probes=0;std::map<std::vector<int>,int> cache;
    int parent=lower_bound(instance,order);cache.emplace(order,parent);
    auto ranked=rank_candidates(instance,order,remaining,parent,upper,probes,cache);
    std::vector<int> ids;for(const auto& candidate:ranked)ids.push_back(candidate.job);return ids;
}
long double mlsb_scoring::probe_tree_score(const std::vector<InsertionChild>& children,int parent,int upper){return tree_score(children,parent,upper);}

int choose_next_job(const Instance& instance, const std::vector<int>& partial_order,
                    const std::vector<int>& remaining_jobs, int incumbent_cost,
                    BranchPolicy policy, std::uint64_t& expert_probe_nodes, MlsbScoringDiagnostic* diagnostic, MlsbStateCapture* capture) {
    if(capture && (policy!=BranchPolicy::MLSB || diagnostic))throw std::invalid_argument("capture requires original MLSB without another diagnostic mode");
    if(diagnostic && policy!=BranchPolicy::MLSB)throw std::invalid_argument("MLSB diagnostic requires policy mlsb");
    if (remaining_jobs.empty()) throw std::invalid_argument("no remaining job");
    if (remaining_jobs.size() == 1) return remaining_jobs.front();
    const bool gap_policy=policy==BranchPolicy::MLSBLinear || policy==BranchPolicy::MLSBQuadratic || policy==BranchPolicy::MLSBBalanced;
    const bool width5=policy==BranchPolicy::MLSBW5Count || policy==BranchPolicy::MLSBW5Quadratic;
    if (policy == BranchPolicy::TSB || policy == BranchPolicy::MLSB || gap_policy || width5) {
        // Exact ordered-state bounds are reused only within this decision.
        // This is not subset-state memoization or a search/dominance cache.
        std::map<std::vector<int>, int> local_bounds;
        int parent_bound = lower_bound(instance, partial_order);
        local_bounds.emplace(partial_order, parent_bound);
        auto candidates = rank_candidates(instance, partial_order, remaining_jobs,
                                          parent_bound, incumbent_cost, expert_probe_nodes, local_bounds);
        if (policy == BranchPolicy::TSB) return candidates.front().job;
        bool have_best = false;
        int best_job = -1;
        mlsb_scoring::Statistics best_gap;
        std::uint64_t parent_gap=0;
        std::unique_ptr<std::vector<mlsb_scoring::Statistics>> records;
        const bool capturing=capture && remaining_jobs.size()>=5;
        if(diagnostic || capturing){records=std::make_unique<std::vector<mlsb_scoring::Statistics>>();records->reserve(3);}
        if(gap_policy || width5 || diagnostic || capturing) {
            if(incumbent_cost<=parent_bound)throw std::logic_error("MLSB scoring at a pruned parent");
            parent_gap=static_cast<std::uint64_t>(incumbent_cost-parent_bound);
            if(policy==BranchPolicy::MLSBBalanced)(void)mlsb_scoring::checked_multiply(parent_gap,parent_gap);
        }
        for (std::size_t k = 0; k < std::min<std::size_t>(width5?5:3, candidates.size()); ++k) {
            const auto& candidate = candidates[k];
            auto gaps=score_candidate(instance,candidate,remaining_jobs,incumbent_cost,expert_probe_nodes,local_bounds);
            if(diagnostic || capturing)records->push_back(gaps);
            if(gap_policy || width5) {
                if(policy==BranchPolicy::MLSBBalanced)(void)mlsb_scoring::balanced(gaps,parent_gap);
                if(!have_best || mlsb_scoring::before(gaps,best_gap,policy,parent_gap)){best_gap=gaps;best_job=candidate.job;have_best=true;}
            } else {
                if(!have_best || mlsb_scoring::before(gaps,best_gap,BranchPolicy::MLSB,1)){best_gap=gaps;best_job=candidate.job;have_best=true;}
            }
        }
        if(diagnostic)diagnostic->record(partial_order,remaining_jobs,incumbent_cost,parent_bound,*records,best_job);
        if(capturing){std::vector<std::pair<int,long double>> top5;for(std::size_t k=0;k<5;++k)top5.emplace_back(candidates[k].job,candidates[k].score);capture->decision(partial_order,remaining_jobs,incumbent_cost,parent_bound,*records,top5,best_job,expert_probe_nodes);}
        return best_job;
    }
    if (policy != BranchPolicy::Baseline) throw std::invalid_argument("invalid branching policy");
    int best = remaining_jobs.front();
    int best_count = -1;
    for (int job : remaining_jobs) {
        int count = std::accumulate(instance.requirements[job].begin(), instance.requirements[job].end(), 0);
        if (count > best_count) { best = job; best_count = count; }
    }
    return best;
}
