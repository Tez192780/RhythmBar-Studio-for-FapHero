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
            with patch.object(updater, '_get', return_value=(b'', {}, True)) as get, \
                    patch.object(updater, 'fetch_release_detail', side_effect=TimeoutError):
                result = updater.fetch_latest(current='1.3.0', etag=stored.update_etag, cached_tag=stored.update_tag)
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

    def test_platform_and_architecture(self):
        files = [{'name': f'RhythmBar-Studio-v1.3-{s}'} for s in (
            'win64.zip', 'macOS-universal.zip', 'macOS-x86_64.zip', 'macOS-arm64.zip', 'macOS-arm64.zip.sha256')]
        for system, cpu, expected in [('Darwin', 'arm64', 3), ('Darwin', 'x86_64', 2), ('Windows', 'AMD64', 0)]:
            with patch('platform.system', return_value=system), patch('platform.machine', return_value=cpu):
                self.assertIs(updater.pick_asset(files), files[expected])
        with patch('platform.system', return_value='Darwin'), patch('platform.machine', return_value='arm64'):
            self.assertIsNone(updater.pick_asset([files[0], files[2], files[4]]))
            self.assertIs(updater.pick_asset(files[:3]), files[1])


if __name__ == '__main__':
    unittest.main()
