#pragma once
#include "Arduino.h"
#include <map>
#include <vector>
#include <memory>
struct FSInfo{size_t totalBytes,usedBytes;};
using Data=std::vector<uint8_t>;
class File{std::shared_ptr<Data>d;size_t p=0;public:File(){}File(std::shared_ptr<Data>x):d(x){}operator bool()const{return bool(d);}void close(){d.reset();}size_t size(){return d?d->size():0;}size_t position(){return p;}bool seek(size_t n){p=n;return d&&p<=d->size();}int available(){return d&&p<d->size()?d->size()-p:0;}int read(){return available()?(*d)[p++]:-1;}size_t read(uint8_t*b,size_t n){size_t i=0;for(;i<n&&available();i++)b[i]=read();return i;}size_t write(const uint8_t*b,size_t n){if(!d)return 0;if(p+n>d->size())d->resize(p+n);memcpy(d->data()+p,b,n);p+=n;return n;}};
struct Dir{std::vector<std::pair<std::string,size_t>>v;size_t i=0;bool next(){return i<v.size()&&++i;}String fileName(){return v[i-1].first;}size_t fileSize(){return v[i-1].second;}};
struct FS{std::map<std::string,std::shared_ptr<Data>>files;bool begin(){return true;}bool exists(const char*p){return files.count(p);}bool exists(String p){return exists(p.c_str());}bool remove(const char*p){return files.erase(p);}bool remove(String p){return remove(p.c_str());}File open(const char*p,const char*m){if(*m=='w')files[p]=std::make_shared<Data>();return exists(p)?File(files[p]):File();}File open(String p,const char*m){return open(p.c_str(),m);}bool rename(const char*a,const char*b){if(!exists(a))return false;files[b]=files[a];files.erase(a);return true;}bool rename(String a,String b){return rename(a.c_str(),b.c_str());}bool info(FSInfo&i){i.totalBytes=8000000;i.usedBytes=0;for(auto&x:files)i.usedBytes+=x.second->size();return true;}Dir openDir(const char*){Dir d;for(auto&x:files)d.v.push_back({x.first,x.second->size()});return d;}};extern FS LittleFS;
