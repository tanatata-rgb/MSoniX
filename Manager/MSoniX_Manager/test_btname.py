import unittest
from unittest.mock import Mock, patch
from vgm_manager import App

class BTName(unittest.TestCase):
    def test_caps(self):
        self.assertTrue(App.has_btname({'model':'ESP32','fw':'Rev8.0a','btname':'1'}))
        self.assertFalse(App.has_btname({'model':'RP2350','fw':'Rev7.1'}))
        self.assertFalse(App.has_btname({'model':'ESP32','fw':'BT-Lite06A4a'}))
    def test_validation(self):
        self.assertEqual(App.validate_btname('  Willful T3 '),'Willful T3')
        for name in ('', 'a\nb', 'あ'*33):
            with self.assertRaises(ValueError): App.validate_btname(name)
    def test_reboot(self):
        app=App.__new__(App); old=Mock(); new=Mock()
        old.capabilities=new.capabilities={'model':'ESP32','fw':'Rev8.0a','btname':'1'}
        app.get_session=Mock(side_effect=[old,new]); app.command=Mock(); app.events=Mock()
        app.cleanup_temp=Mock(); app.read_btname=Mock(return_value='Willful T3'); app.list_remote=Mock()
        with patch('vgm_manager.time.sleep'): app.set_btname('COM5','Willful T3')
        app.command.assert_any_call(old,'BTNAME Willful T3','OK BTNAME REBOOT')
        old.close.assert_called_once(); app.events.put.assert_any_call(('btname_saved',(new,'Willful T3')))

    def test_history_from_device(self):
        app=App.__new__(App); app.config={}; app.save_config=Mock()
        app.remember_btname('Willful T3'); app.remember_btname('400-SP069')
        app.remember_btname('Willful T3')
        self.assertEqual(app.config['btname_history'], ['400-SP069','Willful T3'])
        self.assertEqual(app.save_config.call_count, 2)

    def test_raw_routes(self):
        app=App.__new__(App); ser=Mock()
        ser.capabilities={'model':'ESP32','fw':'Rev8.0a','btname':'1'}
        app.get_session=Mock(return_value=ser); app.monitor_event=Mock()
        app.events=Mock(); app.log=Mock(); app.read_btname=Mock(); app.set_btname=Mock()
        app.raw('COM5','BTNAME?'); app.read_btname.assert_called_once_with(ser)
        app.raw('COM5','BTNAME Willful T3'); app.set_btname.assert_called_once_with('COM5','Willful T3')
        ser.serial.write.assert_not_called()

    def test_boot_recovery(self):
        app=App.__new__(App); ser=Mock(); app.session=ser; ser.ready_count=2
        app.events=Mock(); app.command=Mock(side_effect=[['STATUS protocol=8 model=ESP32 fw=Rev8.0a mode=PLAYER p=1 m=1 d=1 btname=1','OK STATUS'], ['OK PLAYINFO ON']])
        app.read_btname=Mock(); app.list_remote=Mock()
        app.recover_btname_boot('COM5',ser)
        app.command.assert_any_call(ser,'PLAYINFO ON 200','OK PLAYINFO ON')
        self.assertEqual(ser.ready_handled,2); self.assertTrue(ser.playinfo_supported)
        app.list_remote.assert_called_once_with('COM5')
