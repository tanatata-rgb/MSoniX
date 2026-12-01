import unittest
from test_loop import make_vgm
from vgm_loop import RATE, parse, _cut_times, make_loop_structure, u32
class Rev64(unittest.TestCase):
    def test_whole(self):
        b=make_vgm([(0,b'\x51\x10\x20')], RATE)
        start,total,events=parse(b)
        out=_cut_times(b,start,events,0,total)
        self.assertEqual(u32(out,0x20),RATE)
        self.assertEqual(u32(out,0x1c)+0x1c,start)
    def test_structure(self):
        writes=[(i*3000,bytes((0x51,0x10,i%40))) for i in range(160)]
        b=make_vgm(writes,160*3000)
        out=make_loop_structure(b)
        self.assertEqual(u32(out,0x20),120000)
if __name__=='__main__': unittest.main()
