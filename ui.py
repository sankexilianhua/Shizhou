from datetime import date
from math import pi, sin

from PyQt5.QtCore import QEasingCurve, QRectF, Qt, QTime, QTimeLine, QSize, QTimer
from PyQt5.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFileDialog, QFrame, QHBoxLayout,
                             QInputDialog, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
                             QScrollArea, QSizePolicy, QTabWidget, QTimeEdit, QVBoxLayout, QWidget)

from store import AREAS, DESK_SLOTS, KINDS, project_name


COLORS = {'工作': ('#335f9b', '#e8f0fc'), '学习': ('#16755b', '#dcf3e9'), '生活': ('#a45928', '#ffecd9')}
PROJECT_COLORS = (('#2b559b', '#e4edff'), ('#71459f', '#f1e8fc'), ('#965008', '#ffefd2'),
                  ('#12685d', '#d4f4e9'), ('#a23e59', '#ffe4ed'), ('#126382', '#d9f3fa'),
                  ('#606817', '#f1f5ce'), ('#92412e', '#ffe7df'), ('#4c518e', '#eaebff'))
LABELS = {'task': '任务', 'event': '日程', 'note': '随手记'}
STYLE = '''
QWidget { color:#233b37; font-family:'Microsoft YaHei UI'; font-size:14px; }
QWidget#base, QDialog { background:#f4f6f2; }
QFrame#sidebar { background:#153f39; }
QFrame#deskHeader { background:#154c43; border-radius:13px; }
QLabel#clock { font-family:'Segoe UI'; font-size:32px; font-weight:600; color:white; }
QPushButton#deskAction { color:white; background:#306559; border:none; padding:7px 10px; }
QPushButton#deskAction:hover { background:#427d6e; }
QLabel#time { font-family:'Segoe UI'; font-size:16px; font-weight:600; color:#215e51; }
QLabel#muted { color:#85938f; font-size:12px; }
QPushButton#filter { background:#f2f5f3; color:#4a605b; padding:6px 8px; border:none; font-size:13px; }
QPushButton#filter:hover { background:#dbece5; }
QFrame#card { background:white; border:1px solid #e1e7e2; border-radius:13px; }
QFrame#day { background:white; border:1px solid #e2e8e3; border-radius:10px; }
QFrame#today { background:#f0fbf5; border:1px solid #55aa88; border-radius:10px; }
QLabel { background:transparent; border:none; }
QLabel#title { font-size:23px; font-weight:bold; }
QLabel#head { font-size:16px; font-weight:bold; }
QLabel#sub { font-size:12px; color:#60746d; }
QLabel#brand { font-size:24px; font-weight:bold; color:white; }
QLabel#light { color:#a7cbc1; font-size:12px; }
QPushButton { background:#fff; border:1px solid #dde6df; padding:7px 12px; border-radius:7px; }
QPushButton:hover { background:#e4f2ea; color:#12664f; }
QPushButton#primary { background:#14765d; color:white; border:none; padding:9px 14px; font-weight:bold; }
QPushButton#primary:hover { background:#0c5f4a; }
QPushButton#nav, QPushButton#active { text-align:left; padding:12px 14px; border:none; background:transparent; color:#c2dbd4; }
QPushButton#active, QPushButton#nav:hover { background:#306256; color:white; }
QPushButton#active { font-weight:bold; }
QPushButton#link, QPushButton#small, QPushButton#item { background:transparent; border:none; color:#197358; padding:4px; }
QPushButton#item { text-align:left; color:#233b37; padding:5px 3px; }
QPushButton#small { font-size:12px; }
QPushButton#link:hover, QPushButton#small:hover, QPushButton#item:hover { background:#edf5ef; }
QPushButton#danger { color:#b14432; }
QLineEdit, QPlainTextEdit, QDateEdit, QTimeEdit, QComboBox { background:white; padding:8px; border:1px solid #dce5dd; border-radius:7px; selection-background-color:#257d65; }
QLineEdit:focus, QPlainTextEdit:focus { border-color:#55aa88; }
QScrollArea, QScrollArea > QWidget > QWidget { border:none; background:transparent; }
QScrollBar:vertical { width:7px; background:transparent; }
QScrollBar::handle:vertical { background:#d0ddd5; min-height:22px; border-radius:3px; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height:0; }
QMenu { background:white; padding:4px; }
QMenu::item { padding:8px 20px; }
QMenu::item:selected { background:#e4f2ea; }
'''


