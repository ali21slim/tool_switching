#pragma once
#include "depth1.hpp"
#include <cmath>
namespace paper_ssp::mlp {
using V=std::vector<double>;
inline double div(double a,double b){return b?a/b:0.;}
inline const std::vector<std::string> names={"n","r","prefix_length","m","capacity","capacity_over_m","r_over_n","prefix_tools_over_m","remaining_tools_over_m","remaining_count_mean_over_m","remaining_count_min_over_m","remaining_count_max_over_m","candidate_count_over_m","candidate_count_over_capacity","prefix_overlap_over_m","prefix_union_over_m","prefix_jaccard","first_overlap_over_m","first_jaccard","last_overlap_over_m","last_jaccard","other_overlap_min_over_m","other_overlap_mean_over_m","other_overlap_max_over_m","other_union_mean_over_m","candidate_tool_frequency","absent_count_over_m","absent_fraction","PI_score_over_m","PI_rank_fraction","PI_margin_over_m"};
inline std::vector<V> features(const Model&m,const P&p){
 auto rem=m.rest(p);S used=m.used(p),remaining;double total=0,lo=m.in.m,hi=0;std::map<int,int>freq,scores;
 for(int j:rem){remaining=join(remaining,m.tools[j]);double k=sz(m.tools[j]);total+=k;lo=std::min(lo,k);hi=std::max(hi,k);for(int t:m.tools[j])++freq[t];int score=m.in.m;for(int i:p)score=std::min(score,sz(join(m.tools[i],m.tools[j])));scores[j]=score;}
 int best=0;for(auto [j,s]:scores)best=std::max(best,s);std::vector<V> rows;
 for(int j:rem){auto&t=m.tools[j];S first=p.empty()?S{}:m.tools[p.front()],last=p.empty()?S{}:m.tools[p.back()];double omin=m.in.m,omax=0,osum=0,usum=0,fsum=0,rank=0;int others=0;
  for(int k:rem){if(scores[k]>scores[j])++rank;if(k!=j){double o=sz(meet(t,m.tools[k]));omin=std::min(omin,o);omax=std::max(omax,o);osum+=o;usum+=sz(join(t,m.tools[k]));++others;}}
  if(!others)omin=0;for(int tool:t)fsum+=div(freq[tool],rem.size());double absent=sz(minus(t,used));
  rows.push_back({double(m.in.n),double(rem.size()),double(p.size()),double(m.in.m),double(m.in.c),div(m.in.c,m.in.m),div(rem.size(),m.in.n),div(sz(used),m.in.m),div(sz(remaining),m.in.m),div(div(total,rem.size()),m.in.m),div(rem.empty()?0:lo,m.in.m),div(hi,m.in.m),div(sz(t),m.in.m),div(sz(t),m.in.c),div(sz(meet(t,used)),m.in.m),div(sz(join(t,used)),m.in.m),div(sz(meet(t,used)),sz(join(t,used))),div(sz(meet(t,first)),m.in.m),div(sz(meet(t,first)),sz(join(t,first))),div(sz(meet(t,last)),m.in.m),div(sz(meet(t,last)),sz(join(t,last))),div(omin,m.in.m),div(div(osum,others),m.in.m),div(omax,m.in.m),div(div(usum,others),m.in.m),div(fsum,sz(t)),div(absent,m.in.m),div(absent,sz(t)),div(scores[j],m.in.m),div(rank,rem.size()>1?rem.size()-1:0),div(best-scores[j],m.in.m)});
 }return rows;
}
inline J vector_json(const V&v){J a=J::array();for(double x:v)a.a.push_back(depth1::real(x));return a;}
inline J matrix_json(const std::vector<V>&v){J a=J::array();for(auto&r:v)a.a.push_back(vector_json(r));return a;}
struct Network {
 V mean,scale;std::vector<std::vector<V>>weights;std::vector<V>bias;double tolerance=1e-8;
 explicit Network(const J&j){if(j.at("schema_version").i()!=1)throw std::invalid_argument("unknown MLP version");auto read=[](const J&a){V v;for(auto&x:a.a){double z=std::stod(x.text);if(!std::isfinite(z))throw std::invalid_argument("nonfinite weight");v.push_back(z);}return v;};mean=read(j.at("mean"));scale=read(j.at("scale"));if(mean.size()!=names.size()||scale.size()!=names.size())throw std::invalid_argument("feature dimension mismatch");for(double s:scale)if(s<=0)throw std::invalid_argument("invalid scale");if(j.at("feature_names").a.size()!=names.size())throw std::invalid_argument("feature schema mismatch");for(std::size_t i=0;i<names.size();++i)if(j.at("feature_names").a[i].s()!=names[i])throw std::invalid_argument("feature names mismatch");for(auto&layer:j.at("layers").a){std::vector<V>w;for(auto&row:layer.at("weight").a)w.push_back(read(row));weights.push_back(w);bias.push_back(read(layer.at("bias")));}std::vector<std::size_t>dims={names.size(),64,64,1};if(weights.size()!=3)throw std::invalid_argument("MLP layers mismatch");for(int k=0;k<3;++k){if(weights[k].size()!=dims[k+1]||bias[k].size()!=dims[k+1])throw std::invalid_argument("MLP dimensions mismatch");for(auto&r:weights[k])if(r.size()!=dims[k])throw std::invalid_argument("MLP row mismatch");}}
 double score(V x)const{if(x.size()!=names.size()||std::any_of(x.begin(),x.end(),[](double v){return !std::isfinite(v);}))throw std::invalid_argument("invalid MLP input");for(std::size_t k=0;k<x.size();++k)x[k]=(x[k]-mean[k])/scale[k];for(std::size_t k=0;k<weights.size();++k){V y=bias[k];for(std::size_t i=0;i<y.size();++i){for(std::size_t j=0;j<x.size();++j)y[i]+=weights[k][i][j]*x[j];if(k+1<weights.size())y[i]=std::max(0.,y[i]);}x=std::move(y);}if(!std::isfinite(x[0]))throw std::runtime_error("nonfinite score");return x[0];}
 int choose(const P&rem,const std::vector<V>&x,int pi,V&scores)const{
  const S candidates(rem.begin(),rem.end());
  if(rem.empty()||x.size()!=rem.size()||candidates.size()!=rem.size()||*candidates.begin()<0||!candidates.count(pi))
   throw std::invalid_argument("invalid MLP candidate set");
  scores.clear();
  double best=-std::numeric_limits<double>::infinity();for(auto&r:x){scores.push_back(score(r));best=std::max(best,scores.back());}P ties;for(std::size_t k=0;k<rem.size();++k)if(best-scores[k]<=tolerance)ties.push_back(rem[k]);return std::find(ties.begin(),ties.end(),pi)!=ties.end()?pi:*std::min_element(ties.begin(),ties.end());}
};
}
