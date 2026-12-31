import calendar
import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from preferences import Preferences


AREAS = ('工作', '学习', '生活')
DEFAULT_PROJECTS = ('干部', '规划', '员工发展')
DESK_SLOTS = 3
RESERVED_PROJECTS = AREAS + ('全部', '全部标签', '自动识别', '不加标签')
KINDS = ('普通记录', '做得好的', '待改进', '储备想法', '思考感悟')
PERIODS = ('日记', '周记', '月记', '半年记', '年记')
DAY = timedelta(days=1)
POSITIVE = ('做得好', '顺利', '坚持', '完成', '解决', '成功')
NEGATED_OUTCOME = re.compile(r'(?:没有|没|未|不)(?:能|太|够|很|按时|如期|完全|顺利|好好)?(?:' + '|'.join(POSITIVE) + ')')


def day_count(first, last):
    return (date.fromisoformat(last) - date.fromisoformat(first)).days + 1


def planned(task, stamp):
    return task['day'] <= stamp <= (task['end_day'] or task['day'])


def project_name(text, existing):
    name = text.strip()
    if not 1 <= len(name) <= 12 or not name.isprintable():
        raise ValueError('标签名需为 1 至 12 个可见字符。')
    if name in RESERVED_PROJECTS:
        raise ValueError('这个名称已用于分类或筛选，请换个名字。')
    if any(name.casefold() == other.casefold() for other in existing):
        raise ValueError('已有同名标签，请直接选择。')
    return name


def span(day, period):
    if period == '日记':
        return day, day
    if period == '周记':
        start = day - DAY * day.weekday()
        return start, start + DAY * 6
    if period == '月记':
        return day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])
    if period == '半年记':
        return ((date(day.year, 1, 1), date(day.year, 6, 30)) if day.month < 7
                else (date(day.year, 7, 1), date(day.year, 12, 31)))
    if period == '年记':
        return date(day.year, 1, 1), date(day.year, 12, 31)
    raise ValueError(period)


def classify(text):
    if NEGATED_OUTCOME.search(text):
        return '待改进'
    for kind, words in [('待改进', ('没能', '失误', '不足', '做得不好', '拖延', '忘了', '改进', '失败')),
                        ('储备想法', ('想法', '灵感', '不妨', '可以试', '试试', '考虑', '想做', '也许')),
                        ('做得好的', POSITIVE),
                        ('思考感悟', ('发现', '意识到', '明白', '感悟', '原来', '觉得', '学到'))]:
        if any(word in text for word in words):
            return kind
    return KINDS[0]


