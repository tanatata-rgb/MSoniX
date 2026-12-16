#pragma once
#include <cstring>
#include <strings.h>

static constexpr char PREVIEW_TITLE[] = "試聴中";

static inline bool isPreviewTrack(const char *name) {
 if (std::strlen(name)!=28 || strncasecmp(name,"MSX_TMP_",8) ||
     strcasecmp(name+24,".vgz")) return false;
 for (const char *p=name+8; p!=name+24; ++p) {
  if (!((*p>='0' && *p<='9') || (*p>='a' && *p<='f') ||
        (*p>='A' && *p<='F'))) return false;
 }
 return true;
}
