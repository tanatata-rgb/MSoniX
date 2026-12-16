"""Bake register-level fade into VGM for MSoniX's YM2413/AY/SCC subset.
Only supports the VGM command subset implemented by the firmware.
"""
import struct

RATE=44100

def u32(b, off): return struct.unpack_from('<I',b,off)[0]
def put32(b, off, val):struct.pack_into('<I',b,off,val)

def fade_vgm(data, start_seconds, duration_seconds=10):
    if data[:4]!=b'Vgm ':raise ValueError('Not VGM')
    start=round(start_seconds*RATE); finish=start+round(duration_seconds*RATE)
    header_len=0x34+u32(data,0x34) if u32(data,0x34) else 0x40
    if header_len<0x40 or header_len>len(data):raise ValueError('Bad data offset')
    header=bytearray(data[:header_len]); out=bytearray(); pos=header_len; t=0
    # Source register state, and emitted attenuated register state.
    fm={}; psg={}; scc={}; last={}
    def atten(chip,reg,value,at):
        strength=max(0,min(1,(at-start)/(finish-start)))
        if chip=='fm':
            # YM2413 0x30..0x38: lower nibble is attenuation; rhythm uses both nibbles.
            lo=value&15; lo=min(15,lo+round((15-lo)*strength))
            if reg in (0x36,0x37,0x38) and (fm.get(0x0e,0)&0x20):
                hi=(value>>4)&15;hi=min(15,hi+round((15-hi)*strength));return (hi<<4)|lo
            return (value&0xf0)|lo
        if chip=='psg':return max(0,round((value&15)*(1-strength)))
        if chip=='scc':return max(0,round((value&15)*((1-strength)**2)))
    def emit(chip,reg,value):
        if chip=='fm':out.extend((0x51,reg,value))
        elif chip=='psg':out.extend((0xa0,reg,value))
        else:out.extend((0xd2,2,reg,value))
    def levels(at):
        for chip,regs in (('fm',fm),('psg',psg),('scc',scc)):
            for reg,v in regs.items():
                if chip=='fm' and not (0x30<=reg<=0x38):continue
                if chip=='psg' and not (8<=reg<=10):continue
                if chip=='scc' and not (0<=reg<=4):continue
                new=atten(chip,reg,v,at)
                key=(chip,reg)
                if last.get(key)!=new:emit(chip,reg,new);last[key]=new
    # Use a simple chunked wait splitter without the above helper.
    def add_wait(n):
        nonlocal t
        while n and t<finish:
            if t<start:chunk=min(n,start-t)
            else:chunk=min(n,finish-t,4410-(t-start)%4410)
            if chunk<=0:break
            remain=chunk
            while remain:
                k=min(remain,65535);out.extend((0x61,k&255,k>>8));remain-=k
            t+=chunk;n-=chunk
            if t>=start:levels(t)
    while pos<len(data) and t<finish:
        c=data[pos];pos+=1
        if c in (0x51,0xa0):
            if pos+2>len(data):break
            reg,val=data[pos:pos+2];pos+=2
            chip='fm' if c==0x51 else 'psg';state=fm if c==0x51 else psg
            state[reg]=val
            if t>=start and ((chip=='fm' and 0x30<=reg<=0x38) or (chip=='psg' and 8<=reg<=10)):
                val=atten(chip,reg,val,t);last[(chip,reg)]=val
            out.extend((c,reg,val))
        elif c==0xd2:
            if pos+3>len(data):break
            port,reg,val=data[pos:pos+3];pos+=3
            if port==2 and reg<5:
                scc[reg]=val
                if t>=start:val=atten('scc',reg,val,t);last[('scc',reg)]=val
            out.extend((c,port,reg,val))
        elif c==0x61:
            if pos+2>len(data):break
            n=data[pos]|data[pos+1]<<8;pos+=2;add_wait(n)
        elif c in (0x62,0x63):add_wait(735 if c==0x62 else 882)
        elif 0x70<=c<=0x7f:add_wait((c&15)+1)
        elif c==0x66:break
        else:raise ValueError(f'Unsupported VGM command 0x{c:02x} at 0x{pos-1:x}')
    # If the source ended before fade start, preserve its original end rather than padding.
    out.append(0x66)
    put32(header,0x04,len(header)+len(out)-4)
    put32(header,0x18,t)
    put32(header,0x1c,0) # no loops after baked fade
    put32(header,0x20,0)
    return bytes(header+out)
