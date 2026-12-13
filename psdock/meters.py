"""Four segmented meters. Power units vary by backend; missing values are unknown."""
import math
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QColor,QPainter,QPen,QFont
from PySide6.QtWidgets import QWidget
CYAN='#64d4ef';BLUE='#55aaff';GREEN='#68d981';YELLOW='#e5d55c';ORANGE='#efa14b';VERMILION='#f06b45';RED='#f25151'

def swr_color(v):
    for limit,color in [(2.6,RED),(2.1,VERMILION),(1.8,ORANGE),(1.5,YELLOW),(1.2,GREEN)]:
        if v>=limit:return color
    return CYAN

def alc_display(value,audio=0):
    if value is not None and value>0:
        fraction=.2+.8*min(1,max(0,value))
        return fraction,RED if fraction>=1 else ORANGE if fraction>=.8 else GREEN
    return min(.19,max(0,audio)*.19),BLUE

class MeterGauge(QWidget):
    def __init__(self,kind,parent=None):
        super().__init__(parent);self.kind=kind;self.value=None;self.maximum=100;self.audio=0;self.setMinimumSize(90,52)
    def set_reading(self,value,maximum=None,audio=0):
        if value is not None and not math.isfinite(float(value)):value=None
        self.value=value;self.maximum=maximum;self.audio=audio;self.update()
    def display(self):
        v=self.value
        if self.kind=='S':
            f=0 if v is None else min(1,max(0,(v+54)/114));text='—' if v is None else f'S{max(0,min(9,(v+54)/6)):.1f}' if v<0 else 'S9'+(f' +{v:.0f} dB' if v>0 else '')
            return f,text,CYAN
        if self.kind=='PWR':return (min(1,max(0,v/self.maximum)) if v is not None and self.maximum else 0),'—' if v is None else f'{v:g}',CYAN
        if self.kind=='SWR':return (min(1,max(0,(v-1)/5)) if v is not None else 0),'—' if v is None else f'{v:.2f}',CYAN if v is None else swr_color(v)
        f,color=alc_display(v,self.audio);return f,'—' if v is None else f'{v*100:.0f}%',color
    def ticks(self):
        if self.kind=='S':return [(i*6/114,str(i)) for i in range(1,10)]+[((54+v)/114,f'+{v}') for v in (20,40,60)]
        if self.kind=='PWR':return [(i/4,str(round(self.maximum*i/4,1)).removesuffix('.0')) for i in range(5)] if self.maximum else [(0,'0'),(1,'MAX')]
        if self.kind=='SWR':return [(0,'1.0'),(.1,'1.5'),(.2,'2'),(.4,'3'),(.6,'4'),(1,'6')]
        return [(0,'0'),(.2,'ALC'),(.8,'80%'),(1,'MAX')]
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);w,h=self.width(),self.height();fraction,text,color=self.display()
        font=p.font();font.setPixelSize(11);p.setFont(font);p.setPen(QColor('#bad0df'));p.drawText(0,13,self.kind);p.setPen(QColor(color if self.value is not None or fraction else '#8596a5'));p.drawText(0,0,w,16,Qt.AlignRight|Qt.AlignVCenter,text)
        y=20;barh=max(8,min(16,h-40));segments=max(12,min(60,w//7));gap=2;block=(w-2)/segments
        for i in range(segments):
            active=(i+.5)/segments<=fraction
            c=RED if self.kind=='S' and (i+.5)/segments>=54/114 else color
            p.setPen(Qt.NoPen);p.setBrush(QColor(c if active else '#36424e'));p.drawRoundedRect(QRectF(i*block,y,max(1,block-gap),barh),1,1)
        last_right=-100
        for position,label in self.ticks():
            x=round(position*(w-2));emphasis=(self.kind=='S' and label=='9') or (self.kind=='ALC' and position==.2)
            p.setPen(QPen(QColor('#d8e5ed' if emphasis else '#7890a2'),2 if emphasis else 1));p.drawLine(x,y+barh+1,x,y+barh+(6 if emphasis else 3))
            tw=p.fontMetrics().horizontalAdvance(label);left=max(0,min(w-tw,x-tw//2))
            if left>last_right+2 or position==1:
                p.drawText(left,y+barh+17,label);last_right=left+tw

class MeterPanel(QWidget):
    def __init__(self):
        super().__init__();self.gauges={k:MeterGauge(k,self) for k in ('S','PWR','SWR','ALC')};self.setMinimumSize(90,110)
    def resizeEvent(self,event):
        super().resizeEvent(event);wide=self.width()>=350;cols=2 if wide else 1;rows=2 if wide else 4;cw=self.width()//cols;rh=self.height()//rows
        for i,g in enumerate(self.gauges.values()):g.setGeometry((i%cols)*cw+3,(i//cols)*rh,max(1,cw-9),max(52,rh-3))
