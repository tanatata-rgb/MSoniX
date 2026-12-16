"""Detect a standard VGM loop from three deterministic kss2vgm -lN runs."""
import struct
from statistics import median_low

RATE = 44100
# kss2vgm stops at a sample count, which need not coincide with a register write.
END_TOLERANCE = 882  # at most one 50 Hz tick
WAIT_TOLERANCE = 2   # sample rounding in corresponding register events


def u32(b, p):
    return struct.unpack_from('<I', b, p)[0]


def parse(b):
    if len(b) < 0x40 or b[:4] != b'Vgm ':
        raise ValueError('Not VGM')
    start = 0x34 + u32(b, 0x34) if u32(b, 0x34) else 0x40
    if not 0x40 <= start < len(b):
        raise ValueError('Invalid VGM data offset')
    p = start
    t = 0
    events = []
    while p < len(b):
        c = b[p]; q = p; p += 1; n = 0
        if c in (0x51, 0xa0): p += 2
        elif c == 0xd2: p += 3
        elif c == 0x61: n = int.from_bytes(b[p:p+2], 'little'); p += 2
        elif c in (0x62, 0x63): n = 735 if c == 0x62 else 882
        elif 0x70 <= c <= 0x7f: n = (c & 15) + 1
        elif c == 0x66: break
        else: raise ValueError(f'Unsupported VGM command {c:02x}')
        if p > len(b): raise ValueError('Truncated VGM')
        events.append((t, n, b[q:p])); t += n
    else: raise ValueError('Missing VGM end')
    if t != u32(b, 0x18): raise ValueError('Sample count mismatch')
    return start, t, events


def _wait(raw):
    return raw[0] in (0x61, 0x62, 0x63) or 0x70 <= raw[0] <= 0x7f


def _prefix(short, long):
    """Only the final wait may have been shortened by the converter."""
    if not short or len(short) >= len(long): return False
    if short[:-1] != long[:len(short)-1]: return False
    a, b = short[-1], long[len(short)-1]
    return a == b or (a[0] == b[0] and _wait(a[2]) and _wait(b[2]) and 0 <= a[1] <= b[1])


def _finish(header, body, marker, total, period):
    out = bytearray(header) + body + b'\x66'
    if not 0 < period <= total or not len(header) <= marker < len(out)-1:
        raise ValueError('Invalid loop boundary')
    for p, v in ((4, len(out)-4), (0x14, 0), (0x18, total),
                 (0x1c, marker-0x1c), (0x20, period)):
        struct.pack_into('<I', out, p, v)
    return bytes(out)


def _exact_cut(b, start, events, t1, t2):
    """Preserve the proven Rev.6 sample-exact split when appropriate."""
    body = bytearray(); marker = None
    for t, n, raw in events:
        if marker is None and t == t1: marker = start + len(body)
        if marker is None and t < t1 < t+n:
            body.extend(struct.pack('<BH', 0x61, t1-t))
            marker = start + len(body)
            body.extend(struct.pack('<BH', 0x61, t+n-t1))
        else: body.extend(raw)
    if marker is None: raise ValueError('Loop boundary not found')
    return _finish(b[:start], body, marker, t2, t2-t1)


