#pragma once

#include <Arduino.h>
#include <Preferences.h>
#include <atomic>
#include <esp_gap_bt_api.h>
#include "src/a2dp/BluetoothA2DPSource.h"
#include "bt_legacy_request.h"

class BtDevices {
public:
 struct Device { uint8_t address[6]; char name[97]; };
 static constexpr unsigned SavedLimit=5, ScanLimit=16;
 enum class Phase { Waiting, Menu, Saved, Searching, Results, Disconnecting, Connecting, ConfirmClear, Notice, Closed };

private:
 struct Registry { uint8_t version=1, count=0; Device devices[SavedLimit]={}; };
 Registry saved;
 LegacyBtRequest legacy;
 Device found[ScanLimit]={}, target={}, nextTarget={};
 unsigned foundCount=0;
 portMUX_TYPE lock=portMUX_INITIALIZER_UNLOCKED;
 std::atomic<bool> stackReady{false}, scanDone{true}, scanAccept{false}, linkUp{false};
 // BTタスクは変化を通知するだけ。停止・画面遷移・送信はloop側で行う。
 std::atomic<bool> linkChanged{false};
 bool notifyPending=true; // 起動時にも初回状態を通知
 bool expected=false, hadLink=false, tryBoot=true, switchPeer=false, resolveLegacy=false;
 Phase page=Phase::Waiting, noticeReturn=Phase::Menu;
 uint32_t started=0, linkSerial=0, seenSerial=0;
 bool linked=false;
 const char *message="";
 unsigned item=0;
 static BtDevices* instance;

