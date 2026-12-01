import unittest, threading, queue
from vgm_manager import PortSession, parse_playinfo
class Telemetry(unittest.TestCase):
    def test_parse(self):
        x=parse_playinfo('PLAYINFO 1 760 2 '+''.join(f'{i:04X}' for i in range(17)))
        self.assertEqual(x[1:],(1,760,2,tuple(range(17))))
        self.assertIsNone(parse_playinfo('PLAYINFO 1 760 2 1234'))
    def test_isolation(self):
        s=PortSession.__new__(PortSession); s.closing=threading.Event(); s.responses=queue.Queue(); s.telemetry=None; s.telemetry_rx=0; s.telemetry_bad=0; s.telemetry_batch=0
        s.binary_remaining=0; s.binary_data=bytearray(); s.binary_ready=threading.Event()
        log=[]; s.rx_callback=log.append
        lines=iter([ (b'PLAYINFO 1 1 0 '+b'0001'*17+b'\n')*300+b'PLAYINFO broken\nFS total=100 used=20\nOK LI', b'ST\n'])
        class Serial:
            in_waiting=65536
            def read(self, size):
                try: return next(lines)
                except StopIteration: s.closing.set(); return b''
        s.serial=Serial(); s._read_loop()
        self.assertEqual(s.responses.qsize(),2); self.assertEqual(len(log),2); self.assertEqual(s.telemetry[4],(1,)*17)

        self.assertEqual(s.telemetry_rx,301); self.assertEqual(s.telemetry_bad,1); self.assertEqual(s.telemetry_batch,299)
