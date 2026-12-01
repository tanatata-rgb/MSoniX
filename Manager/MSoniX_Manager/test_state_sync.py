import unittest, time
from types import SimpleNamespace
from queue import Queue
from vgm_manager import App, parse_active_info

class StateSync(unittest.TestCase):
    def setup_app(self, running=True):
        app=App.__new__(App)
        ser=SimpleNamespace(capabilities={'playinfo':'1','gd3':'1'}, telemetry=(time.monotonic(),int(running),1000,0,()), pending_track_tag={'file':'A.vgz','status':'ok','title':'A'}, list_pending=False)
        app.session=ser; app.get_session=lambda port:ser; app.events=Queue(); app.log=lambda msg:None
        return app,ser
    def test_info(self):
        self.assertEqual(parse_active_info('INFO source=uploaded size=12 active=/A.vgz fs=OK'),'A.vgz')
        self.assertIsNone(parse_active_info('INFO source=none size=0 active=none fs=OK'))
    def test_running_list_deferred(self):
        app,ser=self.setup_app(); calls=[]
        def command(s,c,ok,timeout=8):
            calls.append(c); return ['STATUS playing=1','OK STATUS']
        app.command=command; app.list_remote('COM5')
        self.assertEqual(calls,['STATUS']); self.assertTrue(ser.list_pending)
    def test_sync_tag(self):
        app,ser=self.setup_app(); app.command=lambda *a,**k:['INFO source=uploaded size=12 active=/A.vgz fs=OK']
        app.sync_state('COM5',ser)
        self.assertEqual(app.events.get()[0],'gd3'); self.assertEqual(app.events.get(),('sync_active',(ser,'A.vgz')))
    def test_deferred_stop(self):
        app,ser=self.setup_app(False); ser.list_pending=True; calls=[]; app.list_remote=lambda p:calls.append(p)
        app.sync_state('COM5',ser); self.assertEqual(calls,['COM5'])
