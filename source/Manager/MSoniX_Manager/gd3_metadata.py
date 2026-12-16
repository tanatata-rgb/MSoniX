"""GD3 v1.00 の読み書き。演奏データは変更しない。"""
import gzip
import json
import struct
from mgs_metadata import read_mgs_header

FIELDS = ('title','title_jp','game','game_jp','system','system_jp','author','author_jp','date','creator','notes')

def read_tag(data):
    if len(data)<64 or data[:4]!=b'Vgm ': raise ValueError('VGM header')
    offset=struct.unpack_from('<I',data,20)[0]
    if not offset: return {}
    p=offset+20
    if data[p:p+4]!=b'Gd3 ' or p+12>len(data): raise ValueError('GD3 header')
    version,n=struct.unpack_from('<II',data,p+4)
    if version!=256 or n%2 or p+12+n>len(data): raise ValueError('GD3 size/version')
    parts=data[p+12:p+12+n].decode('utf-16le').split('\0')
    if len(parts)!=12 or parts[-1]: raise ValueError('GD3 fields')
    return dict(zip(FIELDS,parts))

def add_mgs_tag(data, path):
    if read_tag(data): return data
    version,notes=read_mgs_header(path)
    if not version or not notes: return data
    title=notes.splitlines()[0]
    fields={'title_jp' if any(ord(c)>127 for c in title) else 'title':title,'system':'MSX','system_jp':'MSX','notes':notes}
    payload=('\0'.join(fields.get(k,'') for k in FIELDS)+'\0').encode('utf-16le')
    if len(payload)>8192: raise ValueError('GD3 exceeds ESP32 limit')
    out=bytearray(data)
    struct.pack_into('<I',out,20,len(out)-20)
    out.extend(b'Gd3 '+struct.pack('<II',256,len(payload))+payload)
    struct.pack_into('<I',out,4,len(out)-4)
    return bytes(out)

def display(tag):
    if not tag or tag.get('status','ok')!='ok': return '', ''
    title=tag.get('title_jp') or tag.get('title','')
    detail='\n'.join(f'{label}: {tag[k]}' for k,label in zip(FIELDS,('曲名','曲名 (JP)','ゲーム','ゲーム (JP)','機種','機種 (JP)','作者','作者 (JP)','日付','作成者','コメント')) if tag.get(k))
    return title,detail

def read_file(path):
    try:
        data=path.read_bytes()
        if path.suffix.lower()=='.vgz': data=gzip.decompress(data)
        return display(read_tag(data))
    except (OSError,ValueError,EOFError): return '', ''

def parse_line(line):
    try:
        tag=json.loads(line.split(' ',1)[1])
        if not isinstance(tag,dict) or not isinstance(tag.get('file'),str) or tag.get('status') not in ('ok','none','error'): return None
        if any(not isinstance(tag.get(k,''),str) for k in FIELDS): return None
        return tag
    except (ValueError,IndexError): return None
