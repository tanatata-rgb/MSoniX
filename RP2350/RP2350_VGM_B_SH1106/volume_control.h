#pragma once
#include <Arduino.h>
#include <LittleFS.h>
// Core0専用。ESPのNVSではなく既存LittleFSで保存する。
class VolumeController {
public:
 static constexpr uint8_t DEFAULT_VOLUME=80;
private:
 uint8_t value_=DEFAULT_VOLUME,saved_=DEFAULT_VOLUME;
public:
 uint8_t load() const{return value_;}
 void store(uint8_t v){if(v<=99)value_=v;}
 void restore(){File f=LittleFS.open("/.msonix-volume","r");if(f){int v=f.read();if(f.size()==1&&v>=0&&v<=99)value_=saved_=v;f.close();}}
 bool saveIfChanged(){if(value_==saved_)return true;File f=LittleFS.open("/.msonix-volume.tmp","w");if(!f)return false;bool ok=f.write(&value_,1)==1;f.close();if(ok)ok=LittleFS.rename("/.msonix-volume.tmp","/.msonix-volume");if(ok)saved_=value_;else LittleFS.remove("/.msonix-volume.tmp");return ok;}
};
// Q16精度を維持し、丸めにより目標ゲインへ収束させる。
class PCMVolume {
 int32_t gain_=0;
public:
 static int32_t target(uint32_t v){return int32_t(v*65536u/99u);}
 void reset(uint32_t v){gain_=target(v);}
 inline int32_t apply(int32_t v,int32_t t){int32_t d=t-gain_;if(d)gain_+=(d>0?(d+440):(d-440))/441;return gain_==65536?v:int32_t((int64_t(v)*gain_)>>16);}
};
