import calendar
import hashlib
import os
import shutil
import sqlite3
import sys
import tempfile
from collections import defaultdict
from contextlib import closing
from datetime import date
from functools import partial
from pathlib import Path

from PyQt5.QtCore import Qt, QEvent, QPoint, QSettings, QTimer, QLocale, QLockFile, QSize, pyqtSignal
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtGui import QCursor, QKeySequence
from PyQt5.QtWidgets import (QApplication, QCalendarWidget, QFileDialog, QGridLayout, QMainWindow, QMenu, QMessageBox,
                             QPlainTextEdit, QPushButton, QShortcut, QSizePolicy, QSystemTrayIcon, QVBoxLayout, QWidget,
                             QWidgetAction)

from store import Store, AREAS, DESK_SLOTS, PERIODS, DAY, span, planned
from review import ReviewDialog
from ui import STYLE, Clock, DeskPet, Editor, Elided, ListScroll, Settings, box, label, button, scroll, icon, tag, combo, project_colors


ROOT = Path(__file__).resolve().parent
WEEK = '一二三四五六日'
PAGES = [('日程规划', 0xe787), ('任务总表', 0xe9d5), ('随手记', 0xe70b), ('日记与复盘', 0xe736)]


def header(layout, title, actions=()):
    strip, line = box(True)
    line.addWidget(label(title, 'head'))
    line.addStretch()
    for action in actions:
        line.addWidget(action)
    layout.addWidget(strip)

def calendar_tooltip(tasks, marks, key):
    roots = {}
    children = defaultdict(list)
    for task, mark in zip(tasks, marks):
        title = mark + ' '.join(task['title'].splitlines())
        if not planned(task, key):
            title += '（原计划）'
        parent = task['parent']
        if parent and task['parent_title']:
            roots.setdefault(parent, ' '.join(task['parent_title'].splitlines()))
            children[parent].append('　' + title)
        else:
            roots[task['id']] = title
    return '\n'.join(line for group, root in roots.items() for line in [root, *children[group]])


class TaskFold(QPushButton):
    def __init__(self, planner, task):
        super().__init__()
        self.key = task['id']
        self.title = task['title']
        self.group, self.rows = box(gap=4)
        self.setObjectName('small')
        self.setStyleSheet("QPushButton#small { font-family:'Segoe UI Symbol'; font-size:16px; padding:0; }")
        self.setFixedSize(28, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda: planner.fold_tasks(self.key, not self.group.isHidden()))
        planner.fold_changed.connect(self.sync)

    def sync(self, key, collapsed):
        if key != self.key:
            return
        self.group.setHidden(collapsed)
        self.setText('▶' if collapsed else '▼')
        action = '展开子任务' if collapsed else '收起子任务'
        self.setAccessibleName(action + '：' + self.title)
        self.setToolTip(action)


