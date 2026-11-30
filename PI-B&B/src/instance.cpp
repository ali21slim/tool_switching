#include "instance.hpp"
#include <fstream>
#include <sstream>
#include <stdexcept>

void Instance::validate() const {
    if (n < 1 || m < 1 || c < 1 || c > m || requirements.size() != static_cast<std::size_t>(n))
        throw std::invalid_argument("invalid dimensions or capacity");
    for (const auto& row : requirements) {
        if (row.size() != static_cast<std::size_t>(m)) throw std::invalid_argument("wrong row width");
        int count = 0;
        for (int value : row) {
            if (value != 0 && value != 1) throw std::invalid_argument("nonbinary requirement");
            count += value;
        }
        if (count > c) throw std::invalid_argument("job requires more tools than capacity");
    }
}

namespace {
std::string line(std::istream& input) {
    std::string value;
    if (!std::getline(input, value)) throw std::invalid_argument("missing line");
    if (!value.empty() && value.back() == '\r') value.pop_back();
    return value;
}
std::vector<int> integers(const std::string& value, int count) {
    std::istringstream stream(value);
    std::vector<int> result;
    for (int index = 0; index < count; ++index) {
        int number;
        if (!(stream >> number))
            throw std::invalid_argument("malformed integer row or wrong field count");
        result.push_back(number);
    }
    stream >> std::ws;
    if (!stream.eof())
        throw std::invalid_argument("malformed integer row or wrong field count");
    return result;
}
}
Instance read_instance(std::istream& input) {
    if (line(input) != "SSP1") throw std::invalid_argument("expected SSP1 header");
    auto dims = integers(line(input), 3);
    Instance instance{dims[0], dims[1], dims[2], {}};
    if (instance.n < 1 || instance.m < 1 || instance.c < 1 || instance.c > instance.m)
        throw std::invalid_argument("invalid dimensions or capacity");
    for (int j = 0; j < instance.n; ++j) instance.requirements.push_back(integers(line(input), instance.m));
    std::string extra;
    if (std::getline(input, extra)) throw std::invalid_argument("trailing data or blank line");
    instance.validate();
    return instance;
}
Instance load_instance(const std::string& path) {
    std::ifstream input(path);
    if (!input) throw std::invalid_argument("cannot open instance: " + path);
    return read_instance(input);
}
