#include <Arduino.h>
#include <soc/soc.h>
#include <soc/gpio_reg.h>
#include <atomic>
#include "track_display.h"
#include <LittleFS.h>
#include <Wire.h>
#include <U8g2lib.h>
#include <Preferences.h>
#include "bt_setup.h"
#include "rev8_wire.h"
#include "volume_control.h"
Rev8Reply reply;
#include <esp_partition.h>
#include <esp_log.h>
#include <esp_bt.h>
#include <esp_system.h>
#include <freertos/semphr.h>
#include "uzlib.h"
#include <esp_heap_caps.h>
#include "bt_devices.h"
#include <freertos/FreeRTOS.h>
#include <freertos/stream_buffer.h>
#include "emu2413.h"
#include "emu2149.h"
#include "emu2212.h"
#include "scc_vgm.h"
constexpr uint32_t RATE=44100, BLOCK=256, CAP=16384;
// 出力バックエンドの起動境界。I2S実装・GPIO追加は将来、A2DPと排他。
class A2DPOutput {
 BluetoothA2DPSource device;
public:
 template<class StateCallback,class AudioCallback>
 void begin(BtDevices &manager,StateCallback state,AudioCallback audio){
  manager.begin(device);
  device.set_on_audio_state_changed(state);
  device.set_local_name("MSoniX-ESP32");
  device.set_data_callback_in_frames(audio);
  device.start();
 }
 BluetoothA2DPSource& source(){return device;}
 bool connected() const;
 // 現行の送信待ち・リング構造を維持。将来のI2Sは別バックエンドで実装する。
 static size_t submit(StreamBufferHandle_t queue,const uint8_t* pcm,size_t n,TickType_t wait){return xStreamBufferSend(queue,pcm,n,wait);}
};
using AudioOutput=A2DPOutput;
static AudioOutput audioOutput;
BtDevices* BtDevices::instance=nullptr;
static BtDevices bluetooth;
bool A2DPOutput::connected() const{return bluetooth.connected();}
static char btBootName[97]={};
static void loadBtBootName(){
 Preferences prefs;
 if(prefs.begin("msonix07",true)){
  prefs.getString("name",btBootName,sizeof(btBootName));
  prefs.end();
 }
}
StreamBufferHandle_t ring;
OPLL *fm; PSG *psg; SCC *scc;
portMUX_TYPE mux=portMUX_INITIALIZER_UNLOCKED;
uint32_t under=0, missing=0, bufferMin=CAP;
static bool bufferObserved=false; // muxで保護
// LOLIN32内蔵LED（GPIO5、LOW点灯）。別基板では変更可能。
#ifndef MSONIX_UNDER_LED_PIN
#define MSONIX_UNDER_LED_PIN 5
#endif
#ifndef MSONIX_UNDER_LED_ACTIVE
#define MSONIX_UNDER_LED_ACTIVE LOW
#endif
static constexpr uint32_t UNDER_LED_MS=500;
static void pollUnderLed(){
 static uint32_t lastUnder=0, lastTime=0;
 static bool lit=false;
 uint32_t current;
 portENTER_CRITICAL(&mux);current=under;portEXIT_CRITICAL(&mux);
 const uint32_t now=millis();
 if(current!=lastUnder){
  lastUnder=current;lastTime=now;
  if(!lit){digitalWrite(MSONIX_UNDER_LED_PIN,MSONIX_UNDER_LED_ACTIVE);lit=true;}
 }
 if(lit && now-lastTime>=UNDER_LED_MS){
  digitalWrite(MSONIX_UNDER_LED_PIN,!MSONIX_UNDER_LED_ACTIVE);lit=false;
 }
}
std::atomic<uint32_t> audioCalls{0}, audioBytes{0}, renderStage{0}, sendTimeouts{0};
std::atomic<bool> switching{false};
std::atomic<uint32_t> switchEpoch{0};
uint32_t audioEpoch=0; // コールバック専用
bool primed=false; // Bluetooth callback only
// 起動診断: 固定領域のみ。再生中のUART出力なし。
struct StartTrace {
 uint32_t t0, ready, prime, firstUnder, minBytes, maxGap, lastCb, maxRender, maxSend;
 uint32_t scan, write, alloc0, allocEnd, underCount, missingCount, samples, bins[20];
 bool active, valid, primedSeen;
};
static StartTrace trace{};
// 実験用: 楽曲準備後、BTへ無音を送りながら待つ。0で従来動作。
#ifndef MSONIX_START_SETTLE_MS
#define MSONIX_START_SETTLE_MS 500
#endif
static uint32_t startPrepUs=0;
static void traceBegin(uint32_t alloc){
 portENTER_CRITICAL(&mux);trace=StartTrace{};trace.t0=micros();trace.minBytes=CAP;
 trace.alloc0=alloc;trace.active=true;trace.valid=true;
 for(unsigned i=0;i<20;i++)trace.bins[i]=CAP+1;
 portEXIT_CRITICAL(&mux);
}
// mux取得済みの呼び出し専用。準備完了から2秒を観測する。
static bool traceLive(uint32_t now){
 if(!trace.active)return false;
 if(trace.ready && now-trace.t0-trace.ready>=2000000u){trace.active=false;return false;}
 return true;
}
uint32_t absval(int32_t v){return v<0?-v:v;}
SemaphoreHandle_t stateLock, requestDone;
std::atomic<int> request{0};
String requestPath; bool requestOK=false;
portMUX_TYPE ringMux=portMUX_INITIALIZER_UNLOCKED;
File trackFile;
uint32_t trackSize=0, cacheStart=0, cacheLen=0;
bool streaming=false, fsOK=false;
String activePath;
std::atomic<bool> playing{false}, endEvent{false};
std::atomic<uint8_t> repeatMode{2};
// 07N: 本体操作専用のマスター音量。99は07Mと同じ等倍、起動時は99。
static VolumeController masterVolume;
static uint32_t trackGen=0, genCounter=0, selectedSize=0;
static std::atomic<bool> rhythmNow{false};
static uint16_t pseq=0;
static void diagReset();
static void cancelDebugOutput();
static void sendTrack();
static void sendPlayInfo();
// 17CHの実効ミュート。loopが更新、renderTaskがブロック境界で取得。
static std::atomic<uint32_t> partMute{0};
// -1: 通常、0: フェード完了（無音維持）、正: BTへ渡す残りサンプル数。
static std::atomic<int32_t> fadeRemaining{-1};
uint32_t pos=256, waitSamples=0, songFrames=0;
bool done=true, useFM=false, usePSG=false, useSCC=false;
std::atomic<uint32_t> played{0}, errorOffset{0};
std::atomic<bool> finished{false};
void initNotes(){
 OPLL_reset(fm); PSG_reset(psg); SCC_reset(scc);
 PSG_setVolumeMode(psg,2); SCC_set_quality(scc,4);
}
void sccWrite(uint8_t p,uint8_t a,uint8_t v){
 vgmSccWrite(scc,p,a,v);
}
struct GzipState {
 uzlib_uncomp dec;
 uint8_t input[2048], dict[32768], output[1024];
 uint32_t filePos, remaining, off, avail, produced, begin, end, crc;
 bool finished;
};
static GzipState *decoder=nullptr;
#define gzState (*decoder)
// 07I: gzip入力・非圧縮VGM読込・停止中PUTACKで同じ2048Bを排他的に使用。
// VGZのopen時はGzipState全体を初期化し、VGMのopen時はcacheLen=0。
// PUTACKは再生タスクのstop完了後だけ使用する。辞書・出力・snapshot形式は変更しない。
static constexpr size_t WORK_BYTES=sizeof(GzipState::input);
static inline uint8_t *workBuffer(){return gzState.input;}
// 同じデコーダ領域へ復元する。生ポインタを含むため同一再生セッション専用。
static const char *snapPath="/.msonix-loop.tmp";
static const char *loopStatus="NONE";
static uint32_t loopCalls=0,loopPass=0,loopEnd=0,loopFallback=0,loopHits=0,loopRaw=0;
static uint32_t loopWriteUs=0,loopRestoreUs=0,loopRestoreMax=0,loopScanUs=0,loopBytes=0,loopReadBytes=0,loopFree=0,loopBefore=0,loopAfter=0,loopFallbackUs=0,loopVerifyUs=0;
static uint32_t loopCRC=0;
static bool loopReady=false;
static void clearLoopSnapshot(){
 loopReady=false;loopStatus="NONE";loopCalls=loopPass=loopEnd=loopFallback=loopHits=loopRaw=0;
 loopWriteUs=loopRestoreUs=loopRestoreMax=loopScanUs=loopBytes=loopReadBytes=loopFree=loopBefore=loopAfter=loopFallbackUs=loopVerifyUs=loopCRC=0;
}
static bool captureLoopSnapshot(){
 ++loopCalls;loopReady=false;uint32_t t=micros();
 LittleFS.remove(snapPath);loopFree=LittleFS.totalBytes()-LittleFS.usedBytes();
 if(loopFree<sizeof(GzipState)+8192){loopStatus="NO_SPACE";return false;}
 loopCRC=~uzlib_crc32(reinterpret_cast<const uint8_t*>(&gzState),sizeof(GzipState),~0u);
 File f=LittleFS.open(snapPath,"w");if(!f){loopStatus="OPEN_WRITE_FAIL";return false;}
 loopBytes=f.write(reinterpret_cast<const uint8_t*>(&gzState),sizeof(GzipState));f.close();
 loopWriteUs=micros()-t;
 File check=LittleFS.open(snapPath,"r");bool ok=check && check.size()==sizeof(GzipState) && loopBytes==sizeof(GzipState);check.close();
 loopReady=ok;loopStatus=ok?"READY":"WRITE_FAIL";return ok;
}
static bool restoreLoopSnapshot(){
 if(!loopReady)return false;
 uint32_t t=micros();loopBefore=xStreamBufferBytesAvailable(ring);loopReadBytes=0;
 File f=LittleFS.open(snapPath,"r");
 bool ok=f && f.size()==sizeof(GzipState);
 if(ok)loopReadBytes=f.read(reinterpret_cast<uint8_t*>(&gzState),sizeof(GzipState));
 f.close();ok=ok && loopReadBytes==sizeof(GzipState);
 uint32_t v=micros();if(ok)ok=(~uzlib_crc32(reinterpret_cast<const uint8_t*>(&gzState),sizeof(GzipState),~0u)==loopCRC);loopVerifyUs=micros()-v;
 loopRestoreUs=micros()-t;if(loopRestoreUs>loopRestoreMax)loopRestoreMax=loopRestoreUs;
 loopAfter=xStreamBufferBytesAvailable(ring);
 if(!ok){loopReady=false;loopStatus="READ_OR_CRC_FAIL";return false;}
 ++loopHits;return true;
}
static uint32_t gzCRC;
static uint32_t gzDataStart, gzDataLength;
// 診断は保持し、Managerの通信には混入させない。
static const char *vgzStage="NONE";
static uint32_t diagHeap=0,diagLargest=0,diagSize=0,diagOut=0,diagIn=0,diagRemain=0,diagMagic=0,diagFlags=0,diagExpected=0,diagCRC=0,diagExpectedCRC=0;
static int diagStatus=0;
static bool vgzFail(const char *stage){vgzStage=stage;return false;}
static void vgzInfo(){
 reply.printf("VGZ stage=%s need=%u heap=%u largest=%u file=%u flags=%02x expected=%u status=%d out=%u in=%u remaining=%u magic=%08lx crc=%08lx expected_crc=%08lx\n",vgzStage,(unsigned)sizeof(GzipState),(unsigned)diagHeap,(unsigned)diagLargest,(unsigned)diagSize,(unsigned)diagFlags,(unsigned)diagExpected,diagStatus,(unsigned)diagOut,(unsigned)diagIn,(unsigned)diagRemain,(unsigned long)diagMagic,(unsigned long)diagCRC,(unsigned long)diagExpectedCRC);
}
// gzipヘッダと末尾は従来通り自前で検証。uzlibには生DEFLATEを渡す。
static uint32_t crcUpdate(uint32_t crc,const void *data,unsigned n){return ~uzlib_crc32(data,n,~crc);}
static int gzipInput(uzlib_uncomp *d){
 auto &g=gzState;
 if(!g.remaining)return -1;
 size_t n=min(uint32_t(sizeof(g.input)),g.remaining);
 if(!trackFile.seek(g.filePos)||trackFile.read(g.input,n)!=n)return -1;
 g.filePos+=n;g.remaining-=n;d->source=g.input+1;d->source_limit=g.input+n;
 return g.input[0];
}
static bool refillGzip(){
 auto &g=gzState;
 if(g.finished)return false;
 g.dec.dest_start=g.dec.dest=g.output;
 g.dec.dest_limit=g.output+sizeof(g.output);
 int st=uzlib_uncompress(&g.dec);
 size_t out=g.dec.dest-g.output;
 g.begin=g.produced;g.produced+=out;g.end=g.produced;
 g.crc=crcUpdate(g.crc,g.output,out);
 diagStatus=st;diagOut=g.produced;diagIn=g.filePos;diagRemain=g.remaining;diagCRC=g.crc;
 if(st<0||g.dec.eof)return vgzFail("INFLATE");
 if(g.produced>trackSize)return vgzFail("OUTPUT_SIZE");
 if(st==TINF_DONE){g.finished=true;if(g.produced!=trackSize)return vgzFail("FINAL_SIZE");if(g.crc!=gzCRC)return vgzFail("CRC");if(g.remaining||g.dec.source!=g.dec.source_limit)return vgzFail("TRAILING_INPUT");}
 if(!out&&!g.finished)return vgzFail("NO_PROGRESS");
 return out||g.finished;
}
static bool openTrackPath(const char *path){
 if(trackFile)trackFile.close();cacheLen=0;
 vgzStage="OPEN";diagHeap=diagLargest=diagSize=diagOut=diagIn=diagRemain=diagMagic=diagFlags=diagExpected=diagCRC=diagExpectedCRC=0;diagStatus=0;
 streaming=strlen(path)>=4&&!strcasecmp(path+strlen(path)-4,".vgz");
 trackFile=LittleFS.open(path,"r");if(!trackFile)return vgzFail("OPEN_FILE");
 trackSize=trackFile.size();diagSize=trackSize;
 if(streaming){
  diagHeap=ESP.getFreeHeap();diagLargest=heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);
  if(!decoder)return vgzFail("ALLOC"); // 起動時に確保した領域を再利用
  vgzStage="GZIP_HEADER";
  uint32_t size=trackSize;uint8_t h[10],tail[8];
  if(size<18 || trackFile.read(h,10)!=10 || h[0]!=31 || h[1]!=139 || h[2]!=8 || (h[3]&224))return false;
  diagFlags=h[3];
  auto byte=[&]()->int {return trackFile.position()<size-8?trackFile.read():-1;};
  if(h[3]&4){int a=byte(),b=byte();if(a<0||b<0)return false;for(int n=a+256*b;n--;){if(byte()<0)return false;}}
  for(int flag=8;flag<=16;flag*=2)if(h[3]&flag){int c;do{c=byte();if(c<0)return false;}while(c);}
  if(h[3]&2){if(byte()<0||byte()<0)return false;}
  uint32_t start=trackFile.position();if(start>=size-8 || !trackFile.seek(size-8)||trackFile.read(tail,8)!=8)return false;
  gzCRC=0;trackSize=0;for(int i=0;i<4;i++){gzCRC|=uint32_t(tail[i])<<(8*i);trackSize|=uint32_t(tail[i+4])<<(8*i);}
  diagExpected=trackSize;diagExpectedCRC=gzCRC;vgzStage="FIRST_INFLATE";
  memset(&gzState,0,sizeof(gzState));uzlib_uncompress_init(&gzState.dec,gzState.dict,sizeof(gzState.dict));gzState.dec.source=gzState.dec.source_limit=gzState.input;gzState.dec.source_read_cb=gzipInput;gzState.filePos=start;gzState.remaining=size-8-start;
  gzDataStart=start;gzDataLength=size-8-start;
  if(trackSize<0x40)return vgzFail("ISIZE");if(!refillGzip())return false;
 }
 done=false;
 return true;
}