class Planner(QMainWindow):
    fold_changed = pyqtSignal(object, bool)

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.day = self.today = date.today()
        self.page, self.mode, self.period = 0, 1, '周记'
        self.filter_area = '全部'
        self.filter_project = '全部标签'
        self.show_done = True
        self.setWindowTitle('拾周  ·  日程与复盘')
        self.resize(1220, 800)
        self.setMinimumSize(1000, 680)
        self.tray = None
        self.desk = Desk(self)
        self.shortcuts = []
        for sequence, category in [('Ctrl+N', 'note'), ('Ctrl+T', 'task'), ('Ctrl+E', 'event')]:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(partial(self.edit, category))
            self.shortcuts.append(shortcut)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.rollover)
        self.timer.start(30000)
        self.refresh()

    def rollover(self):
        now = date.today()
        if now != self.today:
            if self.day == self.today:
                self.day = now
            if self.desk.day == self.today:
                self.desk.day = now
            self.today = now
            self.refresh()

    def install_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip('拾周 · 双击打开')
        self.menu = QMenu(self)
        self.menu.addAction('打开拾周', self.open_main)
        self.menu.addAction('显示 / 隐藏桌面贴', self.desk.toggle_visible)
        self.menu.addAction('随手记', lambda: self.edit('note', date.today(), owner=self.desk))
        self.menu.addSeparator()
        self.menu.addAction('退出拾周', QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activate_tray)
        self.tray.show()

    def activate_tray(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_main()

    def closeEvent(self, event):
        if self.tray:
            event.ignore()
            self.hide()
        else:
            self.desk.hide()
            event.accept()
            QApplication.quit()

    def open_main(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def change(self, **values):
        for key, value in values.items():
            setattr(self, key, value)
        self.refresh()

    def edit(self, category, day=None, row=None, parent=None, owner=None):
        editor = Editor(owner or self, self.store, category, day or self.day, row, parent)
        if row is None and parent is None:
            if owner is self.desk:
                if self.desk.project in AREAS:
                    editor.area.setCurrentText(self.desk.project)
                elif self.desk.project in self.projects:
                    editor.project.setCurrentText(self.desk.project)
            elif self.page == 1 and category == 'task' and owner is None:
                if self.filter_area in AREAS:
                    editor.area.setCurrentText(self.filter_area)
                if self.filter_project in self.projects:
                    editor.project.setCurrentText(self.filter_project)
        if editor.exec_():
            self.refresh()
            if category == 'task' and row is None and editor.saved_key is not None:
                self.desk.reveal_task(editor.saved_key)
        editor.deleteLater()

    def toggle(self, key, target=None):
        target = date.fromisoformat(target) if target else None
        self.store.toggle(key, date.today(), target)
        self.refresh_lists()

    def refresh_lists(self):
        def lists():
            return self.centralWidget().findChildren(ListScroll) + self.desk.panel.findChildren(ListScroll)

        positions = {view.objectName(): view.position() for view in lists()}
        self.refresh()
        for view in lists():
            view.restore_position(positions.get(view.objectName(), 0))

    def skip(self, task, owner):
        target = task['target']
        warning = '放弃 {} 的「{}」？'.format(target, task['title'])
        if task['child_count']:
            warning += '\n当天未完成的子任务也会放弃，已完成的保留。'
        warning += '\n仅影响这一天，确认后不能撤销。'
        if QMessageBox.question(owner or self, '确认放弃', warning, QMessageBox.Yes | QMessageBox.No,
                                QMessageBox.No) != QMessageBox.Yes:
            return
        self.store.skip_day(task['id'], date.fromisoformat(target))
        self.refresh_lists()

    def open_date(self, stamp):
        self.change(page=0, mode=0, day=date.fromisoformat(stamp), show_done=True)
        self.open_main()

    def check_button(self, item, done, owner=None, target=None, skipped=False):
        check = button('×' if skipped else '✓' if done else '', partial(self.toggle, item['id'], target), 'link')
        check.setEnabled(not skipped)
        size = 24 if owner else 22
        check.setFixedSize(size, size)
        color = '#bdc2cb' if skipped else '#e783a1' if done else 'white'
        border = color if done or skipped else '#8cac9f'
        check.setStyleSheet('QPushButton#link {margin:2px; border:1px solid %s; border-radius:%dpx; padding:0; '
                            "background:%s; color:white; font: bold 12px 'Segoe UI Symbol';}" % (border, size // 2 - 2, color))
        verb = '已放弃' if skipped else '撤销完成' if done else '标为完成'
        check.setAccessibleName(verb + '：' + item['title'])
        check.setToolTip(verb + (' · ' + target if target else ''))
        return check

    @staticmethod
    def strike(title):
        font = title.font()
        font.setStrikeOut(True)
        title.setFont(font)
        title.setStyleSheet('QPushButton#item {color:#91999e; text-decoration:line-through;}')

    def backup(self):
        path = self.store.backup(self.store.preferences.path.parent / 'backups')
        QMessageBox.information(self, '备份完成', '已保存到：\n' + str(path))

    def settings(self, ai=False, desk=False):
        dialog = Settings(self.desk if desk else self, self.store)
        if ai:
            dialog.tabs.setCurrentIndex(1)
        elif desk:
            dialog.tabs.setCurrentWidget(dialog.desk_tab)
        if dialog.exec_():
            for old, new in dialog.changes:
                if self.filter_project == old:
                    self.filter_project = new or '全部标签'
                if self.desk.project == old:
                    self.desk.project = new or '全部'
            self.refresh()
        dialog.deleteLater()

    def refresh(self):
        projects = self.store.projects
        self.projects = tuple(projects)
        self.palette_colors = project_colors(projects)
        base, root = box(True, gap=0, name='base')
        sidebar, nav = box(margin=15, gap=6, name='sidebar')
        sidebar.setFixedWidth(174)
        nav.addSpacing(14)
        nav.addWidget(label('  拾 周', 'brand'))
        nav.addWidget(label('    S H I Z H O U', 'light'))
        nav.addSpacing(32)
        for index, (title, glyph) in enumerate(PAGES):
            nav.addWidget(button('  ' + title, partial(self.change, page=index), 'active' if self.page == index else 'nav', glyph))
        nav.addStretch()
        daylight = Clock()
        daylight.setAlignment(Qt.AlignCenter)
        nav.addWidget(daylight)
        stamp = label('{}月{}日  ·  星期{}'.format(self.today.month, self.today.day, WEEK[self.today.weekday()]), 'light')
        stamp.setAlignment(Qt.AlignCenter)
        nav.addWidget(stamp)
        nav.addSpacing(14)
        nav.addWidget(button('  桌面贴', self.desk.toggle_visible, 'nav', 0xe7f4))
        nav.addWidget(button('  备份数据', self.backup, 'nav', 0xe74e))
        nav.addWidget(button('  设置', self.settings, 'nav', 0xe713))
        nav.addSpacing(8)
        nav.addWidget(label('    本机存储', 'light'))
        nav.addSpacing(5)
        root.addWidget(sidebar)
        main, layout = box(margin=24, gap=16)
        root.addWidget(main, 1)
        top, line = box(True)
        line.addWidget(label(PAGES[self.page][0], 'title'))
        line.addStretch()
        line.addWidget(button('＋ 随手记', partial(self.edit, 'note', self.today)))
        line.addWidget(button('＋ 任务', partial(self.edit, 'task', self.day if self.page == 0 else self.today)))
        line.addWidget(button('＋ 日程', partial(self.edit, 'event', self.day if self.page == 0 else self.today), 'primary'))
        layout.addWidget(top)
        if self.store.export_error or self.store.preferences.warning:
            warning = button('文件同步异常 · 打开设置', self.settings, 'danger')
            warning.setToolTip(self.store.export_error or self.store.preferences.warning)
            layout.addWidget(warning)
        if self.page == 0:
            self.planner(layout)
        elif self.page == 1:
            self.task_panel(layout, self.store.tasks(), full=True)
        elif self.page == 2:
            self.notes(layout)
        else:
            self.reviews(layout)
        self.setCentralWidget(base)
        self.desk.render()

    def dates(self, layout, period):
        start, end = span(self.day, period)
        bar, line = box(True, gap=6)
        def shift(direction):
            next_day = start - DAY if direction < 0 else end + DAY
            self.change(day=next_day)
        line.addWidget(button('‹', partial(shift, -1)))
        line.addWidget(button('›', partial(shift, 1)))
        if period == '日记':
            text = '{}年{}月{}日  周{}'.format(start.year, start.month, start.day, WEEK[start.weekday()])
        elif period == '月记':
            text = '{}年{}月'.format(start.year, start.month)
        elif period == '年记':
            text = '{}年'.format(start.year)
        elif period == '半年记':
            text = '{}年 · {}'.format(start.year, '上半年' if start.month == 1 else '下半年')
        else:
            text = start.strftime('%Y.%m.%d') + '  –  ' + end.strftime('%Y.%m.%d' if end.year != start.year else '%m.%d')
        line.addWidget(label('  ' + text + '  ', 'head'))
        line.addWidget(button('今天', partial(self.change, day=self.today), 'link'))
        line.addStretch()
        if self.page == 0:
            for index, name in enumerate(('日', '周', '月')):
                switch = partial(self.change, mode=index, day=self.today)
                line.addWidget(button(name, switch, 'primary' if index == self.mode else ''))
        else:
            for name in PERIODS:
                line.addWidget(button(name, partial(self.change, period=name), 'primary' if name == period else ''))
        layout.addWidget(bar)
        return start, end

    def planner(self, layout):
        start, end = self.dates(layout, PERIODS[self.mode])
        events = self.store.between('event', start, end)
        tasks = self.store.tasks(start, end, include_overdue=start <= self.today <= end)
        if self.mode == 0:
            panel, contents = box(margin=16, name='card')
            header(contents, '当日日程  ·  ' + str(len(events)), [button('写日记', partial(self.change, page=3, period='日记'), 'link')])
            body = scroll(contents, 'events')
            self.events(body, events)
            body.addStretch()
            layout.addWidget(panel, 2)
        else:
            self.calendar_grid(layout, start, events, tasks)
        if self.mode != 2:
            bottom, columns = box(True, gap=14)
            self.task_panel(columns, tasks)
            self.notes(columns, start, end)
            layout.addWidget(bottom, 3)

    def calendar_grid(self, layout, start, events, tasks):
        month = self.mode == 2
        weeks = calendar.Calendar().monthdatescalendar(start.year, start.month) if month else [[start + DAY*index for index in range(7)]]
        grouped = defaultdict(list)
        for item in events:
            grouped[item['day']].append(item)
        grid = QGridLayout()
        grid.setSpacing(6)
        for column, day_name in enumerate(WEEK):
            grid.setColumnStretch(column, 1)
            caption = label('周' + day_name, 'sub')
            caption.setAlignment(Qt.AlignCenter)
            grid.addWidget(caption, 0, column)
        for number, week in enumerate(weeks, 1):
            grid.setRowStretch(number, 1)
            for column, day in enumerate(week):
                card, cell = box(margin=6, gap=4, name='today' if day == self.today else 'day')
                grid.addWidget(card, number, column)
                if day == self.day:
                    selected_card = card
                if month and day.month != start.month:
                    cell.addWidget(label(str(day.day), 'sub'))
                    cell.addStretch()
                    continue
                key = day.isoformat()
                entries = grouped[key]
                open_day = partial(self.change, day=day, mode=0)
                caption = str(day.day) + (' · 今天' if day == self.today else '')
                daily = [task for task in tasks if self.store.task_on(task, key)
                         and (self.show_done or not self.store.done_on(task, key))]
                marks = [('✓ ' if self.store.done_on(task, key) else '× ' if self.store.skipped_on(task, key)
                          else '□ ' if planned(task, key) else '· ') for task in daily]
                pending = marks.count('□ ')
                description = key + ' 计划待办 ' + str(pending) + ' 项'
                if pending:
                    caption += '  □' + str(pending)
                for mark in ('× ', '✓ ', '· '):
                    if mark in marks:
                        caption += ' ' + mark.strip() + str(marks.count(mark))
                date_button = button(caption, open_day, 'small' if month else 'link')
                date_button.setAccessibleName(description)
                cell.addWidget(date_button)
                if daily:
                    date_button.setToolTip(calendar_tooltip(daily, marks, key))
                limit = 1 if month else 3
                for item in entries[:limit]:
                    text = ('✓ ' if item['done'] else '') + item['clock'] + '  ' + item['title']
                    if month and len(entries) > 1:
                        text = '+' + str(len(entries)-1) + '  ' + text
                    chip = Elided(text, partial(self.edit, 'event', row=item))
                    group = item['project'] or item['area']
                    chip.setToolTip(group + '  ·  ' + text)
                    chip.setStyleSheet('QPushButton#item {color:%s; background:%s; font-size:12px; border-radius:5px; padding:5px 4px;}' % self.palette_colors[group])
                    if item['done']:
                        self.strike(chip)
                    cell.addWidget(chip)
                if not month:
                    if len(entries) > limit:
                        cell.addWidget(button('还有 {} 条'.format(len(entries)-limit), open_day, 'small'))
                    cell.addStretch()
                    cell.addWidget(button('＋ 日程', partial(self.edit, 'event', day), 'small'))
                else:
                    cell.addStretch()
        if month:
            scroll(layout, 'month').addLayout(grid)
            layout.parentWidget().findChild(ListScroll, 'month').reveal(selected_card)
        else:
            layout.addLayout(grid, 2)
        footer, line = box(True)
        active = {item['project'] for item in events}
        legend = [name for name in self.projects if name in active]
        shown = legend[:3] if sum(map(len, legend[:3])) <= 10 else legend[:1]
        for area in (*AREAS, *shown):
            line.addWidget(tag(area, palette=self.palette_colors))
        if len(legend) > len(shown):
            extra = label('+{}'.format(len(legend) - len(shown)), 'sub')
            extra.setToolTip('、'.join(legend[len(shown):]))
            line.addWidget(extra)
        line.addStretch()
        line.addWidget(label('点击日期查看详情  ·  □ 待办  ✓ 完成  × 放弃  · 原计划', 'sub'))
        if month:
            old_open = sum(bool(task.get('missed_days')) for task in tasks)
            if old_open:
                line.addWidget(button('含前期未完成 {} 项 · 查看今天'.format(old_open),
                                      partial(self.change, day=self.today, mode=0), 'small'))
        layout.addWidget(footer)

    def row_tags(self, line, item, compact, done=False):
        if compact and item['project']:
            line.addWidget(tag(item['area'], done, self.palette_colors))
        line.addWidget(tag(item['project'] or item['area'], done, self.palette_colors, compact))

    def events(self, body, events, owner=None):
        if not events:
            body.addWidget(label('这一天还没有安排。', 'sub'))
        for item in events:
            row, line = box(True, gap=5)
            done = bool(item['done'])
            line.addWidget(self.check_button(item, done, owner))
            line.addWidget(label(item['clock'], 'time'))
            self.row_tags(line, item, owner is self.desk, done)
            title = Elided(item['title'], partial(self.edit, 'event', row=item, owner=owner))
            if done:
                self.strike(title)
            line.addWidget(title, 1)
            body.addWidget(row)

    def task_panel(self, layout, tasks, full=False):
        card, contents = box(margin=16, name='card')
        layout.addWidget(card, 3)
        actions = []
        if full:
            area = combo(('全部',) + AREAS, self.filter_area)
            area.currentTextChanged.connect(lambda text: self.change(filter_area=text, filter_project='全部标签'))
            actions.append(area)
            if self.filter_area in ('全部', '工作'):
                project = combo(('全部标签',) + self.projects, self.filter_project)
                project.currentTextChanged.connect(lambda text: self.change(filter_project=text))
                actions.append(project)
            if self.filter_project != '全部标签':
                tasks = [task for task in tasks if task['project'] == self.filter_project]
            elif self.filter_area != '全部':
                selected = {task['parent'] or task['id'] for task in tasks if task['area'] == self.filter_area}
                tasks = [task for task in tasks if (task['parent'] or task['id']) in selected]
        actions.append(button('收起已完成' if self.show_done else '显示已完成', partial(self.change, show_done=not self.show_done), 'small'))
        header(contents, '近期任务' if full else '待办 · 含前期未完成', actions)
        body = scroll(contents, 'tasks')
        self.task_rows(body, tasks, full=full)
        body.addStretch()

    def fold_tasks(self, key, collapsed):
        self.store.set_collapsed(key, collapsed)
        self.fold_changed.emit(key, collapsed)

    def task_rows(self, body, tasks, full=False, owner=None):
        if not self.show_done:
            tasks = [task for task in tasks if not task['day_done'] or task['missed_days'] or
                     (full and task['completed_days'] < task['total_days'])]
        collapsed = self.store.collapsed_tasks
        children = defaultdict(list)
        keys = {item['id'] for item in tasks}
        for task in tasks:
            children[task['parent']].append(task)
        roots = [task for task in tasks if task['parent'] not in keys]
        for root in roots:
            fold = TaskFold(self, root) if children[root['id']] else None
            for task in [root] + children[root['id']]:
                done, skipped = task['day_done'], task['skipped']
                missed = task['missed_days']
                key, target = task['id'], task['target']
                historical = task['historical']
                muted = done or skipped or historical
                indent = 18 if task['parent'] in keys else 0
                row, stack = box(gap=0)
                if owner is self.desk:
                    row.setObjectName('desk-task-{}'.format(key))
                heading, line = box(True, gap=4)
                metadata, details = box(True, gap=4)
                stack.addWidget(heading)
                stack.addWidget(metadata)
                line.addSpacing(indent)
                details.addSpacing(indent + (28 if owner else 26))
                check = self.check_button(task, done, owner, target, skipped)
                if historical:
                    check.setEnabled(False)
                    check.setToolTip('原计划 · 保留当时的记录')
                elif task['child_skipped'] and not skipped and not done:
                    check.setEnabled(False)
                    check.setToolTip('当天有已放弃的子任务，请分别勾选其余子任务或放弃当天。')
                elif task['child_count'] and not skipped:
                    check.setToolTip(check.toolTip() + '（含同日子任务）')
                line.addWidget(check)
                title = Elided(task['title'], partial(self.edit, 'task', row=task, owner=owner))
                if done or skipped:
                    self.strike(title)
                elif historical:
                    title.setStyleSheet('QPushButton#item {color:#91999e;}')
                line.addWidget(title, 1)
                if task is root and fold is not None:
                    line.addWidget(fold)
                if task['child_count']:
                    progress = label('{}/{}'.format(task['child_done'], task['child_count']), 'sub')
                    progress.setToolTip('已完成子任务 / 子任务数')
                    line.addWidget(progress)
                if not historical:
                    if not done and not skipped:
                        skip = button('放弃', partial(self.skip, task, owner), 'small')
                        skip.setAccessibleName('放弃当天：' + task['title'])
                        skip.setToolTip('仅放弃 ' + target + '，确认后不能撤销')
                        line.addWidget(skip)
                    if not task['parent']:
                        add = button('＋ 子任务', partial(self.edit, 'task', date.fromisoformat(task['day']),
                                                       parent=key, owner=owner), 'small')
                        add.setAccessibleName('添加子任务：' + task['title'])
                        add.setToolTip('添加子任务，默认沿用父任务日期和标签')
                        line.addWidget(add)
                self.row_tags(details, task, owner is self.desk, muted)
                period = task['day']
                if task['total_days'] > 1:
                    period += ' 至 ' + task['end_day']
                text = target if full else target[5:]
                if historical:
                    text += ' · 原计划'
                elif task['total_days'] > 1:
                    text += ' · 已过 {}/{} 天'.format(task['elapsed_days'], task['total_days'])
                if skipped and not owner:
                    text += ' · 已放弃'
                if full and task['total_days'] > 1:
                    text = period + '  |  ' + text
                stamp = label(text, 'muted' if muted else 'sub')
                history = ['原计划 ' + left + ' 至 ' + right for left, right in task['history_ranges']]
                checked = task['checks'].get(target)
                stamp.setToolTip('\n'.join(['当前计划 ' + period, target + (' · 放弃' if skipped else
                                 ' · 完成于 ' + checked if checked else ' · 未完成')] + history))
                details.addWidget(stamp)
                if full and history:
                    prior = button('原计划 ' + task['history_ranges'][0][0],
                                   partial(self.open_date, task['history_ranges'][0][0]), 'small')
                    prior.setToolTip('\n'.join(history))
                    details.addWidget(prior)
                if missed:
                    reminder = button('漏做 {} 天'.format(len(missed)), partial(self.open_date, missed[0]), 'small')
                    reminder.setStyleSheet('color:#b56338; padding:2px;')
                    reminder.setToolTip('查看最早漏做日：' + missed[0] + '\n' + '、'.join(missed[:10]))
                    details.addWidget(reminder)
                details.addStretch()
                if task is root:
                    body.addWidget(row)
                else:
                    fold.rows.addWidget(row)
            if fold is not None:
                body.addWidget(fold.group)
                fold.sync(root['id'], root['id'] in collapsed)
        if not tasks:
            body.addWidget(label('没有待处理的任务。', 'sub'))

    def notes(self, layout, start=None, end=None):
        card, contents = box(margin=16, name='card')
        layout.addWidget(card, 2)
        if start:
            entries = self.store.between('note', start, end)[::-1]
            actions = [button('全部记录 ›', partial(self.change, page=2), 'small')]
        else:
            entries = self.store.rows('''SELECT * FROM items WHERE type='note' ORDER BY day DESC,id DESC''')
            actions = []
        header(contents, '随手记  ·  ' + str(len(entries)), actions)
        body = scroll(contents, 'notes')
        if not entries:
            body.addWidget(label('按 Ctrl + N，记下第一个想法。', 'sub'))
        for item in entries:
            details, info = box(True)
            info.addWidget(tag(item['project'] or item['area'], palette=self.palette_colors))
            info.addWidget(label('{}   /   {}'.format(item['day'], item['kind']), 'sub'))
            info.addStretch()
            body.addWidget(details)
            body.addWidget(Elided(item['title'], partial(self.edit, 'note', row=item)))
            body.addSpacing(6)
        body.addStretch()

    def reviews(self, layout):
        self.dates(layout, self.period)
        panels, line = box(True, gap=14)
        layout.addWidget(panels, 1)
        source, left = box(margin=16, name='card')
        target, right = box(margin=16, name='card')
        line.addWidget(source, 1)
        line.addWidget(target, 1)
        draft = QPlainTextEdit()
        draft.setReadOnly(True)
        draft.setPlainText(self.store.draft(self.period, self.day))
        mine = QPlainTextEdit()
        mine.setPlaceholderText('发生了什么？有哪些值得延续的做法？\n\n下个阶段，想尝试什么？')
        mine.setPlainText(self.store.journal(self.period, self.day))
        save = partial(self.store.write, self.period, self.day)
        status = label('自动保存', 'sub')
        def changed():
            save(mine.toPlainText())
            if self.store.export_error:
                status.setText('本机已保存 · 请检查导出设置')
                status.setToolTip(self.store.export_error)
        mine.textChanged.connect(changed)
        def append():
            mine.appendPlainText(draft.toPlainText())
            mine.setFocus()
        ready = self.store.preferences.ai_ready
        review = button('AI 复盘' if ready else '设置 AI 复盘',
                        self.ai_review if ready else partial(self.settings, ai=True), 'primary')
        header(left, '本地汇总', [review, button('追加到右侧 →', append, 'small')])
        header(right, '我的' + self.period, [status])
        left.addWidget(draft)
        right.addWidget(mine)
        left.addWidget(label('AI 复盘先预览材料，确认后才发送。' if ready else '本地汇总无需联网，AI 复盘可选。', 'sub'))
        right.addWidget(label('汇总更新不会改写你的文字。', 'sub'))

    def ai_review(self):
        period, day = self.period, self.day
        start, end = span(day, period)
        title = '{} · {} 至 {}'.format(period, start, end)
        dialog = ReviewDialog(self, self.store.preferences, title, self.store.draft(period, day))
        if dialog.exec_():
            original = self.store.journal(period, day)
            separator = '\n\n' if original else ''
            self.store.write(period, day, original + separator + dialog.text.toPlainText().strip())
            self.refresh()
        dialog.deleteLater()


class Desk(QWidget):
    def __init__(self, planner):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.planner = planner
        self.day = planner.today
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle('拾周 · 桌面贴')
        self.pinned = False
        self.folded = False
        path = planner.store.preferences.path
        self.position = QSettings(str(path.with_name('desk.ini')), QSettings.IniFormat) if path else None
        self.anchor = self.position.value('anchor') if self.position is not None else None
        self.press_pos = None
        self.dragging = False
        self.hover = QTimer(self)
        self.hover.setSingleShot(True)
        self.hover.timeout.connect(self.expand)
        self.project = '全部'
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)
        self.handle = DeskPet()
        self.handle.clicked.connect(self.expand)
        self.handle.setCursor(Qt.OpenHandCursor)
        self.handle.installEventFilter(self)
        self.root.addWidget(self.handle)
        self.handle.hide()
        self.panel = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.fold)

    def render(self):
        if self.panel:
            self.root.removeWidget(self.panel)
            self.panel.hide()
            self.panel.deleteLater()
        self.panel, layout = box(margin=14, gap=12, name='card')
        self.root.addWidget(self.panel)
        day = self.day
        is_today = day == self.planner.today
        title = '{}年{}月{}日  周{}'.format(day.year, day.month, day.day, WEEK[day.weekday()])
        self.handle.setToolTip('拖到左右边缘探头，悬停或点击展开 · ' + title)
        banner, rows = box(margin=10, gap=5, name='deskHeader')
        tools, top = box(True, gap=6)
        rows.addWidget(tools)
        calendar_icon = label('')
        calendar_icon.setPixmap(icon(0xe787, '#dcf4e9').pixmap(QSize(39, 39)))
        top.addWidget(calendar_icon)
        clock = Clock()
        clock.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        top.addWidget(clock, 1)
        top.addWidget(button('今天' if is_today else '回今天', lambda: self.select_day(self.planner.today), 'deskAction'))
        top.addWidget(button('取消固定' if self.pinned else '固定', self.pin, 'deskAction'))
        hide_button = button('隐藏', self.collapse, 'deskAction')
        hide_button.setToolTip('收回悬浮球，移入或点击可重新展开')
        top.addWidget(hide_button)
        navigation, dates = box(True, gap=6)
        rows.addWidget(navigation)
        banner.setCursor(Qt.OpenHandCursor)
        banner.setToolTip('按住拖动桌面贴')
        for grip in (banner, tools, calendar_icon, clock, navigation):
            grip.installEventFilter(self)
        dates.addWidget(self.day_arrow('前一天', 0xe76b, -DAY, day > date.min))
        picker = button(title + '  ▾', self.pick_day, 'deskAction')
        picker.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        picker.setAccessibleName('选择日期：' + day.isoformat())
        picker.setToolTip('打开日历，选择日期')
        dates.addWidget(picker, 1)
        dates.addWidget(self.day_arrow('后一天', 0xe76c, DAY, day < date.max))
        layout.addWidget(banner)
        self.add_filters(layout)
        events = self.planner.store.between('event', day, day)
        tasks = self.planner.store.tasks(day, day, include_overdue=is_today)
        if not is_today:
            tasks = [item for item in tasks if item['target'] == day.isoformat()]
        if self.project != '全部':
            field = 'area' if self.project in AREAS else 'project'
            events = [item for item in events if item[field] == self.project]
            tasks = [item for item in tasks if item[field] == self.project]
        body = scroll(layout, 'desk')
        header(body, ('今日日程' if is_today else '当日日程') + '  ·  {}'.format(len(events)),
               [button('＋ 日程', partial(self.planner.edit, 'event', day, owner=self), 'small')])
        self.planner.events(body, events, self)
        body.addSpacing(12)
        parent_ids = {item['parent'] for item in tasks}
        pending = sum(item['id'] not in parent_ids and (bool(item['missed_days']) or not (
            item['historical'] or item['day_done'] or item['skipped'])) for item in tasks)
        header(body, '待办  ·  {} 项'.format(pending), [button('收起已完成' if self.planner.show_done else '显示已完成',
               partial(self.planner.change, show_done=not self.planner.show_done), 'small')])
        self.planner.task_rows(body, tasks, owner=self)
        body.addStretch()
        strip, line = box(True, gap=5)
        line.addWidget(button('＋ 任务', partial(self.planner.edit, 'task', day, owner=self)))
        line.addWidget(button('随手记', partial(self.planner.edit, 'note', day, owner=self), 'primary'))
        line.addWidget(button('主窗口 ↗', self.planner.open_main, 'small'))
        layout.addWidget(strip)
        self.panel.setVisible(not self.folded)

    def reveal_task(self, key):
        view = self.panel.findChild(ListScroll, 'desk')
        row = view.findChild(QWidget, 'desk-task-{}'.format(key))
        if row is not None:
            view.reveal(row)

    def day_arrow(self, name, glyph, offset, enabled):
        arrow = button('', lambda: self.select_day(self.day + offset), 'deskAction', glyph)
        arrow.setFixedSize(44, 34)
        arrow.setAccessibleName(name)
        arrow.setToolTip(name)
        arrow.setEnabled(enabled)
        return arrow

    def select_day(self, day):
        if day != self.day:
            self.day = day
            self.render()

    def pick_day(self):
        anchor = self.sender()
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose)
        calendar = QCalendarWidget(menu)
        calendar.setDateRange(date.min, date.max)
        calendar.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        calendar.setSelectedDate(self.day)
        action = QWidgetAction(menu)
        action.setDefaultWidget(calendar)
        menu.addAction(action)

        def choose(selected):
            menu.close()
            self.select_day(selected.toPyDate())

        calendar.clicked.connect(choose)
        calendar.activated.connect(choose)
        menu.popup(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        calendar.setFocus()

    def filter_button(self, name):
        choice = button(name, partial(self.filter_by, name), 'filter')
        if self.project == name:
            choice.setStyleSheet('QPushButton#filter {background:#1b745e;color:white;font-weight:bold;}')
        elif name in self.planner.palette_colors:
            choice.setStyleSheet('QPushButton#filter {color:%s;background:%s;}' % self.planner.palette_colors[name])
        choice.ensurePolished()
        choice.setAccessibleName(name)
        choice.setToolTip(name)
        choice.setText(choice.fontMetrics().elidedText(name, Qt.ElideRight, 60).replace('&', '&&'))
        return choice

    def add_filters(self, layout):
        filters, rows = box(gap=5)
        layout.addWidget(filters)
        areas, line = box(True, gap=5)
        rows.addWidget(areas)
        for area in ('全部',) + AREAS:
            line.addWidget(self.filter_button(area), 1)
        line.addWidget(button('设置常用', partial(self.planner.settings, desk=True), 'small'))
        projects = self.planner.projects
        if not projects:
            return
        shortcuts = self.planner.store.desk_shortcuts
        quick = projects[-DESK_SLOTS:] if shortcuts is None else tuple(name for name in shortcuts if name)
        tags, line = box(True, gap=5)
        rows.addWidget(tags)
        for name in quick:
            line.addWidget(self.filter_button(name), 1)
        more = combo(('',) + projects, self.project if self.project not in quick else '')
        more.setItemText(0, '所有标签')
        more.model().item(0).setEnabled(False)
        more.setAccessibleName('所有工作标签')
        more.setSizeAdjustPolicy(more.AdjustToMinimumContentsLengthWithIcon)
        more.setMinimumContentsLength(4)
        more.view().setMinimumWidth(240)
        if more.currentIndex() > 0:
            more.setToolTip(self.project)
            more.setStyleSheet('QComboBox {color:%s;background:%s;}' % self.planner.palette_colors[self.project])
        more.activated[int].connect(lambda index: self.filter_by(projects[index-1]) if index else None)
        line.addWidget(more, 0 if quick else 1)

    def filter_by(self, project):
        self.project = project
        self.render()

    def pin(self):
        self.pinned = not self.pinned
        self.render()

    def place(self, pointer=None):
        target = pointer if pointer is not None else self.anchor
        screen = QApplication.screenAt(target) if isinstance(target, QPoint) else None
        area = (screen or QApplication.primaryScreen()).availableGeometry()
        if self.folded:
            side = 0
            if pointer is None and screen:
                if self.anchor.x() == area.left():
                    side = -1
                elif self.anchor.x() == area.right():
                    side = 1
            self.handle.set_side(side)
            self.setFixedSize(self.handle.size())
        else:
            self.setFixedSize(min(406, area.width()), min(area.height()-30, 600))
        if pointer is not None:
            origin = pointer - self.grab_offset
        elif screen:
            origin = self.anchor - self.rect().center()
        else:
            inset = 24 if self.folded else 0
            origin = QPoint(area.right()+1-self.width()-inset, area.center().y() - self.rect().center().y())
        self.move(max(area.left(), min(origin.x(), area.right()+1-self.width())),
                  max(area.top(), min(origin.y(), area.bottom()+1-self.height())))
        if pointer is not None:
            self.anchor = self.geometry().center()
            if self.x() - area.left() <= 14:
                self.anchor.setX(area.left())
            elif area.right() - self.geometry().right() <= 14:
                self.anchor.setX(area.right())

    def eventFilter(self, grip, event):
        kind = event.type()
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self.hover.stop()
            self.timer.stop()
            if grip is self.handle:
                self.handle.rest()
            self.press_pos = event.globalPos()
            self.grab_offset = self.press_pos - self.pos()
            if grip is self.handle and self.handle.side == 1:
                self.grab_offset.setX(self.grab_offset.x() + self.handle.size_full - self.width())
            self.dragging = False
            grip.setCursor(Qt.ClosedHandCursor)
            return True
        if self.press_pos is None:
            return False
        released = kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton
        if not released and kind != QEvent.MouseMove:
            return False
        pointer = event.globalPos()
        if (pointer - self.press_pos).manhattanLength() >= QApplication.startDragDistance():
            self.dragging = True
        if self.dragging:
            self.place(pointer)
        if released:
            self.press_pos = None
            grip.setCursor(Qt.OpenHandCursor)
            if self.dragging:
                if self.folded:
                    self.place()
                    self.handle.sway()
                if self.position is not None:
                    self.position.setValue('anchor', self.anchor)
                    self.position.sync()
            elif grip is self.handle:
                self.expand()
            self.dragging = False
        return True

    def expand(self):
        self.hover.stop()
        self.timer.stop()
        self.folded = False
        self.handle.hide()
        self.place()
        self.panel.show()

    def fold(self):
        self.timer.stop()
        if (self.press_pos is not None or self.folded or self.pinned or not self.isVisible()
                or self.geometry().contains(QCursor.pos())):
            return
        if QApplication.activeModalWidget() or QApplication.activePopupWidget():
            self.timer.start(60)
            return
        self.collapse()

    def collapse(self):
        self.timer.stop()
        self.folded = True
        self.panel.hide()
        self.handle.show()
        self.place()

    def enterEvent(self, event):
        self.timer.stop()
        if self.folded and self.press_pos is None:
            self.hover.start(300)

    def leaveEvent(self, event):
        self.hover.stop()
        self.fold()

    def hideEvent(self, event):
        self.hover.stop()
        self.timer.stop()
        self.press_pos = None
        self.dragging = False
        super().hideEvent(event)

    def toggle_visible(self):
        if self.isVisible():
            self.hide()
        else:
            self.expand()
            self.show()
            self.timer.start(3500)


def application():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QLocale.setDefault(QLocale(QLocale.Chinese, QLocale.China))
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    app.setWindowIcon(icon(0xe73e, '#ffffff', True))
    app.setApplicationName('拾周')
    return app


def import_legacy_data(source, destination):
    source = Path(source)
    destination = Path(destination)
    legacy_database = source / 'shizhou.sqlite3'
    if not legacy_database.is_file():
        raise ValueError('所选文件夹中没有 shizhou.sqlite3。')
    destination.mkdir(parents=True, exist_ok=True)
    database = destination / legacy_database.name
    settings = destination / 'settings.json'
    if database.exists() or settings.exists():
        raise ValueError('目标目录中已有数据或设置，不能覆盖。')
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        snapshot = Path(temporary) / database.name
        uri = legacy_database.resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True)) as original, closing(sqlite3.connect(str(snapshot))) as copy:
            original.backup(copy)
            copy.execute('SELECT id, type, title, day, area, clock, kind, parent, done, created FROM items LIMIT 0')
            copy.execute('SELECT period, start, body FROM journals LIMIT 0')
            if copy.execute('PRAGMA quick_check').fetchone() != ('ok',):
                raise ValueError('旧数据库未通过完整性检查。')
        legacy_settings = source / settings.name
        if legacy_settings.is_file():
            staged = Path(temporary) / settings.name
            shutil.copyfile(str(legacy_settings), str(staged))
            staged.rename(settings)
        try:
            snapshot.rename(database)
        except OSError:
            if legacy_settings.is_file():
                settings.unlink()
            raise


