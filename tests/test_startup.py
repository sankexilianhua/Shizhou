import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import import_legacy_data, prepare_user_data
from store import Store


class StartupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / '.tmp')
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name) / '旧版 #1'
        self.source.mkdir()
        self.destination = Path(temporary.name) / 'installed'
        self.database = self.destination / 'shizhou.sqlite3'

    def test_import_is_independent_and_never_overwrites(self):
        original = Store(self.source / self.database.name)
        with closing(original.db):
            original.write('日记', date.today(), '迁移前')
            original.preferences.save('', '', model='test-only')
            import_legacy_data(self.source, self.destination)
            original.write('日记', date.today(), '迁移后')
        with self.assertRaises(ValueError):
            import_legacy_data(self.source, self.destination)
        imported = Store(self.database)
        with closing(imported.db):
            self.assertEqual(imported.journal('日记', date.today()), '迁移前')
            self.assertEqual(imported.preferences.model, 'test-only')
        with patch.object(sys, 'frozen', True, create=True):
            self.assertTrue(prepare_user_data(self.destination))

    def test_invalid_source_can_be_retried(self):
        with self.assertRaises(ValueError):
            import_legacy_data(self.source, self.destination)
        with closing(sqlite3.connect(str(self.source / self.database.name))) as other:
            other.execute('CREATE TABLE other(id INTEGER)')
        with self.assertRaises(sqlite3.Error):
            import_legacy_data(self.source, self.destination)
        self.assertFalse(self.database.exists())

    def test_settings_failure_does_not_finish_import(self):
        original = Store(self.source / self.database.name)
        original.db.close()
        (self.source / 'settings.json').write_text('{}', encoding='utf-8')
        with patch('app.shutil.copyfile', side_effect=OSError), self.assertRaises(OSError):
            import_legacy_data(self.source, self.destination)
        self.assertFalse(self.database.exists())
        self.assertFalse((self.destination / 'settings.json').exists())
        import_legacy_data(self.source, self.destination)
        self.assertTrue(self.database.is_file())

    def test_source_run_does_not_prompt_for_import(self):
        self.assertTrue(prepare_user_data(self.source))
