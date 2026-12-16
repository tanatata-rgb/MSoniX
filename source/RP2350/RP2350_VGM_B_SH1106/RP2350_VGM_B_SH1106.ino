#include <I2S.h>
#include <hardware/clocks.h>
#include "rev8_wire.h"
#include "volume_control.h"
#include <Wire.h>
#include <U8g2lib.h>
#include <stdio.h>
#include <LittleFS.h>
#include <string.h>
#include <strings.h>
#include <stdlib.h>
#include "emu2413.h"
#include "emu2149.h"
#include "emu2212.h"
#include "scc_vgm.h"
#include "track_display.h"
#include "preview_track.h"

#define MINIZ_NO_STDIO
#define MINIZ_NO_ARCHIVE_APIS
#include "miniz.h" // Add miniz sources to this sketch (see README_REV5.txt)
I2S i2s(OUTPUT);
// SH1106 I2C OLED: GP6=SDA, GP7=SCL, 3.3V, GND
// I2C1 on Core1; Core0 remains dedicated to audio.
U8G2_SH1106_128X64_NONAME_F_2ND_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
volatile uint32_t oledFrames=0, oledUnder=0;
volatile bool oledDone=false;
// Per-channel peak levels: FM 9 + PSG 3 + SCC 5 = 17.
// Core0 publishes a coherent snapshot using a sequence counter.
volatile uint32_t meterSeq=0;
volatile uint8_t meterChannels[17]={0};
static inline uint32_t absSample(int32_t x){return x<0 ? uint32_t(-x) : uint32_t(x);}
static inline uint8_t meterLevel(uint32_t peak, uint8_t shift){
  uint32_t n=peak>>shift;
  return uint8_t(n>31 ? 31 : n);
}

constexpr uint32_t RATE=44100;
OPLL *fm; PSG *psg; SCC *scc;
// Header clocks identify chips retained by Manager. Core0 only.
static bool useFM=true, usePSG=true, useSCC=true;
uint32_t pos, waitSamples=0, frames=0, peak=0, clipped=0;
volatile bool audioActive=true;
uint64_t work=0;
uint32_t maxWork=0, blocks=0, misses=0;
bool done=false;
// 通信通知はCore0のみで管理する。音源演算とは独立。
static bool debugLogs=false, telemetryEnabled=false;
static uint32_t debugPeriod=5000, telemetryPeriod=200;
static uint32_t debugLast=0, telemetryLast=0, commandEnd=0;
static uint32_t telemetryPeak[17]={0}, telemetryLoops=0;
uint32_t loopPosition=0; // Absolute byte offset of VGM loop, or 0 if absent.
constexpr uint32_t BLOCK=256;
uint32_t under=0, totalUnder=0, partial=0;
bool started=false;
static uint8_t startupBlocks=0;
uint32_t wallStart=0;
// Factory song is compiled into program flash. An uploaded VGM overrides it.
// All filesystem and VGM accesses occur on Core0 only.
bool fsOK=false, externalSong=false, receiving=false;
File trackFile, uploadFile;
uint32_t trackSize=0, uploadRemaining=0, uploadCRC=0xffffffffu, expectedCRC=0;
char activePath[64]="/track.vgm", uploadPath[64]="/track.vgm";
uint8_t readCache[2048];
uint32_t cacheStart=0, cacheLen=0;
Rev8Reply reply;
static Rev8Input inputLine;
static bool uploadQuarantine=false,streamError=false;
static volatile bool metersEnabled=true;
static uint32_t uploadLast=0,trackGen=0,genCounter=0,selectedSize=0;
static uint16_t pseq=0;
static char pendingTag[7]={0};
static bool pendingIsM=false;
static char txBuffer[768];
static size_t txLen=0,txPos=0;
static uint32_t diagEpoch=0,diagN=0,diagUnderTotal=0,heapMin=0;
static void clearInterval();
static void cancelOutput();
static void sendTrack();
volatile bool oledReceiving=false;
volatile bool oledLoading=false;
// 0=repeat one, 1=repeat all, 2=play all once. Serial: REPEAT ONE/ALL/OFF
volatile uint8_t repeatMode=0;
// Fade-out and loop-limit are baked into MGS->VGM on the PC manager.

// Rev4 controls: all GPIO and filesystem actions are owned by Core0.
constexpr int ENC_A=10, ENC_B=11, ENC_SW=12, BTN_BACK=13, BTN_CONFIRM=14;
enum UiMode : uint8_t { UI_WAIT=0, UI_SELECT=1, UI_PLAY=2 };
volatile uint8_t uiMode=UI_WAIT;
static VolumeController volume;
volatile uint8_t uiVolume=VolumeController::DEFAULT_VOLUME;
static void setVolume(uint8_t v){volume.store(v);uiVolume=volume.load();}
volatile uint8_t uiSelected=0, uiTrackCount=0;
volatile uint8_t uiFlashPercent=0; // Core0 LittleFS.info(), Core1 render only
constexpr uint8_t MAX_TRACKS=128;
char trackNames[MAX_TRACKS][56]; // Core0 writes; Core1 reads only on UI generation change.
char displayNames[MAX_TRACKS][56];
volatile uint32_t uiListSeq=0;
volatile bool playbackEnabled=false;
char currentTitle[56]="MSoniX";
static char currentGd3Title[TRACK_DISPLAY_TITLE_SIZE]={};
char displayTitle[56]="MSoniX";
volatile uint32_t uiTitleSeq=0;
constexpr uint32_t FADE_SAMPLES=RATE; // One second at 44.1 kHz.
static uint32_t fadeLeft=0;
static volatile bool fading=false;
enum FadeAction : uint8_t { FADE_NONE, FADE_STOP, FADE_SELECT, FADE_REPEAT_ALL };
static FadeAction pendingAction=FADE_NONE;
static bool pendingUsb=false;
static char pendingName[56]={0};
volatile bool uiInfinite=false;
// Core0で操作、Core1は表示のみ。
static volatile uint32_t partMute=0;
static uint32_t savedMute=0;
static volatile uint8_t solo=0, partCh=0;
static volatile bool partMode=false, oledRhythm=false;
static volatile uint32_t totalSamples=0, loopSamples=0;
static void toggleMute(uint32_t m){if(solo){partMute=savedMute;solo=0;}partMute=(partMute&m)==m?partMute&~m:partMute|m;}
static void toggleSolo(unsigned c){if(solo==c){partMute=savedMute;solo=0;}else{if(!solo)savedMute=partMute;solo=c;partMute=0x1ffffu^(1u<<(c-1));}}
static void clearMute(){partMute=savedMute=0;solo=0;partMode=false;}

