// Independent invocation of the native C-B&B stages. A single process
// takes the route decision and begins the final solver with a cold model.
#define main deployment_reference_worker
#include "instrumented/main.cpp"
#undef main

int main() {
    const auto began = Clock::now();
    try {
#ifdef __linux__
        const auto parent = getppid();
        if (parent == 1 || prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent)
            throw std::runtime_error("Cannot bind the pipeline to its controller");
#endif
        std::string line;
        std::getline(std::cin, line);
        auto request = diagnostic_json::parse(line);
        const auto memory = request.at("memory_bytes").u();
        const auto memo = request.at("memo_limit").u();
        if (!memory || !memo || memo > std::numeric_limits<std::size_t>::max())
            throw std::invalid_argument("Invalid pipeline resource limits");
#ifndef _WIN32
        const auto bytes = static_cast<rlim_t>(memory);
        if (static_cast<U64>(bytes) != memory)
            throw std::invalid_argument("Memory limit out of range");
        const rlimit limits{bytes, bytes};
        if (setrlimit(RLIMIT_AS, &limits) != 0)
            throw std::runtime_error("Cannot set memory limit");
#endif
        const auto loading = Clock::now();
        const auto original = instance(request.at("instance"));
        const double load_time = elapsed(loading);
        const double prep_cap = cap(request, "preprocessing_cap");
        const double final_cap = cap(request, "final_cap");
        const double total_limit = cap(request, "native_seconds");
        const auto prep_origin = Clock::now();
        const auto prep = preprocess(request, original, prep_origin,
            std::min(prep_cap, total_limit - elapsed(began)), memo, true);
        const double prep_time = elapsed(prep_origin);
        J output = J::object({{"preprocess", prep}, {"route", J()},
            {"status", prep.at("status")}, {"instance_loading_seconds", seconds_json(load_time)},
            {"preprocess_seconds", seconds_json(prep_time)}});
        if (prep.at("status").s() == "PREPROCESS_COMPLETE") {
            const auto route_began = Clock::now();
            const auto policy = request.at("threshold");
            const std::string route =
                policy.type == J::Number ? threshold_route(prep.at("UB").i(), original.m, original.c, policy.i())
                : policy.s() == "always_pi" ? "PI"
                : policy.s() == "always_pe" ? "PE" : throw std::invalid_argument("Invalid threshold");
            request["algorithm"] = route;
            request["snapshot"] = J::object({{"status", "ROUTE_ELIGIBLE"}, {"LB", prep.at("LB")},
                {"UB", prep.at("UB")}, {"witness", prep.at("witness")}, {"sha256", "native-end-to-end"}});
            if (route == "PE") {
                request.o.erase("model_path");
                request.o.erase("branching_policy");
            }
            output["route"] = route;
            output["routing_seconds"] = seconds_json(elapsed(route_began));
            const auto final_origin = Clock::now();
            auto result = solve(request, original, final_origin,
                std::min(final_cap, total_limit - elapsed(began)), memo);
            output["status"] = result.at("status");
            output["final"] = std::move(result);
            output["final_invocation_seconds"] = seconds_json(elapsed(final_origin));
        }
        output["total_wall_seconds"] = seconds_json(elapsed(began));
        emit(std::move(output), "result");
        return 0;
    } catch (const Limit& error) {
        emit(J::object({{"status", "TIME_LIMIT"}, {"termination_reason", error.what()}}), "result");
        return 0;
    } catch (const std::exception& error) {
        emit(J::object({{"status", "ERROR"}, {"termination_reason", error.what()}}), "result");
        return 2;
    }
}
