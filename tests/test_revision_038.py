"""Regressions from 0.37 operator screenshots; no physical radio is required."""
import shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from PySide6.QtCore import Qt,QPoint,QSize,QEvent
from PySide6.QtWidgets import QLabel
from PySide6.QtTest import QTest
from tools.qt_test_environment import qt_test_application
from psdock.app import MainWindow,STYLE
from psdock.core import ROOT,Store,THEMES
from psdock.dialogs import Hub
from psdock.scope import AudioScope,waterfall_rgb
from psdock.rf_scope import ScopeFrame
from psdock.meters import MeterGauge

APP=qt_test_application();APP.setStyleSheet(STYLE);APP.setQuitOnLastWindowClosed(False)


class Layout038Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();shutil.copytree(ROOT/'lang',Path(self.tmp.name)/'lang')
        self.store=Store(self.tmp.name)
        for p in self.store.data['profiles']:p.update(model='IC-7300',enabled=True)
        self.w=MainWindow(self.store);self.w.resize(1450,1400);self.w.show();APP.processEvents();self.ws=self.w.workspaces[0]
    def tearDown(self):
        self.w.close();self.w.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete);APP.processEvents();self.tmp.cleanup()
    def assert_no_overlap(self,ws):
        panels=[d for d in ws.docks.values() if not d.isHidden() and not d.isFloating()]
        for i,d in enumerate(panels):
            for other in panels[i+1:]:
                if other.parentWidget() is d.parentWidget():self.assertFalse(d.geometry().intersects(other.geometry()),(d.key,other.key))
    def test_single_scope_expansion_pushes_whole_chain_and_shrink_keeps_gaps(self):
        ws=self.ws;keys=['frequency','dial','band','mode','meter','rx','levels']
        before={k:d.geometry() for k,d in ws.docks.items()}
        ws.resize_panel('scope',652,352);APP.processEvents()
        self.assertEqual(ws.docks['scope'].size(),QSize(652,352))
        for k in keys:self.assertEqual(ws.docks[k].y(),before[k].y()+180,k)
        for k in ws.docks:
            if ws.regions[k]=='right':self.assertEqual(ws.docks[k].geometry(),before[k],k)
        self.assert_no_overlap(ws)
        for k in keys:self.assertTrue(ws.left_canvas.rect().contains(ws.docks[k].geometry()))
        ws.resize_panel('scope',652,172);APP.processEvents()
        for k in keys:self.assertEqual(ws.docks[k].y(),before[k].y()+180,k)
    def test_left_overflow_rolls_back_all_moves_and_shows_short_limit_once(self):
        self.w.resize(self.w.minimumSize());APP.processEvents();ws=self.ws
        self.assertLess(ws.left_canvas.height(),892)
        before={k:d.geometry() for k,d in ws.docks.items()}
        with patch('psdock.panel_layout.QToolTip.showText') as notice:
            ws.resize_panel('scope',652,352,True);ws.resize_panel('scope',652,352,True)
            self.assertEqual(notice.call_count,1);self.assertEqual(notice.call_args[0][1],self.w.t('panel_left_space_limit'))
        self.assertEqual(before,{k:d.geometry() for k,d in ws.docks.items()})
        self.assert_no_overlap(ws)
    def test_right_expansion_moves_colliders_and_extends_scroll_only(self):
        ws=self.ws
        for d in ws.docks.values():
            if ws.regions[d.key]=='right':d.hide()
        for key,rect in [('scope',(0,0,432,172)),('connection',(0,180,212,172)),('rit',(0,360,212,172)),('filter',(660,180,212,172))]:
            ws.set_region(key,'right');ws.docks[key].setGeometry(*rect);ws.docks[key].show()
        before=ws.docks['frequency'].geometry()
        ws.resize_panel('scope',432,1252);APP.processEvents()
        self.assertEqual(ws.docks['connection'].y(),1260);self.assertEqual(ws.docks['rit'].y(),1440)
        self.assertEqual(ws.docks['filter'].pos(),QPoint(660,180));self.assertEqual(ws.docks['frequency'].geometry(),before)
        self.assertGreater(ws.right_scroll.verticalScrollBar().maximum(),0);self.assert_no_overlap(ws)
    def test_compact_pushes_folded_panels_and_saved_layout_restores(self):
        self.w.change_view('triple');APP.processEvents();ws=self.w.workspaces[0]
        ws.docks['frequency'].collapse();ws.resize_panel('scope',432,352);APP.processEvents()
        self.assertEqual(ws.docks['frequency'].y(),360);self.assertEqual(ws.docks['band'].y(),360)
        self.assertEqual(ws.docks['meter'].y(),540);self.assertEqual(ws.docks['dial'].y(),720)
        ws.docks['frequency'].collapse();self.assert_no_overlap(ws)
        self.w.collect();expected=ws.snapshot()['panels'];self.w.change_view('single');self.w.change_view('triple');APP.processEvents()
        self.assertEqual(self.w.workspaces[0].snapshot()['panels'],expected)
    def test_no_snap_uses_exact_collision_distance_and_ignores_hidden_panels(self):
        ws=self.ws;self.store.data['grid_snap']=False
        for d in ws.docks.values():d.hide()
        for key,rect in [('scope',(0,0,432,172)),('frequency',(0,180,212,172)),('dial',(440,180,212,172))]:
            ws.docks[key].setGeometry(*rect);ws.docks[key].show()
        hidden=ws.docks['band'].geometry();ws.resize_panel('scope',432,200)
        self.assertEqual(ws.docks['frequency'].y(),208);self.assertEqual(ws.docks['dial'].y(),180)
        self.assertEqual(ws.docks['band'].geometry(),hidden);self.assert_no_overlap(ws)
    def test_floating_resize_does_not_push_docked_panels(self):
        ws=self.ws;before={k:d.geometry() for k,d in ws.docks.items() if k!='scope'}
        ws.docks['scope'].setFloating(True);ws.resize_panel('scope',700,600);APP.processEvents()
        self.assertEqual(before,{k:d.geometry() for k,d in ws.docks.items() if k!='scope'})
        ws.docks['scope'].setFloating(False);self.assertEqual(ws.docks['scope'].size(),QSize(652,172))
    def test_menus_remove_samples_ignore_legacy_flag_and_separate_update(self):
        self.store.data['ui_preview']=True
        self.w.close();self.w.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete)
        self.w=MainWindow(self.store);self.w.show();APP.processEvents()
        self.assertFalse(self.w.preview);self.assertFalse(self.store.data['ui_preview'])
        for language in ('ja','en'):
            self.w.set_language(language);APP.processEvents()
            settings=next(a.menu() for a in self.w.menuBar().actions() if a.text()==self.w.t('settings'))
            self.assertEqual([a.text() for a in settings.actions()],[self.w.t('radio_settings')])
            help_menu=next(a.menu() for a in self.w.menuBar().actions() if a.text()==self.w.t('help'))
            actions=help_menu.actions();i=next(i for i,a in enumerate(actions) if a.text()==self.w.t('update'))
            self.assertTrue(actions[i+1].isSeparator());self.assertEqual(actions[i+2].text(),self.w.t('history'))
    def test_theme_gradient_changes_with_all_eight_themes(self):
        for theme in THEMES:
            self.store.data['profiles'][0]['theme']=theme;self.w.select_target(0);APP.processEvents()
            line=self.w.theme_line;self.assertEqual(line.theme,theme);self.assertEqual(line.height(),3)
            pixels=line.grab().toImage()
            self.assertNotEqual(pixels.pixelColor(0,1),pixels.pixelColor(round(line.width()*.18),1))
            self.assertEqual(line.y(),self.w.menuBar().geometry().bottom()+1)
    def test_rx_labels_order_and_vfo_divider_fit_one_cell(self):
        ws=self.ws;rx=ws.docks['rx'];self.assertEqual(rx.size(),QSize(212,172))
        controls={k:c for c,k in ws.fields['radio_controls']}
        self.assertLess(controls['ip_plus'].parentWidget().y(),controls['preamp'].parentWidget().y())
        for key,label in [('preamp','P.AMP'),('attenuator','ATT'),('agc','AGC')]:
            row=controls[key].parentWidget();self.assertIn(label,[l.text() for l in row.findChildren(QLabel)])
            self.assertTrue(rx.widget().rect().contains(row.geometry()),key)
        vfo=ws.docks['vfo'];vfo.show();APP.processEvents();sep=ws.fields['vfo_separator']
        self.assertGreater(sep.y(),controls['split'].parentWidget().geometry().bottom())
        self.assertLess(sep.y(),controls['vfo'].parentWidget().y());self.assertEqual(vfo.height(),172)
    def test_hub_checks_visible_states_number_click_space_and_disabled(self):
        self.store.data['profiles'][0]['port']='COM8'
        with patch('psdock.dialogs.serial_inventory',return_value=[]):hub=Hub(self.w)
        try:
            hub.show();APP.processEvents();_,port,count,checks=hub.rows[0];count.setValue(9);APP.processEvents()
            self.assertTrue(any('COM908' in label.text() for label in hub.findChildren(QLabel)))
            first=checks[0];first.setChecked(False);off=first.grab().toImage();first.setChecked(True);on=first.grab().toImage()
            self.assertNotEqual(off.pixelColor(10,14),on.pixelColor(10,14))
            # Click the numbered/right-hand cell, not only the indicator square.
            QTest.mouseClick(first,Qt.LeftButton,pos=QPoint(first.width()-3,first.height()//2));self.assertFalse(first.isChecked())
            first.setFocus();QTest.keyClick(first,Qt.Key_Space);self.assertTrue(first.isChecked())
            count.setValue(2);last=checks[-1];self.assertFalse(last.isEnabled());old=last.isChecked()
            QTest.mouseClick(last,Qt.LeftButton);self.assertEqual(last.isChecked(),old)
            for c in checks:self.assertGreaterEqual(c.width(),44);self.assertGreaterEqual(c.height(),28)
        finally:hub.close();hub.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete)


class ScopeAndMeter038Tests(unittest.TestCase):
    def test_weak_rf_codes_have_distinct_blue_levels_while_af_floor_is_unchanged(self):
        values=np.array([0,2,4,8,20],dtype=float)*120/160-120
        colors=waterfall_rgb(values,rf=True)
        self.assertTrue(np.all(colors[:,2]>colors[:,0]));self.assertEqual(len({tuple(c) for c in colors}),len(values))
        self.assertTrue(np.all(np.diff(colors[:,2].astype(int))>0))
        self.assertFalse(waterfall_rgb(np.array([-120.,-110.,-100.]),rf=False).any())
    def test_rendered_weak_rf_history_is_blue_and_no_input_does_not_show_history(self):
        scope=AudioScope('#b8d8ea');scope.resize(640,300);scope.show()
        try:
            for raw in (2,4,8):scope.set_rf(ScopeFrame(7100000,7150000,bytes([raw])*475,160))
            APP.processEvents();pixels=scope.grab().toImage();ratio=pixels.devicePixelRatio();color=pixels.pixelColor(round(100*ratio),round(200*ratio))
            self.assertGreater(color.blue(),color.red()+20);self.assertGreater(color.blue(),color.green())
            self.assertEqual(len(scope.history),3)
            scope.clear();APP.processEvents();self.assertEqual(scope.history,[])
            self.assertEqual(scope.grab().toImage().pixelColor(round(100*ratio),round(200*ratio)).name(),'#0b141e')
        finally:scope.close();scope.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete)
    def test_power_values_and_ticks_are_unitless_for_all_ranges(self):
        meter=MeterGauge('PWR')
        try:
            for maximum in (None,5,10,50,100,200):
                meter.set_reading(2.5,maximum);self.assertEqual(meter.display()[1],'2.5')
                self.assertTrue(all('W' not in label for _,label in meter.ticks()))
            meter.set_reading(None);self.assertEqual(meter.display()[1],'—')
        finally:meter.deleteLater();APP.sendPostedEvents(None,QEvent.DeferredDelete)


if __name__=='__main__':unittest.main()