void closeTrack(){clearLoopSnapshot();if(trackFile)trackFile.close();cacheLen=0;done=true;playing.store(false);}
uint8_t at(uint32_t p){
 if(!trackFile || p>=trackSize){done=true;errorOffset.store(p);return 0;}
 if(streaming){if(p<gzState.begin){done=true;errorOffset.store(p);return 0;}while(p>=gzState.end){if(!refillGzip()){done=true;errorOffset.store(p);return 0;}}if(p<gzState.begin||p>=gzState.end){done=true;errorOffset.store(p);return 0;}return gzState.output[p-gzState.begin];}
 if(p<cacheStart || p>=cacheStart+cacheLen){if(!trackFile.seek(p)){done=true;errorOffset.store(p);return 0;}cacheStart=p;cacheLen=trackFile.read(workBuffer(),WORK_BYTES);if(!cacheLen){done=true;errorOffset.store(p);return 0;}}
 return workBuffer()[p-cacheStart];
}
uint32_t le32(uint32_t p){uint32_t v=0;for(unsigned i=0;i<4;i++)v|=uint32_t(at(p+i))<<(8*i);return v;}
uint32_t loopPosition=0;
// 曲ヘッダーの時間情報。切替完了後にUIが参照する。
static uint32_t panelTotalSamples=0,panelLoopSamples=0;
static uint32_t telemetryLoops=0; // 再生タスク専用: 実際のループ復帰回数
static uint32_t repeatFadeLeft=0; // 再生タスク専用。3周目の先頭PCMから減衰する。
static std::atomic<bool> repeatFadeTail{false};
static std::atomic<bool> repeatFading{false};
static std::atomic<uint32_t> repeatFadeTailStart{0};
static void repeatLoop(){
 pos=loopPosition;
 ++telemetryLoops;
 if(repeatMode.load()==1 && telemetryLoops>=2 && !repeatFadeLeft && fadeRemaining.load()<0){
  repeatFadeLeft=RATE;
  repeatFading.store(true);
 }
}
bool startTrack(const String &path){
 if(!bluetooth.connected())return false;
 closeTrack();rhythmNow.store(false);telemetryLoops=0;endEvent.store(false);errorOffset.store(0);finished.store(false);played.store(0);
 if(!openTrackPath(path.c_str())){closeTrack();return false;}
 diagMagic=le32(0);if(diagMagic!=0x206d6756){vgzStage="VGM_MAGIC";closeTrack();return false;}
 uint32_t off=le32(0x34);pos=off?0x34+off:0x40;uint32_t lp=le32(0x1c);loopPosition=lp?0x1c+lp:0;loopRaw=lp;
 if(loopPosition<pos||loopPosition>=trackSize)loopPosition=0;
 panelTotalSamples=le32(0x18);panelLoopSamples=loopPosition?le32(0x20):0;
 if(panelLoopSamples>panelTotalSamples)panelLoopSamples=0;
 if(done||pos>=trackSize){vgzStage="VGM_OFFSET";closeTrack();return false;}
 // ヘッダーが短い旧VGMでは演奏データをSCCフラグと誤認しない。
 const uint32_t version=le32(8);
 const uint32_t sccClock=vgmSccHasClock(version,pos,trackSize)?le32(0x9c):0;
 if(done){vgzStage="VGM_HEADER";closeTrack();return false;}

 // 再生開始前に先読みして保存。演奏中はFlashへの書き込みなし。
 if(streaming && loopPosition){
  uint32_t t=micros();at(loopPosition);loopScanUs=micros()-t;
  if(!done)captureLoopSnapshot();else loopStatus="SCAN_FAIL";
  errorOffset.store(0);
  if(!openTrackPath(path.c_str())){closeTrack();return false;}
 }
 vgzStage="OK";initNotes();vgmSccInitMode(scc,sccClock);waitSamples=songFrames=0;useFM=usePSG=useSCC=false;activePath=path;playing.store(true);return true;
}

