import os
from tools.qt_test_environment import qt_test_application
import shutil
import tempfile
import unittest
from pathlib import Path
from PySide6.QtWidgets import QApplication,QPushButton
from PySide6.QtCore import Qt
from psdock.app import MainWindow,STYLE
from psdock.core import Store,ROOT,COMPACT

APP=qt_test_application()
APP.setStyleSheet(STYLE)

class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.temp.name)/'lang')
        self.store=Store(self.temp.name);self.window=MainWindow(self.store);self.window.show();APP.processEvents()
    def tearDown(self):
        self.window.close();APP.processEvents();self.temp.cleanup()
    def test_single_triple_state_independence_and_swap(self):
        ws=self.window.workspaces[0];ws.docks['band'].hide();ws.set_frequency(14074000);ws.set_step(10)
        for p in self.store.data['profiles']:p['enabled']=True
        self.window.change_view('triple');APP.processEvents()
        self.assertEqual(len(self.window.workspaces),3)
        self.assertFalse(self.window.workspaces[0].docks['band'].isHidden())
        self.window.move_rig(0,2);self.assertEqual(self.store.data['order'],[2,1,0])
        self.window.change_view('single');APP.processEvents()
        self.assertTrue(self.window.workspaces[0].docks['band'].isHidden())
        self.assertEqual(self.store.data['profiles'][0]['frequency'],14074000)
    def test_float_hide_restore_and_roundtrip(self):
        ws=self.window.workspaces[0];dock=ws.docks['cw'];dock.show();dock.setFloating(True);APP.processEvents()
        dock.move(100,100);dock.resize(450,350);self.assertTrue(dock.isFloating())
        self.window.save();loaded=Store(self.temp.name)
        self.assertIn('cw',loaded.data['profiles'][0]['layouts']['single']['floating'])
        self.window.change_view('triple');self.window.change_view('single');APP.processEvents()
        dock=self.window.workspaces[0].docks['cw'];self.assertTrue(dock.isFloating());self.assertFalse(dock.isHidden())
        dock.close();self.assertTrue(dock.isHidden());self.window.toggle_part(0,'cw',True);self.assertFalse(dock.isHidden())
    def test_settings_single_instance_cancel_and_commit(self):
        self.window.open_settings();first=self.window.settings;self.window.open_settings();self.assertIs(first,self.window.settings)
        first.rows[0]['name'].setText('discard');first.reject();self.assertEqual(self.store.data['profiles'][0]['name'],'')
        self.window.open_settings();self.window.settings.rows[0]['name'].setText('Portable');self.window.settings.commit()
        self.assertEqual(Store(self.temp.name).data['profiles'][0]['name'],'Portable')
    def test_no_transmit_controls_enabled(self):
        ws=self.window.workspaces[0]
        for key in ['ptt','tune']:
            self.assertTrue(all(not b.isEnabled() for b in ws.docks[key].findChildren(QPushButton)))
    def test_language_switch_keeps_frequency(self):
        self.window.workspaces[0].set_frequency(433000000);self.window.set_language('en')
        self.assertEqual(self.window.t('file'),'File');self.assertEqual(self.window.workspaces[0].p['frequency'],433000000)

if __name__=='__main__':unittest.main()

class UnifiedTabTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.temp.name)/'lang')
        self.store=Store(self.temp.name);self.store.data['ui_preview']=True
        self.window=MainWindow(self.store,preview=True);self.window.show();APP.processEvents()
    def tearDown(self):
        self.window.close();APP.processEvents();self.temp.cleanup()
    def test_toolbar_navigation_replaces_tab_bar(self):
        from PySide6.QtWidgets import QTabBar
        self.assertEqual(self.window.findChildren(QTabBar),[])
        self.assertEqual(self.window.target_buttons.checkedId(),0)
        sessions=list(self.window.sessions)
        self.window.workspaces[0].docks['band'].hide()
        self.window.triple_button.click();APP.processEvents()
        self.assertEqual(self.store.data['view'],'triple');self.assertTrue(self.window.triple_button.isChecked())
        self.assertEqual(len(self.window.workspaces),3);self.assertTrue(all(ws.compact for ws in self.window.workspaces))
        self.window.target_buttons.button(2).click();APP.processEvents()
        self.assertEqual(self.store.data['view'],'single');self.assertEqual(self.store.data['active'],2)
        self.assertEqual(self.window.profile_stack.currentIndex(),2);self.assertEqual(self.window.sessions,sessions)
        self.window.target_buttons.button(0).click();APP.processEvents()
        self.assertTrue(self.window.workspaces[0].docks['band'].isHidden())
    def test_selection_restores_in_preview_and_after_language_change(self):
        self.window.target_buttons.button(2).click();self.window.save()
        self.assertEqual(Store(self.temp.name).data['active'],2)
        self.window.set_language('en');APP.processEvents()
        self.assertEqual(self.window.target_buttons.checkedId(),2)
        self.assertEqual(self.window.triple_button.text(),self.window.t('view_triple'))
        self.window.triple_button.click();self.window.save()
        self.assertEqual(Store(self.temp.name).data['view'],'triple')
    def test_inactive_profiles_remain_disabled_but_overview_is_available(self):
        self.window.set_preview(False);APP.processEvents()
        self.assertTrue(self.window.triple_button.isEnabled());self.assertTrue(self.window.target_buttons.button(0).isEnabled())
        self.assertFalse(self.window.target_buttons.button(1).isEnabled());self.assertFalse(self.window.target_buttons.button(2).isEnabled())
        self.window.triple_button.click();APP.processEvents();self.assertEqual(self.store.data['view'],'triple')
