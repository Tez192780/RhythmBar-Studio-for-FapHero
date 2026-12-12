"""Static coverage, format contracts and real language switches in Qt."""
import ast
import os
import tempfile
from unittest.mock import patch
from pathlib import Path
from string import Formatter
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QTabWidget, QWidget
from audit import translation_coverage
from rbar import i18n, shortcuts
from rbar.model import EFFECT_KINDS
from rbar.score.i18n import T


def fields(text):
    return sorted((name, fmt, conv) for _, name, fmt, conv in Formatter().parse(text) if name is not None)


class TranslationTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_language('zh')

    def test_coverage(self):
        count, missing = translation_coverage()
        self.assertGreater(count, 0)
        self.assertEqual(missing, {})
        for text in (*shortcuts.LABELS.values(), *EFFECT_KINDS.values()):
            self.assertIn(text, i18n._TABLE)
        tree = ast.parse(Path(i18n.__file__).read_text('utf8'))
        table = next(n.value for n in tree.body if isinstance(n, ast.AnnAssign) and n.target.id == '_TABLE')
        self.assertEqual(len(table.keys), len(i18n._TABLE), 'Duplicate translation keys')

    def test_format_fields(self):
        for key, translations in i18n._TABLE.items():
            self.assertEqual(len(translations), 2)
            for value in translations:
                self.assertTrue(value.strip(), key)
                self.assertEqual(fields(key), fields(value), key)
        for lang in ('en', 'ja'):
            self.assertEqual(T[lang].keys(), T['zh'].keys())
            for key, value in T[lang].items():
                self.assertEqual(fields(value), fields(T['zh'][key]), key)

    def test_editor_switch_preserves_project(self):
        from rbar.demo import make_demo_project
        from rbar.ui.mainwindow import MainWindow
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, RBAR_CONFIG_DIR=folder):
            i18n.set_language('en')
            window = MainWindow(project=make_demo_project())
            try:
                window.panel_effect.create(1000)
                window.doc.mark_clean()
                before = window.doc.project.to_dict()
                for lang in ('ja', 'zh', 'en'):
                    window.set_language(lang)
                    app.processEvents()
                    index = window.tabs.indexOf(window.panel_effect)
                    self.assertEqual(window.tabs.tabText(index), i18n.tr('特效'))
                    self.assertEqual(window.panel_effect.btn_del.text(), i18n.tr('删除特效点'))
                    self.assertIn(i18n.tr('新建特效点'), window.panel_history.lst.item(1).text())
                    self.assertFalse(window.doc.dirty)
                    self.assertEqual(before, window.doc.project.to_dict())
            finally:
                window.shutdown()
                window.deleteLater()

    def test_property_isolation(self):
        i18n.set_language('en')
        root = QWidget()
        widget = QPushButton(i18n.tr('自定义快捷键…'), root)
        action = QAction('文件', root)
        action.setToolTip('检查更新')
        action.setStatusTip('全选音符')
        widget.setToolTip('保存')
        widget.setStatusTip('历史')
        tabs = QTabWidget(root)
        tabs.addTab(QWidget(), '特效')
        tabs.tabBar().setTabData(0, 'user metadata')
        edit = QLineEdit('文件', root)
        edit.setPlaceholderText('添加')
        for lang in ('en', 'ja', 'zh', 'en'):
            i18n.set_language(lang)
            i18n.translate_tree(root)
            for text, key in [(widget.text(), '自定义快捷键…'), (widget.toolTip(), '保存'),
                              (widget.statusTip(), '历史'), (action.text(), '文件'),
                              (action.toolTip(), '检查更新'), (action.statusTip(), '全选音符'),
                              (edit.placeholderText(), '添加'), (tabs.tabText(0), '特效')]:
                self.assertEqual(text, i18n.tr(key))
            self.assertEqual(edit.text(), '文件')
            self.assertEqual(tabs.tabBar().tabData(0), 'user metadata')


if __name__ == '__main__':
    app = QApplication([])
    unittest.main()