// VGMの待ち時間を44.1kHzのサンプル単位で処理する。
void commands(){
 unsigned guard=0;
 while(!waitSamples && !done){
  if(++guard>65536){done=true;errorOffset.store(pos);break;}
  uint32_t commandOffset=pos;
  if(pos>=trackSize){done=true;errorOffset.store(commandOffset);break;}
  uint8_t c=at(pos++);
  if(streaming && loopPosition){
   if(commandOffset==loopPosition)++loopPass;
  }
  unsigned n=(c==0x51||c==0xa0||c==0x61)?2:(c==0xd2?3:0);
  if(pos+n>trackSize){done=true;errorOffset.store(commandOffset);break;}
  if(c==0x51){uint8_t a=at(pos++),v=at(pos++);OPLL_writeReg(fm,a,v);useFM=true;}
  else if(c==0xa0){uint8_t a=at(pos++),v=at(pos++);PSG_writeReg(psg,a&15,v);usePSG=true;}
  else if(c==0xd2){uint8_t p=at(pos++),a=at(pos++),v=at(pos++);sccWrite(p,a,v);useSCC=true;}
  else if(c==0x61){uint8_t lo=at(pos++),hi=at(pos++);waitSamples=uint32_t(lo)|(uint32_t(hi)<<8);}
  else if(c==0x62)waitSamples=735;
  else if(c==0x63)waitSamples=882;
  else if(c>=0x70&&c<=0x7f)waitSamples=(c&15)+1;
  else if(c==0x66){
   if(!streaming && loopPosition){repeatLoop();}
   else {
    done=true;
    if(streaming){
     // 曲末のサイズ・CRC検証は従来通り。
     bool valid=true;
     while(!gzState.finished){if(!refillGzip()){errorOffset.store(pos);valid=false;break;}}
     if(valid && loopPosition && !errorOffset.load()){
      ++loopEnd;
      // ファイルを開き直さず、既存のデコーダ領域だけを再初期化する。
      // 音源・PCMリング・Bluetoothの状態は維持する。
      if(restoreLoopSnapshot()){done=false;repeatLoop();continue;}
      ++loopFallback;uint32_t fallbackStart=micros();
      memset(&gzState,0,sizeof(gzState));
      uzlib_uncompress_init(&gzState.dec,gzState.dict,sizeof(gzState.dict));
      gzState.dec.source=gzState.dec.source_limit=gzState.input;
      gzState.dec.source_read_cb=gzipInput;
      gzState.filePos=gzDataStart;gzState.remaining=gzDataLength;
      done=false;
      at(loopPosition); // ループ位置まで再展開。失敗時はat()が停止する。
      if(!done){repeatLoop();}loopFallbackUs=micros()-fallbackStart;
     }
    }
   }
  }
  else {done=true;errorOffset.store(commandOffset);}
 }
}
std::atomic<bool> meters{true};
// 診断時のみ各音源を32フレームに1回計測。差分は符号なしでCCOUNTの周回を扱う。
static inline __attribute__((always_inline)) uint32_t readRenderCycles(){
 uint32_t v;
 __asm__ __volatile__("rsr.ccount %0" : "=a"(v) :: "memory");
 return v;
}
struct Stats { uint32_t probes=0, fmCycles=0, psgCycles=0, sccCycles=0; uint64_t work=0; uint32_t blocks=0,maxUs=0,miss=0,peak=0,clip=0,resetMax=0,sendMax=0,ch[17]={}; };
Stats published;
static std::atomic<bool> diagCollect{false};
static std::atomic<uint32_t> diagToken{0};
// DEBUGとは独立したピーク集計。muxで保護し、動的確保は行わない。
static std::atomic<bool> telemetryEnabled{false};
static uint32_t telemetryPeak[17]={}, telemetryLoopSnapshot=0, telemetryFrames=0;
// OLED専用の小さなピーク集計。PLAYINFOのON/OFF・集計周期とは独立。
static std::atomic<bool> panelEnabled{false};
static uint8_t panelPeaks[17]={};
static void panelTrackResult(int op,bool ok);
static void panelInvalidateList();
static void panelRefreshList();
static void panelBusy(bool uploading);
static void panelInfo();
static void panelCancelFade();
static void queueUsbFade(const char *name);
static bool usbFadeBusy();
static uint32_t telemetryPeriod=200, telemetryLast=0;
// 応答直後は通知を控え、連続コマンドを優先する。
static uint32_t telemetryCommandEnd=0;
static constexpr uint32_t TELEMETRY_COMMAND_GUARD_MS=100;
static void clearTelemetry(){
 portENTER_CRITICAL(&mux);
 memset(telemetryPeak,0,sizeof(telemetryPeak));telemetryLoopSnapshot=0;telemetryFrames=0;
 portEXIT_CRITICAL(&mux);
}
int active=4;
bool activeMeters=true;
static_assert(sizeof(Frame)==4,"Expected stereo 16-bit PCM");
static size_t receivePCM(void* frames,size_t bytes){portENTER_CRITICAL(&ringMux);size_t n=xStreamBufferReceive(ring,frames,bytes,0);portEXIT_CRITICAL(&ringMux);return n;}
// 確保失敗の通知ではログ出力や追加のメモリ確保をしない。
std::atomic<uint32_t> allocFails{0}, allocLastSize{0}, allocLastCaps{0};
std::atomic<int> mediaState{-1};
static void allocFailed(size_t size,uint32_t caps,const char*){
 allocLastSize.store(size);allocLastCaps.store(caps);allocFails.fetch_add(1);
}
static void onAudioState(esp_a2d_audio_state_t state,void*){mediaState.store((int)state);}
int32_t getAudio(Frame* frames,int32_t count){
 audioCalls.fetch_add(1);
 if(count<=0)return 0;
 size_t bytes=size_t(count)*sizeof(Frame), monoBytes=size_t(count)*sizeof(int16_t);
 uint32_t epoch=switchEpoch.load();
 if(epoch!=audioEpoch){audioEpoch=epoch;primed=false;}
 const bool drainingRepeatFade=repeatFadeTail.load();
 if(switching.load() || (!playing.load() && !drainingRepeatFade)){
  receivePCM(frames,monoBytes);
  memset(frames,0,bytes);primed=false;return count;
 }
 if(!primed && xStreamBufferBytesAvailable(ring)>=CAP-512)primed=true;
 size_t got=(primed || drainingRepeatFade)?receivePCM(frames,monoBytes):0;
 // PCMを出力領域の前半に読み、後ろから左右同値のフレームへ展開する。
 // memcpyで型の別名参照を避け、未取得分は無音にする。
 size_t samples=got/sizeof(int16_t);
 for(size_t i=size_t(count);i>0;--i){
  int16_t v=0;
  if(i<=samples)memcpy(&v,reinterpret_cast<const uint8_t*>(frames)+(i-1)*sizeof(v),sizeof(v));
  frames[i-1].channel1=frames[i-1].channel2=v;
 }
 // 07N: フェードだけはPCM取り出し後に適用し、リング内の末尾を切らない。
 // A2DPコールバック内で待機・FS・UART操作は行わない。通常時は追加演算なし。
 int32_t left=fadeRemaining.load();
 if(left>=0){
  int32_t next=left;
  for(int32_t i=0;i<count;i++){
   // int16 * 44100 は符号付き32bitに収まる。最後のサンプルはゼロ。
   if(next>0)--next;
   int16_t v=int16_t((int32_t(frames[i].channel1)*next)/int32_t(RATE));
   frames[i].channel1=frames[i].channel2=v;
  }
  // 曲切替で通常状態へ戻された場合は古い値を書き戻さない。
  fadeRemaining.compare_exchange_strong(left,next);
 }
 audioBytes.fetch_add(samples*sizeof(Frame)); // 従来と同じステレオ換算
 if(primed){
  uint32_t remain=xStreamBufferBytesAvailable(ring);
  portENTER_CRITICAL(&mux);if(diagCollect.load()){bufferObserved=true;if(remain<bufferMin)bufferMin=remain;}
  if(samples<size_t(count)){under++;missing+=size_t(count)-samples;}
  uint32_t now=micros();
  if(traceLive(now) && trace.ready){
   uint32_t elapsed=now-trace.t0;
   if(!trace.primedSeen){trace.prime=elapsed;trace.primedSeen=true;}
   else {uint32_t gap=now-trace.lastCb;if(gap>trace.maxGap)trace.maxGap=gap;}
   trace.lastCb=now;trace.samples++;
   if(remain<trace.minBytes)trace.minBytes=remain;
   unsigned bin=(elapsed-trace.ready)/100000u;
   if(bin<20 && remain<trace.bins[bin])trace.bins[bin]=remain;
   if(samples<size_t(count)){if(!trace.underCount)trace.firstUnder=elapsed;trace.underCount++;trace.missingCount+=size_t(count)-samples;}
   trace.allocEnd=allocFails.load();
  }
  portEXIT_CRITICAL(&mux);
 }
 return count;
}
void renderTask(void*){
 int16_t pcm[BLOCK]; Stats local; uint32_t probePhase=0;
 PCMVolume pcmVolume; pcmVolume.reset(masterVolume.load());
 for(;;){
  int req=request.exchange(0);
  if(req){
   partMute.store(0);
   clearTelemetry();
   xSemaphoreTake(stateLock,portMAX_DELAY);
   portENTER_CRITICAL(&ringMux);xStreamBufferReset(ring);portEXIT_CRITICAL(&ringMux);
   repeatFadeLeft=0;repeatFadeTail.store(false);repeatFading.store(false);
   if(req==1){
    pcmVolume.reset(masterVolume.load()); // 停止中の設定変更も次曲の先頭から反映
    traceBegin(allocFails.load());requestOK=startTrack(requestPath);
    portENTER_CRITICAL(&mux);startPrepUs=micros()-trace.t0;portEXIT_CRITICAL(&mux);
    // switching=true のままなので getAudio は無音を返す。
    // 音源の生成・PCM充填は待機終了後に開始する。
    if(requestOK && MSONIX_START_SETTLE_MS>0){
     xSemaphoreGive(stateLock);
     vTaskDelay(pdMS_TO_TICKS(MSONIX_START_SETTLE_MS)+1);
     xSemaphoreTake(stateLock,portMAX_DELAY);
    }
    portENTER_CRITICAL(&mux);trace.scan=loopScanUs;trace.write=loopWriteUs;
    trace.ready=micros()-trace.t0; if(!trace.ready)trace.ready=1;
    trace.allocEnd=allocFails.load();if(!requestOK)trace.active=false;portEXIT_CRITICAL(&mux);
   }
   else {closeTrack();finished.store(false);endEvent.store(false);requestOK=true;portENTER_CRITICAL(&mux);trace.active=false;portEXIT_CRITICAL(&mux);}
   xSemaphoreGive(stateLock);switchEpoch.fetch_add(1);fadeRemaining.store(-1);switching.store(false);xSemaphoreGive(requestDone);
  }
  bool meter=meters.load();
  portENTER_CRITICAL(&mux);activeMeters=meter;portEXIT_CRITICAL(&mux);
  renderStage.store(1);
  xSemaphoreTake(stateLock,portMAX_DELAY);
  if(!playing.load() || switching.load()) {xSemaphoreGive(stateLock);vTaskDelay(pdMS_TO_TICKS(10)>0?pdMS_TO_TICKS(10):1);continue;}
  renderStage.store(2);
  const bool collect=diagCollect.load();const uint32_t token=diagToken.load();
  uint32_t start=micros();
  // 音量目標はブロックごとに取得。音源出力3本はint16なのでQ15乗算は32bitで安全。
  const int32_t targetGain=PCMVolume::target(masterVolume.load());
  const uint32_t mute=partMute.load();
  if(fm) fm->output_mute=(mute&511u)|((mute&64u)<<3)|((mute&128u)<<3)|((mute&128u)<<4)|((mute&256u)<<4)|((mute&256u)<<5);
  if(psg) psg->output_mute=(mute>>9)&7u;
  if(scc) scc->output_mute=(mute>>12)&31u;
  bool repeatFaded=false;
  // 256フレームごとに測定位置をずらし、周期処理との同期を避ける。
  const uint32_t probeAt=collect ? ((probePhase++) & 31u) : 32u;
  for(uint32_t i=0;i<BLOCK;i++){
   // メーター計測だけ4サンプルに1回。音源計算とPCM生成は毎サンプル行う。
   const bool measure = meter && ((i & 3u) == 0);
   if(!waitSamples && !done)commands();
   int32_t f=0,p=0,s=0;
   const bool probe=(i & 31u)==probeAt;
   uint32_t tick=0;
   if(probe)++local.probes;
   if(!done && useFM){
    if(probe)tick=readRenderCycles();
    f=OPLL_calc(fm);
    if(probe)local.fmCycles+=readRenderCycles()-tick;
    if(measure){
     // リズムモードではFM7～9をBD、HH/SD、TOM/CYMのピークに割り当てる。
     const bool rhythm=fm->rhythm_mode;
     for(int c=0;c<9;c++){
      uint32_t x=0;
      if(!(mute&(1u<<c))){
       if(!rhythm || c<6)x=absval(fm->ch_out[c]);
       else if(c==6)x=absval(fm->ch_out[9]);
       else{
        const int d=10+(c-7)*2;
        x=absval(fm->ch_out[d]);
        const uint32_t y=absval(fm->ch_out[d+1]);
        if(y>x)x=y; // 波形の相殺を避け、大きい方の絶対値を採用。
       }
      }
      if(x>local.ch[c])local.ch[c]=x;
     }
    }
   }
   if(!done && usePSG){if(probe)tick=readRenderCycles();p=PSG_calc(psg);if(probe)local.psgCycles+=readRenderCycles()-tick;if(measure)for(int c=0;c<3;c++){uint32_t x=(mute&(1u<<(9+c)))?0:absval(psg->ch_out[c]);if(x>local.ch[9+c])local.ch[9+c]=x;}}
   if(!done && useSCC){if(probe)tick=readRenderCycles();s=SCC_calc(scc);if(probe)local.sccCycles+=readRenderCycles()-tick;if(measure)for(int c=0;c<5;c++){uint32_t x=(mute&(1u<<(12+c)))?0:absval(scc->ch_out[c]);if(x>local.ch[12+c])local.ch[12+c]=x;}}
   if(!done){if(waitSamples)--waitSamples;++songFrames;}
   int32_t v=(f+p+s)/2;
   // 約10msの平滑化。端数をゼロ方向に残さず、音量0/99へ確実に到達させる。
   v=pcmVolume.apply(v,targetGain);
   uint32_t a=absval(v);if(a>local.peak)local.peak=a;
   if(v>32767){v=32767;local.clip++;}if(v< -32768){v=-32768;local.clip++;}
   if(repeatFadeLeft){
    --repeatFadeLeft;
    v=v*int32_t(repeatFadeLeft)/int32_t(RATE);
    if(!repeatFadeLeft){done=true;repeatFaded=true;}
   }
   pcm[i]=int16_t(v);
  }
  rhythmNow.store(useFM && fm->rhythm_mode);
  played.store(songFrames);finished.store(done);
  if(done && playing.load()){
   if(repeatFaded)repeatFadeTail.store(true);
   closeTrack();
   if(!repeatFaded){repeatFading.store(false);endEvent.store(true);}
  }
  xSemaphoreGive(stateLock);
  uint32_t us=micros()-start;local.work=us;local.blocks=1;local.maxUs=us;local.miss=(uint64_t(us)*RATE>uint64_t(BLOCK)*1000000);
  // 空き待ちは演算時間に含めない。固定tickのポーリングを廃止。
  uint32_t t=micros();size_t sent=0;
  renderStage.store(3);
  while(sent<sizeof(pcm) && !switching.load()){
   size_t n=audioOutput.submit(ring,(uint8_t*)pcm+sent,sizeof(pcm)-sent,pdMS_TO_TICKS(10));
   if(!n)sendTimeouts.fetch_add(1);
   sent+=n;
  }
  // 自動フェードの最終ブロックを投入してから曲送りを許可する。
  if(repeatFaded && !switching.load()){repeatFadeTailStart.store(millis());endEvent.store(true);}
  renderStage.store(4);
  local.sendMax=micros()-t;
  portENTER_CRITICAL(&mux);
  if(traceLive(micros()) && trace.ready){
   if(us>trace.maxRender)trace.maxRender=us;
   if(local.sendMax>trace.maxSend)trace.maxSend=local.sendMax;
   trace.allocEnd=allocFails.load();
  }
  // 区間切替を跨いだブロックは統計へ混ぜない。ピークメーターは従来通り。
  if(collect && diagCollect.load() && token==diagToken.load()){
   published.probes+=local.probes;published.fmCycles+=local.fmCycles;
   published.psgCycles+=local.psgCycles;published.sccCycles+=local.sccCycles;
   published.work+=local.work;published.blocks++;published.miss+=local.miss;published.clip+=local.clip;
   if(local.maxUs>published.maxUs)published.maxUs=local.maxUs;
   if(local.peak>published.peak)published.peak=local.peak;
  }
  if(panelEnabled.load())for(int c=0;c<17;c++){
   // RP2350と同じ表示ゲイン。既存の間引き済みピークを再利用。
   uint32_t v=local.ch[c]>>(c<9?6:7);if(v>31)v=31;
   if(v>panelPeaks[c])panelPeaks[c]=(uint8_t)v;
  }
  if(telemetryEnabled.load()){
   telemetryFrames=songFrames;telemetryLoopSnapshot=telemetryLoops;
   for(int c=0;c<17;c++)if(local.ch[c]>telemetryPeak[c])telemetryPeak[c]=local.ch[c];
  }
  portEXIT_CRITICAL(&mux);local=Stats{};
 }
}

