import os
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QDate, QEvent, QPoint, Qt
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QCalendarWidget, QComboBox, QLabel, QMessageBox, QPushButton, QScrollArea
from app import Desk, Planner, Store, Elided, Editor, Settings, STYLE


class TaskViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        self.store = Store(':memory:')
        self.addCleanup(self.store.db.close)
        today = date.today()
        last_week = today - timedelta(days=7)
        self.root = self.store.save('task', '大任务', last_week, '工作')
        first = self.store.save('task', '上周完成', last_week, '工作', parent=self.root)
        self.store.toggle(first, last_week)
        self.store.save('task', '今天待办', today, '工作', parent=self.root)
        self.window = Planner(self.store)
        self.addCleanup(self.app.sendPostedEvents, None, QEvent.DeferredDelete)
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.desk.deleteLater)

    def assert_tasks(self, widget, titles, progress):
        self.assertEqual({item.full for item in widget.findChildren(Elided)}, set(titles))
        self.assertIn(progress, [label.text() for label in widget.findChildren(QLabel)])

    def test_desk_creates_and_moves_a_range_without_duplicate_tasks(self):
        today = date.today()
        first = today - timedelta(days=2)
        last = today + timedelta(days=2)
        desk = self.window.desk
        self.window.change(mode=0)

        def create(editor):
            self.assertIs(editor.parent(), desk)
            self.assertEqual(editor.end_day.date().toPyDate(), today)
            editor.text.setText('季度整理')
            editor.day.setDate(first)
            editor.end_day.setDate(last)
            self.assertIn('共 5 天', editor.duration.text())
            editor.save()
            return editor.result()

        with patch.object(Editor, 'exec_', create):
            next(item for item in desk.panel.findChildren(QPushButton) if item.text() == '＋ 任务').click()
        for widget in (self.window.centralWidget(), desk.panel):
            self.assertIn('季度整理', [item.full for item in widget.findChildren(Elided)])
            self.assertNotIn('逾期 2 天', [item.text() for item in widget.findChildren(QLabel)])
        new_start = today + timedelta(days=10)
        new_end = new_start + timedelta(days=1)

        def reschedule(editor):
            self.assertEqual(editor.day.date().toPyDate(), first)
            self.assertEqual(editor.end_day.date().toPyDate(), last)
            editor.day.setDate(new_start)
            self.assertEqual(editor.end_day.date().toPyDate(), new_start)
            editor.end_day.setDate(new_end)
            self.assertIn('共 2 天', editor.duration.text())
            editor.save()
            return editor.result()

        with patch.object(Editor, 'exec_', reschedule):
            next(item for item in desk.panel.findChildren(Elided) if item.full == '季度整理').click()
        for widget in (self.window.centralWidget(), desk.panel):
            self.assertEqual(sum(item.full == '季度整理' for item in widget.findChildren(Elided)), 1)
            self.assertTrue(any('原计划' in item.text() for item in widget.findChildren(QLabel)))
        for day in (new_start, new_end):
            self.window.change(day=day)
            self.assertIn('季度整理', [item.full for item in self.window.centralWidget().findChildren(Elided)])
        self.window.change(page=1)
        self.assertEqual(sum(item.full == '季度整理' for item in self.window.centralWidget().findChildren(Elided)), 1)

    def test_planner_tabs_return_to_current_period_even_when_reselected(self):
        today = self.window.today
        other = today + timedelta(days=40)
        self.window.desk.select_day(other)
        for mode, title in enumerate(('日', '周', '月')):
            for previous in (mode, (mode + 1) % 3):
                with self.subTest(title=title, previous=previous):
                    self.window.change(mode=previous, day=other)
                    buttons = self.window.centralWidget().findChildren(QPushButton)
                    next(item for item in buttons if item.text() == title).click()
                    self.assertEqual((self.window.mode, self.window.day), (mode, today))
                    self.assertEqual(self.window.desk.day, other)

    def test_calendar_date_click_opens_selected_day_not_today(self):
        selected = self.window.today - timedelta(days=40)
        for mode in (1, 2):
            with self.subTest(mode=mode):
                self.window.change(mode=mode, day=selected)
                buttons = self.window.centralWidget().findChildren(QPushButton)
                next(item for item in buttons if item.accessibleName().startswith(selected.isoformat())).click()
                self.assertEqual((self.window.mode, self.window.day), (0, selected))

    def test_calendar_indents_children_without_double_counting(self):
        day = date(2028, 2, 28)
        root = self.store.save('task', '项目', day, '工作')
        self.store.save('task', '待处理', day, '工作', parent=root)
        done = self.store.save('task', '已完成', day, '工作', parent=root)
        skipped = self.store.save('task', '已放弃', day, '工作', parent=root)
        self.store.toggle(done, day)
        self.store.skip_day(skipped, day)
        self.store.save('task', '另一天', day + timedelta(days=1), '工作', parent=root)
        self.store.set_collapsed(root, True)
        for mode in (1, 2):
            for show_done in (True, False):
                with self.subTest(mode=mode, show_done=show_done):
                    self.window.change(mode=mode, day=day, show_done=show_done)
                    buttons = self.window.centralWidget().findChildren(QPushButton)
                    dates = {item.accessibleName()[:10]: item for item in buttons if '计划待办' in item.accessibleName()}
                    first = dates[day.isoformat()]
                    self.assertIn('□2', first.text())
                    self.assertNotIn('子项', first.text())
                    self.assertIn('×1', first.text())
                    self.assertEqual('✓1' in first.text(), show_done)
                    lines = first.toolTip().splitlines()
                    self.assertEqual(lines[:2], ['□ 项目', '　□ 待处理'])
                    self.assertIn('　× 已放弃', lines)
                    self.assertEqual('　✓ 已完成' in lines, show_done)
                    self.assertNotIn('[子任务]', first.toolTip())
                    self.assertNotIn('另一天', first.toolTip())
                    second = dates[(day + timedelta(days=1)).isoformat()]
                    self.assertIn('□1', second.text())
                    self.assertEqual(second.toolTip(), '项目\n　□ 另一天')

    def test_calendar_groups_interleaved_tasks_only_on_hover(self):
        day = date(2028, 3, 12)
        first = self.store.save('task', '准备汇报', day, '工作')
        second = self.store.save('task', '整理材料', day, '学习')
        self.store.save('task', '读文献', day, '学习', parent=second)
        self.store.save('task', '画图', day, '工作', parent=first)
        self.store.save('task', '排版', day, '工作', parent=first)
        for mode in (1, 2):
            with self.subTest(mode=mode):
                self.window.change(mode=mode, day=day)
                buttons = self.window.centralWidget().findChildren(QPushButton)
                header = next(item for item in buttons if item.accessibleName().startswith(day.isoformat()))
                self.assertEqual(header.toolTip().splitlines(),
                                 ['□ 准备汇报', '　□ 画图', '　□ 排版', '□ 整理材料', '　□ 读文献'])
                self.assertEqual(header.text(), '12  □5')
                self.assertFalse(any('画图' in item.text() or '准备汇报' in item.text()
                                     for item in header.parentWidget().findChildren(QPushButton)))
                header.click()
                self.assertEqual((self.window.mode, self.window.day), (0, day))

    def test_calendar_child_in_another_month_uses_parent_only_as_heading(self):
        day = date(2028, 5, 1)
        root = self.store.save('task', '上月项目', day - timedelta(days=1), '工作')
        self.store.save('task', '本月复查', day, '工作', parent=root)
        self.store.save('task', '本月总结', day, '工作', parent=root)
        for mode in (1, 2):
            self.window.change(mode=mode, day=day)
            header = next(item for item in self.window.centralWidget().findChildren(QPushButton)
                          if item.accessibleName().startswith(day.isoformat()))
            self.assertEqual(header.text(), '1  □2')
            self.assertEqual(header.toolTip(), '上月项目\n　□ 本月复查\n　□ 本月总结')

    def test_month_keeps_selected_date_visible_with_dense_task_groups(self):
        day = date(2028, 10, 31)
        first = day.replace(day=1)
        group = self.store.save('task', '每日计划', first, '学习', end_day=day)
        for name in ('看书', '笔记', '复习'):
            self.store.save('task', name, first, '学习', parent=group, end_day=day)
        self.window.resize(1000, 680)
        self.window.show()
        self.window.change(mode=2, day=day)
        self.app.processEvents()
        month = self.window.centralWidget().findChild(QScrollArea, 'month')
        header = next(item for item in month.findChildren(QPushButton)
                      if item.accessibleName().startswith(day.isoformat()))
        card = header.parentWidget()
        top = card.mapTo(month.viewport(), QPoint()).y()
        self.assertGreaterEqual(top, 0)
        self.assertLessEqual(top + card.height(), month.viewport().height())

    def test_week_and_month_show_each_planned_day_after_shortening(self):
        first = date(2028, 2, 28)
        middle = date(2028, 2, 29)
        last = date(2028, 3, 1)
        key = self.store.save('task', '跨月待办', first, '工作', end_day=last)

        def marked_days(mode, day):
            self.window.change(day=day, mode=mode)
            return {item.accessibleName()[:10] for item in self.window.centralWidget().findChildren(QPushButton)
                    if '跨月待办' in item.toolTip() and item.accessibleName()}

        self.assertEqual(marked_days(1, middle), {first.isoformat(), middle.isoformat(), last.isoformat()})
        self.assertEqual(marked_days(2, middle), {first.isoformat(), middle.isoformat()})
        self.assertEqual(marked_days(2, last), {last.isoformat()})
        self.store.save('task', '跨月待办', middle, '工作', key=key, end_day=middle)
        self.assertEqual(marked_days(1, middle), {first.isoformat(), middle.isoformat(), last.isoformat()})
        self.assertEqual(marked_days(2, middle), {first.isoformat(), middle.isoformat()})
        self.assertEqual(marked_days(2, last), {last.isoformat()})

    def test_desk_date_navigation_keeps_main_date_and_filters(self):
        desk = self.window.desk
        today = self.window.today
        tomorrow = today + timedelta(days=1)
        self.store.save('event', '明早例会', tomorrow, '工作', clock='09:00')
        self.store.save('task', '明日采购', tomorrow, '生活')
        self.store.save('task', '连续待办', today, '工作', end_day=tomorrow)
        desk.filter_by('工作')

        def click(text):
            next(item for item in desk.panel.findChildren(QPushButton) if text in (item.text(), item.accessibleName())).click()

        click('后一天')
        self.assertEqual(desk.day, tomorrow)
        self.assertEqual(self.window.day, today)
        self.assertEqual({item.full for item in desk.panel.findChildren(Elided)}, {'明早例会', '连续待办'})
        next(item for item in desk.panel.findChildren(QPushButton) if item.accessibleName() == '标为完成：连续待办').click()
        self.assertEqual(desk.day, tomorrow)
        self.assertTrue(any(item.accessibleName() == '撤销完成：连续待办' for item in desk.panel.findChildren(QPushButton)))
        click('前一天')
        self.assertTrue(any(item.accessibleName() == '标为完成：连续待办' for item in desk.panel.findChildren(QPushButton)))
        self.assertIn('大任务', {item.full for item in desk.panel.findChildren(Elided)})
        click('后一天')
        click('回今天')
        self.assertEqual(desk.day, today)
        self.assertEqual(desk.project, '工作')

    def test_desk_calendar_selects_date_for_new_items(self):
        desk = self.window.desk
        desk.expand()
        desk.show()
        self.addCleanup(desk.hide)
        self.app.processEvents()
        chosen = date(2028, 2, 29)
        next(item for item in desk.panel.findChildren(QPushButton) if item.accessibleName().startswith('选择日期：')).click()
        calendar = self.app.activePopupWidget().findChild(QCalendarWidget)
        self.assertEqual(calendar.selectedDate().toPyDate(), self.window.today)
        calendar.clicked.emit(QDate(chosen))
        self.app.processEvents()
        self.assertIsNone(self.app.activePopupWidget())
        self.assertEqual(desk.day, chosen)
        self.assertLessEqual(desk.panel.minimumSizeHint().width(), desk.width())
        seen = []

        def check(editor):
            seen.append((editor.category, editor.day.date().toPyDate()))
            return 0

        with patch.object(Editor, 'exec_', check):
            for text in ('＋ 日程', '＋ 任务', '随手记'):
                next(item for item in desk.panel.findChildren(QPushButton) if item.text() == text).click()
        self.assertEqual(seen, [('event', chosen), ('task', chosen), ('note', chosen)])

    def test_desk_rollover_only_follows_today(self):
        desk = self.window.desk
        today = date.today()
        yesterday = today - timedelta(days=1)
        self.window.today = desk.day = yesterday
        self.window.rollover()
        self.assertEqual(desk.day, today)
        self.window.today = yesterday
        selected = today - timedelta(days=2)
        desk.select_day(selected)
        self.window.rollover()
        self.assertEqual(desk.day, selected)

    def test_desk_adds_event_without_showing_main(self):
        desk = self.window.desk
        self.window.change(day=date.today() + timedelta(days=5))
        desk.filter_by('规划')

        def create(editor):
            self.assertIs(editor.parent(), desk)
            self.assertEqual(editor.category, 'event')
            self.assertEqual(editor.day.date().toPyDate(), date.today())
            self.assertEqual(editor.project.currentText(), '规划')
            editor.text.setText('预算讨论')
            next(item for item in editor.findChildren(QPushButton) if item.text() == '14:00').click()
            editor.save()
            return editor.result()

        with patch.object(Editor, 'exec_', create):
            next(item for item in desk.panel.findChildren(QPushButton) if item.text() == '＋ 日程').click()
        self.assertFalse(self.window.isVisible())
        self.assertIn('预算讨论', [item.full for item in desk.panel.findChildren(Elided)])
        self.window.change(day=date.today(), mode=0)
        self.assertIn('预算讨论', [item.full for item in self.window.centralWidget().findChildren(Elided)])
        event = self.store.between('event', date.today(), date.today())[0]
        self.assertEqual((event['clock'], event['project']), ('14:00', '规划'))

    def test_checking_keeps_independent_list_positions(self):
        for index in range(18):
            self.store.save('event', '日程%d' % index, date.today(), '工作', '10:30')
            self.store.save('task', '任务%d' % index, date.today(), '工作')
        self.window.change(mode=0)
        self.window.show()
        desk = self.window.desk
        desk.expand()
        desk.show()
        self.app.processEvents()

        def bars():
            return [panel.findChild(QScrollArea, name).verticalScrollBar() for panel, name in (
                (desk.panel, 'desk'), (self.window.centralWidget(), 'events'), (self.window.centralWidget(), 'tasks'))]

        positions = [bar.maximum() // 2 for bar in bars()]
        for bar, position in zip(bars(), positions):
            self.assertGreater(position, 0)
            bar.setValue(position)
        for panel, action in ((desk, '标为完成：任务3'), (self.window, '标为完成：日程8'),
                              (self.window, '撤销完成：日程8')):
            current = desk.panel if panel is desk else self.window.centralWidget()
            check = next(item for item in current.findChildren(QPushButton) if item.accessibleName() == action)
            self.assertEqual(check.width(), 24 if panel is desk else 22)
            check.click()
            self.app.processEvents()
            self.assertEqual([bar.value() for bar in bars()], positions)

    def test_task_list_keeps_position_when_completed_rows_disappear(self):
        for index in range(24):
            self.store.save('task', '任务%d' % index, date.today(), '工作')
        self.window.change(page=1, show_done=False)
        self.window.show()
        self.app.processEvents()
        panel = self.window.centralWidget()
        bar = panel.findChild(QScrollArea, 'tasks').verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(bar.maximum())
        next(item for item in panel.findChildren(QPushButton) if item.accessibleName() == '标为完成：任务23').click()
        self.app.processEvents()
        bar = self.window.centralWidget().findChild(QScrollArea, 'tasks').verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.value(), bar.maximum())

    def test_event_checkbox_is_shared_by_desk_and_day_view(self):
        key = self.store.save('event', '季度会议', date.today(), '工作', '10:30')
        self.window.change(mode=0)
        desk = self.window.desk
        next(item for item in desk.panel.findChildren(QPushButton) if item.accessibleName() == '标为完成：季度会议').click()
        self.assertTrue(self.store.get(key)['done'])
        for widget in (desk.panel, self.window.centralWidget()):
            title = next(item for item in widget.findChildren(Elided) if item.full == '季度会议')
            title.ensurePolished()
            self.assertTrue(title.font().strikeOut())
        next(item for item in self.window.centralWidget().findChildren(QPushButton)
             if item.accessibleName() == '撤销完成：季度会议').click()
        self.assertFalse(self.store.get(key)['done'])
        self.assertTrue(any(item.accessibleName() == '标为完成：季度会议' for item in desk.panel.findChildren(QPushButton)))

    def test_desk_child_defaults_skip_confirmation_and_elapsed_progress(self):
        today = date.today()
        last = today + timedelta(days=2)
        root = self.store.save('task', '季度工作', today, '工作', end_day=last, project='规划')
        self.window.change(mode=0)
        desk = self.window.desk

        def create(editor):
            self.assertIs(editor.parent(), desk)
            self.assertEqual(editor.parent_key, root)
            self.assertEqual(editor.project.currentText(), '规划')
            self.assertEqual(editor.end_day.date().toPyDate(), last)
            editor.text.setText('讨论方案')
            editor.save()
            return editor.result()

        def control(name):
            return next(item for item in desk.panel.findChildren(QPushButton) if item.accessibleName() == name)

        with patch.object(Editor, 'exec_', create):
            control('添加子任务：季度工作').click()
        with patch('app.QMessageBox.question', return_value=QMessageBox.No) as question:
            control('放弃当天：季度工作').click()
            self.assertIn(today.isoformat(), question.call_args.args[2])
            self.assertIn('不能撤销', question.call_args.args[2])
        self.assertFalse(self.store.skipped_on(self.store.get(root), today.isoformat()))
        with patch('app.QMessageBox.question', return_value=QMessageBox.Yes):
            control('放弃当天：季度工作').click()
        for widget in (desk.panel, self.window.centralWidget()):
            self.assertIn('0/1', [item.text() for item in widget.findChildren(QLabel)])
            for title in ('季度工作', '讨论方案'):
                entry = next(item for item in widget.findChildren(Elided) if item.full == title)
                entry.ensurePolished()
                self.assertTrue(entry.font().strikeOut())
                buttons = {item.accessibleName(): item for item in widget.findChildren(QPushButton)}
                cross = buttons['已放弃：' + title]
                self.assertEqual(cross.text(), '×')
                self.assertFalse(cross.isEnabled())
                self.assertNotIn('恢复待办：' + title, buttons)
                self.assertNotIn('放弃当天：' + title, buttons)
            self.assertTrue(any('已过 1/3 天' in item.text() for item in widget.findChildren(QLabel)))
        self.assertFalse(self.store.done_on(self.store.get(root), last.isoformat()))

    def test_all_views_count_children_outside_date_filter(self):
        for page, mode in [(0, 0), (0, 1), (1, 0)]:
            with self.subTest(page=page, mode=mode):
                self.window.change(page=page, mode=mode, show_done=True)
                titles = ['大任务', '今天待办']
                self.assert_tasks(self.window.desk.panel, titles, '1/2')
                if page == 1:
                    titles.append('上周完成')
                self.assert_tasks(self.window.centralWidget(), titles, '1/2')

    def test_fold_one_group_across_views_without_changing_progress(self):
        today = date.today()
        other = self.store.save('task', '其他工作', today, '工作')
        self.store.save('task', '其他子项', today, '工作', parent=other)
        self.window.change(mode=0)

        def control(widget, action):
            return next(item for item in widget.findChildren(QPushButton)
                        if item.accessibleName() == action + '子任务：大任务')

        def visible(widget):
            return {item.full for item in widget.findChildren(Elided) if item.isVisibleTo(widget)}

        desk = self.window.desk
        control(desk.panel, '收起').click()
        self.assertNotIn('今天待办', visible(self.window.centralWidget()))
        for page, mode in [(0, 0), (0, 1), (1, 0)]:
            self.window.change(page=page, mode=mode)
            for widget in (self.window.centralWidget(), desk.panel):
                self.assertEqual(visible(widget), {'大任务', '其他工作', '其他子项'})
                self.assertEqual(control(widget, '展开').text(), '▶')
                self.assertIn('1/2', [item.text() for item in widget.findChildren(QLabel)])
        self.assertNotIn('上周完成', visible(self.window.centralWidget()))
        control(self.window.centralWidget(), '展开').click()
        self.assertIn('今天待办', visible(desk.panel))
        self.assertIn('上周完成', visible(self.window.centralWidget()))
        self.assertEqual(control(desk.panel, '收起').text(), '▼')
        control(desk.panel, '收起').click()

        def create(editor):
            editor.text.setText('新增子项')
            editor.save()
            return editor.result()

        with patch.object(Editor, 'exec_', create):
            control(desk.panel, '添加').click()
        for widget in (self.window.centralWidget(), desk.panel):
            self.assertIn('新增子项', visible(widget))
            self.assertEqual(control(widget, '收起').text(), '▼')

    def test_no_fold_button_when_all_children_filtered_out(self):
        today = date.today()
        root = self.store.save('task', '本周计划', today, '工作', project='规划')
        self.store.save('task', '子项', today, '工作', parent=root, project='干部')
        self.window.refresh()
        desk = self.window.desk
        next(item for item in desk.panel.findChildren(QPushButton)
             if item.accessibleName() == '收起子任务：本周计划').click()
        for tag, title in [('规划', '本周计划'), ('干部', '子项')]:
            desk.filter_by(tag)
            self.assertEqual([item.full for item in desk.panel.findChildren(Elided)
                              if item.isVisibleTo(desk.panel)], [title])
            self.assertFalse(any(item.toolTip() in ('收起子任务', '展开子任务')
                                 for item in desk.panel.findChildren(QPushButton)))

    def test_collapse_hides_finished_children_without_changing_progress(self):
        third = self.store.save('task', '今天完成', date.today(), '工作', parent=self.root)
        self.store.toggle(third, date.today())
        self.window.refresh()
        for widget in (self.window.centralWidget(), self.window.desk.panel):
            finished = next(item for item in widget.findChildren(Elided) if item.full == '今天完成')
            finished.ensurePolished()
            self.assertTrue(finished.font().strikeOut())
        for caption, expanded in [('收起已完成', False), ('显示已完成', True)]:
            buttons = self.window.centralWidget().findChildren(QPushButton)
            next(button for button in buttons if button.text() == caption).click()
            titles = ['大任务', '今天待办']
            if expanded:
                titles.append('今天完成')
            for widget in (self.window.centralWidget(), self.window.desk.panel):
                self.assert_tasks(widget, titles, '2/3')

    def test_desk_filters_events_and_tasks_without_changing_main_view(self):
        today = date.today()
        self.store.save('event', '研讨会', today, '工作', '14:00', project='规划')
        self.store.save('task', '写提纲', today, '工作', project='规划')
        self.store.save('task', '排培训', today, '工作', project='员工发展')
        self.window.refresh()
        desk = self.window.desk
        next(item for item in desk.panel.findChildren(QPushButton) if item.text() == '规划').click()
        self.assertEqual({item.full for item in desk.panel.findChildren(Elided)}, {'研讨会', '写提纲'})
        self.assertIn('排培训', {item.full for item in self.window.centralWidget().findChildren(Elided)})
        desk.filter_by('全部')
        self.assertIn('排培训', {item.full for item in desk.panel.findChildren(Elided)})

    def test_desk_shows_area_and_work_tags_together(self):
        today = date.today()
        self.store.save('event', '学习安排', today, '学习', '09:00')
        self.store.save('event', '生活安排', today, '生活', '10:00')
        self.store.save('event', '工作安排', today, '工作', '11:00', project='干部')
        self.window.refresh()
        labels = {item.text() for item in self.window.desk.panel.findChildren(QLabel)}
        self.assertTrue({'工作', '学习', '生活', '干部'} <= labels)

    def test_editor_auto_manual_and_ambiguous_tags(self):
        editor = Editor(self.window, self.store, 'event', date.today())
        self.addCleanup(editor.deleteLater)
        editor.text.setText('干部轮岗')
        self.assertEqual(editor.work_tag(), '干部')
        editor.text.setText('干部年度规划')
        self.assertEqual(editor.work_tag(), '')
        editor.project.setCurrentText('员工发展')
        next(item for item in editor.findChildren(QPushButton) if item.text() == '14:00').click()
        editor.save()
        event = self.store.between('event', date.today(), date.today())[0]
        self.assertEqual((event['clock'], event['project']), ('14:00', '员工发展'))

    def test_inline_project_creation_cancel_and_auto_match(self):
        for save in (False, True):
            editor = Editor(self.window, self.store, 'task', date.today())
            self.addCleanup(editor.deleteLater)
            editor.text.setText('核对候选人')
            with patch('ui.QInputDialog.getText', return_value=(' 招聘 ', True)):
                next(item for item in editor.findChildren(QPushButton) if item.text() == '＋ 标签').click()
            self.assertEqual(editor.work_tag(), '招聘')
            self.assertNotIn('招聘', self.store.projects)
            if save:
                editor.save()
            else:
                editor.reject()
        self.assertIn('招聘', self.store.projects)
        self.assertEqual(next(row['project'] for row in self.store.tasks() if row['title'] == '核对候选人'), '招聘')
        note = Editor(self.window, self.store, 'note', date.today())
        self.addCleanup(note.deleteLater)
        note.text.setPlainText('招聘进度')
        self.assertEqual(note.work_tag(), '招聘')
        note.text.setPlainText('招聘与规划')
        self.assertEqual(note.work_tag(), '')
        note.project.setCurrentText('招聘')
        note.save()
        self.window.change(page=2)
        self.assertIn('招聘', [item.text() for item in self.window.centralWidget().findChildren(QLabel)])

    def test_custom_filter_in_desk_and_main_with_many_projects(self):
        today = date.today()
        for index in range(15):
            name = '综合事务项目' + str(index)
            self.store.save('event', name, today, '工作', '10:00', project=name, create_project=True)
        self.store.save('task', '会议材料', today, '工作', project=name)
        for mode in (0, 1, 2):
            self.window.change(mode=mode)
        desk = self.window.desk
        desk.expand()
        desk.show()
        self.app.processEvents()
        self.assertLessEqual(desk.panel.minimumSizeHint().width(), desk.width())
        more = desk.panel.findChild(QComboBox)
        more.activated[int].emit(more.findText(name))
        self.assertEqual({item.full for item in desk.panel.findChildren(Elided)}, {name, '会议材料'})
        self.window.change(page=1)
        selector = next(item for item in self.window.centralWidget().findChildren(QComboBox) if item.findText(name) >= 0)
        selector.setCurrentText(name)
        self.assertEqual([item.full for item in self.window.centralWidget().findChildren(Elided)], ['会议材料'])
        desk.hide()

    def test_settings_changes_are_staged_and_filters_follow_changes(self):
        dialog = Settings(self.window, self.store)
        self.addCleanup(dialog.deleteLater)
        with patch('ui.QInputDialog.getText', return_value=('培训', True)):
            dialog.add_project()
        dialog.reject()
        self.assertNotIn('培训', self.store.projects)
        self.window.change(page=1, filter_project='规划')
        self.window.desk.filter_by('干部')

        def edit_settings(settings):
            with patch('ui.QInputDialog.getText', return_value=('干部管理', True)):
                settings.rename_project()
            settings.project.setCurrentText('规划')
            with patch('ui.QMessageBox.question', return_value=QMessageBox.Yes):
                settings.remove_project()
            with patch('ui.QInputDialog.getText', return_value=('招聘', True)):
                settings.add_project()
            with patch.object(self.store.preferences, 'save'):
                settings.save()
            return settings.result()

        with patch.object(Settings, 'exec_', edit_settings):
            self.window.settings()
        self.assertEqual(self.window.projects, ('干部管理', '员工发展', '招聘'))
        self.assertEqual(self.window.desk.project, '干部管理')
        self.assertEqual(self.window.filter_project, '全部标签')

    def test_desk_reveals_new_tasks_beyond_first_screen(self):
        desk = self.window.desk
        day = desk.day + timedelta(days=1)
        for index in range(10):
            self.store.save('event', '会议%d' % index, day, '工作', '09:00')
        desk.select_day(day)
        desk.expand()
        desk.show()
        self.addCleanup(desk.hide)

        def create(editor):
            editor.text.setText('同名待办')
            editor.save()
            return editor.result()

        for count in range(1, 7):
            with patch.object(Editor, 'exec_', create):
                next(item for item in desk.panel.findChildren(QPushButton) if item.text() == '＋ 任务').click()
            self.app.processEvents()
            view = desk.panel.findChild(QScrollArea, 'desk')
            titles = [item for item in view.findChildren(Elided) if item.full == '同名待办']
            self.assertEqual(len(titles), count)
            self.assertEqual(titles[-1].visibleRegion().boundingRect(), titles[-1].rect())
        self.assertGreater(view.verticalScrollBar().value(), 0)
        view.verticalScrollBar().setValue(0)
        self.assertTrue(titles[-1].visibleRegion().isEmpty())

    def test_folded_desk_reveals_new_child_before_later_rows(self):
        desk = self.window.desk
        day = desk.day + timedelta(days=1)
        for index in range(24):
            key = self.store.save('task', '待办%d' % index, day, '工作')
            if index == 12:
                parent = key
        desk.select_day(day)
        desk.expand()
        desk.show()
        self.addCleanup(desk.hide)
        with patch('app.QCursor.pos', return_value=QPoint(-100, -100)):
            desk.fold()

        def create(editor):
            editor.text.setText('新增子任务')
            editor.save()
            return editor.result()

        with patch.object(Editor, 'exec_', create):
            self.window.edit('task', day, parent=parent)
        self.assertTrue(desk.folded)
        desk.expand()
        self.app.processEvents()
        title = next(item for item in desk.panel.findChildren(Elided) if item.full == '新增子任务')
        self.assertEqual(title.visibleRegion().boundingRect(), title.rect())
        bar = desk.panel.findChild(QScrollArea, 'desk').verticalScrollBar()
        self.assertTrue(0 < bar.value() < bar.maximum())

    def test_leave_folds_immediately_unless_pinned_or_interacting(self):
        desk = self.window.desk
        desk.toggle_visible()
        self.addCleanup(desk.hide)
        with patch('app.QCursor.pos', return_value=QPoint(-100, -100)):
            desk.pin()
            self.app.sendEvent(desk, QEvent(QEvent.Leave))
            self.assertFalse(desk.folded)
            desk.pin()
            for popup in ('activeModalWidget', 'activePopupWidget'):
                with patch.object(QApplication, popup, return_value=desk):
                    self.app.sendEvent(desk, QEvent(QEvent.Leave))
                    self.assertFalse(desk.folded)
                    self.assertTrue(desk.timer.isActive())
            self.app.sendEvent(desk, QEvent(QEvent.Leave))
            self.assertTrue(desk.folded)
            self.assertFalse(desk.timer.isActive())

    def test_desk_corners_are_transparent_in_both_states(self):
        desk = self.window.desk
        desk.expand()
        desk.show()
        self.addCleanup(desk.hide)
        for folded in (False, True):
            if folded:
                with patch('app.QCursor.pos', return_value=QPoint(-100, -100)):
                    desk.fold()
            self.app.processEvents()
            image = desk.grab().toImage()
            for left in (0, image.width() - 1):
                for top in (0, image.height() - 1):
                    self.assertEqual(image.pixelColor(left, top).alpha(), 0)
            self.assertEqual(image.pixelColor(image.width() // 2, image.height() // 2).alpha(), 255)

    def test_hide_collapses_to_ball_even_when_pinned_and_keeps_selection(self):
        desk = self.window.desk
        desk.toggle_visible()
        self.addCleanup(desk.hide)
        selected = self.window.today + timedelta(days=1)
        desk.select_day(selected)
        desk.filter_by('学习')
        for pinned in (False, True):
            if pinned:
                desk.pin()
            with patch('app.QCursor.pos', return_value=desk.geometry().center()):
                next(item for item in desk.panel.findChildren(QPushButton) if item.text() == '隐藏').click()
            self.app.processEvents()
            self.assertTrue(desk.isVisible() and desk.folded and desk.handle.isVisible())
            self.assertFalse(desk.panel.isVisible() or desk.timer.isActive())
            self.app.sendEvent(desk, QEvent(QEvent.Enter))
            self.assertTrue(desk.hover.isActive())
            QTest.qWait(350)
            self.assertTrue(desk.panel.isVisible())
            self.assertEqual((desk.day, desk.project, desk.pinned), (selected, '学习', pinned))
        desk.toggle_visible()
        self.assertFalse(desk.isVisible())

    def drag(self, grip, offset):
        start = grip.mapToGlobal(grip.rect().center())
        for kind, point in [(QEvent.MouseButtonPress, start), (QEvent.MouseMove, start + offset),
                            (QEvent.MouseButtonRelease, start + offset)]:
            button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
            buttons = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
            self.app.sendEvent(grip, QMouseEvent(kind, grip.mapFromGlobal(point), point,
                                                 button, buttons, Qt.NoModifier))

    def test_drag_ball_near_edge_preserves_anchor_and_click(self):
        desk = self.window.desk
        desk.toggle_visible()
        self.addCleanup(desk.hide)
        desk.collapse()
        area = self.app.primaryScreen().availableGeometry()
        self.app.sendEvent(desk, QEvent(QEvent.Enter))
        self.drag(desk.handle, area.topLeft() - desk.geometry().center())
        self.assertFalse(desk.hover.isActive())
        self.assertTrue(desk.folded)
        self.assertEqual(desk.pos(), area.topLeft())
        self.drag(desk.handle, QPoint(1, 1))
        self.assertFalse(desk.folded)
        self.assertTrue(area.contains(desk.geometry()))
        desk.collapse()
        self.assertEqual(desk.pos(), area.topLeft())
        self.app.sendEvent(desk, QEvent(QEvent.Enter))
        self.app.sendEvent(desk, QEvent(QEvent.Leave))
        self.assertFalse(desk.hover.isActive())

    def test_bell_is_visible_in_all_poses_and_faces_inward(self):
        desk = self.window.desk
        desk.toggle_visible()
        self.addCleanup(desk.hide)
        desk.collapse()
        area = self.app.primaryScreen().availableGeometry()
        for anchor in (area.center().x(), area.left(), area.right()):
            desk.anchor = QPoint(anchor, area.center().y())
            desk.place()
            image = desk.grab().toImage()
            if desk.handle.side == 1:
                image = image.mirrored(True, False)
            scale = image.devicePixelRatio()
            gold = image.pixelColor(round((34 if desk.handle.side else 62) * scale), round(48 * scale))
            scarf = image.pixelColor(round((18 if desk.handle.side else 29) * scale), round(22 * scale))
            self.assertGreater(scarf.blue(), scarf.red() + 80)
            self.assertGreater(gold.red(), 230)
            self.assertGreater(gold.green(), gold.blue() + 60)
            self.assertEqual(gold.alpha(), 255)
            self.assertEqual(image.pixelColor(image.width() - 1, 0).alpha(), 0)

    def test_bell_moves_inside_fixed_bounds_and_returns_to_rest(self):
        desk = self.window.desk
        desk.toggle_visible()
        self.addCleanup(desk.hide)
        desk.collapse()
        pet = desk.handle
        area = self.app.primaryScreen().availableGeometry()
        for anchor in (area.center().x(), area.left(), area.right()):
            desk.anchor = QPoint(anchor, area.center().y())
            desk.place()
            geometry = desk.geometry()
            pet.swing.setCurrentTime(0)
            still = desk.grab().toImage()
            for moment in (120, 360, 768):
                pet.swing.setCurrentTime(moment)
                self.assertNotEqual(desk.grab().toImage(), still)
                self.assertEqual(desk.geometry(), geometry)
            pet.swing.setCurrentTime(pet.swing.duration())
            self.assertEqual(desk.grab().toImage(), still)
            self.assertTrue(pet.idle.isActive())
            pet.sway()
            self.assertFalse(pet.idle.isActive())

    def test_bell_pauses_on_press_and_stops_when_not_visible(self):
        desk = self.window.desk
        desk.toggle_visible()
        self.addCleanup(desk.hide)
        desk.collapse()
        pet = desk.handle
        self.assertEqual(pet.swing.state(), pet.swing.Running)
        pet.swing.setCurrentTime(150)
        QTest.mousePress(pet, Qt.LeftButton)
        self.assertEqual(pet.swing.state(), pet.swing.NotRunning)
        self.assertEqual(pet.swing.currentTime(), 0)
        self.assertFalse(pet.idle.isActive())
        QTest.mouseRelease(pet, Qt.LeftButton, pos=QPoint(2, 2))
        self.assertTrue(desk.folded)
        self.assertEqual(pet.swing.state(), pet.swing.Running)
        desk.expand()
        self.assertEqual(pet.swing.state(), pet.swing.NotRunning)
        self.assertFalse(pet.idle.isActive())
        desk.collapse()
        pet.swing.setCurrentTime(pet.swing.duration())
        self.assertTrue(pet.idle.isActive())
        desk.hide()
        self.assertFalse(pet.idle.isActive())
        self.assertEqual(pet.swing.state(), pet.swing.NotRunning)

    def test_pet_peeks_from_both_edges_and_drags_back_out(self):
        desk = self.window.desk
        desk.toggle_visible()
        self.addCleanup(desk.hide)
        desk.collapse()
        area = self.app.primaryScreen().availableGeometry()
        for side, edge in [(-1, area.left()), (1, area.right())]:
            with self.subTest(side=side):
                target = QPoint(edge - side*48, area.center().y())
                self.drag(desk.handle, target - desk.geometry().center())
                self.assertEqual((desk.handle.side, desk.width(), desk.height()), (side, 48, 80))
                self.assertEqual(desk.anchor.x(), edge)
                self.assertTrue(area.contains(desk.geometry()))
                self.assertEqual(desk.handle.size(), desk.size())
                self.assertFalse(desk.hover.isActive())
                position = desk.pos()
                desk.handle.click()
                self.assertTrue(area.contains(desk.geometry()))
                desk.collapse()
                self.assertEqual(desk.pos(), position)
                self.drag(desk.handle, QPoint(-side*100, 0))
                self.assertEqual((desk.handle.side, desk.width(), desk.height()), (0, 80, 80))
                self.assertTrue(area.contains(desk.geometry()))

    def test_docked_panel_restores_peeking_pet_on_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            self.store.preferences.path = Path(folder) / 'settings.json'
            desk = Desk(self.window)
            self.addCleanup(desk.deleteLater)
            desk.render()
            desk.toggle_visible()
            area = self.app.primaryScreen().availableGeometry()
            self.drag(desk.panel.findChild(QLabel, 'clock'), QPoint(80, 0))
            desk.collapse()
            self.assertEqual(desk.handle.side, 1)
            self.assertEqual(desk.geometry().right(), area.right())
            desk.hide()
            restored = Desk(self.window)
            self.addCleanup(restored.deleteLater)
            restored.render()
            restored.expand()
            restored.collapse()
            self.assertEqual(restored.geometry(), desk.geometry())
            self.assertEqual(restored.handle.side, 1)

    def test_drag_clock_survives_fold_refresh_and_pin(self):
        desk = self.window.desk
        desk.toggle_visible()
        self.addCleanup(desk.hide)
        self.app.processEvents()
        origin = desk.pos()
        clock = desk.panel.findChild(QLabel, 'clock')
        with patch('app.QCursor.pos', return_value=QPoint(-100, -100)):
            QTest.mousePress(clock, Qt.LeftButton)
            self.app.sendEvent(desk, QEvent(QEvent.Leave))
            self.assertFalse(desk.folded)
            QTest.mouseRelease(clock, Qt.LeftButton)
        self.drag(clock, QPoint(-70, 0))
        self.assertEqual(desk.pos(), origin - QPoint(70, 0))
        next(item for item in desk.panel.findChildren(QPushButton) if item.text() == '固定').click()
        self.assertTrue(desk.pinned)
        self.drag(desk.panel.findChild(QLabel, 'clock'), QPoint(-40, 0))
        desk.collapse()
        desk.expand()
        self.assertEqual(desk.pos(), origin - QPoint(110, 0))
        self.assertTrue(desk.pinned)

    def test_drag_restores_position_after_restart_and_missing_screen(self):
        with tempfile.TemporaryDirectory() as folder:
            self.store.preferences.path = Path(folder) / 'settings.json'
            desk = Desk(self.window)
            desk.render()
            desk.toggle_visible()
            self.addCleanup(desk.deleteLater)
            desk.collapse()
            self.drag(desk.handle, QPoint(-110, 48))
            expected = desk.pos()
            desk.hide()
            restored = Desk(self.window)
            self.addCleanup(restored.deleteLater)
            restored.render()
            restored.expand()
            restored.collapse()
            self.assertEqual(restored.pos(), expected)
            self.assertFalse(self.store.preferences.path.exists())
            restored.anchor = QPoint(-99999, -99999)
            restored.expand()
            self.assertTrue(self.app.primaryScreen().availableGeometry().contains(restored.geometry()))

    def test_folded_handle_fills_window_and_reopens(self):
        desk = self.window.desk
        desk.expand()
        desk.show()
        self.app.processEvents()
        with patch('app.QCursor.pos', return_value=QPoint(-100, -100)):
            desk.fold()
        self.app.processEvents()
        self.assertTrue(desk.folded)
        self.assertEqual(desk.handle.size(), desk.size())
        self.assertEqual(desk.width(), desk.height())
        self.assertEqual(desk.height(), 80)
        self.assertEqual(desk.handle.text(), '')
        self.assertEqual(desk.handle.accessibleName(), '展开拾周')
        desk.handle.click()
        self.assertFalse(desk.folded)
        self.assertGreater(desk.width(), 350)
        desk.hide()