static PCMVolume pcmVolume; // Core0のみ
bool safeName(const char *name);
static uint32_t crcUpdate(uint32_t crc,const uint8_t *p,size_t n);
void useFactory();
void stopAudio(){ if(audioActive){i2s.end();audioActive=false;} }
void resumeAudio(){if(!audioActive){audioActive=i2s.begin(RATE);if(!audioActive)streamError=true;}}
bool openUploaded();
void resetPlayback();
void setTitle(const char *name,const char *gd3Title){
 ++uiTitleSeq; __dmb();
 strncpy(currentTitle,name,sizeof(currentTitle)-1);currentTitle[sizeof(currentTitle)-1]=0;
 memcpy(currentGd3Title,gd3Title,strlen(gd3Title)+1);
 __dmb();++uiTitleSeq;
}
void refreshTracks(){
 ++uiListSeq; __dmb();
 uint8_t n=0;
 if(fsOK){
  Dir dir=LittleFS.openDir("/");
  while(dir.next() && n<MAX_TRACKS){
   String path=dir.fileName();
   const char *name=path.c_str();if(*name=='/')++name;
   if(!safeName(name)||!strcasecmp(name,"temp.vgm"))continue;
   strncpy(trackNames[n],name,55);trackNames[n][55]=0;++n;
  }
 }
 // Small insertion sort for predictable browsing order.
 for(uint8_t i=1;i<n;i++)for(uint8_t j=i;j>0 && strcasecmp(trackNames[j-1],trackNames[j])>0;j--){
  char temp[56];strcpy(temp,trackNames[j-1]);strcpy(trackNames[j-1],trackNames[j]);strcpy(trackNames[j],temp);
 }
 uiTrackCount=n;
 FSInfo info;
 if(fsOK && LittleFS.info(info) && info.totalBytes){
  uint32_t pct=(uint64_t(info.usedBytes)*100u+info.totalBytes/2)/info.totalBytes;
  uiFlashPercent=uint8_t(pct>100u?100u:pct);
 }else uiFlashPercent=0;
 if(uiSelected>=n)uiSelected=0;
 __dmb();++uiListSeq;
}
void cancelFade(){fading=false;fadeLeft=0;pendingAction=FADE_NONE;pendingUsb=false;}
void enterWait(){cancelFade();playbackEnabled=false;done=true;uiInfinite=false;uiMode=UI_WAIT;if(trackFile)trackFile.close();externalSong=false;cacheLen=0;}
// Streaming raw DEFLATE, with a checkpoint of the entire decoder and unread output.
struct GzipState {
 tinfl_decompressor dec;
 uint8_t input[2048], dict[32768];
 uint32_t filePos, remaining, off, avail, produced, begin, end, crc;
 bool finished;
};
static GzipState gzState, gzLoop;
static bool streaming=false, checkpoint=false;
static uint32_t gzCRC;
static bool refillGzip(){
 auto &g=gzState;
 while(!g.finished){
  if(g.off==g.avail && g.remaining){
   size_t n=min(uint32_t(sizeof(g.input)),g.remaining);
   if(!trackFile.seek(g.filePos))return false;
   g.avail=trackFile.read(g.input,n);g.off=0;
   if(g.avail!=n)return false;
   g.filePos+=n;g.remaining-=n;
  }
  size_t in=g.avail-g.off;
  uint32_t d=g.produced&32767u;
  size_t out=32768u-d;
  tinfl_status st=tinfl_decompress(&g.dec,g.input+g.off,&in,g.dict,g.dict+d,&out,g.remaining?TINFL_FLAG_HAS_MORE_INPUT:0);
  g.off+=in;g.begin=g.produced;g.produced+=out;g.end=g.produced;
  g.crc=mz_crc32(g.crc,g.dict+d,out);
  if(st<0 || g.produced>trackSize)return false;
  if(st==TINFL_STATUS_DONE){g.finished=true;if(g.produced!=trackSize || g.crc!=gzCRC || g.remaining || g.off!=g.avail)return false;}
  if(out)return true;
  if(!in && (g.finished || g.off<g.avail || !g.remaining))return false;
 }
 return false;
}
static bool openTrackPath(const char *path){
 if(trackFile)trackFile.close();externalSong=false;cacheLen=0;checkpoint=false;
 streaming=!strcasecmp(path+strlen(path)-4,".vgz");
 trackFile=LittleFS.open(path,"r");if(!trackFile)return false;
 trackSize=trackFile.size();
 if(streaming){
  uint32_t size=trackSize;uint8_t h[10],tail[8];
  if(size<18 || trackFile.read(h,10)!=10 || h[0]!=31 || h[1]!=139 || h[2]!=8 || (h[3]&224))return false;
  auto byte=[&]()->int {return trackFile.position()<size-8?trackFile.read():-1;};
  if(h[3]&4){int a=byte(),b=byte();if(a<0||b<0)return false;for(int n=a+256*b;n--;){if(byte()<0)return false;}}
  for(int flag=8;flag<=16;flag*=2)if(h[3]&flag){int c;do{c=byte();if(c<0)return false;}while(c);}
  if(h[3]&2){if(byte()<0||byte()<0)return false;}
  uint32_t start=trackFile.position();if(start>=size-8 || !trackFile.seek(size-8)||trackFile.read(tail,8)!=8)return false;
  gzCRC=0;trackSize=0;for(int i=0;i<4;i++){gzCRC|=uint32_t(tail[i])<<(8*i);trackSize|=uint32_t(tail[i+4])<<(8*i);}
  memset(&gzState,0,sizeof(gzState));tinfl_init(&gzState.dec);gzState.filePos=start;gzState.remaining=size-8-start;
  if(trackSize<0x40 || !refillGzip())return false;
 }
 externalSong=true;done=false;
 return true;
}
// A faded transition keeps I2S running so the queued fade tail is not discarded.
static void gd3Send(const String &p,const char *prefix);
static void loadTrackDisplayTitle(const String &p,char (&title)[TRACK_DISPLAY_TITLE_SIZE]);
// 自発通知だけIDを外す。遅延応答は選曲要求のIDを保存して返す。
static void sendTrack(){
 if(!Serial)return;
 char tag[7];memcpy(tag,reply.tag(),7);reply.clear();
 reply.printf("TRACK %08lX %s %lu\n",(unsigned long)trackGen,trackGen?activePath+1:"-",(unsigned long)selectedSize);
 if(tag[0])reply.set(tag);
}
static bool startTrack(const char *name,bool keepAudio){
 char path[64];snprintf(path,sizeof(path),"/%s",name);
 bool changed=!trackGen || strcmp(activePath,path);
 cancelOutput();done=true;playbackEnabled=false;useFactory();
 if(!keepAudio)stopAudio();
 // 曲変更時だけ設定を保存。失敗時は再生を優先する。
 if(changed && fsOK)volume.saveIfChanged();
 strcpy(activePath,path);oledLoading=true;streamError=false;
 uint32_t next=++genCounter;if(!next)next=++genCounter;
 char tag[7],prefix[32];memcpy(tag,reply.tag(),7);reply.clear();
 snprintf(prefix,sizeof(prefix),"GD3PLAY %08lX",(unsigned long)next);if(Serial)gd3Send(String(path),prefix);
 char gd3Title[TRACK_DISPLAY_TITLE_SIZE]={};
 loadTrackDisplayTitle(String(path),gd3Title);
 if(tag[0])reply.set(tag);
 resetPlayback();if(!done)resumeAudio();oledLoading=false;
 if(done || !audioActive){enterWait();streamError=true;trackGen=selectedSize=0;sendTrack();clearInterval();return false;}
 trackGen=next;selectedSize=trackFile.size();
 setTitle(name,gd3Title);for(unsigned i=0;i<uiTrackCount;i++)if(!strcmp(trackNames[i],name)){uiSelected=i;break;}
 playbackEnabled=true;uiMode=UI_PLAY;clearInterval();sendTrack();return true;
}
static void requestTrack(const char *name,bool usb,bool isM){
 if(playbackEnabled && !done && strcmp(activePath+1,name)){
  strncpy(pendingName,name,sizeof(pendingName)-1);pendingName[sizeof(pendingName)-1]=0;
  pendingAction=FADE_SELECT;pendingUsb=usb;pendingIsM=isM;if(usb)memcpy(pendingTag,reply.tag(),7);
  if(!fading){fading=true;fadeLeft=FADE_SAMPLES;}uiMode=UI_PLAY;
 }else{
  bool ok=startTrack(name,false);
  if(usb)reply.println(isM?(ok?"OK M":"ERR M FORMAT"):(ok?"OK SELECT PLAY":"ERR SELECT FORMAT"));
 }
}
static void requestStop(bool usb){
 if(playbackEnabled && !done){
  pendingAction=FADE_STOP;pendingUsb=usb;if(usb)memcpy(pendingTag,reply.tag(),7);
  if(!fading){fading=true;fadeLeft=FADE_SAMPLES;}uiMode=UI_PLAY;
 }else{cancelOutput();enterWait();streamError=false;clearInterval();if(usb)reply.println("OK M");}
}
static const char *nextRepeatTrack(const char *name){
 if(!uiTrackCount)return name;
 unsigned i=0;
 for(;i<uiTrackCount;i++)if(!strcmp(name,trackNames[i]))break;
 return trackNames[i==uiTrackCount?0:(i+1)%uiTrackCount];
}
static void finishFade(){
 FadeAction action=pendingAction;bool usb=pendingUsb,isM=pendingIsM;
 char tag[7];memcpy(tag,pendingTag,7);cancelFade();reply.clear();if(usb && tag[0])reply.set(tag);
 if(action==FADE_SELECT){bool ok=startTrack(pendingName,true);if(usb)reply.println(isM?(ok?"OK M":"ERR M FORMAT"):(ok?"OK SELECT PLAY":"ERR SELECT FORMAT"));}
 else if(action==FADE_REPEAT_ALL){
  char name[56];
  strcpy(name,nextRepeatTrack(activePath+1));
  startTrack(name,true);
 }
 else{cancelOutput();enterWait();streamError=false;clearInterval();if(usb)reply.println("OK M");}
 reply.clear();commandEnd=millis();
}
void selectTrack(uint8_t index){
 if(index<uiTrackCount)requestTrack(trackNames[index],false,false);
}
void pollControls(){
 // 4-state quadrature decoder, one action per complete detent (4 edges).
 static uint8_t prev=0;static int8_t accum=0;
 static uint32_t lastButtonMs[3]={0};
 static bool lastButton[3]={true,true,true};
 uint8_t ab=(digitalRead(ENC_A)<<1)|digitalRead(ENC_B);
 static const int8_t delta[16]={0,-1,1,0, 1,0,0,-1, -1,0,0,1, 0,1,-1,0};
 accum+=delta[(prev<<2)|ab];prev=ab;
 int dir=0;
 if(accum>=4){dir=1;accum=0;}
 else if(accum<=-4){dir=-1;accum=0;}
 if(dir){
  if(uiMode==UI_PLAY && partMode){partCh=(partCh+17+dir)%17;}
  else if(uiMode==UI_PLAY){int v=int(uiVolume)+dir;setVolume(uint8_t(constrain(v,0,99)));}
  else if(uiMode==UI_SELECT && uiTrackCount){
   int v=int(uiSelected)+dir;
   if(v<0)v=uiTrackCount-1;else if(v>=uiTrackCount)v=0;
   uiSelected=uint8_t(v);
  }
 }
 const int pins[3]={ENC_SW,BTN_BACK,BTN_CONFIRM};
 const uint32_t t=millis();
 static bool pushPending=false;static uint32_t pushAt=0;
 static RepeatClick repeatClick;
 if(uiMode!=UI_PLAY || !playbackEnabled || partMode || pendingUsb)repeatClick.cancel();
 if(!playbackEnabled)partMode=false;
 if(pushPending && !digitalRead(ENC_SW) && t-pushAt>=650){pushPending=false;repeatClick.cancel();if(playbackEnabled)partMode=!partMode;}
 for(int i=0;i<3;i++){
  bool high=digitalRead(pins[i]);
  if(high!=lastButton[i] && t-lastButtonMs[i]>=35){
   lastButton[i]=high;lastButtonMs[i]=t;
   if(i==0 && high && pushPending){
    pushPending=false;
    if(!pendingUsb){
     if(partMode)toggleMute(1u<<partCh);
     else if(repeatClick.expired(t)){repeatClick.cancel();refreshTracks();uiMode=UI_SELECT;}
     else if(repeatClick.click(t))repeatMode=(repeatMode+1)%3;
    }
    continue;
   }
   if(!high){
    if(pendingUsb)continue; // Wait for the CDC command to complete.
    if(i==0 && uiMode==UI_PLAY && playbackEnabled){pushPending=true;pushAt=t;continue;}
    if(i!=0)repeatClick.cancel();
    if(partMode && i!=0){if(i==1)toggleSolo(partCh+1);else toggleMute(partCh<9?511u:partCh<12?7u<<9:31u<<12);continue;}
    if(i==0){if(uiMode==UI_SELECT)uiMode=trackGen?UI_PLAY:UI_WAIT;
             else {refreshTracks();uiMode=UI_SELECT;}}
    else if(i==1){requestStop(false);}
    else if(uiMode==UI_SELECT){selectTrack(uiSelected);}
    else if(uiMode==UI_PLAY && trackGen){char n[56];strcpy(n,activePath+1);requestTrack(n,false,false);}
   }
  }
 }
 if(!pushPending && repeatClick.expired(t)){
  repeatClick.cancel();refreshTracks();uiMode=UI_SELECT;
 }
}

