import unittest
from types import SimpleNamespace
from queue import Queue
from vgm_manager import App

class UploadOrder(unittest.TestCase):
    def run_case(self, gd3, fail=None, playing=False):
        app = App.__new__(App)
        ser = SimpleNamespace(capabilities={'gd3': gd3})
        app.get_session = lambda port: ser
        app.events = Queue()
        app.log = lambda msg: None
        app.is_temp = lambda name: False
        calls = []
        def command(session, cmd, success, timeout=8):
            calls.append((cmd, success))
            if cmd == fail: raise RuntimeError('test failure')
            if cmd == 'STATUS': return ['STATUS playing='+str(int(playing)), success]
            return [success]
        app.command = command
        app.finish_upload('COM5', ser, 'test.vgz')
        return calls, list(app.events.queue)

    def test_esp(self):
        calls, events = self.run_case('1')
        self.assertEqual(calls, [('LIST','OK LIST'), ('STATUS','OK STATUS'), ('GD3LIST','OK GD3LIST'), ('SELECT test.vgz','OK SELECT PLAY')])
        self.assertIn(('active','test.vgz'), events)

    def test_rp(self):
        calls, _ = self.run_case('0')
        self.assertEqual(calls, [('LIST','OK LIST'), ('SELECT test.vgz','OK SELECT PLAY')])

    def test_failures(self):
        for fail in ('LIST','STATUS','GD3LIST'):
            calls, events = self.run_case('1', fail)
            self.assertEqual(calls[-1][0], fail)
            self.assertTrue(any(k == 'error' for k,v in events))
        calls, _ = self.run_case('1', playing=True)
        self.assertEqual(calls[-1][0], 'STATUS')

if __name__ == '__main__': unittest.main()
