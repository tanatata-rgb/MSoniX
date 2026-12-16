#pragma once
// 07K: 実機確認済み07Iを起点に、全画面一括転送と50ms更新を試す。
// 07N3: GPIO割込み捕捉を維持し、4有効遷移で1ステップに戻す。
// 07N5: 07N3から再出発。ファイル名を512Bの可変長領域に格納する。
// 1024Bフルバッファ、50ms更新、割込み検出は変更しない。
static constexpr int UI_SDA=21, UI_SCL=22, UI_ENC_A=32, UI_ENC_B=33;
static constexpr int UI_ENC_SW=25, UI_BACK=26, UI_CONFIRM=27;
static constexpr uint8_t UI_ADDR=0x3c, UI_ROWS=4;
static constexpr uint32_t UI_FRAME_MS=50; // 開始間隔の目標。完了間隔は実測する。
static U8G2_SH1106_128X64_NONAME_F_HW_I2C panel(U8G2_R0,U8X8_PIN_NONE);
enum PanelMode : uint8_t { PANEL_WAIT, PANEL_SELECT, PANEL_PLAY, PANEL_LOADING, PANEL_UPLOAD };
static PanelMode panelMode=PANEL_WAIT;
static char panelNames[UI_ROWS][56];
// NUL終端の名前を隙間なく格納。件数固定配列やオフセット表は持たない。
// 容量超過時に不完全な一覧を表示しない。loopのみが所有する。
static constexpr uint16_t PANEL_CACHE_BYTES=512;
static char panelCache[PANEL_CACHE_BYTES];
static uint16_t panelCacheUsed=0;
static uint8_t panelCacheCount=0;
enum PanelCacheState : uint8_t { PANEL_CACHE_DIRTY, PANEL_CACHE_READY, PANEL_CACHE_OVERFLOW };
static PanelCacheState panelCacheState=PANEL_CACHE_DIRTY;
static bool panelListBlocked=false;
static char panelLastSelection[56]={};
static uint8_t panelCount=0,panelSelected=0,panelFlash=0;
static bool panelNeedsFrame=true,panelInfinite=false,panelWasPlaying=false;
static uint32_t panelLastFrame=0;
// 診断: 最後の通常フレーム、開始間隔、転送関数の経過時間、完了からの経過時間。
static uint32_t panelFrames=0,panelDrawUs=0,panelFrameMs=0,panelSendUs=0,panelSendMaxUs=0;
static uint32_t panelPeriodMs=0,panelCompletedAt=0;
// 減衰の端数を全チャンネル共通で持ち、実際の更新間隔に追従。
static uint8_t panelFallRem=0,panelHoldRem=0;
static uint8_t panelShown[17]={},panelHeld[17]={};
static uint32_t panelHoldUntil[17]={};
static char panelTime[8]={};
static FadeClock panelFadeClock;
static bool panelFrameFading=false, panelShowPlaybackTime=true;
static TrackDisplay panelTrackDisplay;
static RepeatClick panelRepeatClick;
static bool panelFrameInfinite=false,panelFrameDone=false;
// 本体操作のフェードはloop側の状態機械。USBコマンドで上書き可能。
enum PanelFadeAction : uint8_t { PANEL_FADE_NONE, PANEL_FADE_STOP, PANEL_FADE_SELECT };
static PanelFadeAction panelFadeAction=PANEL_FADE_NONE;
static char panelFadeName[56]={};
static uint32_t panelFadeStart=0;
// OLEDの同期I2C転送中にもA/B相を捕捉する。専用タスクやキューは作らない。
// GPIO32/33は同一入力レジスタから一度に読む（初代ESP32専用）。
static_assert(UI_ENC_A==32 && UI_ENC_B==33,"encoder GPIO register mapping");
static portMUX_TYPE panelEncoderMux=portMUX_INITIALIZER_UNLOCKED;
static volatile uint8_t panelPrevAB=0;
static volatile int32_t panelEncoderPending=0;
static constexpr int32_t PANEL_ENCODER_LIMIT=256; // 生の遷移数の上限
static constexpr int PANEL_ENCODER_TRANSITIONS=4; // 4有効遷移で1操作ステップ
// ISRから参照するテーブルはフラッシュではなくDRAMに配置する。
static DRAM_ATTR const int8_t panelEncoderDelta[16]={0,-1,1,0,1,0,0,-1,-1,0,0,1,0,1,-1,0};
static inline uint8_t IRAM_ATTR panelReadAB(){
 const uint32_t pins=REG_READ(GPIO_IN1_REG);
 return uint8_t(((pins&1u)<<1)|((pins>>1)&1u));
}
static void IRAM_ATTR panelEncoderISR(){
 portENTER_CRITICAL_ISR(&panelEncoderMux);
 const uint8_t ab=panelReadAB();
 const int8_t step=panelEncoderDelta[(panelPrevAB<<2)|ab];panelPrevAB=ab;
 // 生の有効遷移を積算。往復バウンスは符号付き積算で相殺。
 const int32_t next=panelEncoderPending+step;
 if(next>=-PANEL_ENCODER_LIMIT && next<=PANEL_ENCODER_LIMIT)panelEncoderPending=next;
 portEXIT_CRITICAL_ISR(&panelEncoderMux);
}
static int panelEncoderTake(int limit){
 portENTER_CRITICAL(&panelEncoderMux);
 // 4遷移未満の端数は次のloopへ持ち越す。逆回転も同じ規則。
 int n=panelEncoderPending/PANEL_ENCODER_TRANSITIONS;
 if(n>limit)n=limit;else if(n< -limit)n= -limit;
 panelEncoderPending-=n*PANEL_ENCODER_TRANSITIONS;
 portEXIT_CRITICAL(&panelEncoderMux);
 return n;
}
static void panelEncoderClear(){
 portENTER_CRITICAL(&panelEncoderMux);panelEncoderPending=0;portEXIT_CRITICAL(&panelEncoderMux);
}
static bool panelRaw[3]={true,true,true},panelStable[3]={true,true,true};
static uint32_t panelButtonTime[3]={};
static constexpr int panelButtons[3]={UI_ENC_SW,UI_BACK,UI_CONFIRM};

