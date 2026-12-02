import unittest,time
from types import SimpleNamespace
from queue import Queue
from vgm_manager import App,parse_playinfo
from rev8_protocol import parse_track

class StateSync(unittest.TestCase):
    def setup_app(self,running=True):
        app=App.__new__(App)
        sample=parse_playinfo(f'P 0001 0000000F {int(running)} 0{7 if running else 1} 000003E8 00000000 80 0 00000 00000 00 '+'0000'*17)
        ser=SimpleNamespace(capabilities={'p':'1','gd3':'1'},telemetry=sample,track=None,list_pending=False)
        app.session=ser;app.get_session=lambda port:ser;app.events=Queue();app.log=lambda msg:None
        return app,ser
    def test_track(self):
        self.assertEqual(parse_track('TRACK 00000001 A.vgz 12'),(1,'A.vgz',12))
    def test_running_list_deferred(self):
        app,ser=self.setup_app();calls=[]
        def command(s,c,ok,timeout=8):calls.append(c);return ['STATUS playing=1','OK STATUS']
        app.command=command;app.list_remote('COM5')
        self.assertEqual(calls,['STATUS']);self.assertTrue(ser.list_pending)
    def test_unknown_generation_queries_once(self):
        app,ser=self.setup_app();calls=[]
        def command(s,c,ok,timeout=8):calls.append(c);s.track=(15,'A.vgz',12);return ['TRACK 0000000F A.vgz 12','OK TRACK?']
        app.command=command;app.sync_state('COM5',ser);app.sync_state('COM5',ser)
        self.assertEqual(calls,['TRACK?'])
    def test_deferred_stop(self):
        app,ser=self.setup_app(False);ser.track=(15,'A.vgz',12);ser.list_pending=True;calls=[];app.list_remote=lambda p:calls.append(p)
        app.sync_state('COM5',ser);self.assertEqual(calls,['COM5'])
