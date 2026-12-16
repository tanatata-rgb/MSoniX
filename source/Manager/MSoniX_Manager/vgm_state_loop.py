"""発音状態による実験的なループ推定（OPLL/PSG）。"""
import os
import pathlib
import sys
import time

# Keep the one-file wheel DLL directory registered for delayed native imports.
_dll_directory = None
if sys.platform == 'win32' and getattr(sys, 'frozen', False):
    wheel_dlls = pathlib.Path(sys._MEIPASS) / 'numpy.libs'
    if wheel_dlls.is_dir():
        _dll_directory = os.add_dll_directory(str(wheel_dlls))

import numpy as np
from vgm_loop import RATE, parse, _cut_times


def make_loop_state(data):
    started = time.monotonic()
    start, total, events = parse(data)
    step = 441
    count = total // step
    if count < 4000 or count > 360000:
        raise ValueError('発音状態解析: 演奏時間が対象外')
    states = np.zeros((count, 12), dtype=np.int32)
    fm = [0]*64; psg = [0]*16
    pos = 0
    for t,n,r in events:
        while pos < count and pos*step < t:
            for ch in range(9):
                if fm[0x20+ch]&16:
                    states[pos,ch] = 1+fm[0x10+ch]+256*(fm[0x20+ch]&15)
            for ch in range(3):
                if psg[8+ch]&31 and not psg[7]&(1<<ch):
                    states[pos,9+ch] = 1+psg[2*ch]+256*(psg[2*ch+1]&15)
            pos += 1
        if r[0]==0x51 and r[1]<64: fm[r[1]]=r[2]
        elif r[0]==0xa0 and r[1]<16: psg[r[1]]=r[2]
    # 各音程の一致数をFFTで集計。無音は一致に数えない。
    size = 1 << (2*count-1).bit_length()
    score = np.zeros(count)
    active = (states!=0).sum(axis=1)
    for col in states.T:
        for v in np.unique(col):
            if not v: continue
            f = np.fft.rfft(col==v, size)
            score += np.fft.irfft(f*f.conj(),size)[:count]
    sums = np.r_[0,np.cumsum(active)]
    lag = np.arange(count)
    denom = sums[count-lag]+sums[count]-sums[lag]
    score = 2*score/np.maximum(denom,1)
    lo,hi = 200, count-8000
    period = lo+int(np.argmax(score[lo:hi+1]))
    a,b = states[:-period],states[period:]
    hits = ((a==b)&(a!=0)).sum(axis=1)*2
    weights = ((a!=0).sum(axis=1)+(b!=0).sum(axis=1))
    # 5秒窓で持続する反復を確認する。
    kernel=np.ones(500)
    local=np.convolve(hits,kernel,'valid')/np.maximum(np.convolve(weights,kernel,'valid'),1)
    good=local>=.70
    edges=np.flatnonzero(np.diff(np.r_[False,good,False]))
    runs=[(x,y) for x,y in zip(edges[::2],edges[1::2]) if y-x>=1500]
    if score[period]<.40 or not runs: raise ValueError('発音状態解析: 十分な反復がありません')
    x,y=max(runs,key=lambda p:p[1]-p[0])
    begin=(x+250)*step
    # 境界の探索は概略位置の前後2秒に限定する。
    end=begin+period*step
    # PSG消音命令を境界の候補とする（暫定）。
    anchors=np.array([t for t,n,r in events if r==b'\xa0\x09\x00'])
    if len(anchors):
        candidate=anchors[abs(anchors-begin)<=2*RATE]
        if len(candidate):
            target=candidate+period*step
            idx=np.clip(np.searchsorted(anchors,target),1,len(anchors)-1) if len(anchors)>1 else np.zeros(len(target),dtype=int)
            other=np.where(abs(anchors[idx]-target)<abs(anchors[idx-1]-target),anchors[idx],anchors[idx-1])
            cost=abs(other-target)+.01*abs(candidate-begin)
            k=int(np.argmin(cost))
            if abs(other[k]-target[k])<=step: begin,end=int(candidate[k]),int(other[k])
    out=_cut_times(data,start,events,begin,end)
    return out,dict(begin=begin,period=end-begin,score=float(score[period]),elapsed=time.monotonic()-started)
