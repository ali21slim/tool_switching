#include "paper_ssp/online_depth1.hpp"
#include <iostream>

int main() {
    using namespace paper_ssp;
    try {
        std::string line;
        std::getline(std::cin, line);
        const auto request = diagnostic_json::parse(line);
        online_depth1::Context teacher(load_instance(request.at("instance").s()));
        auto& search = teacher.actual;
        search.U = request.at("U").i();
        search.best = diagnostic_json::ints(request.at("incumbent_solution"));
        search.seconds = diagnostic_json::parse_seconds(request.at("seconds"), false);
        search.maxmemo = request.at("memo_limit").u();
        verify_incumbent(search.model, search.best, search.U);
        const auto prefix = diagnostic_json::ints(request.at("prefix"));
        validate_jobs(prefix, search.model.in.n);
        if (!is_subsequence(search.model.seed(), prefix))
            throw std::invalid_argument("Invalid historical teacher fixture");
        teacher.strict_parent_deadline = true;
        std::cout << teacher.select(prefix).dump() << '\n';
        return 0;
    } catch (const std::exception& problem) {
        std::cerr << problem.what() << '\n';
        return 2;
    }
}