 static bool same(const Device &a,const Device &b){return memcmp(a.address,b.address,6)==0;}
 static bool known(const Registry &entries,const Device &device){
  for(unsigned i=0;i<entries.count;++i)if(same(entries.devices[i],device))return true;
  return false;
 }
 bool persist(const Registry &next){
  Preferences prefs;
  if(!prefs.begin("msonix-bt",false))return false;
  const bool ok=prefs.putBytes("peers",&next,sizeof(next))==sizeof(next);
  prefs.end();
  return ok;
 }
 void remember(){
  if(saved.count && same(saved.devices[0],target) && !strcmp(saved.devices[0].name,target.name))return;
  Registry next;
  next.devices[next.count++]=target;
  for(unsigned i=0;i<saved.count && next.count<SavedLimit;++i)
   if(!same(saved.devices[i],target))next.devices[next.count++]=saved.devices[i];
  if(!persist(next)){Serial.println("BT SETTINGS SAVE FAILED");return;}
  for(unsigned i=0;i<saved.count;++i)
   if(!known(next,saved.devices[i]))removeBond(saved.devices[i]);
  saved=next;
 }
 static void removeBond(Device peer){esp_bt_gap_remove_bond_device(peer.address);}
 void show(Phase next){notifyPending=true;page=next;item=0;started=millis();}
 void notice(const char *text,Phase next=Phase::Menu){
  message=text;noticeReturn=next;show(Phase::Notice);
 }
 static void onReady(){instance->stackReady=true;}
 static void onLink(esp_a2d_connection_state_t state,const uint8_t *address){
  auto &self=*instance;
  bool reject=false;
  portENTER_CRITICAL(&self.lock);
  if(state==ESP_A2D_CONNECTION_STATE_CONNECTED){
   reject=!self.expected || memcmp(self.target.address,address,6);
   if(!reject){self.linked=true;self.linkUp=true;++self.linkSerial;self.linkChanged.store(true);}
  }else if(state==ESP_A2D_CONNECTION_STATE_DISCONNECTED &&
           !memcmp(self.target.address,address,6)){
   self.linked=false;self.linkUp=false;++self.linkSerial;self.linkChanged.store(true);
  }
  portEXIT_CRITICAL(&self.lock);
  if(reject){uint8_t peer[6];memcpy(peer,address,6);esp_a2d_source_disconnect(peer);}
 }
 static void onGap(esp_bt_gap_cb_event_t event,esp_bt_gap_cb_param_t *param){
  auto &self=*instance;
  if(event==ESP_BT_GAP_DISC_STATE_CHANGED_EVT){
   if(param->disc_st_chg.state==ESP_BT_GAP_DISCOVERY_STOPPED){self.scanAccept=false;self.scanDone=true;}
   return;
  }
  if(event!=ESP_BT_GAP_DISC_RES_EVT || !self.scanAccept.load())return;
  Device peer={};
  memcpy(peer.address,param->disc_res.bda,6);
  uint32_t cod=0;
  const uint8_t *eir=nullptr;
  for(int i=0;i<param->disc_res.num_prop;++i){
   const auto &prop=param->disc_res.prop[i];
   if(prop.type==ESP_BT_GAP_DEV_PROP_COD && prop.len>=4)memcpy(&cod,prop.val,4);
   if(prop.type==ESP_BT_GAP_DEV_PROP_EIR && prop.len>=ESP_BT_GAP_EIR_DATA_LEN)
    eir=static_cast<const uint8_t*>(prop.val);
   if(prop.type==ESP_BT_GAP_DEV_PROP_BDNAME && prop.len>0)
    memcpy(peer.name,prop.val,min(size_t(prop.len),sizeof(peer.name)-1));
  }
  const auto service=esp_bt_gap_get_cod_srvc(cod);
  if(!esp_bt_gap_is_valid_cod(cod) ||
     !(service&(ESP_BT_COD_SRVC_RENDERING|ESP_BT_COD_SRVC_AUDIO)) &&
      esp_bt_gap_get_cod_major_dev(cod)!=ESP_BT_COD_MAJOR_DEV_AV)return;
  if(eir && !peer.name[0]){
   uint8_t length=0;
   const uint8_t *name=esp_bt_gap_resolve_eir_data(const_cast<uint8_t*>(eir),ESP_BT_EIR_TYPE_CMPL_LOCAL_NAME,&length);
   if(!name)name=esp_bt_gap_resolve_eir_data(const_cast<uint8_t*>(eir),ESP_BT_EIR_TYPE_SHORT_LOCAL_NAME,&length);
   if(name && length)memcpy(peer.name,name,min(size_t(length),sizeof(peer.name)-1));
  }
  portENTER_CRITICAL(&self.lock);
  if(self.scanAccept.load()){
   unsigned index=0;
   while(index<self.foundCount && !same(self.found[index],peer))++index;
   if(index<self.foundCount){if(peer.name[0])self.found[index]=peer;}
   else if(index<ScanLimit)self.found[self.foundCount++]=peer;
  }
  portEXIT_CRITICAL(&self.lock);
 }
 void cancelScan(){
  scanAccept=false;
  if(!scanDone.load())esp_bt_gap_cancel_discovery();
 }
 void startSearch(){
  if(!stackReady.load() || !scanDone.load()){notice("Bluetooth busy");return;}
  portENTER_CRITICAL(&lock);foundCount=0;scanDone=false;scanAccept=true;portEXIT_CRITICAL(&lock);
  if(esp_bt_gap_start_discovery(ESP_BT_INQ_MODE_GENERAL_INQUIRY,8,0)!=ESP_OK){
   scanAccept=false;scanDone=true;resolveLegacy=false;notice("Search failed");return;
  }
  show(Phase::Searching);
 }
 void endLink(){
  portENTER_CRITICAL(&lock);
  expected=false;linkUp=false;linkChanged.store(true);
  portEXIT_CRITICAL(&lock);
  esp_a2d_source_disconnect(target.address);
 }
 void connect(BluetoothA2DPSource &source,Device peer){
  if(!stackReady.load() || !scanDone.load()){notice("Bluetooth busy");return;}
  portENTER_CRITICAL(&lock);
  target=peer;expected=true;linked=false;seenSerial=linkSerial;
  portEXIT_CRITICAL(&lock);
  if(!source.connect_to(target.address)){endLink();notice("Connect failed");return;}
  show(Phase::Connecting);
 }
 void choose(BluetoothA2DPSource &source,Device peer){
  if(!connected()){connect(source,peer);return;}
  if(same(target,peer)){show(Phase::Closed);return;}
  nextTarget=peer;switchPeer=true;
  portENTER_CRITICAL(&lock);seenSerial=linkSerial;portEXIT_CRITICAL(&lock);
  endLink();show(Phase::Disconnecting);
 }
 unsigned count(){
  switch(page){
   case Phase::Menu:return 4;
   case Phase::Saved:return saved.count;
   case Phase::Results:return foundCount;
   case Phase::ConfirmClear:return 2;
   default:return 0;
  }
 }

public:
 void begin(BluetoothA2DPSource &source){
  instance=this;
  Preferences prefs;
  if(prefs.begin("msonix-bt",true)){
   Registry stored;
   if(prefs.getBytesLength("peers")==sizeof(stored) &&
      prefs.getBytes("peers",&stored,sizeof(stored))==sizeof(stored) &&
      stored.version==1 && stored.count<=SavedLimit){
    for(unsigned i=0;i<stored.count;++i)stored.devices[i].name[96]=0;
    saved=stored;
   }
   prefs.end();
  }
  source.manual_control=true;source.manual_ready=onReady;
  source.manual_gap=onGap;source.manual_link=onLink;
  source.set_auto_reconnect(false);
  resolveLegacy=takeLegacyBtRequest(legacy);
  show(Phase::Waiting);
 }
 bool connected() const{return linkUp.load();}
 const char *notificationState() const{
  if(page==Phase::Searching)return "SEARCHING";
  if(page==Phase::Connecting)return "CONNECTING";
  return connected()?"CONNECTED":"DISCONNECTED";
 }
 const char *connectedName() const{return target.name;}
 bool open() const{return page!=Phase::Closed;}
 void enter(){if(!open())show(Phase::Menu);}
 const char* currentName() const{return saved.count?saved.devices[0].name:"";}