def make_loop(a, b, c):
    _, t1, e1 = parse(a); start2, t2, e2 = parse(b); start3, t3, e3 = parse(c)
    p1, p2 = t2-t1, t3-t2
    error = '安定したループを検出できません。有限回数を指定してください'
    if min(p1, p2) <= 0 or abs(p1-p2) > END_TOLERANCE or t1+END_TOLERANCE < p1:
        raise ValueError(error)
    if not _prefix(e1, e2) or not _prefix(e2, e3):
        raise ValueError(error + '（変換結果の共通部分が不一致）')
    # Compare register writes, not raw wait bytes. Align a small number of
    # boundary writes: the converter may stop partway through a tick.
    x = [(i,t,r) for i,(t,n,r) in enumerate(e3[len(e1):len(e2)], len(e1)) if not _wait(r)]
    y = [(i,t,r) for i,(t,n,r) in enumerate(e3[len(e2):], len(e2)) if not _wait(r)]
    best = None
    for shift in range(-16, 17):
        xx, yy = x[max(0,shift):], y[max(0,-shift):]
        count = min(len(xx), len(yy))
        if not count or count < .99 * max(len(x), len(y)): continue
        pairs = list(zip(xx[:count], yy[:count]))
        if any(u[2] != v[2] for u,v in pairs): continue
        diffs = [v[1]-u[1] for u,v in pairs]
        period = median_low(diffs)
        if period <= 0 or max(abs(period-p1),abs(period-p2)) > END_TOLERANCE: continue
        if max(abs(d-period) for d in diffs) > WAIT_TOLERANCE: continue
        score = (count, -abs(shift), -abs(period-p1))
        if best is None or score > best[0]: best = (score, xx[0], yy[0], period)
    if best is None: raise ValueError(error + '（レジスタ書き込みの周期が不一致）')
    _, first, second, period = best
    # Keep the previously tested exact split for near-identical stop times.
    if p1 == p2 and abs(period-p1) <= 32:
        return _exact_cut(b, start2, e2, t1, t2)
    # Otherwise use matching command boundaries in the longest conversion.
    # The last wait of -l2 can be short; -l3 supplies its complete duration.
    i, begin, _ = first; j, end, _ = second
    body = bytearray(); marker = None
    for k, (_, _, raw) in enumerate(e3[:j]):
        if k == i: marker = start3 + len(body)
        body.extend(raw)
    if marker is None: raise ValueError(error)
    return _finish(c[:start3], body, marker, end, end-begin)


# kss2vgm 0.1.4 src/kss2vgm.c: main() has a nested seconds/sample loop.
# Once the driver reports the requested loop count, only the inner loop
# breaks. If it remains asserted, one sample is rendered per remaining second.
# Verify this behavior with a second -p value rather than assuming the version.
# https://github.com/digital-sound-antiques/kss2vgm/blob/0.1.4/src/kss2vgm.c
TIMING_TOLERANCE = 44  # just under 1 ms at 44.1 kHz; keep measured boundaries


