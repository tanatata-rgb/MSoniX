#pragma once
#include <cstdint>
#include <cstddef>
#include <cstring>
#include <cstdio>
#include <string>
#include <algorithm>
#include <deque>
using std::min;using std::max;using std::size_t;
#define INPUT_PULLUP 1
#define OUTPUT 1
#define HEX 16
inline int constrain(int v,int a,int b){return std::min(std::max(v,a),b);}
extern uint32_t tick;
inline uint32_t millis(){return tick;} inline uint32_t micros(){return tick*1000;} inline void delay(unsigned n){tick+=n;} inline void yield(){} inline void __dmb(){} inline void pinMode(int,int){} inline int digitalRead(int){return 1;}
class String {std::string s;public:String(){} String(const char*x):s(x){} String(std::string x):s(x){} const char*c_str()const{return s.c_str();} String substring(size_t i)const{return s.substr(i);} bool startsWith(const char*x)const{return s.find(x)==0;} void remove(size_t i,size_t n){s.erase(i,n);} friend String operator+(const String&a,const String&b){return a.s+b.s;} };
class Print{public:virtual size_t write(uint8_t)=0;virtual size_t write(const uint8_t*p,size_t n){for(size_t i=0;i<n;i++)write(p[i]);return n;} size_t print(const char*s){return write((const uint8_t*)s,strlen(s));}size_t print(char c){return write(c);} template<class T>size_t print(T n){return print(std::to_string(n).c_str());} size_t println(){return print("\r\n");} template<class T>size_t println(T n){return print(n)+println();} };
struct MockSerial:Print{std::string out;std::deque<uint8_t> in;using Print::write;operator bool()const{return true;}void begin(int){} int available(){return in.size();} int availableForWrite(){return 64;}int read(){if(in.empty())return -1;int c=in.front();in.pop_front();return c;}size_t readBytes(char*p,size_t n){size_t i=0;for(;i<n&&!in.empty();i++)p[i]=read();return i;}size_t write(uint8_t c)override{out+=char(c);return 1;}void feed(std::string s){for(auto c:s)in.push_back(c);}};extern MockSerial Serial;
struct RP{unsigned getFreeHeap(){return 100000;}unsigned getTotalHeap(){return 200000;}unsigned getUsedHeap(){return 100000;}};extern RP rp2040;
