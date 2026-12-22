import sys, json
from pathlib import Path
from copy import copy,deepcopy
from dataclasses import asdict
from PySide6.QtCore import Qt, QThread, Signal, QUrl, QTimer, QObject, Slot
from PySide6.QtGui import QPixmap, QPainter, QPen, QColor, QImage
from PySide6.QtWidgets import QSlider,QToolButton
from .video import is_video, open_video, frame_at, recognize_video, export_source_pages,PreviewReader
from .scroll import recognize_scroll
from .pdf_input import recognize_pdf,render_page
from .actions import Extras,Task
from .corrections import autosave_path,check_source,save_annotations,publish
from .issues import classify_issue,uncertain_notes,review_score,event_hint
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QLabel,QSplitter,QVBoxLayout,QHBoxLayout,QPushButton,QFileDialog,QMessageBox,QTableWidget,QTableWidgetItem,QLineEdit,QSpinBox,QComboBox,QProgressBar,QTextEdit,QListWidget,QListWidgetItem)
from PySide6.QtWebEngineWidgets import QWebEngineView
from .model import Score,Measure,Beat,Note,validate,SUPPORTED_EFFECTS
from .recognition import recognize
from .tuning import parse_tuning,format_tuning
from .exporters import export_gp,export_gp5,export_pdf,ROOT

class EventSelection(QTableWidget):
    """Keep menu selection state without rebuilding thousands of hidden cells."""
    def __init__(self,window):
        super().__init__(0,11,window)
        self.window=window
        self.problems=[]

    def item(self,row,col):
        if not 0<=row<len(self.window.rows):return None
        cached=super().item(row,col)
        if cached is not None:return cached
        mi,bi,ni=self.window.rows[row]
        b=self.window.score.measures[mi].beats[bi]
        n=b.notes[ni] if ni is not None else None
        values=[mi+1,n.string if n else '—',n.fret if n else '休止',b.denominator,
                b.rhythm_origin,n.confidence.get('fret') if n else None,','.join(n.effects) if n else '']
        values.extend('是' if flag else '否' for flag in (b.dotted,b.triplet,n and n.tie,n and n.slur))
        cell=QTableWidgetItem('' if values[col] is None else str(values[col]))
        fields={1:'string',2:'fret',3:'duration',6:'effects',9:'tie',10:'slur'}
        if col in fields and any(p.get('measure')==mi and p.get('beat')==bi and p.get('note') in (None,ni)
                                 and p.get('field')==fields[col] and p.get('severity')!='info' for p in self.problems):
            cell.setForeground(QColor('#aa1414'))
        self.setItem(row,col,cell)
        return cell


class Source(QLabel):
    point_selected=Signal(float,float)
    def __init__(self):
        super().__init__('导入乐谱图片、PDF 或视频，开始识别')
        self.setMinimumSize(300,180); self.setAlignment(Qt.AlignCenter)
        self.original=QPixmap(); self.crop=None; self.anchor=None; self.end=None; self.mark=None
        self.zoom=1.13; self.pan=[0.,0.]; self.pan_anchor=None
        self.crop_mode=False
        self.mode=0
        self.focus_bar=None
        self.setToolTip('点击原谱品位定位编辑谱，拖动平移，Ctrl + 滚轮缩放。框选时左键拖动选区。')
        self.press_point=None
    def load(self,path):
        if Path(path).suffix.lower()=='.pdf':
            import pymupdf
            with pymupdf.open(path) as doc:
                if doc.needs_pass: raise ValueError('PDF 需要密码')
                self.set_frame(render_page(doc,0)); self.count=len(doc)
        elif is_video(path):
            with open_video(path) as (cap,fps,count):
                self.set_frame(frame_at(cap,0))
                self.fps=fps; self.count=count
        else:
            pixmap=QPixmap(path)
            if pixmap.isNull(): raise ValueError('图片无法读取')
            self.original=pixmap
        self.path=path
        self.focus_bar=None
        self.zoom=1.13; self.pan=[0.,0.]
        self.crop=None; self.mark=None; self.update()
    def set_frame(self,frame):
        h,w=frame.shape[:2]
        self.original=QPixmap.fromImage(QImage(frame.data,w,h,frame.strides[0],QImage.Format_BGR888).copy())
        self.mark=None; self.focus_bar=None; self.update()
    def fit(self,mode):
        self.mode=mode
        self.zoom=1.
        self.pan=[0.,0.]
        self.update()

    def follow(self,box):
        new=box or None
        if new and self.mode in (0,3) and (not self.focus_bar or abs(new[1]-self.focus_bar[1])>new[3]):
            self.pan=[0.,0.]
        self.focus_bar=new
        self.reveal_mark()
        self.update()

    def geometry_map(self):
        w,h=self.original.width(),self.original.height()
        width,height=self.width(),self.height()
        scale=min(width/w,height/h)
        cx,cy=w/2,h/2
        if self.mode==1:scale=width/w
        if self.mode in (0,3) and self.focus_bar:
            x,y,bw,bh=self.focus_bar
            # TAB measures are centred on the strings. Keep the staff above in view.
            target=w if self.mode==0 else max(bw*2.4,1)
            scale=max(scale,min(width/target,height/max(bh*4.2,1)))
            cx,cy=x,y-bh*1.05
        scale*=self.zoom
        def offset(size,total,center):
            if total*scale<=size:return (size-total*scale)/2
            return min(0,max(size-total*scale,size/2-center*scale))
        return scale,offset(width,w,cx)+self.pan[0],offset(height,h,cy)+self.pan[1]
    def reveal_mark(self):
        if not self.mark or self.original.isNull(): return
        scale,x,y=self.geometry_map(); a,b,_,_=self.mark
        if not 20<x+a*scale<self.width()-20 or not 20<y+b*scale<self.height()-20:
            self.pan[0]+=self.width()/2-(x+a*scale); self.pan[1]+=self.height()/2-(y+b*scale)
        self.update()
    def wheelEvent(self,e):
        if not e.modifiers() & Qt.ControlModifier or self.original.isNull(): return super().wheelEvent(e)
        old,x,y=self.geometry_map(); point=e.position()
        a,b=(point.x()-x)/old,(point.y()-y)/old
        self.zoom=max(1.,min(8.,self.zoom*1.2**(e.angleDelta().y()/120)))
        scale,nx,ny=self.geometry_map()
        self.pan[0]+=point.x()-(nx+a*scale); self.pan[1]+=point.y()-(ny+b*scale)
        if self.zoom==1.: self.pan=[0.,0.]
        self.update(); e.accept()
    def paintEvent(self,event):
        if self.original.isNull(): return super().paintEvent(event)
        p=QPainter(self); scale,x,y=self.geometry_map()
        p.setRenderHint(QPainter.SmoothPixmapTransform,True)
        p.drawPixmap(int(x),int(y),int(self.original.width()*scale),int(self.original.height()*scale),self.original)
        if self.focus_bar and not self.crop_mode:
            a,b,w,h=self.focus_bar
            p.fillRect(round(x+(a-w/2)*scale),round(y+(b-3*h)*scale),round(w*scale),round(h*3.8*scale),QColor(25,151,131,22))
        p.setPen(QPen(QColor('#148773'),2,Qt.DashLine))
        if self.crop and (self.crop_mode or not self.focus_bar):
            a,b,w,h=self.crop; p.drawRect(int(x+a*scale),int(y+b*scale),int(w*scale),int(h*scale))
        if self.mark:
            a,b,w,h=self.mark; p.setPen(QPen(QColor('#cf5428'),2))
            p.drawRoundedRect(round(x+(a-w/2)*scale)-4,round(y+(b-h/2)*scale)-4,round(w*scale)+8,round(h*scale)+8,3,3)
    def mousePressEvent(self,e):
        self.press_point=e.position() if e.button()==Qt.LeftButton and not self.crop_mode else None
        if e.button()==Qt.MiddleButton or e.button()==Qt.LeftButton and not self.crop_mode: self.pan_anchor=e.position()
        else: self.anchor=e.position()
    def mouseMoveEvent(self,e):
        if self.pan_anchor is not None:
            delta=e.position()-self.pan_anchor; self.pan[0]+=delta.x(); self.pan[1]+=delta.y(); self.pan_anchor=e.position(); self.update(); return
        if self.anchor is None or self.original.isNull(): return
        scale,x,y=self.geometry_map(); end=e.position()
        a=max(0,min(self.original.width(),int((min(self.anchor.x(),end.x())-x)/scale)))
        b=max(0,min(self.original.height(),int((min(self.anchor.y(),end.y())-y)/scale)))
        right=max(a,min(self.original.width(),int((max(self.anchor.x(),end.x())-x)/scale)))
        bottom=max(b,min(self.original.height(),int((max(self.anchor.y(),end.y())-y)/scale)))
        if right-a>10 and bottom-b>10: self.crop=[a,b,right-a,bottom-b]; self.update()
    def mouseReleaseEvent(self,e):
        self.anchor=None; self.pan_anchor=None
        start=self.press_point
        self.press_point=None
        if start is not None and not self.original.isNull() and (e.position()-start).manhattanLength()<4:
            scale,x,y=self.geometry_map()
            self.point_selected.emit((start.x()-x)/scale,(start.y()-y)/scale)

