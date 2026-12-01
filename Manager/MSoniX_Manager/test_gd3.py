import unittest, tempfile, pathlib, struct, gzip
from gd3_metadata import *
class GD3(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/'x.mgs'; p.write_bytes('MGS313\r\n曲名\r\n作者'.encode('cp932')+b'\x1a')
            b=bytearray(65); b[:4]=b'Vgm '; b[-1]=0x66; struct.pack_into('<I',b,4,61)
            a=add_mgs_tag(bytes(b),p)
            self.assertEqual(read_tag(a)['title_jp'],'曲名')
            self.assertEqual(read_tag(a)['notes'],'曲名\n作者')
            self.assertEqual(a[24:65],b[24:65]); self.assertEqual(add_mgs_tag(a,p),a)
            q=p.with_suffix('.vgz'); q.write_bytes(gzip.compress(a)); self.assertEqual(read_file(q)[0],'曲名')
    def test_invalid(self):
        self.assertIsNone(parse_line('GD3 {bad'))
        self.assertEqual(display(parse_line('GD3 {"file":"a.vgz","status":"none"}')),('',''))
        with self.assertRaises(ValueError): read_tag(b'bad')
