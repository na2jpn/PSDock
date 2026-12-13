"""Image preparation and local video capture, separate from RF modulation."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QPainter,QColor,QFont,QPixmap
from .fonts import FONT_FAMILY
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QFileDialog,QLineEdit,QMessageBox,QComboBox,QSizePolicy

class ImagePanel(QWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.image=QImage();box=QVBoxLayout(self);self.label=QLabel(owner.t('no_input'));self.label.setAlignment(Qt.AlignCenter);self.label.setMinimumSize(180,130);box.addWidget(self.label)
        self.caption=QLineEdit();self.caption.setText(str(owner.values().get('sstv_caption','')) if owner.preview else '');self.caption.setPlaceholderText(owner.t('image_caption'));self.caption.textChanged.connect(self.render);self.caption.textChanged.connect(lambda v:owner.control_changed('sstv_caption',v) if owner.preview else None);box.addWidget(self.caption)
        row=QHBoxLayout();open=QPushButton(owner.t('image_open'));open.clicked.connect(self.open);row.addWidget(open);save=QPushButton(owner.t('image_save'));save.clicked.connect(self.save);row.addWidget(save);row.addStretch(1);box.addLayout(row)
        from .panel_controls import ChoiceButtons
        modes=ChoiceButtons([(v,v) for v in ['Martin M1','Martin M2','Scottie S1','Scottie S2','Robot 36','PD120']]);box.addWidget(modes)
        modes.setEnabled(owner.preview);modes.setValue(str(owner.values().get('sstv_mode','Martin M1')))
        modes.changed.connect(lambda v:owner.control_changed('sstv_mode',v))
        self.preview_note=QLabel(owner.t('sample_only') if owner.preview else owner.t('pending'));self.preview_note.setWordWrap(True);box.addWidget(self.preview_note)
        controls=QHBoxLayout();box.addLayout(controls)
        for key,title in [('sstv_rx','RX'),('sstv_tx','TX'),('sstv_stop',owner.t('stop'))]:
            b=QPushButton(title);b.setProperty('panelButton',True);b.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed);b.setEnabled(owner.preview);controls.addWidget(b)
            b.clicked.connect(lambda checked=False,k=key:self.preview_action(k))
        if owner.preview:
            self.image=QImage(320,256,QImage.Format_RGB32);self.image.fill(QColor('#294c63'))
            painter=QPainter(self.image);painter.setPen(QColor('#d7ebd6'));painter.setFont(QFont(FONT_FAMILY,20));painter.drawText(45,125,'SAMPLE / UI');painter.end();self.render()
        note=QLabel(owner.t('pending'));note.setToolTip(owner.t('image_prepare_only'));note.setWordWrap(True);box.addWidget(note)
    def preview_action(self,key):
        if self.owner.preview:self.owner.control_changed(key,True);self.preview_note.setText(self.owner.t('sample_only')+' / '+key.upper())
    def open(self):
        name,_=QFileDialog.getOpenFileName(self,self.owner.t('image_open'),'','Images (*.png *.jpg *.jpeg *.bmp)')
        if not name:return
        from PySide6.QtGui import QImageReader
        reader=QImageReader(name);size=reader.size()
        if size.width()*size.height()>40_000_000:QMessageBox.warning(self,'PSDock',self.owner.t('image_too_large'));return
        image=reader.read()
        if image.isNull():QMessageBox.warning(self,'PSDock',reader.errorString());return
        self.image=image.scaled(320,256,Qt.KeepAspectRatio,Qt.SmoothTransformation);self.render()
    def prepared(self):
        canvas=QImage(320,256,QImage.Format_RGB32);canvas.fill(QColor('#101820'));p=QPainter(canvas)
        if not self.image.isNull():p.drawImage((320-self.image.width())//2,(256-self.image.height())//2,self.image)
        if self.caption.text():p.fillRect(0,226,320,30,QColor(0,0,0,180));p.setPen(Qt.white);p.setFont(QFont(FONT_FAMILY,12));p.drawText(8,246,self.caption.text()[:40])
        p.end();return canvas
    def render(self):
        if not self.image.isNull():self.label.setPixmap(QPixmap.fromImage(self.prepared()).scaled(260,208,Qt.KeepAspectRatio,Qt.SmoothTransformation))
    def save(self):
        if self.image.isNull():return
        filename,_=QFileDialog.getSaveFileName(self,self.owner.t('image_save'),str(self.owner.app.store.root/'output/sstv.png'),'PNG (*.png)')
        if filename:
            try:Path(filename).parent.mkdir(parents=True,exist_ok=True)
            except OSError as e:QMessageBox.warning(self,'PSDock',str(e));return
            if not self.prepared().save(filename,'PNG'):QMessageBox.warning(self,'PSDock',self.owner.t('save_failed'))

class VideoPanel(QWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.camera=None;self.capture=None;self.video=None
        self.box=box=QVBoxLayout(self)
        from PySide6.QtMultimedia import QMediaDevices
        self.devices=QMediaDevices.videoInputs();self.choices=QComboBox();self.choices.addItem(owner.t('select_device'))
        for d in self.devices:self.choices.addItem(d.description())
        box.addWidget(self.choices)
        self.placeholder=QLabel(owner.t('sample_short') if owner.preview else owner.t('no_input'));self.placeholder.setAlignment(Qt.AlignCenter);self.placeholder.setMinimumSize(260,145);box.addWidget(self.placeholder)
        self.start=QPushButton(owner.t('preview_run') if owner.preview else owner.t('video_start'));self.start.clicked.connect(self.toggle);box.addWidget(self.start,0,Qt.AlignLeft)
        self.note=QLabel(owner.t('sample_short') if owner.preview else owner.t('pending'));self.note.setToolTip(owner.t('video_capture_only'));self.note.setWordWrap(True);box.addWidget(self.note)
        row=QHBoxLayout();row.addStretch(1);box.addLayout(row)
        from .panel_controls import ChoiceButtons
        system=ChoiceButtons([('FM-ATV',0),('DATV',1)]);system.setEnabled(owner.preview);row.addWidget(system)
        system.setValue(int(owner.values().get('atv_system',0)));system.changed.connect(lambda v:owner.control_changed('atv_system',v))
        send=QPushButton('TX');send.setProperty('panelButton',True);send.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed);send.setCheckable(True);send.setEnabled(owner.preview);send.clicked.connect(lambda checked:(owner.control_changed('atv_tx',checked),self.note.setText(owner.t('sample_only')+' / TX '+str(checked))));row.addWidget(send)
        if owner.preview:
            self.placeholder.setStyleSheet('background:#294c63;');self.choices.addItem('SAMPLE / UI');self.choices.setCurrentIndex(self.choices.count()-1)
    def toggle(self):
        if self.owner.preview:
            state=not self.owner.values().get('atv_capture',False);self.owner.control_changed('atv_capture',state);self.note.setText(self.owner.t('sample_only')+' / RX '+str(state));return
        if self.camera:self.stop();return
        i=self.choices.currentIndex()-1
        if i<0:return
        from PySide6.QtMultimedia import QCamera,QMediaCaptureSession
        from PySide6.QtMultimediaWidgets import QVideoWidget
        if self.capture is None:
            self.capture=QMediaCaptureSession(self);self.video=QVideoWidget();self.video.setMinimumSize(180,135);self.box.insertWidget(1,self.video);self.capture.setVideoOutput(self.video)
        self.placeholder.hide();self.video.show()
        self.camera=QCamera(self.devices[i],self);self.camera.errorOccurred.connect(lambda code,message:self.note.setText(message));self.capture.setCamera(self.camera);self.camera.start();self.start.setText(self.owner.t('stop'));self.choices.setEnabled(False)
    def stop(self):
        camera=self.camera;self.camera=None
        if camera:camera.stop();self.capture.setCamera(None);camera.deleteLater()
        self.start.setText(self.owner.t('preview_run') if self.owner.preview else self.owner.t('video_start'));self.choices.setEnabled(True)