static bool panelPart=false, panelPushPending=false;
static uint8_t panelPartCh=0, panelSolo=0;
static uint32_t panelPushAt=0, panelSavedMute=0;
static void panelOpenList();
static void panelMove(int dir);
static void panelDirty(){panelNeedsFrame=true;}
static void panelCancelFade(){
 panelFadeAction=PANEL_FADE_NONE; // PCM側はrenderTaskが切替完了時に解除する。
}
static void panelStartFade(PanelFadeAction action,const char *name=nullptr){
 if(name){strncpy(panelFadeName,name,sizeof(panelFadeName)-1);panelFadeName[sizeof(panelFadeName)-1]=0;}
 panelEncoderClear();panelFadeAction=action;panelFadeStart=millis();
 fadeRemaining.store(int32_t(RATE));panelMode=PANEL_PLAY;panelDirty();
}
static void panelFinishFade(){
 // stopTrack/requestTrackが保留状態を解除する。名前は先にローカルへコピーする。
 const PanelFadeAction action=panelFadeAction;
 if(action==PANEL_FADE_SELECT){
  String path=String("/")+panelFadeName;
  // FSアクセスはフェード完了後。消失していた場合も無音のまま停止。
  if(LittleFS.exists(path))selectTrack(path);else {stopTrack();panelOpenList();}
 }else if(action==PANEL_FADE_STOP)stopTrack();
}
// USB requests keep their tag until the panel's shared stop fade completes.
static bool usbFadePending=false;
static char usbFadeTag[7]={}, usbFadeName[56]={};
static void queueUsbFade(const char *name){
 usbFadePending=true;
 memcpy(usbFadeTag,reply.tag(),sizeof(usbFadeTag));
 strcpy(usbFadeName,name);
 if(panelFadeAction==PANEL_FADE_NONE)panelStartFade(PANEL_FADE_STOP);
 else panelFadeAction=PANEL_FADE_STOP;
}
static bool usbFadeBusy(){return usbFadePending;}
static bool panelFadeComplete(){
 return fadeRemaining.load()==0 || !playing.load() || !audioOutput.connected() ||
        millis()-panelFadeStart>=1600u;
}
static void finishUsbFade(){
 if(!usbFadePending)return;
 if(panelFadeAction!=PANEL_FADE_NONE){
  if(!panelFadeComplete())return;
  panelFinishFade();
 }
 usbFadePending=false;
 if(usbFadeTag[0])reply.set(usbFadeTag);
 if(usbFadeName[0]){
  const bool ok=bluetooth.connected() && selectTrack(String("/")+usbFadeName);
  reply.println(ok?"OK SELECT PLAY":bluetooth.connected()?"ERR SELECT FORMAT":"ERR SELECT AUDIO_NOT_READY");
 }else reply.println("OK M");
 reply.clear();
}
static void panelTurn(int dir){
 if(panelMode==PANEL_PLAY){
  if(panelPart){panelPartCh=uint8_t((int(panelPartCh)+dir%17+17)%17);panelDirty();return;}
  int value=int(masterVolume.load())+dir;
  masterVolume.store(uint32_t(constrain(value,0,99)));panelDirty();
 }else panelMove(dir);
}
static void panelResetMeters(){
 portENTER_CRITICAL(&mux);memset(panelPeaks,0,sizeof(panelPeaks));portEXIT_CRITICAL(&mux);
 memset(panelShown,0,sizeof(panelShown));memset(panelHeld,0,sizeof(panelHeld));
 memset(panelHoldUntil,0,sizeof(panelHoldUntil));panelFallRem=panelHoldRem=0;
}
static void panelTrackResult(int op,bool ok){
 panelSolo=0;panelSavedMute=0;
 if(!panelEnabled.load())return;
 panelPart=false;panelPushPending=false;panelRepeatClick.cancel();
 panelEncoderClear();panelMode=(op==1 && ok)?PANEL_PLAY:PANEL_WAIT;
 // requestDone取得後、loopPosition/activePathの更新は完了している。
 panelInfinite=op==1 && ok && loopPosition!=0;
 if(op==1 && ok){const char *n=activePath.c_str();if(*n=='/')++n;strncpy(panelLastSelection,n,55);panelLastSelection[55]=0;}
 panelWasPlaying=playing.load();panelResetMeters();panelDirty();
}
static void panelInvalidateList(){
 panelCacheState=PANEL_CACHE_DIRTY;panelCacheUsed=0;panelCacheCount=0;
 if(panelEnabled.load() && panelMode==PANEL_SELECT){
  panelEncoderClear();panelMode=(playing.load()||finished.load())?PANEL_PLAY:PANEL_WAIT;panelDirty();
 }
}
static int panelCompare(const char *a,const char *b){int c=strcasecmp(a,b);return c?c:strcmp(a,b);}
// 停止中のみ容量を取得。再生中は直近の値を表示する。
static void panelRefreshFlash(){
 if(playing.load())return;
 size_t total=fsOK?LittleFS.totalBytes():0;
 panelFlash=total?(uint8_t)((uint64_t(LittleFS.usedBytes())*100+total/2)/total):0;
 if(panelFlash>100)panelFlash=100;
}
// 停止中に一度だけ走査。順序は保存せず、表示時に従来の4曲抽出を行う。
static void panelRefreshList(){
 if(!panelEnabled.load() || !fsOK || playing.load() || panelCacheState!=PANEL_CACHE_DIRTY)return;
 panelCacheUsed=0;panelCacheCount=0;
 File root=LittleFS.open("/");if(!root || !root.isDirectory())return;
 bool overflow=false;
 for(File f=root.openNextFile();f;f=root.openNextFile()){
  const char *n=f.name();if(n && *n=='/')++n;
  if(n && !f.isDirectory() && safeName(n) && strcasecmp(n,"temp.vgm")){
   const size_t len=strlen(n)+1;
   if(len>sizeof(panelCache)-panelCacheUsed){overflow=true;f.close();break;}
   memcpy(panelCache+panelCacheUsed,n,len);panelCacheUsed+=len;++panelCacheCount;
  }
  f.close();
 }
 root.close();panelRefreshFlash();
 panelCacheState=overflow?PANEL_CACHE_OVERFLOW:PANEL_CACHE_READY;
}
// 07N3の比較順・アンカー方式をそのまま利用。名前の供給元だけを切り替える。
static void panelConsider(const char *n,const char *anchor,bool backwards,bool inclusive){
 int cmp=anchor?panelCompare(n,anchor):0;
 if(!anchor || (backwards?cmp<0:cmp>0) || (inclusive && cmp==0)){
  uint8_t at=0;
  while(at<panelCount && (backwards?panelCompare(panelNames[at],n)>0:panelCompare(panelNames[at],n)<0))++at;
  if(at<UI_ROWS){
   if(panelCount<UI_ROWS)++panelCount;
   for(int j=panelCount-1;j>at;--j)memcpy(panelNames[j],panelNames[j-1],56);
   strncpy(panelNames[at],n,55);panelNames[at][55]=0;
  }
 }
}
static void panelScan(const char *anchor,bool backwards,bool inclusive=false){
 panelCount=0;panelSelected=0;
 if(panelCacheState==PANEL_CACHE_READY){
  // 全曲をRAMから参照。ページ移動・折り返しでのFSアクセスはゼロ。
  for(uint16_t off=0;off<panelCacheUsed;){
   const char *n=panelCache+off;
   panelConsider(n,anchor,backwards,inclusive);off+=strlen(n)+1;
  }
 }else{
  // 不完全なキャッシュでは停止中にだけ従来の走査を許可する。
  if(!fsOK || playing.load())return;
  File root=LittleFS.open("/");if(!root)return;
  for(File f=root.openNextFile();f;f=root.openNextFile()){
   const char *n=f.name();if(n && *n=='/')++n;
   if(n && !f.isDirectory() && safeName(n) && strcasecmp(n,"temp.vgm"))panelConsider(n,anchor,backwards,inclusive);
   f.close();
  }
  root.close();
 }
 if(backwards){
  for(int i=0;i<panelCount/2;i++){char t[56];memcpy(t,panelNames[i],56);memcpy(panelNames[i],panelNames[panelCount-1-i],56);memcpy(panelNames[panelCount-1-i],t,56);}
  if(panelCount)panelSelected=panelCount-1;
 }
}
// RP2350と同様、選択曲の前に最大2曲を表示する。RAMキャッシュを再利用。
static void panelRestoreSelection(const char *name){
 char target[56];strncpy(target,name,55);target[55]=0;
 panelScan(target,false,true);
 if(!panelCount || panelCompare(panelNames[0],target)!=0){panelScan(nullptr,false);return;}
 panelScan(target,true);
 char first[56];
 if(panelCount){uint8_t i=panelCount>1?panelCount-2:0;memcpy(first,panelNames[i],56);}
 else memcpy(first,target,56);
 panelScan(first,false,true);
 for(uint8_t i=0;i<panelCount;i++)if(!panelCompare(panelNames[i],target)){panelSelected=i;break;}
}
static void panelOpenList(){
 panelRefreshList();
 panelListBlocked=playing.load() && panelCacheState!=PANEL_CACHE_READY;
 panelCount=0;panelSelected=0;
 if(!panelListBlocked){if(panelLastSelection[0])panelRestoreSelection(panelLastSelection);else panelScan(nullptr,false);}
 if(!playing.load())panelRefreshFlash();
 panelEncoderClear();panelMode=PANEL_SELECT;panelDirty();
}
static void panelMove(int dir){
 if(panelMode!=PANEL_SELECT || !panelCount)return;
 char anchor[56];memcpy(anchor,panelNames[panelSelected],56);
 panelScan(anchor,dir<0);
 if(!panelCount)panelScan(nullptr,dir<0);
 if(panelCount){char target[56];memcpy(target,panelNames[panelSelected],56);panelRestoreSelection(target);}
 if(panelCount)memcpy(panelLastSelection,panelNames[panelSelected],56);
 panelDirty();
}
// 最上段1pxの彗星バー。先端は再生位置、後端は徐々に消灯。
static void panelDrawProgress(){
 const uint32_t total=panelTotalSamples,period=panelLoopSamples;
 if(!total)return;
 uint32_t pos=played.load();
 const bool looped=period && period<=total && pos>=total;
 if(looped)pos=total-period+(pos-total)%period;
 if(pos>total)pos=total;
 const unsigned head=unsigned(uint64_t(pos)*128u/total);
 const unsigned intro=looped?unsigned(uint64_t(total-period)*128u/total):0u;
 // 前周の曲末の彗星を固定表示し、次周の白線を重ねる。
 // 初回の曲末と同じ形を再計算するので履歴バッファは不要。
 if(looped){
  const unsigned oldExcess=128u-128u/2u;
  const unsigned oldFade=8u;
  for(unsigned x=oldExcess-oldFade;x<oldExcess;x+=2)panel.drawPixel(x,0);
  panel.drawHLine(oldExcess,0,128u-oldExcess);
  // イントロは点線で区別する（前周の白線より優先）。
  if(intro){panel.setDrawColor(0);panel.drawHLine(0,0,intro);panel.setDrawColor(1);}
  for(unsigned x=0;x<intro;x+=2)panel.drawPixel(x,0);
 }
 const unsigned span=128u-intro, travel=head-intro;
 const unsigned excess=travel>span/2?travel-span/2:0u;
 const unsigned fade=excess<8u?excess:8u;
 const unsigned tail=intro+excess-fade;
 // 現周の尾が消えた部分は前周の線を残す。減衰区間は点線を優先。
 if(fade){panel.setDrawColor(0);panel.drawHLine(tail,0,fade);panel.setDrawColor(1);}
 for(unsigned x=tail;x<tail+fade;x+=2)panel.drawPixel(x,0);
 const unsigned solid=tail+fade;
 if(head>solid)panel.drawHLine(solid,0,head-solid);
 // 追いかける先端の直前方を4px消灯し、白線同士の融合を防ぐ。
 if(looped && head<128u){
  const unsigned gap=128u-head<4u?128u-head:4u;
  panel.setDrawColor(0);panel.drawHLine(head,0,gap);panel.setDrawColor(1);
 }
}
static void panelDraw(){
 panel.setFont(u8g2_font_6x10_tf);
 if(panelMode==PANEL_LOADING){panel.drawStr(0,10,"MSoniX - LOADING");panel.drawStr(0,27,"Opening stream...");}
 else if(panelMode==PANEL_UPLOAD){panel.drawStr(0,10,"MSoniX - UPLOADING");panel.drawStr(0,27,"USB TRANSFER...");}
 else if(panelMode==PANEL_WAIT){
  panel.drawStr(0,10,"MSoniX  READY");panel.drawStr(0,27,"CENTER: Select music");
  panel.drawStr(0,41,"CONFIRM: Play track");panel.drawStr(0,55,"BACK: Home / Stop");
 }else if(panelMode==PANEL_SELECT){
  panel.drawStr(0,10,"SELECT MUSIC");
  if(panelListBlocked){panel.drawStr(0,29,"Stop to browse files");panel.drawStr(0,41,"BACK: Stop");}
  else if(!panelCount)panel.drawStr(0,29,"No VGM files on flash");
  for(uint8_t i=0;i<panelCount;i++){
   int y=21+i*10;if(i==panelSelected)panel.drawStr(0,y,">");
   char n[21];strncpy(n,panelNames[i],20);n[20]=0;panel.drawStr(8,y,n);
  }
  char label[20];snprintf(label,sizeof(label),"FLASH %u%%",unsigned(panelFlash));panel.drawStr(0,63,label);
 }else{
  panelDrawProgress();
  const uint32_t mute=partMute.load();
  // 上端1pxとその下1pxを空けるため、上段文字だけ1px下げる。
  panel.drawStr(0,10,"MSoniX");panel.drawStr(37,10,panelFrameFading?"FADE":"PLAY");
  if(panelShowPlaybackTime)drawPlaybackTime(panel,70,10,panelTime);
  // RP2350版と同じスピーカー記号と2桁音量表示。
  static const uint8_t speaker[7]={0x08,0x2c,0x4f,0x4f,0x4f,0x2c,0x08};
  for(int y=0;y<7;y++)for(int x=0;x<7;x++)if(speaker[y]&(1u<<x))panel.drawPixel(109+x,3+y);
  char vol[3];snprintf(vol,sizeof(vol),"%02u",unsigned(masterVolume.load()));panel.drawStr(117,10,vol);
  const char *filename=activePath.c_str();if(*filename=='/')++filename;
  const bool preview=isPreviewTrack(filename);
  panelTrackDisplay.draw(panel,millis(),trackGen,preview?PREVIEW_TITLE:filename,
                        preview?"":panelTrackGd3Title,panelFrameInfinite,repeatMode.load());
  constexpr int BASE=48,TOP=24,HEIGHT=BASE-TOP+1,WIDTH=6;
  // RP2350 Rev.7.4と共通のパートUI。反転せず、大きな選択枠を4Hzで点滅。
  const bool rhythm=playing.load() && rhythmNow.load();
  const bool cursorOn=panelPart && ((millis()/125u)%2u==0);
  panel.setFont(u8g2_font_4x6_tf);
  for(int c=0;c<17;c++){
   int x=3+c*7+(c>=9?2:0)+(c>=12?2:0);
   int h=(uint16_t(panelShown[c])*HEIGHT+15)/31,ph=(uint16_t(panelHeld[c])*HEIGHT+15)/31;
   if(h && !(mute&(1u<<c)))panel.drawBox(x,BASE-h+1,WIDTH,h);
   if(ph && !(mute&(1u<<c)))panel.drawHLine(x,BASE-ph+1,WIDTH);
   char digit[2]={char('1'+(c<9?c:(c<12?c-9:c-12))),0};
   if(rhythm && c>=6 && c<9)digit[0]='R';
   // SOLOを含む実効ミュートは番号位置の白い四角とメーター消灯で表現。
   if(mute&(1u<<c))panel.drawBox(x+1,51,4,4);else panel.drawStr(x+1,55,digit);
   // バー上端から番号の下まで囲む。ミュート中のCHも選択できる。
   if(cursorOn && c==panelPartCh)panel.drawFrame(x-1,TOP-1,WIDTH+2,34);
  }
  if(panelFrameDone){panel.setFont(u8g2_font_6x10_tf);panel.drawStr(28,34,"Push CONFIRM");panel.drawStr(37,45,"to Replay");}
  panel.setFont(u8g2_font_5x7_tf);
  panel.drawHLine(3,61,22);panel.drawStr(27,63,"FM");panel.drawHLine(39,61,23);
  panel.drawStr(71,63,"PSG");panel.drawHLine(96,61,5);panel.drawStr(104,63,"SCC");panel.drawHLine(121,61,3);
 }
}
// LOADING/UPLOADINGは同期で1画面だけ描画。受信開始通知READYより前に完了させる。
static void panelBusy(bool uploading){
 if(!panelEnabled.load())return;
 panelEncoderClear();panelMode=uploading?PANEL_UPLOAD:PANEL_LOADING;
 panel.clearBuffer();panelDraw();panel.sendBuffer();
}
static void panelBegin(){
 pinMode(UI_ENC_A,INPUT_PULLUP);pinMode(UI_ENC_B,INPUT_PULLUP);
 for(int i=0;i<3;i++){pinMode(panelButtons[i],INPUT_PULLUP);panelRaw[i]=panelStable[i]=digitalRead(panelButtons[i]);panelButtonTime[i]=millis();}
 // OLEDがない場合はWireの動的領域を返し、従来のManager専用動作へ。
 if(!Wire.begin(UI_SDA,UI_SCL,400000)){reply.println("OLED I2C INIT FAIL");return;}
 Wire.setTimeOut(10);Wire.beginTransmission(UI_ADDR);
 if(Wire.endTransmission()!=0){Wire.end();reply.println("OLED NOT FOUND");return;}
 panel.setI2CAddress(UI_ADDR<<1);panel.setBusClock(400000);panel.begin();
 // OLEDが利用できる場合だけ割込み登録。GPIO割込みサービスの初期化はloop側。
 panelPrevAB=panelReadAB();
 attachInterrupt(UI_ENC_A,panelEncoderISR,CHANGE);
 attachInterrupt(UI_ENC_B,panelEncoderISR,CHANGE);
 panelEncoderClear();
 panelEnabled.store(true);panelMode=PANEL_WAIT;panelDirty();
 panelRefreshList(); // BT開始前に準備。再生中には走査しない。
 reply.println("OLED SH1106 READY SDA=21 SCL=22");
}
static bool panelBtBackPending=false;
static uint32_t panelBtBackAt=0;
static bool panelBackHeld=false, panelBackWasPart=false, panelBackStopped=false;
static bool panelOpenBtAfterFade=false;
static uint32_t panelBackAt=0;

