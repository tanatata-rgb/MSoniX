import unittest
from mgs_metadata import parse_mgs_header

class MetadataTests(unittest.TestCase):
    def test_japanese(self):
        self.assertEqual(parse_mgs_header(b'MGS313\r\n'+ '曲名\r\n作者'.encode('cp932')+b'\r\n\x1a\xff'), ('MGS313','曲名\n作者'))
    def test_invalid(self):
        for data in (b'MGS313\nabc', b'other\x1a', b''):
            self.assertEqual(parse_mgs_header(data), ('',''))
    def test_replacement(self):
        self.assertEqual(parse_mgs_header(b'MGS300\nabc\x81\x1a'), ('MGS300','abc\ufffd'))
