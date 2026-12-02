#include "Arduino.h"
#include "LittleFS.h"
#include "Wire.h"
#include <cassert>
#include <iostream>
#include <fstream>
#include <iterator>
uint32_t tick=0;MockSerial Serial;RP rp2040;FS LittleFS;WireType Wire1;
#include "RP2350_VGM_B_SH1106.ino"
static std::string command(std::string s){Serial.out.clear();Serial.feed(s+"\n");pollUSB();return Serial.out;}
static void has(std::string s,std::string t){if(s.find(t)==std::string::npos){std::cerr<<"expected "<<t<<" got "<<s;abort();}}
int main(int argc,char **argv){setup();has(command("@0001 STATUS"),"@0001 STATUS protocol=8");has(command("@0002 M V23"),"@0002 OK M");assert(volume.load()==23);has(command("@0003 M V2"),"ERR M ARG");has(command("@0004 M P"),"ERR M NO_TRACK");has(command("@0005 PLAYINFO ON 200"),"OK PLAYINFO ON");tick=300;pumpTelemetry();while(txPos<txLen)pumpOutput();std::cout<<Serial.out;has(command("@0006 DEBUG ON"),"OK DEBUG ON");tick+=6000;scheduleDiagnostics();while(txPos<txLen)pumpOutput();std::cout<<Serial.out;
 // Minimal valid VGM with 65535 sample wait; test transfer, select, deferred stop and replay.
 Data d(0x40,0);memcpy(d.data(),"Vgm ",4);d[8]=0x50;d[9]=1;d.push_back(0x61);d.push_back(0xff);d.push_back(0xff);d.push_back(0x66);
 char cmd[100];snprintf(cmd,sizeof(cmd),"@0010 PUT demo.vgm %zu %08lx",d.size(),(unsigned long)(crcUpdate(0xffffffff,d.data(),d.size())^0xffffffff));has(command(cmd),"@0010 READY");Serial.out.clear();for(auto c:d)Serial.in.push_back(c);pollUSB();has(Serial.out,"@0010 OK SAVED");has(command("@0011 SELECT demo.vgm"),"@0011 OK SELECT PLAY");assert(trackGen==1&&playbackEnabled);has(command("@0012 M S17"),"OK M");assert(solo==17);has(command("@0013 M S17"),"OK M");assert(solo==17);has(command("@0014 M S00"),"OK M");assert(solo==0);assert(command("@0015 M X").empty());Serial.out.clear();for(int i=0;i<180;i++)loop();has(Serial.out,"@0015 OK M");assert(trackGen==1&&!playbackEnabled);has(command("@0016 M P"),"@0016 OK M");assert(trackGen==2&&playbackEnabled);std::cout<<"mock commands PASS\n";
 if(argc>1){
  std::ifstream in(argv[1],std::ios::binary);Data song((std::istreambuf_iterator<char>(in)),{});assert(!song.empty());LittleFS.files["/scsq.vgz"]=std::make_shared<Data>(song);
  has(command("@0017 M X"),"");for(int i=0;i<180;i++)loop();has(command("@0018 M R0"),"OK M");has(command("@0019 SELECT scsq.vgz"),"OK SELECT PLAY");assert(streaming&&trackGen==3);
  for(int i=0;i<22000&&playbackEnabled;i++){tick+=6;loop();}
  assert(done&&!streamError&&frames==5080982);std::cout<<"SCSQ VGZ sketch playback frames="<<frames<<" PASS (mock I2S/USB/FS)\n";
 }
}
