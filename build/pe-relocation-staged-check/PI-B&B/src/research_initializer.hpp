#pragma once
#include "magazine_search.hpp"
#include <chrono>
bool research_method(const std::string&);
void research_generate(const Instance&,const InitializerOptions&,InitializerResult&,std::chrono::steady_clock::time_point);

// One bounded global waiting queue, shared by the specified new graph/prefix modes.
struct ResearchQueue {
    std::vector<magazine_detail::State> waiting;
    int k,width; bool astar,prefix;
    std::uint64_t serial=0;
    InitializerResult& result;
    bool before(const magazine_detail::State&,const magazine_detail::State&) const;
    void push(magazine_detail::State);
    magazine_detail::State pop();
};