class Store:
    def __init__(self, path):
        self.preferences = Preferences(None if str(path) == ':memory:' else Path(path).resolve().parent)
        self.export_error = ''
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript('''
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS items(
                id INTEGER PRIMARY KEY, type TEXT NOT NULL, title TEXT NOT NULL,
                day TEXT NOT NULL, area TEXT NOT NULL, clock TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT '', parent INTEGER REFERENCES items(id) ON DELETE CASCADE,
                done TEXT, created TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS by_day ON items(type,day);
            CREATE TABLE IF NOT EXISTS collapsed_tasks(
                item INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS journals(
                period TEXT NOT NULL, start TEXT NOT NULL, body TEXT NOT NULL,
                PRIMARY KEY(period,start));
        ''')
        columns = {column['name'] for column in self.rows('PRAGMA table_info(items)')}
        if 'end_day' not in columns:
            with self.db:
                self.db.execute('ALTER TABLE items ADD COLUMN end_day TEXT CHECK(end_day >= day)')
        if 'project' not in columns:
            with self.db:
                self.db.execute("ALTER TABLE items ADD COLUMN project TEXT NOT NULL DEFAULT ''")
        if not self.rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='projects'"):
            with self.db:
                self.db.execute('BEGIN')
                self.db.execute('CREATE TABLE projects(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL)')
                self.db.executemany('INSERT INTO projects(name) VALUES(?)', [(name,) for name in DEFAULT_PROJECTS])
                self.db.execute("INSERT OR IGNORE INTO projects(name) SELECT DISTINCT project FROM items WHERE project<>''")

        self.db.execute('''CREATE TABLE IF NOT EXISTS desk_shortcuts(
            slot INTEGER PRIMARY KEY, project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL)''')
        self.db.execute('''CREATE TABLE IF NOT EXISTS task_history(
            item INTEGER REFERENCES items(id) ON DELETE CASCADE, first TEXT, last TEXT, changed TEXT)''')
        if not self.rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_checks'"):
            with self.db:
                self.db.execute('BEGIN')
                self.db.execute('''CREATE TABLE task_checks(
                    item INTEGER REFERENCES items(id) ON DELETE CASCADE, day TEXT NOT NULL,
                    checked_on TEXT NOT NULL, inherited INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(item,day))''')
                self.db.execute('''WITH RECURSIVE old(item,stamp,last,done) AS (
                    SELECT id,day,end_day,done FROM items WHERE type='task' AND done IS NOT NULL AND end_day IS NOT NULL
                    UNION ALL SELECT item,date(stamp,'+1 day'),last,done FROM old WHERE stamp<last)
                    INSERT INTO task_checks SELECT item,stamp,done,1 FROM old''')
        if not self.rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_skips'"):
            with self.db:
                self.db.execute('BEGIN')
                self.db.execute('''CREATE TABLE task_skips(
                    item INTEGER REFERENCES items(id) ON DELETE CASCADE, day TEXT NOT NULL,
                    via_parent INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(item,day))''')
                self.db.execute('''INSERT OR IGNORE INTO task_checks SELECT id,day,done,1 FROM items
                                   WHERE type='task' AND end_day IS NULL AND done IS NOT NULL''')

    @property
    def collapsed_tasks(self):
        return {row['item'] for row in self.rows('SELECT item FROM collapsed_tasks')}

    def set_collapsed(self, key, collapsed):
        with self.db:
            if collapsed:
                self.db.execute('INSERT OR IGNORE INTO collapsed_tasks VALUES(?)', (key,))
            else:
                self.db.execute('DELETE FROM collapsed_tasks WHERE item=?', (key,))

    @property
    def desk_shortcuts(self):
        rows = self.rows('''SELECT projects.name FROM desk_shortcuts LEFT JOIN projects
                            ON projects.id=desk_shortcuts.project_id ORDER BY slot''')
        return tuple(row['name'] or '' for row in rows) if rows else None

    @property
    def projects(self):
        return {row['name']: row['id'] for row in self.rows('SELECT id,name FROM projects ORDER BY id')}

    def _change_project(self, old, new):
        projects = self.projects
        if old is not None and old not in projects:
            raise ValueError('原标签不存在。')
        if new is not None:
            new = project_name(new, (name for name in projects if name != old))
        if old is None:
            self.db.execute('INSERT INTO projects(name) VALUES(?)', (new,))
            return
        if new is None:
            self.db.execute('DELETE FROM projects WHERE name=?', (old,))
        else:
            self.db.execute('UPDATE projects SET name=? WHERE name=?', (new, old))
        self.db.execute('UPDATE items SET project=? WHERE project=?', (new or '', old))

    def save_settings(self, changes, notes, journals, key='', clear=False, endpoint=None, model=None,
                      shortcuts=None):
        with self.db:
            for old, new in changes:
                self._change_project(old, new)
            if shortcuts is not None:
                names = [name for name in shortcuts if name]
                projects = self.projects
                if len(shortcuts) not in (0, DESK_SLOTS) or not set(names) <= projects.keys():
                    raise ValueError('请重新选择桌面贴标签。')
                if len(set(names)) != len(names):
                    raise ValueError('桌面贴的常用标签不能重复。')
                self.db.execute('DELETE FROM desk_shortcuts')
                self.db.executemany('INSERT INTO desk_shortcuts(slot,project_id) VALUES(?,?)',
                                    [(slot, projects.get(name)) for slot, name in enumerate(shortcuts)])
            self.preferences.save(notes, journals, key, clear, endpoint, model)
        self.export_all()

    def rows(self, sql, args=()):
        return self.db.execute(sql, args).fetchall()

    def get(self, key):
        return self.db.execute('SELECT * FROM items WHERE id=?', (key,)).fetchone()

    def _ranges(self, key, row=None):
        row = row or self.get(key)
        ranges = [(row['day'], row['end_day'] or row['day'])]
        ranges.extend((item['first'], item['last']) for item in self.rows(
            'SELECT first,last FROM task_history WHERE item=? ORDER BY first', (key,)))
        return tuple(ranges)

    @staticmethod
    def _contains(ranges, stamp):
        return any(first <= stamp <= last for first, last in ranges)

    def task_on(self, task, stamp):
        ranges = task.get('ranges') if isinstance(task, dict) else None
        return self._contains(ranges or self._ranges(task['id'], task), stamp)

    def task_done(self, task, stamp=None):
        if stamp is not None:
            return self.done_on(task, stamp)
        return task['day_done'] if 'day_done' in task.keys() else bool(task['done'])

    def done_on(self, task, stamp):
        return bool(self._checked_on(task['id'], stamp, task))

    def skipped_on(self, task, stamp):
        if isinstance(task, dict) and 'skips' in task:
            return stamp in task['skips']
        return bool(self.db.execute('SELECT 1 FROM task_skips WHERE item=? AND day=?',
                                    (task['id'], stamp)).fetchone())

    def _checked_on(self, key, stamp, row=None):
        if isinstance(row, dict) and 'checks' in row:
            return row['checks'].get(stamp)
        checked = self.db.execute('SELECT checked_on FROM task_checks WHERE item=? AND day=?',
                                  (key, stamp)).fetchone()
        return checked['checked_on'] if checked else None

    def _refresh_done(self, key):
        row = self.get(key)
        first, last = row['day'], row['end_day'] or row['day']
        count, latest = self.db.execute('''SELECT count(*),max(checked_on) FROM task_checks
                                          WHERE item=? AND day BETWEEN ? AND ?''', (key, first, last)).fetchone()
        done = latest if count == day_count(first, last) else None
        self.db.execute('UPDATE items SET done=? WHERE id=?', (done, key))

    def save(self, category, title, day, area, clock='', kind='', parent=None, key=None, project=None,
             create_project=False, new_projects=(), end_day=None):
        title = title.strip()
        if not title:
            raise ValueError('内容不能为空')
        if category == 'note' and not kind:
            kind = classify(title)
        previous = self.get(key) if key is not None else None
        if end_day is not None:
            if category != 'task' or end_day < day:
                raise ValueError('待办结束日期不能早于开始日期')
            end_day = end_day.isoformat()
        elif previous and previous['end_day']:
            end_day = max(day.isoformat(), previous['end_day'])
        if area != '工作':
            project = ''
        elif project is None:
            source = previous or (self.get(parent) if parent else None)
            project = source['project'] if source else ''
        with self.db:
            for name in new_projects:
                self._change_project(None, name)
            if project and project not in self.projects:
                if not create_project:
                    raise ValueError('未知工作标签')
                project = project.strip()
                self._change_project(None, project)
            values = (title, day.isoformat(), end_day, area, clock, kind, project)
            if key is None:
                if parent is not None:
                    root = self.get(parent)
                    if category != 'task' or not root or root['type'] != 'task' or root['parent']:
                        raise ValueError('仅支持两级任务')
                    if end_day is None and day.isoformat() == root['day']:
                        values = (values[0], values[1], root['end_day']) + values[3:]
                key = self.db.execute('''INSERT INTO items(title,day,end_day,area,clock,kind,project,type,parent,created)
                    VALUES(?,?,?,?,?,?,?,?,?,?)''', values + (category, parent, date.today().isoformat())).lastrowid
                if parent:
                    self.db.execute('DELETE FROM collapsed_tasks WHERE item=?', (parent,))
                    self._sync(parent, date.today().isoformat())
            else:
                changed_range = previous and category == 'task' and (
                    previous['day'], previous['end_day'] or previous['day']) != (
                        values[1], end_day or values[1])
                if changed_range:
                    group = [previous] + self.rows('''SELECT * FROM items WHERE parent=? AND day=?
                        AND coalesce(end_day,day)=?''', (key, previous['day'], previous['end_day'] or previous['day']))
                    for member in group:
                        self.db.execute('INSERT INTO task_history VALUES(?,?,?,?)',
                                        (member['id'], member['day'], member['end_day'] or member['day'],
                                         datetime.now().isoformat()))
                        self.db.execute('UPDATE items SET day=?,end_day=? WHERE id=?',
                                        (values[1], end_day, member['id']))
                        self._refresh_done(member['id'])
                self.db.execute('''UPDATE items SET title=?,day=?,end_day=?,area=?,clock=?,kind=?,project=?
                                   WHERE id=?''', values + (key,))
                if changed_range:
                    self._sync(previous['parent'] or key, date.today().isoformat())
        if category == 'note':
            if previous and previous['day'] != day.isoformat():
                self.export_notes(previous['day'])
            self.export_notes(day.isoformat())
        return key

    def _set_day(self, task, stamp, done):
        key = task['id']
        if self.skipped_on(task, stamp):
            return
        if done:
            self.db.execute('INSERT OR IGNORE INTO task_checks VALUES(?,?,?,0)', (key, stamp, done))
        else:
            self.db.execute('DELETE FROM task_checks WHERE item=? AND day=?', (key, stamp))
        self._refresh_done(key)

    def _sync(self, parent, today, stamp=None):
        if not parent:
            return
        root = self.get(parent)
        children = self.rows('SELECT * FROM items WHERE parent=?', (parent,))
        if not children:
            return
        if not root['end_day'] or root['end_day'] == root['day']:
            self._set_day(root, root['day'], today if all(child['done'] for child in children) else None)
            return
        if stamp:
            stamps = {stamp}
        else:
            stamps = {entry['day'] for entry in self.rows('''SELECT DISTINCT day FROM task_checks
                      WHERE item=? OR item IN (SELECT id FROM items WHERE parent=?)''', (parent, parent))}
        for target in stamps:
            if not planned(root, target):
                continue
            active = [child for child in children if planned(child, target)]
            if active:
                complete = all(self.done_on(child, target) for child in active)
                self._set_day(root, target, today if complete else None)

    def toggle(self, key, today, target=None):
        with self.db:
            task = self.get(key)
            if not task:
                return
            if task['type'] == 'event':
                self.db.execute('UPDATE items SET done=? WHERE id=?',
                                (None if task['done'] else today.isoformat(), key))
                return
            stamp = (target or today).isoformat()
            if target is None:
                stamp = max(task['day'], min(stamp, task['end_day'] or task['day']))
            if task['type'] != 'task' or not planned(task, stamp):
                return
            if self.skipped_on(task, stamp):
                return
            done = None if self.done_on(task, stamp) else today.isoformat()
            children = [child for child in self.rows('SELECT * FROM items WHERE parent=?', (key,))
                        if planned(child, stamp)]
            if done and any(self.skipped_on(child, stamp) for child in children):
                return
            self._set_day(task, stamp, done)
            for child in children:
                self._set_day(child, stamp, done)
            self._sync(task['parent'], today.isoformat(), stamp)

    def _skip(self, task, stamp, inherited=False):
        key = task['id']
        if self.done_on(task, stamp) or self.skipped_on(task, stamp):
            return
        self.db.execute('INSERT INTO task_skips VALUES(?,?,?)', (key, stamp, inherited))
        for child in self.rows('SELECT * FROM items WHERE parent=?', (key,)):
            if planned(child, stamp):
                self._skip(child, stamp, inherited=True)

    def skip_day(self, key, target):
        stamp = target.isoformat()
        with self.db:
            task = self.get(key)
            if task and task['type'] == 'task' and planned(task, stamp):
                self._skip(task, stamp)

    def delete(self, key):
        with self.db:
            item = self.get(key)
            self.db.execute('DELETE FROM items WHERE id=?', (key,))
            self._sync(item['parent'], date.today().isoformat())
        if item['type'] == 'note':
            self.export_notes(item['day'])

    def between(self, category, start, end):
        return self.rows('SELECT * FROM items WHERE type=? AND day BETWEEN ? AND ? ORDER BY day,clock,id',
                         (category, start.isoformat(), end.isoformat()))

    def tasks(self, start=None, end=None, include_overdue=False):
        first = start.isoformat() if start else None
        last = (end or start).isoformat() if start else None
        today = date.today().isoformat()
        focus = max(first, min(last, today)) if start else today
        rows = self.rows("SELECT * FROM items WHERE type='task' ORDER BY day,id")
        titles = {row['id']: row['title'] for row in rows if not row['parent']}
        checks, skips, children, history = (defaultdict(factory) for factory in (dict, set, list, list))
        for entry in self.rows('SELECT * FROM task_checks'):
            checks[entry['item']][entry['day']] = entry['checked_on']
        for entry in self.rows('SELECT * FROM task_skips'):
            skips[entry['item']].add(entry['day'])
        for entry in self.rows('SELECT * FROM task_history ORDER BY changed DESC'):
            history[entry['item']].append((entry['first'], entry['last']))
        for row in rows:
            if row['parent']:
                children[row['parent']].append(row)
        result = []
        for row in rows:
            key = row['id']
            begin, finish = row['day'], row['end_day'] or row['day']
            ranges = ((begin, finish), *history[key])
            visible = not start or (begin <= last and finish >= first)
            old = next(((left, right) for left, right in history[key]
                        if start and left <= last and right >= first), None)
            missed = []
            if (include_overdue or not start) and begin < focus:
                length = min(day_count(begin, finish), day_count(begin, focus) - 1)
                initial = date.fromisoformat(begin)
                for offset in range(length):
                    stamp = (initial + DAY * offset).isoformat()
                    if stamp not in checks[key] and stamp not in skips[key]:
                        missed.append(stamp)
            completed = [stamp for stamp, checked in checks[key].items()
                         if start and first <= checked <= last and begin <= stamp <= finish]
            if not (visible or old or missed or completed):
                continue
            if old and first == last and not visible:
                target = first
            elif visible and (finish >= focus or not missed):
                target = max(begin, min(finish, focus))
            elif missed:
                target = missed[0]
            elif completed:
                target = max(completed)
            else:
                target = max(old[0], min(old[1], focus))
            historical = not planned(row, target)
            family = children[key]
            if historical:
                family = [child for child in family if planned(child, target) or self._contains(history[child['id']], target)]
            child_done = sum(target in checks[child['id']] if planned(child, target) or historical
                             or self._contains(history[child['id']], target)
                             else bool(child['done']) for child in family)
            result.append(dict(row, parent_title=titles.get(row['parent']), target=target, day_done=target in checks[key],
                               skipped=target in skips[key], checks=checks[key], skips=skips[key],
                               ranges=ranges, history_ranges=tuple(history[key]), historical=historical,
                               missed_days=tuple(missed), child_count=len(family), child_done=child_done,
                               child_skipped=any(planned(child, target) and target in skips[child['id']]
                                                 for child in family),
                               elapsed_days=max(0, day_count(begin, min(today, finish))),
                               completed_days=sum(begin <= stamp <= finish for stamp in checks[key]),
                               total_days=day_count(begin, finish)))
        return sorted(result, key=lambda item: (item['day_done'] or item['skipped'], item['target'], item['id']))

    def journal(self, period, day):
        row = self.db.execute('SELECT body FROM journals WHERE period=? AND start=?',
                              (period, span(day, period)[0].isoformat())).fetchone()
        return row[0] if row else ''

    def write(self, period, day, text):
        start = span(day, period)[0].isoformat()
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO journals VALUES(?,?,?)', (period, start, text))
        self.export(period, start, text)

    def export(self, period, start, text):
        try:
            self.preferences.export(period, start, text)
        except OSError as error:
            self.export_error = str(error)

    def export_notes(self, stamp):
        if not self.preferences.notes:
            return
        rows = self.rows("SELECT * FROM items WHERE type='note' AND day=? ORDER BY id", (stamp,))
        entries = ['## {} · {}\n\n{}'.format(row['project'] or row['area'], row['kind'], row['title']) for row in rows]
        self.export('随手记', stamp, '\n\n'.join(entries))

    def export_all(self):
        self.export_error = ''
        if self.preferences.notes:
            for row in self.rows("SELECT DISTINCT day FROM items WHERE type='note'"):
                self.export_notes(row['day'])
        if self.preferences.journals:
            for row in self.rows('SELECT * FROM journals'):
                self.export(row['period'], row['start'], row['body'])

    def draft(self, period, day):
        start, end = span(day, period)
        limits = (start.isoformat(), end.isoformat())
        finished = self.rows('''SELECT task.id, task.title, task.area, max(checks.checked_on) AS done, count(*) AS days
                                FROM items task JOIN task_checks checks ON checks.item=task.id
                                WHERE checks.checked_on BETWEEN ? AND ? AND NOT EXISTS(
                                    SELECT 1 FROM items WHERE parent=task.id)
                                GROUP BY task.id ORDER BY max(checks.checked_on)''', limits)
        skipped = self.rows('''SELECT task.title, skips.day FROM items task JOIN task_skips skips ON skips.item=task.id
                               WHERE skips.day BETWEEN ? AND ? AND NOT EXISTS(
                                   SELECT 1 FROM items WHERE parent=task.id) ORDER BY skips.day''', limits)
        pending = self.rows('''WITH plans AS (
                SELECT id, title, day, min(coalesce(end_day,day),:cutoff) AS deadline FROM items AS task
                WHERE type='task' AND day<=:cutoff AND created<=:cutoff
                AND NOT EXISTS(SELECT 1 FROM items WHERE parent=task.id))
            SELECT * FROM plans WHERE
                (SELECT count(*) FROM task_checks WHERE item=plans.id AND day BETWEEN plans.day AND plans.deadline
                    AND checked_on<=:cutoff) +
                (SELECT count(*) FROM task_skips WHERE item=plans.id AND day BETWEEN plans.day AND plans.deadline)
                < julianday(deadline) - julianday(day) + 1 ORDER BY day''', {'cutoff': limits[1]})
        events = self.between('event', start, end)
        notes = self.between('note', start, end)
        lines = ['完成 {} 项任务，期末待办 {} 项，安排 {} 场日程。'.format(len(finished), len(pending), len(events)),
                 '  ·  '.join('{} {} 项'.format(area, sum(row['area'] == area for row in finished)) for area in AREAS)]
        if finished:
            lines.extend(['', '完成的任务'] + ['{}  {}（{} 天）'.format(row['done'][5:], row['title'], row['days'])
                                                for row in finished])
        for heading, rows, field in [('截至期末仍待办 · 原计划日期', pending, 'day'), ('放弃的待办 · 未完成', skipped, 'day')]:
            if rows:
                lines.extend(['', heading] + ['{}  {}'.format(row[field][5:], row['title']) for row in rows])
        if events:
            lines.extend(['', '日程安排'] + ['{}  {}  {}'.format(row['day'][5:], '已完成' if row['done'] else '未完成',
                                                                row['title']) for row in events])
        for kind in KINDS:
            entries = [row['day'][5:] + '  ' + row['title'] for row in notes if row['kind'] == kind]
            if entries:
                lines.extend(['', kind] + entries)
        if period != PERIODS[0]:
            lower = PERIODS[PERIODS.index(period)-1]
            entries = self.rows('''SELECT * FROM journals WHERE period=? AND start BETWEEN ? AND ? AND trim(body)<>'' ORDER BY start''',
                                (lower,) + limits)
            if entries:
                lines.extend(['', lower + '摘录 · 按起始日归档'] + [row['start'] + '  ' + row['body'] for row in entries])
        if pending:
            lines.extend(['', '复盘提示', '「{}」还可以拆成哪一个最小步骤？'.format(pending[0]['title'])])
        elif finished:
            lines.extend(['', '复盘提示', '完成「{}」时，哪种做法值得保留？'.format(finished[-1]['title'])])
        return '\n'.join(lines)

    def backup(self, directory):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / datetime.now().strftime('拾周-%Y%m%d-%H%M%S-%f.sqlite3')
        dest = sqlite3.connect(str(target))
        try:
            self.db.backup(dest)
        finally:
            dest.close()
        return target