static void panelStopFromBack(){
 cancelDebugOutput();
 if(playing.load() && audioOutput.connected())panelStartFade(PANEL_FADE_STOP);
 else stopTrack();
 telemetryCommandEnd=millis();
}

static void panelNormalBack(){
 const uint32_t now=millis();
 const bool high=digitalRead(UI_BACK);
 if(high!=panelRaw[1]){panelRaw[1]=high;panelButtonTime[1]=now;}
 if(high!=panelStable[1] && now-panelButtonTime[1]>=35){
  panelStable[1]=high;
  if(!high && panelFadeAction==PANEL_FADE_NONE && !switching.load() &&
     (panelMode==PANEL_WAIT || panelMode==PANEL_SELECT || panelMode==PANEL_PLAY)){
   panelBackHeld=true;
   panelBackAt=now;
   panelBackWasPart=panelPart && playing.load();
   panelBackStopped=playing.load() && !panelBackWasPart;
   panelRepeatClick.cancel();
   if(panelBackStopped)panelStopFromBack();
  }else if(high && panelBackHeld){
   panelBackHeld=false;
   if(panelBackWasPart && panelPart && playing.load()){
    if(panelSolo==panelPartCh+1){partMute.store(panelSavedMute);panelSolo=0;}
    else {if(!panelSolo)panelSavedMute=partMute.load();panelSolo=panelPartCh+1;partMute.store(0x1ffffu^(1u<<panelPartCh));}
    panelDirty();
   }else if(!panelBackStopped && !panelBackWasPart)panelStopFromBack();
  }
 }
 if(panelBackHeld && !high && now-panelBackAt>=2000u && !switching.load()){
  panelBackHeld=false;
  panelOpenBtAfterFade=true;
  if(playing.load() && panelFadeAction==PANEL_FADE_NONE)panelStopFromBack();
 }
 if(panelOpenBtAfterFade && !playing.load() && !switching.load() && panelFadeAction==PANEL_FADE_NONE){
  panelOpenBtAfterFade=false;
  bluetooth.enter();panelEncoderClear();
 }
}

