#ifndef MSONIX_SCC_VGM_H
#define MSONIX_SCC_VGM_H
#include "emu2212.h"

// VGM 1.61以降、かつ0x9C～0x9Fが演奏データより前にある場合だけ参照。
static inline bool vgmSccHasClock(uint32_t version,uint32_t dataStart,uint32_t size){
 return version>=0x161 && dataStart>=0xa0 && size>=0xa0;
}
// リセット後・初回コマンド前に設定。クロック値そのものは従来の音程設計を維持。
static inline void vgmSccInitMode(SCC *scc,uint32_t clockField){
 SCC_writeReg(scc,0xe0,(clockField>>31)&1u);
}
// D2 pp aa dd: port 0はSCC互換波形、port 4はSCC+独立波形。
// ヘッダーはチップ種別であり、SCC-Iの互換モードと拡張モードは
// 曲中にも混在し得るので、波形コマンドの種類を優先する。
static inline void vgmSccWrite(SCC *scc,uint8_t p,uint8_t a,uint8_t v){
 switch(p){
 case 0:
  if(a<0x80 && scc->mode!=0) SCC_writeReg(scc,0xe0,0);
  // 既存のport 0直接レジスタ書込み互換も維持。
  SCC_writeReg(scc,a,v);break;
 case 1: if(a<10) SCC_writeReg(scc,0xc0+a,v);break;
 case 2: if(a<5) SCC_writeReg(scc,0xd0+a,v);break;
 case 3: SCC_writeReg(scc,0xe1,v);break;
 case 4:
  if(a<0xa0){
   if(scc->mode!=1) SCC_writeReg(scc,0xe0,1);
   SCC_writeReg(scc,a,v);
  }
  break;
 case 5: SCC_writeReg(scc,0xe2,v);break;
 }
}
#endif
