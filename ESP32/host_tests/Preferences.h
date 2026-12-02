#pragma once
#include <stdint.h>
#include <stddef.h>
class Preferences {
public:
 static uint8_t value;static int writes;static bool fail;
 bool begin(const char*,bool){return !fail;}
 void end(){}
 uint8_t getUChar(const char*,uint8_t){return value;}
 size_t putUChar(const char*,uint8_t v){if(fail)return 0;value=v;++writes;return 1;}
};
