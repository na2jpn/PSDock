"""Relative tuning encoder: clockwise increases, one detent = selected Hz step."""
import math
from PySide6.QtCore import Qt,Signal,QPointF
from PySide6.QtGui import QPainter,QPen,QColor,QRadialGradient
from PySide6.QtWidgets import QWidget

class TuningDial(QWidget):
    stepped=Signal(int)
    DETENT=3.6
    def __init__(self,parent=None):
        super().__init__(parent);self.angle=0.;self.last_angle=None;self.remainder=0.;self.wheel_remainder=0
        self.setFocusPolicy(Qt.StrongFocus);self.setCursor(Qt.OpenHandCursor)
    def point_angle(self,point):return math.degrees(math.atan2(point.x()-self.width()/2,self.height()/2-point.y()))
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.last_angle=self.point_angle(event.position());self.remainder=0.;self.setCursor(Qt.ClosedHandCursor);self.setFocus();event.accept()
    def mouseMoveEvent(self,event):
        if self.last_angle is None or not event.buttons()&Qt.LeftButton:return
        point=event.position()
        if math.hypot(point.x()-self.width()/2,point.y()-self.height()/2)<12:return
        angle=self.point_angle(point);delta=(angle-self.last_angle+180)%360-180;self.last_angle=angle
        self.turn(delta);event.accept()
    def turn(self,degrees):
        self.remainder+=degrees
        count=math.trunc(round(self.remainder/self.DETENT,9))
        if count:
            self.remainder-=count*self.DETENT;self.angle=(self.angle+count*self.DETENT)%360;self.stepped.emit(count);self.update()
    def mouseReleaseEvent(self,event):self.last_angle=None;self.remainder=0.;self.setCursor(Qt.OpenHandCursor)
    def wheelEvent(self,event):
        self.wheel_remainder+=event.angleDelta().y();count=math.trunc(self.wheel_remainder/120)
        if count:self.wheel_remainder-=count*120;self.angle=(self.angle+count*self.DETENT)%360;self.stepped.emit(count);self.update()
        event.accept()
    def keyPressEvent(self,event):
        count={Qt.Key_Right:1,Qt.Key_Up:1,Qt.Key_Left:-1,Qt.Key_Down:-1,Qt.Key_PageUp:10,Qt.Key_PageDown:-10}.get(event.key())
        if count:self.angle=(self.angle+count*self.DETENT)%360;self.stepped.emit(count);self.update();event.accept()
        else:super().keyPressEvent(event)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);cx,cy=self.width()/2,self.height()/2;r=max(10,min(self.width(),self.height())/2-12)
        p.setPen(QPen(QColor('#a9becf'),1))
        for i in range(40):
            a=math.radians(i*9);p.drawLine(QPointF(cx+math.sin(a)*(r+5),cy-math.cos(a)*(r+5)),QPointF(cx+math.sin(a)*(r+9),cy-math.cos(a)*(r+9)))
        grad=QRadialGradient(QPointF(cx-r/3,cy-r/3),r*1.6);grad.setColorAt(0,QColor('#8ba6b9'));grad.setColorAt(1,QColor('#425f77'))
        p.setBrush(grad);p.setPen(QPen(QColor('#a9becf'),1.2));p.drawEllipse(QPointF(cx,cy),r,r)
        a=math.radians(self.angle);p.setBrush(QColor('#233847'));p.drawEllipse(QPointF(cx+math.sin(a)*r*.68,cy-math.cos(a)*r*.68),r*.16,r*.16)