// Manager Rev6.3.1 の行コマンドとバイナリ転送。
constexpr size_t UPLOAD_CHUNK=1024;
// stopTrack完了後にgzip入力領域を借りる。
static_assert(UPLOAD_CHUNK <= WORK_BYTES, "PUTACK buffer too small");
static size_t uploadFill=0;
static bool uploadAck=false;
File uploadFile;bool receiving=false;uint8_t *uploadStage=nullptr; uint32_t uploadSize=0;
uint32_t uploadRemaining=0,expectedCRC=0,uploadCRC=0,lastRx=0;String uploadPath;
static Rev8Input inputLine;
static bool uploadQuarantine=false;
bool safeName(const char *n){size_t l=strlen(n);if(l<5||l>55||n[0]=='.')return false;for(size_t i=0;i<l;i++){char c=n[i];if(!isalnum((unsigned char)c)&&c!='_'&&c!='-'&&c!='.')return false;}return !strcasecmp(n+l-4,".vgm")||!strcasecmp(n+l-4,".vgz");}
// 音源と展開器の変更は再生タスクに集約する。
static bool requestTrack(int op,const String &path){
 if(op==1 && !bluetooth.connected()){bluetooth.enter();return false;}
 // 07N5: 再生開始前の停止中にのみ一覧を準備する。
 cancelDebugOutput();
 uint32_t next=0;
 if(op==1){
  if(!playing.load()){if(!masterVolume.saveIfChanged())Serial.println("VOLUME_SAVE_ERROR");panelRefreshList();}
  if(++genCounter==0)++genCounter;next=genCounter;
 }

 requestPath=path;switching.store(true);
 // USB等からの即時停止・切替は従来優先。保留中の本体フェードを破棄。
 panelCancelFade();request.store(op);
 xSemaphoreTake(requestDone,portMAX_DELAY);panelTrackResult(op,requestOK);
 if(op==1 && requestOK){trackGen=next;selectedSize=diagSize;}
 diagReset();
 if(op==1 && requestOK)sendTrack();
 return requestOK;
}
void stopTrack(){requestTrack(2,String());}
// 07D: 楽曲情報は隠しファイルに保存。再生用の展開領域を停止中だけ借りる。
static String gd3Path(const String &p){return String("/.")+p.substring(1)+".gd3";}
static const char *gd3Temp="/.gd3-write.tmp";
static bool gd3Invalidate(const String &p){String c=gd3Path(p);return !LittleFS.exists(c)||LittleFS.remove(c);}
// 小さなバッファでJSONを書き出す。全タグをRAMに持たない。
struct Gd3Writer {
 File &f; uint8_t buf[256]; size_t n=0; bool ok=true;
 explicit Gd3Writer(File &file):f(file){}
 void flush(){if(n && ok)ok=f.write(buf,n)==n;n=0;}
 void put(uint8_t c){if(!ok)return;buf[n++]=c;if(n==sizeof(buf))flush();}
 void text(const char *s){while(*s)put(*s++);}
 void cp(uint32_t c){
  if(c<32){const char *hex="0123456789abcdef";text("\\u00");put(hex[c>>4]);put(hex[c&15]);}
  else if(c=='"'||c=='\\'){put('\\');put(c);}
  else if(c<128)put(c);
  else if(c<2048){put(0xc0|(c>>6));put(0x80|(c&63));}
  else if(c<65536){put(0xe0|(c>>12));put(0x80|((c>>6)&63));put(0x80|(c&63));}
  else {put(0xf0|(c>>18));put(0x80|((c>>12)&63));put(0x80|((c>>6)&63));put(0x80|(c&63));}
 }
};
static const char *gd3Keys[]={"title","title_jp","game","game_jp","system","system_jp","author","author_jp","date","creator","notes"};
// 戻り値: ok/none はキャッシュ可能。error は再試行可能な失敗。
static const char *gd3Extract(const String &p,Gd3Writer &w);
static const char *gd3Extract(const String &p,Gd3Writer &w){
 if(!openTrackPath(p.c_str())||trackSize<0x40||le32(0)!=0x206d6756||done)return "error";
 uint32_t rel=le32(0x14);if(done)return "error";
 if(!rel){w.text("\"status\":\"none\"}");return "none";}
 if(rel>trackSize-0x14)return "error";
 uint32_t off=rel+0x14;
 if(off<0x40||trackSize-off<12)return "error";
 // VGZの長い読み飛ばしでは定期的に他タスクへCPUを譲る。
 if(streaming){unsigned blocks=0;while(off>=gzState.end){if(!refillGzip()||gzState.finished && off>=gzState.end)return "error";if((++blocks&31)==0)delay(1);}}
 if(le32(off)!=0x20336447||le32(off+4)!=0x100)return "error";
 uint32_t len=le32(off+8);if(done||len>8192||(len&1)||len>trackSize-off-12)return "error";
 uint32_t pos3=off+12,end3=pos3+len;
 auto unit=[&]()->uint16_t{uint16_t a=at(pos3++);return a|(uint16_t(at(pos3++))<<8);};
 w.text("\"status\":\"ok\"");
 for(unsigned i=0;i<11;i++){
  w.text(",\"");w.text(gd3Keys[i]);w.text("\":\"");bool terminated=false;uint16_t high=0;
  while(pos3<end3){uint16_t c=unit();if(done)return "error";
   if(high){if(c>=0xdc00&&c<=0xdfff){w.cp(0x10000+((uint32_t(high)-0xd800)<<10)+c-0xdc00);high=0;continue;}w.cp(0xfffd);high=0;}
   if(!c){terminated=true;break;}
   if(c>=0xd800&&c<=0xdbff)high=c;else w.cp(c>=0xdc00&&c<=0xdfff?0xfffd:c);
  }
  if(!terminated)return "error";w.put('"');
 }
 if(pos3!=end3||done)return "error";w.put('}');return "ok";
}
static bool gd3Build(const String &p){
 if(playing.load())return false;
 String cache=gd3Path(p);LittleFS.remove(gd3Temp);
 // ループスナップショット用の空き領域を圧迫しないよう余裕を残す。
 if(LittleFS.totalBytes()-LittleFS.usedBytes()<sizeof(GzipState)+8192+32768)return false;
 File f=LittleFS.open(gd3Temp,"w");if(!f)return false;
 Gd3Writer w(f);w.text("{\"file\":\"");w.text(p.c_str()+1);w.text("\",");
 xSemaphoreTake(stateLock,portMAX_DELAY);
 uint32_t savedSize=trackSize;
 const char *result=gd3Extract(p,w);closeTrack();trackSize=savedSize;errorOffset.store(0);
 xSemaphoreGive(stateLock);
 w.flush();f.close();
 bool ok=w.ok&&strcmp(result,"error")!=0;
 if(ok)ok=LittleFS.rename(gd3Temp,cache);
 if(!ok)LittleFS.remove(gd3Temp);return ok;
}
static void gd3Send(const String &p,const char *prefix){
 String cache=gd3Path(p);
 if(!LittleFS.exists(cache))gd3Build(p);
 File f=LittleFS.open(cache,"r");reply.print(prefix);reply.print(' ');
 if(f){uint8_t b[256];while(f.available()){size_t n=f.read(b,sizeof(b));if(!n)break;reply.write(b,n);}f.close();reply.println();}
 else reply.printf("{\"file\":\"%s\",\"status\":\"error\"}\n",p.c_str()+1);
}
static void gd3List(){
 if(!fsOK){reply.println("ERR GD3LIST FS");return;}
 if(playing.load()){reply.println("ERR GD3LIST BUSY");return;}
 File root=LittleFS.open("/");if(!root){reply.println("ERR GD3LIST OPEN");return;}
 for(File f=root.openNextFile();f;f=root.openNextFile()){
  String n=f.name();if(n.startsWith("/"))n.remove(0,1);bool valid=!f.isDirectory()&&safeName(n.c_str());f.close();
  if(valid){gd3Send("/"+n,"GD3");delay(1);}
 }
 root.close();reply.println("OK GD3LIST");
}
static char panelTrackGd3Title[TRACK_DISPLAY_TITLE_SIZE]={};
// 曲切替時だけタグを送信。解析とUART送信は再生開始前に完了する。
bool selectTrack(const String &p){
 if(!bluetooth.connected()){bluetooth.enter();return false;}
 String path=p;stopTrack();panelBusy(false);char prefix[32];uint32_t next=genCounter+1;if(!next)next=1;
 snprintf(prefix,sizeof(prefix),"GD3PLAY %08lX",(unsigned long)next);
 char tag[7];memcpy(tag,reply.tag(),7);reply.clear();gd3Send(path,prefix);if(tag[0])reply.set(tag);
 File cache=LittleFS.open(gd3Path(path),"r");
 readDisplayTitle(cache,panelTrackGd3Title);
 cache.close();
 return requestTrack(1,path);}
