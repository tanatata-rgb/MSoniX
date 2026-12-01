"""Remove only provably silent MSoniX-supported chips from a VGM.

kss2vgm writes initialization registers even for unused chips. A write alone
is not evidence of sound. Keep a chip if any write could activate its output,
including in the loop body. Do not alter the timing or any active chip writes.
"""
import struct

CHIPS = {0x51: ('OPLL', 0x10, 0x100),
         0xa0: ('PSG', 0x74, 0x151),
         0xd2: ('SCC', 0x9c, 0x161)}


def u32(b, p):
    return struct.unpack_from('<I', b, p)[0]


def commands(data, start, limit):
    """Yield complete command boundaries, including the end marker."""
    p = start
    while p < limit:
        c = data[p]
        if c in (0x51, 0xa0, 0x61): n = 3
        elif c == 0xd2: n = 4
        elif c in (0x62, 0x63, 0x66) or 0x70 <= c <= 0x7f: n = 1
        else: raise ValueError(f'未対応VGMコマンド 0x{c:02x} @0x{p:x}')
        if p+n > limit: raise ValueError('VGMコマンドが途中で終了')
        yield p, c, n
        p += n
        if c == 0x66: return
    raise ValueError('VGM終端コマンドなし')


def can_sound(data, p, c):
    if c == 0x51:
        r, v = data[p+1:p+3]
        # emu2413 mirrors 0x29..0x2f to 0x20..0x26. Retain test mode and any
        # percussion trigger conservatively. Rhythm mode alone is not a key-on.
        return ((0x20 <= r <= 0x2f and bool(v & 0x10)) or
                (r == 0x0e and bool(v & 0x1f)) or
                (r == 0x0f and bool(v)) or r >= 0x40)
    if c == 0xa0:
        r, v = data[p+1:p+3]
        # Bit 4 selects the envelope; a zero fixed volume alone is not enough.
        return (r >= 0x10 or (8 <= r <= 10 and bool(v & 0x1f)))
    port, r, v = data[p+1:p+4]
    # Match sccWrite(): port 2 is volume; port 0 can address raw registers.
    return (port > 5 or (port == 2 and r < 5 and bool(v & 0x0f)) or
            (port == 0 and 0xd0 <= r <= 0xd4 and bool(v & 0x0f)))


def optimize_chips(data):
    """Return (VGM, disabled names). Raises on an unsupported/ambiguous stream.

    Remove the silent chip's writes as well as its clock so the VGM stays
    self-consistent. Preserve all waits, active writes and trailing metadata.
    Relocate loop, GD3 and EOF offsets when bytes are removed.
    """
    if len(data) < 0x40 or data[:4] != b'Vgm ':
        raise ValueError('VGMヘッダ不正')
    version = u32(data, 8)
    start = 0x34 + u32(data, 0x34) if version >= 0x150 and u32(data, 0x34) else 0x40
    eof = 4 + u32(data, 4) if u32(data, 4) else len(data)
    loop = 0x1c + u32(data, 0x1c) if u32(data, 0x1c) else None
    gd3 = 0x14 + u32(data, 0x14) if u32(data, 0x14) else None
    if not 0x40 <= start < eof <= len(data): raise ValueError('VGMオフセット不正')
    if gd3 is not None and not start <= gd3 < eof: raise ValueError('GD3オフセット不正')
    active = set()
    loop_ok = loop is None
    end = None
    for p, c, n in commands(data, start, gd3 if gd3 is not None else eof):
        if p == loop and c != 0x66: loop_ok = True
        if c in CHIPS and c not in active and can_sound(data, p, c): active.add(c)
        if c == 0x66: end = p+n
    if not loop_ok: raise ValueError('ループがコマンド境界にない')
    # Only clear fields defined by this VGM version and present in the header.
    disabled = {c for c, (_, off, ver) in CHIPS.items()
                if c not in active and version >= ver and off+4 <= start}
    if not disabled: return data, ()
    header = bytearray(data[:start]); body = bytearray(); new_loop = None
    for p, c, n in commands(data, start, end):
        if p == loop: new_loop = start + len(body)
        if c not in disabled: body.extend(data[p:p+n])
    removed = end-start-len(body)
    if new_loop is not None:
        if new_loop >= start+len(body)-1: raise ValueError('空のループ')
        struct.pack_into('<I', header, 0x1c, new_loop-0x1c)
    if gd3 is not None: struct.pack_into('<I', header, 0x14, gd3-removed-0x14)
    struct.pack_into('<I', header, 4, eof-removed-4)
    for c in disabled: struct.pack_into('<I', header, CHIPS[c][1], 0)
    return bytes(header+body+data[end:]), tuple(name for c,(name,_,_) in CHIPS.items() if c in disabled)
