"""Compact physical-panel controls; choices wrap but never stretch into space bars."""
from PySide6.QtCore import Qt,Signal,QSize
from PySide6.QtGui import QFont,QFontMetrics
from PySide6.QtWidgets import QWidget,QPushButton,QButtonGroup,QVBoxLayout,QHBoxLayout,QSlider,QLabel,QSizePolicy
from .panel_layout import FlowLayout

class ChoiceRowLayout(FlowLayout):
    """Keep short radio choices on one row by sharing available padding.

    Text retains its styled font and minimum readable width. Longer option
    lists still wrap when their text itself cannot fit. Measuring has no
    geometry side effects, so Qt can query heightForWidth before showing.
    """
    def arrange(self,rect,test):
        items=[item for item in self.items if not item.isEmpty()]
        if not items:return 0
        spacing=self.spacing();available=rect.width()-spacing*(len(items)-1)
        minimum=[item.widget().minimumWidth() for item in items]
        if sum(minimum)>available:return super().arrange(rect,test)
        widths=[max(m,int(item.widget().property("choice_preferred_width"))) for item,m in zip(items,minimum)]
        excess=max(0,sum(widths)-available)
        while excess:
            i=max(range(len(items)),key=lambda j:widths[j]-minimum[j])
            widths[i]-=1;excess-=1
        height=max(item.widget().height() for item in items)
        if not test:
            from PySide6.QtCore import QRect
            x=rect.x()
            for item,width in zip(items,widths):
                item.setGeometry(QRect(x,rect.y(),width,height));x+=width+spacing
        return height


class ChoiceButtons(QWidget):
    changed=Signal(object)
    def __init__(self,options=(),parent=None,compact_row=False):
        super().__init__(parent);self.compact_row=compact_row;self.flow=(ChoiceRowLayout if compact_row else FlowLayout)(self);self.group=QButtonGroup(self);self.signature=None;self.setOptions(options)
        self.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Minimum)
    def setOptions(self,options):
        signature=tuple((str(label),value) for label,value in options)
        if signature==self.signature:return
        self.signature=signature
        while self.flow.count():
            w=self.flow.takeAt(0).widget();self.group.removeButton(w);w.hide();w.deleteLater()
        for text,value in options:
            b=QPushButton(str(text),self);b.setCheckable(True);b.setProperty('choiceValue',value);b.setProperty('panelButton',True)
            # Apply inherited stylesheet fonts before measuring. A fresh native
            # Windows font can be larger than the 12px panel font until polished.
            # Reserve the checked (demibold) width too, so selection never clips.
            if self.compact_row:b.setStyleSheet("QPushButton {padding:3px 2px;}")
            b.ensurePolished()
            if self.compact_row:
                font=QFont(b.font());font.setStretch(100);b.setFont(font)
            font=QFont(b.font());font.setWeight(QFont.Bold)
            text_width=max(b.fontMetrics().horizontalAdvance(str(text)),QFontMetrics(font).horizontalAdvance(str(text)))
            b.setFixedHeight(26)
            if self.compact_row:
                # Two text-padding pixels and a one-pixel border on each side
                # form the readable minimum; spare width restores normal gaps.
                b.setProperty('choice_preferred_width',max(40,text_width+16))
                b.setMinimumWidth(text_width+6);b.setMaximumWidth(max(40,text_width+16));b.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Fixed)
            else:
                b.setSizePolicy(QSizePolicy.Fixed,QSizePolicy.Fixed);b.setFixedWidth(max(40,text_width+16))
            self.group.addButton(b);self.flow.addWidget(b);b.clicked.connect(lambda checked=False,v=value:self.changed.emit(v))
        self.updateGeometry()
    def buttons(self):return self.group.buttons()
    def setValue(self,value):
        self.group.setExclusive(False)
        for b in self.buttons():b.setChecked(value is not None and b.property('choiceValue')==value)
        self.group.setExclusive(True)
    def heightForWidth(self,width):return self.flow.heightForWidth(width)
    def hasHeightForWidth(self):return True
    def minimumSizeHint(self):return self.flow.minimumSize()
    def sizeHint(self):return QSize(180,self.heightForWidth(180))

class NumberControl(QWidget):
    changed=Signal(object)
    def __init__(self,lo,hi,unit='',step=1,parent=None):
        super().__init__(parent);self.unit=unit;self.display_scale=1;row=QHBoxLayout(self);row.setContentsMargins(0,0,0,0);row.setSpacing(4)
        self.slider=QSlider(Qt.Horizontal);self.slider.setRange(lo,hi);self.slider.setSingleStep(step);self.slider.setPageStep(max(step,(hi-lo)//20));self.slider.setMinimumWidth(30)
        self.label=QLabel('—');self.label.setAlignment(Qt.AlignRight|Qt.AlignVCenter);self.label.setFixedWidth(62 if unit else 40)
        row.addWidget(self.slider,1);row.addWidget(self.label);self.slider.valueChanged.connect(self.on_change);self.setFixedHeight(21)
        if lo<0<hi:self.slider.setTickPosition(QSlider.TicksBelow);self.slider.setTickInterval(max(abs(lo),hi))
    def on_change(self,value):self.show_value(value);self.changed.emit(value)
    def show_value(self,value):self.label.setText('—' if value is None else f'{value*self.display_scale:g}{self.unit}')
    def setValue(self,value):
        self.show_value(value)
        if value is not None and not self.slider.isSliderDown() and not self.slider.hasFocus():
            self.slider.blockSignals(True);self.slider.setValue(round(value));self.slider.blockSignals(False)