class Worker(QThread):
    done=Signal(object); failed=Signal(str); progress=Signal(int)
    def __init__(self,path,crop,scroll=False,strings=4): super().__init__(); self.path=path; self.crop=crop; self.scroll=scroll; self.strings=strings
    def run(self):
        recognize_source=recognize_video if is_video(self.path) else recognize
        if self.scroll==1: recognize_source=recognize_scroll
        if Path(self.path).suffix.lower()=='.pdf': recognize_source=recognize_pdf
        options={'track_cursor':True} if self.scroll==2 else {}
        try: self.done.emit(recognize_source(self.path,self.crop,self.isInterruptionRequested,self.progress.emit,strings=self.strings,**options))
        except Exception as e: self.failed.emit(str(e))


class ReviewBridge(QObject):
    def __init__(self,window): super().__init__(window); self.window=window
    @Slot(int,int,int)
    def editEvent(self,mi,bi,ni): self.window.select_score_event(mi,bi,ni)
    @Slot(int,int,int,int,int,str)
    def writeNote(self,mi,bi,string,fret,duration,operation): self.window.write_score_note(mi,bi,string,fret,duration,operation)
    @Slot(int,int,int)
    def deleteNote(self,mi,bi,string): self.window.delete_score_note(mi,bi,string)
    @Slot()
    def addBar(self): self.window.add_measure()
    @Slot(bool)
    def undoEdit(self,redo): self.window.redo() if redo else self.window.undo()

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('TabForge · 贝斯 TAB 工作台'); self.resize(1400,900); self.setAcceptDrops(True)
        from .theme import apply_theme
        apply_theme(self)
        self.score=Score(); self.project=None; self.undo_stack=[]; self.redo_stack=[]; self.worker=None; self.rows=[]; self.loading=False
        self.recovery=None
        self.reader=PreviewReader()
        self.preview_worker=None; self.preview_busy=False; self.preview_pending=False; self.preview_generation=0
        toolbar=self.addToolBar('项目'); self.project_toolbar=toolbar
        toolbar.setMovable(False)
        brand=QLabel('TabForge'); brand.setObjectName('brand'); toolbar.addWidget(brand); toolbar.addSeparator()
        self.extras=Extras(self)
        for title,fn,key in [('新建',self.new,'Ctrl+N'),('打开',self.open_project,'Ctrl+O'),('保存',self.save,'Ctrl+S'),
                             ('导入乐谱',self.import_image,'Ctrl+I'),('导出',self.export,'Ctrl+Shift+E'),
                             ('撤销',self.undo,None),('重做',self.redo,None)]:
            if title in ('导入乐谱','撤销'):toolbar.addSeparator()
            action=toolbar.addAction(title,fn)
            if key:action.setShortcut(key)
        main=QSplitter(); self.setCentralWidget(main)
        self.issues=QListWidget(); self.issues.setWordWrap(True); self.issues.setToolTip('双击问题定位原图与对应音符；无位置信息的全局提示仅显示说明')
        self.issues.itemDoubleClicked.connect(self.review_item)
        center=QSplitter(Qt.Vertical); self.center_split=center; main.addWidget(center)
        self.source=Source(); self.source.setObjectName('sourceCanvas'); center.addWidget(self.source)
        self.source.point_selected.connect(self.select_from_source)
        self.video_bar=QWidget(); controls=QHBoxLayout(self.video_bar)
        self.video_mode=QComboBox(); self.video_mode.addItems(['整页显示，偶尔换页（常用）','谱子持续向左移动','谱子不动，有彩色播放线']); controls.addWidget(self.video_mode)
        help_button=QPushButton('怎么选？'); controls.addWidget(help_button)
        help_button.clicked.connect(lambda:QMessageBox.information(self,'视频模式怎么选','看谱子怎么动，不看视频背景：\n\n① 谱子整段停留，之后换一段：选“整页显示”（默认）。背景换镜头也用这个。\n② 音符一直往左走：选“持续向左移动”，先框选单行谱面。\n③ 音符位置不动，彩色线在走：选“彩色播放线”，用于估计起音时间。\n\n图片和 PDF 无需选择。'))
        self.play=QPushButton('静音预览'); self.play.setCheckable(True); controls.addWidget(self.play)
        self.timeline=QSlider(Qt.Horizontal); self.timeline.setTracking(False); controls.addWidget(self.timeline)
        self.clock=QLabel(); controls.addWidget(self.clock); center.addWidget(self.video_bar)
        self.play_timer=QTimer(self); self.play_timer.setInterval(250)
        self.play_timer.timeout.connect(self.advance_video)
        self.play.toggled.connect(lambda on: self.play_timer.start() if on else self.play_timer.stop())
        self.timeline.valueChanged.connect(self.seek_video)
        self.table=EventSelection(self)
        self.preview=QWebEngineView(); self.preview.setUrl(QUrl.fromLocalFile(str(ROOT/'web/preview.html'))); center.addWidget(self.preview)
        self.review_payload=None
        if hasattr(self.preview,'loadFinished'):
            from PySide6.QtWebChannel import QWebChannel
            self.review_channel=QWebChannel(self.preview.page()); self.review_bridge=ReviewBridge(self)
            self.review_channel.registerObject('reviewBridge',self.review_bridge); self.preview.page().setWebChannel(self.review_channel)
            self.preview.loadFinished.connect(lambda ok:self.show_review() if ok and self.review_payload else None)
        side=QWidget(); layout=QVBoxLayout(side)
        layout.addWidget(QLabel('识别弦数（五弦请框选 TAB）')); self.strings=QComboBox(); self.strings.addItems(['4','5','6']); layout.addWidget(self.strings)
        self.title=QLineEdit(); self.bpm=QSpinBox(); self.bpm.setRange(20,400); self.bpm.setValue(120)
        self.meter=QLineEdit('4/4'); self.tuning=QLineEdit('E1 A1 D2 G2')
        for label,widget in [('曲名',self.title),('速度（BPM）',self.bpm),('拍号',self.meter),('调弦（低弦 → 高弦）',self.tuning)]: layout.addWidget(QLabel(label)); layout.addWidget(widget)
        apply_settings=QPushButton('保存乐曲设置'); apply_settings.clicked.connect(self.properties); layout.addWidget(apply_settings)
        self.tuning.setToolTip('四弦标准调弦 E–A–D–G。可输入 EADG，或带八度的 E1 A1 D2 G2。')
        edit_menu=self.menuBar().addMenu('乐谱编辑')
        self.menuBar().hide()
        toolbar.addSeparator()
        for menu in (edit_menu,self.extras.menu):
            button=QToolButton()
            button.setText(menu.title())
            button.setMenu(menu)
            button.setPopupMode(QToolButton.InstantPopup)
            toolbar.addWidget(button)
        for label,fn in [('插入音符',self.add),('追加小节',self.add_measure),('删除所选音符',self.delete),('采用节奏建议',self.accept_rhythm),('清除识别框选',self.clear_crop)]: edit_menu.addAction(label,fn)
        layout.addStretch(); self.progress=QProgressBar(); self.progress.setMinimumWidth(230); self.progress.setFormat('识别：等待开始'); self.statusBar().addPermanentWidget(self.progress)
        from PySide6.QtWidgets import QScrollArea
        left=QSplitter(Qt.Vertical); properties_scroll=QScrollArea(); properties_scroll.setWidgetResizable(True); properties_scroll.setWidget(side)
        left.addWidget(properties_scroll); left.addWidget(self.issues); main.insertWidget(0,left)
        right=QScrollArea(); right.setWidgetResizable(True)
        content=QWidget(); content.setObjectName('propertyContent'); right.setWidget(content)
        right_layout=QVBoxLayout(content); main.addWidget(right)
        right_layout.setAlignment(Qt.AlignTop)
        self.inspector=right; self.inspector_layout=right_layout; self.selected_event=None
        right.setObjectName('inspector'); right_layout.setContentsMargins(14,16,14,12); right_layout.setSpacing(10)
        self.inspector_score=self.score
        self.reason=None
        right.setMinimumWidth(250); right.setMaximumWidth(300)
        right.hide()
        right_layout.addWidget(QLabel('音符属性\n点击谱中的音符或休止进行编辑'))
        self.table.hide()
        for column in (4,5,7,8,9,10): self.table.setColumnHidden(column,True)
        self.quick_bar=QWidget(); quick=QHBoxLayout(self.quick_bar)
        self.quick_bar.setObjectName('quickBar'); quick.setContentsMargins(6,3,6,3); quick.setSpacing(5)
        self.quick_bar.setMaximumHeight(44); self.video_bar.setMaximumHeight(48)
        controls.setContentsMargins(6,3,6,3)
        self.start_button=QPushButton('识别乐谱'); self.start_button.clicked.connect(self.start); quick.addWidget(self.start_button)
        self.start_button.setObjectName('recognize')
        self.preview_button=QPushButton(); self.preview_button.hide()
        self.preview_progress=QProgressBar(); self.preview_progress.setVisible(False); self.statusBar().addPermanentWidget(self.preview_progress)
        self.preview_progress.setMaximumWidth(160)
        self.cancel_button=QPushButton('取消识别')
        self.cancel_button.clicked.connect(self.cancel)
        self.statusBar().addPermanentWidget(self.cancel_button)
        self.cancel_button.hide()
        self.previous_button=QPushButton('上一处')
        self.previous_button.setShortcut('Shift+F8')
        self.previous_button.setToolTip('上一处待核对 · Shift+F8')
        self.previous_button.clicked.connect(lambda:self.next_problem(backward=True))
        quick.addWidget(self.previous_button)
        self.next_button=QPushButton('下一处待核对')
        self.next_button.setObjectName('reviewNext')
        self.next_button.setShortcut('F8')
        self.next_button.clicked.connect(self.next_problem)
        self.next_button.setToolTip('F8 · 逐个定位待核对的音符和小节，跳过一般提示')
        quick.addWidget(self.next_button)
        quick.addStretch()
        quick.addWidget(QLabel('原谱'))
        self.view_mode=QComboBox()
        self.view_mode.addItems(['跟随谱行','适合宽度','完整页面','放大小节'])
        self.view_mode.currentIndexChanged.connect(self.source.fit)
        quick.addWidget(self.view_mode)
        reset=QPushButton('复位')
        reset.setToolTip('恢复所选视图的默认缩放和位置')
        reset.clicked.connect(lambda:self.source.fit(self.view_mode.currentIndex()))
        quick.addWidget(reset)
        self.progress.setMaximumWidth(360)
        self.progress.hide()
        toolbar.addSeparator()
        toggle=QToolButton(); toggle.setText('乐曲设置与核对'); toggle.setCheckable(True)
        toggle.toggled.connect(left.setVisible); toolbar.addWidget(toggle); left.hide()
        properties_button=QToolButton(); properties_button.setText('音符属性'); self.inspector_toggle=properties_button; properties_button.setCheckable(True); toolbar.addWidget(properties_button)
        def toggle_inspector(show):
            self.inspector.setVisible(show)
            if show and self.selected_event: self.edit_score_event(*self.selected_event)
        properties_button.toggled.connect(toggle_inspector)
        crop_button=QPushButton('框选区域'); crop_button.setCheckable(True)
        def crop_mode(on):
            self.source.crop_mode=on
            if on:self.source.fit(2)
            else:self.source.fit(self.view_mode.currentIndex())
            self.view_mode.setEnabled(not on); reset.setEnabled(not on)
        crop_button.toggled.connect(crop_mode); quick.addWidget(crop_button)
        self.crop_button=crop_button
        center.insertWidget(0,self.quick_bar)
        self.preview_poll=QTimer(self); self.preview_poll.setInterval(150); self.preview_poll.timeout.connect(self.poll_preview)
        self.render_timer=QTimer(self); self.render_timer.setSingleShot(True); self.render_timer.timeout.connect(self.render)
        main.setSizes([230,750,420]); left.setSizes([510,290]); self.refresh()
        self.timer=QTimer(self); self.timer.timeout.connect(self.autosave); self.timer.start(30000)
        self.setWindowState(Qt.WindowMaximized); self.initial_layout=False
    def showEvent(self,event):
        super().showEvent(event)
        if not self.initial_layout:
            self.initial_layout=True
            def arrange():
                available=max(300,self.center_split.height()-self.quick_bar.height()-(self.video_bar.height() if self.video_bar.isVisible() else 0))
                self.center_split.setSizes([self.quick_bar.height(),round(available*.6),self.video_bar.height() if self.video_bar.isVisible() else 0,round(available*.4)])
            QTimer.singleShot(0,arrange)
    def select_from_source(self,x,y):
        # Coordinates are valid only on the corresponding PDF page or video frame.
        candidates=[]
        for mi,bi,ni in self.rows:
            m=self.score.measures[mi]
            b=m.beats[bi]
            if m.frame is not None and self.timeline.value() not in (m.frame,b.onset_frame):continue
            box=b.notes[ni].source if ni is not None else b.source
            if not box:continue
            a,c,w,h=box
            if abs(x-a)<=w/2+2 and abs(y-c)<=h/2+2:
                candidates.append(((x-a)**2+(y-c)**2,mi,bi,ni))
        if not candidates:
            self.statusBar().showMessage('此处没有可定位的音符，请点击已识别的品位或休止符',3000)
            return
        candidates.sort(key=lambda hit:hit[0])
        if len(candidates)>1 and candidates[0][0]==candidates[1][0]:
            self.statusBar().showMessage('多个位置共用此标记，请在编辑谱中选择',3000)
            return
        _,mi,bi,ni=candidates[0]
        self.focus_event(mi,bi,ni)

    def select_score_event(self,mi,bi,ni):
        self.selected_event=(mi,bi,ni)
        for row,pos in enumerate(self.rows):
            if pos[0]==mi and pos[1]==bi and (ni<0 or pos[2]==ni): self.table.setCurrentCell(row,0); self.select(row,0); break
        if not self.inspector.isHidden(): self.edit_score_event(mi,bi,ni)
    def write_score_note(self,mi,bi,string,fret,duration,operation='set'):
        if not 0<=mi<len(self.score.measures) or not 1<=string<=len(self.score.tuning) or not 0<=fret<=36 or duration not in (1,2,4,8,16,32): return
        measure=self.score.measures[mi]
        if not 0<=bi<=len(measure.beats): return
        self.checkpoint(mi)
        if operation in ('insert','insert_rest') or bi==len(measure.beats):
            measure.beats.insert(bi,Beat(denominator=duration,rhythm_origin='manual'))
        beat=measure.beats[bi]
        if operation in ('rest','insert_rest'):
            beat.rest=True; beat.notes=[]; beat.denominator=duration; beat.rhythm_origin='manual'; ni=-1
        else:
            beat.rest=False
            note=next((n for n in beat.notes if n.string==string),None)
            if note is None: note=Note(string,fret,manual=True); beat.notes.append(note)
            else: note.fret=fret; note.manual=True
            ni=beat.notes.index(note)
        self.score.history.append(dict(action='keyboard_note',measure=mi,beat=bi,string=string,fret=fret,operation=operation))
        self.refresh(); self.select_score_event(mi,bi,ni)
    def delete_score_note(self,mi,bi,string):
        if not 0<=mi<len(self.score.measures) or not 0<=bi<len(self.score.measures[mi].beats): return
        measure=self.score.measures[mi]; beat=measure.beats[bi]
        if not beat.rest and not any(n.string==string for n in beat.notes): return
        self.checkpoint(mi)
        if beat.rest: measure.beats.pop(bi)
        else:
            beat.notes=[n for n in beat.notes if n.string!=string]
            if not beat.notes: measure.beats.pop(bi)
        self.score.history.append(dict(action='keyboard_delete',measure=mi,beat=bi,string=string))
        self.inspector_score=None; self.refresh()
    def error(self,e): QMessageBox.warning(self,'TabForge',str(e))
    def snapshot(self,mi=None):
        if mi is None:return deepcopy(self.score)
        # Note edits only change this bar and append/replace review records.
        return mi,deepcopy(self.score.measures[mi]),self.score.history.copy(),self.score.issues.copy()

    def checkpoint(self,mi=None):
        self.undo_stack.append(self.snapshot(mi))
        self.redo_stack.clear()

    def restore_edit(self,source,destination):
        if not source:return
        selected=self.selected_event
        entry=source.pop()
        if isinstance(entry,Score):
            destination.append(self.score)
            self.score=entry
        else:
            mi,measure,history,issues=entry
            destination.append(self.snapshot(mi))
            self.score=copy(self.score)
            self.score.measures=self.score.measures.copy()
            self.score.measures[mi]=measure
            self.score.history=history
            self.score.issues=issues
        self.refresh()
        self.restore_selection(selected)

    def switch_project(self,score,path=None):
        if (self.score.measures or self.score.history) and not self.autosave():raise OSError('无法备份当前项目，请先另存')
        self.undo_stack.clear(); self.redo_stack.clear()
        self.crop_button.setChecked(False)
        self.source.focus_bar=None
        self.source.mark=None
        self.source.fit(self.view_mode.currentIndex())
        self.reader.close()
        self.timeline_path=None
        self.score=score; self.project=path; self.recovery=None
        self.source.crop=score.crop or None
        self.refresh()
    def new(self):
        try:self.switch_project(Score())
        except Exception as e:self.error(e)
    def import_image(self,path=None):
        if self.worker and self.worker.isRunning(): return
        if not path: path=QFileDialog.getOpenFileName(self,'导入截图、PDF 或视频','','本地素材 (*.pdf *.png *.jpg *.jpeg *.webp *.mp4 *.mov *.mkv *.avi *.webm)')[0]
        if path:
            try:
                if not self.autosave():return
                self.source.load(path); self.switch_project(Score(title=Path(path).stem,source=str(Path(path).resolve())))
            except Exception as e: self.error(e)
    def clear_crop(self): self.source.crop=None; self.source.update()
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
    def dropEvent(self,e): self.import_image(e.mimeData().urls()[0].toLocalFile())
    def start(self):
        if not self.score.source or self.worker and self.worker.isRunning(): return
        self.crop_button.setChecked(False)
        if self.score.measures:
            if QMessageBox.question(self,'重新识别','保留当前项目的自动备份，并将识别结果作为新项目打开？')!=QMessageBox.Yes:return
            if not self.autosave():return
        if self.strings.currentText()=='5' and not self.source.crop:
            self.error('五弦 TAB 与五线谱线数相同，请先框选 TAB 区域'); return
        self.worker=Worker(self.score.source,self.source.crop,self.video_mode.currentIndex() if is_video(self.score.source) else 0,int(self.strings.currentText()))
        self.play.setChecked(False)
        self.progress.show()
        self.cancel_button.setText('取消识别')
        self.cancel_button.setEnabled(True)
        self.cancel_button.show()
        self.progress.setRange(0,0); self.progress.setFormat('识别：正在准备…')
        self.centralWidget().setEnabled(False)
        self.menuBar().setEnabled(False)
        self.project_toolbar.setEnabled(False)
        self.worker.finished.connect(self.finish_recognition)
        self.worker.done.connect(self.recognized); self.worker.failed.connect(self.error); self.worker.progress.connect(self.recognition_progress)
        self.worker.start(); self.statusBar().showMessage('正在识别乐谱，完成后自动显示')
    def cancel(self):
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            self.cancel_button.setEnabled(False)
            self.cancel_button.setText('正在取消…')
    def finish_recognition(self):
        self.cancel_button.hide()
        self.progress.setRange(0,100)
        if self.worker and self.worker.isInterruptionRequested():
            self.progress.setFormat('已取消')
            self.statusBar().showMessage('任务已取消')
        elif isinstance(self.worker,Worker):
            self.progress.setFormat('识别结束 %p%')
        QTimer.singleShot(1800,self.hide_idle_progress)
        self.centralWidget().setEnabled(True)
        self.menuBar().setEnabled(True)
        self.project_toolbar.setEnabled(True)
    def hide_idle_progress(self):
        if not self.worker or not self.worker.isRunning():self.progress.hide()
        if not self.preview_busy:self.preview_progress.hide()
    def recognition_progress(self,value):
        self.progress.setRange(0,100); self.progress.setValue(value); self.progress.setFormat('识别：%p%')
    def recognized(self,s):
        if self.worker and self.worker.isInterruptionRequested():return
        try:self.switch_project(s)
        except OSError as e:self.error(e);return
        self.inspector_toggle.setChecked(True)
        if self.rows:
            mi,bi,ni=self.rows[0]
            self.edit_score_event(mi,bi,ni if ni is not None else -1)
        self.autosave()
    def advance_video(self):
        if self.timeline.value()>=self.timeline.maximum(): self.play.setChecked(False); return
        self.timeline.setValue(min(self.timeline.maximum(),self.timeline.value()+max(1,round(self.source.fps/4))))
    def seek_video(self,index):
        if Path(self.score.source).suffix.lower()=='.pdf':
            import pymupdf
            try:
                with pymupdf.open(self.score.source) as doc:
                    self.source.set_frame(render_page(doc,index)); self.clock.setText(f'第 {index+1} / {len(doc)} 页')
            except Exception as e: self.statusBar().showMessage(str(e))
            return
        if not is_video(self.score.source): return
        try:
            self.source.set_frame(self.reader.read(self.score.source,index))
            fps=self.reader.fps
            self.clock.setText(f'{index/fps:.1f} / {self.reader.count/fps:.1f} 秒')
        except ValueError as error:
            self.play.setChecked(False); self.statusBar().showMessage(str(error))
    def locate_frame(self,index):
        if index is not None:
            self.play.setChecked(False); self.timeline.setValue(index)
    def refresh(self):
        if hasattr(self.preview,'page'): self.preview.page().runJavaScript("if(typeof pauseForEditing==='function')pauseForEditing()")
        if self.inspector_score is not self.score:
            self.inspector_score=self.score; self.selected_event=None
            self.clear_inspector()
            self.inspector_layout.addWidget(QLabel('音符属性\n点击谱中的音符或休止进行编辑'))
        if self.score.source != getattr(self.source,'path',''):
            if Path(self.score.source).is_file():
                self.source.load(self.score.source)
                self.source.crop=self.score.crop or None
            else:
                self.source.original=QPixmap(); self.source.path=''; self.source.mark=None; self.source.update()
        video=is_video(self.score.source) and Path(self.score.source).is_file()
        pdf=Path(self.score.source).suffix.lower()=='.pdf' and Path(self.score.source).is_file()
        self.video_bar.setVisible(video or pdf); self.video_mode.setVisible(video); self.play.setVisible(video)
        if getattr(self,'timeline_path',None)!=self.score.source:
            self.reader.close()
            self.play.setChecked(False)
            self.timeline_path=self.score.source
            if video or pdf:
                self.timeline.blockSignals(True)
                self.timeline.setRange(0,self.source.count-1); self.timeline.setValue(0)
                self.timeline.blockSignals(False)
                self.seek_video(0)
        self.loading=True; self.title.setText(self.score.title); self.bpm.setValue(self.score.bpm); self.meter.setText(f'{self.score.numerator}/{self.score.denominator}'); self.tuning.setText(format_tuning(self.score.tuning))
        self.rows=[(mi,bi,ni) for mi,m in enumerate(self.score.measures) for bi,b in enumerate(m.beats) for ni in (range(len(b.notes)) if b.notes else [None])]
        self.table.clearContents()
        self.table.setRowCount(len(self.rows))
        problems=[]
        for problem in self.score.issues:
            if not isinstance(problem,dict): continue
            if problem.get('field')=='effects' and problem.get('source'):
                box=problem['source']
                if any(n.manual and n.effects and n.source and abs(n.source[0]-box[0])<1 and abs(n.source[1]-box[1])<1
                       for m in self.score.measures if problem.get('frame') is None or m.frame==problem['frame']
                       for b in m.beats for n in b.notes): continue
            if problem.get('message','').startswith('括号音') and problem.get('source'):
                box=problem['source']
                resolved=any(n.tie and n.source and abs(n.source[0]-box[0])<1 and abs(n.source[1]-box[1])<1
                             for m in self.score.measures if problem.get('frame') is None or m.frame==problem['frame']
                             for b in m.beats for n in b.notes)
                if resolved: continue
            problems.append(classify_issue(problem))
        problems.extend(uncertain_notes(self.score))
        problems+=validate(self.score,detailed=True)
        last=self.issues.currentRow() if self.selected_event else -1
        previous=self.issues.item(last).data(Qt.UserRole) if last>=0 else None
        self.issues.clear()
        problems.sort(key=lambda p:(p.get('severity')=='info',p.get('measure') if p.get('measure') is not None else len(self.score.measures),p.get('beat') or 0))
        for problem in problems:
            problem=problem if isinstance(problem,dict) else {'message':problem}
            item=QListWidgetItem(problem['message']); item.setData(Qt.UserRole,problem)
            item.setForeground(QColor('#687383' if problem.get('severity')=='info' else '#c62828'))
            self.issues.addItem(item)
        self.statusBar().showMessage(f'{len(self.score.measures)} 小节 · {len(self.rows)} 音符 · {len(problems)} 项提示')
        self.table.problems=problems
        self.update_hint()
        self.pending=[i for i,p in enumerate(problems) if p.get('severity')!='info']
        if last>=0 and self.pending:
            self.issues.setCurrentRow(problems.index(previous) if previous in problems else min(last-1,len(self.pending)-1))
        self.next_button.setText(f'下一处待核对 · {len(self.pending)}')
        self.next_button.setVisible(bool(self.pending and self.score.measures))
        self.previous_button.setVisible(bool(self.pending and self.score.measures))
        self.loading=False
        if not any(p.get('severity')!='info' for p in problems):
            self.review_payload=None
            self.render_timer.start(350)
        else:
            self.render_timer.stop()
            self.preview_pending=False
            self.review_payload=dict(score=review_score(self.score),problems=problems)
            self.show_review()
    def show_review(self):
        if self.review_payload and hasattr(self.preview,'page'):
            self.preview.page().runJavaScript('showReview('+json.dumps(self.review_payload,ensure_ascii=True)+')')
    def update_hint(self):
        if not self.selected_event or self.reason is None:return
        mi,bi,ni=self.selected_event
        if mi>=len(self.score.measures) or bi>=len(self.score.measures[mi].beats):return
        text=event_hint(self.table.problems,self.score.measures[mi],mi,bi,ni)
        self.reason.setText(text)
        self.reason.setVisible(bool(text))

    def edit_score_event(self,mi,bi,ni):
        from PySide6.QtWidgets import QFormLayout,QCheckBox,QGroupBox,QGridLayout
        if not 0<=mi<len(self.score.measures) or not 0<=bi<len(self.score.measures[mi].beats): return
        beat=self.score.measures[mi].beats[bi]
        note=beat.notes[ni] if 0<=ni<len(beat.notes) else beat.notes[0] if beat.notes else Note(1,None,source=beat.source)
        for row,pos in enumerate(self.rows):
            if pos[0]==mi and pos[1]==bi and (ni<0 or pos[2]==ni): self.table.setCurrentCell(row,0); self.select(row,0); break
        self.selected_event=(mi,bi,ni)
        self.clear_inspector()
        dialog=QWidget(); self.inspector_layout.addWidget(dialog); self.inspector_layout.addStretch(); form=QFormLayout(dialog)
        form.setContentsMargins(0,0,0,0); form.setSpacing(9); form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        title=QLabel(f'第 {mi+1} 小节  ·  第 {bi+1} 个位置')
        title.setObjectName('noteTitle')
        form.addRow(title)
        self.reason=QLabel()
        self.reason.setTextFormat(Qt.PlainText)
        self.reason.setObjectName('reviewReason')
        self.reason.setWordWrap(True)
        form.addRow(self.reason)
        self.update_hint()
        string=QSpinBox(); string.setRange(1,len(self.score.tuning)); string.setValue(note.string)
        fret=QLineEdit('' if note.fret is None else str(note.fret)); fret.setPlaceholderText('留空表示未知')
        fret.setObjectName('fretInput')
        duration=QComboBox()
        for label,value in [('待确认',None),('全音符',1),('二分音符',2),('四分音符',4),('八分音符',8),('十六分音符',16),('三十二分音符',32)]: duration.addItem(label,value)
        duration.setCurrentIndex(max(0,duration.findData(beat.denominator)))
        technique_group=QGroupBox('节奏与演奏技巧'); technique_layout=QGridLayout(technique_group); effect_checks={}
        checks=[]
        for label,value in [('休止',beat.rest),('附点',beat.dotted),('三连音',beat.triplet),('延音连接自前音',note.tie),('圆滑连接至后音',note.slur)]:
            box=QCheckBox(); box.setChecked(value); technique_layout.addWidget(box,len(checks)//2,len(checks)%2); box.setText(label); checks.append(box)
        for label,widget in [('弦号（1 为最高音弦）',string),('品位',fret),('音符时值',duration)]: form.addRow(label,widget)
        for index,label in enumerate(sorted(SUPPORTED_EFFECTS)):
            box=QCheckBox(label); box.setChecked(label in note.effects); effect_checks[label]=box
            technique_layout.addWidget(box,(index+len(checks))//2,(index+len(checks))%2)
        confirmed=QCheckBox('已对照原图核对该音符的提示'); form.addRow(confirmed)
        form.addRow(technique_group)
        if any(p.get('candidate') and (p['measure'],p['beat'])==(mi,bi) and p['note'] in (None,max(ni,0)) for p in self.table.problems):
            confirmed.setText('已对照原谱确认此处')
            confirmed.setStyleSheet('color:#c62828')
        def rest_controls(rest):
            for control in (string,fret,checks[3],checks[4],*effect_checks.values()): control.setEnabled(not rest)
        rest_controls(beat.rest); checks[0].toggled.connect(rest_controls)
        message=QLabel('修改后自动更新乐谱'); message.setWordWrap(True); form.addRow(message)
        def apply_note():
            if not 0<=mi<len(self.score.measures) or not 0<=bi<len(self.score.measures[mi].beats): return
            beat=self.score.measures[mi].beats[bi]
            note=beat.notes[ni] if 0<=ni<len(beat.notes) else beat.notes[0] if beat.notes else Note(1,None,source=beat.source)
            try:
                value=int(fret.text()) if fret.text().strip() else None
                labels=[label for label,box in effect_checks.items() if box.isChecked()]
                if value is not None and not 0<=value<=36: raise ValueError('品位应为 0–36 或留空')
                if set(labels)-SUPPORTED_EFFECTS: raise ValueError('技巧名称请参照 README')
            except ValueError as error: message.setText(str(error)); return
            state=(duration.currentData(),*[box.isChecked() for box in checks[:3]])
            same=state==(beat.denominator,beat.rest,beat.dotted,beat.triplet)
            if not checks[0].isChecked(): same=same and (string.value(),value,labels,checks[3].isChecked(),checks[4].isChecked())==(note.string,note.fret,note.effects,note.tie,note.slur)
            if same and not confirmed.isChecked(): return
            if not state[1] and any(other is not note and other.string==string.value() for other in beat.notes):
                message.setText('这一拍的该弦已有音符');return
            self.checkpoint(mi)
            if state!=(beat.denominator,beat.rest,beat.dotted,beat.triplet):
                beat.denominator=duration.currentData(); beat.rhythm_origin='manual' if beat.denominator else 'unknown'
            beat.rest,beat.dotted,beat.triplet=[box.isChecked() for box in checks[:3]]
            if not beat.rest:
                if confirmed.isChecked() or (note.string,note.fret)!=(string.value(),value):note.manual=True
                note.string=string.value(); note.fret=value; note.effects=labels; note.tie=checks[3].isChecked(); note.slur=checks[4].isChecked()
                if not beat.notes: beat.notes=[note]
            if confirmed.isChecked():
                for evidence in beat.rhythm_evidence:
                    if evidence.get('kind') in ('rest8','percussive_label','hammer_pull'):
                        evidence['verified']=True
            if confirmed.isChecked() and note.source:
                self.score.issues=[p for p in self.score.issues if not(isinstance(p,dict) and p.get('source') and abs(p['source'][0]-note.source[0])<1 and abs(p['source'][1]-note.source[1])<1 and (p.get('frame') is None or p['frame']==self.score.measures[mi].frame))]
            self.score.history.append(dict(action='edit_score_event',measure=mi,beat=bi,note=ni)); self.refresh()
        for widget in (fret,): widget.editingFinished.connect(apply_note)
        string.valueChanged.connect(apply_note); duration.currentIndexChanged.connect(apply_note)
        for box in checks+[confirmed]+list(effect_checks.values()): box.toggled.connect(apply_note)
        self.inspector.show()
        self.inspector.verticalScrollBar().setValue(0)
    def clear_inspector(self):
        self.reason=None
        while self.inspector_layout.count():
            item=self.inspector_layout.takeAt(0); widget=item.widget()
            if widget:
                for child in widget.findChildren(QWidget): child.blockSignals(True)
                widget.blockSignals(True); widget.hide(); widget.setParent(None); widget.deleteLater()
    def next_problem(self,backward=False):
        if not self.pending:return
        current=self.issues.currentRow()
        if backward:i=next((i for i in reversed(self.pending) if i<current),self.pending[-1])
        else:i=next((i for i in self.pending if i>current),self.pending[0])
        self.issues.setCurrentRow(i)
        self.review_item(self.issues.item(i))

    def review_item(self,item):
        self.locate_issue(item)
        p=item.data(Qt.UserRole)
        row=self.table.currentRow()
        if row>=0 and (p.get('measure') is not None or p.get('source')) and row<len(self.rows):
            mi,bi,ni=self.rows[row]
            if p.get('measure') not in (None,mi):return
            b=self.score.measures[mi].beats[bi]
            n=b.notes[ni] if ni is not None else None
            if p.get('measure') is None:
                if p.get('frame') is not None and p['frame']!=self.score.measures[mi].frame:return
                if not n or not n.source or any(abs(n.source[j]-p['source'][j])>=1 for j in (0,1)):return
            col=self.table.currentColumn()
            self.focus_event(mi,bi,ni)
            self.table.setCurrentCell(row,col)
            if col==2:
                field=self.inspector.findChild(QLineEdit,'fretInput')
                if field:field.setFocus();field.selectAll()

    def focus_event(self,mi,bi,ni):
        self.inspector_toggle.blockSignals(True)
        self.inspector_toggle.setChecked(True)
        self.inspector_toggle.blockSignals(False)
        self.edit_score_event(mi,bi,ni if ni is not None else -1)
        string=self.score.measures[mi].beats[bi].notes[ni].string if ni is not None else 1
        if hasattr(self.preview,'page'):
            self.preview.page().runJavaScript(f'window.focusReviewNote?.({mi},{bi},{string})')

    def locate_issue(self,item):
        problem=item.data(Qt.UserRole) or {}; mi=problem.get('measure'); bi=problem.get('beat'); ni=problem.get('note')
        if mi is not None and 0<=mi<len(self.score.measures):
            self.locate_frame(self.score.measures[mi].frame)
            candidates=[(row,pos) for row,pos in enumerate(self.rows) if pos[0]==mi and (bi is None or pos[1]==bi) and (ni is None or pos[2]==ni)]
            if candidates:
                row,_=candidates[0]
                col={'duration':3,'fret':2,'string':1,'effects':6,'tie':9,'slur':10}.get(problem.get('field'),0)
                self.table.setColumnHidden(col,False)
                self.table.setCurrentCell(row,col); self.table.scrollToItem(self.table.item(row,col)); self.select(row,col)
                if bi is None and self.score.measures[mi].source:
                    self.source.mark=self.score.measures[mi].source; self.source.update()
            elif self.score.measures[mi].source:
                self.source.mark=self.score.measures[mi].source; self.source.update()
            else:
                self.statusBar().showMessage('该小节没有可定位的原图坐标'); return
        elif problem.get('frame') is not None:
            self.locate_frame(problem['frame']); self.source.mark=problem.get('source'); self.source.update()
        elif problem.get('source'):
            self.source.mark=problem['source']; self.source.update()
        else:
            self.statusBar().showMessage('全局提示没有指定位置：'+problem.get('message','')); return
        if problem.get('measure') is None and problem.get('source'):
            box=problem['source']
            for row,(rmi,rbi,rni) in enumerate(self.rows):
                if rni is None: continue
                measure=self.score.measures[rmi]
                if problem.get('frame') is not None and measure.frame!=problem['frame']: continue
                n=measure.beats[rbi].notes[rni]
                if n.source and abs(n.source[0]-box[0])<1 and abs(n.source[1]-box[1])<1:
                    col={'effects':6}.get(problem.get('field'),2)
                    self.table.setColumnHidden(col,False); self.table.setCurrentCell(row,col); self.table.scrollToItem(self.table.item(row,col)); break
        self.source.reveal_mark()
        self.statusBar().showMessage('已定位：'+problem.get('message',''))
    def select(self,row,col):
        mi,bi,ni=self.rows[row]; measure=self.score.measures[mi]; beat=measure.beats[bi]
        self.locate_frame(beat.onset_frame if beat.onset_frame is not None else measure.frame)
        self.source.mark=beat.notes[ni].source if ni is not None else beat.source
        self.source.follow(measure.source)
        if is_video(self.score.source):
            self.statusBar().showMessage('已定位原图 · '+('光标起音候选时间' if beat.onset_frame is not None else '谱页代表帧，尚非精确起音时间'))
    def add(self):
        self.checkpoint()
        if not self.score.measures: self.score.measures.append(Measure())
        self.score.measures[-1].beats.append(Beat([Note(1,0,manual=True)])); self.refresh()
    def add_measure(self):
        self.checkpoint(); self.score.measures.append(Measure()); self.refresh()
    def accept_rhythm(self):
        row=self.table.currentRow()
        if row<0: return
        mi,bi,_=self.rows[row]
        beat=self.score.measures[mi].beats[bi]
        if beat.suggested_denominator is None:
            self.statusBar().showMessage('当前事件没有可采用的节奏建议'); return
        self.checkpoint()
        beat.denominator=beat.suggested_denominator
        beat.rhythm_origin='confirmed_visual' if beat.rhythm_origin=='rest_candidate' else 'confirmed_beam'
        self.score.history.append(dict(action='accept_rhythm',measure=mi,beat=bi,value=beat.denominator))
        self.refresh()
    def toggle_rest(self):
        row=self.table.currentRow()
        if row<0: return
        self.checkpoint(); mi,bi,ni=self.rows[row]; b=self.score.measures[mi].beats[bi]
        if not b.notes: b.notes.append(Note(1,0,source=b.source,manual=True))
        b.rest=not b.rest; self.refresh()
    def delete(self):
        row=self.table.currentRow()
        if row<0:return
        self.checkpoint(); mi,bi,ni=self.rows[row]; b=self.score.measures[mi].beats[bi]
        if ni is not None: b.notes.pop(ni)
        if not b.notes: self.score.measures[mi].beats.pop(bi)
        self.inspector_score=None
        self.refresh()
    def properties(self):
        try:
            n,d=map(int,self.meter.text().split('/')); tuning=parse_tuning(self.tuning.text())
            if n<1 or d not in (1,2,4,8,16) or len(tuning) not in (4,5,6) or any(not 0<=t<=127 for t in tuning): raise ValueError('拍号或调弦无效')
            self.checkpoint(); self.score.title=self.title.text(); self.score.bpm=self.bpm.value(); self.score.numerator=n; self.score.denominator=d; self.score.tuning=tuning; self.refresh()
        except Exception as e:self.error(e)
    def undo(self):
        self.restore_edit(self.undo_stack,self.redo_stack)
    def redo(self):
        self.restore_edit(self.redo_stack,self.undo_stack)
    def restore_selection(self,selected):
        if selected:
            mi,bi,ni=selected
            if 0<=mi<len(self.score.measures) and 0<=bi<len(self.score.measures[mi].beats): self.select_score_event(mi,bi,ni)
    def save(self):
        path=self.project or QFileDialog.getSaveFileName(self,'保存项目','','TabForge (*.json)')[0]
        if path:
            try:
                if Path(path).resolve()==Path(self.score.source).resolve():raise ValueError('不能覆盖原始素材')
                self.score.save(path); self.project=path; self.recovery=None; self.extras.remember(path)
            except Exception as e:self.error(e)
    def autosave(self):
        if self.score.measures or self.score.history:
            try:
                directory=ROOT/'output'
                directory.mkdir(exist_ok=True)
                if not self.recovery:
                    dest=autosave_path(directory,self.project)
                    if self.project and dest.exists() and dest.stat().st_mtime_ns>Path(self.project).stat().st_mtime_ns:
                        # Preserve the previous session's unsaved work on restart.
                        from shutil import copy2
                        copy2(dest,autosave_path(dest.parent,None))
                    self.recovery=dest
                self.score.save(self.recovery)
            except Exception as e:
                self.statusBar().showMessage(f'自动保存失败：{e}');return False
        return True
    def recover(self):
        directory=Path(self.project).parent if self.project else ROOT/'output'
        path=QFileDialog.getOpenFileName(self,'恢复到新项目',str(directory),'自动保存 (*.autosave.json)')[0]
        if path:self.open_project(path)
    def relink(self):
        path=QFileDialog.getOpenFileName(self,'选择相同内容、分辨率和顺序的原始素材')[0]
        if not path:return
        try:
            check_source(self.score,path)
            self.checkpoint(); self.score.source=path; self.refresh(); self.autosave()
        except Exception as e:self.error(e)
    def check_candidates(self):
        if not any(uncertain_notes(self.score)):return True
        self.error('请先核对标红的识别结果。点击“下一处待核对”定位。')
        return False

    def export_labels(self):
        if not self.check_candidates():return
        path=QFileDialog.getSaveFileName(self,'仅导出本地校对数据','','标注 (*.json)')[0]
        if not path:return
        try:
            if any(p and Path(p).resolve()==Path(path).resolve() for p in (self.project,self.recovery,self.score.source)):
                raise ValueError('请选择独立的标注文件')
            save_annotations(self.score,path); self.statusBar().showMessage('校对标注已保存到本地')
        except Exception as e:self.error(e)
    def open_project(self,path=None):
        path=path or QFileDialog.getOpenFileName(self,'打开项目或自动保存','','项目 (*.json)')[0]
        if path:
            try:
                s=Score.load(path)
                self.switch_project(s,None if str(path).lower().endswith('.autosave.json') else path)
                if self.project:self.extras.remember(str(path))
                if s.source and not Path(s.source).is_file():self.statusBar().showMessage('素材缺失，可通过“工具 → 重新关联原始素材”恢复定位')
            except Exception as e:self.error(e)
    def render(self):
        if self.preview_busy:
            self.preview_pending=True; return
        if validate(self.score) or any(uncertain_notes(self.score)): self.refresh(); return
        import base64,tempfile
        snapshot=deepcopy(self.score)
        self.preview_pending=False; self.preview_generation+=1
        self.preview_busy=True; self.preview_button.setEnabled(False)
        self.preview_progress.setVisible(True); self.preview_progress.setRange(0,0); self.preview_progress.setFormat('正在生成乐谱…')
        def generate(cancel,progress):
            with tempfile.TemporaryDirectory(prefix='tabforge-preview-') as directory:
                path=Path(directory)/'preview.gp'; export_gp(snapshot,path)
                return base64.b64encode(path.read_bytes()).decode()
        task=Task(generate); self.preview_worker=task
        def generated():
            if task.error:
                self.finish_preview(); self.error(task.error); return
            if asdict(snapshot)!=asdict(self.score):
                self.finish_preview(); self.refresh(); return
            self.preview_progress.setFormat('正在排版…'); self.preview_checks=0
            self.preview.page().runJavaScript('setEditModel('+json.dumps(asdict(snapshot),ensure_ascii=True)+');loadScore('+json.dumps(task.result)+')')
            self.preview_poll.start()
        task.finished.connect(generated); task.start()
    def finish_preview(self):
        self.preview_poll.stop(); self.preview_busy=False; self.preview_button.setEnabled(True)
        self.preview_progress.setRange(0,100); self.preview_progress.setValue(100); self.preview_progress.setFormat('乐谱已更新')
        QTimer.singleShot(1500,self.hide_idle_progress)
        if self.preview_pending and not validate(self.score): self.render_timer.start(0)
        self.preview_pending=False
    def poll_preview(self):
        generation=self.preview_generation
        self.preview_checks+=1
        if self.preview_checks>400:
            self.finish_preview(); self.preview_progress.setFormat('排版超时，请重试'); return
        def received(state):
            if generation!=self.preview_generation: return
            if state=='ready': self.finish_preview()
            elif isinstance(state,str) and state.startswith('error:'):
                self.finish_preview(); self.preview_progress.setFormat('预览失败'); self.statusBar().showMessage(state[6:])
        self.preview.page().runJavaScript('window.previewState',received)
    def export(self):
        filters='Guitar Pro (*.gp);;Guitar Pro 5 (*.gp5);;排版乐谱 PDF (*.pdf);;横向 TAB PDF (*.pdf)'
        if self.score.pages: filters+=';;原始视频谱页 PDF (*.pdf)'
        path,choice=QFileDialog.getSaveFileName(self,'导出乐谱','',filters)
        if path:
            try:
                if Path(path).resolve()==Path(self.score.source).resolve():
                    raise ValueError('导出文件不能覆盖原始素材')
                if not choice.startswith('原始视频') and not self.check_candidates():return
                snapshot=deepcopy(self.score)
                self.progress.setRange(0,0); self.progress.setFormat('转换导出：正在处理…')
                def convert(cancel,progress):
                    publish(path,write,cancel)
                def write(path):
                    if choice.startswith('横向'): export_pdf(snapshot,path,wide=True)
                    elif choice.startswith('原始视频'): export_source_pages(snapshot,path)
                    else: {'.gp':export_gp,'.gp5':export_gp5,'.pdf':export_pdf}[Path(path).suffix.lower()](snapshot,path)
                def completed(result):
                    self.progress.setRange(0,100); self.progress.setValue(100); self.progress.setFormat('转换导出：完成')
                    self.statusBar().showMessage('导出完成；GP/GP5 已重新解析校验')
                self.extras.run(convert,completed)
            except Exception as e:self.error(e)
    def closeEvent(self,e):
        if self.preview_worker and self.preview_worker.isRunning():
            e.ignore(); self.statusBar().showMessage('预览生成中，请完成后关闭'); return
        if self.worker and self.worker.isRunning(): self.cancel(); e.ignore(); self.statusBar().showMessage('正在取消，任务停止后可关闭'); return
        if not self.autosave() and QMessageBox.question(self,'备份失败','自动保存失败，仍要关闭吗？')!=QMessageBox.Yes:
            e.ignore();return
        self.reader.close()
        e.accept()

def main():
    app=QApplication(sys.argv); app.setStyle('Fusion'); window=Window(); window.showMaximized(); sys.exit(app.exec())
if __name__=='__main__': main()
