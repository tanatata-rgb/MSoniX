#pragma once
#include <Preferences.h>
#include <string.h>

// Existing USB BTNAME/BTSELECT requests are explicit, one-shot boot targets.
struct LegacyBtRequest {
 bool byAddress=false;
 uint8_t address[6]={};
 char name[97]={};
};

inline bool saveLegacyBtRequest(const char *name,const uint8_t *address=nullptr){
 Preferences prefs;
 if(!prefs.begin("msonix07",false))return false;
 LegacyBtRequest request;
 request.byAddress=address!=nullptr;
 if(address)memcpy(request.address,address,6);
 strncpy(request.name,name,sizeof(request.name)-1);
 const bool ok=prefs.putString("name",name)==strlen(name) &&
               prefs.putBytes("pending",&request,sizeof(request))==sizeof(request);
 prefs.end();
 return ok;
}

inline bool takeLegacyBtRequest(LegacyBtRequest &request){
 Preferences prefs;
 if(!prefs.begin("msonix07",true))return false;
 const bool loaded=prefs.getBytesLength("pending")==sizeof(request) &&
                   prefs.getBytes("pending",&request,sizeof(request))==sizeof(request);
 prefs.end();
 if(!loaded || !prefs.begin("msonix07",false))return false;
 const bool ok=prefs.remove("pending");
 prefs.end();
 request.name[96]=0;
 return ok && request.name[0];
}
