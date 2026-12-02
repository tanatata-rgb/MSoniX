import unittest, queue, time
from vgm_manager import App
class Fake:
    def __init__(self, size, ack, wrong=False):
        self.serial=self; self.size=size; self.ack=ack; self.wrong=wrong; self.total=0; self.lines=[]; self.blocks=[]
    def write(self,b):
        if b.startswith((b'@0001 PUT ',b'@0001 PUTACK ')):
            self.lines.append('READY ACK 1024' if self.ack else 'READY')
        else:
            assert not self.lines, 'next block before ACK'
            self.blocks.append(len(b)); self.total+=len(b)
            if self.total==self.size: self.lines.append('OK SAVED')
            elif self.ack: self.lines.append(f'ACK {self.total+int(self.wrong)}')
        return len(b)
    def start_request(self,cmd):
        self.request_id='0001';self.write(('@0001 '+cmd+'\n').encode());return time.monotonic()
    def discard_responses(self): self.lines.clear()
    def next_response(self,timeout): return self.lines.pop(0)
    def flush(self): pass
class Transfer(unittest.TestCase):
    def test_sizes(self):
        for size in (18,1024,1025,99673):
            for ack in (True,False):
                app=App.__new__(App); app.events=queue.Queue(); ser=Fake(size,ack)
                app.transfer_data(ser,'test.vgz',bytes(size),0,ack)
                self.assertEqual(ser.total,size); self.assertLessEqual(max(ser.blocks),1024 if ack else 512)
    def test_bad_ack(self):
        app=App.__new__(App); app.events=queue.Queue(); ser=Fake(2048,True,True)
        with self.assertRaises(RuntimeError): app.transfer_data(ser,'test.vgz',bytes(2048),0,True)
        self.assertEqual(ser.total,1024)