static void panelBtControls(){
 const uint32_t now=millis();
 bluetooth.rotate(panelEncoderTake(4));
 for(int i=0;i<3;++i){
  const bool high=digitalRead(panelButtons[i]);
  if(high!=panelRaw[i]){panelRaw[i]=high;panelButtonTime[i]=now;}
  if(high==panelStable[i] || now-panelButtonTime[i]<35)continue;
  panelStable[i]=high;
  if(i==1){
   if(!high){panelBtBackPending=true;panelBtBackAt=now;}
   else if(panelBtBackPending){panelBtBackPending=false;bluetooth.back(false);}
  }else if(i==2 && !high && !panelBtBackPending && panelStable[1]){
   bluetooth.confirm(audioOutput.source());
  }
 }
 if(panelBtBackPending && !panelStable[1] && !digitalRead(UI_BACK) && now-panelBtBackAt>=2000){
  panelBtBackPending=false;bluetooth.back(true);
 }
 if(!bluetooth.open())panelOpenList();
}

static void panelControls(){
 if(!panelEnabled.load() || receiving || Serial.available() || inputLine.len)return;
 if(bluetooth.open()){
  panelBackHeld=false;panelOpenBtAfterFade=false;
  panelBtControls();return;
 }
 panelBtBackPending=false;
 panelNormalBack();
 if(bluetooth.open())return;
 // 音量は積算値を一括反映。選曲は従来通り1巡4ステップまで。
 // 未処理分は次回へ繰越す。ISR内では音量操作やI2C/FSアクセスをしない。
 if(panelMode==PANEL_PLAY){
  const int steps=panelEncoderTake(PANEL_ENCODER_LIMIT);if(steps)panelTurn(steps);
 }else if(panelMode==PANEL_SELECT){
  int steps=panelEncoderTake(4);
  while(steps>0){panelTurn(1);--steps;}
  while(steps<0){panelTurn(-1);++steps;}
 }else panelEncoderClear();
 if(panelFadeAction!=PANEL_FADE_NONE){
  // BT切断や自然終了でも永久待ちしない。USB処理・OLED描画は継続。
  if(!usbFadeBusy() && panelFadeComplete())panelFinishFade();
  return;
 }
 const uint32_t now=millis();
 if(panelMode!=PANEL_PLAY || !playing.load() || panelPart)panelRepeatClick.cancel();
 if(panelPart && !playing.load()){panelPart=false;panelDirty();}
 // PUSH長押しは再生中のみ。短押しは離した時に確定する。
 if(panelPushPending && !panelStable[0] && !digitalRead(UI_ENC_SW) && now-panelPushAt>=650u){
  panelPushPending=false;panelRepeatClick.cancel();panelPart=!panelPart;panelEncoderClear();panelDirty();
 }
 for(int i=0;i<3;i++){
  if(i==1)continue; // BACK is tracked through the stop fade above.
  bool high=digitalRead(panelButtons[i]);
  if(high!=panelRaw[i]){panelRaw[i]=high;panelButtonTime[i]=now;}
  if(high==panelStable[i] || now-panelButtonTime[i]<35)continue;
  panelStable[i]=high;
  if(panelBackHeld && !high)continue;
  if(i==0 && high && panelPushPending){
   panelPushPending=false;
   if(panelPart){if(panelSolo){partMute.store(panelSavedMute);panelSolo=0;}partMute.store(partMute.load()^(1u<<panelPartCh));panelDirty();}
   else if(panelRepeatClick.expired(now)){panelRepeatClick.cancel();panelOpenList();}
   else if(panelRepeatClick.click(now)){repeatMode=(repeatMode.load()+1)%3;panelDirty();}
   continue;
  }
  if(high)continue;
  if(i==0 && panelMode==PANEL_PLAY && playing.load()){panelPushPending=true;panelPushAt=now;continue;}
  if(i!=0)panelRepeatClick.cancel();
  if(panelPart && i!=0){
   // 音源内に有効CHがあれば全ミュート、全ミュートなら解除。
    if(panelSolo){partMute.store(panelSavedMute);panelSolo=0;}
    const uint32_t group=panelPartCh<9?511u:panelPartCh<12?(7u<<9):(31u<<12);
    const uint32_t m=partMute.load();partMute.store((m&group)==group?m&~group:m|group);
   panelDirty();continue;
  }
  // USBの途中行を混在させない。ボタン操作に偽のOK応答は送らない。
  cancelDebugOutput();
  if(i==0){
   if(panelMode==PANEL_SELECT){panelEncoderClear();panelMode=(playing.load()||finished.load())?PANEL_PLAY:PANEL_WAIT;panelDirty();}
   else panelOpenList();
  }else if(panelMode==PANEL_SELECT && panelCount){
   const char *name=panelNames[panelSelected];
   // 同じ曲の再演奏は従来通り。別曲への切替だけフェードする。
   if(playing.load() && audioOutput.connected() && strcmp(activePath.c_str()+1,name))panelStartFade(PANEL_FADE_SELECT,name);
   else {String p=String("/")+name;if(LittleFS.exists(p))selectTrack(p);else panelOpenList();}
  }else if(panelMode==PANEL_PLAY || panelMode==PANEL_WAIT){
   if(activePath.length() && LittleFS.exists(activePath))selectTrack(activePath);else panelOpenList();
  }
  telemetryCommandEnd=millis();
  break;
 }
 if(!panelPushPending && panelRepeatClick.expired(now)){
  panelRepeatClick.cancel();panelOpenList();
 }
}
static void panelPoll(){
 if(bluetooth.open()){
  static uint32_t last=0;
  const uint32_t now=millis();
  if(panelEnabled.load() && now-last>=100){
   last=now;panel.clearBuffer();bluetooth.draw(panel);panel.sendBuffer();
  }
  return;
 }
 if(!panelEnabled.load() || receiving || Serial.available() || inputLine.len)return;
 // 転送完了/中断後はWAITへ。演奏終了時はPLAY画面を維持し再演奏を案内。
 if(panelMode==PANEL_UPLOAD){panelEncoderClear();panelMode=PANEL_WAIT;panelDirty();}
 bool running=playing.load();
 if(running!=panelWasPlaying){panelWasPlaying=running;panelDirty();}
 uint32_t now=millis();
 const bool fading=panelFadeAction!=PANEL_FADE_NONE || repeatFading.load();
 if(fading!=panelFrameFading){panelFrameFading=fading;panelDirty();}
 panelShowPlaybackTime=panelFadeClock.visible(now,fading);
 // 静止画面は変化時だけ更新。動的画面は50msの開始間隔を目標にする。
 if(!panelNeedsFrame && (panelMode!=PANEL_PLAY || (!running && !fading)))return;
 if(!panelNeedsFrame && now-panelLastFrame<UI_FRAME_MS)return;
 const bool forced=panelNeedsFrame;
 panelNeedsFrame=false;
 panelPeriodMs=panelFrames?now-panelLastFrame:0;
 panelLastFrame=now;
 // 100msあたり3段/2段という07Iの減衰速度を実時間に合わせる。
 // 曲切替や画面遷移では古い静止時間を減衰に加えない。
 uint32_t elapsed=panelFrames && !forced?panelPeriodMs:0;
 if(elapsed>1100)elapsed=1100; // 長時間停止後も積算を有界にする。
 uint32_t fallUnits=elapsed*3u+panelFallRem,holdUnits=elapsed*2u+panelHoldRem;
 const uint8_t fall=fallUnits/100u,holdFall=holdUnits/100u;
 panelFallRem=fallUnits%100u;panelHoldRem=holdUnits%100u;
 uint8_t peaks[17];portENTER_CRITICAL(&mux);memcpy(peaks,panelPeaks,sizeof(peaks));memset(panelPeaks,0,sizeof(panelPeaks));portEXIT_CRITICAL(&mux);
 // ミュート中のピーク保持も解除し、解除時に古いバーが残らないようにする。
 const uint32_t mute=partMute.load();
 for(int c=0;c<17;c++){
  if(!running || !meters.load() || (mute&(1u<<c))){panelShown[c]=panelHeld[c]=0;continue;}
  if(peaks[c]>=panelShown[c])panelShown[c]=peaks[c];else panelShown[c]=panelShown[c]>fall?panelShown[c]-fall:0;
  if(panelShown[c]>=panelHeld[c]){panelHeld[c]=panelShown[c];panelHoldUntil[c]=now+1000;}
  else if((int32_t)(now-panelHoldUntil[c])>=0)panelHeld[c]=panelHeld[c]>holdFall?panelHeld[c]-holdFall:0;
 }
 uint32_t sec=played.load()/RATE;if(sec>5999)sec=5999;
 snprintf(panelTime,sizeof(panelTime),"%02u:%02u",unsigned(sec/60),unsigned(sec%60));
 panelFrameInfinite=running && panelInfinite;panelFrameDone=!running;
 const uint32_t t=micros();
 panel.clearBuffer();panelDraw();panelDrawUs=micros()-t;
 // RP2350版と同じ一括送信API。内部のI2C分割やタスク割込みは従来通り。
 // 再生タスクの優先度は変えない。muxを保持したままI2Cを呼ばない。
 const uint32_t sendStart=micros();
 panel.sendBuffer();
 panelSendUs=micros()-sendStart;
 if(panelSendUs>panelSendMaxUs)panelSendMaxUs=panelSendUs;
 panelCompletedAt=millis();panelFrameMs=panelCompletedAt-panelLastFrame;++panelFrames;
}

