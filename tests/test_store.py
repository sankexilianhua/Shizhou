import base64
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from store import Store, classify, span
from preferences import Preferences


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / '.tmp')
        self.store = Store(Path(self.temp.name) / 'items.sqlite3')
        self.today = date(2026, 12, 29)

    def tearDown(self):
        self.store.db.close()
        self.temp.cleanup()

    def test_fold_persists_until_child_added_or_parent_removed(self):
        root = self.store.save('task', '年度计划', self.today, '工作')
        self.store.save('task', '第一项', self.today, '工作', parent=root)
        self.store.set_collapsed(root, True)
        reopened = Store(Path(self.temp.name) / 'items.sqlite3')
        with closing(reopened.db):
            self.assertEqual(reopened.collapsed_tasks, {root})
            reopened.save('task', '第二项', self.today, '工作', parent=root)
            self.assertFalse(reopened.collapsed_tasks)
            reopened.set_collapsed(root, True)
            reopened.delete(root)
            self.assertFalse(reopened.collapsed_tasks)

    def test_period_boundaries(self):
        self.assertEqual(span(self.today, '周记'), (date(2026, 12, 28), date(2027, 1, 3)))
        self.assertEqual(span(date(2028, 2, 1), '月记')[1], date(2028, 2, 29))
        self.assertEqual(span(date(2026, 6, 30), '半年记'), (date(2026, 1, 1), date(2026, 6, 30)))

    def test_task_range_is_inclusive_and_rescheduling_preserves_history(self):
        first = date(2026, 12, 30)
        last = date(2027, 1, 3)
        key = self.store.save('task', '整理材料', first, '工作', end_day=last, project='规划')
        self.assertEqual(len(self.store.tasks(first, last)), 1)
        for offset in range(-1, 6):
            day = first + timedelta(days=offset)
            self.assertEqual(bool(self.store.tasks(day, day)), first <= day <= last)
        new_start = date(2026, 12, 27)
        new_end = date(2026, 12, 30)
        self.store.save('task', '整理材料', new_start, '工作', key=key, end_day=new_end)
        for offset in range(-1, 9):
            day = new_start + timedelta(days=offset)
            self.assertEqual([row['id'] for row in self.store.tasks(day, day)],
                             [key] if new_start <= day <= last else [])
        self.assertEqual(self.store.get(key)['project'], '规划')
        self.assertEqual(len(self.store.tasks()), 1)
        self.store.save('task', '整理材料', last, '工作', key=key, end_day=last)
        self.assertTrue(self.store.tasks(new_start, new_end)[0]['historical'])
        self.assertEqual(self.store.tasks(last, last)[0]['id'], key)

    def test_range_tasks_are_checked_per_day_and_missed_days_remain_visible(self):
        first = self.today - timedelta(days=1)
        last = self.today + timedelta(days=1)
        key = self.store.save('task', '每日核对', first, '工作', end_day=last)

        today_rows = self.store.tasks(self.today, self.today, include_overdue=True)
        self.assertEqual(today_rows[0]['target'], self.today.isoformat())
        self.assertEqual(today_rows[0]['missed_days'], (first.isoformat(),))
        self.assertFalse(today_rows[0]['day_done'])

        self.store.toggle(key, self.today, target=first)
        self.assertTrue(self.store.tasks(first, first)[0]['day_done'])
        self.assertFalse(self.store.tasks(self.today, self.today)[0]['day_done'])

        self.store.toggle(key, self.today, target=self.today)
        self.assertTrue(self.store.tasks(self.today, self.today)[0]['day_done'])
        self.assertIsNone(self.store.get(key)['done'])

    def test_rescheduling_keeps_old_range_and_daily_completion_history(self):
        first = self.today - timedelta(days=2)
        old_last = self.today - timedelta(days=1)
        new_first = self.today + timedelta(days=2)
        new_last = new_first + timedelta(days=1)
        key = self.store.save('task', '保留历史', first, '学习', end_day=old_last)
        self.store.toggle(key, self.today, target=first)
        self.store.save('task', '保留历史', new_first, '学习', key=key, end_day=new_last)

        old = self.store.tasks(first, first)[0]
        current = self.store.tasks(new_first, new_first)[0]
        self.assertTrue(old['historical'])
        self.assertTrue(old['day_done'])
        self.assertFalse(current['historical'])
        self.assertFalse(current['day_done'])

    def test_range_completion_parent_progress_and_reopen(self):
        end = self.today + timedelta(days=4)
        root = self.store.save('task', '父任务', self.today, '工作', end_day=end)
        child = self.store.save('task', '子任务', self.today, '工作', parent=root, end_day=end)
        self.store.toggle(child, self.today)
        self.assertEqual(self.store.tasks(end, end)[0]['child_done'], 0)
        self.assertEqual(self.store.tasks(self.today, self.today)[0]['child_done'], 1)
        self.assertIn('完成 1 项任务', self.store.draft('周记', self.today))
        self.store.save('task', '子任务', end, '工作', key=child, end_day=end)
        backup = Store(self.store.backup(self.temp.name))
        try:
            self.assertEqual(backup.get(child)['parent'], root)
            self.assertIsNone(backup.get(child)['done'])
            self.assertEqual(backup.get(child)['end_day'], end.isoformat())
            earlier = {row['id']: row for row in backup.tasks(self.today, self.today)}
            self.assertTrue(earlier[child]['historical'])
            self.assertTrue(earlier[child]['day_done'])
            backup.toggle(child, end)
            self.assertIsNone(backup.get(root)['done'])
        finally:
            backup.db.close()

    def test_elapsed_days_follow_calendar_not_checks_or_viewed_date(self):
        today = date.today()
        first = today - timedelta(days=2)
        last = today + timedelta(days=2)
        key = self.store.save('task', '跟进', first, '工作', end_day=last)
        self.assertEqual(self.store.tasks(first)[0]['elapsed_days'], 3)
        self.store.toggle(key, first)
        self.store.skip_day(key, today)
        row = self.store.tasks(last)[0]
        self.assertEqual((row['elapsed_days'], row['total_days'], row['completed_days']), (3, 5, 1))
        self.store.save('task', '跟进', last, '工作', end_day=last + timedelta(days=2), key=key)
        self.assertEqual(self.store.tasks()[0]['elapsed_days'], 0)
        self.store.save('task', '跟进', first, '工作', end_day=first + timedelta(days=1), key=key)
        self.assertEqual(self.store.tasks()[0]['elapsed_days'], 2)

    def test_skip_is_daily_final_and_keeps_previous_child_decisions(self):
        tomorrow = self.today + timedelta(days=1)
        root = self.store.save('task', '季度重点工作', self.today, '工作', end_day=tomorrow)
        children = [self.store.save('task', title, self.today, '工作', parent=root)
                    for title in ('准备', '沟通', '落实')]
        self.store.toggle(children[0], self.today)
        self.store.skip_day(children[1], self.today)
        self.store.toggle(root, self.today)
        self.assertFalse(self.store.done_on(self.store.get(root), self.today.isoformat()))
        self.assertTrue(self.store.skipped_on(self.store.get(children[1]), self.today.isoformat()))
        self.store.skip_day(root, self.today)
        rows = {item['id']: item for item in self.store.tasks(self.today)}
        self.assertEqual(rows[root]['child_done'], 1)
        self.assertEqual(rows[root]['completed_days'], 0)
        self.assertEqual(rows[root]['total_days'], 2)
        self.assertTrue(rows[children[0]]['day_done'])
        self.assertEqual({key for key, row in rows.items() if row['skipped']}, {root, *children[1:]})
        next_rows = self.store.tasks(tomorrow, include_overdue=True)
        self.assertEqual(len(next_rows), 4)
        self.assertFalse(any(row['skipped'] or row['day_done'] or row['missed_days'] for row in next_rows))
        self.store.skip_day(root, self.today)
        self.store.toggle(root, self.today)
        self.store.toggle(children[2], self.today)
        rows = self.store.tasks(self.today)
        self.assertEqual({row['id'] for row in rows if row['skipped']}, {root, *children[1:]})
        self.store.toggle(root, tomorrow)
        self.assertTrue(all(row['day_done'] for row in self.store.tasks(tomorrow)))
        self.assertEqual(sum(row['day_done'] for row in self.store.tasks(self.today)), 1)

    def test_skip_is_not_a_completion_or_a_reminder_after_reopening(self):
        task = self.store.save('task', '放弃示例', self.today, '生活')
        meeting = self.store.save('event', '日程示例', self.today, '工作', '09:00')
        self.store.toggle(meeting, self.today)
        self.store.skip_day(task, self.today)
        copy = Store(self.store.backup(self.temp.name))
        with closing(copy.db):
            self.assertTrue(copy.tasks(self.today)[0]['skipped'])
            self.assertFalse(copy.tasks(self.today + timedelta(days=1), include_overdue=True))
            draft = copy.draft('日记', self.today)
            self.assertIn('完成 0 项任务，期末待办 0 项', draft)
            self.assertIn('放弃的待办', draft)
            self.assertIn('已完成  日程示例', draft)
            copy.toggle(meeting, self.today)
            self.assertIsNone(copy.get(meeting)['done'])
            copy.skip_day(task, self.today)
            copy.toggle(task, self.today)
            self.assertTrue(copy.tasks(self.today)[0]['skipped'])
            self.assertFalse(copy.tasks(self.today + timedelta(days=1), include_overdue=True))

    def test_legacy_completed_range_can_be_reopened_one_day_at_a_time(self):
        path = Path(self.temp.name) / 'legacy-range.sqlite3'
        with closing(sqlite3.connect(str(path))) as database:
            database.executescript('''CREATE TABLE items(id INTEGER PRIMARY KEY, type TEXT, title TEXT, day TEXT,
                area TEXT, clock TEXT, kind TEXT, parent INTEGER, done TEXT, created TEXT, end_day TEXT);
                INSERT INTO items VALUES(1,'task','旧待办','2026-12-28','工作','','',NULL,'2026-12-29',
                                          '2026-12-28','2026-12-30');''')
        migrated = Store(path)
        with closing(migrated.db):
            self.assertEqual(migrated.tasks(self.today)[0]['completed_days'], 3)
            migrated.toggle(1, self.today)
        reopened = Store(path)
        with closing(reopened.db):
            self.assertEqual(reopened.tasks(self.today)[0]['completed_days'], 2)
            self.assertFalse(reopened.tasks(self.today)[0]['day_done'])
            self.assertEqual(reopened.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_rescheduled_family_keeps_checks_and_skips_without_old_reminders(self):
        start = self.today - timedelta(days=3)
        tomorrow = self.today + timedelta(days=1)
        root = self.store.save('task', '父任务', start, '工作', end_day=self.today)
        child = self.store.save('task', '子任务', start, '工作', parent=root)
        self.store.toggle(child, start)
        self.store.skip_day(root, start + timedelta(days=1))
        self.store.toggle(child, self.today)
        self.store.save('task', '父任务', self.today, '工作', end_day=tomorrow, key=root)
        self.assertEqual(self.store.get(child)['end_day'], tomorrow.isoformat())
        self.assertTrue(all(row['historical'] and row['day_done'] for row in self.store.tasks(start)))
        self.assertTrue(all(row['skipped'] for row in self.store.tasks(start + timedelta(days=1))))
        for row in self.store.tasks(self.today, include_overdue=True):
            self.assertTrue(row['day_done'])
            self.assertEqual((row['completed_days'], row['total_days']), (1, 2))
            self.assertEqual(row['missed_days'], ())
        self.assertTrue(all(not row['day_done'] for row in self.store.tasks(tomorrow)))

    def test_missed_dates_do_not_take_over_todays_checkbox(self):
        first = self.today - timedelta(days=3)
        key = self.store.save('task', '跟进', first, '工作', end_day=self.today)
        self.store.toggle(key, self.today)
        rows = self.store.tasks(self.today, include_overdue=True)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]['day_done'])
        self.assertEqual(len(rows[0]['missed_days']), 3)
        self.store.skip_day(key, first)
        later = self.store.tasks(self.today + timedelta(days=1), include_overdue=True)[0]
        self.assertEqual(later['target'], (first + timedelta(days=1)).isoformat())
        self.assertEqual(len(later['missed_days']), 2)

    def test_range_validation_and_overdue_reminders(self):
        yesterday = self.today - timedelta(days=1)
        key = self.store.save('task', '旧标题', yesterday, '生活', end_day=yesterday)
        with self.assertRaises(ValueError):
            self.store.save('task', '新标题', self.today, '生活', key=key, end_day=yesterday)
        self.assertEqual(self.store.get(key)['title'], '旧标题')
        self.assertFalse(self.store.tasks(self.today, self.today))
        self.assertEqual(self.store.tasks(self.today, self.today, include_overdue=True)[0]['id'], key)
        self.store.toggle(key, self.today)
        self.assertEqual(self.store.tasks(self.today, self.today, include_overdue=True)[0]['done'], self.today.isoformat())
        tomorrow = self.today + timedelta(days=1)
        self.assertFalse(self.store.tasks(tomorrow, tomorrow, include_overdue=True))

    def test_parent_child_completion_reversal_and_archive(self):
        root = self.store.save('task', '整理研究笔记', self.today - timedelta(days=8), '工作')
        first = self.store.save('task', '归纳资料', self.today - timedelta(days=7), '工作', parent=root)
        second = self.store.save('task', '补写结论', self.today, '工作', parent=root)
        self.store.toggle(first, self.today)
        self.assertIsNone(self.store.get(root)['done'])
        self.store.toggle(second, self.today)
        self.assertEqual(self.store.get(root)['done'], self.today.isoformat())
        self.assertIn('完成 2 项', self.store.draft('周记', self.today))
        self.store.toggle(second, self.today)
        self.assertIsNone(self.store.get(root)['done'])
        self.assertIsNone(self.store.get(second)['done'])
        self.assertEqual(self.store.get(first)['done'], self.today.isoformat())

    def test_completed_future_plan_is_in_review_period(self):
        future = self.today + timedelta(days=12)
        task = self.store.save('task', '提前完成准备', future, '学习')
        self.assertEqual(len(self.store.tasks(self.today, self.today + timedelta(days=6))), 0)
        self.store.toggle(task, self.today + timedelta(days=3))
        self.assertEqual(len(self.store.tasks(self.today, self.today + timedelta(days=6))), 1)
        self.assertIn('提前完成准备', self.store.draft('周记', self.today))

    def test_quick_note_classification_and_manual_review(self):
        self.store.save('note', '下周可以试试新的阅读安排', self.today, '学习')
        self.store.save('note', '这周的准备工作很顺利', self.today, '工作', kind='普通记录')
        draft = self.store.draft('周记', self.today)
        self.assertIn('储备想法', draft)
        self.assertIn('可以试试', draft)
        self.assertIn('普通记录', draft)

    def test_negated_note_outcomes(self):
        for text in ('今天没完成任务', '今天没有完成计划', '没有坚持下来', '进展不太顺利',
                     '尚未解决问题', '尝试了但没成功', '未按时完成'):
            with self.subTest(text=text):
                self.assertEqual(classify(text), '待改进')
        self.assertEqual(classify('没有放弃，终于完成任务'), '做得好的')
        self.assertEqual(classify('不妨试试新的方式'), '储备想法')
        self.assertEqual(classify('今天没有会议'), '普通记录')

    def test_daily_entries_feed_period_summary_and_personal_journal(self):
        self.store.save('event', '组会', self.today, '工作', '10:30')
        self.store.save('task', '整理大纲', self.today, '学习')
        self.store.write('日记', self.today, '今天找到了一种更省力的整理方式。')
        weekly = self.store.draft('周记', self.today)
        self.assertIn('日记摘录', weekly)
        self.assertIn('安排 1 场日程', weekly)
        self.store.write('周记', self.today, '这是我自己的周记。')
        self.assertEqual(self.store.journal('周记', self.today), '这是我自己的周记。')

    def test_backup_is_an_independent_sqlite_snapshot(self):
        task = self.store.save('task', '保留备份', self.today, '生活')
        backup = Store(self.store.backup(self.temp.name))
        try:
            self.store.delete(task)
            self.assertEqual(len(self.store.tasks()), 0)
            self.assertEqual(len(backup.tasks()), 1)
            self.assertEqual(backup.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        finally:
            backup.db.close()

    def test_existing_database_and_tag_inheritance(self):
        path = Path(self.temp.name) / 'legacy.sqlite3'
        old = sqlite3.connect(str(path))
        old.executescript('''CREATE TABLE items(id INTEGER PRIMARY KEY, type TEXT, title TEXT, day TEXT,
            area TEXT, clock TEXT, kind TEXT, parent INTEGER, done TEXT, created TEXT);
            INSERT INTO items VALUES(1,'task','已完成','2026-12-28','工作','','',NULL,'2026-12-29','2026-12-28');''')
        old.close()
        migrated = Store(path)
        try:
            self.assertEqual(migrated.get(1)['done'], '2026-12-29')
            self.assertEqual(migrated.get(1)['project'], '')
            self.assertIsNone(migrated.get(1)['end_day'])
            self.assertEqual(migrated.tasks(self.today, self.today)[0]['id'], 1)
            root = migrated.save('task', '培训', self.today, '工作', project='干部')
            child = migrated.save('task', '核对', self.today, '工作', parent=root)
            self.assertEqual(migrated.get(child)['project'], '干部')
            migrated.save('task', '核对', self.today, '生活', key=child, project='干部')
            self.assertEqual(migrated.get(child)['project'], '')
        finally:
            migrated.db.close()

    def test_project_rename_remove_export_and_backup(self):
        folder = Path(self.temp.name) / '导出'
        self.store.save_settings([(None, '招聘')], str(folder), '')
        project_id = self.store.projects['招聘']
        keys = [self.store.save(category, '校招', self.today, '工作', project='招聘')
                for category in ('task', 'event', 'note')]
        keys.append(self.store.save('task', '面试', self.today, '工作', parent=keys[0]))
        self.store.toggle(keys[-1], self.today)
        self.store.save_settings([('招聘', '人才引进')], str(folder), '')
        self.assertEqual(self.store.projects['人才引进'], project_id)
        self.assertTrue(all(self.store.get(key)['project'] == '人才引进' for key in keys))
        markdown = next(folder.rglob('*.md'))
        self.assertIn('人才引进', markdown.read_text(encoding='utf-8'))
        backup = Store(self.store.backup(Path(self.temp.name) / '备份'))
        try:
            self.assertEqual(backup.projects, self.store.projects)
            self.assertEqual(backup.get(keys[0])['project'], '人才引进')
        finally:
            backup.db.close()
        self.store.save_settings([('人才引进', None)], str(folder), '')
        self.assertTrue(all(self.store.get(key)['project'] == '' for key in keys))
        self.assertEqual(self.store.get(keys[0])['done'], self.today.isoformat())
        self.assertNotIn('人才引进', markdown.read_text(encoding='utf-8'))

    def test_desk_shortcuts_persist_and_allow_custom_order(self):
        self.store.save_settings([], '', '', shortcuts=('员工发展', '干部', '规划'))
        self.assertEqual(self.store.desk_shortcuts, ('员工发展', '干部', '规划'))
        reopened = Store(Path(self.temp.name) / 'items.sqlite3')
        try:
            self.assertEqual(reopened.desk_shortcuts, ('员工发展', '干部', '规划'))
        finally:
            reopened.db.close()

    def test_project_validation_and_rollback(self):
        original = self.store.projects
        for invalid in ('干部', '  ', '全部标签', '学习', '自动识别', '不加标签', '1234567890123', 'hr'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.store.save_settings([(None, 'HR'), (None, invalid)], '', '')
            self.assertEqual(self.store.projects, original)
        with self.assertRaises(ValueError):
            self.store.save_settings([('干部', '人才')], 'relative', '')
        self.assertEqual(self.store.projects, original)
        with self.assertRaises(ValueError):
            self.store.save('task', '无效子任务', self.today, '工作', parent=999, project='新项目', create_project=True)
        self.assertEqual(self.store.projects, original)

    def test_removed_presets_stay_removed_after_reopening(self):
        self.store.save_settings([(name, None) for name in self.store.projects], '', '')
        reopened = Store(Path(self.temp.name) / 'items.sqlite3')
        try:
            self.assertEqual(reopened.projects, {})
            reopened.save('task', '核对', self.today, '工作', project='薪酬', create_project=True)
        finally:
            reopened.db.close()
        self.assertEqual(list(self.store.projects), ['薪酬'])

    def test_export_backfill_edit_change_date_and_disable(self):
        notes = Path(self.temp.name) / '记录'
        journals = Path(self.temp.name) / '复盘'
        key = self.store.save('note', '待归档', self.today, '工作', project='规划')
        self.store.write('周记', self.today, '旧周记')
        self.store.preferences.save(str(notes), str(journals))
        self.store.export_all()
        self.assertFalse(self.store.export_error)
        first = notes / '拾周-随手记' / '2026-12-29.md'
        second = first.with_name('2026-12-30.md')
        weekly = journals / '拾周-周记' / '2026-12-28.md'
        self.assertIn('规划', first.read_text(encoding='utf-8'))
        self.assertIn('旧周记', weekly.read_text(encoding='utf-8'))
        self.store.save('note', '已改期', self.today + timedelta(days=1), '工作', key=key)
        self.assertNotIn('待归档', first.read_text(encoding='utf-8'))
        self.assertIn('已改期', second.read_text(encoding='utf-8'))
        self.store.delete(key)
        self.assertNotIn('已改期', second.read_text(encoding='utf-8'))
        self.store.write('周记', self.today, '修订')
        self.assertIn('修订', weekly.read_text(encoding='utf-8'))
        self.store.preferences.save('', '')
        self.store.write('周记', self.today, '停止导出')
        self.assertNotIn('停止导出', weekly.read_text(encoding='utf-8'))

    def test_external_edits_preserved_database_still_saves(self):
        self.store.preferences.save('', self.temp.name)
        self.store.write('日记', self.today, '旧内容')
        target = Path(self.temp.name) / '拾周-日记' / '2026-12-29.md'
        target.write_text('外部编辑', encoding='utf-8')
        self.store.write('日记', self.today, '新内容')
        self.assertEqual(target.read_text(encoding='utf-8'), '外部编辑')
        self.assertIn('未覆盖', self.store.export_error)
        self.assertEqual(self.store.journal('日记', self.today), '新内容')

    @unittest.skipUnless(sys.platform == 'win32', 'Windows DPAPI')
    def test_key_encrypted_across_reopen_and_removable(self):
        import win32crypt
        sample = 'test-only-local-shizhou'
        self.store.preferences.save('', '', sample)
        preferences = Preferences(Path(self.temp.name))
        self.assertNotIn(sample, preferences.path.read_text(encoding='utf-8'))
        self.assertEqual(win32crypt.CryptUnprotectData(base64.b64decode(preferences.encrypted_key),
                                                     None, None, None, 1)[1], sample.encode())
        preferences.save('', '')
        self.assertTrue(Preferences(Path(self.temp.name)).encrypted_key)
        preferences.save('', '', clear=True)
        self.assertFalse(Preferences(Path(self.temp.name)).encrypted_key)


if __name__ == '__main__':
    unittest.main()
