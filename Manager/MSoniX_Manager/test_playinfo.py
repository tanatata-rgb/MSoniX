import unittest, threading, queue, time
from collections import deque
from vgm_manager import PortSession, parse_playinfo
from rev8_protocol import parse_track,parse_diag,validate_status
from diagnostics import derive,FIELDS

PREFIX='P 0001 0000000F 1 0F 000002F8 00000002 80 2 00000 00000 00 '
class Telemetry(unittest.TestCase):
    def test_parse(self):
        frame=PREFIX+''.join(f'{i:04X}' for i in range(17))
        self.assertEqual(len(frame)+1,128)
        x=parse_playinfo(frame)
        self.assertEqual(x[1:5],(1,760,2,tuple(range(17))))
        self.assertEqual((x.gen,x.volume,x.repeat,x.solo),(15,80,2,0))
        self.assertIsNone(parse_playinfo('PLAYINFO 1 760 2 '+'0000'*17))
        self.assertIsNone(parse_playinfo(PREFIX+'1234'))
        self.assertIsNone(parse_playinfo(frame.replace('00000 00000','20000 00000')))
        self.assertIsNotNone(parse_playinfo(frame+' FUTURE=1'))
    def test_track_diag(self):
        self.assertEqual(parse_track('TRACK 0000000F A.vgz 12'),(15,'A.vgz',12))
        self.assertEqual(parse_track('TRACK 00000000 - 0'),(0,None,0))
        self.assertIsNone(parse_track('TRACK 00000000 A.vgz 12'))
        self.assertIsNone(parse_track('TRACK 0000000F ../A.vgz 12'))
        d=parse_diag('D A ep=1 n=2 g=15 frames=256 blocks=2 sum_us=8000 max_us=5000 miss=0')
        v=derive(d);self.assertEqual(v['avg64'],1000);self.assertEqual(v['max64'],1250)
        self.assertAlmostEqual(v['load'],68.90625)
        self.assertIsNone(parse_diag('D A ep=1 n=2 g=15 ep=2'))
        self.assertNotIn('load',derive(parse_diag('D A ep=1 n=2 g=15 frames=256 blocks=0 sum_us=0 max_us=0')))
        self.assertEqual(sum(map(len,FIELDS.values())),51)
    def test_status(self):
        with self.assertRaises(RuntimeError):validate_status({'fw':'Rev7.4'})
        validate_status(dict(protocol='8',model='ESP32',fw='Rev8.0a',mode='PLAYER',p='1',m='1',d='1'))
    def test_isolation(self):
        s=PortSession.__new__(PortSession);s.closing=threading.Event();s.responses=queue.Queue();s.telemetry=None;s.telemetry_rx=0;s.telemetry_bad=0;s.telemetry_batch=0
        s.bytes_rx=0;s.request_id='002A';s.track=None;s.track_tags={};s.track_lock=threading.Lock();s.diag_lock=threading.Lock();s.diag_rows=deque();s.raw_diag=deque();s.read_error=None
        log=[];s.rx_callback=log.append
        frame=(PREFIX+'0001'*17+'\n').encode()
        chunks=iter([frame*300+b'P broken\n@0029 OK M\nTRACK 0000000F A.vgz 12\nD M ep=1 n=2 g=15 heap_free=123\n@002A FS total=100 used=20\n@002A OK LI',b'ST\n'])
        class Serial:
            in_waiting=65536
            def read(self,size):
                try:return next(chunks)
                except StopIteration:s.closing.set();return b''
        s.serial=Serial();s._read_loop()
        self.assertEqual(s.responses.qsize(),2);self.assertEqual(s.next_response(.1),'FS total=100 used=20');self.assertEqual(s.next_response(.1),'OK LIST')
        self.assertEqual(s.telemetry.peaks,(1,)*17);self.assertEqual(s.track,(15,'A.vgz',12));self.assertEqual(s.diag_rows[0][1]['heap_free'],123)
        self.assertEqual((s.telemetry_rx,s.telemetry_bad,s.telemetry_batch),(301,1,299))
        self.assertTrue(any('遅延応答' in l for l in log))
    def test_id_isolation_at_dequeue(self):
        s=PortSession.__new__(PortSession);s.responses=queue.Queue();s.read_error=None;s.request_id='0002'
        s.responses.put(('0001','OK OLD'));s.responses.put(('0002','OK M'))
        self.assertEqual(s.next_response(.1),'OK M')