BELL_TEMPLATE = b'''
<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 240 240'>
<defs>
 <radialGradient id='gold' cx='0.37' cy='0.30' r='0.74'>
  <stop stop-color='#fff5a1'/><stop offset='.47' stop-color='#ffda55'/><stop offset='.82' stop-color='#ffb12b'/><stop offset='1' stop-color='#ef8123'/>
 </radialGradient>
 <linearGradient id='blue' x1='0' y1='0' x2='0.3' y2='1'>
  <stop stop-color='#648eff'/><stop offset='.46' stop-color='#355de1'/><stop offset='1' stop-color='#192f99'/>
 </linearGradient>
 <linearGradient id='wool' x1='0' y1='0' x2='0' y2='1'>
  <stop stop-color='#fff'/><stop offset='.6' stop-color='#fffef9'/><stop offset='1' stop-color='#cfdefb'/>
 </linearGradient>
</defs>
<g stroke='#21274a' stroke-linejoin='round' stroke-linecap='round' stroke-width='5.4'>
%s
</g>
</svg>'''
SCARF_SVG = BELL_TEMPLATE % b'''
 <path d='M108 73 Q64 75 49 101 Q33 128 10 115 L21 98 10 86 Q39 87 54 74 Q79 54 108 73Z' fill='url(#blue)'/>
 <path d='M88 77 Q48 90 41 124 Q37 144 18 154 L38 159 42 177 Q76 166 77 125 Q78 95 109 86Z' fill='url(#blue)'/>
 <path d='M34 95 Q51 88 63 81 M38 145 Q49 133 51 118' stroke='#87b1ff' stroke-width='4' fill='none'/>
 <path d='M74 66 C57 56 63 33 82 33 C83 18 98 11 112 17 C122 1 149 5 156 22 C176 17 190 35 183 48 C198 58 189 77 175 80 L86 79Z' fill='url(#wool)'/>
 <path d='M107 42 C93 30 107 13 120 14 C144 11 154 39 134 47 C124 51 116 43 120 36' fill='url(#wool)' stroke-width='4.3'/>
 <path d='M65 58 Q71 48 84 51 Q131 64 179 49 Q193 45 197 61 Q203 78 184 85 Q129 106 73 85 Q56 78 65 58Z' fill='url(#blue)'/>
 <path d='M79 60 Q127 73 181 57' stroke='#8db9ff' stroke-width='4' fill='none'/>
'''
BELL_SVG = BELL_TEMPLATE % b'''
 <path d='M112 89 L112 78 C112 61 145 60 146 78 L146 92 L135 94 L135 80 Q130 73 124 80 L124 94Z' fill='#ffc444' stroke-width='4.6'/>
 <circle cx='130' cy='153' r='74' fill='url(#gold)'/>
 <path d='M68 170 C80 203 116 218 153 207 Q181 199 196 166 C187 212 135 237 95 211 Q74 198 68 170Z' stroke='none' fill='#ffdf60'/>
 <path d='M68 144 C73 107 103 87 133 88' stroke='#fff4a5' stroke-width='5' fill='none'/>
 <path d='M169 103 Q188 116 191 140' stroke='#fff0a1' stroke-width='4.5' fill='none'/>
 <ellipse cx='95' cy='120' rx='15' ry='11' fill='#fffef3' stroke='none' transform='rotate(-36 95 120)'/>
 <circle cx='79' cy='143' r='5.3' fill='#fffef3' stroke='none'/>
 <path d='M133 162 L133 224' fill='none' stroke='#cc7420' stroke-width='10'/>
 <circle cx='131' cy='160' r='21' fill='#ec9223' stroke='none'/>
 <path d='M130 160 L130 225' fill='none' stroke='#2a2330' stroke-width='7.2'/>
 <circle cx='130' cy='157' r='19' fill='#292434' stroke='none'/>
 <path d='M118 154 Q122 144 134 146' stroke='#554455' stroke-width='3.8' fill='none'/>
'''


