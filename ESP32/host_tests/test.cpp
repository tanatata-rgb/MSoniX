#include "rev8_wire.h"
#include "volume_control.h"
#include <cassert>
#include <iostream>
SerialMock Serial;uint32_t fakeNow=0;Rev8Reply reply;
uint8_t Preferences::value=255;int Preferences::writes=0;bool Preferences::fail=false;
int feed(Rev8Input& in,const std::string& s){int r=0;for(unsigned char c:s)r=in.feed(c);return r;}
int main(){
 Rev8Input in;assert(feed(in,"@00a1 M V65\r\n")==1);assert(in.cr);assert(strcmp(rev8Unwrap(in.data),"M V65")==0);reply.print("OK ");reply.println("M");reply.printf("ONE\nTWO\n");assert(Serial.out=="@00a1 OK M\n@00a1 ONE\n@00a1 TWO\n");
 in.reset();assert(feed(in,std::string(160,'X')+"M V99\n")==-1);in.reset();assert(feed(in,"M V00\n")==1);assert(strcmp(rev8Unwrap(in.data),"M V00")==0);
 in.reset();feed(in,"M V");fakeNow+=2001;in.expire();assert(feed(in,"99\n")==-1);
 in.reset();assert(feed(in,"M\r V99\n")==-1);in.reset();assert(feed(in,"M V99\n")==1);
 assert(rev8Utf8("BTNAME 日本語"));assert(!rev8Utf8("\xc0\xaf"));assert(!rev8Utf8("\xed\xa0\x80"));assert(!rev8Utf8("\xf4\x90\x80\x80"));
 unsigned v;assert(rev8Digits("1FFFF",5,true,v)&&v==131071);assert(rev8Digits("65",2,false,v)&&v==65);assert(!rev8Digits("-1",2,false,v));assert(!rev8Digits("1Z",2,true,v));
 static_assert(VolumeController::DEFAULT_VOLUME==99,"preset changed");
 VolumeController vol;assert(vol.load()==99);vol.restore();assert(vol.load()==99);assert(vol.saveIfChanged()&&Preferences::writes==0);vol.store(65);assert(vol.load()==65&&Preferences::writes==0);assert(vol.saveIfChanged()&&Preferences::writes==1);assert(vol.saveIfChanged()&&Preferences::writes==1);VolumeController restored;restored.restore();assert(restored.load()==65);restored.store(100);assert(restored.load()==65);restored.store(12);Preferences::fail=true;assert(!restored.saveIfChanged());Preferences::fail=false;assert(restored.saveIfChanged()&&Preferences::writes==2);
 PCMVolume pcm;pcm.reset(99);for(int val=-49152;val<=49152;val+=97)assert(pcm.apply(val,PCMVolume::target(99))==val);pcm.reset(0);assert(pcm.apply(32767,0)==0);pcm.reset(99);int32_t gain=32768;for(int i=0;i<50000;i++){unsigned n=(i/1234)%100;int32_t t=PCMVolume::target(n);int32_t diff=t-gain;if(diff)gain+=(diff>0?(diff+440):(diff-440))/441;int32_t x=(i%98304)-49152;int32_t expected=gain==32768?x:(x*gain)>>15;assert(pcm.apply(x,t)==expected);}pcm.reset(99);for(int i=0;i<10000;i++)pcm.apply(32767,0);assert(pcm.apply(32767,0)==0);
 std::cout<<"Rev8 headers: tagged LF, overflow/timeout recovery, UTF8, fixed digits, save/restore/failure, 50000 PCM comparisons PASS\n";
}
