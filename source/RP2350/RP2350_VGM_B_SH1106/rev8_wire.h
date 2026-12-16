#pragma once
#include <Arduino.h>
#include <ctype.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>
// loopだけが応答を送る。長いGD3も行頭にだけIDを付ける。
class Rev8Reply : public Print {
 char tag_[7]={}; bool atStart_=true;
public:
 using Print::write;
 // RP Arduinoコア差を避けるため、短い応答の整形はここで完結。
 size_t printf(const char *fmt,...){char b[384];va_list args;va_start(args,fmt);int n=vsnprintf(b,sizeof(b),fmt,args);va_end(args);return n>=0 && n<(int)sizeof(b)?write((const uint8_t*)b,n):0;}
 void clear(){tag_[0]=0;atStart_=true;}
 const char* tag() const {return tag_;}
 void set(const char* t){memcpy(tag_,t,6);tag_[6]=0;}
 size_t write(uint8_t c) override {return write(&c,1);}
 size_t write(const uint8_t* data,size_t n) override {
  size_t i=0;
  while(i<n){
   if(data[i]=='\r'){++i;continue;} // LF終端に統一
   if(atStart_){if(tag_[0])Serial.write((const uint8_t*)tag_,6);atStart_=false;}
   size_t j=i;while(j<n && data[j]!='\n' && data[j]!='\r')++j;
   if(j<n && data[j]=='\n'){++j;atStart_=true;}
   if(j>i)Serial.write(data+i,j-i);
   i=j;
  }
  return n;
 }
};
extern Rev8Reply reply;
// IDは任意。不正IDを通常コマンドとして実行しない。
inline bool rev8Utf8(const char* s){
 const uint8_t* p=reinterpret_cast<const uint8_t*>(s);
 while(*p){uint32_t c=*p++;if(c<128)continue;unsigned n;uint32_t min;
  if(c>=0xC2&&c<=0xDF){n=1;min=0x80;c&=31;}
  else if(c>=0xE0&&c<=0xEF){n=2;min=0x800;c&=15;}
  else if(c>=0xF0&&c<=0xF4){n=3;min=0x10000;c&=7;}else return false;
  while(n--){if((*p&0xC0)!=0x80)return false;c=(c<<6)|(*p++&63);}
  if(c<min||c>0x10FFFF||(c>=0xD800&&c<=0xDFFF))return false;
 }return true;
}
inline const char* rev8Unwrap(char* s){
 reply.clear(); if(!rev8Utf8(s))return nullptr; if(*s!='@')return s;
 if(strlen(s)<7 || s[5]!=' ')return nullptr;
 for(int i=1;i<5;i++)if(!isxdigit((unsigned char)s[i]))return nullptr;
 reply.set(s);return s+6;
}
inline bool rev8Digits(const char* s,unsigned n,bool hex,unsigned &v){
 if(strlen(s)!=n)return false;
 v=0;
 for(unsigned i=0;i<n;i++){unsigned char c=s[i];unsigned d=c>='0'&&c<='9'?c-'0':c>='A'&&c<='F'?c-'A'+10:c>='a'&&c<='f'?c-'a'+10:255;if(d>=(hex?16u:10u))return false;v=v*(hex?16:10)+d;}return true;
}
// 過長・途中行・制御文字はLFまで廃棄。CRLFのみ許容する。
struct Rev8Input {
 char data[160]={}; unsigned len=0; bool bad=false,cr=false; uint32_t last=0;
 void expire(){if((len||cr)&&millis()-last>=2000)bad=true;}
 // 1=有効行, -1=不正行, 0=未完。呼出側は処理後resetする。
 int feed(uint8_t c){last=millis();if(c=='\n'){data[len]=0;return bad?-1:len?1:0;}if(bad)return 0;if(cr){bad=true;return 0;}if(c=='\r'){cr=true;return 0;}if(c<32||c==127||len>=159){bad=true;return 0;}data[len++]=c;return 0;}
 void reset(){len=0;bad=cr=false;}
};