void listFiles(){if(!fsOK){reply.println("ERR LIST FS");return;}reply.printf("FS total=%u used=%u\n",(unsigned)LittleFS.totalBytes(),(unsigned)LittleFS.usedBytes());File root=LittleFS.open("/");for(File f=root.openNextFile();f;f=root.openNextFile()){String n=f.name();if(n.startsWith("/"))n.remove(0,1);if(!f.isDirectory()&&safeName(n.c_str()))reply.printf("FILE %s %u\n",n.c_str(),(unsigned)f.size());f.close();}reply.println("OK LIST");}
// Huge APP のデータ領域を明示してマウントする。
constexpr char FS_LABEL[]="spiffs";
bool debugLogs=false;
uint32_t debugPeriod=5000, debugLast=0, debugDropped=0;
static char debugText[768];
static size_t debugLen=0,debugPos=0;
static constexpr size_t BT_LINE_CAP=240;
static char btLast[BT_LINE_CAP]={};
static bool btQueued=false;
static void bluetoothLine(char *line){
 const char *state=bluetooth.notificationState();
 const char *name=!strcmp(state,"CONNECTED")?bluetooth.connectedName():"";
 size_t at=snprintf(line,BT_LINE_CAP,"B {\"state\":\"%s\",\"name\":",state);
 if(!*name || !rev8Utf8(name)){
  strcpy(line+at,"null}\n");return;
 }
 line[at++]='"';
 for(;*name;++name){
  const uint8_t byte=*name;
  if(byte=='"' || byte=='\\')line[at++]='\\';
  line[at++]=(byte<32 || byte==127)?' ':*name;
 }
 strcpy(line+at,"\"}\n");
}
static void pumpBluetooth(){
 if(!bluetooth.notificationPending())return;
 if(receiving || Serial.available() || inputLine.len || inputLine.bad || debugPos<debugLen)return;
 char line[BT_LINE_CAP];bluetoothLine(line);
 bluetooth.consumeNotification();
 if(!strcmp(line,btLast))return;
 debugLen=strlen(line);debugPos=0;memcpy(debugText,line,debugLen+1);btQueued=true;
}
static uint32_t diagEpoch=0,diagN=0,diagUnder=0,diagMissing=0,diagUnderTotal=0;
static uint32_t heapMin=0;
static void diagReset(){
 portENTER_CRITICAL(&mux);++diagToken;published=Stats{};diagUnder=under;diagMissing=missing;bufferMin=CAP;bufferObserved=false;portEXIT_CRITICAL(&mux);
 debugLast=millis();++diagEpoch;diagN=0;diagUnderTotal=0;heapMin=0;
}
// 送信開始済みの行だけは完結する。残りの未送信行は捨てる。
static void cancelDebugOutput(){
 if(debugPos && debugPos<debugLen && debugText[debugPos-1]!='\n'){
  size_t end=debugPos;while(end<debugLen && debugText[end]!='\n')++end;
  if(end<debugLen)++end;
  Serial.write((const uint8_t*)debugText+debugPos,end-debugPos);
 }
 if(debugPos<debugLen && !btQueued)++debugDropped;
 // 未送信の通知を破棄した場合は最新状態を再評価する。
 if(btQueued)bluetooth.retryNotification();
 btQueued=false;debugLen=debugPos=0;
}
static bool txPartial(){return debugPos && debugPos<debugLen && debugText[debugPos-1]!='\n';}
static void pumpDebugOutput(){
 if(receiving || debugPos>=debugLen)return;
 // 入力優先。ただし開始済みの行を最後まで非ブロッキングで送り切る。
 const bool partial=txPartial();if(Serial.available()&&!partial)return;
 int room=Serial.availableForWrite();if(room<=0)return;
 size_t n=debugLen-debugPos;if(n>(size_t)room)n=room;if(n>32)n=32;
 for(size_t i=0;i<n;i++)if(debugText[debugPos+i]=='\n'){n=i+1;break;}
 debugPos+=Serial.write((const uint8_t*)debugText+debugPos,n);
 if(btQueued && debugPos==debugLen){strcpy(btLast,debugText);btQueued=false;}
}
static void getPartState(unsigned &base,unsigned &effective,unsigned &solo);
static void sendTrack(){
 char tag[7];memcpy(tag,reply.tag(),7);reply.clear();
 Serial.printf("TRACK %08lX %s %lu\n",(unsigned long)trackGen,trackGen?activePath.c_str()+1:"-",(unsigned long)(trackGen?selectedSize:0));
 if(tag[0])reply.set(tag);
}
static void pumpTelemetry(){
 if(!telemetryEnabled.load() || receiving || Serial.available() || inputLine.len || inputLine.bad || debugPos<debugLen)return;
 uint32_t now=millis();if(now-telemetryLast<telemetryPeriod)return;
 telemetryLast=now;
 uint32_t peaks[17],frames,loops;bool running=playing.load() && !switching.load();
 portENTER_CRITICAL(&mux);memcpy(peaks,telemetryPeak,sizeof(peaks));memset(telemetryPeak,0,sizeof(telemetryPeak));frames=telemetryFrames;loops=telemetryLoopSnapshot;portEXIT_CRITICAL(&mux);
 bool valid=running && meters.load();if(!valid)memset(peaks,0,sizeof(peaks));
 unsigned base,eff,solo;getPartState(base,eff,solo);
 unsigned state=switching.load()?3:running?(fadeRemaining.load()>=0?2:1):errorOffset.load()?4:0;
 unsigned flags=(trackGen?1:0)|(rhythmNow.load()&&running?2:0)|(valid?4:0)|(meters.load()?8:0);
 int n=snprintf(debugText,sizeof(debugText),"P %04X %08lX %u %02X %08lX %08lX %02u %u %05X %05X %02u ",unsigned(++pseq),(unsigned long)trackGen,state,flags,(unsigned long)(uint64_t(frames)*1000/RATE),(unsigned long)loops,unsigned(masterVolume.load()),repeatMode==2?0u:repeatMode==0?1u:2u,base,eff,solo);
 const char hex[]="0123456789ABCDEF";
 for(unsigned c=0;c<17;c++){uint32_t v=peaks[c]>65535u?65535u:peaks[c];for(int shift=12;shift>=0;shift-=4)debugText[n++]=hex[(v>>shift)&15];}
 debugText[n++]='\n';debugPos=0;debugLen=n;
}
static void scheduleDiagnostics(){
 if(!debugLogs || receiving || Serial.available() || inputLine.len || inputLine.bad || millis()-debugLast<debugPeriod || debugPos<debugLen)return;
 uint32_t now=millis(),dt=now-debugLast;debugLast=now;
 Stats s;uint32_t u,m,bmin;bool observed;portENTER_CRITICAL(&mux);s=published;published=Stats{};++diagToken;u=under;m=missing;bmin=bufferMin;observed=bufferObserved;bufferMin=CAP;bufferObserved=false;portEXIT_CRITICAL(&mux);
 uint32_t dunder=u-diagUnder,dmissing=m-diagMissing;diagUnder=u;diagMissing=m;diagUnderTotal+=dunder;
 unsigned heap=heap_caps_get_free_size(MALLOC_CAP_8BIT),largest=heap_caps_get_largest_free_block(MALLOC_CAP_8BIT);if(!heapMin||heap<heapMin)heapMin=heap;
 ++diagN;
 char peakText[12]="NA",clipText[12]="NA",minText[12]="NA";
 if(s.blocks){snprintf(peakText,sizeof(peakText),"%lu",(unsigned long)s.peak);snprintf(clipText,sizeof(clipText),"%lu",(unsigned long)s.clip);}
 if(observed)snprintf(minText,sizeof(minText),"%lu",(unsigned long)bmin);
 int n=snprintf(debugText,sizeof(debugText),
 "D A ep=%lu n=%lu g=%lu dt_ms=%lu frames=256 blocks=%lu sum_us=%llu max_us=%lu miss=%lu peak_pre_fade=%s clip_pre_fade=%s\n"
 "D B ep=%lu n=%lu g=%lu under=%lu under_total=%lu missing_frames=%lu buf_cfg=%u buf_now=%u buf_min=%s\n"
 "D M ep=%lu n=%lu g=%lu heap_free=%u heap_largest=%u heap_min=%lu\n"
 "D X ep=%lu n=%lu g=%lu bt_conn=%u alloc_fail_boot=%u send_timeout_boot=%u probes=%u fm_cyc=%u psg_cyc=%u scc_cyc=%u\n",
 (unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned long)dt,(unsigned long)s.blocks,(unsigned long long)s.work,(unsigned long)s.maxUs,(unsigned long)s.miss,peakText,clipText,
 (unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned long)dunder,(unsigned long)diagUnderTotal,(unsigned long)dmissing,(unsigned)CAP,(unsigned)xStreamBufferBytesAvailable(ring),minText,
 (unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,heap,largest,(unsigned long)heapMin,
 (unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned)audioOutput.connected(),(unsigned)allocFails.load(),(unsigned)sendTimeouts.load(),
 (unsigned)s.probes,(unsigned)s.fmCycles,(unsigned)s.psgCycles,(unsigned)s.sccCycles);
 debugPos=0;debugLen=n>0&&n<(int)sizeof(debugText)?n:0;
 size_t row=0;for(size_t i=0;i<debugLen;i++){if(++row>192){debugLen=0;++debugDropped;break;}if(debugText[i]=='\n')row=0;}
}

void fsInfo(){
 reply.printf("FLASH physical=%u heap=%u\n",(unsigned)ESP.getFlashChipSize(),(unsigned)ESP.getFreeHeap());
 esp_partition_iterator_t it=esp_partition_find(ESP_PARTITION_TYPE_ANY,ESP_PARTITION_SUBTYPE_ANY,nullptr);
 while(it){
  const esp_partition_t *p=esp_partition_get(it);
  reply.printf("PART label=%s type=0x%02x subtype=0x%02x address=0x%08lx size=%lu\n",p->label,(unsigned)p->type,(unsigned)p->subtype,(unsigned long)p->address,(unsigned long)p->size);
  it=esp_partition_next(it);
 }
 const esp_partition_t *p=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,ESP_PARTITION_SUBTYPE_ANY,FS_LABEL);
 reply.printf("FS label=%s partition=%s mounted=%d\n",FS_LABEL,p?"FOUND":"MISSING",fsOK);
 if(fsOK)reply.printf("FS total=%u used=%u\n",(unsigned)LittleFS.totalBytes(),(unsigned)LittleFS.usedBytes());
}
bool mountStorage(bool autoFormat){
 const esp_partition_t *p=esp_partition_find_first(ESP_PARTITION_TYPE_DATA,ESP_PARTITION_SUBTYPE_ANY,FS_LABEL);
 if(!p){reply.println("FS ERROR PARTITION MISSING");return false;}
 LittleFS.end();
 if(LittleFS.begin(false,"/littlefs",10,FS_LABEL)){reply.println("FS MOUNT OK");return true;}
 reply.println("FS MOUNT FAILED");
 if(!autoFormat)return false;
 reply.println("FS AUTO FORMAT / MOUNT");
 bool ok=LittleFS.begin(true,"/littlefs",10,FS_LABEL);
 reply.println(ok?"FS RECOVERY OK":"FS RECOVERY FAILED");return ok;
}
// 内部RAMの空き容量・最大連続領域・最低空き容量を測る。
void btMemReport(const char *stage){
 const uint32_t caps[]={MALLOC_CAP_8BIT, MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT, MALLOC_CAP_INTERNAL|MALLOC_CAP_DMA};
 const char *labels[]={"8BIT","INTERNAL","DMA"};
 for(int i=0;i<3;i++){
  multi_heap_info_t h; heap_caps_get_info(&h,caps[i]);
  reply.printf("MEM %s %s free=%u largest=%u min=%u\n",stage,labels[i],(unsigned)h.total_free_bytes,(unsigned)h.largest_free_block,(unsigned)h.minimum_free_bytes);
 }
}
static bool mngCommand(const char *cmd);
static void panelDirty();
void handleCommand(const String &cmd){

 if(cmd=="BTSETUP"){
  if(playing.load() || switching.load()){reply.println("ERR BTSETUP BUSY");return;}
  btEnterSetup();return;
 }
 // 実験用：停止中だけ次回起動時の接続先を保存し、再起動する。
 // 現在のBluetooth接続には一切手を加えない。
 if(cmd=="BTNAME?"){reply.printf("BTNAME %s\nOK BTNAME\n",bluetooth.currentName());return;}
 if(cmd.startsWith("BTNAME ")){
  if(playing.load() || switching.load()){reply.println("ERR BTNAME BUSY");return;}
  String target=cmd.substring(7);target.trim();
  if(!target.length() || target.length()>=sizeof(btBootName)){reply.println("ERR BTNAME LENGTH");return;}
  if(!saveLegacyBtRequest(target.c_str())){reply.println("ERR BTNAME SAVE");return;}
  reply.println("OK BTNAME REBOOT");Serial.flush();ESP.restart();return;
 }
 if(cmd=="PLAYINFO OFF"){
  telemetryEnabled.store(false);clearTelemetry();reply.println("OK PLAYINFO OFF");return;
 }
 if(cmd=="PLAYINFO ON" || cmd.startsWith("PLAYINFO ON ")){
  unsigned period=200;char extra;
  if(cmd!="PLAYINFO ON" && (sscanf(cmd.c_str()+12,"%u %c",&period,&extra)!=1 || period<100 || period>5000)){
   reply.println("ERR PLAYINFO PERIOD");return;
  }
  telemetryEnabled.store(false);clearTelemetry();telemetryPeriod=period;telemetryLast=millis();
  telemetryEnabled.store(true);reply.println("OK PLAYINFO ON");return;
 }
 if(cmd=="STARTDIAG"){
  StartTrace d;uint32_t prep;portENTER_CRITICAL(&mux);traceLive(micros());d=trace;prep=startPrepUs;portEXIT_CRITICAL(&mux);
  if(!d.valid){reply.println("ERR STARTDIAG NO TRACK");return;}
  if(d.active){reply.println("ERR STARTDIAG BUSY");return;}
  reply.printf("STARTDIAG ready_us=%u scan_us=%u write_us=%u prime_us=%u first_under_us=%u under=%u missing=%u alloc_delta=%u\n",d.ready,d.scan,d.write,d.prime,d.firstUnder,d.underCount,d.missingCount,d.allocEnd-d.alloc0);
  reply.printf("STARTWAIT prep_us=%u settle_ms=%u\n",prep,(unsigned)MSONIX_START_SETTLE_MS);
  reply.printf("STARTPCM min=%u max_cb_gap_us=%u max_render256_us=%u max_send_us=%u callbacks=%u\n",d.minBytes,d.maxGap,d.maxRender,d.maxSend,d.samples);
  reply.print("STARTBINS");for(unsigned i=0;i<20;i++){reply.print(' ');if(d.bins[i]>CAP)reply.print('-');else reply.print(d.bins[i]);}reply.println();reply.println("OK STARTDIAG");return;
 }
 if(cmd=="MEMINFO"){reply.printf("D M ep=%lu n=%lu g=%lu heap_free=%u heap_largest=%u heap_boot_min=%u\n",(unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned)heap_caps_get_free_size(MALLOC_CAP_8BIT),(unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_8BIT),(unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_8BIT));btMemReport("MANUAL");reply.println("OK MEMINFO");return;}
 if(cmd=="LOOPINFO"){
  xSemaphoreTake(stateLock,portMAX_DELAY);
  reply.printf("LOOP status=%s bytes=%u scan_us=%u write_us=%u restore_us=%u restore_max_us=%u hits=%u\n",loopStatus,(unsigned)loopBytes,(unsigned)loopScanUs,(unsigned)loopWriteUs,(unsigned)loopRestoreUs,(unsigned)loopRestoreMax,(unsigned)loopHits);
  reply.printf("LOOPDIAG streaming=%u playing=%u raw=%u target=%u pos=%u pass=%u calls=%u ends=%u fallback=%u fallback_us=%u error=%u\n",(unsigned)streaming,(unsigned)playing.load(),(unsigned)loopRaw,(unsigned)loopPosition,(unsigned)pos,(unsigned)loopPass,(unsigned)loopCalls,(unsigned)loopEnd,(unsigned)loopFallback,(unsigned)loopFallbackUs,(unsigned)errorOffset.load());
  reply.printf("LOOPFLASH free_before=%u read_bytes=%u expected=%u verify_us=%u pcm_before=%u pcm_after=%u pcm_cap=%u\n",(unsigned)loopFree,(unsigned)loopReadBytes,(unsigned)sizeof(GzipState),(unsigned)loopVerifyUs,(unsigned)loopBefore,(unsigned)loopAfter,(unsigned)CAP);
  xSemaphoreGive(stateLock);reply.println("OK LOOPINFO");return;
 }
 if(cmd=="VGZINFO"){xSemaphoreTake(stateLock,portMAX_DELAY);vgzInfo();xSemaphoreGive(stateLock);reply.println("OK VGZINFO");return;}
 if(cmd=="FSINFO"){
  if(playing.load()){reply.println("ERR FSINFO BUSY");return;}
  unsigned count=0;if(fsOK){File root=LittleFS.open("/");for(File f=root.openNextFile();f;f=root.openNextFile()){const char* n=f.name();if(*n=='/')++n;if(!f.isDirectory()&&safeName(n))++count;f.close();}root.close();}
  reply.printf("FS mounted=%u total=%u used=%u count=%u\n",unsigned(fsOK),fsOK?(unsigned)LittleFS.totalBytes():0u,fsOK?(unsigned)LittleFS.usedBytes():0u,count);fsInfo();reply.println("OK FSINFO");return;
 }
 if(cmd=="DEBUG ON"||cmd=="DEBUG OFF"){debugLogs=cmd=="DEBUG ON";diagCollect.store(debugLogs);diagReset();reply.println(debugLogs?"OK DEBUG ON":"OK DEBUG OFF");return;}
 if(cmd=="DEBUG 1"||cmd=="DEBUG 5"||cmd=="DEBUG 10"){
  debugPeriod=cmd.substring(6).toInt()*1000;diagReset();reply.println("OK DEBUG PERIOD");return;
 }
 if(cmd=="DEBUG RESET"){diagReset();reply.println("OK DEBUG RESET");return;}
 if(cmd=="DEBUG?"){reply.printf("DEBUG enabled=%u period_ms=%lu epoch=%lu\nOK DEBUG?\n",unsigned(debugLogs),(unsigned long)debugPeriod,(unsigned long)diagEpoch);return;}
 if(cmd=="DIAGCAP"){reply.println("CAP frames 1\nCAP blocks 1\nCAP sum_us 1\nCAP max_us 1\nCAP miss 1\nCAP peak 0\nCAP clip 0\nCAP peak_pre_fade 1\nCAP clip_pre_fade 1\nCAP under 1\nCAP under_total 1\nCAP missing_frames 1\nCAP buf_cfg 1\nCAP buf_now 1\nCAP buf_min 1\nCAP buf_cap 0\nCAP buf_max 0\nCAP partial NA\nCAP heap_total 0\nCAP wall_ms 0\nCAP load_ms 0\nCAP switch_ms 0\nCAP restore_us 0\nCAP bt_conn 1\nCAP heap_free 1\nCAP heap_largest 1\nCAP heap_min 1\nOK DIAGCAP");return;}
 if(cmd=="TRACK?"){reply.printf("TRACK %08lX %s %lu\nOK TRACK?\n",(unsigned long)trackGen,trackGen?activePath.c_str()+1:"-",(unsigned long)(trackGen?selectedSize:0));return;}
 if(cmd=="OLEDINFO"){panelInfo();return;}
 if(cmd=="BTDIAG"){
  char b[192];snprintf(b,sizeof(b),"BTDIAG media=%d alloc_fail=%u last_size=%u last_caps=%08x dropped=%u\nOK BTDIAG\n",mediaState.load(),(unsigned)allocFails.load(),(unsigned)allocLastSize.load(),(unsigned)allocLastCaps.load(),(unsigned)debugDropped);reply.print(b);return;
 }
 // 正常なファイルシステムの誤消去を防ぐ。未マウント時だけ復旧を試す。
 if(cmd=="FORMAT"){if(fsOK){reply.println("ERR FORMAT ALREADY MOUNTED");return;}stopTrack();fsOK=mountStorage(true);panelInvalidateList();reply.println(fsOK?"OK FORMAT":"ERR FORMAT");return;}
 if(cmd=="BTSTATE?"){char line[BT_LINE_CAP];bluetoothLine(line);reply.print(line);reply.println("OK BTSTATE");return;}
 if(cmd=="STATUS"){reply.printf("STATUS protocol=8 playing=%d putack=1024 model=ESP32 fw=Rev8.2 p=1 m=1 d=1 gd3=1 partmute=1 btname=1 btsetup=1 btnotify=1 mode=PLAYER\nSTATUS audio=A2DP dac=NONE volume=PCM rate=44100 bits=16 heap_scope=8BIT cpu_mhz=%u\nOK STATUS\n",playing.load(),(unsigned)ESP.getCpuFreqMHz());return;}
 if(cmd=="LIST"){if(playing.load())reply.println("ERR LIST BUSY");else listFiles();return;}
 if(cmd=="GD3LIST"){gd3List();return;}
 if(cmd.startsWith("GD3GET ")){if(playing.load()){reply.println("ERR GD3GET BUSY");return;}String n=cmd.substring(7);if(!safeName(n.c_str())){reply.println("ERR GD3GET ARG");return;}String path="/"+n;if(!fsOK||!LittleFS.exists(path)){reply.println("ERR GD3GET NOT_FOUND");return;}gd3Send(path,"GD3");reply.println("OK GD3GET");return;}
 if(cmd.startsWith("SELECT ")||cmd.startsWith("DELETE ")){
  bool selecting=cmd.startsWith("SELECT ");const char* verb=selecting?"SELECT":"DELETE";
  if(!fsOK){reply.printf("ERR %s FS\n",verb);return;}
  String n=cmd.substring(7);if(!safeName(n.c_str())){reply.printf("ERR %s ARG\n",verb);return;}
  String p="/"+n;if(!LittleFS.exists(p)){reply.printf("ERR %s NOT_FOUND\n",verb);return;}
  if(selecting){
   if(!bluetooth.connected()){reply.println("ERR SELECT AUDIO_NOT_READY");return;}
   if(playing.load() && p!=activePath){queueUsbFade(n.c_str());return;}
   bool ok=selectTrack(p);
   reply.println(ok?"OK SELECT PLAY":bluetooth.connected()?"ERR SELECT FORMAT":"ERR SELECT AUDIO_NOT_READY");
  }
  else{
   if(playing.load()){reply.println("ERR DELETE BUSY");return;}
   if(p==activePath)stopTrack();
   if(!gd3Invalidate(p)){reply.println("ERR DELETE CACHE");return;}
   bool removed=LittleFS.remove(p);
   if(removed){if(p==activePath){activePath="";trackGen=0;selectedSize=0;sendTrack();}panelInvalidateList();}
   reply.println(removed?"OK DELETE":"ERR DELETE WRITE");
  }return;
 }
 if(cmd.startsWith("PUT ")||cmd.startsWith("PUTACK ")){bool ack=cmd.startsWith("PUTACK ");if(!fsOK){reply.printf("ERR %s FS\n",ack?"PUTACK":"PUT");return;}char n[56],sizes[11],crcs[9],extra;unsigned sz=0,crc=0;if(sscanf(cmd.c_str()+(ack?7:4),"%55s %10s %8s %c",n,sizes,crcs,&extra)!=3||!safeName(n)||strlen(sizes)>7||!rev8Digits(sizes,strlen(sizes),false,sz)||!rev8Digits(crcs,8,true,crc)||sz<18||sz>4000000){reply.printf("ERR %s ARG\n",ack?"PUTACK":"PUT");return;}if(playing.load()){reply.printf("ERR %s BUSY\n",ack?"PUTACK":"PUT");return;}stopTrack();LittleFS.remove("/upload.tmp");if(sz>LittleFS.totalBytes()-LittleFS.usedBytes()){reply.printf("ERR %s SPACE\n",ack?"PUTACK":"PUT");return;}uploadFile=LittleFS.open("/upload.tmp","w");if(!uploadFile){reply.printf("ERR %s OPEN\n",ack?"PUTACK":"PUT");return;}uploadPath=String("/")+n;uploadSize=sz;uploadRemaining=sz;
 // 小さいVGZは受信完了までRAMに保持し、Flash書き込みによるUART取りこぼしを回避。
 uploadAck=ack;uploadFill=0;
 if(!ack && sz<=49152 && ESP.getFreeHeap()>sz+20000) uploadStage=(uint8_t*)malloc(sz);
 expectedCRC=crc;uploadCRC=0;lastRx=millis();receiving=true;panelBusy(true);lastRx=millis();reply.println(ack?"READY ACK 1024":"READY");return;}
 reply.println("ERR CMD");
}
void abortUpload(const char *err){if(uploadRemaining)uploadQuarantine=true;bool ack=uploadAck;free(uploadStage);uploadStage=nullptr;uploadFile.close();LittleFS.remove("/upload.tmp");receiving=false;uploadAck=false;uploadFill=0;reply.printf("ERR %s %s\n",ack?"PUTACK":"PUT",!strncmp(err,"ERR ",4)?err+4:err);reply.clear();telemetryCommandEnd=millis();}
void pollUSB(){
 if(uploadQuarantine){while(Serial.available())Serial.read();return;}
 if(receiving){
  // ACK方式：1ブロックを受信し終えてからFlashへ書く。PCはACKまで次を送らない。
  // 転送開始時にstopTrackの完了を待機済み。receiving中は選曲・GD3解析も行わない。
  if(uploadAck){
   size_t target=uploadRemaining<UPLOAD_CHUNK?uploadRemaining:UPLOAD_CHUNK;
   size_t n=Serial.available();if(n>target-uploadFill)n=target-uploadFill;
   if(n){size_t got=Serial.readBytes((char*)workBuffer()+uploadFill,n);uploadFill+=got;if(got)lastRx=millis();}
   if(uploadFill==target){
    if(uploadFile.write(workBuffer(),target)!=target){abortUpload("ERR WRITE");return;}
    uploadCRC=crcUpdate(uploadCRC,workBuffer(),target);uploadRemaining-=target;uploadFill=0;lastRx=millis();
    if(uploadRemaining)reply.printf("ACK %lu\n",(unsigned long)(uploadSize-uploadRemaining));
   }
  }else{
   // PUT（ACKなし）も現行の連続受信方式を維持。
   uint8_t b[512];size_t n=Serial.available();if(n>sizeof(b))n=sizeof(b);if(n>uploadRemaining)n=uploadRemaining;
   if(n){n=Serial.readBytes((char*)b,n);lastRx=millis();if(uploadStage){memcpy(uploadStage+uploadSize-uploadRemaining,b,n);}else if(uploadFile.write(b,n)!=n){abortUpload("ERR WRITE");return;}uploadCRC=crcUpdate(uploadCRC,b,n);uploadRemaining-=n;}
  }
  if(millis()-lastRx>30000){char msg[112];snprintf(msg,sizeof(msg),"ERR TIMEOUT received=%lu expected=%lu staged=%d",(unsigned long)(uploadSize-uploadRemaining+uploadFill),(unsigned long)uploadSize,uploadStage!=nullptr);abortUpload(msg);return;}
  if(!uploadRemaining){
   if(uploadCRC!=expectedCRC){abortUpload("ERR CRC");return;}
   if(uploadStage){size_t written=uploadFile.write(uploadStage,uploadSize);free(uploadStage);uploadStage=nullptr;if(written!=uploadSize){abortUpload("ERR WRITE");return;}}
   uploadFile.close();receiving=false;uploadFill=0;
   File f=LittleFS.open("/upload.tmp","r");uint8_t h[4];bool ok=f&&f.size()==uploadSize&&f.read(h,4)==4;f.close();
   bool gz=!strcasecmp(uploadPath.c_str()+uploadPath.length()-4,".vgz");ok=ok&&(gz?(h[0]==31&&h[1]==139&&h[2]==8):!memcmp(h,"Vgm ",4));
   if(!ok){abortUpload("ERR FORMAT");return;}
   if(!gd3Invalidate(uploadPath)){abortUpload("ERR CACHE INVALIDATE");return;}
   if(!LittleFS.rename("/upload.tmp",uploadPath)){abortUpload("ERR SAVE");return;}
   // 最終ブロックはACKではなく保存成功を返す。
   reply.println("OK SAVED");uploadAck=false;reply.clear();if(uploadPath==activePath){activePath="";trackGen=0;selectedSize=0;sendTrack();}gd3Build(uploadPath);panelInvalidateList();telemetryCommandEnd=millis();
  }
  return;
 }
 inputLine.expire();
 while(Serial.available()){
  int c=Serial.read();int result=inputLine.feed(c);
  if(c!='\n')continue;
  cancelDebugOutput();
  if(result<0){reply.clear();reply.println("ERR LINE LENGTH");}
  else if(result>0){
   const char* cmd=rev8Unwrap(inputLine.data);
   if(!cmd)reply.println("ERR LINE ARG");
   else if(inputLine.cr && (!strncmp(cmd,"PUT ",4)||!strncmp(cmd,"PUTACK ",7)))reply.println("ERR PUT ARG");
   else if(usbFadeBusy())reply.println("ERR BUSY FADING");
   else if(!mngCommand(cmd))handleCommand(String(cmd));
  }
  inputLine.reset();telemetryCommandEnd=millis();
  if(receiving)break;reply.clear();
 }

}
// 曲末のリピートは暫定的に曲頭から再開（VGZのループ点復元は未実装）。
void pollRepeat(){
 if(!bluetooth.connected())return;
 if(fadeRemaining.load()>=0)return;
 if(repeatFadeTail.load()){
  if(!endEvent.load())return;
  if(audioOutput.connected() && xStreamBufferBytesAvailable(ring) &&
     millis()-repeatFadeTailStart.load()<1600u)return;
  repeatFadeTail.store(false);
  repeatFading.store(false);
 }
 if(!endEvent.exchange(false)||errorOffset.load()||!activePath.length()||repeatMode==2)return;if(repeatMode==0){requestTrack(1,activePath);return;}File root=LittleFS.open("/");String first,next;for(File f=root.openNextFile();f;f=root.openNextFile()){String n=f.name();if(n.startsWith("/"))n.remove(0,1);if(!f.isDirectory()&&safeName(n.c_str())){String p="/"+n;if(!first.length()||p<first)first=p;if(p>activePath&&(!next.length()||p<next))next=p;}f.close();}if(!next.length())next=first;if(next.length())selectTrack(next);}

