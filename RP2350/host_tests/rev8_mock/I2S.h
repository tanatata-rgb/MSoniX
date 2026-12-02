#pragma once
#include "Arduino.h"
struct I2S{I2S(int){}bool begin(unsigned){return true;}void end(){}void setBCLK(int){}void setDATA(int){}void setBitsPerSample(int){}void setBuffers(int,int){}size_t write(const uint8_t*,size_t n){return n;}bool getUnderflow(){return false;}};
