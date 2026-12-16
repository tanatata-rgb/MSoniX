"""Rev.8 wire parsers: no legacy wire compatibility, strict fixed-width P."""
import json
import re
import time
from collections import namedtuple

PlaySample = namedtuple('PlaySample','received running ms loops peaks seq gen state flags volume repeat mute effective solo')
BluetoothSample = namedtuple('BluetoothSample', 'state name')


def parse_bluetooth(line):
    if not line.startswith('B ') or len(line.encode('utf-8')) >= 240:
        return None
    try:
        fields = json.loads(line[2:])
    except (ValueError, RecursionError):
        return None
    if not isinstance(fields, dict) or fields.get('state') not in (
            'CONNECTED', 'DISCONNECTED', 'SEARCHING', 'CONNECTING'):
        return None
    name = fields.get('name')
    if 'name' not in fields:
        return None
    if name is not None:
        if (fields['state'] != 'CONNECTED' or not isinstance(name, str)
                or not name or any(ord(c) < 32 or ord(c) == 127 or 0xd800 <= ord(c) <= 0xdfff for c in name)
                or len(name.encode('utf-8')) > 96):
            return None
    return BluetoothSample(fields['state'], name)

P = re.compile(r'P ([0-9A-Fa-f]{4}) ([0-9A-Fa-f]{8}) ([0-4]) ([0-9A-Fa-f]{2}) ([0-9A-Fa-f]{8}) ([0-9A-Fa-f]{8}) ([0-9]{2}) ([0-2]) ([0-9A-Fa-f]{5}) ([0-9A-Fa-f]{5}) ([0-9]{2}) ([0-9A-Fa-f]{68})(?: [A-Za-z0-9_]+=[^\s]+)*',re.ASCII)
NAME = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,50}\.(?:vgm|vgz)',re.I|re.ASCII)
def parse_playinfo(line):
    if len(line)>191:return None
    m=P.fullmatch(line)
    if not m:return None
    seq,gen,state,flags,ms,loops,vol,repeat,base,eff,solo,peaks=m.groups()
    seq,gen,flags,ms,loops,base,eff=map(lambda x:int(x,16),(seq,gen,flags,ms,loops,base,eff))
    state,vol,repeat,solo=map(int,(state,vol,repeat,solo))
    if bool(gen)!=bool(flags&1) or (not gen and state in (1,2)) or max(base,eff)>0x1ffff or solo>17:return None
    values=tuple(int(peaks[i:i+4],16) for i in range(0,68,4)) if flags&4 else (0,)*17
    return PlaySample(time.monotonic(),int(state in (1,2)),ms,loops,values,seq,gen,state,flags,vol,repeat,base,eff,solo)

def parse_track(line):
    m=re.fullmatch(r'TRACK ([0-9A-Fa-f]{8}) (\S+) ([0-9]{1,10})',line,re.ASCII)
    if not m:return None
    gen,name,size=int(m[1],16),m[2],int(m[3]);
    if size>0xffffffff:return None
    if not gen:return (0,None,0) if name=='-' and size==0 else None
    return (gen,name,size) if NAME.fullmatch(name) else None

def parse_tagged(line):
    m=re.fullmatch(r'@([0-9A-Fa-f]{4}) (.+)',line)
    return (m[1].upper(),m[2]) if m else (None,line)

def parse_diag(line):
    if len(line)>191:return None
    parts=line.split(' ')
    if len(parts)<5 or parts[0]!='D' or len(parts[1])!=1:return None
    row={'group':parts[1]}
    for token in parts[2:]:
        key,sep,value=token.partition('=')
        if not sep or not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_]*',key) or key in row:return None
        if value=='NA':row[key]=None
        elif re.fullmatch(r'[0-9]{1,20}',value):row[key]=int(value)
        else:return None
    if any(row.get(k) is None for k in ('ep','n','g')):return None
    return row

def validate_status(fields):
    if fields.get('protocol')!='8' or not all(k in fields for k in ('model','fw','mode','p','m','d')):
        raise RuntimeError('Rev.8専用Manager：プロトコル不一致またはSTATUS不完全')