 // Returns true once after a live link is lost. The player owns the stop path.
 bool notificationPending() const{return notifyPending;}
 void consumeNotification(){notifyPending=false;}
 void retryNotification(){notifyPending=true;}
 bool poll(BluetoothA2DPSource &source){
  // 通常演奏ではイベント有無だけを確認。接続操作中は従来の期限監視を継続する。
  if(linkChanged.load()){
   linkChanged.exchange(false);
   notifyPending=true;
  }else if(page==Phase::Closed)return false;
  const uint32_t elapsed=millis()-started;
  const bool lost=hadLink && !connected();
  if(lost){hadLink=false;if(!open())show(Phase::Menu);}
  if(page==Phase::Waiting){
   if(stackReady.load()){
    if(tryBoot && resolveLegacy){
     tryBoot=false;
     if(legacy.byAddress){
      Device peer={};memcpy(peer.address,legacy.address,6);strcpy(peer.name,legacy.name);
      resolveLegacy=false;connect(source,peer);
     }else startSearch();
    }else if(tryBoot && saved.count){tryBoot=false;connect(source,saved.devices[0]);}
    else show(Phase::Menu);
   }else if(elapsed>=15000)notice("Bluetooth unavailable");
  }else if(page==Phase::Disconnecting){
   portENTER_CRITICAL(&lock);
   const bool disconnected=seenSerial!=linkSerial && !linked;
   portEXIT_CRITICAL(&lock);
   if(disconnected){
    if(switchPeer)connect(source,nextTarget);
    else notice("Disconnected");
   }else if(elapsed>=8000)notice("Disconnect timed out");
  }else if(page==Phase::Connecting){
   portENTER_CRITICAL(&lock);
   const bool changed=seenSerial!=linkSerial;
   const bool success=linked && expected;
   portEXIT_CRITICAL(&lock);
   if(success){
    hadLink=true;remember();show(Phase::Closed);
   }else if(changed || elapsed>=20000){
    endLink();if(!known(saved,target))removeBond(target);
    notice(changed?"Connect failed":"Connect timed out");
   }
  }else if(page==Phase::Searching){
   if(scanDone.load()){
    if(resolveLegacy){
     resolveLegacy=false;
     unsigned matches=0, match=0;
     for(unsigned i=0;i<foundCount;++i)
      if(!strcmp(legacy.name,found[i].name)){match=i;++matches;}
     if(matches==1 && foundCount<ScanLimit)connect(source,found[match]);
     else notice(matches?"Select device by MAC":"Device not found",Phase::Results);
    }else show(Phase::Results);
   }else if(elapsed>=15000){cancelScan();resolveLegacy=false;notice("Search timed out");}
  }
  return lost;
 }
 void rotate(int steps){
  const int options=count();
  if(options)item=(int(item)+(steps%options)+options)%options;
 }
 bool back(bool longPress){
  if(page==Phase::Searching)cancelScan();
  resolveLegacy=false;
  if(page==Phase::Connecting){endLink();if(!known(saved,target))removeBond(target);}
  switchPeer=false;
  if(longPress || page==Phase::Menu){tryBoot=false;show(Phase::Closed);return true;}
  show(page==Phase::Notice?noticeReturn:Phase::Menu);
  return false;
 }
 void confirm(BluetoothA2DPSource &source){
  if(page==Phase::Menu){
   switch(item){
    case 0:show(Phase::Saved);return;
    case 1:startSearch();return;
    case 2:
     if(!connected()){notice("Disconnected");return;}
     switchPeer=false;
     portENTER_CRITICAL(&lock);seenSerial=linkSerial;portEXIT_CRITICAL(&lock);
     endLink();show(Phase::Disconnecting);return;
    case 3:show(Phase::ConfirmClear);return;
   }
  }
  if(page==Phase::ConfirmClear){
   if(!item){show(Phase::Menu);return;}
   Registry empty;
   if(!persist(empty)){notice("Clear failed");return;}
   if(connected())endLink();
   for(unsigned i=0;i<saved.count;++i)removeBond(saved.devices[i]);
   Preferences legacyPrefs;
   if(legacyPrefs.begin("msonix07",false)){legacyPrefs.clear();legacyPrefs.end();}
   if(legacyPrefs.begin("msonix07hist",false)){legacyPrefs.clear();legacyPrefs.end();}
   saved=empty;notice("Saved list cleared");return;
  }
  if(page==Phase::Notice){show(noticeReturn);return;}
  if(page==Phase::Saved && item<saved.count){
   choose(source,saved.devices[item]);
  }else if(page==Phase::Results && item<foundCount){
   choose(source,found[item]);
  }
 }
 template<class Display> void draw(Display &oled){
  oled.setFont(u8g2_font_6x10_tf);
  oled.drawStr(0,9,"Bluetooth settings");
  const char *lines[4]={};
  unsigned length=count();
  const unsigned first=item>2?item-2:0;
  switch(page){
   case Phase::Waiting:lines[0]="Starting Bluetooth";break;
   case Phase::Menu:lines[0]="Saved Devices";lines[1]="Search Devices";lines[2]="Disconnect";lines[3]="Clear All";break;
   case Phase::Searching:lines[0]="Searching...";lines[1]="BACK: Cancel";break;
   case Phase::Disconnecting:lines[0]="Disconnecting...";lines[1]="BACK: Cancel";break;
   case Phase::Connecting:lines[0]="Connecting...";lines[1]="BACK: Cancel";break;
   case Phase::ConfirmClear:lines[0]="Cancel";lines[1]="Erase all saved";break;
   case Phase::Notice:lines[0]=message;lines[2]="CONFIRM / BACK";break;
   case Phase::Saved:case Phase::Results:
    if(!length)lines[0]=page==Phase::Saved?"No saved devices":"No devices found";
    for(unsigned row=0;row<4 && first+row<length;++row){
     const auto &peer=page==Phase::Saved?saved.devices[first+row]:found[first+row];
     char label[21];
     snprintf(label,sizeof(label),"%.12s %02X%02X%02X",peer.name[0]?peer.name:"(unnamed)",peer.address[3],peer.address[4],peer.address[5]);
     for(char &c:label){if(!c)break;if(uint8_t(c)>=128 || c<32)c='?';}
     if(first+row==item)oled.drawStr(0,21+row*10,">");
     oled.drawStr(6,21+row*10,label);
    }
    break;
   default:break;
  }
  for(unsigned row=0;row<4;++row)if(lines[row]){
   if(row==item && length)oled.drawStr(0,21+row*10,">");
   char label[21];snprintf(label,sizeof(label),"%.20s",lines[row]);
   oled.drawStr(6,21+row*10,label);
  }
 }
};
