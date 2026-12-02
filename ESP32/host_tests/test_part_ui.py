"""実際のplayer_ui.hのCH描画部をホストで検査する（OLED実機試験ではない）。"""
from pathlib import Path
import subprocess
import tempfile

src = (Path(__file__).resolve().parents[1] / 'MSoniX_ESP32' / 'player_ui.h').read_text(encoding='utf-8')
start = src.index('  constexpr int BASE=48,TOP=24,HEIGHT=BASE-TOP+1,WIDTH=6;')
end = src.index('  if(panelFrameDone)', start)
body = src[start:end]
code = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <vector>
struct Draw { char kind; int x,y,w,h; char label; };
struct Panel {
 std::vector<Draw> draws;
 void setFont(int) {}
 void drawBox(int x,int y,int w,int h){draws.push_back({'B',x,y,w,h,0});}
 void drawHLine(int x,int y,int w){draws.push_back({'H',x,y,w,1,0});}
 void drawFrame(int x,int y,int w,int h){draws.push_back({'F',x,y,w,h,0});}
 void drawStr(int x,int y,const char* s){draws.push_back({'S',x,y,0,0,*s});}
 void setDrawColor(int c){assert(c!=2);}
} panel;
const int u8g2_font_4x6_tf=0;
std::atomic<bool> playing{true}, rhythmNow{false};
bool panelPart=true;
uint8_t panelPartCh=0,panelShown[17],panelHeld[17];
uint32_t tick=0;
uint32_t millis(){return tick;}
void render(uint32_t mute){panel.draws.clear();
''' + body + r'''
}
int count(char kind,int x,int y,int w,int h,char label=0){int n=0;for(auto d:panel.draws)if(d.kind==kind&&d.x==x&&d.y==y&&d.w==w&&d.h==h&&d.label==label)++n;return n;}
int main(){
 memset(panelShown,31,17);memset(panelHeld,31,17);
 for(int c=0;c<17;c++){
  int x=3+c*7+(c>=9?2:0)+(c>=12?2:0);panelPartCh=c;tick=0;
  render(0);assert(count('F',x-1,23,8,34)==1);assert(count('B',x,24,6,25)==1);
  render(1u<<c);assert(count('F',x-1,23,8,34)==1);assert(count('B',x+1,51,4,4)==1);assert(count('B',x,24,6,25)==0);assert(count('H',x,24,6,1)==0);
  tick=125;render(0);assert(count('F',x-1,23,8,34)==0);tick=250;render(0);assert(count('F',x-1,23,8,34)==1);
  render(0x1ffffu^(1u<<c));for(int j=0;j<17;j++){int a=3+j*7+(j>=9?2:0)+(j>=12?2:0);assert(count('B',a,24,6,25)==(j==c));assert(count('B',a+1,51,4,4)==(j!=c));}
  assert(x-1>=0 && x-1+8<=128);
 }
 panelPart=false;tick=0;rhythmNow=true;render(0);for(int c=6;c<9;c++)assert(count('S',4+c*7,55,0,0,'R')==1);for(auto d:panel.draws)assert(d.kind!='F');
}
'''
with tempfile.TemporaryDirectory() as tmp:
    source = Path(tmp) / 'test.cpp'
    binary = Path(tmp) / 'test'
    source.write_text(code, encoding='utf-8')
    subprocess.run(['g++', '-std=c++11', '-Wall', '-Wextra', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('OLED part UI: all 17 channels, 4Hz phase, mute, SOLO, rhythm labels PASS')
