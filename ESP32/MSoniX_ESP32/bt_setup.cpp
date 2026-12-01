#include <Arduino.h>
#include <Preferences.h>
#include <esp_bt.h>
#include <esp_bt_main.h>
#include <esp_gap_bt_api.h>
#include <esp_system.h>
#include <esp_attr.h>
#include <atomic>
#include <new>
#include <ctype.h>
#include "bt_setup.h"

// ソフト再起動時だけ有効な一回限りの設定モード要求。
RTC_NOINIT_ATTR static uint32_t setupMagic;
static constexpr uint32_t MAGIC=0x4D534237;
static bool active=false;
struct Entry { uint8_t mac[6]; char name[97]; };
struct Result { Entry e; int rssi; };
struct Setup { Result rows[16]; unsigned count; bool radio; char name[97]; char line[128]; unsigned len; bool overflow; uint32_t started; };
static Setup* ctx=nullptr;
static portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
static std::atomic<int> scan{0}; // 0=停止、1=検索要求/検索中、2=停止要求
bool btSetupRequested(){bool yes=esp_reset_reason()==ESP_RST_SW && setupMagic==MAGIC;setupMagic=0;return yes;}
bool btSetupActive(){return active;}
static void reboot(const char* ack){Serial.println(ack);Serial.flush();delay(100);ESP.restart();}
void btEnterSetup(){setupMagic=MAGIC;reboot("OK BTSETUP REBOOT");}
static void macPrint(const uint8_t* m){Serial.printf("%02X:%02X:%02X:%02X:%02X:%02X",m[0],m[1],m[2],m[3],m[4],m[5]);}
static bool parseMac(const char* s,uint8_t* m){if(strlen(s)!=17)return false;for(int i=0;i<6;i++){if(!isxdigit((unsigned char)s[3*i])||!isxdigit((unsigned char)s[3*i+1])||(i<5&&s[3*i+2]!=':'))return false;char b[3]={s[3*i],s[3*i+1],0};m[i]=strtoul(b,nullptr,16);}return true;}
static bool validName(const char* s){size_t n=strlen(s);if(!n||n>96)return false;for(size_t i=0;i<n;i++)if((unsigned char)s[i]<32||(unsigned char)s[i]==127)return false;return true;}
// GAPのみ使用。A2DPや音源の初期化は行わない。
static void gap(esp_bt_gap_cb_event_t event,esp_bt_gap_cb_param_t* p){
 if(event==ESP_BT_GAP_DISC_STATE_CHANGED_EVT){if(p->disc_st_chg.state==ESP_BT_GAP_DISCOVERY_STOPPED)scan.store(0);return;}
 if(event!=ESP_BT_GAP_DISC_RES_EVT||scan.load()!=1||!ctx)return;
 Result r{};r.rssi=-127;memcpy(r.e.mac,p->disc_res.bda,6);
 const uint8_t* name=nullptr;size_t len=0;
 for(int i=0;i<p->disc_res.num_prop;i++){
  auto &v=p->disc_res.prop[i];
  if(v.type==ESP_BT_GAP_DEV_PROP_RSSI&&v.len>=1)r.rssi=*(int8_t*)v.val;
  if(v.type==ESP_BT_GAP_DEV_PROP_BDNAME&&v.len>0){name=(const uint8_t*)v.val;len=v.len;}
  if(v.type==ESP_BT_GAP_DEV_PROP_EIR&&!name){uint8_t n=0;auto q=esp_bt_gap_resolve_eir_data((uint8_t*)v.val,ESP_BT_EIR_TYPE_CMPL_LOCAL_NAME,&n);if(q&&n){name=q;len=n;}}
 }
 if(name){while(len&&name[len-1]==0)--len;if(len<=96){memcpy(r.e.name,name,len);r.e.name[len]=0;if(!validName(r.e.name))r.e.name[0]=0;}}
 portENTER_CRITICAL(&lock);
 unsigned i=0;while(i<ctx->count&&memcmp(ctx->rows[i].e.mac,r.e.mac,6))++i;
 if(i<16){if(i==ctx->count){ctx->count++;ctx->rows[i]=r;}else{if(r.e.name[0])memcpy(ctx->rows[i].e.name,r.e.name,97);if(r.rssi!=-127)ctx->rows[i].rssi=r.rssi;}}
 portEXIT_CRITICAL(&lock);
}
void btSetupBegin(const char* name){
 active=true;ctx=new(std::nothrow) Setup{};
 if(!ctx){Serial.println("MODE BTSETUP\nERR BTSETUP ALLOC");return;}
 snprintf(ctx->name,sizeof(ctx->name),"%s",name);
 esp_bt_controller_config_t cfg=BT_CONTROLLER_INIT_CONFIG_DEFAULT();cfg.mode=ESP_BT_MODE_CLASSIC_BT;
 esp_err_t e=esp_bt_controller_init(&cfg);
 if(e==ESP_OK)e=esp_bt_controller_enable(ESP_BT_MODE_CLASSIC_BT);
 if(e==ESP_OK)e=esp_bluedroid_init();
 if(e==ESP_OK)e=esp_bluedroid_enable();
 if(e==ESP_OK)e=esp_bt_gap_register_callback(gap);
 ctx->radio=e==ESP_OK;
 Serial.println("MODE BTSETUP");Serial.printf("BTSETUP radio=%d error=%s\n",ctx->radio,esp_err_to_name(e));
}
static void key(char* k,unsigned i){snprintf(k,8,"dev%u",i);}
static bool readEntry(Preferences& p,unsigned i,Entry& e){char k[8];key(k,i);if(p.getBytesLength(k)!=sizeof(e)||p.getBytes(k,&e,sizeof(e))!=sizeof(e))return false;e.name[96]=0;return validName(e.name);}
static bool findResult(const uint8_t* m,Entry& e){bool found=false;portENTER_CRITICAL(&lock);for(unsigned i=0;i<ctx->count;i++)if(!memcmp(m,ctx->rows[i].e.mac,6)){e=ctx->rows[i].e;found=validName(e.name);break;}portEXIT_CRITICAL(&lock);return found;}
static bool saveName(const char* name){Preferences p;if(!validName(name)||!p.begin("msonix07",false))return false;bool ok=p.putString("name",name)==strlen(name);p.end();if(ok)snprintf(ctx->name,97,"%s",name);return ok;}
static void command(const String& cmd){
 if(cmd=="BTEXIT"){reboot("OK BTEXIT REBOOT");return;}
 if(cmd=="MODE?"){Serial.println("MODE BTSETUP\nOK MODE");return;}
 if(cmd=="STATUS"){Serial.println("STATUS playing=0 putack=0 model=ESP32 fw=BT-Lite07Q4 playinfo=0 btname=1 btsetup=1 bthistory=1 mode=BTSETUP\nOK STATUS");return;}
 if(!ctx){Serial.println("ERR BTSETUP ALLOC");return;}
 if(cmd=="BTNAME?"){Serial.printf("BTNAME %s\nOK BTNAME\n",ctx->name);return;}
 if(cmd=="BTSTATUS"){int s=scan.load();Serial.printf("BTSTATUS state=0 scanning=%d stopping=%d pending=0 radio=%d\nOK BTSTATUS\n",s==1,s==2,ctx->radio);return;}
 if(cmd=="BTSCAN"){
  if(!ctx->radio||scan.load()){Serial.println("ERR BTSCAN BUSY_OR_RADIO");return;}
  portENTER_CRITICAL(&lock);ctx->count=0;portEXIT_CRITICAL(&lock);scan.store(1);ctx->started=millis();
  if(esp_bt_gap_start_discovery(ESP_BT_INQ_MODE_GENERAL_INQUIRY,8,0)!=ESP_OK){scan.store(0);Serial.println("ERR BTSCAN START");return;}Serial.println("OK BTSCAN");return;
 }
 if(cmd=="BTSCANSTOP"){
  if(scan.load()==1){scan.store(2);if(esp_bt_gap_cancel_discovery()!=ESP_OK){if(scan.load()!=0)scan.store(1);Serial.println("ERR BTSCANSTOP CANCEL");return;}}
  Serial.println("OK BTSCANSTOP");return;
 }
 if(cmd=="BTLIST"){
  unsigned n;portENTER_CRITICAL(&lock);n=ctx->count;portEXIT_CRITICAL(&lock);
  for(unsigned i=0;i<n;i++){Result r;portENTER_CRITICAL(&lock);r=ctx->rows[i];portEXIT_CRITICAL(&lock);Serial.print("BTDEV ");macPrint(r.e.mac);Serial.printf(" %d %s\n",r.rssi,r.e.name[0]?r.e.name:"-");}Serial.println("OK BTLIST");return;
 }
 if(scan.load()){Serial.println("ERR BTSCAN BUSY");return;}
 if(cmd.startsWith("BTNAME ")){String n=cmd.substring(7);n.trim();Serial.println(saveName(n.c_str())?"OK BTNAME":"ERR BTNAME SAVE");return;}
 bool listing=cmd=="BTHISTORY", clear=cmd=="BTFORGET", add=cmd.startsWith("BTSAVE "), select=cmd.startsWith("BTSELECT "), remove=cmd.startsWith("BTREMOVE ");
 if(!listing&&!clear&&!add&&!select&&!remove){Serial.println("ERR MODE BTSETUP");return;}
 uint8_t m[6];if((add||select||remove)&&!parseMac(cmd.c_str()+(add?7:9),m)){Serial.println("ERR BT MAC");return;}
 Preferences p;if(!p.begin("msonix07hist",false)){Serial.println("ERR BT NVS");return;}
 int slot=-1,freeSlot=-1;Entry e{};
 for(unsigned i=0;i<16;i++){Entry d{};if(!readEntry(p,i,d)){if(freeSlot<0)freeSlot=i;continue;}if(listing){Serial.print("BTHIST ");macPrint(d.mac);Serial.printf(" %s\n",d.name);}else if((add||select||remove)&&!memcmp(m,d.mac,6)){slot=i;e=d;}}
 if(listing){p.end();Serial.println("OK BTHISTORY");return;}
 if(clear){bool ok=p.clear();p.end();Serial.println(ok?"OK BTFORGET":"ERR BTFORGET NVS");return;}
 if(remove){char k[8];bool ok=false;if(slot>=0){key(k,slot);ok=p.remove(k);}p.end();Serial.println(ok?"OK BTREMOVE":"ERR BTREMOVE NOT_FOUND");return;}
 Entry found{};if(findResult(m,found))e=found;
 if(!validName(e.name)){p.end();Serial.println("ERR BT NAME_UNKNOWN");return;}
 if(select){p.end();Serial.println(saveName(e.name)?"OK BTSELECT":"ERR BTSELECT SAVE");return;}
 if(slot<0)slot=freeSlot;if(slot<0){p.end();Serial.println("ERR BTSAVE FULL");return;}
 char k[8];key(k,slot);bool ok=p.putBytes(k,&e,sizeof(e))==sizeof(e);p.end();Serial.println(ok?"OK BTSAVE":"ERR BTSAVE NVS");
}
void btSetupPoll(){
 // 初期化失敗時にも終了コマンドを受け付ける。
 static char fallback[128];static unsigned fallbackLen=0;static bool fallbackOverflow=false;
 char* line=ctx?ctx->line:fallback;unsigned& len=ctx?ctx->len:fallbackLen;bool& overflow=ctx?ctx->overflow:fallbackOverflow;
 while(Serial.available()){char c=Serial.read();if(c=='\r'||c=='\n'){if(overflow)Serial.println("ERR LINE LENGTH");else if(len){line[len]=0;command(String(line));}len=0;overflow=false;}else if(!overflow){if(len<127)line[len++]=c;else overflow=true;}}
 delay(1);
}
