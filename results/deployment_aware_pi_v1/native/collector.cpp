// Compile the maintained router and teacher in this experiment's worker so
// discovery and replay use their actual search functions and data types.
#define main deployment_reference_router_entry
#include "../../../router/native/main.cpp"
#undef main
#define main deployment_reference_targeted_entry
#include "../../../PI-B&B/src/paper_ssp/targeted_depth1_main.cpp"
#undef main

namespace {
constexpr int first_bucket = 2;
constexpr int last_bucket = 13;

Incumbent verified_seed(const Instance& original, const J& state,
                        Clock::time_point start, double total) {
    if (state.at("status").s() != "ROUTE_ELIGIBLE")
        throw std::invalid_argument("Collector requires a route-eligible snapshot");
    Engine validation(original);
    validation.start = start;
    validation.seconds = total;
    validation.check();
    const Incumbent seed{ints(state.at("witness")), state.at("UB").i()};
    verify(validation.model, seed);
    const int lower = state.at("LB").i();
    if (lower < 0 || lower >= seed.upper)
        throw std::invalid_argument("Inconsistent certified preprocessing bounds");
    int provable = std::max(validation.l3({}), validation.l4({}));
    if (lower > provable) provable = validation.bounds(validation.model.seed()).back();
    if (lower > provable)
        throw std::invalid_argument("Snapshot lower bound lacks verifiable root evidence");
    validation.check();
    return seed;
}

J discover_deployment(const J& request, const Instance& original, Clock::time_point start,
                      double total, std::size_t memo_limit) {
    const J& state = request.at("snapshot");
    const auto seed = verified_seed(original, state, start, total);
    const auto& buckets = request.at("capture_limits");
    if (buckets.type != J::Array || buckets.a.size() != last_bucket - first_bucket + 1)
        throw std::invalid_argument("Expected a capture limit for each r=2 through r=13");
    std::vector<U64> remaining_slots;
    for (const auto& limit : buckets.a) remaining_slots.push_back(limit.u());
    J initialization;
    U64 emitted = 0;
    auto configure = [&](Engine& engine) {
        initialization = J::object({{"initial_UB", engine.U}, {"initial_witness", ints(engine.best)},
            {"seed", ints(engine.model.seed())}, {"initial_LB", state.at("LB")},
            {"snapshot_sha256", state.at("sha256")}, {"memo_limit", U64(engine.maxmemo)}});
        emit(initialization, "initialization");
        engine.student_job = [&](const Model& model, const P& prefix) {
            const int remaining = model.in.n - static_cast<int>(prefix.size());
            const int job = model.job(prefix);
            if (remaining >= first_bucket && remaining <= last_bucket) {
                auto& slots = remaining_slots[remaining - first_bucket];
                if (slots) {
                    const auto found = engine.bounds_cache.find(prefix);
                    const P bounds = found == engine.bounds_cache.end()
                        ? engine.bounds(prefix) : found->second;
                    emit(snapshot(engine, prefix, model.rest(prefix), bounds), "branching_state");
                    --slots;
                    ++emitted;
                }
            }
            return job;
        };
    };
    const auto result = search(original, Algorithm::PI, seed, start, total,
                               cap(request, "discovery_cap"), memo_limit, configure);
    auto output = result.json();
    output["initialization"] = initialization;
    output["captured"] = emitted;
    output["valid_LB"] = std::max(state.at("LB").i(), result.certified_lower);
    output["status"] = result.status == "TREE_COMPLETE" ? "PROVEN" : result.status;
    output["native_search_seconds"] = seconds_json(result.native_search_seconds);
    return output;
}

J evaluate_deployment(const J& request, const Instance& original, Clock::time_point start,
                      double total, std::size_t memo_limit) {
    Engine engine(original);
    engine.start = start;
    engine.seconds = std::min(total, elapsed(start) + cap(request, "vector_cap"));
    engine.maxmemo = memo_limit;
    const auto& state = request.at("snapshot");
    restore_incumbent(engine, state);
    const auto prefix = checked_jobs(state.at("prefix"), original.n);
    const auto bounds = engine.bounds(prefix);
    if (bounds != ints(state.at("bounds")) || bounds.back() >= engine.U)
        throw std::invalid_argument("Snapshot is not a live branching state");
#ifdef SSP_OPTIMIZED_TEACHER
    return evaluate(engine, request, first_bucket, last_bucket, true);
#else
    return evaluate(engine, request, first_bucket, last_bucket, false);
#endif
}
}  // namespace

int main() {
    const auto start = Clock::now();
    try {
#ifdef __linux__
        const auto parent = getppid();
        if (parent == 1 || prctl(PR_SET_PDEATHSIG, SIGKILL) != 0 || getppid() != parent)
            throw std::runtime_error("Cannot bind the worker to its controller");
#endif
        std::string line;
        std::getline(std::cin, line);
        const auto request = diagnostic_json::parse(line);
        const auto memory = request.at("memory_bytes").u();
        const auto memo_limit = request.at("memo_limit").u();
        if (!memory || !memo_limit || memo_limit > std::numeric_limits<std::size_t>::max())
            throw std::invalid_argument("Invalid collector resource limit");
#ifndef _WIN32
        const auto bytes = static_cast<rlim_t>(memory);
        if (static_cast<U64>(bytes) != memory)
            throw std::invalid_argument("Worker memory budget is out of range");
        const rlimit memory_limit{bytes, bytes};
        if (setrlimit(RLIMIT_AS, &memory_limit) != 0)
            throw std::runtime_error("Cannot set native memory limit");
#endif
        const double total = cap(request, "native_seconds");
        const auto loading = Clock::now();
        const auto original = instance(request.at("instance"));
        const auto instance_load = elapsed(loading);
        const auto mode = request.at("mode").s();
        J result;
        if (mode == "discover_deployment")
            result = discover_deployment(request, original, start, total, memo_limit);
        else if (mode == "evaluate_deployment")
            result = evaluate_deployment(request, original, start, total, memo_limit);
        else
            throw std::invalid_argument("Unknown deployment collector mode");
        result["instance_loading_seconds"] = seconds_json(instance_load);
        result["total_wall_seconds"] = seconds_json(elapsed(start));
        emit(std::move(result), "result");
        return 0;
    } catch (const Limit& error) {
        emit(J::object({{"status", "CENSORED"}, {"failure_reason", error.what()}}), "result");
        return 0;
    } catch (const std::bad_alloc&) {
        emit(J::object({{"status", "CENSORED"}, {"failure_reason", "MEMORY_LIMIT"}}), "result");
        return 0;
    } catch (const std::exception& error) {
        emit(J::object({{"status", "ERROR"}, {"failure_reason", error.what()}}), "result");
        return 2;
    }
}
