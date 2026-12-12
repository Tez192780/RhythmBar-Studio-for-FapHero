"""把评分卡画成 PNG（Qt 绘制，跟随主程序风格）。"""

from __future__ import annotations

from PySide6.QtCore import QIODevice, QPointF, QRectF, QSaveFile, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QLinearGradient,
                           QPainter, QPen)

from . import card, i18n, model

BG = "#171a1f"
CARD = "#1e2228"
FG = "#e8eaed"
SUB = "#9aa0a6"
ACCENT = "#3fa7d6"
RULE = "#2c333b"

W = 800
PAD = 36


def _font(size: int, bold: bool = False) -> QFont:
    f = QFont("Consolas")
    if not f.exactMatch():
        f = QFont("Cascadia Mono")
    if not f.exactMatch():
        f = QFont("DejaVu Sans Mono")
    f.setStyleHint(QFont.Monospace)
    f.setPixelSize(size)
    f.setBold(bold)
    return f


def _wrap(text: str, fm: QFontMetricsF, width: float) -> list[str]:
    """按宽度折行（CJK 逐字、拉丁尽量按空格断）。"""
    out, line = [], ""
    for ch in text:
        probe = line + ch
        if fm.horizontalAdvance(probe) <= width or not line:
            line = probe
            continue
        cut = line.rfind(" ")
        if cut > len(line) * 0.5:
            out.append(line[:cut])
            line = line[cut + 1:] + ch
        else:
            out.append(line)
            line = ch
    if line:
        out.append(line)
    return out


