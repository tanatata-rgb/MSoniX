#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <string>
#include <cstdio>
#include <cstdarg>
// Arduino ESP32 3.3.4 の実際のマクロ衝突を再現する。
#define DEFAULT 1
class Print {
public:
 virtual size_t write(uint8_t)=0;
 virtual size_t write(const uint8_t* p,size_t n){for(size_t i=0;i<n;i++)write(p[i]);return n;}
 size_t write(const char* p){return write((const uint8_t*)p,strlen(p));}
 size_t print(const char* p){return write(p);}
 size_t println(const char* p=""){return write(p)+write("\r\n");}
 size_t printf(const char* fmt,...){char b[1024];va_list args;va_start(args,fmt);int n=vsnprintf(b,sizeof(b),fmt,args);va_end(args);return n>=0&&n<(int)sizeof(b)?write((const uint8_t*)b,n):0;}
};
struct SerialMock {std::string out;size_t write(const uint8_t* p,size_t n){out.append((const char*)p,n);return n;}};
extern SerialMock Serial;
extern uint32_t fakeNow;
inline uint32_t millis(){return fakeNow;}