def stop_candidates(samples, cap, padded):
    """Possible true stop samples for a measured output from -p<cap>.

    Padded mode: samples = stop + cap - ceil(stop / 44100).
    There can be two adjacent answers at an exact integer-second boundary.
    """
    if not 0 < samples < cap * RATE:
        raise ValueError('変換時間上限に到達、または空の変換結果')
    if not padded:
        return (samples,)
    if samples < cap:
        raise ValueError('末尾補正: サンプル数が不正')
    k, r = divmod(samples-cap, RATE-1)
    candidate = k*RATE+r+1
    values = ([k*RATE] if r == 0 and k > 0 else []) + [candidate]
    values = tuple(v for v in values if 0 < v < cap*RATE and
                   v + cap - (v+RATE-1)//RATE == samples)
    if not values:
        raise ValueError('末尾補正: 終了サンプル数を逆算できません')
    return values


def _before(events, end):
    # Ignore wait encoding; compare register bytes and their absolute sample
    # times only within the same prefix of separately generated conversions.
    return [(t, raw) for t, n, raw in events if t < end and not _wait(raw)]


def _cut_times(data, start, events, begin, end):
    """Cut at absolute sample positions, splitting waits without moving writes.

    Commands at begin belong to the loop; commands at end belong to the next
    iteration and are omitted. This also removes converter padding.
    """
    if not 0 <= begin < end:
        raise ValueError('無効なループ区間')
    marker = None
    body = bytearray()
    for t, n, raw in events:
        if t >= end:
            break
        if marker is None and t == begin:
            marker = start+len(body)
        if _wait(raw):
            limit = min(t+n, end)
            if t < begin < limit:
                body.extend(struct.pack('<BH', 0x61, begin-t))
                marker = start+len(body)
                body.extend(struct.pack('<BH', 0x61, limit-begin))
            elif limit != t+n:
                if limit > t:
                    body.extend(struct.pack('<BH', 0x61, limit-t))
            else:
                body.extend(raw)
        else:
            body.extend(raw)
        if t+n >= end:
            break
    if marker is None:
        raise ValueError('ループ開始位置を特定できません')
    out = _finish(data[:start], body, marker, end, end-begin)
    # Validate header, elapsed time, and marker at a command boundary.
    s, total, ev = parse(out)
    p = s
    marker_time = None
    for t, n, raw in ev:
        if p == marker:
            marker_time = t
            break
        p += len(raw)
    if total != end or marker_time != begin:
        raise ValueError('ループ生成後の時刻検証に失敗')
    return out


def make_loop_timed(a, b, c, probe, cap, probe_cap):
    """Construct a loop from the driver's measured stop times.

    a/b/c: -l1/-l2/-l3 with the same cap. probe: -l1 at a smaller cap.
    Return (VGM, diagnostic dict). No comparison between different musical
    iterations is required; only deterministic prefixes of different runs.
    """
    if not 0 < probe_cap < cap:
        raise ValueError('末尾補正: 確認用の変換秒数が不正')
    _, s1, e1 = parse(a)
    start2, s2, e2 = parse(b)
    _, s3, e3 = parse(c)
    _, sp, ep = parse(probe)
    if any(not 0 < s < cap*RATE for s in (s1,s2,s3)) or not 0 < sp < probe_cap*RATE:
        raise ValueError('無限ループ検出: 変換時間上限に到達')
    delta = s1-sp
    if delta == cap-probe_cap:
        padded = True
    elif delta == 0:
        padded = False
    else:
        raise ValueError(f'末尾補正: -p変更時の差が想定外 ({delta} samples)')
    first = set(stop_candidates(s1, cap, padded)) & set(stop_candidates(sp, probe_cap, padded))
    second = stop_candidates(s2, cap, padded)
    third = stop_candidates(s3, cap, padded)
    if not first:
        raise ValueError('末尾補正: 確認変換の終了位置が不一致')
    # Exact-second ambiguity: prefer the most consistent period, then the
    # earlier sample. With this converter the ambiguity is at most 1 sample.
    options = [(x,y,z) for x in sorted(first) for y in second for z in third
               if 0 < x < y < z and abs((y-x)-(z-y)) <= TIMING_TOLERANCE]
    if not options:
        candidates = [(x,y,z) for x in sorted(first) for y in second for z in third
                      if 0 < x < y < z]
        if candidates:
            x,y,z = min(candidates, key=lambda ts: abs(2*ts[1]-ts[0]-ts[2]))
            raise ValueError(f'ループ到達周期が不安定: {y-x:,} / {z-y:,} samples '
                             f'(差 {abs(2*y-x-z)} / 許容 {TIMING_TOLERANCE})')
        raise ValueError('ループ到達時刻が増加しない、またはループなし')
    t1,t2,t3 = min(options, key=lambda ts: (abs(2*ts[1]-ts[0]-ts[2]), ts))
    # Different iterations need not contain identical writes. But the same
    # initial duration in the separate conversions must be reproducible.
    w1 = _before(e1,t1)
    if w1 != _before(ep,t1) or w1 != _before(e2,t1) or w1 != _before(e3,t1):
        raise ValueError('確認変換と元データの共通部分が不一致')
    if _before(e2,t2) != _before(e3,t2):
        raise ValueError('2回版と3回版の共通部分が不一致')
    out = _cut_times(b,start2,e2,t1,t2)
    return out, {'mode': 'padded' if padded else 'direct',
                 'raw': (s1,s2,s3), 'stops': (t1,t2,t3),
                 'periods': (t2-t1,t3-t2), 'ambiguous': len(options)>1}


def make_loop_structure(data):
    """保守的な第3方式: 同一のレジスタ列と時刻間隔が2周期と次周期の冒頭で一致する区間を探す。"""
    start, total, events = parse(data)
    writes = [(t, raw) for t, n, raw in events if not _wait(raw)]
    if len(writes) < 96:
        raise ValueError('構造推定: レジスタ列が短すぎます')
    # 末尾付近の32書き込みを目印に、過去の同一パターンを検索。
    tokens = [(r, writes[i+1][0]-t) for i,(t,r) in enumerate(writes[:-1])]
    anchor = len(tokens)-32
    pattern = tokens[anchor:anchor+32]
    for i in range(anchor-32, -1, -1):
        if tokens[i] != pattern[0] or tokens[i:i+32] != pattern: continue
        period = anchor-i
        j = i-period
        if j < 0 or tokens[j:i] != tokens[i:anchor]: continue
        begin, end = writes[j][0], writes[i][0]
        if end-begin < RATE*2: continue
        return _cut_times(data, start, events, begin, end)
    raise ValueError('構造推定: 反復パターンを検出できません。手動指定を使用してください')
