#include "multistart.hpp"
#include "ktns.hpp"
#include <algorithm>
#include <numeric>

bool PrefixGenerator::next(const Instance& in,std::vector<int>& prefix) {
    int step=2;
    while(std::gcd(step,in.n)!=1) ++step;
    constexpr int depths[]={1,2,3,5,8,13};
    for(int misses=0;misses<20000;++misses) {
        ktns_deadline_checkpoint();
        const auto index=q++; ++examined;
        prefix={static_cast<int>((in.n/2 + step*(index%in.n))%in.n)};
        auto round=index/in.n;
        int length=std::min(in.n,depths[round%6]);
        int rank=static_cast<int>((round/6)%3);
        std::vector<bool> used(in.n,false); used[prefix[0]]=true;
        while(static_cast<int>(prefix.size())<length) {
            std::vector<std::pair<int,int>> choices;
            for(int j=0;j<in.n;++j) if(!used[j]) {
                auto p=prefix; p.push_back(j); choices.emplace_back(ktns_cost(in,p),j);
            }
            std::sort(choices.begin(),choices.end());
            int selected=static_cast<int>(prefix.size())==length-1 ? std::min(rank,static_cast<int>(choices.size())-1):0;
            int j=choices[selected].second; prefix.push_back(j); used[j]=true;
        }
        if(seen.insert(prefix).second) { ++emitted; return true; }
        ++duplicates;
    }
    exhausted=true; return false;
}
bool multistart_stop(std::uint64_t completed,int target_count,double target_ms,double elapsed_ms,bool& safety_cap_hit) {
    if(target_count>=0) return completed>=static_cast<std::uint64_t>(target_count);
    if(completed>=10000) { safety_cap_hit=true; return true; }
    return completed>0 && elapsed_ms>=target_ms;
}
