import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QDate
from PyQt5.QtWidgets import QApplication, QCalendarWidget, QComboBox, QLabel, QMessageBox, QPushButton, QScrollArea
from app import Planner, Store, Elided, Editor, Settings, STYLE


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

    def test_folded_handle_fills_window_and_reopens(self):
        desk = self.window.desk
        desk.expand()
        desk.show()
        self.app.processEvents()
        from PyQt5.QtCore import QPoint
        with patch('app.QCursor.pos', return_value=QPoint(-100, -100)):
            desk.fold()
        self.app.processEvents()
        self.assertTrue(desk.folded)
        self.assertEqual(desk.handle.size(), desk.size())
        self.assertGreaterEqual(desk.height(), 110)
        desk.handle.click()
        self.assertFalse(desk.folded)
        self.assertGreater(desk.width(), 350)
        desk.hide()