def prepare_user_data(directory):
    if not getattr(sys, 'frozen', False) or (directory / 'shizhou.sqlite3').is_file():
        return True
    dialog = QMessageBox()
    dialog.setWindowTitle('拾周首次启动')
    dialog.setText('新用户请选择“开始使用”。旧用户请先退出旧版，再导入可信的 data 文件夹。将复制日程、日记和设置（含导出目录与 AI 配置），不会删除原文件。')
    import_button = dialog.addButton('导入旧数据', QMessageBox.ActionRole)
    fresh_button = dialog.addButton('开始使用', QMessageBox.AcceptRole)
    dialog.addButton('稍后决定', QMessageBox.RejectRole)
    dialog.setDefaultButton(fresh_button)
    dialog.exec_()
    if dialog.clickedButton() is fresh_button:
        return True
    if dialog.clickedButton() is not import_button:
        return False
    source = QFileDialog.getExistingDirectory(None, '选择旧版拾周的 data 文件夹', str(Path.home()))
    if not source:
        return False
    try:
        import_legacy_data(source, directory)
        return True
    except (OSError, sqlite3.Error, ValueError) as error:
        QMessageBox.critical(None, '导入失败', '没有启动拾周，原有数据未更改。\n' + str(error))
        return False


def run():
    app = application()
    if getattr(sys, 'frozen', False):
        directory = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') / 'Shizhou'
    else:
        directory = ROOT / 'data'
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        QMessageBox.critical(None, '拾周', '无法准备本机数据目录。\n' + str(error))
        return
    identity = os.path.normcase(str(directory.resolve())).encode('utf-8')
    channel = 'shizhou-' + hashlib.sha256(identity).hexdigest()[:24]
    lock = QLockFile(str(directory / 'app.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        socket = QLocalSocket()
        socket.connectToServer(channel)
        if socket.waitForConnected(500):
            socket.disconnectFromServer()
            return
        QMessageBox.information(None, '拾周', '拾周正在启动或已运行，请检查首次启动窗口或系统托盘。')
        return
    if not prepare_user_data(directory):
        lock.unlock()
        return
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    if not server.listen(channel):
        QMessageBox.critical(None, '拾周', '无法初始化桌面快捷启动。\n' + server.errorString())
        lock.unlock()
        return
    store = Store(directory / 'shizhou.sqlite3')
    window = Planner(store)
    def activate():
        while server.hasPendingConnections():
            server.nextPendingConnection().deleteLater()
        window.open_main()

    server.newConnection.connect(activate)
    window.install_tray()
    app.setQuitOnLastWindowClosed(not bool(window.tray))
    window.show()
    window.desk.toggle_visible()
    app.exec_()
    server.close()
    store.db.close()
    lock.unlock()


if __name__ == '__main__':
    run()
