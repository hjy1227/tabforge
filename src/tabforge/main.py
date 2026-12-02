import sys, json
from pathlib import Path
from copy import deepcopy
from dataclasses import asdict
from PySide6.QtCore import Qt, QThread, Signal, QUrl, QTimer
from PySide6.QtGui import QPixmap, QPainter, QPen, QColor, QImage
from PySide6.QtWidgets import QSlider
from .video import is_video, open_video, frame_at, recognize_video, export_source_pages
from .scroll import recognize_scroll
from .pdf_input import recognize_pdf,render_page
from .actions import Extras
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QLabel,QSplitter,QVBoxLayout,QHBoxLayout,QPushButton,QFileDialog,QMessageBox,QTableWidget,QTableWidgetItem,QLineEdit,QSpinBox,QComboBox,QProgressBar,QTextEdit,QListWidget,QListWidgetItem)
from PySide6.QtWebEngineWidgets import QWebEngineView
from .model import Score,Measure,Beat,Note,validate
from .recognition import recognize
from .exporters import export_gp,export_gp5,export_pdf,ROOT

class Source(QLabel):
    def __init__(self):
        super().__init__('导入清晰的四弦 TAB 截图；拖动框选区域')
        self.setMinimumSize(300,180); self.setAlignment(Qt.AlignCenter)
        self.original=QPixmap(); self.crop=None; self.anchor=None; self.end=None; self.mark=None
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
        self.crop=None; self.mark=None; self.update()
    def set_frame(self,frame):
        h,w=frame.shape[:2]
        self.original=QPixmap.fromImage(QImage(frame.data,w,h,frame.strides[0],QImage.Format_BGR888).copy())
        self.mark=None; self.update()
    def geometry_map(self):
        scale=min(self.width()/self.original.width(),self.height()/self.original.height())
        return scale,(self.width()-self.original.width()*scale)/2,(self.height()-self.original.height()*scale)/2
    def paintEvent(self,event):
        if self.original.isNull(): return super().paintEvent(event)
        p=QPainter(self); scale,x,y=self.geometry_map()
        p.drawPixmap(int(x),int(y),int(self.original.width()*scale),int(self.original.height()*scale),self.original)
        p.setPen(QPen(Qt.blue,2))
        if self.crop:
            a,b,w,h=self.crop; p.drawRect(int(x+a*scale),int(y+b*scale),int(w*scale),int(h*scale))
        if self.mark:
            a,b,w,h=self.mark; p.setPen(QPen(Qt.red,2)); p.drawRect(int(x+(a-w/2)*scale),int(y+(b-h/2)*scale),int(w*scale),int(h*scale))
    def mousePressEvent(self,e): self.anchor=e.position()
    def mouseMoveEvent(self,e):
        if self.anchor is None or self.original.isNull(): return
        scale,x,y=self.geometry_map(); end=e.position()
        a=max(0,min(self.original.width(),int((min(self.anchor.x(),end.x())-x)/scale)))
        b=max(0,min(self.original.height(),int((min(self.anchor.y(),end.y())-y)/scale)))
        right=max(a,min(self.original.width(),int((max(self.anchor.x(),end.x())-x)/scale)))
        bottom=max(b,min(self.original.height(),int((max(self.anchor.y(),end.y())-y)/scale)))
        if right-a>10 and bottom-b>10: self.crop=[a,b,right-a,bottom-b]; self.update()
    def mouseReleaseEvent(self,e): self.anchor=None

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

