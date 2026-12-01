#pragma once
#include <istream>
#include <string>
#include <vector>

struct Instance {
    int n = 0, m = 0, c = 0;
    std::vector<std::vector<int>> requirements;
    void validate() const;
};
Instance read_instance(std::istream& input);
Instance load_instance(const std::string& path);
