"""Free panel positions with transactional downward displacement on expansion."""
from PySide6.QtCore import Qt,QRect,QSize,QPoint,QEvent
from PySide6.QtWidgets import QWidget,QLayout,QToolTip,QHBoxLayout,QScrollArea
from PySide6.QtGui import QPainter,QColor,QPolygon
CELL_W,CELL_H,GAP=220,180,8

# Cell dimensions are layout units, including an 8px gutter.
MIN_CELLS={'scope':(2,1),'cw':(2,2),'ft8':(2,2),'rtty':(2,2),'dstar':(2,2),
           'sstv':(2,3),'atv':(2,2),'tone':(1,2)}
DEFAULT_CELLS={'scope':(4,2),'frequency':(2,1),'band':(2,1),'mode':(2,1),
               'rx':(2,1),'dial':(1,1),'meter':(2,1),'levels':(1,1)}

def cell_size(w,h):return QSize(w*CELL_W-GAP,h*CELL_H-GAP)
def minimum_cells(key,width=None):
    if key=='meter':return (2,1) if width is not None and width>=2*CELL_W-GAP else (1,2)
    return MIN_CELLS.get(key,(1,1))

class FlowLayout(QLayout):
    def __init__(self,parent=None,spacing=4):
        super().__init__(parent);self.items=[];self.setContentsMargins(0,0,0,0);self.setSpacing(spacing)
    def addItem(self,item):self.items.append(item)
    def count(self):return len(self.items)
    def itemAt(self,i):return self.items[i] if 0<=i<len(self.items) else None
    def takeAt(self,i):return self.items.pop(i) if 0<=i<len(self.items) else None
    def expandingDirections(self):return Qt.Orientations()
    def hasHeightForWidth(self):return True
    def heightForWidth(self,width):return self.arrange(QRect(0,0,width,0),True)
    def setGeometry(self,rect):super().setGeometry(rect);self.arrange(rect,False)
    def minimumSize(self):
        s=QSize(0,0)
        for item in self.items:
            if not item.isEmpty():s=s.expandedTo(item.minimumSize())
        return s
    def sizeHint(self):return self.minimumSize()
    def arrange(self,rect,test):
        x,y,row=rect.x(),rect.y(),0;spacing=self.spacing()
        for item in self.items:
            if item.isEmpty():continue
            size=item.sizeHint();w=min(size.width(),max(1,rect.width()));h=size.height()
            if x>rect.x() and x+w>rect.right()+1:x=rect.x();y+=row+spacing;row=0
            if not test:item.setGeometry(QRect(x,y,w,h))
            x+=w+spacing;row=max(row,h)
        return y+row-rect.y()

