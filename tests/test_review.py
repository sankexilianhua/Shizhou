import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from queue import Queue
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtWidgets import QApplication, QPushButton
from app import Planner, Settings, Store, STYLE
from preferences import Preferences, chat_endpoint
from review import ReviewDialog, run_request


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[2] / '.tmp')
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.store = Store(self.directory / 'items.sqlite3')
        self.addCleanup(self.store.db.close)
        self.prefs = self.store.preferences
        self.endpoint = 'https://api.example.org/v1'
        self.key = 'dummy-key-for-offline-test'

    def configure(self):
        self.prefs.save('', '', self.key, endpoint=self.endpoint, model='test-model')

    def test_key_only_upgrade_and_host_change(self):
        self.prefs.save('', '', self.key)
        self.assertFalse(self.prefs.ai_ready)
        self.prefs.save('', '', endpoint=self.endpoint + '/', model='test-model')
        loaded = Preferences(self.directory)
        self.assertTrue(loaded.ai_ready)
        self.assertEqual(loaded.api_key(), self.key)
        self.assertEqual(loaded.endpoint, self.endpoint + '/chat/completions')
        self.assertNotIn(self.key, loaded.path.read_text(encoding='utf-8'))
        with self.assertRaises(ValueError):
            loaded.save('', '', endpoint='https://other.example.org')
        loaded.save('', '', clear=True)
        self.assertFalse(Preferences(self.directory).ai_ready)

    def test_unsafe_addresses_rejected(self):
        for address in ('http://example.org', 'https://name@example.org', 'https://example.org?key=foo',
                        'https://example.org:wrong', 'https://example.org/ bad'):
            with self.subTest(address=address), self.assertRaises(ValueError):
                chat_endpoint(address)

    def test_settings_shortcut_and_ready_button(self):
        window = Planner(self.store)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.desk.deleteLater)
        window.change(page=3)

        def setup(dialog):
            self.assertEqual(dialog.tabs.currentIndex(), 1)
            dialog.endpoint.setText(self.endpoint)
            dialog.model.setText('test-model')
            dialog.key.setText(self.key)
            dialog.save()
            return dialog.result()

        with patch('review.HTTPSConnection') as connection, patch.object(Settings, 'exec_', setup):
            next(item for item in window.centralWidget().findChildren(QPushButton)
                 if item.text() == '设置 AI 复盘').click()
            self.assertIn('AI 复盘', [item.text() for item in window.centralWidget().findChildren(QPushButton)])
            connection.assert_not_called()

    def test_preview_edit_confirm_and_append(self):
        self.configure()
        window = Planner(self.store)
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.desk.deleteLater)
        today = date.today()
        self.store.write('日记', today, '删掉这句')
        self.store.write('周记', today, '原文')
        window.change(page=3)

        def preview(dialog):
            self.assertIn('删掉这句', dialog.text.toPlainText())
            self.assertNotIn('原文', dialog.text.toPlainText())
            connection.assert_not_called()
            dialog.text.setPlainText('仅发送此句')
            dialog.send.click()
            result = dialog.results.get(timeout=3)
            dialog.results.put(result)
            dialog.receive()
            self.assertEqual(dialog.text.toPlainText(), '初稿')
            self.assertEqual(self.store.journal('周记', today), '原文')
            dialog.text.setPlainText('修改过的初稿')
            dialog.append.click()
            return dialog.result()

        with patch('review.HTTPSConnection') as connection, patch.object(ReviewDialog, 'exec_', preview):
            client = connection.return_value
            response = client.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps({'choices': [{'message': {'content': '初稿'}}]}).encode()
            window.ai_review()
            method, path, body, headers = client.request.call_args.args
            self.assertEqual((method, path), ('POST', '/v1/chat/completions'))
            self.assertEqual(headers['Authorization'], 'Bearer ' + self.key)
            self.assertEqual(json.loads(body)['messages'][-1]['content'], '仅发送此句')
            self.assertNotIn(self.key.encode(), body)
            client.request.assert_called_once()
        self.assertEqual(self.store.journal('周记', today), '原文\n\n修改过的初稿')
        self.assertEqual(self.store.journal('日记', today), '删掉这句')

    def test_cancel_and_failure_preserve_material(self):
        self.configure()
        with patch('review.HTTPSConnection') as connection:
            dialog = ReviewDialog(None, self.prefs, '周记', '材料')
            self.addCleanup(dialog.deleteLater)
            dialog.cancel.click()
            connection.assert_not_called()
            for status in (302, 401, 429, 500, 200):
                results = Queue()
                response = connection.return_value.getresponse.return_value
                response.status = status
                response.read.return_value = self.key.encode()
                run_request(results, self.prefs.endpoint, 'test-model', self.key, '材料')
                text, error = results.get_nowait()
                self.assertFalse(text)
                self.assertTrue(error)
                self.assertNotIn(self.key, error)
            self.assertEqual(connection.call_count, 5)