class Window(QMainWindow):
    def __init__(self):
        super().__init__(); self.setWindowTitle('TabForge · 贝斯 TAB 工作台'); self.resize(1400,900); self.setAcceptDrops(True)
        self.score=Score(); self.project=None; self.undo_stack=[]; self.redo_stack=[]; self.worker=None; self.rows=[]; self.loading=False
        toolbar=self.addToolBar('项目'); self.project_toolbar=toolbar
        self.extras=Extras(self)
        for title,fn in [('新建',self.new),('打开项目',self.open_project),('保存',self.save),('导入截图或视频',self.import_image),('开始识别',self.start),('取消',self.cancel),('撤销',self.undo),('重做',self.redo),('导出',self.export)]: toolbar.addAction(title,fn)
        main=QSplitter(); self.setCentralWidget(main)
        self.issues=QListWidget(); self.issues.setWordWrap(True); self.issues.setToolTip('双击问题定位原图与对应音符；无位置信息的全局提示仅显示说明')
        self.issues.itemDoubleClicked.connect(self.locate_issue); main.addWidget(self.issues)
        center=QSplitter(Qt.Vertical); main.addWidget(center)
        self.source=Source(); center.addWidget(self.source)
        self.video_bar=QWidget(); controls=QHBoxLayout(self.video_bar)
        self.video_mode=QComboBox(); self.video_mode.addItems(['固定换页','向左滚动（框选单行）','固定谱面 + 彩色光标']); controls.addWidget(self.video_mode)
        self.play=QPushButton('静音预览'); self.play.setCheckable(True); controls.addWidget(self.play)
        self.timeline=QSlider(Qt.Horizontal); controls.addWidget(self.timeline)
        self.clock=QLabel(); controls.addWidget(self.clock); center.addWidget(self.video_bar)
        self.play_timer=QTimer(self); self.play_timer.setInterval(250)
        self.play_timer.timeout.connect(self.advance_video)
        self.play.toggled.connect(lambda on: self.play_timer.start() if on else self.play_timer.stop())
        self.timeline.valueChanged.connect(self.seek_video)
        self.table=QTableWidget(0,9); self.table.setHorizontalHeaderLabels(['小节','弦 1=最高音','品位','时值分母','节奏来源','置信度','技巧（逗号分隔）','附点','三连音'])
        self.table.cellChanged.connect(self.edit); self.table.cellClicked.connect(self.select); center.addWidget(self.table)
        self.table.setToolTip('可填技巧：闷音、幽灵音、揉弦、制音、重音、击勾弦、滑音。附点或三连音填“是”。')
        self.preview=QWebEngineView(); self.preview.setUrl(QUrl.fromLocalFile(str(ROOT/'web/preview.html'))); center.addWidget(self.preview)
        side=QWidget(); layout=QVBoxLayout(side); main.addWidget(side)
        layout.addWidget(QLabel('识别弦数（五弦请框选 TAB）')); self.strings=QComboBox(); self.strings.addItems(['4','5','6']); layout.addWidget(self.strings)
        self.title=QLineEdit(); self.bpm=QSpinBox(); self.bpm.setRange(20,400); self.bpm.setValue(120)
        self.meter=QLineEdit('4/4'); self.tuning=QLineEdit('43,38,33,28')
        for label,widget in [('曲名',self.title),('BPM（人工设定）',self.bpm),('拍号',self.meter),('调弦 MIDI（高→低）',self.tuning)]: layout.addWidget(QLabel(label)); layout.addWidget(widget)
        for label,fn in [('应用属性',self.properties),('采用所选节奏建议',self.accept_rhythm),('添加音符',self.add),('新增小节',self.add_measure),('所选事件切换休止',self.toggle_rest),('删除所选音符',self.delete),('更新 alphaTab 预览',self.render),('清除框选',self.clear_crop)]:
            button=QPushButton(label); button.clicked.connect(fn); layout.addWidget(button)
        layout.addWidget(QLabel('时值留空 = 未知\n1/4 音符填写 4\n弦号 1 对应最高音弦\n同一事件的音符共享时值\n导出前须解决校验问题'))
        layout.addStretch(); self.progress=QProgressBar(); layout.addWidget(self.progress)
        main.setSizes([220,950,230]); self.refresh()
        self.timer=QTimer(self); self.timer.timeout.connect(self.autosave); self.timer.start(30000)
    def error(self,e): QMessageBox.warning(self,'TabForge',str(e))
    def checkpoint(self): self.undo_stack.append(deepcopy(self.score)); self.redo_stack.clear()
    def new(self):
        self.checkpoint(); self.score=Score(); self.project=None; self.source.original=QPixmap(); self.source.update(); self.refresh()
    def import_image(self,path=None):
        if self.worker and self.worker.isRunning(): return
        if not path: path=QFileDialog.getOpenFileName(self,'导入截图、PDF 或视频','','本地素材 (*.pdf *.png *.jpg *.jpeg *.webp *.mp4 *.mov *.mkv *.avi *.webm)')[0]
        if path:
            try:
                self.source.load(path); self.checkpoint(); self.project=None; self.score=Score(title=Path(path).stem,source=str(Path(path).resolve())); self.refresh()
            except Exception as e: self.error(e)
    def clear_crop(self): self.source.crop=None; self.source.update()
    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls(): e.acceptProposedAction()
    def dropEvent(self,e): self.import_image(e.mimeData().urls()[0].toLocalFile())
    def start(self):
        if not self.score.source or self.worker and self.worker.isRunning(): return
        if self.strings.currentText()=='5' and not self.source.crop:
            self.error('五弦 TAB 与五线谱线数相同，请先框选 TAB 区域'); return
        self.worker=Worker(self.score.source,self.source.crop,self.video_mode.currentIndex() if is_video(self.score.source) else 0,int(self.strings.currentText()))
        self.play.setChecked(False)
        self.progress.setValue(0)
        self.centralWidget().setEnabled(False)
        self.menuBar().setEnabled(False)
        for action in self.project_toolbar.actions(): action.setEnabled(action.text()=='取消')
        self.worker.finished.connect(self.finish_recognition)
        self.worker.done.connect(self.recognized); self.worker.failed.connect(self.error); self.worker.progress.connect(self.progress.setValue)
        self.worker.start(); self.statusBar().showMessage('正在本地 CPU 识别；节奏需人工核对')
    def cancel(self):
        if self.worker: self.worker.requestInterruption()
    def finish_recognition(self):
        self.centralWidget().setEnabled(True)
        self.menuBar().setEnabled(True)
        for action in self.project_toolbar.actions(): action.setEnabled(True)
    def recognized(self,s):
        self.checkpoint(); self.score=s; self.refresh(); self.autosave()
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
            with open_video(self.score.source) as (cap,fps,count):
                self.source.set_frame(frame_at(cap,index))
                self.clock.setText(f'{index/fps:.1f} / {count/fps:.1f} 秒')
        except ValueError as error:
            self.play.setChecked(False); self.statusBar().showMessage(str(error))
    def locate_frame(self,index):
        if index is not None:
            self.play.setChecked(False); self.timeline.setValue(index)
    def refresh(self):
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
            self.play.setChecked(False)
            self.timeline_path=self.score.source
            if video or pdf:
                self.timeline.setRange(0,self.source.count-1); self.timeline.setValue(0); self.seek_video(0)
        self.loading=True; self.title.setText(self.score.title); self.bpm.setValue(self.score.bpm); self.meter.setText(f'{self.score.numerator}/{self.score.denominator}'); self.tuning.setText(','.join(map(str,self.score.tuning)))
        self.rows=[(mi,bi,ni) for mi,m in enumerate(self.score.measures) for bi,b in enumerate(m.beats) for ni,n in enumerate(b.notes)]
        self.table.setRowCount(len(self.rows))
        for row,(mi,bi,ni) in enumerate(self.rows):
            b=self.score.measures[mi].beats[bi]; n=b.notes[ni]
            values=[mi+1,n.string,'' if n.fret is None else n.fret,'' if b.denominator is None else b.denominator,('休止 · ' if b.rest else '')+b.rhythm_origin,round(n.confidence.get('fret',0),2)]
            for col,value in enumerate(values):
                if col==4 and b.denominator is None and b.suggested_denominator:
                    value=f'连梁提示 1/{b.suggested_denominator}（待确认）'
                elif col==4 and b.rhythm_origin=='auto_beam':
                    value='自动识别 · 单连梁（需核对）'
                elif col==4 and b.rhythm_origin=='auto_head_stem':
                    value='自动识别 · 符头与符干（需核对）'
                elif col==4 and b.rhythm_origin=='auto_flag':
                    value='自动识别 · 单符尾（需核对）'
                elif col==4 and b.rhythm_origin=='inferred_remainder':
                    value='推断 · 小节剩余时值'
                item=QTableWidgetItem(str(value))
                if col in (4,5): item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if not n.manual and (n.confidence.get('fret',0)<.9 or b.denominator is None): item.setBackground(QColor('#fff0ce'))
                self.table.setItem(row,col,item)
            for col,value in enumerate([','.join(n.effects),'是' if b.dotted else '否','是' if b.triplet else '否'],6):
                self.table.setItem(row,col,QTableWidgetItem(value))
        problems=self.score.issues+validate(self.score,detailed=True)
        self.issues.clear()
        for problem in problems:
            problem=problem if isinstance(problem,dict) else {'message':problem}
            item=QListWidgetItem(problem['message']); item.setData(Qt.UserRole,problem); self.issues.addItem(item)
        self.statusBar().showMessage(f'{len(self.score.measures)} 小节 · {len(self.rows)} 音符 · {len(problems)} 项提示 · CPU')
        self.loading=False
    def locate_issue(self,item):
        problem=item.data(Qt.UserRole) or {}; mi=problem.get('measure'); bi=problem.get('beat'); ni=problem.get('note')
        if mi is not None and 0<=mi<len(self.score.measures):
            self.locate_frame(self.score.measures[mi].frame)
            candidates=[(row,pos) for row,pos in enumerate(self.rows) if pos[0]==mi and (bi is None or pos[1]==bi) and (ni is None or pos[2]==ni)]
            if candidates:
                row,_=candidates[0]; self.table.selectRow(row); self.table.scrollToItem(self.table.item(row,0)); self.select(row,0)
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
        self.statusBar().showMessage('已定位：'+problem.get('message',''))
    def edit(self,row,col):
        if self.loading or col not in (0,1,2,3,6,7,8): return
        try:
            text=self.table.item(row,col).text().strip(); value=int(text) if col<=3 and text else text or None
            if col==6:
                effects=list(dict.fromkeys(t.strip() for t in text.replace('，',',').split(',') if t.strip()))
                if set(effects)-{'闷音','幽灵音','揉弦','制音','重音','击勾弦','滑音'}: raise ValueError('技巧名称无效，请参照表格提示')
            if col in (7,8) and text not in ('是','否'): raise ValueError('请输入是或否')
            if col==0 and (value is None or not 1<=value<=len(self.score.measures)): raise ValueError('先新增目标小节，再修改小节号；整个同时事件一起移动')
            if col==1 and value not in range(1,len(self.score.tuning)+1): raise ValueError('弦号超出当前调弦范围')
            if col==2 and (value is None or not 0<=value<=36): raise ValueError('品位应为 0–36')
            if col==3 and value not in (None,1,2,4,8,16,32): raise ValueError('时值分母无效')
            self.checkpoint(); mi,bi,ni=self.rows[row]; b=self.score.measures[mi].beats[bi]; n=b.notes[ni]
            if col==0 and value!=mi+1: self.score.measures[mi].beats.pop(bi); self.score.measures[value-1].beats.append(b)
            if col==1: n.string=value
            if col==2: n.fret=value
            if col==3: b.denominator=value; b.rhythm_origin='manual'
            if col==6: n.effects=effects
            if col==7: b.dotted=text=='是'
            if col==8: b.triplet=text=='是'
            n.manual=True; self.score.history.append({'action':'edit','measure':mi,'beat':bi,'note':ni,'field':col,'value':value}); self.refresh()
        except Exception as e: self.error(e); self.refresh()
    def select(self,row,col):
        mi,bi,ni=self.rows[row]; measure=self.score.measures[mi]; beat=measure.beats[bi]
        self.locate_frame(beat.onset_frame if beat.onset_frame is not None else measure.frame)
        self.source.mark=self.score.measures[mi].beats[bi].notes[ni].source; self.source.update()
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
        beat.rhythm_origin='confirmed_beam'
        self.score.history.append(dict(action='accept_rhythm',measure=mi,beat=bi,value=beat.denominator))
        self.refresh()
    def toggle_rest(self):
        row=self.table.currentRow()
        if row<0: return
        self.checkpoint(); mi,bi,ni=self.rows[row]; b=self.score.measures[mi].beats[bi]; b.rest=not b.rest; self.refresh()
    def delete(self):
        row=self.table.currentRow()
        if row<0:return
        self.checkpoint(); mi,bi,ni=self.rows[row]; b=self.score.measures[mi].beats[bi]; b.notes.pop(ni)
        if not b.notes: self.score.measures[mi].beats.pop(bi)
        self.refresh()
    def properties(self):
        try:
            n,d=map(int,self.meter.text().split('/')); tuning=list(map(int,self.tuning.text().split(',')))
            if n<1 or d not in (1,2,4,8,16) or len(tuning) not in (4,5,6) or any(not 0<=t<=127 for t in tuning): raise ValueError('拍号或调弦无效')
            self.checkpoint(); self.score.title=self.title.text(); self.score.bpm=self.bpm.value(); self.score.numerator=n; self.score.denominator=d; self.score.tuning=tuning; self.refresh()
        except Exception as e:self.error(e)
    def undo(self):
        if self.undo_stack: self.redo_stack.append(deepcopy(self.score)); self.score=self.undo_stack.pop(); self.refresh()
    def redo(self):
        if self.redo_stack: self.undo_stack.append(deepcopy(self.score)); self.score=self.redo_stack.pop(); self.refresh()
    def save(self):
        path=self.project or QFileDialog.getSaveFileName(self,'保存项目','','TabForge (*.json)')[0]
        if path:
            try: self.score.save(path); self.project=path; self.extras.remember(path)
            except Exception as e:self.error(e)
    def autosave(self):
        if self.score.measures:
            try:
                (ROOT/'output').mkdir(exist_ok=True); self.score.save(str(self.project)+'.autosave.json' if self.project else ROOT/'output/recovery.autosave.json')
            except Exception as e:self.statusBar().showMessage(f'自动保存失败：{e}')
    def open_project(self,path=None):
        path=path or QFileDialog.getOpenFileName(self,'打开项目或自动保存','','项目 (*.json)')[0]
        if path:
            try:
                s=Score.load(path); self.checkpoint(); self.score=s; self.project=path
                if Path(s.source).is_file(): self.source.load(s.source); self.source.crop=s.crop or None
                self.refresh()
                self.extras.remember(path)
            except Exception as e:self.error(e)
    def render(self):
        # Construct alphaTex from confirmed internal events, never from OCR text.
        if validate(self.score): self.error('\n'.join(validate(self.score))); return
        tune=' '.join(str(t) for t in self.score.tuning)
        # Use GP bytes for the exact same model mapping as export.
        try:
            import base64
            (ROOT/'output').mkdir(exist_ok=True); path=ROOT/'output/preview.gp5'; export_gp5(self.score,path)
            self.preview.page().runJavaScript('loadScore('+json.dumps(base64.b64encode(path.read_bytes()).decode())+')')
        except Exception as e:self.error(e)
    def export(self):
        filters='Guitar Pro (*.gp);;Guitar Pro 5 (*.gp5);;排版乐谱 PDF (*.pdf);;横向 TAB PDF (*.pdf)'
        if self.score.pages: filters+=';;原始视频谱页 PDF (*.pdf)'
        path,choice=QFileDialog.getSaveFileName(self,'导出乐谱','',filters)
        if path:
            try:
                if Path(path).resolve()==Path(self.score.source).resolve():
                    raise ValueError('导出文件不能覆盖原始素材')
                if choice.startswith('横向'):
                    export_pdf(self.score,path,wide=True); self.statusBar().showMessage('横向 PDF 已导出'); return
                if choice.startswith('原始视频'):
                    export_source_pages(self.score,path); self.statusBar().showMessage('原始视频谱页 PDF 已导出'); return
                {'.gp':export_gp,'.gp5':export_gp5,'.pdf':export_pdf}[Path(path).suffix.lower()](self.score,path); self.statusBar().showMessage('导出完成；GP/GP5 已重新解析校验')
            except Exception as e:self.error(e)
    def closeEvent(self,e):
        if self.worker and self.worker.isRunning(): self.cancel(); e.ignore(); self.statusBar().showMessage('正在取消，任务停止后可关闭'); return
        self.autosave(); e.accept()

def main():
    app=QApplication(sys.argv); app.setStyle('Fusion'); window=Window(); window.show(); sys.exit(app.exec())
if __name__=='__main__': main()
