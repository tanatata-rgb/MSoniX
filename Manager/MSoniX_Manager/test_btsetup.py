import unittest
from unittest.mock import Mock, patch
from vgm_manager import App

class SetupTests(unittest.TestCase):
    def test_caps(self):
        self.assertTrue(App.has_btname({'model':'ESP32','fw':'BT-Lite07B','btname':'1'}))
    def test_enter(self):
        a=App.__new__(App); p=Mock(); q=Mock(); p.capabilities={'mode':'PLAYER','btsetup':'1'}
        a.get_session=Mock(return_value=p); a.command=Mock(); a.events=Mock(); a.cleanup_temp=Mock(); a.setup_reconnect=Mock(return_value=q); a.setup_refresh=Mock()
        a.setup_enter('COM5'); a.command.assert_any_call(p,'STOP','OK STOP'); a.command.assert_any_call(p,'PLAYINFO OFF','OK PLAYINFO OFF'); a.command.assert_any_call(p,'BTSETUP','OK BTSETUP REBOOT'); a.setup_refresh.assert_called_once_with(q)
    def test_rows(self):
        a=App.__new__(App); a.events=Mock(); a.command=Mock(side_effect=[['BTDEV AA -50 Willful T3','BTDEV BB -70 -'],['BTHIST AA Willful T3','BTHIST CC Speaker']]); a.setup_refresh(Mock()); a.events.put.assert_any_call(('setup_rows',{'AA':['Willful T3','-50',True],'BB':['-','-70',False],'CC':['Speaker','-',True]}))
    def test_exit(self):
        a=App.__new__(App); p=Mock(); q=Mock(); p.capabilities={'mode':'BTSETUP'}; q.capabilities={'mode':'PLAYER'}; a.get_session=Mock(return_value=p); a.command=Mock(); a.setup_reconnect=Mock(return_value=q); a.read_btname=Mock(return_value='T3'); a.restore_btname_session=Mock(); a.list_remote=Mock(); a.events=Mock(); a.setup_exit('COM5'); a.command.assert_called_once_with(p,'BTEXIT','OK BTEXIT REBOOT'); a.restore_btname_session.assert_called_once_with(q); a.list_remote.assert_called_once_with('COM5')
