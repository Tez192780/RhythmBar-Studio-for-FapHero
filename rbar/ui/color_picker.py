"""A single editor for solid colors, multistop gradients and timeline-driven RGB."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re

from PySide6.QtCore import QElapsedTimer, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QDialog, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)

from ..i18n import tr
from ..rendering.colors import MAX_STOPS, PREFIX, Paint, hex_color, parse_paint
from ..settings import _config_dir
from ..storage import write_json
from .color_controls import ColorField, StopBar, Swatch


BASICS = ('#ffffff', '#141a20', '#ff506e', '#ffaf35', '#ffe569', '#5aeda3', '#38d4ee', '#598aff', '#bb88ff')
GRADIENTS = (
    ('#31f5ce', '#358cff', '#9948f4'), ('#ff3974', '#ff9647', '#ffeb81'),
    ('#56e6ff', '#e2f6ff', '#fa659e'), ('#eb44ff', '#7249ec', '#1c1466'),
    ('#0d4069', '#13b8a2', '#e5ff8e'), ('#fff7b5', '#d58b3d', '#fff4c1'),
    ('#ffffff', '#9dabbc', '#182337'),
)
PRESETS = tuple(Paint('linear', ((0, a), (500, b), (1000, c))).encode() for a, b, c in GRADIENTS) + (
    Paint('rgb', ((0, '#ff2f65'),), seconds=4).encode(),
    Paint('rgb', ((0, '#00cfff'),), seconds=3, span=0).encode(),
)
RECENT: list[str] = []


def _label(value: str) -> str:
    kind = parse_paint(value).kind
    if kind == 'solid':
        return value.upper()
    return {'linear': tr('线性渐变'), 'radial': tr('径向渐变'), 'rgb': tr('动态 RGB')}[kind]


def _row(*items):
    row = QHBoxLayout()
    row.setSpacing(6)
    for item in items:
        if item is None:
            row.addStretch()
        else:
            row.addWidget(item)
    return row


def _button(title, action):
    button = QPushButton(title)
    button.setAutoDefault(False)
    button.setCursor(Qt.PointingHandCursor)
    button.clicked.connect(action)
    return button


def _number(maximum, suffix='', decimals=0):
    field = QDoubleSpinBox() if decimals else QSpinBox()
    if decimals:
        field.setDecimals(decimals)
        field.setSingleStep(0.1)
    field.setRange(0, maximum)
    field.setSuffix(suffix)
    field.setKeyboardTracking(False)
    field.setMinimumWidth(64)
    return field


def _set(field, value):
    with QSignalBlocker(field):
        field.setValue(value)


def _from_clipboard() -> str | None:
    text = QApplication.clipboard().text().strip()
    if text.startswith(PREFIX) and parse_paint(text).kind != 'solid':
        return parse_paint(text).encode()
    if re.fullmatch(r'#?(?:[a-fA-F0-9]{3}|[a-fA-F0-9]{6}|[a-fA-F0-9]{8})', text):
        return hex_color(QColor('#' + text.lstrip('#')))
    return None


class ColorButton(Swatch):
    colorChanged = Signal(str)

    def __init__(self, color: str = '#ffffff', parent=None):
        super().__init__(color, parent)
        self.setFixedSize(76, 24)
        self.clicked.connect(self._pick)
        self.setColor(color)

    def color(self) -> str:
        return self.value

    def setColor(self, value: str) -> None:
        self.value = str(value)
        self.setToolTip(_label(self.value) + '\n' + tr('右键复制或粘贴配色'))
        self.setAccessibleName(tr('选择颜色') + ' ' + _label(self.value))
        self.update()

    def _commit(self, value: str) -> None:
        if value == self.value:
            return
        self.setColor(value)
        if value in RECENT:
            RECENT.remove(value)
        RECENT.insert(0, value)
        del RECENT[9:]
        self.colorChanged.emit(value)

    def _pick(self):
        dialog = ColorDialog(self.value, self)
        if dialog.exec() == QDialog.Accepted:
            self._commit(dialog.paint.encode())
        dialog.deleteLater()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        copy = menu.addAction(tr('复制配色'))
        paste = menu.addAction(tr('粘贴配色'))
        value = _from_clipboard()
        paste.setEnabled(value is not None)
        action = menu.exec(event.globalPos())
        if action == copy:
            QApplication.clipboard().setText(self.value)
        elif action == paste and value:
            self._commit(value)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Copy):
            QApplication.clipboard().setText(self.value)
        elif event.matches(QKeySequence.Paste):
            value = _from_clipboard()
            if value:
                self._commit(value)
        else:
            super().keyPressEvent(event)


class ColorDialog(QDialog):
    def __init__(self, value: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('选择颜色'))
        self.setObjectName('paintEditor')
        self.setStyleSheet('''
            QDialog#paintEditor { background:#171b22; }
            QLabel { color:#bdcad9; }
            QPushButton { padding:5px 9px; background:#242c37; border:1px solid #394554; }
            QPushButton:hover { background:#303e4e; border-color:#77b4e4; }
            QPushButton:checked { color:#aadaff; background:#233f5b; border-color:#569ee3; }
            QPushButton#confirm { background:#77c2fc; color:#0c2337; font-weight:bold; }
            QPushButton#confirm:hover { background:#9ad4ff; }
            QLineEdit, QSpinBox, QDoubleSpinBox { background:#10151c; padding:4px; border-radius:5px; }
            QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus { border:1px solid #72bafa; }
            QLineEdit[invalid="true"] { border:1px solid #ff7287; }
            QPushButton:disabled { color:#657383; }
        ''')
        self.drafts = {}
        self.original = parse_paint(value)
        self.paint = self.original
        self.index = 0
        self.hue = 0
        self.picking = False
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._animate)
        self.palette_path = Path(_config_dir()) / 'palette.json'
        try:
            saved = json.loads(self.palette_path.read_text('utf8'))
        except (OSError, ValueError):
            saved = []
        if not isinstance(saved, list):
            saved = []
        self.favorites = [parse_paint(s).encode() for s in saved[:9] if isinstance(s, str)]

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(14)
        modes = QHBoxLayout()
        modes.setSpacing(5)
        self.modes = {}
        self.group = QButtonGroup(self)
        for kind, title in [('solid', tr('纯色')), ('linear', tr('线性渐变')),
                            ('radial', tr('径向渐变')), ('rgb', tr('动态 RGB'))]:
            button = _button(title, lambda checked=False, mode=kind: self._switch(mode))
            button.setCheckable(True)
            button.setMinimumHeight(33)
            self.group.addButton(button)
            self.modes[kind] = button
            modes.addWidget(button, 1)
        root.addLayout(modes)
        columns = QHBoxLayout()
        columns.setSpacing(20)
        root.addLayout(columns)
        left, right = QVBoxLayout(), QVBoxLayout()
        left.setSpacing(8)
        right.setSpacing(8)
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self.sv, self.hues, self.opacity = [ColorField(k) for k in ('sv', 'hue', 'alpha')]
        self.sv.setAccessibleName(tr('饱和度与亮度'))
        self.hues.setAccessibleName(tr('色相'))
        self.opacity.setAccessibleName(tr('不透明度'))
        self.sv.edited.connect(self._sv)
        self.hues.edited.connect(self._hue)
        self.opacity.edited.connect(lambda a, _: self._alpha(round(a * 100)))
        left.addWidget(self.sv, 1)
        left.addWidget(self.hues)
        self.opacity.setMinimumWidth(106)
        self.alpha = _number(100, '%')
        self.alpha.valueChanged.connect(self._alpha)
        left.addLayout(_row(QLabel(tr('不透明度')), self.opacity, self.alpha))
        self.hex = QLineEdit()
        self.hex.setMaxLength(16)
        self.hex.setMinimumWidth(82)
        self.hex.setAccessibleName('HEX')
        self.hex.textEdited.connect(self._hex)
        self.hex.editingFinished.connect(self._finish_hex)
        self.dropper = _button(tr('屏幕取色'), self._pick_screen)
        left.addLayout(_row(QLabel('HEX'), self.hex, _button(tr('复制'), self._copy_hex), self.dropper))
        self.rgb = [_number(255) for _ in range(3)]
        self.hsv = [_number(359, '°'), _number(100, '%'), _number(100, '%')]
        for letters, fields, handler in [('RGB', self.rgb, self._rgb), ('HSV', self.hsv, self._hsv)]:
            row = QHBoxLayout()
            row.setSpacing(6)
            for letter, field in zip(letters, fields):
                field.setAccessibleName(letter)
                row.addWidget(QLabel(letter))
                row.addWidget(field, 1)
                field.valueChanged.connect(handler)
            left.addLayout(row)

        self.before = Swatch(value)
        self.after = Swatch(value)
        self.before.clicked.connect(lambda: self._load(self.original))
        self.before.setToolTip(tr('恢复原配色'))
        self.after.clicked.connect(self._toggle_play)
        self.after.setToolTip(tr('点击暂停或继续预览'))
        comparison = QHBoxLayout()
        for title, swatch in [(tr('原配色'), self.before), (tr('当前配色'), self.after)]:
            column = QVBoxLayout()
            column.addWidget(QLabel(title))
            swatch.setMaximumWidth(16777215)
            swatch.setMinimumWidth(100)
            swatch.setFixedHeight(52)
            column.addWidget(swatch)
            comparison.addLayout(column, 1)
        right.addLayout(comparison)
        self.stops = StopBar()
        self.stops.selected.connect(self._select)
        self.stops.inserted.connect(self._insert)
        self.stops.removed.connect(self._remove)
        self.stops.moved.connect(self._move)
        self.stops.setToolTip(tr('点击空白处添加色标，拖动调整位置，右键移除'))
        right.addWidget(self.stops)
        self.stop_tools = QWidget()
        self.position = _number(100, '%', 1)
        self.position.valueChanged.connect(lambda v: self._move(round(v * 10)))
        self.remove_stop = _button(tr('移除'), self._remove)
        self.add_stop = _button(tr('添加色标'), self._add)
        tools = _row(QLabel(tr('位置')), self.position, None, self.add_stop, self.remove_stop)
        tools.setContentsMargins(0, 0, 0, 0)
        self.stop_tools.setLayout(tools)
        right.addWidget(self.stop_tools)
        self.motion = QWidget()
        form = QFormLayout(self.motion)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(7)
        self.angle = _number(360, '°')
        self.span = _number(360, '°')
        self.span.setToolTip(tr('设为 0° 时整块同步变色'))
        self.seconds = _number(120, ' s', 1)
        self.seconds.setSingleStep(0.5)
        self.seconds.setSpecialValueText(tr('静止'))
        self.phase = _number(360, '°')
        self.reverse = QCheckBox(tr('反向'))
        self.seconds.setToolTip(tr('每轮动画的秒数，设为 0 时静止'))
        self.geometry_row = QWidget()
        self.span_label = QLabel(tr('色相跨度'))
        layout = _row(self.angle, None, self.span_label, self.span)
        layout.setContentsMargins(0, 0, 0, 0)
        self.geometry_row.setLayout(layout)
        form.addRow(tr('角度'), self.geometry_row)
        form.addRow(tr('周期'), _row(self.seconds, None, QLabel(tr('相位')), self.phase, self.reverse))
        self.form = form
        for widget in (self.angle, self.span, self.seconds, self.phase):
            widget.valueChanged.connect(self._motion)
        self.reverse.toggled.connect(self._motion)
        right.addWidget(self.motion)
        right.addWidget(QLabel(tr('常用颜色')))
        right.addLayout(self._palette(BASICS, self._apply_solid))
        right.addLayout(self._palette(PRESETS, self._use))
        self.saved_row = QHBoxLayout()
        self.save_color = _button(tr('收藏配色'), self._favorite)
        right.addLayout(_row(QLabel(tr('我的收藏')), None, self.save_color))
        right.addLayout(self.saved_row)
        self._show_favorites()
        if RECENT:
            right.addWidget(QLabel(tr('最近使用')))
            right.addLayout(self._palette(RECENT, self._use))
        right.addStretch()
        self.cancel = _button(tr('取消'), self.reject)
        self.ok = _button(tr('确定'), self.accept)
        self.ok.setObjectName('confirm')
        self.ok.setDefault(True)
        for button in (self.cancel, self.ok):
            button.setFixedSize(92, 32)
        self.hint = QLabel()
        self.hint.setStyleSheet('color:#97acc3;')
        root.addLayout(_row(self.hint, None, self.cancel, self.ok))
        self.paused_at = None
        self.pause_ms = 0
        self._load(self.original)
        self.resize(680, 570 if RECENT else 528)

    def _palette(self, values, apply):
        row = QHBoxLayout()
        row.setSpacing(5)
        for value in values:
            button = Swatch(value)
            button.setToolTip(_label(value))
            button.setAccessibleName(_label(value))
            button.clicked.connect(lambda checked=False, code=value: apply(code))
            row.addWidget(button)
        row.addStretch()
        return row

    def _show_favorites(self):
        while self.saved_row.count():
            item = self.saved_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        if not self.favorites:
            hint = QLabel(tr('收藏后可在其他工程中使用'))
            hint.setStyleSheet('color:#8b9cb0;')
            self.saved_row.addWidget(hint)
        else:
            row = self._palette(self.favorites, self._use)
            self.saved_row.setSpacing(row.spacing())
            while row.count():
                self.saved_row.addItem(row.takeAt(0))

    def _favorite(self):
        value = self.paint.encode()
        saved = list(self.favorites)
        if value in saved:
            saved.remove(value)
        elif len(saved) >= 9:
            QMessageBox.information(self, tr('我的收藏'), tr('收藏已满，请先选中一项并取消收藏。'))
            return
        else:
            saved.append(value)
        try:
            write_json(self.palette_path, saved)
        except OSError as exc:
            QMessageBox.warning(self, tr('我的收藏'), str(exc))
            return
        self.favorites = saved
        self._show_favorites()
        self._preview()

    def _animate(self):
        now = (self.clock.elapsed() if self.paused_at is None else self.paused_at) - self.pause_ms
        for swatch in (self.before, self.after):
            swatch.time_ms = now
            swatch.update()

    def _toggle_play(self):
        if self.paused_at is None:
            self.paused_at = self.clock.elapsed()
        else:
            self.pause_ms += self.clock.elapsed() - self.paused_at
            self.paused_at = None
        self._preview()

    def _preview(self):
        self.after.value = self.paint.encode()
        saved = self.after.value in self.favorites
        self.save_color.setText(tr('取消收藏') if saved else tr('收藏配色'))
        self.stops.stops = self.paint.stops
        self.stops.index = self.index
        self.stops.update()
        moving = self.paint.seconds or self.original.seconds
        if moving and self.paused_at is None:
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()
        self._animate()
        self.phase.setEnabled(bool(self.paint.seconds) or self.paint.kind == 'rgb')
        self.reverse.setEnabled(bool(self.paint.seconds))
        if moving and self.paused_at is not None:
            self.hint.setText(tr('已暂停，点击当前配色继续'))
        elif self.paint.kind in ('linear', 'radial'):
            self.hint.setText(tr('点击色带添加色标，拖动色标调整位置'))
        elif self.paint.kind == 'rgb':
            self.hint.setText(tr('设为 0° 时整块同步变色'))
        else:
            self.hint.clear()

    def _load(self, paint: Paint, index=0):
        self.paint = paint
        self.modes[paint.kind].setChecked(True)
        gradient = paint.kind in ('linear', 'radial')
        self.stops.setVisible(gradient)
        self.stop_tools.setVisible(gradient)
        self.motion.setVisible(paint.kind != 'solid')
        self.form.setRowVisible(self.geometry_row, paint.kind != 'radial')
        self.span.setVisible(paint.kind == 'rgb')
        self.span_label.setVisible(paint.kind == 'rgb')
        _set(self.angle, paint.angle)
        _set(self.span, paint.span)
        _set(self.phase, paint.phase)
        _set(self.seconds, paint.seconds)
        with QSignalBlocker(self.reverse):
            self.reverse.setChecked(paint.reverse)
        self._select(index)

    def _use(self, value):
        self._load(parse_paint(value))

    def _switch(self, kind):
        if kind == self.paint.kind:
            return
        previous = self.paint.kind
        self.drafts[previous] = (self.paint, self.index)
        if previous in ('linear', 'radial') and kind in ('linear', 'radial'):
            self._load(replace(self.paint, kind=kind), self.index)
            return
        if kind in self.drafts:
            self._load(*self.drafts[kind])
            return
        color = self._color()
        if kind == 'rgb' and (color.saturation() < 15 or color.value() < 15):
            color = QColor.fromHsv(self.hue, 230, 255, color.alpha())
        stops = ((0, hex_color(color)),)
        if kind in ('linear', 'radial'):
            other = QColor.fromHsv((self.hue + 90) % 360, 200, 255, color.alpha())
            stops += ((1000, hex_color(other)),)
        self._load(Paint(kind, stops, seconds=1.5, span=10) if kind == 'rgb' else Paint(kind, stops))

    def _motion(self):
        self.paint = replace(self.paint, angle=self.angle.value(), seconds=self.seconds.value(),
                             span=self.span.value(), phase=self.phase.value(), reverse=self.reverse.isChecked())
        self._preview()

    def _color(self):
        return QColor(self.paint.stops[self.index][1])

    def _select(self, index):
        self.index = index
        stops = self.paint.stops
        movable = 0 < index < len(stops) - 1
        self.remove_stop.setEnabled(movable)
        self.position.setEnabled(movable)
        self.add_stop.setEnabled(len(stops) < MAX_STOPS)
        _set(self.position, stops[index][0] / 10)
        self._sync(self._color())

    def _add(self):
        positions = [p for p, _ in self.paint.stops]
        left, right = max(zip(positions, positions[1:]), key=lambda pair: pair[1] - pair[0])
        self._insert((left + right) // 2)

    def _insert(self, pos):
        stops = list(self.paint.stops)
        if not 2 <= len(stops) < MAX_STOPS or not 0 < pos < 1000 or any(p == pos for p, _ in stops):
            return
        sample = replace(self.paint, seconds=0).sample(pos / 1000, 0)
        index = next(i for i, (p, _) in enumerate(stops) if p > pos)
        stops.insert(index, (pos, hex_color(sample)))
        self.paint = replace(self.paint, stops=tuple(stops))
        self._select(index)

    def _move(self, pos):
        if not self.position.isEnabled():
            return
        stops = list(self.paint.stops)
        low, high = stops[self.index - 1][0] + 1, stops[self.index + 1][0] - 1
        pos = max(low, min(high, pos))
        stops[self.index] = (pos, stops[self.index][1])
        self.paint = replace(self.paint, stops=tuple(stops))
        _set(self.position, pos / 10)
        self._preview()

    def _remove(self):
        if not self.remove_stop.isEnabled():
            return
        stops = list(self.paint.stops)
        stops.pop(self.index)
        self.paint = replace(self.paint, stops=tuple(stops))
        self._select(self.index - 1)

    def _sync(self, color, *, keep_hex=False):
        if color.hue() >= 0:
            self.hue = color.hue()
        self.sat = color.saturationF()
        self.val = color.valueF()
        for field in (self.sv, self.hues, self.opacity):
            field.hue, field.sat, field.val, field.alpha = self.hue, self.sat, self.val, color.alphaF()
            field.update()
        for field, channel in zip(self.rgb, color.getRgb()):
            _set(field, channel)
        for field, channel in zip(self.hsv, (self.hue, round(self.sat * 100), round(self.val * 100))):
            _set(field, channel)
        _set(self.alpha, round(color.alphaF() * 100))
        if not keep_hex:
            self.hex.setText(color.name().upper())
        self._invalid(False)
        self._preview()

    def _change(self, color, *, keep_hex=False):
        stops = list(self.paint.stops)
        stops[self.index] = (stops[self.index][0], hex_color(color))
        self.paint = replace(self.paint, stops=tuple(stops))
        self._sync(color, keep_hex=keep_hex)

    def _sv(self, sat, val):
        self._change(QColor.fromHsvF(self.hue / 360, sat, val, self._color().alphaF()))

    def _hue(self, fraction, _):
        self.hue = round(fraction * 359)
        self._sv(self.sat, self.val)

    def _alpha(self, percent):
        color = self._color()
        color.setAlphaF(percent / 100)
        self._change(color)

    def _rgb(self):
        r, g, b = (field.value() for field in self.rgb)
        self._change(QColor(r, g, b, self._color().alpha()))

    def _hsv(self):
        self.hue, sat, val = (field.value() for field in self.hsv)
        self._sv(sat / 100, val / 100)

    def _apply_solid(self, value):
        color = QColor(value)
        color.setAlpha(self._color().alpha())
        self._change(color)

    def _invalid(self, invalid):
        self.ok.setEnabled(not invalid)
        if self.hex.property('invalid') != invalid:
            self.hex.setProperty('invalid', invalid)
            self.hex.style().polish(self.hex)

    def _hex(self, text):
        if not re.fullmatch(r'#?(?:[a-fA-F0-9]{3}|[a-fA-F0-9]{6})', text):
            self._invalid(True)
            self.hint.setText(tr('请输入 3 位或 6 位十六进制颜色'))
            return
        color = QColor('#' + text.lstrip('#'))
        color.setAlpha(self._color().alpha())
        self._change(color, keep_hex=True)

    def _finish_hex(self):
        if self.ok.isEnabled():
            self.hex.setText(self._color().name().upper())

    def _copy_hex(self):
        QApplication.clipboard().setText(self._color().name().upper())
        self.hint.setText(tr('已复制到剪贴板。'))

    def _pick_screen(self):
        self.picking = True
        self.hint.setText(tr('单击取色，Esc 取消'))
        self.grabMouse(Qt.CrossCursor)
        self.grabKeyboard()

    def _end_pick(self):
        self.picking = False
        self.releaseMouse()
        self.releaseKeyboard()
        self._preview()

    def mousePressEvent(self, event):
        if not self.picking:
            return super().mousePressEvent(event)
        self._end_pick()
        if event.button() != Qt.LeftButton:
            return
        point = event.globalPosition().toPoint()
        screen = QApplication.screenAt(point)
        if screen:
            local = point - screen.geometry().topLeft()
            pixel = screen.grabWindow(0, local.x(), local.y(), 1, 1).toImage()
            if not pixel.isNull():
                self._apply_solid(pixel.pixelColor(0, 0).name())
                return
        self.hint.setText(tr('无法读取屏幕颜色'))

    def keyPressEvent(self, event):
        if self.picking:
            if event.key() == Qt.Key_Escape:
                self._end_pick()
            return
        super().keyPressEvent(event)

    def done(self, result):
        if self.picking:
            self._end_pick()
        self.timer.stop()
        super().done(result)
