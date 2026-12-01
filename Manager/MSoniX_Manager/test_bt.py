import unittest
from unittest.mock import Mock, patch
from vgm_manager import App

class Bluetooth(unittest.TestCase):
    def test_status(self):
        app=App.__new__(App); app.events=Mock(); ser=object()
        app.command=Mock(return_value=['BTSTATUS state=2 mac=AA:BB:CC:DD:EE:FF','OK BTSTATUS'])
        fields=app.bt_status(ser)
        self.assertEqual(fields['state'],'2')
        app.events.put.assert_called_once_with(('bt',(ser,fields)))
    def test_connect_wait_and_save(self):
        app=App.__new__(App); ser=object(); mac='AA:BB:CC:DD:EE:FF'
        app.get_session=Mock(return_value=ser); app.command=Mock(); app.cleanup_temp=Mock(); app.events=Mock()
        app.bt_status=Mock(side_effect=[{'state':'0'},{'state':'1'},{'state':'2','mac':'00:00:00:00:00:00'},{'state':'2','mac':mac},{'state':'2','mac':mac}])
        with patch('vgm_manager.time.sleep'): app.bt_connect('COM5',mac,True)
        app.command.assert_any_call(ser,'BTSAVE','OK BTSAVE')
        app.events.put.assert_called_with(('bt_connected',(ser,mac)))