// 手動診断のみ。send_usにはI2C関数内で他タスクに中断された時間も含む。
static void panelInfo(){
 reply.printf("OLEDINFO enabled=%u frames=%lu draw_us=%lu frame_ms=%lu send_us=%lu send_max_us=%lu period_ms=%lu age_ms=%lu list_cache=%u list_count=%u list_bytes=%u/%u\nOK OLEDINFO\n",
  unsigned(panelEnabled.load()),(unsigned long)panelFrames,(unsigned long)panelDrawUs,
  (unsigned long)panelFrameMs,(unsigned long)panelSendUs,(unsigned long)panelSendMaxUs,
  (unsigned long)panelPeriodMs,(unsigned long)(panelFrames?millis()-panelCompletedAt:0),
  unsigned(panelCacheState),unsigned(panelCacheCount),unsigned(panelCacheUsed),unsigned(PANEL_CACHE_BYTES));
}

// 通信操作も本体UIと同じ状態を使用する。loop上でのみ実行。
static void getPartState(unsigned &base,unsigned &effective,unsigned &solo){
 effective=playing.load()?partMute.load():0;solo=playing.load()?panelSolo:0;base=solo?panelSavedMute:effective;
}
static bool mngCommand(const char *cmd){
 if(strncmp(cmd,"M ",2))return false;
 const char* c=cmd+2;unsigned v=0;
 if(!strcmp(c,"P")){if(!activePath.length()){reply.println("ERR M NO_TRACK");return true;}bool ok=selectTrack(activePath);reply.println(ok?"OK M":bluetooth.connected()?"ERR M FORMAT":"ERR M AUDIO_NOT_READY");return true;}
 if(!strcmp(c,"X")){
  if(playing.load() && audioOutput.connected())queueUsbFade("");
  else{stopTrack();reply.println("OK M");}
  return true;
 }
 if(c[0]=='V' && rev8Digits(c+1,2,false,v)){masterVolume.store(v);panelDirty();reply.println("OK M");return true;}
 if(c[0]=='R' && rev8Digits(c+1,1,false,v)&&v<=2){repeatMode=v==0?2:v==1?0:1;panelDirty();reply.println("OK M");return true;}
 if(c[0]=='E' && rev8Digits(c+1,1,false,v)&&v<=1){meters.store(v!=0);reply.println("OK M");return true;}
 if(c[0]=='V'||c[0]=='R'||c[0]=='E'){reply.println("ERR M ARG");return true;}
 if(!strchr("CMTS",c[0]) || !*c){reply.println("ERR M UNSUPPORTED");return true;}
 if(!playing.load()){reply.println("ERR M STOPPED");return true;}
 if(!strcmp(c,"C")){panelSolo=0;panelSavedMute=0;partMute.store(0);}
 else if((c[0]=='T'||c[0]=='M')&&rev8Digits(c+1,5,true,v)&&v<=0x1ffffu&&(c[0]=='M'||v)){
  if(panelSolo){partMute.store(panelSavedMute);panelSolo=0;}
  uint32_t m=partMute.load();partMute.store(c[0]=='M'?v:((m&v)==v?m&~v:m|v));
 }else if(c[0]=='S'&&rev8Digits(c+1,2,false,v)&&v<=17){
  if(!v){if(panelSolo)partMute.store(panelSavedMute);panelSolo=0;}
  else if(panelSolo!=v){if(!panelSolo)panelSavedMute=partMute.load();panelSolo=v;partMute.store(0x1ffffu^(1u<<(v-1)));}
 }else{reply.println("ERR M ARG");return true;}
 panelDirty();reply.println("OK M");return true;
}