#include "preview_track.h"
#include "player_ui.h"

bool ready=false;
void setup(){
 pinMode(MSONIX_UNDER_LED_PIN,OUTPUT);
 digitalWrite(MSONIX_UNDER_LED_PIN,!MSONIX_UNDER_LED_ACTIVE);
 esp_err_t hook=heap_caps_register_failed_alloc_callback(allocFailed);
 // PUTACKは1024バイト単位。実機確認した2048バイト設定を採用。
 Serial.setRxBufferSize(2048);Serial.begin(115200);delay(1000);
 reply.printf("Rev8.2 VGZ flash snapshot heap_before=%u tick_hz=%u\n",(unsigned)ESP.getFreeHeap(),(unsigned)configTICK_RATE_HZ);
 reply.printf("ALLOC hook=%s\n",esp_err_to_name(hook));
 reply.printf("BOOT reset_reason=%d\n",(int)esp_reset_reason());
 // 07M以降: Arduino Runs Onで既存loopTaskをCore0へ移す。再生タスクはCore1固定。
 // IDEの設定漏れを実機ログで判別できるようにする（追加タスクなし）。
 reply.printf("COREMAP loop=%d render_target=1\n",(int)xPortGetCoreID());
 if(xPortGetCoreID()!=0)reply.println("COREMAP WARN: set Arduino Runs On to Core 0 for Rev8.2 operation");
 // BLEは使用しない。コントローラ初期化前に解放を試みる。
 btMemReport("BEFORE_RELEASE");
 uint32_t before=ESP.getFreeHeap();
 esp_err_t ble=esp_bt_controller_mem_release(ESP_BT_MODE_BLE);
 reply.printf("BTMEM result=%s before=%u after=%u largest=%u\n",esp_err_to_name(ble),(unsigned)before,(unsigned)ESP.getFreeHeap(),(unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_8BIT));
 btMemReport("AFTER_RELEASE");
 loadBtBootName();
 if(btSetupRequested()){btSetupBegin(btBootName);return;}
 masterVolume.restore();
 uzlib_init();
 reply.printf("UZLIB state=%u decoder=%u PCM_MONO=%u\n",(unsigned)sizeof(uzlib_uncomp),(unsigned)sizeof(GzipState),(unsigned)CAP);
 decoder=(GzipState*)malloc(sizeof(GzipState));
 if(!decoder){reply.println("ERR VGZ ALLOC");return;}
 fm=OPLL_new(3579545,RATE);psg=PSG_new(1789773,RATE);scc=SCC_new(3579545,RATE);
 ring=xStreamBufferCreate(CAP,1);
 if(!fm||!psg||!scc||!ring){reply.println("Allocation failed");return;}
 stateLock=xSemaphoreCreateMutex();requestDone=xSemaphoreCreateBinary();
 esp_log_level_set("esp_littlefs",ESP_LOG_VERBOSE);
 fsInfo();fsOK=mountStorage(false);if(fsOK){LittleFS.remove(snapPath);LittleFS.remove(gd3Temp);}fsInfo();
 if(!stateLock||!requestDone){reply.println("ERR MUTEX");return;}
 if(xTaskCreatePinnedToCore(renderTask,"render",8192,nullptr,2,nullptr,1)!=pdPASS){reply.println("Task creation failed");return;}
 btMemReport("BEFORE_OLED");
 panelBegin();
 btMemReport("BEFORE_A2DP");
 audioOutput.begin(bluetooth,onAudioState,getAudio);
 btMemReport("AFTER_A2DP_START");
 if(!fsOK)reply.println("LittleFS mount failed; FORMAT initializes storage");
 ready=true;reply.println("READY model=ESP32 fw=Rev8.2");
}
void loop(){
 if(btSetupActive()){btSetupPoll();return;}
 if(!ready){delay(1000);return;}
 pollUnderLed();
 const bool bluetoothWasOpen=bluetooth.open();
 if(bluetooth.poll(audioOutput.source()))stopTrack();
 if(bluetoothWasOpen && !bluetooth.open())panelOpenList();
 if(txPartial()){pumpDebugOutput();delay(1);return;}
 finishUsbFade();
 pollUSB();if(!receiving&&!uploadQuarantine&&!usbFadeBusy())pollRepeat();
 if(!receiving&&!uploadQuarantine){panelControls();panelPoll();}
 if(!uploadQuarantine){pumpTelemetry();pumpBluetooth();scheduleDiagnostics();pumpDebugOutput();}
 if(receiving)taskYIELD();else delay(1);
}
