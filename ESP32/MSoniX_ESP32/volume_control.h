#pragma once
#include <Arduino.h>
#include <atomic>
#include <Preferences.h>
// 設定の正本とPCMゲインを分離。将来DAC制御へ差し替え可能。
class VolumeController {
public:
 // Arduino.h の DEFAULT マクロとの衝突を避ける。初期値はここで一元管理。
 static constexpr uint8_t DEFAULT_VOLUME=99;
private:
 std::atomic<uint32_t> value_{DEFAULT_VOLUME}; uint8_t saved_=DEFAULT_VOLUME;
public:
 uint32_t load() const {return value_.load();}
 void store(uint32_t v){if(v<=99)value_.store(v);}
 void restore(){Preferences p;uint8_t v=DEFAULT_VOLUME;if(p.begin("msonix08",true)){v=p.getUChar("volume",DEFAULT_VOLUME);p.end();}if(v>99)v=DEFAULT_VOLUME;store(v);saved_=v;}
 bool saveIfChanged(){uint8_t v=load();if(v==saved_)return true;Preferences p;if(!p.begin("msonix08",false))return false;bool ok=p.putUChar("volume",v)==1;p.end();if(ok)saved_=v;return ok;}
};
class PCMVolume {
 int32_t gain_=32768;
public:
 static int32_t target(uint32_t v){return int32_t(v*32768u/99u);}
 void reset(uint32_t v){gain_=target(v);}
 inline int32_t apply(int32_t v,int32_t t){const int32_t diff=t-gain_;if(diff)gain_+=(diff>0?(diff+440):(diff-440))/441;return gain_==32768?v:(v*gain_)>>15;}
};