class DeskPet(QPushButton):
    size_full = 80
    peek_width = 48

    def __init__(self):
        super().__init__()
        self.setAccessibleName('展开拾周')
        self.scarf = QSvgRenderer(SCARF_SVG, self)
        self.bell = QSvgRenderer(BELL_SVG, self)
        self.swing = QTimeLine(1200, self)
        self.swing.setEasingCurve(QEasingCurve.Linear)
        self.swing.setUpdateInterval(32)
        self.swing.valueChanged.connect(lambda value: self.update())
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.setInterval(12000)
        self.idle.timeout.connect(self.sway)
        self.swing.finished.connect(self.idle.start)
        self.set_side(0)

    def sway(self):
        if self.isVisible():
            self.idle.stop()
            self.swing.start()

    def rest(self):
        self.idle.stop()
        self.swing.stop()
        self.swing.setCurrentTime(0)

    def showEvent(self, event):
        super().showEvent(event)
        self.sway()

    def hideEvent(self, event):
        self.rest()
        super().hideEvent(event)

    def set_side(self, side):
        self.side = side
        self.setFixedSize(self.peek_width if side else self.size_full, self.size_full)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        if self.side == 1:
            painter.translate(self.width(), 0)
            painter.scale(-1, 1)
        phase = self.swing.currentValue()
        angle = 12 * sin(5 * pi * phase) * (1 - phase) ** 2
        painter.translate(min(angle, 0) * (0.44 if self.side else 0.19), -max(angle, 0) * 0.1)
        if self.side:
            painter.translate(10.6, 42.2)
            painter.rotate(-29)
            radius = 44.1
        else:
            painter.translate(44.4, 41.6)
            painter.rotate(-10)
            radius = 42.8
        painter.scale(radius / 120, radius / 120)
        painter.translate(-120, -120)
        bounds = QRectF(0, 0, 240, 240)
        self.scarf.render(painter, bounds)
        painter.translate(130, 78)
        painter.rotate(angle)
        painter.translate(-130, -78)
        self.bell.render(painter, bounds)
        if 0.42 < phase < 0.86:
            shine = sin(pi * (phase - 0.42) / 0.44) ** 2
            painter.translate(169, 123)
            painter.scale(shine, shine)
            star = QPainterPath()
            star.moveTo(0, -24)
            star.quadTo(2, -3, 18, 0)
            star.quadTo(2, 3, 0, 24)
            star.quadTo(-2, 3, -18, 0)
            star.quadTo(-2, -3, 0, -24)
            painter.fillPath(star, QColor('#fffef3'))


def icon(code, color='#d5eae5', logo=False):
    bitmap = QPixmap(64, 64)
    bitmap.fill(Qt.transparent)
    painter = QPainter(bitmap)
    painter.setRenderHint(QPainter.Antialiasing)
    if logo:
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#18795d'))
        painter.drawRoundedRect(0, 0, 64, 64, 16, 16)
    font = QFont('Segoe MDL2 Assets')
    font.setPixelSize(47 if logo else 53)
    painter.setFont(font)
    painter.setPen(QColor(color))
    painter.drawText(bitmap.rect(), Qt.AlignCenter, chr(code))
    painter.end()
    return QIcon(bitmap)


def box(horizontal=False, margin=0, gap=8, name=''):
    frame = QFrame()
    frame.setObjectName(name)
    layout = QHBoxLayout(frame) if horizontal else QVBoxLayout(frame)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(gap)
    return frame, layout


def label(text, name=''):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setText(text)
    widget.setObjectName(name)
    return widget


class Clock(QLabel):
    def __init__(self):
        super().__init__()
        self.setObjectName('clock')
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.tick()

    def tick(self):
        now = QTime.currentTime()
        self.setText(now.toString('HH:mm'))
        self.timer.start(60000 - now.second() * 1000 - now.msec() + 50)


