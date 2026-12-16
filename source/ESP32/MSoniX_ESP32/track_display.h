#pragma once

#include <stdint.h>
#include <string.h>
#include "misaki_gothic_data.h"

constexpr size_t TRACK_DISPLAY_TITLE_SIZE = 385;

// Only the displayed metadata is normalized. GD3 and its cache are untouched.
static void compactDisplayTitle(char *title){
 auto *input=reinterpret_cast<unsigned char*>(title);
 auto *output=input;
 bool space=false;
 while(*input){
  const bool wideSpace=input[0]==0xe3 && input[1]==0x80 && input[2]==0x80;
  if(wideSpace || *input==' ' || (*input>=9 && *input<=13)){
   space=output!=reinterpret_cast<unsigned char*>(title);
   input+=wideSpace?3:1;
   continue;
  }
  if(space){*output++=' ';space=false;}
  *output++=*input++;
 }
 *output=0;
}

// The GD3 cache begins with file, status, title and title_jp in that order.
template<class File>
static bool readDisplayField(File &file, const char *prefix, char *out, size_t size){
 for(;*prefix;++prefix)if(file.read()!=static_cast<unsigned char>(*prefix))return false;
 size_t length=0;
 for(int c;(c=file.read())>=0;){
  if(c=='"'){out[length]=0;return true;}
  if(c=='\\'){
   c=file.read();
   if(c<0)return false;
   if(c=='u'){
    for(unsigned i=0;i<4;++i)if(file.read()<0)return false;
    c=' ';
   }else if(c!='"' && c!='\\' && c!='/')c=' ';
  }
  if(length+1<size)out[length++]=char(c);
 }
 return false;
}

template<class File>
static void readDisplayTitle(File &file,char (&title)[TRACK_DISPLAY_TITLE_SIZE]){
 title[0]=0;
 char field[64]={}, japanese[TRACK_DISPLAY_TITLE_SIZE]={};
 if(!file || !readDisplayField(file,"{\"file\":\"",field,sizeof(field)) ||
    !readDisplayField(file,",\"status\":\"",field,sizeof(field)) ||
    strcmp(field,"ok"))return;
 if(!readDisplayField(file,",\"title\":\"",title,sizeof(title)) ||
    !readDisplayField(file,",\"title_jp\":\"",japanese,sizeof(japanese))){
  title[0]=0;
  return;
 }
 compactDisplayTitle(japanese);
 if(japanese[0])strcpy(title,japanese);
 else compactDisplayTitle(title);
}

template<class Display>
static void drawPlaybackTime(Display &display,int x,int baseline,const char *time){
 for(;*time;++time,x+=6)
  display.drawGlyph(x,baseline-(*time==':'),static_cast<uint8_t>(*time));
}

class FadeClock {
 uint32_t started=0;
 bool active=false;

public:
 bool visible(uint32_t now,bool fading){
  if(fading && !active)started=now;
  active=fading;
  return !active || ((now-started)/250u)%2u==0;
 }
};

class TrackDisplay {
 uint32_t generation=0, started=0;
 bool showTitle=false;

 static uint32_t nextCode(const char *&text){
  uint32_t code=static_cast<uint8_t>(*text++);
  unsigned extra=code<0x80?0:code>=0xf0?3:code>=0xe0?2:1;
  if(extra){
   code&=(1u<<(6-extra))-1;
   for(unsigned i=0;i<extra;++i){
    uint8_t next=static_cast<uint8_t>(*text);
    if((next&0xc0)!=0x80){code=0xfffd;break;}
    ++text;
    code=(code<<6)|(next&0x3f);
   }
  }
  return code;
 }
 static const MisakiGlyph& glyphFor(uint32_t code){
  size_t lo=0,hi=sizeof(misakiGlyphs)/sizeof(misakiGlyphs[0]);
  while(lo<hi){
   size_t mid=lo+(hi-lo)/2;
   if(misakiGlyphs[mid].code<code)lo=mid+1;
   else hi=mid;
  }
  if(lo<sizeof(misakiGlyphs)/sizeof(misakiGlyphs[0]) && misakiGlyphs[lo].code==code)
   return misakiGlyphs[lo];
  return misakiMissingGlyph;
 }
 static int glyphWidth(uint32_t code){
  return code<0x80?6:glyphFor(code).width;
 }
 static int width(const char *text){
  int pixels=0;
  while(*text)pixels+=glyphWidth(nextCode(text));
  return pixels;
 }

public:
 template<class Display>
 void draw(Display &display,uint32_t now,uint32_t track,const char *filename,
           const char *title,bool infinite,uint8_t mode){
  constexpr int left=0, repeatX=102, infinityX=92;
  const int right=(infinite?infinityX:repeatX)-6;
  if(generation!=track){generation=track;started=now;showTitle=false;}
  const char *extension=strrchr(filename,'.');
  bool separate=*title && strcmp(filename,title) &&
   !(extension && size_t(extension-filename)==strlen(title) &&
     !strncmp(filename,title,size_t(extension-filename)));
  if(!separate)showTitle=false;
  const char *text=showTitle?title:filename;
  uint32_t elapsed=now-started;
  constexpr uint32_t dwell=10000, step=80, tail=3000;
  int travel=width(text)-(right-left);
  bool shorten=separate && !showTitle && travel>0;
  if(shorten || travel<0)travel=0;
  if(elapsed>=dwell+(travel?uint32_t(travel)*step+tail:0) && (travel || separate)){
   showTitle=separate && !showTitle;
   text=showTitle?title:filename;
   started=now;
   elapsed=0;
   travel=width(text)-(right-left);
   shorten=separate && !showTitle && travel>0;
   if(shorten || travel<0)travel=0;
  }
  int offset=elapsed>dwell?int((elapsed-dwell)/step):0;
  if(offset>travel)offset=travel;
  int x=left-offset;
  display.setClipWindow(left,11,right,23);
  while(*text && x<right){
   const uint32_t code=nextCode(text);
   const int advance=glyphWidth(code);
   if(shorten && x+advance>right-18){display.drawStr(x,20,"...");break;}
   if(x+advance>left){
    if(code<0x80)display.drawGlyph(x,20,code);
    else{
     const MisakiGlyph &glyph=glyphFor(code);
     for(int row=0;row<8;++row)for(int col=0;col<advance;++col)
      if(glyph.rows[row]&(0x80u>>col))display.drawPixel(x+col,13+row);
    }
   }
   x+=advance;
  }
  display.setMaxClipWindow();
  if(infinite){
   static constexpr uint16_t glyph[5]={0x0c6,0x129,0x111,0x129,0x0c6};
   for(int y=0;y<5;++y)for(int col=0;col<9;++col)
    if(glyph[y]&(1u<<col))display.drawPixel(infinityX+col,14+y);
  }
  static constexpr uint8_t repeat[7]={0x38,0x44,0x0e,0x04,0x70,0x22,0x1c};
  for(int y=0;y<7;++y)for(int col=0;col<7;++col)
   if(repeat[y]&(1u<<col))display.drawPixel(repeatX+col,13+y);
  display.drawStr(110,20,mode==0?"ONE":mode==1?"ALL":"OFF");
 }
};

class RepeatClick {
 bool pending=false;
 uint32_t released=0;
public:
 void cancel(){pending=false;}
 bool expired(uint32_t now) const{return pending && now-released>=300u;}
 bool click(uint32_t now){
  if(pending){pending=false;return true;}
  pending=true;
  released=now;
  return false;
 }
};