def render_card_png(path: str, m, name: str = "", lang: str = "zh") -> str:
    """写出 PNG，返回路径。"""
    title = name or i18n.t(lang, "title")
    lvl = i18n.t(lang, "rank_fmt").format(
        no=model.level_no(m["S"]),
        name=i18n.t(lang, "level_%d" % model.level_index(m["S"])))
    head = (f"{i18n.t(lang,'c_duration')} {m['T']:.0f} s    "
            f"{i18n.t(lang,'c_avg')} {m['mean_rate']:.2f} Hz    "
            f"{i18n.t(lang,'c_peak')} {m.get('max_eff', m['max_rate']):.2f} Hz")

    rows = [
        (i18n.t(lang, "c_speak"), f"{m['S_peak']:.1f}"),
        (i18n.t(lang, "c_r60"), f"{m['R60']:.2f} Hz"),
        (i18n.t(lang, "c_thi"), f"{m['T_hi']:.0f} s"),
        (i18n.t(lang, "c_nch"),
         f"{m['n_chal']}" + (f"   W={m['W']}" if m.get("W") else "")),
        (i18n.t(lang, "c_rest"), f"{m['rest']:.1f} s"),
        (i18n.t(lang, "c_tier"), f"{m['brake_tier']}"),
    ]
    req = i18n.t(lang, "c_req", phi=card.required_phi(m["S"]))
    desc = card.describe_requirement(m["S"], lang)
    disc = i18n.t(lang, "disc_short")
    calib = i18n.t(lang, "calib_note")

    f_title = _font(26, True)
    f_sub = _font(13)
    f_head = _font(14)
    f_label = _font(15)
    f_val = _font(15, True)
    f_s = _font(42, True)
    f_slevel = _font(17, True)
    f_note = _font(12)
    fm_t, fm_sub, fm_head = QFontMetricsF(f_title), QFontMetricsF(f_sub), QFontMetricsF(f_head)
    fm_lab, fm_val = QFontMetricsF(f_label), QFontMetricsF(f_val)
    fm_s, fm_sl = QFontMetricsF(f_s), QFontMetricsF(f_slevel)
    fm_note = QFontMetricsF(f_note)

    inner_w = W - PAD * 2
    calib_lines = _wrap(calib, fm_note, inner_w)
    row_h = 32
    top = 30
    s_block = max(fm_s.height(), fm_sl.height()) + 10
    y = top + 6
    y += fm_t.height() + 8
    y += fm_sub.height() + 16
    y += 1 + 16
    y += fm_head.height() + 16
    y += s_block + 14
    y += len(rows) * row_h
    y += 8 + 1 + 20
    y += row_h * 2
    y += 14 + fm_note.height() * (len(calib_lines) + 1) + 10
    height = int(y + PAD - 10)

    img = QImage(W, height, QImage.Format_ARGB32)
    img.fill(QColor(BG))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)

    p.setPen(QPen(QColor(RULE), 1))
    p.setBrush(QColor(CARD))
    p.drawRoundedRect(QRectF(14, 14, W - 28, height - 28), 16, 16)
    grad = QLinearGradient(0, 14, 0, 100)
    grad.setColorAt(0.0, QColor(63, 167, 214, 52))
    grad.setColorAt(1.0, QColor(63, 167, 214, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(14, 14, W - 28, 86), 16, 16)

    y = top + 6
    p.setFont(f_title)
    p.setPen(QColor(FG))
    p.drawText(QPointF(PAD, y + fm_t.ascent()), title)
    y += fm_t.height() + 8

    p.setFont(f_sub)
    p.setPen(QColor(SUB))
    p.drawText(QPointF(PAD, y + fm_sub.ascent()), i18n.t(lang, "subtitle"))
    y += fm_sub.height() + 16

    p.setPen(QPen(QColor(RULE), 1))
    p.drawLine(QPointF(PAD, y), QPointF(W - PAD, y))
    y += 16

    p.setFont(f_head)
    p.setPen(QColor(SUB))
    p.drawText(QPointF(PAD, y + fm_head.ascent()), head)
    y += fm_head.height() + 16

    baseline = y + fm_s.ascent()
    p.setFont(f_label)
    p.setPen(QColor(SUB))
    s_label = i18n.t(lang, "c_s")
    p.drawText(QPointF(PAD, baseline - 4), s_label)
    x_s = PAD + fm_lab.horizontalAdvance(s_label) + 22
    p.setFont(f_s)
    p.setPen(QColor(ACCENT))
    s_txt = f"{m['S']:.1f}"
    p.drawText(QPointF(x_s, baseline), s_txt)
    p.setFont(f_slevel)
    p.setPen(QColor(FG))
    p.drawText(QPointF(x_s + fm_s.horizontalAdvance(s_txt) + 18, baseline - 6), lvl)
    y += s_block + 14

    for label, value in rows:
        p.setFont(f_label)
        p.setPen(QColor(SUB))
        p.drawText(QPointF(PAD, y + fm_lab.ascent()), label)
        p.setFont(f_val)
        p.setPen(QColor(FG))
        p.drawText(QPointF(W - PAD - fm_val.horizontalAdvance(value), y + fm_val.ascent()),
                   value)
        y += row_h

    y += 8
    p.setPen(QPen(QColor(RULE), 1))
    p.drawLine(QPointF(PAD, y), QPointF(W - PAD, y))
    y += 20
    p.setFont(f_label)
    p.setPen(QColor(SUB))
    p.drawText(QPointF(PAD, y + fm_lab.ascent()), req)
    y += row_h
    p.setPen(QColor(FG))
    p.drawText(QPointF(PAD, y + fm_lab.ascent()), desc)

    # 免责与标定说明（小字，灰）
    y += row_h + 10
    p.setFont(f_note)
    p.setPen(QColor(SUB))
    p.drawText(QPointF(PAD, y + fm_note.ascent()), disc)
    y += fm_note.height() + 4
    for ln in calib_lines:
        p.drawText(QPointF(PAD, y + fm_note.ascent()), ln)
        y += fm_note.height()
    p.end()

    target = QSaveFile(path)
    if not target.open(QIODevice.WriteOnly) or not img.save(target, "PNG") or not target.commit():
        raise OSError(f"{path}: {target.errorString()}")
    return path