class PanelCanvas(QWidget):
    def init_surfaces(self):
        if self.compact:return
        self.left_canvas=QWidget(self);self.left_canvas.setObjectName('fixed_radio_panel');self.left_canvas.setFixedWidth(3*CELL_W-GAP)
        self.left_canvas.setMinimumHeight(4*CELL_H-GAP)
        self.right_canvas=QWidget(self);self.right_canvas.setObjectName('scroll_radio_panel')
        self.right_scroll=PanelScrollArea(self);self.right_scroll.setWidget(self.right_canvas)
        self.seam=VSeam(self);row=QHBoxLayout(self);row.setContentsMargins(0,0,0,0);row.setSpacing(0)
        row.addWidget(self.left_canvas);row.addWidget(self.seam);row.addWidget(self.right_scroll,1)
    def panel_parent(self,key):
        return self if self.compact else (self.left_canvas if self.regions.get(key)=='left' else self.right_canvas)
    def set_region(self,key,region):
        if self.compact:return
        d=self.docks[key];visible=not d.isHidden();self.regions[key]=region
        if not d.isFloating():d.setParent(self.panel_parent(key));d.setVisible(visible)
    def move_panel_global(self,key,global_pos):
        if self.compact:self.move_panel(key,self.mapFromGlobal(global_pos));return
        local=self.mapFromGlobal(global_pos);region='left' if local.x()<self.left_canvas.width() else 'right'
        self.set_region(key,region);self.move_panel(key,self.panel_parent(key).mapFromGlobal(global_pos))
    def activate_profile(self):
        if hasattr(self.app,'select_target'):self.app.select_target(self.index)
    def fit_panel(self,dock,width,height,notify=False):
        if dock.folded:return QSize(max(dock.width(),80),dock.header.height()+2)
        mw,mh=minimum_cells(dock.key,width)
        size=QSize(max(mw*CELL_W-GAP,width),max(mh*CELL_H-GAP,height))
        # Wrapping controls also determine the minimum usable height at this width.
        body=dock.widget();layout=body.layout()
        if layout and layout.hasHeightForWidth():
            need=layout.totalHeightForWidth(max(1,size.width()-2))+dock.header.height()+2
            if need>size.height():size.setHeight(((need+GAP+CELL_H-1)//CELL_H)*CELL_H-GAP)
        if notify and (size.width()>width or size.height()>height):
            from PySide6.QtGui import QCursor
            wc=(size.width()+GAP+CELL_W-1)//CELL_W;hc=(size.height()+GAP+CELL_H-1)//CELL_H
            message=self.t('panel_minimum',w=wc,h=hc)
            if getattr(dock,'minimum_notice',None)!=(wc,hc):
                QToolTip.showText(QCursor.pos(),message,dock);dock.minimum_notice=(wc,hc)
        return size
    def resize_panel(self,key,width,height,notify=False):
        dock=self.docks[key]
        if self.app.store.data.get('grid_snap',True) and not dock.isFloating():
            width=max(1,round((width+GAP)/CELL_W))*CELL_W-GAP
            height=max(1,round((height+GAP)/CELL_H))*CELL_H-GAP
        if not self.compact and not dock.isFloating() and self.regions.get(key)=='left':
            width=min(width,self.left_canvas.width()-dock.x());height=min(height,self.left_canvas.height()-dock.y())
            size=self.fit_panel(dock,width,height,notify)
            if size.width()>self.left_canvas.width()-dock.x() or size.height()>self.left_canvas.height()-dock.y():
                if notify:QToolTip.showText(dock.mapToGlobal(QPoint(10,10)),self.t('panel_left_limit'),dock)
                return
        size=self.fit_panel(dock,width,height,notify)
        if not dock.isFloating() and (size.width()>dock.width() or size.height()>dock.height()):
            placements=self.expansion_plan(key,size)
            if placements is None:
                if notify and not getattr(dock,'left_limit_notice',False):
                    QToolTip.showText(dock.mapToGlobal(QPoint(10,10)),self.t('panel_left_space_limit'),dock)
                    dock.left_limit_notice=True
                return
            for name,rect in placements.items():
                if name!=key:self.docks[name].move(rect.topLeft())
        dock.left_limit_notice=False
        dock.resize(size);self.update_extent()
    def expansion_plan(self,key,size):
        """Plan all moves before touching widgets; a fixed-left overflow cancels all.

        Only intersecting panels on the same surface are pushed down. Existing
        gaps, hidden panels and panels in another region are left alone. Folded
        panels reserve their expanded height so they can later open in place.
        """
        target=self.docks[key];rects={}
        for name,d in self.docks.items():
            if d.isFloating() or d.isHidden() or d.parentWidget() is not target.parentWidget():continue
            effective=getattr(d,'expanded_size',d.size()) if d.folded else d.size()
            rects[name]=QRect(d.pos(),effective)
        rects[key]=QRect(target.pos(),size);pending=[key]
        fixed=not self.compact and self.regions.get(key)=='left'
        while pending:
            name=pending.pop(0);area=rects[name]
            if fixed and not self.left_canvas.rect().contains(area):return None
            for other in sorted(rects,key=lambda k:(rects[k].y(),rects[k].x(),k)):
                if other==name or not area.intersects(rects[other]):continue
                # The resized panel is the anchor. Everything else only moves
                # down, so each step resolves a collision without moving it.
                if other==key:continue
                y=area.bottom()+1+GAP
                if self.app.store.data.get('grid_snap',True):y=((y+CELL_H-1)//CELL_H)*CELL_H
                rects[other].moveTop(y)
                if fixed and not self.left_canvas.rect().contains(rects[other]):return None
                if other not in pending:pending.append(other)
        return rects
    def move_panel(self,key,pos):
        dock=self.docks[key]
        x,y=max(0,pos.x()),max(0,pos.y())
        if self.app.store.data.get('grid_snap',True):x=round(x/CELL_W)*CELL_W;y=round(y/CELL_H)*CELL_H
        if not self.compact and self.regions.get(key)=='left':
            x=min(x,max(0,self.left_canvas.width()-dock.width()))
            effective=getattr(dock,'expanded_size',dock.size()) if dock.folded else dock.size()
            y=min(y,max(0,self.left_canvas.height()-effective.height()))
        dock.move(x,y);self.update_extent()
    def contain_left(self):
        if self.compact or getattr(self,'disposing',False) or getattr(self,'_containing',False):return
        self._containing=True
        try:
            for key,dock in self.docks.items():
                if dock.isFloating() or self.regions.get(key)!='left':continue
                size=getattr(dock,'expanded_size',dock.size()) if dock.folded else dock.size()
                if size.width()>self.left_canvas.width() or size.height()>self.left_canvas.height():
                    fit=self.fit_panel(dock,min(size.width(),self.left_canvas.width()),min(size.height(),self.left_canvas.height()))
                    if fit.width()>self.left_canvas.width() or fit.height()>self.left_canvas.height():
                        self.set_region(key,'right');continue
                    if dock.folded:dock.expanded_size=fit;dock.resize(fit.width(),40)
                    else:dock.resize(fit)
                    size=fit
                dock.move(min(max(0,dock.x()),max(0,self.left_canvas.width()-size.width())),min(max(0,dock.y()),max(0,self.left_canvas.height()-size.height())))
        finally:self._containing=False
    def resizeEvent(self,event):
        super().resizeEvent(event)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0,self.contain_left)
    def update_extent(self):
        if getattr(self,'disposing',False):return
        self.contain_left()
        right,bottom=1,1
        for k,d in self.docks.items():
            if not d.isHidden() and not d.isFloating() and (self.compact or self.regions.get(k)=='right'):
                right=max(right,d.x()+d.width()+GAP);bottom=max(bottom,d.y()+d.height()+GAP)
        if self.compact:self.setMinimumSize(max(2*CELL_W-GAP,right),bottom)
        else:
            self.right_canvas.setMinimumSize(right,bottom);self.right_scroll.update_indicators()
    def place_initial(self,visible):
        # Reference layouts supplied by the operator. Gaps remain intentional.
        if self.compact:
            rects={'scope':(0,0,2,1),'frequency':(0,1,1,1),'band':(1,1,1,1),
                   'meter':(0,2,1,2),'mode':(1,2,1,1),'dial':(1,3,1,1)}
        else:
            rects={'scope':(0,0,3,1),'frequency':(0,1,2,1),'dial':(2,1,1,1),
                   'band':(0,2,1,1),'mode':(1,2,1,1),'meter':(2,2,1,2),
                   'rx':(0,3,1,1),'levels':(1,3,1,1)}
        if not self.compact:
            rects.update({'connection':(0,0,1,1),'vfo':(0,1,1,1),'ptt':(1,1,1,1),
                          'rit':(0,2,1,1),'filter':(1,2,1,1),'tune':(0,3,1,1),'noise':(1,3,1,1)})
        y=4;x=0;row_height=0
        for key,d in self.docks.items():
            if key in rects:
                cx,cy,cw,ch=rects[key];size=self.fit_panel(d,cw*CELL_W-GAP,ch*CELL_H-GAP)
                d.setGeometry(cx*CELL_W,cy*CELL_H,size.width(),size.height());continue
            cw,ch=MIN_CELLS.get(key,(1,1))
            size=self.fit_panel(d,cw*CELL_W-GAP,ch*CELL_H-GAP)
            if x and x+size.width()>2*CELL_W:x=0;y+=row_height;row_height=0
            d.setGeometry(x,y*CELL_H,size.width(),size.height())
            x+=size.width()+GAP;row_height=max(row_height,(size.height()+GAP+CELL_H-1)//CELL_H)
            if x>=2*CELL_W:x=0;y+=row_height;row_height=0

class VSeam(QWidget):
    def __init__(self,parent):super().__init__(parent);self.setFixedWidth(10);self.setObjectName('v_cut_seam')
    def paintEvent(self,event):
        p=QPainter(self)
        for x,color in enumerate(['#263442','#17212b','#101821','#0d141c','#0b1118','#0b1118','#101821','#18232e','#344353','#293746']):
            p.setPen(QColor(color));p.drawLine(x,0,x,self.height())

class EdgeIndicators(QWidget):
    def __init__(self,scroll):
        super().__init__(scroll.viewport());self.scroll=scroll;self.directions=set();self.setAttribute(Qt.WA_TransparentForMouseEvents);self.setAttribute(Qt.WA_NoSystemBackground)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);p.setPen(Qt.NoPen);p.setBrush(QColor(180,218,226,125))
        w,h=self.width(),self.height();cx,cy=w//2,h//2
        pts={'left':[(7,cy),(20,cy-12),(20,cy+12)],'right':[(w-7,cy),(w-20,cy-12),(w-20,cy+12)],
             'up':[(cx,7),(cx-12,20),(cx+12,20)],'down':[(cx,h-7),(cx-12,h-20),(cx+12,h-20)]}
        for side in self.directions:p.drawPolygon(QPolygon([QPoint(*v) for v in pts[side]]))

class PanelScrollArea(QScrollArea):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.setWidgetResizable(True);self.setObjectName('auxiliary_scroll')
        self.indicators=EdgeIndicators(self)
        for bar in (self.horizontalScrollBar(),self.verticalScrollBar()):
            bar.valueChanged.connect(self.update_indicators);bar.rangeChanged.connect(self.update_indicators)
    def resizeEvent(self,event):super().resizeEvent(event);self.update_indicators()
    def update_indicators(self,*args):
        if not hasattr(self,'indicators'):return
        directions=set();area=QRect(self.horizontalScrollBar().value(),self.verticalScrollBar().value(),self.viewport().width(),self.viewport().height())
        for k,d in self.owner.docks.items():
            if d.isHidden() or d.isFloating() or self.owner.regions.get(k)!='right':continue
            r=d.geometry()
            if r.left()<area.left():directions.add('left')
            if r.right()>area.right():directions.add('right')
            if r.top()<area.top():directions.add('up')
            if r.bottom()>area.bottom():directions.add('down')
        self.indicators.directions=directions;self.indicators.setGeometry(self.viewport().rect());self.indicators.raise_();self.indicators.update()
