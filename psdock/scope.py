from PySide6.QtCore import Qt,Signal
from PySide6.QtGui import QColor,QPainter,QPen,QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QWidget
import numpy as np

def waterfall_rgb(levels,rf=False):
    """RF uses relative radio codes, not AF's arbitrary FFT floor in dB.

    Keep low measured codes visible in blue. The fixed transfer curve preserves
    relative strength between frames and does not invent an absolute dBm scale.
    """
    if not rf:
        a=np.clip((levels+100)/80,0,1)
        return (np.stack((a*.1,a*.7,a),axis=-1)*255).astype(np.uint8)
    a=np.clip((levels+120)/120,0,1)**.55
    stops=np.array([0,.30,.58,.78,1.])
    palette=np.array([[1,6,24],[12,48,170],[20,180,240],[245,220,90],[255,80,45]])
    return np.stack([np.interp(a,stops,palette[:,c]) for c in range(3)],axis=-1).astype(np.uint8)

def project_rf(levels, columns):
    """Keep the largest measured code in each screen column when shrinking."""
    if columns >= len(levels):
        return np.interp(np.linspace(0,len(levels)-1,columns),np.arange(len(levels)),levels)
    edges=(np.arange(columns)*len(levels))//columns
    return np.maximum.reduceat(levels,edges)


class AudioScope(QWidget):
    absoluteTune=Signal(int)
    stepped=Signal(int)
    def __init__(self,color,parent=None):
        super().__init__(parent);self.color=color;self.center=7100000;self.frequency=7100000;self.span=10000;self.follow=True;self.mode='LSB';self.freqs=None;self.levels=None;self.history=[];self.empty_label='NO AUDIO';self.sample=False;self.dragging=False;self.drag_x=None;self.setMinimumSize(80,55)
        self.rf=False;self.history_axis=None;self.source_label='AF'
        self.rf_cache={};self.rf_cache_axis=None
    def set_data(self,freqs,levels,rate):
        freqs=np.asarray(freqs);levels=np.asarray(levels)
        if freqs.ndim!=1 or levels.shape!=freqs.shape or not 2<=len(freqs)<=8192 or not np.all(np.isfinite(freqs)) or not np.all(np.isfinite(levels)):return
        axis=('af',self.frequency,self.mode,int(rate),len(freqs))
        if axis!=self.history_axis:self.history=[]
        self.rf_cache.clear()
        self.rf=False;self.source_label='AF';self.history_axis=axis
        self.freqs=freqs.copy();self.levels=levels.copy();self.history.insert(0,self.levels.copy());self.history=self.history[:100];self.update()
    def set_rf(self,frame):
        if frame is None:self.clear();return
        self.rf=True;self.source_label='RF';self.center=(frame.lower+frame.upper)/2;self.span=frame.upper-frame.lower
        axis=('rf',frame.lower,frame.upper,frame.receiver,len(frame.values))
        if axis!=self.history_axis:self.history=[]
        self.history_axis=axis
        if frame.out_of_range:self.rf_cache.clear();self.freqs=None;self.levels=None;self.history=[];self.update();return
        freqs,levels=frame.arrays();self.freqs=freqs;self.levels=levels.astype(float)*120/frame.maximum-120
        self.history.insert(0,self.levels.copy());self.history=self.history[:100];self.update()
    def rf_rows(self,columns):
        # The display uses the complete axis supplied by the receiver.
        # Cache only live rows. Keeping a reference prevents id reuse.
        key=(self.history_axis,columns)
        if key!=self.rf_cache_axis:
            self.rf_cache.clear()
            self.rf_cache_axis=key
        live={}
        for row in self.history:
            item=self.rf_cache.get(id(row))
            if item is None:
                data=project_rf(row,columns)
                item=(row,data,waterfall_rgb(data,True))
            live[id(row)]=item
        self.rf_cache=live
        return live[id(self.history[0])][1],np.stack([live[id(row)][2] for row in self.history])

    def clear(self):self.rf_cache.clear();self.freqs=None;self.levels=None;self.history=[];self.history_axis=None;self.rf=False;self.update()
    def mapped(self):
        if self.freqs is None:return None
        if self.rf:return self.freqs
        # AF is positive; LSB-family audio offsets map below the dial frequency.
        sign=-1 if self.mode in ('LSB','RTTY','CW-R') else 1
        return self.frequency+sign*self.freqs
    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),QColor('#0b141e'));w,h=self.width(),self.height();mid=int(h*.5);bottom=h-20
        if self.follow and not self.rf:self.center=self.frequency
        lo=self.center-self.span/2;hi=self.center+self.span/2
        p.setPen(QColor('#293848'))
        for n in range(1,5):p.drawLine(w*n//5,0,w*n//5,bottom)
        p.drawLine(0,mid,w,mid)
        if self.levels is not None:
            if self.rf:
                data,rgb=self.rf_rows(min(w,1600))
            else:
                rf=self.mapped();idx=np.argsort(rf);rf=rf[idx]
                xs=np.linspace(lo,hi,min(w,600))
                rows=[np.interp(xs,rf,row[idx],left=-120,right=-120) for row in self.history]
                data=rows[0];rgb=waterfall_rgb(np.asarray(rows))
            points=QPolygonF([QPointF(i*w/max(1,len(data)-1),max(2,mid-5-(float(v)+120)/120*(mid-10))) for i,v in enumerate(data)])
            p.setPen(QPen(QColor(self.color),1));p.drawPolyline(points)
            # Render history as a low-resolution image to avoid per-pixel painter work.
            from PySide6.QtGui import QImage
            image=QImage(rgb.data,rgb.shape[1],rgb.shape[0],rgb.shape[1]*3,QImage.Format_RGB888).copy()
            p.drawImage(0,mid+2,image.scaled(w,max(1,bottom-mid-2)))
            if self.sample:p.setPen(QColor('#a4c6dd'));p.drawText(6,14,'SAMPLE')
        else:
            p.setPen(QColor('#93a9bb'));p.drawText(10,30,self.empty_label)
        p.setPen(QColor('#a4c6dd'));p.drawText(w-29,13,self.source_label)
        x=int((self.frequency-lo)/self.span*w)
        if 0<=x<w:p.setPen(QPen(QColor('#f3d18a'),2));p.drawLine(x,0,x,bottom)
        if self.dragging and self.drag_x is not None:
            p.setPen(QPen(QColor('#9ccaff'),2,Qt.DashLine));p.drawLine(int(self.drag_x),0,int(self.drag_x),bottom)
        p.setPen(QColor('#b6c8d7'));p.drawText(4,h-4,f'{lo/1e6:.5f}');p.drawText(w-95,h-4,f'{hi/1e6:.5f}')
    def tune_at(self,event):
        hz=round(self.center+(event.position().x()/max(1,self.width())-.5)*self.span);self.absoluteTune.emit(hz)
    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:self.dragging=True;self.drag_x=event.position().x();self.drag_axis=(self.center,self.span,self.rf,self.width(),self.history_axis);self.update()
    def mouseMoveEvent(self,event):
        if self.dragging:
            # Keep range stable while dragging; emit on release to avoid follow feedback.
            self.drag_x=event.position().x();self.update()
    def mouseReleaseEvent(self,event):
        if self.dragging and event.button()==Qt.LeftButton:
            self.dragging=False
            if (self.drag_axis==(self.center,self.span,self.rf,self.width(),self.history_axis)
                    and self.rect().contains(event.position().toPoint())):
                self.tune_at(event)
            self.drag_x=None;self.update()
    def wheelEvent(self,event):self.stepped.emit(1 if event.angleDelta().y()>0 else -1);event.accept()
