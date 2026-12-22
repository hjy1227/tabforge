from pathlib import Path
from PySide6.QtCore import QThread,Signal,QSettings,QBuffer,QIODevice,QByteArray
from PySide6.QtWidgets import QFileDialog,QInputDialog,QMessageBox,QLineEdit,QApplication,QDialog,QFormLayout,QSpinBox,QCheckBox,QDialogButtonBox
from .assist import fetch_video,audio_tempo,api_request,validate_endpoint
from .video import is_video
from .inference import remaining_duration,apply_remaining_duration


class Task(QThread):
    progress=Signal(int)
    def __init__(self,fn):
        super().__init__()
        self.fn=fn; self.result=None; self.error=None
    def run(self):
        try: self.result=self.fn(self.isInterruptionRequested,self.progress.emit)
        except Exception as error: self.error=str(error)


class Extras:
    def __init__(self,window):
        self.w=window
        self.settings=QSettings('TabForge','Desktop')
        self.menu=window.menuBar().addMenu('工具')
        for title,fn in [('下载授权视频',self.download),('分析音轨 BPM',self.audio),
                         ('恢复自动保存',window.recover),('重新关联原始素材',window.relink),('导出校对标注',window.export_labels),
                         ('配置 AI 服务',self.configure),('测试 AI 连接',self.test),
                         ('询问 AI 所选音符',self.ask),('切换深浅主题',self.theme),
                         ('确认选中提示已核对',self.confirm_issue),('推断所选小节剩余时值',self.infer),('插入多小节休止',self.multirest),('小节属性与反复',self.measure),('设置作者',self.author),('最近项目',self.recent)]:
            self.menu.addAction(title,fn)

    def run(self,fn,done):
        w=self.w
        if w.worker and w.worker.isRunning(): return
        task=Task(fn); w.worker=task
        w.centralWidget().setEnabled(False); w.menuBar().setEnabled(False)
        w.project_toolbar.setEnabled(False)
        w.cancel_button.setText('取消任务')
        w.cancel_button.setEnabled(True)
        w.cancel_button.show()
        def finished():
            w.finish_recognition()
            if task.isInterruptionRequested() or task.error:
                w.progress.setValue(0); w.progress.setFormat('已取消' if task.isInterruptionRequested() else '任务失败')
            if task.error and not task.isInterruptionRequested(): w.error(task.error)
            elif not task.isInterruptionRequested(): done(task.result)
        task.finished.connect(finished); task.progress.connect(w.progress.setValue)
        w.progress.show()
        w.progress.setValue(0); task.start()

    def download(self):
        url,ok=QInputDialog.getText(self.w,'下载视频','拥有使用权限的视频链接')
        if not ok or not url: return
        directory=QFileDialog.getExistingDirectory(self.w,'保存本地视频')
        if directory: self.run(lambda c,p:fetch_video(url,directory,c,p),self.w.import_image)

    def audio(self):
        path=self.w.score.source
        if not is_video(path): self.w.error('请先导入含音轨的视频'); return
        def done(bpm):
            if QMessageBox.question(self.w,'音轨节拍候选',f'前两分钟估计为 {bpm} BPM，应用到乐谱？')==QMessageBox.Yes:
                self.w.checkpoint(); self.w.score.bpm=bpm; self.w.refresh()
        self.run(lambda c,p:audio_tempo(path,c,p),done)

    def configure(self):
        import keyring
        base,ok=QInputDialog.getText(self.w,'可选 AI','API Base URL',text=self.settings.value('api/base',''))
        if not ok: return
        try:validate_endpoint(base)
        except ValueError as error:self.w.error(error);return
        model,ok=QInputDialog.getText(self.w,'可选 AI','模型名称',text=self.settings.value('api/model',''))
        if not ok: return
        key,ok=QInputDialog.getText(self.w,'Windows 凭据存储','API Key',QLineEdit.Password)
        if not ok or not key: return
        try: keyring.set_password('TabForge',base,key)
        except Exception: self.w.error('无法写入系统凭据存储'); return
        self.settings.setValue('api/base',base); self.settings.setValue('api/model',model)

    def request(self,png=None):
        import keyring
        base=self.settings.value('api/base','')
        if not base: self.w.error('请先配置 AI 服务'); return
        try: key=keyring.get_password('TabForge',base)
        except Exception: key=None
        if not key: self.w.error('请重新配置系统凭据'); return
        model=self.settings.value('api/model','')
        self.run(lambda c,p:None if c() else api_request(base,key,model,png),
                 lambda msg:QMessageBox.information(self.w,'AI 服务',msg))

    def test(self): self.request()

    def ask(self):
        row=self.w.table.currentRow()
        if row<0: self.w.error('先选择有原图坐标的音符'); return
        if self.w.rows[row][2] is None:
            self.w.error('所选事件为休止，没有品位可询问'); return
        self.w.select(row,0)
        mark=self.w.source.mark
        if not mark or self.w.source.original.isNull(): self.w.error('所选音符缺少原图'); return
        x,y,w,h=mark
        pix=self.w.source.original.copy(max(0,int(x-w/2)-4),max(0,int(y-h/2)-4),max(1,int(w)+8),max(1,int(h)+8))
        base=self.settings.value('api/base','')
        if not base: self.w.error('请先配置 AI 服务'); return
        if QMessageBox.question(self.w,'发送局部截图',f'将所选音符的 {pix.width()}×{pix.height()} 像素截图发送至 {base}？')!=QMessageBox.Yes: return
        data=QByteArray(); buffer=QBuffer(data); buffer.open(QIODevice.WriteOnly); pix.save(buffer,'PNG')
        self.request(bytes(data))

    def theme(self):
        dark=not bool(QApplication.instance().styleSheet())
        QApplication.instance().setStyleSheet('QWidget{background:#25282d;color:#f0f1f4} QLineEdit,QTableWidget,QListWidget{background:#30343a} QPushButton{padding:4px}' if dark else '')

    def author(self):
        text,ok=QInputDialog.getText(self.w,'乐谱作者','作者',text=self.w.score.author)
        if ok: self.w.checkpoint(); self.w.score.author=text

    def confirm_issue(self):
        from PySide6.QtCore import Qt
        item=self.w.issues.currentItem()
        if item is None: return
        problem=item.data(Qt.UserRole)
        from .issues import classify_issue
        originals=[p for p in self.w.score.issues if isinstance(p,dict) and classify_issue(p)==problem]
        if not originals:
            self.w.error('这是当前数据的校验错误，请修正红色字段后再生成乐谱'); return
        self.w.checkpoint()
        self.w.score.issues.remove(originals[0])
        self.w.score.history.append(dict(action='confirm_issue',issue=problem))
        self.w.refresh()

    def multirest(self):
        from .structure import insert_rest_measures
        count,ok=QInputDialog.getInt(self.w,'插入多小节休止','在所选小节前插入（未选则追加），小节数',1,1,128)
        if not ok: return
        row=self.w.table.currentRow()
        index=self.w.rows[row][0] if row>=0 else len(self.w.score.measures)
        self.w.checkpoint()
        insert_rest_measures(self.w.score,index,count)
        self.w.refresh()

    def infer(self):
        row=self.w.table.currentRow()
        if row<0: self.w.error('先选择需要推断的小节'); return
        index=self.w.rows[row][0]
        try: event,values,total,remaining=remaining_duration(self.w.score,index)
        except ValueError as error: self.w.error(error); return
        message=(f'第 {index+1} 小节已有时值合计 {total}，剩余 {remaining}。'
                 f'将推断第 {event+1} 个事件。\n'
                 '请确认小节边界完整、没有漏音或遗漏休止，且已有节奏正确。是否应用？')
        if QMessageBox.question(self.w,'核对推断前提',message)!=QMessageBox.Yes: return
        self.w.checkpoint()
        apply_remaining_duration(self.w.score,index)
        self.w.refresh()

    def measure(self):
        row=self.w.table.currentRow()
        if row<0: self.w.error('先选择小节中的音符'); return
        index=self.w.rows[row][0]; measure=self.w.score.measures[index]
        dlg=QDialog(self.w); dlg.setWindowTitle(f'第 {index+1} 小节'); form=QFormLayout(dlg)
        meter=QLineEdit('/'.join(map(str,measure.meter))); form.addRow('独立拍号（空为全曲拍号）',meter)
        tempo=QSpinBox(); tempo.setRange(0,400); tempo.setValue(measure.tempo or 0); form.addRow('BPM 变化（0 为无）',tempo)
        partial=QCheckBox(); partial.setChecked(measure.partial); form.addRow('允许弱起或不完整小节',partial)
        start=QCheckBox(); start.setChecked(measure.repeat_start); form.addRow('反复开始',start)
        end=QSpinBox(); end.setRange(0,32); end.setValue(measure.repeat_end); form.addRow('反复结束演奏次数（0 为无）',end)
        endings=QLineEdit(','.join(str(i+1) for i in range(8) if measure.alternate_ending&(1<<i)))
        form.addRow('房号（1 或 1,2，空为无）',endings)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel); buttons.accepted.connect(dlg.accept); buttons.rejected.connect(dlg.reject); form.addRow(buttons)
        if not dlg.exec(): return
        try:
            parts=list(map(int,meter.text().split('/'))) if meter.text().strip() else []
            if parts and (len(parts)!=2 or not 1<=parts[0]<=32 or parts[1] not in (1,2,4,8,16)): raise ValueError
            if 0<tempo.value()<20 or end.value()==1: raise ValueError
            numbers=[int(x) for x in endings.text().replace('，',',').split(',') if x.strip()]
            if any(n not in range(1,9) for n in numbers): raise ValueError
        except ValueError: self.w.error('请核对拍号、速度或反复次数'); return
        self.w.checkpoint(); measure.meter=parts; measure.tempo=tempo.value() or None
        measure.partial=partial.isChecked(); measure.repeat_start=start.isChecked(); measure.repeat_end=end.value()
        measure.alternate_ending=sum(1<<(n-1) for n in set(numbers)); self.w.refresh()

    def remember(self,path):
        paths=self.settings.value('recent',[],type=list)
        self.settings.setValue('recent',([str(path)]+[p for p in paths if p!=str(path)])[:12])

    def recent(self):
        paths=[p for p in self.settings.value('recent',[],type=list) if Path(p).is_file()]
        if not paths: self.w.error('尚无可打开的最近项目'); return
        path,ok=QInputDialog.getItem(self.w,'最近项目','项目',paths,editable=False)
        if ok: self.w.open_project(path)
