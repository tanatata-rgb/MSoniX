import queue
import unittest
from vgm_manager import App
from test_transfer import Fake


class Rejected(Fake):
    def __init__(self, reply):
        super().__init__(2048, True)
        self.reply = reply

    def start_request(self, cmd):
        self.request_id = '0001'
        self.lines.append(self.reply)
        return 0


class TransferDiagnostics(unittest.TestCase):
    def app(self):
        a = App.__new__(App)
        a.events = queue.Queue()
        return a

    def test_explicit_preflight_rejections(self):
        for code in ('SPACE', 'ARG', 'BUSY', 'OPEN', 'FS'):
            with self.subTest(code=code):
                a = self.app()
                s = Rejected('ERR PUTACK '+code)
                s.read_error = None
                with self.assertRaisesRegex(RuntimeError, 'ERR PUTACK '+code):
                    a.transfer_data(s, 'test.vgz', bytes(2048), 0, True)
                self.assertIsNone(s.read_error)
                self.assertIsNone(s.request_id)
                self.assertEqual(s.total, 0)

    def test_uncertain_preflight_error(self):
        a = self.app()
        s = Rejected('ERR PUTACK INTERNAL')
        with self.assertRaisesRegex(RuntimeError, 'READY待ち'):
            a.transfer_data(s, 'test.vgz', bytes(2048), 0, True)
        self.assertIn('再起動', s.read_error)
        self.assertEqual(s.total, 0)

    def test_malformed_ready(self):
        a = self.app()
        s = Rejected('READY ACK 10240')
        with self.assertRaisesRegex(RuntimeError, '転送開始応答不一致'):
            a.transfer_data(s, 'test.vgz', bytes(2048), 0, True)
        self.assertIn('再起動', s.read_error)
        self.assertEqual(s.total, 0)

    def test_ack_mismatch_reports_phase_and_bytes(self):
        a = self.app()
        s = Fake(2048, True, True)
        with self.assertRaisesRegex(RuntimeError, 'ACK 1024 待ち'):
            a.transfer_data(s, 'test.vgz', bytes(2048), 0, True)
        self.assertIn('ACK 1025', s.read_error)
        self.assertIn('送信済み 1,024/2,048', s.read_error)
        self.assertEqual(s.total, 1024)

    def test_header_timeout_requires_restart(self):
        class Timeout(Fake):
            def next_response(self, timeout):
                raise TimeoutError('test timeout')
        a = self.app()
        s = Timeout(2048, True)
        with self.assertRaisesRegex(RuntimeError, 'READY待ち'):
            a.transfer_data(s, 'test.vgz', bytes(2048), 0, True)
        self.assertEqual(s.total, 0)
        self.assertIn('再起動', s.read_error)

if __name__ == '__main__': unittest.main()
