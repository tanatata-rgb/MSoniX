#include "scc_vgm.h"
#include "emu2413.h"
#include "emu2149.h"
#include <cassert>
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <vector>
#include <algorithm>

static SCC* fresh(){
 SCC* s=SCC_new(3579545,44100); assert(s); SCC_reset(s); SCC_set_quality(s,4); return s;
}
static void unit(){
 assert(!vgmSccHasClock(0x160,0x100,0x1000));
 assert(!vgmSccHasClock(0x161,0x9f,0x1000));
 assert(!vgmSccHasClock(0x161,0x100,0x9f));
 assert(vgmSccHasClock(0x161,0xa0,0xa0));
 SCC* s=fresh(); vgmSccInitMode(s,0x801b4f4d); assert(s->mode==1);
 // SCC+ 全160アドレスが独立して書き込まれる。波形値でtest flagsを変えない。
 for(unsigned a=0;a<160;++a)vgmSccWrite(s,4,a,(a*7+0x80)&255);
 for(unsigned a=0;a<160;++a)assert((uint8_t)s->wave[a/32][a%32]==((a*7+0x80)&255));
 assert(!s->cycle_4bit&&!s->cycle_8bit&&!s->refresh);
 for(int c=0;c<5;++c)assert(!s->rotate[c]);
 vgmSccWrite(s,4,0xa0,0xff);vgmSccWrite(s,4,0xe2,0xff);assert(!s->refresh);
 // 混在モードの波形共有／独立。
 vgmSccWrite(s,0,0x7f,0x42);assert(s->mode==0&&s->wave[3][31]==0x42&&s->wave[4][31]==0x42);
 vgmSccWrite(s,4,0x7f,0x11);assert(s->mode==1&&s->wave[3][31]==0x11&&s->wave[4][31]==0x42);
 vgmSccWrite(s,4,0x9f,0x22);assert(s->wave[3][31]==0x11&&s->wave[4][31]==0x22);
 // port 5はtest register。port 4の波形を誤って書き換えない。
 vgmSccWrite(s,5,0,0xe3);assert(s->cycle_4bit&&s->cycle_8bit&&s->refresh&&s->rotate[4]);assert(s->wave[4][31]==0x22);
 vgmSccWrite(s,5,0,0);assert(!s->cycle_4bit&&!s->cycle_8bit&&!s->refresh&&!s->rotate[4]);
 vgmSccWrite(s,1,8,0x34);vgmSccWrite(s,1,9,2);assert(s->freq[4]==0x234);
 vgmSccWrite(s,2,4,15);assert(s->volume[4]==15);
 vgmSccWrite(s,3,0,0x18);assert(s->ch_enable_next==0x18);
 // 全波形の消去、SCC+から通常曲への切替。
 SCC_reset(s);vgmSccInitMode(s,0x1b4f4d);assert(s->mode==0);
 for(unsigned a=0;a<160;++a)assert(!s->wave[a/32][a%32]);
 vgmSccWrite(s,0,0x60,0x55);assert(s->wave[3][0]==0x55&&s->wave[4][0]==0x55);
 SCC_delete(s);
 // 従来のport 0～3のみを使う通常曲相当。旧経路とサンプル単位で照合。
 SCC *a=fresh(), *b=fresh();vgmSccInitMode(a,0);
 uint32_t rnd=1234567;
 for(int i=0;i<100000;++i){
  rnd=rnd*1664525u+1013904223u;
  unsigned p=(rnd>>24)&3u, r=(rnd>>8)&127u, v=rnd&255u;
  if(p==1)r%=10;
  if(p==2)r%=5;
  vgmSccWrite(a,p,r,v);
  switch(p){case 0:SCC_writeReg(b,r,v);break;case 1:SCC_writeReg(b,0xc0+r,v);break;case 2:SCC_writeReg(b,0xd0+r,v);break;case 3:SCC_writeReg(b,0xe1,v);break;}
  assert(SCC_calc(a)==SCC_calc(b));assert(!memcmp(a->ch_out,b->ch_out,sizeof(a->ch_out)));
 }
 SCC_delete(a);SCC_delete(b);
 puts("SCC unit: header boundaries, 160 independent wave bytes, mixed mode, test flags, reset, 100000 standard PCM comparisons PASS");
}
static uint32_t le(const std::vector<uint8_t>& b,size_t p){assert(p+4<=b.size());return uint32_t(b[p])|(uint32_t(b[p+1])<<8)|(uint32_t(b[p+2])<<16)|(uint32_t(b[p+3])<<24);}
static void scsq(const char* name){
 std::ifstream f(name,std::ios::binary); assert(f);std::vector<uint8_t> b((std::istreambuf_iterator<char>(f)),{});
 assert(le(b,0)==0x206d6756); size_t p=le(b,0x34)+0x34;assert(vgmSccHasClock(le(b,8),p,b.size()));assert(le(b,0x9c)==0x801b4f4d);
 SCC* s=fresh();vgmSccInitMode(s,le(b,0x9c)); OPLL* fm=OPLL_new(3579545,44100);PSG* psg=PSG_new(1789773,44100);assert(fm&&psg);OPLL_reset(fm);PSG_reset(psg);PSG_setVolumeMode(psg,2);
 bool useFM=false,usePSG=false,useSCC=false,ended=false;
 uint64_t samples=0, nonzero=0,clip=0;unsigned count[6]={},peak[5]={},mixedPeak=0;uint8_t ref[160]={};
 while(p<b.size()){
  unsigned c=b[p++],n=0;
  if(c==0x66){ended=true;break;}
  if(c==0xd2){assert(p+3<=b.size());unsigned port=b[p++],r=b[p++],v=b[p++];assert(port<6);++count[port];vgmSccWrite(s,port,r,v);useSCC=true;
   if(port==4){assert(r<160);ref[r]=v;assert(!memcmp(ref,s->wave,sizeof(ref)));assert(s->mode==1);assert(!s->refresh&&!s->cycle_4bit&&!s->cycle_8bit);}
   continue;
  }else if(c==0x51||c==0xa0){assert(p+2<=b.size());unsigned r=b[p++],v=b[p++];if(c==0x51){OPLL_writeReg(fm,r,v);useFM=true;}else{PSG_writeReg(psg,r&15,v);usePSG=true;}continue;}
  else if(c==0x61){assert(p+2<=b.size());n=b[p]|(unsigned(b[p+1])<<8);p+=2;}
  else if(c==0x62)n=735;else if(c==0x63)n=882;else if(c>=0x70&&c<=0x7f)n=(c&15)+1;else assert(false);
  samples+=n;
  while(n--){int32_t mix=((useFM?OPLL_calc(fm):0)+(usePSG?PSG_calc(psg):0)+(useSCC?SCC_calc(s):0))/2;
   for(int i=0;i<5;++i)peak[i]=std::max(peak[i],unsigned(std::abs(int(s->ch_out[i]))));
   mixedPeak=std::max(mixedPeak,unsigned(std::abs(mix)));nonzero+=mix!=0;clip+=mix>32767||mix<-32768;
  }
 }
 assert(ended&&samples==le(b,0x18)&&samples==5080982);assert(count[4]==272162&&count[0]==0&&count[5]==0);assert(count[1]==5012&&count[2]==3086&&count[3]==1);for(int i=0;i<5;++i)assert(peak[i]>0);assert(nonzero>0);
 printf("SCSQ host: %llu samples, %u port4 writes, SCC peaks %u %u %u %u %u, mix peak %u, clip %llu, nonzero %llu PASS\n",(unsigned long long)samples,count[4],peak[0],peak[1],peak[2],peak[3],peak[4],mixedPeak,(unsigned long long)clip,(unsigned long long)nonzero);
 SCC_delete(s);OPLL_delete(fm);PSG_delete(psg);
}
int main(int argc,char** argv){unit();if(argc>1)scsq(argv[1]);}
