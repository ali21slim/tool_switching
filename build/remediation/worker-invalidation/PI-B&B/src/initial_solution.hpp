#pragma once
#include "instance.hpp"

std::vector<int> greedy_complete(const Instance&, std::vector<int> order);
std::vector<int> refine_relocations(const Instance&, std::vector<int> order);
std::vector<int> greedy_initial_solution(const Instance&);
