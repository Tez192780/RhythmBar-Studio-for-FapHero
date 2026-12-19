"""Offline release checks: no requests to GitHub during tests."""
from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rbar import updater
from rbar.settings import AppSettings


class UpdateTest(unittest.TestCase):
    def test_cache_round_trip(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, RBAR_CONFIG_DIR=folder):
            settings = AppSettings()
            settings.update_tag = 'v1.4.1'
            settings.update_etag = 'abc'
            self.assertTrue(settings.save())
            stored = AppSettings()
            with patch.object(updater, '_get', return_value=(b'', {}, True)) as get:
                result = updater.fetch_latest(etag=stored.update_etag, cached_tag=stored.update_tag)
                get.assert_called_once()
                self.assertEqual(get.call_args.args[-1], 'abc')
                self.assertTrue(updater.is_newer(result['tag'], '1.3.0'))
                self.assertFalse(updater.is_newer(result['tag'], '1.4.1'))
                self.assertEqual(result['url'], updater.PAGE + '/tag/v1.4.1')
                self.assertNotIn('download_url', result)

    def test_legacy_etag_and_api_fallback(self):
        with patch.object(updater, 'fetch_via_atom', return_value={'none': True}) as atom:
            self.assertTrue(updater.fetch_latest(etag='old')['none'])
            self.assertEqual(atom.call_args.args[1], '')
        with patch.object(updater, 'fetch_via_atom', return_value={'prerelease': True}), \
                patch.object(updater, 'fetch_via_api_latest', return_value={'tag': 'v2.0'}):
            self.assertEqual(updater.fetch_latest()['tag'], 'v2.0')

    def test_release_page_for_all_assets(self):
        from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
        from rbar.ui.mainwindow import MainWindow

        app = QApplication.instance() or QApplication([])
        window = QWidget()
        window.silent = False
        release = {'tag': 'v2.0', 'assets': [{'name': 'win64.zip', 'url': 'direct-download'}]}
        with patch.object(QMessageBox, 'exec', lambda box: box.defaultButton().click()), \
                patch('webbrowser.open') as browse:
            MainWindow._show_update_dialog(window, release)
            browse.assert_called_once_with(updater.PAGE)
        app.processEvents()


if __name__ == '__main__':
    unittest.main()