static uint32_t crcUpdate(uint32_t crc,const uint8_t *p,size_t n){
 while(n--){crc^=*p++;for(int i=0;i<8;i++)crc=(crc>>1)^((crc&1)?0xedb88320u:0);}
 return crc;
}
uint8_t at(uint32_t p){
 if(!externalSong || !trackFile || p>=trackSize){done=true;streamError=true;return 0;}
 if(streaming){
  if(p<gzState.produced && gzState.produced-p>32768u){done=true;streamError=true;return 0;}
  while(p>=gzState.end){if(!refillGzip()){done=true;streamError=true;return 0;}}
  return gzState.dict[p&32767u];
 }
 if(p<cacheStart || p>=cacheStart+cacheLen){
   if(!trackFile.seek(p)){done=true;streamError=true;return 0;}
   cacheStart=p;
   cacheLen=trackFile.read(readCache,sizeof(readCache));
   if(!cacheLen){done=true;streamError=true;return 0;}
 }
 return readCache[p-cacheStart];
}
uint32_t le32(uint32_t p){return uint32_t(at(p)) | uint32_t(at(p+1))<<8 | uint32_t(at(p+2))<<16 | uint32_t(at(p+3))<<24;}
void resetPlayback(){
 cancelFade();streamError=false;uiInfinite=false;clearMute();oledRhythm=false;totalSamples=loopSamples=0;
 telemetryLoops=0;memset(telemetryPeak,0,sizeof(telemetryPeak));
 if(!openTrackPath(activePath)){if(trackFile)trackFile.close();externalSong=false;done=true;playbackEnabled=false;return;}
 if(at(0)!='V'||at(1)!='g'||at(2)!='m'||at(3)!=' '){done=true;return;}
 OPLL_reset(fm);PSG_reset(psg);SCC_reset(scc);fm->output_mute=psg->output_mute=scc->output_mute=0;
 // VGM offsets are relative to the header field itself.
 uint8_t header[0x38];for(unsigned i=0;i<sizeof(header);i++)header[i]=at(i);
 auto readHeaderU32=[&](unsigned p){return uint32_t(header[p])|uint32_t(header[p+1])<<8|uint32_t(header[p+2])<<16|uint32_t(header[p+3])<<24;};
 const uint32_t dataOffset=readHeaderU32(0x34);
 const uint32_t dataStart=dataOffset ? 0x34+dataOffset : 0x40;
 // Do not read clock fields beyond the header or in older VGM versions.
 const uint32_t version=readHeaderU32(8);
 useFM=readHeaderU32(0x10)!=0;
 usePSG=version<0x151 || dataStart<0x78 || le32(0x74)!=0;
 // SCC+識別フラグは演奏データと重ならない有効なヘッダーからのみ取得。
 const bool hasSccClock=vgmSccHasClock(version,dataStart,trackSize);
 const uint32_t sccClock=hasSccClock?le32(0x9c):0;
 useSCC=!hasSccClock || sccClock!=0;
 // 音源リセット後、最初の演奏コマンドの前にモードを設定する。
 vgmSccInitMode(scc,sccClock);
 totalSamples=readHeaderU32(0x18);loopSamples=readHeaderU32(0x20);
 const uint32_t rawLoop=readHeaderU32(0x1c);
 const uint32_t candidate=rawLoop ? 0x1c+rawLoop : 0;
 loopPosition=(candidate>=dataStart && candidate<trackSize) ? candidate : 0;
 pos=dataStart;waitSamples=frames=peak=clipped=0;
 done=done || (dataStart>=trackSize);started=false;startupBlocks=0;blocks=work=maxWork=under=partial=0;
 totalUnder=0;wallStart=millis();pcmVolume.reset(volume.load());
 uiInfinite=!done && loopPosition!=0;oledFrames=0;oledDone=done;
}
bool openUploaded(){
 if(!fsOK||!LittleFS.exists(activePath))return false;
 File f=LittleFS.open(activePath,"r");
 if(!f)return false;
 if(f.size()<0x100 || f.read()!= 'V' || f.read()!= 'g' || f.read()!= 'm' || f.read()!= ' '){f.close();return false;}
 if(trackFile)trackFile.close();
 trackFile=f;trackSize=trackFile.size();externalSong=true;cacheLen=0;
 return true;
}
void useFactory(){if(trackFile)trackFile.close();externalSong=false;trackSize=0;cacheLen=0;}
bool safeName(const char *name){
 size_t n=strlen(name);if(n<5||n>55||name[0]=='/'||name[0]=='.')return false;
 for(size_t i=0;i<n;i++){char c=name[i];if(!((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='_'||c=='-'||c=='.'))return false;}
 return !strcasecmp(name+n-4,".vgm") || !strcasecmp(name+n-4,".vgz");
}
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
static uint32_t gd3Read32(uint32_t p){uint32_t v=0;for(unsigned i=0;i<4;i++)v|=uint32_t(at(p+i))<<(8*i);return v;}
static const char *gd3Extract(const String &p,Gd3Writer &w);
static const char *gd3Extract(const String &p,Gd3Writer &w){
 if(!openTrackPath(p.c_str())||trackSize<0x40||gd3Read32(0)!=0x206d6756||done)return "error";
 uint32_t rel=gd3Read32(0x14);if(done)return "error";
 if(!rel){w.text("\"status\":\"none\"}");return "none";}
 if(rel>trackSize-0x14)return "error";
 uint32_t off=rel+0x14;
 if(off<0x40||trackSize-off<12)return "error";
 // VGZの長い読み飛ばしでは定期的に他タスクへCPUを譲る。
 if(streaming){unsigned blocks=0;while(off>=gzState.end){if(!refillGzip()||gzState.finished && off>=gzState.end)return "error";if((++blocks&31)==0)delay(1);}}
 if(gd3Read32(off)!=0x20336447||gd3Read32(off+4)!=0x100)return "error";
 uint32_t len=gd3Read32(off+8);if(done||len>8192||(len&1)||len>trackSize-off-12)return "error";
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
 if(playbackEnabled)return false;
 String cache=gd3Path(p);LittleFS.remove(gd3Temp);
 // ループスナップショット用の空き領域を圧迫しないよう余裕を残す。
 FSInfo space; if(!LittleFS.info(space) || space.totalBytes-space.usedBytes<65536u)return false;
 File f=LittleFS.open(gd3Temp,"w");if(!f)return false;
 Gd3Writer w(f);w.text("{\"file\":\"");w.text(p.c_str()+1);w.text("\",");
 // 停止中のみ既存の展開器を借用し、再生開始時に初期化する。
 uint32_t savedSize=trackSize;bool savedError=streamError;
 const char *result=gd3Extract(p,w);useFactory();trackSize=savedSize;done=true;checkpoint=false;streamError=savedError;
 w.flush();f.close();
 bool ok=w.ok&&strcmp(result,"error")!=0;
 if(ok)ok=LittleFS.rename(gd3Temp,cache);
 if(!ok)LittleFS.remove(gd3Temp);return ok;
}
static void loadTrackDisplayTitle(const String &p,char (&title)[TRACK_DISPLAY_TITLE_SIZE]){
 String cache=gd3Path(p);
 if(!LittleFS.exists(cache)&&!Serial)gd3Build(p);
 File file=LittleFS.open(cache,"r");
 readDisplayTitle(file,title);
}
static void gd3Send(const String &p,const char *prefix){
 String cache=gd3Path(p);
 if(!LittleFS.exists(cache))gd3Build(p);
 File f=LittleFS.open(cache,"r");reply.print(prefix);reply.print(' ');
 if(f){uint8_t b[256];while(f.available()){size_t n=f.read(b,sizeof(b));if(!n)break;reply.write(b,n);}f.close();reply.println();}
 else {reply.print("{\"file\":\"");reply.print(p.c_str()+1);reply.println("\",\"status\":\"error\"}");}
}
static void gd3List(){
 if(!fsOK){reply.println("ERR FS");return;}
 if(playbackEnabled){reply.println("ERR GD3LIST PLAYING");return;}
 Dir dir=LittleFS.openDir("/");
 while(dir.next()){
  String n=dir.fileName();if(n.startsWith("/"))n.remove(0,1);
  if(safeName(n.c_str())){gd3Send("/"+n,"GD3");delay(1);}
 }
 reply.println("OK GD3LIST");
}

void listFiles(){
 if(!fsOK){reply.println("ERR FS");return;}
 FSInfo fsInfo;
 if(!LittleFS.info(fsInfo)){reply.println("ERR FS INFO");return;}
 reply.print("FS total=");reply.print(fsInfo.totalBytes);reply.print(" used=");reply.println(fsInfo.usedBytes);
 Dir dir=LittleFS.openDir("/");
 while(dir.next()){
  String n=dir.fileName();
  const char *name=n.c_str();if(*name=='/')++name;
  if(!safeName(name))continue;
  reply.print("FILE ");reply.print(name);reply.print(" ");reply.println(dir.fileSize());
 }
 reply.println("OK LIST");
}

// 診断の区間は曲世代を跨がない。未取得値は0で代用しない。
static void clearInterval(){work=0;blocks=maxWork=peak=clipped=under=partial=misses=0;debugLast=millis();}
static void diagReset(){clearInterval();++diagEpoch;diagN=diagUnderTotal=heapMin=0;}
static void cancelOutput(){
 if(txPos && txPos<txLen && txBuffer[txPos-1]!='\n'){
  size_t end=txPos;while(end<txLen && txBuffer[end]!='\n')++end;if(end<txLen)++end;
  if(Serial)Serial.write((const uint8_t*)txBuffer+txPos,end-txPos);
 }txLen=txPos=0;
}
static void handleCommand(const char *line){
 if(pendingUsb){reply.println("ERR BUSY FADING");return;}
 if(!strncmp(line,"M ",2)){
  const char *c=line+2;unsigned v=0;
  if(!strcmp(c,"P")){if(!trackGen){reply.println("ERR M NO_TRACK");return;}char n[56];strcpy(n,activePath+1);requestTrack(n,true,true);return;}
  if(!strcmp(c,"X")){requestStop(true);return;}
  if(c[0]=='V' && rev8Digits(c+1,2,false,v)){setVolume(v);reply.println("OK M");return;}
  if(c[0]=='R' && rev8Digits(c+1,1,false,v)&&v<=2){repeatMode=v==0?2:v==1?0:1;reply.println("OK M");return;}
  if(c[0]=='E' && rev8Digits(c+1,1,false,v)&&v<=1){metersEnabled=v!=0;reply.println("OK M");return;}
  if(c[0]=='V'||c[0]=='R'||c[0]=='E'){reply.println("ERR M ARG");return;}
  if(!*c||!strchr("CMTS",c[0])){reply.println("ERR M UNSUPPORTED");return;}
  if(!playbackEnabled||fading){reply.println("ERR M STOPPED");return;}
  if(!strcmp(c,"C")){partMute=savedMute=0;solo=0;}
  else if((c[0]=='M'||c[0]=='T')&&rev8Digits(c+1,5,true,v)&&v<=0x1ffffu&&(c[0]=='M'||v)){
   if(c[0]=='T')toggleMute(v);else{solo=0;partMute=savedMute=v;}
  }else if(c[0]=='S'&&rev8Digits(c+1,2,false,v)&&v<=17){if(!v){if(solo)partMute=savedMute;solo=0;}else if(solo!=v)toggleSolo(v);}
  else{reply.println("ERR M ARG");return;}reply.println("OK M");return;
 }
 if(!strcmp(line,"DEBUG ON")||!strcmp(line,"DEBUG OFF")){debugLogs=!strcmp(line,"DEBUG ON");diagReset();reply.println(debugLogs?"OK DEBUG ON":"OK DEBUG OFF");return;}
 if(!strcmp(line,"DEBUG 1")||!strcmp(line,"DEBUG 5")||!strcmp(line,"DEBUG 10")){debugPeriod=atoi(line+6)*1000u;diagReset();reply.println("OK DEBUG PERIOD");return;}
 if(!strcmp(line,"DEBUG RESET")){diagReset();reply.println("OK DEBUG RESET");return;}
 if(!strcmp(line,"DEBUG?")){reply.printf("DEBUG enabled=%u period_ms=%lu epoch=%lu\nOK DEBUG?\n",unsigned(debugLogs),(unsigned long)debugPeriod,(unsigned long)diagEpoch);return;}
 if(!strcmp(line,"DIAGCAP")){reply.println("CAP frames 1\nCAP blocks 1\nCAP sum_us 1\nCAP max_us 1\nCAP miss 1\nCAP peak 1\nCAP clip 1\nCAP peak_pre_fade 0\nCAP clip_pre_fade 0\nCAP under 1\nCAP under_total 1\nCAP missing_frames NA\nCAP partial 1\nCAP buf_cfg 1\nCAP buf_cap 0\nCAP buf_now 0\nCAP buf_min 0\nCAP buf_max 0\nCAP heap_total 1\nCAP heap_free 1\nCAP heap_largest 0\nCAP heap_min 1\nCAP wall_ms 1\nCAP load_ms 0\nCAP switch_ms 0\nCAP restore_us 0\nCAP bt_conn NA\nOK DIAGCAP");return;}
 if(!strcmp(line,"PLAYINFO OFF")){telemetryEnabled=false;memset(telemetryPeak,0,sizeof(telemetryPeak));reply.println("OK PLAYINFO OFF");return;}
 if(!strcmp(line,"PLAYINFO ON")||!strncmp(line,"PLAYINFO ON ",12)){
  unsigned period=200;char extra;
  if(strcmp(line,"PLAYINFO ON")&&(sscanf(line+12,"%u %c",&period,&extra)!=1||period<100||period>5000)){reply.println("ERR PLAYINFO ARG");return;}
  telemetryPeriod=period;telemetryLast=millis();memset(telemetryPeak,0,sizeof(telemetryPeak));telemetryEnabled=true;reply.println("OK PLAYINFO ON");return;
 }
 if(!strcmp(line,"STATUS")){reply.printf("STATUS protocol=8 playing=%u putack=0 model=RP2350 fw=Rev8.1 p=1 m=1 d=1 gd3=1 partmute=1 btname=0 btsetup=0 getack=0 mode=PLAYER\nSTATUS audio=I2S dac=PCM5102A volume=PCM rate=44100 bits=16 heap_scope=RP_HEAP cpu_mhz=%lu\nOK STATUS\n",unsigned(playbackEnabled),(unsigned long)(clock_get_hz(clk_sys)/1000000));return;}
 if(!strcmp(line,"TRACK?")){reply.printf("TRACK %08lX %s %lu\nOK TRACK?\n",(unsigned long)trackGen,trackGen?activePath+1:"-",(unsigned long)selectedSize);return;}
 if(!strcmp(line,"MEMINFO")){reply.printf("D M ep=%lu n=%lu g=%lu heap_free=%lu heap_total=%lu heap_largest=NA\nOK MEMINFO\n",(unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned long)rp2040.getFreeHeap(),(unsigned long)rp2040.getTotalHeap());return;}
 if(!strcmp(line,"FSINFO")){if(playbackEnabled){reply.println("ERR FSINFO BUSY");return;}FSInfo info;bool ok=fsOK&&LittleFS.info(info);reply.printf("FS mounted=%u total=%lu used=%lu count=%u\nOK FSINFO\n",unsigned(ok),(unsigned long)(ok?info.totalBytes:0),(unsigned long)(ok?info.usedBytes:0),unsigned(uiTrackCount));return;}
 if(!strcmp(line,"LIST")){if(playbackEnabled)reply.println("ERR LIST BUSY");else listFiles();return;}
 if(!strcmp(line,"GD3LIST")){gd3List();return;}
 if(!strncmp(line,"GD3GET ",7)){
  if(playbackEnabled){reply.println("ERR GD3GET BUSY");return;}if(!safeName(line+7)){reply.println("ERR GD3GET ARG");return;}
  String path=String("/")+(line+7);if(!fsOK||!LittleFS.exists(path)){reply.println("ERR GD3GET NOT_FOUND");return;}gd3Send(path,"GD3");reply.println("OK GD3GET");return;
 }
 if(!strncmp(line,"SELECT ",7)||!strncmp(line,"DELETE ",7)){
  bool sel=line[0]=='S';const char *verb=sel?"SELECT":"DELETE";const char *name=line+7;
  if(!fsOK){reply.printf("ERR %s FS\n",verb);return;}
  if(!safeName(name)){reply.printf("ERR %s ARG\n",verb);return;}
  char path[64];snprintf(path,sizeof(path),"/%s",name);
  if(!LittleFS.exists(path)){reply.printf("ERR %s NOT_FOUND\n",verb);return;}
  if(sel){requestTrack(name,true,false);return;}
  if(playbackEnabled){reply.println("ERR DELETE BUSY");return;}
  if(!gd3Invalidate(String(path))){reply.println("ERR DELETE CACHE");return;}
  if(LittleFS.remove(path)){if(trackGen&&!strcmp(path,activePath)){enterWait();trackGen=selectedSize=0;setTitle("MSoniX","");sendTrack();}refreshTracks();reply.println("OK DELETE");}else reply.println("ERR DELETE WRITE");return;
 }
 if(!strncmp(line,"PUT ",4)){
  char name[56],sizes[11],crcs[9],extra;unsigned sz=0,crc=0;
  if(sscanf(line+4,"%55s %10s %8s %c",name,sizes,crcs,&extra)!=3||!safeName(name)||strlen(sizes)>7||!rev8Digits(sizes,strlen(sizes),false,sz)||!rev8Digits(crcs,8,true,crc)||sz<18||sz>4000000){reply.println("ERR PUT ARG");return;}
  if(!fsOK){reply.println("ERR PUT FS");return;}
  if(playbackEnabled){reply.println("ERR PUT BUSY");return;}
  snprintf(uploadPath,sizeof(uploadPath),"/%s",name);enterWait();stopAudio();oledReceiving=true;LittleFS.remove("/upload.tmp");
  FSInfo space;if(!LittleFS.info(space)||sz>space.totalBytes-space.usedBytes){oledReceiving=false;reply.println("ERR PUT SPACE");return;}
  uploadFile=LittleFS.open("/upload.tmp","w");if(!uploadFile){oledReceiving=false;reply.println("ERR PUT OPEN");return;}
  uploadRemaining=sz;expectedCRC=crc;uploadCRC=0xffffffffu;uploadLast=millis();receiving=true;reply.println("READY");return;
 }
 if(!strncmp(line,"PUTACK ",7)){reply.println("ERR PUTACK UNSUPPORTED");return;}
 reply.println("ERR CMD");
}
static void abortUpload(const char *code){
 if(uploadRemaining)uploadQuarantine=true;uploadFile.close();LittleFS.remove("/upload.tmp");receiving=false;oledReceiving=false;reply.printf("ERR PUT %s\n",code);reply.clear();commandEnd=millis();
}
void pollUSB(){
 if(uploadQuarantine){while(Serial.available())Serial.read();return;}
 if(receiving){
  uint8_t temp[512];size_t n=Serial.available();if(n>sizeof(temp))n=sizeof(temp);if(n>uploadRemaining)n=uploadRemaining;
  if(n){n=Serial.readBytes((char*)temp,n);uploadRemaining-=n;if(n)uploadLast=millis();if(uploadFile.write(temp,n)!=n){abortUpload("WRITE");return;}uploadCRC=crcUpdate(uploadCRC,temp,n);}
  if(millis()-uploadLast>30000){abortUpload("TIMEOUT");return;}
  if(!uploadRemaining){
   uploadFile.close();if((uploadCRC^0xffffffffu)!=expectedCRC){abortUpload("CRC");return;}
   File check=LittleFS.open("/upload.tmp","r");bool gz=!strcasecmp(uploadPath+strlen(uploadPath)-4,".vgz");
   bool valid=check&&check.size()>=(gz?18:0x40);if(valid){int c0=check.read(),c1=check.read(),c2=check.read(),c3=check.read();valid=gz?(c0==31&&c1==139&&c2==8):(c0=='V'&&c1=='g'&&c2=='m'&&c3==' ');}if(check)check.close();
   if(!valid){abortUpload("FORMAT");return;}if(!gd3Invalidate(String(uploadPath))){abortUpload("CACHE");return;}
   // LittleFSのrenameで既存ファイルを置換。先に元ファイルを削除しない。
   if(!LittleFS.rename("/upload.tmp",uploadPath)){abortUpload("SAVE");return;}
   // Keep I2S stopped through the cache update and the host's LIST/GD3 requests.
   // startTrack() restarts it after validating and opening the next track.
   receiving=false;oledReceiving=false;reply.println("OK SAVED");reply.clear();
   if(trackGen&&!strcmp(activePath,uploadPath)){trackGen=selectedSize=0;setTitle("MSoniX","");sendTrack();}
   refreshTracks();gd3Build(String(uploadPath));commandEnd=millis();
  }return;
 }
 inputLine.expire();
 while(Serial.available()){
  int c=Serial.read();int result=inputLine.feed(c);if(c!='\n')continue;
  cancelOutput();reply.clear();
  if(result<0)reply.println("ERR LINE LENGTH");
  else if(result>0){const char *cmd=rev8Unwrap(inputLine.data);if(!cmd)reply.println("ERR LINE ARG");else if(inputLine.cr&&!strncmp(cmd,"PUT ",4))reply.println("ERR PUT ARG");else handleCommand(cmd);}
  inputLine.reset();commandEnd=millis();if(receiving)break;reply.clear();
 }
}
void sccWrite(uint8_t port,uint8_t a,uint8_t v){
  // ESP32 Rev.8.0dで実機確認されたSCC/SCC+のVGMマッピング。
  vgmSccWrite(scc,port,a,v);
}
bool need(uint32_t n){if(pos<=trackSize && n<=trackSize-pos)return true;done=true;streamError=true;return false;}
static void repeatLoop(){
 if(streaming)gzState=gzLoop;
 pos=loopPosition;
 ++telemetryLoops;
 if(repeatMode==1 && externalSong && telemetryLoops>=2 && !fading){
  pendingAction=FADE_REPEAT_ALL;
  fading=true;
  fadeLeft=FADE_SAMPLES;
 }
}
void commands(){
  // Guard against malformed VGMs with no wait commands (avoids an infinite loop).
  uint32_t commandsWithoutWait=0;
  while(!waitSamples&&!done){
    if(++commandsWithoutWait>65536){done=true;streamError=true;return;}
    if(pos>=trackSize){
      if(loopPosition && (!streaming || checkpoint))repeatLoop();
      else {done=true;playbackEnabled=false;}
      continue;
    }
    if(!need(1))return;
    if(streaming && !checkpoint && pos==loopPosition){at(pos);if(done)return;gzLoop=gzState;checkpoint=true;}
    uint8_t c=at(pos++);if(done)return;
    if(c==0x51 || c==0xa0){if(!need(2))return; uint8_t a=at(pos++),v=at(pos++); if(c==0x51){useFM=true;OPLL_writeReg(fm,a,v);}else{usePSG=true;PSG_writeReg(psg,a&15,v);}}
    else if(c==0xd2){if(!need(3))return;uint8_t p=at(pos++),a=at(pos++),v=at(pos++);useSCC=true;sccWrite(p,a,v);}
    else if(c==0x61){if(!need(2))return;waitSamples=uint32_t(at(pos))|(uint32_t(at(pos+1))<<8);pos+=2;}
    else if(c==0x62)waitSamples=735;
    else if(c==0x63)waitSamples=882;
    else if(c>=0x70&&c<=0x7f)waitSamples=(c&15)+1;
    else if(c==0x66){
      if(loopPosition && (!streaming || checkpoint))repeatLoop();
      else {done=true;playbackEnabled=false;}
    }
    else {done=true;streamError=true;}
  }
}
void setup(){
 Serial.begin(115200);
 pinMode(ENC_A,INPUT_PULLUP);pinMode(ENC_B,INPUT_PULLUP);
 pinMode(ENC_SW,INPUT_PULLUP);pinMode(BTN_BACK,INPUT_PULLUP);pinMode(BTN_CONFIRM,INPUT_PULLUP);
 fsOK=LittleFS.begin();
 if(fsOK){LittleFS.remove("/temp.vgm");LittleFS.remove(gd3Temp);LittleFS.remove("/upload.tmp");volume.restore();}setVolume(volume.load());pcmVolume.reset(volume.load());
 fm=OPLL_new(3579545,RATE);
 psg=PSG_new(1789773,RATE);
 scc=SCC_new(3579545,RATE);
 if(!fm||!psg||!scc){Serial.println("Allocation failed");while(1)delay(100);}
 OPLL_reset(fm); PSG_reset(psg); SCC_reset(scc);
 SCC_set_quality(scc, 4);
 Serial.println("SCC HQ4 mode=4 (4x internal updates)");
 PSG_setVolumeMode(psg,2);
 refreshTracks();enterWait();
 i2s.setBCLK(2);i2s.setDATA(4);i2s.setBitsPerSample(16);i2s.setBuffers(32,512);
 if(!i2s.begin(RATE)){Serial.println("I2S begin failed");while(1)delay(100);}
 wallStart=millis();
}
// 送信可能な場合のみ通知する。転送中・コマンド処理中は送信しない。
static bool canNotify(){return Serial && !receiving && !uploadQuarantine && !pendingUsb && !inputLine.len && !inputLine.bad && !Serial.available() && millis()-commandEnd>=30;}
static void pumpOutput(){
 if(!Serial){txLen=txPos=0;return;}
 if(receiving||pendingUsb||txPos>=txLen)return;
 if(Serial.available() && (!txPos||txBuffer[txPos-1]=='\n'))return;
 int room=Serial.availableForWrite();if(room<=0)return;size_t n=txLen-txPos;if(n>(size_t)room)n=room;if(n>64)n=64;
 for(size_t i=0;i<n;i++)if(txBuffer[txPos+i]=='\n'){n=i+1;break;}
 txPos+=Serial.write((const uint8_t*)txBuffer+txPos,n);
}
static void pumpTelemetry(){
 if(!telemetryEnabled||!canNotify()||txPos<txLen||millis()-telemetryLast<telemetryPeriod)return;
 telemetryLast=millis();bool running=playbackEnabled&&!done;
 unsigned effective=running?partMute:0,so=running?solo:0,base=so?savedMute:effective;
 unsigned state=running?(fading?2:1):streamError?4:0;
 unsigned flags=(trackGen?1:0)|(running&&oledRhythm?2:0)|(running?4:0)|(metersEnabled?8:0);
 int n=snprintf(txBuffer,sizeof(txBuffer),"P %04X %08lX %u %02X %08lX %08lX %02u %u %05X %05X %02u ",unsigned(++pseq),(unsigned long)trackGen,state,flags,(unsigned long)(trackGen?uint64_t(frames)*1000/RATE:0),(unsigned long)(trackGen?telemetryLoops:0),unsigned(volume.load()),repeatMode==2?0u:repeatMode==0?1u:2u,base,effective,so);
 const char hex[]="0123456789ABCDEF";
 for(unsigned c=0;c<17;c++){uint32_t v=running&&!(effective&(1u<<c))?telemetryPeak[c]:0;if(v>65535u)v=65535u;for(int shift=12;shift>=0;shift-=4)txBuffer[n++]=hex[(v>>shift)&15];}
 txBuffer[n++]='\n';txPos=0;txLen=n;memset(telemetryPeak,0,sizeof(telemetryPeak));
}
static void scheduleDiagnostics(){
 if(!debugLogs||!canNotify()||txPos<txLen||millis()-debugLast<debugPeriod)return;
 uint32_t dt=millis()-debugLast,heap=rp2040.getFreeHeap();if(!heapMin||heap<heapMin)heapMin=heap;++diagN;diagUnderTotal+=under;
 char pk[16]="NA",cl[16]="NA";if(blocks){snprintf(pk,sizeof(pk),"%lu",(unsigned long)peak);snprintf(cl,sizeof(cl),"%lu",(unsigned long)clipped);}
 int n=snprintf(txBuffer,sizeof(txBuffer),
 "D A ep=%lu n=%lu g=%lu dt_ms=%lu frames=256 blocks=%lu sum_us=%llu max_us=%lu miss=%lu peak=%s clip=%s\n"
 "D B ep=%lu n=%lu g=%lu under=%lu under_total=%lu missing_frames=NA partial=%lu buf_cfg=65536 buf_now=NA\n"
 "D M ep=%lu n=%lu g=%lu heap_free=%lu heap_total=%lu heap_min=%lu heap_largest=NA\n"
 "D T ep=%lu n=%lu g=%lu wall_ms=%lu\n",
 (unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned long)dt,(unsigned long)blocks,(unsigned long long)work,(unsigned long)maxWork,(unsigned long)misses,pk,cl,
 (unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned long)under,(unsigned long)diagUnderTotal,(unsigned long)partial,
 (unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned long)heap,(unsigned long)rp2040.getTotalHeap(),(unsigned long)heapMin,
 (unsigned long)diagEpoch,(unsigned long)diagN,(unsigned long)trackGen,(unsigned long)(trackGen?millis()-wallStart:0));
 txPos=0;txLen=n>0&&n<(int)sizeof(txBuffer)?n:0;clearInterval();
}
// 自然終端した曲のリピート。ループ曲のALLフェードは演奏側で開始する。
static void pollRepeat(){
 if(!trackGen||!done||streamError||!externalSong||fading||repeatMode==2)return;
 char name[56];strcpy(name,activePath+1);
 if(repeatMode==1&&uiTrackCount)strcpy(name,nextRepeatTrack(name));
 requestTrack(name,false,false);
}
void loop(){
 pollUSB();
 if(!receiving)pollControls();
 if(!receiving&&!pendingUsb)pollRepeat();
 if(!audioActive){scheduleDiagnostics();pumpTelemetry();pumpOutput();delay(1);return;}
 static uint32_t buf[BLOCK];
 const bool measure=debugLogs&&playbackEnabled&&!done&&!receiving;
 uint32_t start=measure?micros():0;
 const int32_t volumeTarget=PCMVolume::target(volume.load());
 uint32_t channelPeak[17]={0};
 const uint32_t mute=partMute;
 fm->output_mute=(mute&511u)|((mute&64u)<<3)|((mute&128u)<<3)|((mute&128u)<<4)|((mute&256u)<<4)|((mute&256u)<<5);
 psg->output_mute=(mute>>9)&7u;scc->output_mute=(mute>>12)&31u;
 for(int i=0;i<BLOCK;i++){
  if (playbackEnabled && !waitSamples && !done) commands();int32_t v=0;
  if(playbackEnabled && !done && !receiving){
   int32_t fmSample=0,psgSample=0,sccSample=0;
   // A disabled chip contributes exactly zero. A later write in an older
   // or malformed VGM re-enables it (see commands()).
   if(useFM){
    fmSample=int32_t(OPLL_calc(fm));
    if((i&3)==0)for(int c=0;c<9;c++){
     uint32_t x=0;
     if(!(mute&(1u<<c))){if(!fm->rhythm_mode||c<6)x=absSample(fm->ch_out[c]);else if(c==6)x=absSample(fm->ch_out[9]);else{int k=10+(c-7)*2;x=absSample(fm->ch_out[k]);uint32_t y=absSample(fm->ch_out[k+1]);if(y>x)x=y;}}
     if(x>channelPeak[c])channelPeak[c]=x;
    }
   }
   if(usePSG){
    psgSample=int32_t(PSG_calc(psg));
    if((i&3)==0)for(int c=0;c<3;c++){
     uint32_t x=(mute&(1u<<(9+c)))?0:absSample(psg->ch_out[c]);
     if(x>channelPeak[9+c])channelPeak[9+c]=x;
    }
   }
   if(useSCC){
    sccSample=int32_t(SCC_calc(scc));
    if((i&3)==0)for(int c=0;c<5;c++){
     uint32_t x=(mute&(1u<<(12+c)))?0:absSample(scc->ch_out[c]);
     if(x>channelPeak[12+c])channelPeak[12+c]=x;
    }
   }
   v=(fmSample+psgSample+sccSample)/2;
   if(waitSamples)--waitSamples;++frames;
  }
  // Linear master volume with ~10 ms smoothing; audio mix ratios unchanged.
  v=pcmVolume.apply(v,volumeTarget);
  if(fading){
   v=int32_t(int64_t(v)*fadeLeft/FADE_SAMPLES);
   if(fadeLeft && !--fadeLeft)playbackEnabled=false;
  }
  if(measure){uint32_t a=v<0?-v:v;if(a>peak)peak=a;}
  if(v>32767){v=32767;if(measure)++clipped;}if(v< -32768){v=-32768;if(measure)++clipped;}
  uint32_t u=uint16_t(v);buf[i]=(u<<16)|u;
 }
 if(done){if(fading)fadeLeft=0;playbackEnabled=false;}
 oledRhythm=useFM && fm->rhythm_mode;oledFrames=frames;
 oledUnder=totalUnder;
 oledDone=done;
 // Publish all 17 values atomically as a snapshot (seqlock).
 ++meterSeq; // odd: writing
 __dmb();
 for(int c=0;c<17;c++){
   // Independent visual gains: these do NOT affect the audio mix.
   const uint8_t shift=(c<9) ? 6 : (c<12 ? 7 : 7);
   meterChannels[c]=metersEnabled?meterLevel(channelPeak[c],shift):0;
   if(telemetryEnabled && !(mute&(1u<<c)) && channelPeak[c]>telemetryPeak[c])telemetryPeak[c]=channelPeak[c];
 }
 __dmb();
 ++meterSeq; // even: ready
 if(measure){uint32_t elapsed=micros()-start;work+=elapsed;if(elapsed>maxWork)maxWork=elapsed;++blocks;if(elapsed>5804)++misses;}
 // Bulk API is non-blocking: retry until every byte is queued.
 const uint8_t *data=reinterpret_cast<const uint8_t*>(buf);
 size_t sent=0;
 while(audioActive && sent<sizeof(buf)){
  size_t n=i2s.write(data+sent,sizeof(buf)-sent);
  sent+=n;
  if(sent<sizeof(buf)){if(n&&measure)++partial; yield();}
  if(audioActive && i2s.getUnderflow() && started){if(measure)++under;++totalUnder;}
 }
 if(!started && ++startupBlocks>=16 && audioActive){i2s.getUnderflow();started=true;}
 if(fading && !fadeLeft)finishFade();
 scheduleDiagnostics();pumpTelemetry();pumpOutput();
}

// Arduino-Pico multicore: this runs on Core1, independently of audio loop().
void setup1(){
 Wire1.setSDA(6);
 Wire1.setSCL(7);
 Wire1.begin();
 Wire1.setClock(400000);
 oled.begin();
 oled.setFont(u8g2_font_6x10_tf);
}
// Core1 renders UI only. No filesystem or audio engine access.
void drawBrand(int x,int y,const char *suffix){
 oled.drawStr(x,y,"MSoniX");
 oled.drawStr(x+oled.getStrWidth("MSoniX"),y,suffix);
}
void loop1(){
 uint8_t now[17];uint32_t a,b;
 static uint8_t lastMeter[17]={0};bool meterOK=false;for(int attempt=0;attempt<8;attempt++){a=meterSeq;if(a&1)continue;__dmb();for(int c=0;c<17;c++)now[c]=meterChannels[c];__dmb();b=meterSeq;if(a==b){meterOK=true;break;}}if(meterOK)memcpy(lastMeter,now,17);else memcpy(now,lastMeter,17);
 static uint8_t shown[17]={0},held[17]={0};
 static uint32_t holdUntil[17]={0};
 const uint32_t t=millis();
 // 1画面内でミュート状態を統一する。
 const uint32_t mute=partMute;
 const bool cursorOn=partMode && ((t/125u)%2u==0);
 const uint8_t cursorCh=partCh;
 for(int c=0;c<17;c++){
  if(oledDone || !metersEnabled || (mute&(1u<<c))){shown[c]=held[c]=0;continue;}
  if(now[c]>=shown[c])shown[c]=now[c];else shown[c]=shown[c]>3?shown[c]-3:0;
  if(shown[c]>=held[c]){held[c]=shown[c];holdUntil[c]=t+1000;}
  else if((int32_t)(t-holdUntil[c])>=0)held[c]=held[c]>2?held[c]-2:0;
 }
 static TrackDisplay trackDisplay;
 static char filename[56]="MSoniX",gd3Title[TRACK_DISPLAY_TITLE_SIZE]={};
 static uint32_t titleGeneration=0;
 char candidateName[56],candidateTitle[TRACK_DISPLAY_TITLE_SIZE];
 for(int attempt=0;attempt<8;++attempt){
  a=uiTitleSeq;
  if(a&1)continue;
  if(a==titleGeneration)break;
  __dmb();
  memcpy(candidateName,currentTitle,sizeof(candidateName));
  memcpy(candidateTitle,currentGd3Title,sizeof(candidateTitle));
  __dmb();
  b=uiTitleSeq;
  if(a!=b)continue;
  memcpy(filename,candidateName,sizeof(filename));
  memcpy(gd3Title,candidateTitle,sizeof(gd3Title));
  titleGeneration=b;
  break;
 }
 const uint8_t mode=uiMode;
 const uint8_t volume=uiVolume;
 const bool frameFading=fading;
 static FadeClock fadeClock;
 const bool showPlaybackTime=fadeClock.visible(t,frameFading);
 oled.clearBuffer();oled.setFont(u8g2_font_6x10_tf);
 if(oledLoading){oled.drawStr(0,10,"MSoniX - LOADING");oled.drawStr(0,27,"Opening stream...");}
 else if(oledReceiving){oled.drawStr(0,10,"MSoniX - UPLOADING");oled.drawStr(0,27,"USB TRANSFER...");}
 else if(mode==UI_WAIT){
  drawBrand(0,10,"  READY");
  oled.drawStr(0,27,"CENTER: Select music");
  oled.drawStr(0,41,"CONFIRM: Play track");
  oled.drawStr(0,55,"BACK: Home / Stop");
 }else if(mode==UI_SELECT){
  oled.drawStr(0,10,"SELECT MUSIC");
  uint8_t count=0,selected=0;
  static char names[MAX_TRACKS][56]; // Core1専用。スタック消費を抑える。
  bool listOK=false;for(int attempt=0;attempt<8;attempt++){a=uiListSeq;if(a&1)continue;__dmb();count=uiTrackCount;selected=uiSelected;
      for(uint8_t i=0;i<count;i++){strncpy(names[i],trackNames[i],55);names[i][55]=0;}
      __dmb();b=uiListSeq;if(a==b){listOK=true;break;}}if(!listOK)count=0;
  if(!count)oled.drawStr(0,29,"No VGM files on flash");
  else{
   const int first=(selected>=3)?selected-2:0;
   for(int row=0;row<4 && first+row<count;row++){
    const int i=first+row,y=21+row*10;
    if(i==selected)oled.drawStr(0,y,">");
    char shortName[21];strncpy(shortName,names[i],20);shortName[20]=0;
    oled.drawStr(8,y,shortName);
   }
  }
  char fsLabel[20];snprintf(fsLabel,sizeof(fsLabel),"FLASH %u%%",unsigned(uiFlashPercent));
  oled.drawStr(0,63,fsLabel);
 }else{
  char line[32];
  // 6px advance, nominal 5px ink: 2 / 10 / 10 / 1px gaps.
  oled.drawStr(0,9,"MSoniX");oled.drawStr(37,9,frameFading?"FADE":"PLAY");
  // コメット式進捗。ループ後はイントロを点線で表示。
  uint32_t total=totalSamples,period=loopSamples,p=oledFrames;
  if(total){bool looped=uiInfinite&&period&&period<=total&&p>=total;if(looped)p=total-period+(p-total)%period;if(p>total)p=total;
   unsigned head=uint64_t(p)*128/total,intro=looped?uint64_t(total-period)*128/total:0;
   if(looped){for(unsigned x=56;x<64;x+=2)oled.drawPixel(x,0);oled.drawHLine(64,0,64);if(intro){oled.setDrawColor(0);oled.drawHLine(0,0,intro);oled.setDrawColor(1);}for(unsigned x=0;x<intro;x+=2)oled.drawPixel(x,0);}
   unsigned travel=head-intro,span=128-intro,excess=travel>span/2?travel-span/2:0,fade=excess<8?excess:8,tail=intro+excess-fade;
   if(fade){oled.setDrawColor(0);oled.drawHLine(tail,0,fade);oled.setDrawColor(1);}for(unsigned x=tail;x<tail+fade;x+=2)oled.drawPixel(x,0);if(head>tail+fade)oled.drawHLine(tail+fade,0,head-tail-fade);
  }
  uint32_t elapsed=oledFrames/RATE;if(elapsed>5999)elapsed=5999;
  snprintf(line,sizeof(line),"%02lu:%02lu",(unsigned long)(elapsed/60),(unsigned long)(elapsed%60));
  if(showPlaybackTime)drawPlaybackTime(oled,70,9,line);
  // 7x7 speaker glyph, x=109..115, y=2..8, LSB is left pixel.
  static const uint8_t speaker[7]={0x08,0x2c,0x4f,0x4f,0x4f,0x2c,0x08};
  for(int y=0;y<7;y++)for(int x=0;x<7;x++)if(speaker[y]&(1u<<x))oled.drawPixel(109+x,3+y);
  snprintf(line,sizeof(line),"%02u",unsigned(volume));oled.drawStr(117,9,line);
  const bool preview=isPreviewTrack(filename);
  trackDisplay.draw(oled,t,titleGeneration,preview?PREVIEW_TITLE:filename,
                    preview?"":gd3Title,uiInfinite,repeatMode);
  // 17 bars: 6px wide, 1px normal gap, 3px at group boundaries.
  // x = 3..124. Digits below bars, group names on bottom row.
  constexpr int BASE=48,TOP=24,HEIGHT=BASE-TOP+1,WIDTH=6;
  for(int c=0;c<17;c++){
   const int x=3+c*7+(c>=9?2:0)+(c>=12?2:0);
   const int h=(uint16_t(shown[c])*HEIGHT+15)/31;
   const int ph=(uint16_t(held[c])*HEIGHT+15)/31;
   if(h)oled.drawBox(x,BASE-h+1,WIDTH,h);
   if(ph)oled.drawHLine(x,BASE-ph+1,WIDTH);
   char digit[2]={char('1'+(c<9?c:(c<12?c-9:c-12))),0};
   oled.setFont(u8g2_font_4x6_tf);
   if(oledRhythm && c>=6 && c<9)digit[0]='R';
   // ミュートは番号位置の黒背景上の白い四角で表示。反転なし。
   if(mute&(1u<<c))oled.drawBox(x+1,51,4,4);
   else oled.drawStr(x+1,55,digit);
   // 選択枠は従来の大きさを維持し、4Hzで点滅。
   if(cursorOn && cursorCh==c)oled.drawFrame(x-1,23,WIDTH+2,34);
  }
  if(oledDone){oled.setFont(u8g2_font_6x10_tf);oled.drawStr(28,34,"Push CONFIRM");oled.drawStr(37,45,"to Replay");}
  oled.setFont(u8g2_font_5x7_tf);
  oled.drawHLine(3,61,22);oled.drawStr(27,63,"FM");oled.drawHLine(39,61,23);
  oled.drawStr(71,63,"PSG");
  oled.drawHLine(96,61,5);oled.drawStr(104,63,"SCC");oled.drawHLine(121,61,3);
 }
 oled.sendBuffer();delay(partMode?25:100);
}
