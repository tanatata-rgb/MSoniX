"""Offline tests for Rev.6.3. Optional: supply the three -p600 VGM files."""
import itertools
import pathlib
import struct
import sys
import unittest
from vgm_loop import (RATE, parse, u32, stop_candidates, make_loop_timed,
                      make_loop, _wait)
from vgm_chips import optimize_chips


def wait(n):
    out = bytearray()
    while n:
        part = min(n, 65535)
        out.extend(struct.pack('<BH', 0x61, part))
        n -= part
    return bytes(out)


def make_vgm(writes, total):
    header = bytearray(0x100)
    header[:4] = b'Vgm '
    for p, v in [(8, 0x170),(0x10,3579545),(0x74,1789773),(0x9c,1789773),
                 (0x34,0xcc),(0x18,total)]:
        struct.pack_into('<I',header,p,v)
    body = bytearray(); t = 0
    for at, raw in writes:
        if at >= total: break
        body.extend(wait(at-t)); body.extend(raw); t = at
    body.extend(wait(total-t)); body.append(0x66)
    out = header+body
    struct.pack_into('<I',out,4,len(out)-4)
    return bytes(out)


def simulate_probe(a, cap, probe_cap, stop):
    # Reconstruct a shorter -l1 result from an actual longer conversion.
    # This is not an independent invocation of kss2vgm.
    _, _, events = parse(a)
    measured = stop + probe_cap - (stop+RATE-1)//RATE
    return make_vgm([(t,raw) for t,n,raw in events if not _wait(raw)],measured)


def validate(data, t1, t2):
    start, total, events = parse(data)
    assert total == t2 and u32(data,0x20) == t2-t1
    marker = u32(data,0x1c)+0x1c
    p = start
    for t,n,raw in events:
        if p == marker:
            assert t == t1
            break
        p += len(raw)
    else:
        raise AssertionError('loop marker not on command boundary')


class Tests(unittest.TestCase):
    def test_inverse(self):
        for cap in (2, 600, 3600):
            for k in (0,1,cap-1):
                for r in (0,1,2,RATE-1,RATE):
                    t = k*RATE+r
                    if not 0 < t < cap*RATE-1: continue
                    s = t + cap - (t+RATE-1)//RATE
                    if s >= cap*RATE: continue
                    self.assertIn(t, stop_candidates(s,cap,True))
        self.assertEqual(stop_candidates(RATE+599,600,True),(RATE,RATE+1))

    def fake(self,padded=True):
        # Each musical iteration has intentionally different register data.
        stops = (50000, 90000, 130000)
        writes = [(0,b'\x51\x20\x10'),(49700,b'\x51\x30\x01'),
                  (50200,b'\x51\x30\x02'),(89900,b'\x51\x30\x03'),
                  (90000,b'\x51\x30\x04'),(90200,b'\x51\x30\x05'),
                  (129900,b'\x51\x30\x06')]
        def gen(t,cap):
            return make_vgm(writes,t+cap-(t+RATE-1)//RATE if padded else t)
        return stops, [gen(t,3600) for t in stops], gen(stops[0],3)

    def test_padded_nonidentical(self):
        stops, data, probe = self.fake()
        with self.assertRaises(ValueError): make_loop(*data)
        out, diag = make_loop_timed(*data,probe,3600,3)
        self.assertEqual(diag['mode'],'padded')
        self.assertEqual(diag['stops'],stops)
        validate(out,*stops[:2])
        self.assertNotIn((90000,0,b'\x51\x30\x04'),parse(out)[2])
        opt,disabled = optimize_chips(out)
        self.assertEqual(set(disabled),{'PSG','SCC'})
        validate(opt,*stops[:2])

    def test_direct(self):
        stops,data,probe = self.fake(False)
        out,diag = make_loop_timed(*data,probe,3600,3)
        self.assertEqual(diag['mode'],'direct')
        validate(out,*stops[:2])

    def test_paro05_timing_model(self):
        # Screenshot totals at -p3600. Synthetic writes and probe, not actual PARO05.
        stops = (1999710, 3970011, 5940346)
        writes = [(0,b'\x51\x20\x10'), (stops[0]+100,b'\x51\x30\x01'),
                  (stops[1]+100,b'\x51\x30\x02')]
        def gen(t,cap):
            return make_vgm(writes,t+cap-(t+RATE-1)//RATE)
        data = [gen(t,3600) for t in stops]
        self.assertEqual([u32(b,0x18) for b in data], [2003264,3973520,5943811])
        out,diag = make_loop_timed(*data,gen(stops[0],47),3600,47)
        self.assertEqual(diag['periods'],(1970301,1970335))
        validate(out,*stops[:2])
        validate(optimize_chips(out)[0],*stops[:2])
        with self.assertRaisesRegex(ValueError,'周期が不安定'):
            make_loop_timed(data[0],data[1],gen(stops[2]+100,3600),gen(stops[0],47),3600,47)

    def test_reject_no_loop(self):
        _,data,probe = self.fake()
        with self.assertRaises(ValueError):
            make_loop_timed(data[0],data[0],data[0],probe,3600,3)

    def test_reject_inconsistent_probe(self):
        _,data,probe = self.fake()
        with self.assertRaises(ValueError):
            make_loop_timed(*data,make_vgm([],50001),3600,3)


def real_files(paths):
    data = [pathlib.Path(p).read_bytes() for p in paths]
    cap = 600
    first = u32(data[0],0x18)
    stops = [stop_candidates(u32(b,0x18),cap,True) for b in data]
    probe_cap = (first+RATE-1)//RATE+1
    probe = simulate_probe(data[0],cap,probe_cap,stops[0][0])
    out,diag = make_loop_timed(*data,probe,cap,probe_cap)
    validate(out,*diag['stops'][:2]); validate(optimize_chips(out)[0],*diag['stops'][:2])
    print('Recorded VGM / simulated shorter probe:',diag, 'bytes:',len(out))
    return out


if __name__ == '__main__':
    if len(sys.argv)==4:
        real_files(sys.argv[1:])
    else:
        unittest.main()