def button(text, action, name='', glyph=None):
    widget = QPushButton(text.replace('&', '&&'))
    widget.setObjectName(name)
    widget.setCursor(Qt.PointingHandCursor)
    widget.setAutoDefault(False)
    widget.clicked.connect(lambda checked=False: action())
    if glyph:
        widget.setIcon(icon(glyph))
        widget.setIconSize(QSize(20, 20))
    return widget


class Elided(QPushButton):
    def __init__(self, text, action, name='item'):
        super().__init__()
        self.full = ' '.join(text.splitlines())
        self.setObjectName(name)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setToolTip(text)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda checked=False: action())

    def resizeEvent(self, event):
        self.setText(self.fontMetrics().elidedText(self.full, Qt.ElideRight, max(0, self.width()-12)).replace('&', '&&'))
        super().resizeEvent(event)


class ListScroll(QScrollArea):
    pending_position = None
    pending_row = None

    def position(self):
        if self.pending_position is not None:
            return self.pending_position
        return self.verticalScrollBar().value()

    def restore_position(self, position):
        if self.isVisible():
            self.verticalScrollBar().setValue(position)
        else:
            self.pending_position = position

    def reveal(self, row):
        if self.isVisible():
            self.ensureWidgetVisible(row, 0, 6)
        else:
            self.pending_row = row

    def showEvent(self, event):
        super().showEvent(event)
        if self.pending_position is not None:
            self.verticalScrollBar().setValue(self.pending_position)
            self.pending_position = None
        if self.pending_row is not None:
            self.ensureWidgetVisible(self.pending_row, 0, 6)
            self.pending_row = None


def scroll(layout, name):
    view = ListScroll()
    view.setObjectName(name)
    view.setWidgetResizable(True)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    inner, contents = box(gap=4)
    inner.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    view.setWidget(inner)
    layout.addWidget(view, 1)
    return contents


def project_colors(projects):
    return {**COLORS, **{name: PROJECT_COLORS[(key - 1) % len(PROJECT_COLORS)] for name, key in projects.items()}}


def tag(area, done=False, palette=COLORS, compact=False):
    widget = label(area)
    colors = ('#71817c', '#eff2f1') if done else palette[area]
    widget.setStyleSheet('color:%s;background:%s;font-size:12px;padding:3px 6px;border-radius:5px;' % colors)
    if compact:
        widget.ensurePolished()
        widget.setText(widget.fontMetrics().elidedText(area, Qt.ElideRight, 60))
        widget.setToolTip(area)
    return widget


def combo(items, current):
    widget = QComboBox()
    widget.addItems(items)
    widget.setCurrentText(current)
    return widget


def ask_project(owner, existing, old=None):
    text = old or ''
    while True:
        text, accepted = QInputDialog.getText(owner, '重命名标签' if old else '新增工作标签',
                                              '标签名称（最多 12 个字）', text=text)
        if not accepted:
            return None
        try:
            return project_name(text, (name for name in existing if name != old))
        except ValueError as error:
            QMessageBox.warning(owner, '请修改标签名', str(error))


