"""Offline source/frozen check with a deterministic register-stream fixture."""
import json
import pathlib
import struct
import sys
import traceback


def fixture():
    header = bytearray(256)
    header[:4] = b'Vgm '
    for offset, value in ((8, 0x170), (0x34, 0xCC), (0x18, 180 * 44100)):
        struct.pack_into('<I', header, offset, value)
    body = bytearray(b'\xa0\x07\x3e\xa0\x08\x0f')
    pattern = [71, 119, 81, 49, 65, 156, 104, 83, 72, 61, 97, 93, 161, 59, 191, 113, 67]
    for i in range(360):
        body.extend((0xa0, 0, pattern[i % len(pattern)]))
        body.extend(struct.pack('<BH', 0x61, 22050))
    body.append(0x66)
    data = header + body
    struct.pack_into('<I', data, 4, len(data) - 4)
    return bytes(data)


def check(destination):
    report = {'python': sys.version, 'frozen': bool(getattr(sys, 'frozen', False))}
    try:
        from vgm_state_loop import make_loop_state, np
        from vgm_send import inspect_vgm

        data, result = make_loop_state(fixture())
        total, marker, period = inspect_vgm(data)
        if marker is None or period != result['period'] or total - period != result['begin']:
            raise RuntimeError('Unexpected VGM loop header')
        report.update(ok=True, numpy=np.__version__, total=total, begin=int(result['begin']),
                      period=int(result['period']), score=result['score'], elapsed=result['elapsed'])
    except Exception:
        report.update(ok=False, error=traceback.format_exc())
    pathlib.Path(destination).write_text(json.dumps(report, indent=2), encoding='utf-8')
    return 0 if report['ok'] else 1
