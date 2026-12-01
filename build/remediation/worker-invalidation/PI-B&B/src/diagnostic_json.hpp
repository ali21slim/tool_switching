#pragma once
// Small, strict JSON value/parser used only by diagnostic capture/probe I/O.
#include <cctype>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
namespace diagnostic_json {
struct J {
    enum Type {Null,Bool,Number,String,Array,Object} type=Null;
    std::string text;
    std::vector<J> a;
    std::map<std::string,J> o;
    J()=default;
    J(int x):type(Number),text(std::to_string(x)){}
    J(std::uint64_t x):type(Number),text(std::to_string(x)){}
    J(bool x):type(Bool),text(x?"true":"false"){}
    J(const char* x):type(String),text(x){}
    J(std::string x):type(String),text(std::move(x)){}
    static J object(std::initializer_list<std::pair<const std::string,J>> values={}){J j;j.type=Object;j.o=values;return j;}
    static J array(){J j;j.type=Array;return j;}
    J& operator[](const std::string& key){if(type==Null)type=Object;if(type!=Object)throw std::invalid_argument("JSON object expected");return o[key];}
    const J& at(const std::string& key)const{if(type!=Object)throw std::invalid_argument("JSON object expected");return o.at(key);}
    std::string s()const{if(type!=String)throw std::invalid_argument("JSON string expected");return text;}
    std::uint64_t u()const{if(type!=Number || text.empty() || text.find_first_not_of("0123456789")!=std::string::npos)throw std::invalid_argument("JSON unsigned integer expected");return std::stoull(text);}
    int i()const{auto x=u();if(x>2147483647)throw std::invalid_argument("JSON integer too large");return static_cast<int>(x);}
    bool b()const{if(type!=Bool)throw std::invalid_argument("JSON Boolean expected");return text=="true";}
    static std::string quote(const std::string& v){std::ostringstream s;s<<'"';for(unsigned char c:v){if(c=='"'||c=='\\')s<<'\\'<<c;else if(c<32)s<<"\\u"<<std::hex<<std::setw(4)<<std::setfill('0')<<int(c)<<std::dec;else s<<c;}s<<'"';return s.str();}
    std::string dump()const{if(type==Null)return "null";if(type==String)return quote(text);if(type==Bool||type==Number)return text;std::string r=type==Array?"[":"{";bool first=true;if(type==Array){for(const auto& v:a){if(!first)r+=',';first=false;r+=v.dump();}}else{for(const auto& [k,v]:o){if(!first)r+=',';first=false;r+=quote(k)+":"+v.dump();}}return r+(type==Array?"]":"}");}
};
class Parser {
    const std::string& s;std::size_t p=0;
    void ws(){while(p<s.size()&&std::isspace(static_cast<unsigned char>(s[p])))++p;}
    char take(){if(p==s.size())throw std::invalid_argument("truncated JSON");return s[p++];}
    std::string string(){if(take()!='"')throw std::invalid_argument("JSON string expected");std::string r;for(;;){char c=take();if(c=='"')break;if(static_cast<unsigned char>(c)<32)throw std::invalid_argument("JSON control character");if(c=='\\'){c=take();if(c=='n')c='\n';else if(c=='r')c='\r';else if(c=='t')c='\t';else if(c=='b')c='\b';else if(c=='f')c='\f';else if(c=='u'){unsigned value=0;for(int i=0;i<4;++i){char h=take();value*=16;if(h>='0'&&h<='9')value+=h-'0';else if(h>='a'&&h<='f')value+=h-'a'+10;else if(h>='A'&&h<='F')value+=h-'A'+10;else throw std::invalid_argument("bad JSON unicode escape");}if(value>127)throw std::invalid_argument("non-ASCII JSON escape unsupported in diagnostic identifiers");c=static_cast<char>(value);}else if(c!='"'&&c!='\\'&&c!='/')throw std::invalid_argument("bad JSON escape");}r+=c;}return r;}
    J value(){ws();if(p==s.size())throw std::invalid_argument("missing JSON value");char c=s[p];if(c=='"')return J(string());if(c=='{'||c=='['){++p;J j=c=='{'?J::object():J::array();ws();char end=c=='{'?'}':']';if(p<s.size()&&s[p]==end){++p;return j;}for(;;){ws();if(c=='{'){auto key=string();ws();if(take()!=':')throw std::invalid_argument("JSON colon expected");if(j.o.count(key))throw std::invalid_argument("duplicate JSON key");j.o.emplace(key,value());}else j.a.push_back(value());ws();char sep=take();if(sep==end)break;if(sep!=',')throw std::invalid_argument("JSON comma expected");}return j;}
        for(const auto& token:{std::string("null"),std::string("true"),std::string("false")})if(s.compare(p,token.size(),token)==0){p+=token.size();return token=="null"?J():J(token=="true");}
        const std::size_t start=p;
        if(s[p]=='-')++p;
        auto digit=[&](){return p<s.size()&&s[p]>='0'&&s[p]<='9';};
        if(!digit())throw std::invalid_argument("JSON digit expected");
        if(s[p]=='0')++p;
        else while(digit())++p;
        if(p<s.size()&&s[p]=='.'){
            ++p;
            if(!digit())throw std::invalid_argument("JSON fractional digit expected");
            while(digit())++p;
        }
        if(p<s.size()&&(s[p]=='e'||s[p]=='E')){
            ++p;
            if(p<s.size()&&(s[p]=='+'||s[p]=='-'))++p;
            if(!digit())throw std::invalid_argument("JSON exponent digit expected");
            while(digit())++p;
        }
        J j;
        j.type=J::Number;
        j.text=s.substr(start,p-start);
        return j;
    }
public:explicit Parser(const std::string& v):s(v){}J parse(){auto j=value();ws();if(p!=s.size())throw std::invalid_argument("trailing JSON data");return j;}
};
inline J parse(const std::string& s){return Parser(s).parse();}
inline double parse_seconds(const std::string& text, bool allow_zero = true) {
    if (text.empty() || text.find_first_not_of("0123456789.eE+-") != std::string::npos)
        throw std::invalid_argument("Decimal time limit expected");
    std::size_t used = 0;
    const double result = std::stod(text, &used);
    if (used != text.size() || !std::isfinite(result) || result < 0 ||
        (!allow_zero && result == 0))
        throw std::invalid_argument("Invalid time limit");
    return result;
}
inline double parse_seconds(const J& value, bool allow_zero = true) {
    if (value.type != J::Number)
        throw std::invalid_argument("Numeric time limit expected");
    return parse_seconds(value.text, allow_zero);
}
inline J ints(const std::vector<int>& values){J j=J::array();for(int v:values)j.a.emplace_back(v);return j;}
inline std::vector<int> ints(const J& j){if(j.type!=J::Array)throw std::invalid_argument("JSON integer array expected");std::vector<int> v;for(const auto& x:j.a)v.push_back(x.i());return v;}
}