class Editor(QDialog):
    def __init__(self, owner, store, category, day, row=None, parent=None):
        super().__init__(owner)
        self.store, self.category, self.row, self.parent_key = store, category, row, parent
        self.saved_key = None
        self.setWindowTitle(('编辑' if row else '新建') + ('子任务' if parent else LABELS[category]))
        self.setMinimumWidth(410)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.setSpacing(14)
        layout.addWidget(label(self.windowTitle(), 'title'))
        root = store.get(parent) if parent else None
        if root:
            layout.addWidget(label('所属任务  /  ' + root['title'][:20], 'sub'))
            day = date.fromisoformat(root['day'])
        self.text = QPlainTextEdit() if category == 'note' else QLineEdit()
        self.text.setPlaceholderText('写下此刻的想法…' if category == 'note' else '输入' + LABELS[category] + '名称')
        if row:
            if category == 'note':
                self.text.setPlainText(row['title'])
            else:
                self.text.setText(row['title'])
            day = date.fromisoformat(row['day'])
        layout.addWidget(self.text)
        fields, line = box(True)
        self.day = QDateEdit(day)
        self.day.setDisplayFormat('yyyy-MM-dd')
        self.day.setCalendarPopup(True)
        if category == 'task':
            line.addWidget(label('开始', 'sub'))
            self.day.setAccessibleName('开始日期')
        line.addWidget(self.day, 1)
        if category == 'task':
            line.addWidget(label('结束', 'sub'))
            plan = row or root
            self.end_day = QDateEdit(date.fromisoformat(plan['end_day']) if plan and plan['end_day'] else day)
            self.end_day.setAccessibleName('结束日期')
            self.end_day.setDisplayFormat('yyyy-MM-dd')
            self.end_day.setCalendarPopup(True)
            line.addWidget(self.end_day, 1)
            layout.addWidget(fields)
            fields, line = box(True)
            self.duration = label('', 'sub')
            line.addWidget(self.duration, 1)
            self.day.dateChanged.connect(self.update_duration)
            self.end_day.dateChanged.connect(self.update_duration)
            self.update_duration()
            line.addWidget(label('分类', 'sub'))
        self.area = combo(AREAS, row['area'] if row else root['area'] if root else AREAS[0])
        line.addWidget(self.area)
        if category == 'event':
            self.clock = QTimeEdit(QTime.fromString(row['clock'] if row else '09:00', 'HH:mm'))
            self.clock.setDisplayFormat('HH:mm')
            self.clock.setWrapping(True)
            line.addWidget(self.clock)
        if category == 'note':
            self.kind = combo(('自动归类',) + KINDS, row['kind'] if row else '自动归类')
            line.addWidget(self.kind)
        layout.addWidget(fields)
        project_bar, project_line = box(True)
        project_line.addWidget(label('工作标签', 'sub'))
        selected = row['project'] if row else root['project'] if root else None
        self.projects = tuple(store.projects)
        self.new_projects = []
        self.project = combo(('自动识别', '不加标签') + self.projects, selected or ('不加标签' if row else '自动识别'))
        project_line.addWidget(self.project, 1)
        self.project_hint = label('', 'sub')
        project_line.addWidget(self.project_hint)
        project_line.addWidget(button('＋ 标签', self.add_project, 'link'))
        layout.addWidget(project_bar)
        self.area.currentTextChanged.connect(lambda area: project_bar.setVisible(area == '工作'))
        project_bar.setVisible(self.area.currentText() == '工作')
        self.text.textChanged.connect(self.preview)
        self.project.currentIndexChanged.connect(self.preview)
        self.preview()
        if category == 'event':
            quick, times = box(True, gap=4)
            times.addWidget(label('快捷时间', 'sub'))
            for stamp in ('09:00', '10:30', '14:00', '16:00', '现在'):
                times.addWidget(button(stamp, lambda value=stamp: self.clock.setTime(
                    QTime.currentTime() if value == '现在' else QTime.fromString(value, 'HH:mm')), 'filter'))
            layout.addWidget(quick)
        actions, line = box(True)
        if row:
            line.addWidget(button('删除', self.remove, 'danger'))
        line.addStretch()
        line.addWidget(button('取消', self.reject))
        submit = button('保存', self.save, 'primary')
        submit.setDefault(True)
        line.addWidget(submit)
        layout.addWidget(actions)
        self.text.setFocus()

    def update_duration(self):
        start = self.day.date()
        self.end_day.setMinimumDate(start)
        days = start.daysTo(self.end_day.date()) + 1
        self.duration.setText('共 {} 天 · 每天独立勾选'.format(days))

    def content(self):
        return self.text.toPlainText() if self.category == 'note' else self.text.text()

    def add_project(self):
        name = ask_project(self, self.projects + tuple(self.new_projects))
        if name:
            self.new_projects.append(name)
            self.project.addItem(name)
            self.project.setCurrentText(name)

    def work_tag(self):
        if self.project.currentIndex() == 0:
            content = self.content().casefold()
            matches = [name for name in (*self.projects, *self.new_projects) if name.casefold() in content]
            return matches[0] if len(matches) == 1 else ''
        return self.project.currentText() if self.project.currentIndex() > 1 else ''

    def preview(self):
        self.project_hint.setText((self.work_tag() or '可手动选择') if self.project.currentIndex() == 0 else '')

    def save(self):
        title = self.content()
        if not title.strip():
            self.text.setFocus()
            return
        kind = self.kind.currentText() if self.category == 'note' and self.kind.currentIndex() else ''
        clock = self.clock.time().toString('HH:mm') if self.category == 'event' else ''
        project = self.work_tag()
        start = self.day.date().toPyDate()
        end_day = self.end_day.date().toPyDate() if self.category == 'task' else None
        if self.row and not self.row['end_day'] and start == end_day and self.row['day'] == start.isoformat():
            end_day = None
        self.saved_key = self.store.save(
            self.category, title, start, self.area.currentText(), clock, kind, self.parent_key,
            self.row['id'] if self.row else None, project,
            new_projects=[project] if project in self.new_projects else (), end_day=end_day)
        self.accept()

    def remove(self):
        warning = '确认删除这条记录？' if self.category != 'task' else '确认删除此任务及其全部子任务？'
        if QMessageBox.question(self, '删除确认', warning, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.store.delete(self.row['id'])
            self.accept()


class Settings(QDialog):
    def __init__(self, owner, store):
        super().__init__(owner)
        self.store = store
        preferences = store.preferences
        self.setWindowTitle('拾周 · 设置')
        self.setMinimumWidth(590)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 20)
        outer.setSpacing(14)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)
        general, layout = box(margin=14, gap=12)
        self.tabs.addTab(general, '标签与文件夹')
        layout.addWidget(label('工作标签', 'head'))
        self.changes = []
        self.projects = list(store.projects)
        row, line = box(True)
        self.project = combo(self.projects, self.projects[0] if self.projects else '')
        line.addWidget(self.project, 1)
        line.addWidget(button('＋ 新增', self.add_project))
        self.rename = button('改名', self.rename_project)
        self.remove = button('删除', self.remove_project, 'danger')
        line.addWidget(self.rename)
        line.addWidget(self.remove)
        layout.addWidget(row)
        self.update_actions()
        layout.addWidget(label('保存设置后生效。改名同步更新已有记录；删除仅移除标签，保留记录。', 'sub'))
        layout.addWidget(label('文件夹  /  Markdown 副本', 'head'))
        layout.addWidget(label('原始记录保留在本机数据库。选好目录后同步已有内容，留空则停止导出。', 'sub'))
        self.folders = []
        for title, value in [('随手记', preferences.notes), ('日记与复盘', preferences.journals)]:
            row, line = box(True)
            caption = label(title)
            caption.setFixedWidth(80)
            line.addWidget(caption)
            field = QLineEdit(value)
            field.setClearButtonEnabled(True)
            field.setPlaceholderText('仅保存在本机数据库')
            self.folders.append(field)
            line.addWidget(field, 1)
            line.addWidget(button('选择文件夹', lambda target=field: self.browse(target)))
            layout.addWidget(row)
        layout.addWidget(label('每个周期独立建子文件夹，按日期命名。外部修改不会导回，也不会被覆盖。', 'sub'))
        layout.addStretch()
        ai, layout = box(margin=14, gap=10)
        self.tabs.addTab(ai, 'AI 复盘')
        layout.addWidget(label('AI 复盘  /  Chat Completions 兼容接口', 'head'))
        layout.addWidget(label('请使用可信服务商提供的地址和模型名。保存不会联网或验证余额。', 'sub'))
        layout.addWidget(label('接口地址（HTTPS）'))
        self.endpoint = QLineEdit(preferences.endpoint)
        self.endpoint.setPlaceholderText('https://api.example.com/v1 或完整的 /chat/completions 地址')
        layout.addWidget(self.endpoint)
        layout.addWidget(label('模型 ID'))
        self.model = QLineEdit(preferences.model)
        self.model.setPlaceholderText('填写服务商后台的模型标识')
        layout.addWidget(self.model)
        layout.addWidget(label('API Key  ·  仅由当前 Windows 用户加密保存，不随数据库备份'))
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText('已加密保存 · 留空不更换' if preferences.encrypted_key else 'API Key（可选）')
        layout.addWidget(self.key)
        self.clear = QCheckBox('移除已保存的密钥')
        self.clear.setVisible(bool(preferences.encrypted_key))
        self.clear.toggled.connect(self.key.setDisabled)
        layout.addWidget(self.clear)
        layout.addWidget(label('使用：日记与复盘 → 选择周期 → AI 复盘 → 检查材料 → 确认发送。', 'sub'))
        layout.addStretch()
        self.desk_tab, layout = box(margin=14, gap=12)
        self.tabs.addTab(self.desk_tab, '桌面贴')
        layout.addWidget(label('常用工作标签', 'head'))
        layout.addWidget(label('「全部、工作、学习、生活」始终显示。下方可指定工作标签的显示顺序。', 'sub'))
        shortcuts = store.desk_shortcuts
        self.auto_shortcuts = QCheckBox('自动显示最近新增的 3 个工作标签')
        self.auto_shortcuts.setChecked(shortcuts is None)
        layout.addWidget(self.auto_shortcuts)
        self.shortcuts = []
        for index in range(DESK_SLOTS):
            row, line = box(True)
            line.addWidget(label('位置 {}'.format(index + 1)))
            selector = QComboBox()
            self.shortcuts.append(selector)
            line.addWidget(selector, 1)
            layout.addWidget(row)
        self.update_shortcuts(shortcuts)
        self.auto_shortcuts.toggled.connect(lambda: self.update_shortcuts())
        layout.addWidget(label('取消自动显示即可手选。未固定的标签仍可在桌面贴「所有标签」中找到。', 'sub'))
        layout.addStretch()
        if preferences.warning:
            outer.addWidget(label(preferences.warning))
        actions, line = box(True)
        line.addStretch()
        line.addWidget(button('取消', self.reject))
        line.addWidget(button('保存设置', self.save, 'primary'))
        outer.addWidget(actions)

    def update_actions(self):
        self.rename.setEnabled(bool(self.projects))
        self.remove.setEnabled(bool(self.projects))

    def update_shortcuts(self, selected=None, old=None, new=None):
        automatic = self.auto_shortcuts.isChecked()
        if automatic:
            selected = self.projects[-DESK_SLOTS:]
        for index, selector in enumerate(self.shortcuts):
            name = selector.currentData()
            if selected is not None:
                name = selected[index] if index < len(selected) else ''
            elif old and name == old:
                name = new
            selector.clear()
            selector.addItem('不显示', '')
            for project in self.projects:
                selector.addItem(project, project)
            selector.setCurrentIndex(max(0, selector.findData(name or '')))
            selector.setDisabled(automatic)

    def add_project(self):
        name = ask_project(self, self.projects)
        if name:
            self.changes.append((None, name))
            self.projects.append(name)
            self.project.addItem(name)
            self.project.setCurrentText(name)
            self.update_actions()
            self.update_shortcuts()

    def rename_project(self):
        index = self.project.currentIndex()
        old = self.projects[index]
        name = ask_project(self, self.projects, old)
        if name and name != old:
            self.changes.append((old, name))
            self.projects[index] = name
            self.project.setItemText(index, name)
            self.update_shortcuts(old=old, new=name)

    def remove_project(self):
        index = self.project.currentIndex()
        name = self.projects[index]
        if QMessageBox.question(self, '删除标签', '移除「{}」？关联记录会保留。'.format(name),
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.changes.append((name, None))
            self.projects.pop(index)
            self.project.removeItem(index)
            self.update_actions()
            self.update_shortcuts()

    def browse(self, field):
        path = QFileDialog.getExistingDirectory(self, '选择保存位置', field.text() or str(self.store.preferences.path.parent))
        if path:
            field.setText(path)

    def save(self):
        try:
            self.store.save_settings(self.changes, *(field.text().strip() for field in self.folders),
                                     key=self.key.text(), clear=self.clear.isChecked(),
                                     endpoint=self.endpoint.text(), model=self.model.text(),
                                     shortcuts=() if self.auto_shortcuts.isChecked() else
                                     tuple(selector.currentData() for selector in self.shortcuts))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, '设置未保存', str(error))
            return
        self.key.clear()
        if self.store.export_error:
            QMessageBox.warning(self, '设置已保存，部分文件未导出', self.store.export_error)
        self.accept()
