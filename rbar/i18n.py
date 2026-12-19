"""界面多语言：中文 / 日本語 / English。

设计：**用中文原文当 key**，不用给几百个字符串起英文键名。
静态界面文案（菜单、按钮、标签、下拉项）统一靠 `translate_tree()` 遍历控件树替换，
每个控件第一次翻译时会把原文记在 各自的 Qt 属性 `_zh_*` 上，之后切换语言都从原文重译。
动态拼接的文案（状态栏、弹窗）在调用处用 `tr()` 包一层。
"""

from __future__ import annotations

import logging
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QTabWidget,
    QTableWidget,
    QWidget,
)

LANGS = (("zh", "中文"), ("ja", "日本語"), ("en", "English"))
_LANG = "zh"

# 中文原文 -> (日本語, English)
_TABLE: dict[str, tuple[str, str]] = {
    # ---------------------------------------------------------------- 菜单
    "文件": ("ファイル", "File"),
    "编辑": ("編集", "Edit"),
    "视图": ("表示", "View"),
    "播放": ("再生", "Playback"),
    "工具": ("ツール", "Tools"),
    "帮助": ("ヘルプ", "Help"),
    "语言": ("言語", "Language"),
    "新建工程": ("新規プロジェクト", "New Project"),
    "打开工程…": ("プロジェクトを開く…", "Open Project…"),
    "打开音频…": ("音声を開く…", "Open Audio…"),
    "导入参考视频…（对照画面卡点）": ("動画を読み込む…（映像に合わせる）", "Import Video…"),
    "保存": ("保存", "Save"),
    "另存为…": ("名前を付けて保存…", "Save As…"),
    "导出透明视频…": ("透過動画を書き出す…", "Export Transparent Video…"),
    "导出当前帧 PNG…": ("現在のフレームを PNG 保存…", "Export Current Frame as PNG…"),
    "退出": ("終了", "Quit"),
    "最近打开": ("最近使ったファイル", "Recent Files"),
    "撤销": ("元に戻す", "Undo"),
    "重做": ("やり直す", "Redo"),
    "选择 / 拖拽模式（V）": ("選択 / ドラッグ（V）", "Select / Drag (V)"),
    "放置音符模式（B，按住可连续刷）": ("ノーツ配置（B・押しっぱなしで連続）",
                              "Place Notes (B, drag to paint)"),
    "框选区间模式（R，Shift+拖动同效）": ("範囲選択（R・Shift+ドラッグも同じ）",
                              "Select Range (R, or Shift+drag)"),
    "全选": ("すべて選択", "Select All"),
    "复制 (Ctrl+C)": ("コピー (Ctrl+C)", "Copy (Ctrl+C)"),
    "粘贴到当前时间 (Ctrl+V)": ("再生位置に貼り付け (Ctrl+V)", "Paste at current time (Ctrl+V)"),
    "向后复制一份 (Ctrl+D)": ("後ろに複製 (Ctrl+D)", "Duplicate Forward (Ctrl+D)"),
    "量化到网格 (Ctrl+Q)": ("グリッドに量子化 (Ctrl+Q)", "Quantize (Ctrl+Q)"),
    "镜像选中区间 (Ctrl+M)": ("選択範囲を反転 (Ctrl+M)", "Mirror Selection (Ctrl+M)"),
    "删除选中 (Del)": ("選択を削除 (Del)", "Delete Selected (Del)"),
    "删除 (Del)": ("削除 (Del)", "Delete (Del)"),
    "缩放适应 (Ctrl+0)": ("全体を表示 (Ctrl+0)", "Zoom to Fit (Ctrl+0)"),
    "放大 (Ctrl+=)": ("拡大 (Ctrl+=)", "Zoom In (Ctrl+=)"),
    "缩小 (Ctrl+-)": ("縮小 (Ctrl+-)", "Zoom Out (Ctrl+-)"),
    "显示波形": ("波形を表示", "Show Waveform"),
    "时间轴显示频谱图": ("タイムラインにスペクトログラム", "Show Spectrogram"),
    "实时频谱条": ("リアルタイムスペクトル", "Live Spectrum"),
    "预览安全框": ("プレビューのガイド枠", "Preview Guide Frame"),
    "显示参考视频画面": ("参照映像を表示", "Show Reference Video"),
    "时间轴显示视频胶片条": ("タイムラインにフィルムストリップ", "Show Filmstrip"),
    "播放 / 暂停（空格）": ("再生 / 一時停止（スペース）", "Play / Pause (Space)"),
    "回到开头 (Home)": ("先頭へ (Home)", "Go to Start (Home)"),
    "设置循环 A / B（L）": ("A/B リピート設定（L）", "Set Loop A/B (L)"),
    "清除循环": ("リピート解除", "Clear Loop"),
    "节拍器（M）": ("メトロノーム（M）", "Metronome (M)"),
    "区间批量填充音符…": ("範囲にノーツを一括配置…", "Fill Range with Notes…"),
    "Tap 测速…": ("タップで BPM 測定…", "Tap Tempo…"),
    "自动检测 BPM…": ("BPM を自動検出…", "Detect BPM…"),
    "在当前时间插入 BPM 段…": ("再生位置に BPM 区間を挿入…", "Insert BPM Segment…"),
    "快捷键与用法": ("ショートカットと使い方", "Shortcuts & Usage"),
    "关于": ("このアプリについて", "About"),
    # ------------------------------------------------------------ 工具栏/走带
    "打开音频": ("音声を開く", "Open Audio"),
    "导入参考视频": ("動画を読み込む", "Import Video"),
    "打开工程": ("プロジェクトを開く", "Open Project"),
    "播放/暂停": ("再生/一時停止", "Play/Pause"),
    "循环": ("リピート", "Loop"),
    "打点(F)": ("打点(F)", "Tap (F)"),
    "自动BPM": ("自動BPM", "Auto BPM"),
    "导出透明视频": ("透過動画を書き出す", "Export Video"),
    "▶  播放": ("▶  再生", "▶  Play"),
    "⏸  暂停": ("⏸  一時停止", "⏸  Pause"),
    "节拍器": ("メトロノーム", "Metronome"),
    "速度": ("速度", "Speed"),
    "跟随": ("追従", "Follow"),
    # ---------------------------------------------------------------- 面板
    "音符类型": ("ノーツの種類", "Note Types"),
    "工程设置": ("プロジェクト設定", "Project Settings"),
    "当前类型外观": ("選択中のノーツ外観", "Current Type Appearance"),
    "名称": ("名前", "Name"),
    "形状": ("形状", "Shape"),
    "颜色": ("色", "Color"),
    "描边色": ("輪郭色", "Outline"),
    "大小": ("サイズ", "Size"),
    "描边宽": ("輪郭の太さ", "Outline Width"),
    "外发光": ("グロー", "Glow"),
    "复制": ("複製", "Copy"),
    # ------------------------------------------------- 节奏条参数（判定点后流速 / 水印 / 计数）
    "判定点后流速": ("判定点以降の速度", "Speed after judge"),
    "水印文字": ("ウォーターマーク文字", "Watermark text"),
    "水印字号/颜色": ("ウォーターマーク サイズ/色", "Watermark size/color"),
    "水印透明度": ("ウォーターマークの不透明度", "Watermark opacity"),
    "留空则不显示": ("空欄なら非表示", "Leave empty to hide"),
    "Beat 计数": ("Beat カウント", "Beat counter"),
    "计数方式/字号": ("カウント方式/サイズ", "Count mode/size"),
    "已命中音符数": ("ヒット済みノーツ数", "Notes hit"),
    "按 BPM 的拍号": ("BPM 基準の拍番号", "Beat number by BPM"),
    "显示": ("表示", "Show"),
    "左下": ("左下", "Bottom left"),
    # ------------------------------------------------- 哑铃判定点
    "判定点样式": ("判定点のスタイル", "Judge style"),
    "{first}、{second}": ("{first}、{second}", "{first} and {second}"),
    "该样式参考 {authors}": ("参考スタイル：{authors}", "Inspired by {authors}"),
    "菱形式": ("ひし形", "Diamond"),
    "哑铃式": ("ダンベル式", "Dumbbell"),
    "哑铃参数": ("ダンベル設定", "Dumbbell settings"),
    "A 浅下沉位置": ("A 浅い沈み込み位置", "A shallow dip position"),
    "B 深下沉位置": ("B 深い沈み込み位置", "B deep dip position"),
    "长条宽度/高度": ("バーの幅/高さ", "Bar width/height"),
    "A 圆点膨胀": ("A ドットの膨張率", "A dot pop scale"),
    "B 整体放大": ("B 全体の拡大率", "B overall scale"),
    "B 抖动幅度": ("B 振動の強さ", "B shake amount"),
    "上升占比": ("上昇の割合", "Rise fraction"),
    "哑铃长度": ("ダンベルの長さ", "Dumbbell length"),
    "哑铃整体大小": ("ダンベル全体のサイズ", "Dumbbell overall size"),
    "A 浅下沉": ("A 浅い沈み込み", "A shallow dip"),
    "B 深下沉": ("B 深い沈み込み", "B deep dip"),
    "胶囊宽度/高度": ("カプセルの幅/高さ", "Capsule width/height"),
    "胶囊膨胀": ("カプセルの膨張", "Capsule pop"),
    "空闲静止阈值": ("無音時の停止しきい値", "Idle stop threshold"),
    "计数颜色/透明度": ("カウントの色/不透明度", "Counter color/opacity"),
    "条带尺寸": ("バーのサイズ", "Bar size"),
    "内容缩放": ("内容の拡大率", "Content scale"),
    "哑铃颜色": ("ダンベルの色", "Dumbbell color"),
    "圆点常态大小": ("ドットの通常サイズ", "Dot size"),
    "C 微下沉": ("C わずかな沈み込み", "C slight dip"),
    "判定区分段": ("判定点の区間", "Judge segments"),
    "在此时刻切分": ("この時刻で分割", "Split at this time"),
    "删除选中段": ("選択区間を削除", "Delete segment"),
    "当前外观 → 选中段": ("現在の外観 → 選択区間", "Current look → segment"),
    "选中段 → 面板": ("選択区間 → パネル", "Segment → panel"),
    "段落间淡入淡出": ("区間のフェード", "Fade between segments"),
    "淡入淡出作用：仅判定区": ("フェード対象：判定点のみ", "Fade: judge only"),
    "淡入淡出作用：判定区 + 横向轴线": ("フェード対象：判定点＋横軸", "Fade: judge + axis"),
    "淡入淡出作用：判定区 + 轴线 + 音符": ("フェード対象：判定点＋軸＋ノーツ", "Fade: judge + axis + notes"),
    "导出分段配置…": ("区間設定を書き出す…", "Export segments…"),
    "导出分段配置": ("区間設定を書き出す", "Export segments"),
    "打开日志文件": ("ログを開く", "Open log file"),
    "谱面已修改，分数可能已过期（重新点「评分」）": ("譜面が変更されました。スコアが古い可能性があります（再採点してください）", "Chart changed - the score may be stale (press Score again)"),
    "排查崩溃/启动失败时用；日志在系统临时目录": ("クラッシュ/起動失敗の調査用。ログは一時フォルダにあります", "For crash or startup problems; the log lives in the temp folder"),
    "还没有日志文件（说明这次没有崩溃）。\n路径：{p}": ("ログファイルがありません（クラッシュしていません）。\nパス：{p}", "No log file yet (nothing crashed).\nPath: {p}"),
    "日志已打开所在文件夹：\n{p}": ("ログのフォルダを開きました：\n{p}", "Opened the folder containing:\n{p}"),
    "读取分段配置": ("区間設定を読み込む", "Import segments"),
    "读取分段配置…": ("区間設定を読み込む…", "Import segments…"),
    "先选一段": ("先に区間を選択", "Select a segment first"),
    "请先在列表里选中要写入的段落。": ("リストで書き込み先の区間を選んでください。", "Pick a segment in the list first."),
    "已导出": ("書き出しました", "Exported"),
    "读取失败": ("読み込み失敗", "Import failed"),
    "已读取": ("読み込みました", "Imported"),
    "读入 {n} 个判定区分段": ("判定点区間を {n} 個読み込みました", "Imported {n} judge segments"),
    "文字与统计": ("文字と統計", "Text & stats"),
    "难度评分": ("難易度スコア", "Difficulty score"),
    "数据来源": ("データ元", "Data source"),
    "当前工程（无需保存）": ("現在のプロジェクト（保存不要）", "Current project (no saving)"),
    "导入文件（.rbarproj / .csv）": ("ファイルを読み込む（.rbarproj / .csv）", "Import files (.rbarproj / .csv)"),
    "导入文件…": ("ファイルを読み込む…", "Import files…"),
    "导入文件": ("ファイルを読み込む", "Import files"),
    "清空": ("クリア", "Clear"),
    "BPM 覆盖": ("BPM の上書き", "BPM override"),
    "总 Beat 覆盖": ("総 Beat 数の上書き", "Total beats override"),
    "自动": ("自動", "Auto"),
    "只对带 per8 列的 CSV 有意义；0 = 用文件里的值": ("per8 列のある CSV でのみ有効。0 = ファイルの値", "Only for CSVs with a per8 column; 0 = use file value"),
    "总 Beat 数，用于消除计时误差；0 = 用文件里的值": ("総 Beat 数（計時の誤差を補正）。0 = ファイルの値", "Total beats used to remove timing error; 0 = use file value"),
    "评分": ("採点", "Score"),
    "批量对比表": ("比較表", "Comparison table"),
    "评分结果": ("採点結果", "Result"),
    "保存 .txt": ("テキストで保存", "Save .txt"),
    "导出 JSON": ("JSON を書き出す", "Export JSON"),
    "导出 PNG": ("PNG を書き出す", "Export PNG"),
    "正在计算…": ("計算中…", "Scoring…"),
    "当前工程还没有音符。": ("現在のプロジェクトにノートがありません。", "The current project has no notes."),
    "点「评分」给当前工程打分，或「导入文件…」评估其他作品。": ("「採点」で現在のプロジェクトを評価、「ファイルを読み込む…」で他の作品を評価します。", "Press Score for the current project, or Import files for other works."),
    "已复制到剪贴板。": ("クリップボードにコピーしました。", "Copied to clipboard."),
    "已保存到 {p}": ("{p} に保存しました", "Saved to {p}"),
    "请先选择文件。": ("先にファイルを選択してください。", "Please choose files first."),
    "请先评分。": ("先に採点してください。", "Score first."),
    "解析失败": ("解析に失敗しました", "Failed to parse"),
    "尚未选择文件": ("ファイル未選択", "No files selected"),
    "已选 {n} 个文件：{names}": ("{n} 件選択中：{names}", "{n} file(s) selected: {names}"),
    "{name}（{n} 个音符）": ("{name}（ノート {n} 個）", "{name} ({n} notes)"),
    "{ok} 项成功，{bad} 项失败": ("{ok} 件成功、{bad} 件失敗", "{ok} succeeded, {bad} failed"),
    "{n} 项 · 模型 {v}": ("{n} 件 · モデル {v}", "{n} item(s) · model {v}"),
    "评分模型 {v} · 移植自 BeatBar Difficulty Scorer（MIT）": ("採点モデル {v} · BeatBar Difficulty Scorer（MIT）より移植", "Scoring model {v} · ported from BeatBar Difficulty Scorer (MIT)"),
    "内容": ("内容", "Content"),
    "字号/颜色": ("サイズ/色", "Size/color"),
    "透明度": ("不透明度", "Opacity"),
    "前面加 Phase 段落号": ("先頭に Phase 番号を付ける", "Prefix with phase number"),
    "计数方式": ("カウント方式", "Count mode"),
    "分段时显示": ("区間ありの場合の表示", "Display when segmented"),
    "仅显示总 Beats 数": ("総 Beats 数のみ", "Total beats only"),
    "仅显示当前段落的 Beats 数": ("現在の区間の Beats 数のみ", "Current segment beats only"),
    "当前段 // 总": ("区間 // 総", "Segment // total"),
    "位置 X / Y": ("位置 X / Y", "Position X / Y"),
    "Beats 统计分段": ("Beats 統計の区間", "Beat-count segments"),
    "取播放头": ("再生位置を取得", "Take playhead"),
    "可视化进度条": ("進捗バー", "Progress bar"),
    "显示进度条": ("進捗バーを表示", "Show progress bar"),
    "整体透明度": ("全体の不透明度", "Overall opacity"),
    "填充颜色": ("塗り色", "Fill color"),
    "边框宽度": ("枠の太さ", "Border width"),
    "边框颜色/透明度": ("枠の色/不透明度", "Border color/opacity"),
    "进度依据": ("進捗の基準", "Progress basis"),
    "时间 / 总时间": ("時間 / 総時間", "Time / total time"),
    "Beats 数 / 总 Beats 数": ("Beats 数 / 総 Beats 数", "Beats / total beats"),
    "当前段落经过时间 / 段落总时间": ("区間の経過時間 / 区間の総時間", "Segment time / segment length"),
    "当前段落 Beats / 段落总 Beats": ("区間の Beats / 区間の総 Beats", "Segment beats / segment total"),
    "光晕半径": ("グロー半径", "Glow radius"),
    "标记透明度": ("マークの不透明度", "Marker opacity"),
    "标记描边宽度": ("マークの縁取り太さ", "Marker outline width"),
    "标记描边透明度": ("マーク縁取りの不透明度", "Marker outline opacity"),
    "显示小菱形": ("小さい菱形を表示", "Show small diamond"),
    "小菱形大小": ("小さい菱形の大きさ", "Small diamond size"),
    "小菱形透明度": ("小さい菱形の不透明度", "Small diamond opacity"),
    "描边宽度": ("縁取り太さ", "Outline width"),
    "大菱形移到中轴线下方": ("大きい菱形を中軸線の下へ", "Move big diamond below the axis"),
    "大菱形置于中轴线图层之下": ("大きい菱形を中軸線の下のレイヤーへ", "Big diamond under the axis layer"),
    "空闲：升回最高点": ("アイドル：最高点へ戻る", "Idle: rise back to top"),
    "空闲：落向下一拍": ("アイドル：次の拍へ落下", "Idle: fall to next beat"),
    "显示全部选项": ("すべての項目を表示", "Show all options"),
    "抖动频率": ("振動の周波数", "Shake frequency"),
    "抖动时长": ("振動の長さ", "Shake duration"),
    "描边颜色": ("輪郭色", "Outline color"),
    "描边跟随音符色": ("音符の色に追従", "Follow note color"),
    "描边宽度/透明度": ("輪郭の太さ/不透明度", "Outline width/opacity"),
    "横向中轴线": ("横軸ライン", "Horizontal axis"),
    "显示轴线": ("軸を表示", "Show axis"),
    "线条颜色": ("線の色", "Line color"),
    "线宽/透明度": ("線の太さ/不透明度", "Line width/opacity"),
    "分模式设置胶囊膨胀": ("モード別にカプセル膨張を設定", "Per-mode capsule pop"),
    "A/B/C 胶囊膨胀": ("A/B/C カプセル膨張", "A/B/C capsule pop"),
    "运动缓动": ("動きのイージング", "Motion easing"),
    "缓动强度": ("イージングの強さ", "Easing strength"),
    "匀速": ("等速", "Constant speed"),
    "仅最高点缓入缓出": ("最高点のみイージング", "Ease at top only"),
    "最高点+最低点都缓动": ("最高点＋最低点をイージング", "Ease at both ends"),
    "命中反馈": ("ヒット時の演出", "Hit feedback"),
    "自动（按大小建议）": ("自動（サイズで提案）", "Auto (by size)"),
    "A · 浅下沉（圆点膨胀）": ("A · 浅く沈む（ドット膨張）", "A · Shallow dip (dot pop)"),
    "B · 深下沉（放大+抖动）": ("B · 深く沈む（拡大＋振動）", "B · Deep dip (scale + shake)"),
    "C · 微下沉（无特效）": ("C · わずかに沈む（演出なし）", "C · Slight dip (no effects)"),    "右下": ("右下", "Bottom right"),
    "左上": ("左上", "Top left"),
    "右上": ("右上", "Top right"),
    "菱形": ("菱形", "Diamond"),
    "方块": ("四角", "Square"),
    "圆形": ("円", "Circle"),
    "长条": ("長押しバー", "Bar"),
    "三角形": ("三角形", "Triangle"),
    "星形": ("星形", "Star"),
    "十字": ("十字", "Cross"),
    "六边形": ("六角形", "Hexagon"),
    "提示：在时间轴上单击=加点，拖拽=移动，\n拖尾部=长条，右键=更多操作。": (
        "ヒント：タイムラインをクリック＝配置、ドラッグ＝移動、\n右端をドラッグ＝長押し、右クリック＝その他。",
        "Tip: click = place, drag = move,\ndrag the right edge = hold, right click = more."),
    "谱面 / BPM": ("譜面 / BPM", "Chart / BPM"),
    "外观": ("外観", "Appearance"),
    "导出": ("書き出し", "Export"),
    "设置": ("設定", "Settings"),
    "BPM 变速": ("BPM 変化", "BPM Changes"),
    "起点 (ms)": ("開始 (ms)", "Start (ms)"),
    "在当前时间切分音视频": ("現在の時間で映像/音声を分割", "Split video/audio at current time"),
    "在当前时间把选中的视频/音频片段切成两段（链接片段一起切）": (
        "現在の時間で選択中の映像/音声クリップを2つに分割します（リンク中のクリップも一緒に分割）。",
        "Split the selected video/audio clip in two at the current time (linked clips split together)."),
    "删除段": ("区間を削除", "Delete Segment"),
    "整段统一 BPM": ("全体を同じ BPM に", "Unify BPM"),
    "自动检测 BPM": ("BPM を自動検出", "Detect BPM"),
    "对齐": ("タイミング合わせ", "Alignment"),
    "节拍偏移": ("拍のオフセット", "Beat Offset"),
    "取当前时间": ("現在の時間を採用", "Use Current Time"),
    "网格": ("グリッド", "Grid"),
    "吸附": ("スナップ", "Snap"),
    "节奏条": ("リズムバー", "Rhythm Bar"),
    "流向": ("流れる向き", "Direction"),
    "流速(走完全程)": ("速度（端→中央）", "Speed (edge → center)"),
    "判定点位置": ("判定位置", "Judge Position"),
    "音符大小": ("ノーツの大きさ", "Note Size"),
    "多行铺开": ("行を縦に広げる", "Row Spread"),
    "节拍刻度": ("拍の目盛り", "Beat Ticks"),
    "背景": ("背景", "Background"),
    "右 → 左": ("右 → 左", "Right → Left"),
    "左 → 右": ("左 → 右", "Left → Right"),
    "双侧向中心汇聚": ("両側から中央へ", "Both Sides → Center"),
    "不显示": ("非表示", "Hidden"),
    "每拍刻度": ("拍ごと", "Per Beat"),
    "每小节刻度": ("小節ごと", "Per Bar"),
    "四分音符": ("4分音符", "1/4 note"),
    "八分音符": ("8分音符", "1/8 note"),
    "八分三连": ("8分3連", "1/8 triplet"),
    "十六分": ("16分音符", "1/16 note"),
    "十六三连": ("16分3連", "1/16 triplet"),
    "三十二分": ("32分音符", "1/32 note"),
    "六十四分": ("64分音符", "1/64 note"),
    "透明": ("透明", "Transparent"),
    "黑底": ("黒背景", "Black"),
    "白底": ("白背景", "White"),
    "自定义": ("カスタム", "Custom"),
    "预设": ("プリセット", "Presets"),
    "选择预设…": ("プリセットを選択…", "Choose a preset…"),
    "底板": ("ベースバー", "Base Bar"),
    "模式": ("モード", "Mode"),
    "有底板": ("ベースあり", "With base"),
    "无底板": ("ベースなし", "No base"),
    "不透明度": ("不透明度", "Opacity"),
    "顶部提亮": ("上部ハイライト", "Top Highlight"),
    "底部压暗": ("下部シェード", "Bottom Shade"),
    "圆角": ("角丸", "Corner Radius"),
    "内缩": ("内側マージン", "Inset"),
    "边缘高光": ("エッジの光", "Edge Light"),
    "外阴影": ("外側の影", "Drop Shadow"),
    "判定点": ("判定ポイント", "Judge Point"),
    "竖线透明度": ("縦線の不透明度", "Line Opacity"),
    "竖线粗细": ("縦線の太さ", "Line Width"),
    "判定点常驻 45° 菱形": ("判定点に常駐の45°菱形", "Always-on 45° diamond"),
    "判定点常驻": ("判定点に常駐", "Always-on judge marker"),
    "不管有没有音符，判定点上都常驻一枚标记；命中后按音符颜色闪一下": (
        "ノーツがなくても判定点にマークを常駐。ヒット時にノーツ色で光ります。",
        "Always show a marker at the judge point; flash in the note color on hit."),
    "标记颜色": ("マーク色", "Marker Color"),
    "标记大小": ("マークサイズ", "Marker Size"),
    "图像皮肤": ("画像スキン", "Image Skin"),
    "导入图像…": ("画像を読み込む…", "Import Image…"),
    "恢复形状": ("図形に戻す", "Use Shape"),
    "未设置": ("未設定", "Not Set"),
    "裁剪图像皮肤": ("画像スキンをトリミング", "Crop Image Skin"),
    "裁剪大小": ("トリミングサイズ", "Crop Size"),
    "重置裁剪": ("トリミングをリセット", "Reset Crop"),
    "拖动边框/角自由裁剪矩形，拖动内部移动；裁剪框中心就是判定点/音符中心": (
        "枠の辺/角をドラッグして自由な矩形に切り抜き、内側をドラッグして移動。枠の中心が判定点/ノーツの中心になります。",
        "Drag edges/corners for a free rectangle, drag inside to move; the crop center is the judge/note center."),
    "拖动图片调整裁剪位置；裁剪框中心就是判定点/音符中心": (
        "画像をドラッグして位置を調整。切り抜き枠の中心が判定点/ノーツの中心になります。",
        "Drag the image to position the crop; the crop center is the judge/note center."),
    "没有图片": ("画像がありません", "No image"),
    "选择图像皮肤": ("画像スキンを選択", "Choose Image Skin"),
    "菱形颜色": ("菱形の色", "Diamond Color"),
    "菱形大小": ("菱形の大きさ", "Diamond Size"),
    "命中后按音符颜色闪一下": ("ヒット時にノーツ色で発光", "Flash in note color on hit"),
    "染色强度": ("発光の強さ", "Flash Strength"),
    "染色时长": ("発光の長さ", "Flash Duration"),
    "判定窗口": ("判定ウィンドウ", "Hit Window"),
    "随 BPM 脉冲": ("BPM で脈動", "Pulse with BPM"),
    "脉冲强度": ("脈動の強さ", "Pulse Strength"),
    "命中扩散圈": ("ヒットの波紋", "Hit Ripple"),
    "高亮光晕": ("発光のグロー", "Flash Glow"),
    "命中后残影": ("ヒット後の残像", "After-hit ghost"),
    "灰块": ("灰ブロック", "Gray block"),
    "原样式淡出": ("元の見た目でフェード", "Fade in original style"),
    "延迟": ("遅延", "Delay"),
    "过渡时长": ("変化時間", "Morph Time"),
    "从原音符旋转 90° 并渐变成灰块所需时间；0 = 瞬间切换": (
        "元のノーツから 90° 回転しながらグレーのブロックへ変わる時間。0 = 即時切替。",
        "Time to rotate the note 90° and morph into the gray block; 0 = instant."),
    "消失时长": ("消えるまで", "Fade Duration"),
    "格式": ("形式", "Format"),
    "封装 / 编码": ("コンテナ / コーデック", "Container / Codec"),
    "质量": ("品質", "Quality"),
    "帧率": ("フレームレート", "Frame Rate"),
    "画面": ("画面", "Canvas"),
    "尺寸预设": ("サイズのプリセット", "Size Preset"),
    "宽 × 高": ("幅 × 高さ", "Width × Height"),
    "超采样": ("スーパーサンプリング", "Supersampling"),
    "条带位置": ("バーの位置", "Bar Position"),
    "时间范围": ("時間範囲", "Time Range"),
    "范围": ("範囲", "Range"),
    "起点 / 终点": ("開始 / 終了", "Start / End"),
    "末尾留白": ("末尾の余白", "Tail Padding"),
    "输出": ("出力", "Output"),
    "完成后打开所在文件夹": ("完了後にフォルダを開く", "Open folder when done"),
    "导出视频": ("動画を書き出す", "Export Video"),
    "导出当前帧 PNG": ("現在のフレームを PNG 保存", "Export Current Frame PNG"),
    "居中": ("中央", "Center"),
    "靠上": ("上寄せ", "Top"),
    "靠下": ("下寄せ", "Bottom"),
    "快速（体积大/快）": ("高速（大きい/速い）", "Fast (bigger file)"),
    "标准": ("標準", "Balanced"),
    "高质量（慢）": ("高品質（遅い）", "High Quality (slow)"),
    "1× 快": ("1× 高速", "1× fast"),
    "2× 抗锯齿": ("2× アンチエイリアス", "2× anti-aliased"),
    "3× 最锐利": ("3× 最もシャープ", "3× sharpest"),
    "整首音频": ("音声全体", "Whole audio"),
    "从第一个音符到最后一个音符": ("最初のノーツから最後まで", "First note to last note"),
    "自定义区间": ("カスタム範囲", "Custom range"),
    "音频 / 播放": ("音声 / 再生", "Audio / Playback"),
    "音画延迟校准": ("音と映像のズレ補正", "A/V Latency Calibration"),
    "音量": ("音量", "Volume"),
    "试听速度": ("試聴速度", "Preview Speed"),
    "打点最小间隔": ("打点の最小間隔", "Min Tap Interval"),
    "启动时检查更新": ("起動時にアップデート確認", "Check for updates on startup"),
    "预览显示安全框和尺寸标注": ("プレビューにガイドとサイズを表示", "Show guide frame & size info"),
    "快捷键（部分）": ("ショートカット（一部）", "Shortcuts (partial)"),
    # ---------------------------------------------------------------- 对话框
    "BPM 段": ("BPM 区間", "BPM Segment"),
    "起点": ("開始", "Start"),
    "第一段的起点 = 节拍偏移（beat 0），请在「对齐」里改。": (
        "最初の区間の開始＝拍オフセット（beat 0）。「タイミング合わせ」で変更してください。",
        "The first segment's start = beat offset. Change it under Alignment."),
    "Tap 测速": ("タップで BPM 測定", "Tap Tempo"),
    "拍！": ("タップ！", "Tap!"),
    "用这个 BPM": ("この BPM を使う", "Use This BPM"),
    "连续点下面的按钮（或按空格/回车）至少 4 次": (
        "下のボタン（またはスペース/Enter）を4回以上押してください",
        "Tap the button (or press Space/Enter) at least 4 times"),
    "区间批量填充音符": ("範囲にノーツを一括配置", "Fill Range with Notes"),
    "手动输入区间": ("範囲を手入力", "Enter range manually"),
    "用当前框选": ("現在の範囲選択を使う", "Use current selection"),
    "用循环区间": ("リピート範囲を使う", "Use loop range"),
    "用全部音符": ("全ノーツの範囲を使う", "Use all notes"),
    "整首": ("全体", "Whole song"),
    "间隔方式": ("間隔の指定方法", "Interval Mode"),
    "间隔": ("間隔", "Interval"),
    "按节拍": ("拍で指定", "By beats"),
    "按毫秒": ("ミリ秒で指定", "By milliseconds"),
    "与下一种类型交替": ("次の種類と交互に", "Alternate with next type"),
    "起点吸附到当前网格": ("開始をグリッドにスナップ", "Snap start to grid"),
    "填充": ("配置", "Fill"),
    "取消": ("キャンセル", "Cancel"),
    "确定": ("OK", "OK"),
    # ------------------------------------------------------------ 动态文案
    "就绪：拖入音频 → 打点 → 导出透明视频": (
        "準備完了：音声をドロップ → 打点 → 透過動画を書き出し",
        "Ready: drop media → tap notes → export transparent video"),
    "空工程：先导入音频/视频": (
        "空のプロジェクト：音声/動画を読み込んでください",
        "Empty project: import media first"),
    "没有可用的音频输出设备": ("利用可能な音声出力デバイスがありません", "No audio output device"),
    "没有找到 ffmpeg": ("ffmpeg が見つかりません", "ffmpeg not found"),
    "找不到 ffmpeg.exe，请在「设置」标签里指定路径。": (
        "ffmpeg.exe が見つかりません。「設定」タブでパスを指定してください。",
        "ffmpeg.exe not found. Set its path in the Settings tab."),
    "找不到 ffmpeg，请在「设置」标签里指定路径。": (
        "ffmpeg が見つかりません。「設定」タブでパスを指定してください。",
        "ffmpeg not found. Set its path in the Settings tab."),
    "当前工程有未保存的改动，要保存吗？": (
        "保存されていない変更があります。保存しますか？",
        "You have unsaved changes. Save them?"),
    "还没保存": ("未保存", "Unsaved"),
    "正在导出…": ("書き出し中…", "Exporting…"),
    "正在导出": ("書き出し", "Exporting"),
    "导出失败": ("書き出し失敗", "Export Failed"),
    "导出完成": ("書き出し完了", "Export Finished"),
    "导出已取消": ("書き出しを中止しました", "Export cancelled"),
    "正在计算频谱图…": ("スペクトログラムを計算中…", "Computing spectrogram…"),
    # ------------------------------------------------- 画布上直接绘制的文案
    "未加载音频 —— 把 mp3 / wav / flac 拖进窗口，或点工具栏「打开音频」": (
        "音声が未読み込み — mp3 / wav / flac をウィンドウにドロップするか、"
        "ツールバーの「音声を開く」",
        "No audio loaded — drop an mp3 / wav / flac here, or use “Open Audio”"),
    "实时频谱（载入音频后显示）": ("リアルタイムスペクトル（音声を読み込むと表示）",
                        "Live spectrum (load audio to see it)"),
    "参考视频": ("参照映像", "Reference video"),
    "（取帧中…）": ("（フレーム取得中…）", " (fetching frame…)"),
    "没有参考视频\n文件 → 导入音视频": ("参照映像がありません\nファイル → 動画を読み込む",
                          "No reference video\nFile → Import Video"),
    "预览": ("プレビュー", "Preview"),
    "右→左": ("右→左", "R→L"),
    "左→右": ("左→右", "L→R"),
    "双侧汇聚": ("両側から中央", "both sides"),
    "流速": ("速度", "speed"),
    "拍 {b:.2f}（第 {n} 拍）": ("拍 {b:.2f}（{n} 拍目）", "beat {b:.2f} (#{n})"),
    "音符 {n}": ("ノーツ {n}", "{n} notes"),
    "  选中 {n}": ("　選択 {n}", "  ·  {n} selected"),
    "界面 {a:.0f}/{b:.0f} fps": ("描画 {a:.0f}/{b:.0f} fps", "UI {a:.0f}/{b:.0f} fps"),
    "Hz": ("Hz", "Hz"),
    # ------------------------------------------------------------ 右键菜单
    "在这个区间填充音符…": ("この範囲にノーツを配置…", "Fill notes in this range…"),
    "把区间设为循环区间": ("この範囲をリピートに設定", "Set range as loop"),
    "清除区间选择": ("範囲選択を解除", "Clear range selection"),
    "清除循环区间": ("リピートを解除", "Clear loop"),
    "在此处添加 BPM 段…": ("ここに BPM 区間を追加…", "Add BPM segment here…"),
    "编辑此 BPM 段…": ("この BPM 区間を編集…", "Edit this BPM segment…"),
    "删除此 BPM 段": ("この BPM 区間を削除", "Delete this BPM segment"),
    "改成类型": ("種類を変更", "Change type"),
    "量化到网格": ("グリッドに量子化", "Quantize to grid"),
    "在此添加音符": ("ここにノーツを追加", "Add note here"),
    "从这一点开始填充音符…": ("ここからノーツを配置…", "Fill notes from here…"),
    "把循环起点设到这里": ("リピート開始をここに", "Set loop start here"),
    "把循环终点设到这里": ("リピート終了をここに", "Set loop end here"),
    "长条延长一小节": ("長押しを1小節延ばす", "Extend hold by 1 bar"),
    "长条缩短一小节": ("長押しを1小節縮める", "Shorten hold by 1 bar"),
    # ------------------------------------------------- 粘贴 / 检查更新
    "粘贴到这里 (Ctrl+V)": ("ここに貼り付け (Ctrl+V)", "Paste here (Ctrl+V)"),
    "粘贴到当前时间": ("再生位置に貼り付け", "Paste at current time"),
    "粘贴 (Ctrl+V，落在鼠标处)": ("貼り付け (Ctrl+V・マウス位置)", "Paste (Ctrl+V, at cursor)"),
    "粘贴（落在鼠标处）": ("貼り付け（マウス位置）", "Paste (at cursor)"),
    "检查更新…": ("アップデートを確認…", "Check for Updates…"),
    "正在检查更新…": ("アップデートを確認中…", "Checking for updates…"),
    "检查更新": ("アップデートの確認", "Check for Updates"),
    "检查更新失败": ("アップデート確認に失敗", "Update check failed"),
    "发现新版本": ("新しいバージョンがあります", "New version available"),
    "以后再说": ("後で", "Later"),
    "打开发布页": ("リリースページを開く", "Open release page"),
    "跳过此版本": ("このバージョンをスキップ", "Skip this version"),
    "稍后提醒": ("後で通知", "Remind me later"),
    "有新版本可用：{tag}（当前 v{ver}）": (
        "新しいバージョンがあります：{tag}（現在 v{ver}）",
        "New version available: {tag} (current v{ver})"),
    "请在 GitHub 发布页选择适合你的版本。": (
        "GitHub のリリースページで使いたいバージョンを選択してください。",
        "Choose your preferred package on the GitHub Releases page."),
    "已是最新版（v{ver}）。": ("最新版です（v{ver}）。", "You're up to date (v{ver})."),
    "未选中媒体片段": ("メディアクリップが未選択", "No media clip selected"),
    "已选中片段：{name}": ("選択中のクリップ：{name}", "Selected clip: {name}"),
    "已选中片段：{name}（无音频）": (
        "選択中のクリップ：{name}（音声なし）", "Selected clip: {name} (no audio)"),
    "已切分片段：{name}": ("クリップを分割しました：{name}", "Split clip: {name}"),
    "移动片段：{a} → {b}": ("クリップ移動：{a} → {b}", "Move clip: {a} → {b}"),
    "片段重叠：换个位置（按住 Alt 可临时关吸附）": (
        "クリップが重なっています。位置を変えてください（Alt でスナップ一時解除）。",
        "Clips overlap; choose another position (hold Alt to disable snapping)."),
    "在当前时间切分片段": ("再生位置でクリップを分割", "Split clip at current time"),
    "删除片段": ("クリップを削除", "Delete clip"),
    "空档不能添加音符": ("空白部分にはノーツを追加できません", "Cannot add notes in a gap"),
    "空档不能打点：先放到某段音频上": (
        "空白部分では打点できません。音声クリップの上に移動してください。",
        "Cannot tap in a gap; move over an audio clip."),
    "空档不能粘贴：目标位置没有音频片段": (
        "空白部分には貼り付けできません（音声クリップがありません）。",
        "Cannot paste in a gap (no audio clip there)."),
    "空档（无节拍）": ("空白（拍なし）", "Gap (no beat)"),
    "正在分析选中片段的 BPM…": ("選択クリップの BPM を分析中…", "Analyzing selected clip BPM…"),
    "已在片段内插入 {bpm:g} BPM 段": (
        "クリップ内に {bpm:g} BPM 区間を挿入しました",
        "Inserted a {bpm:g} BPM segment in the clip"),
    "未选中音频片段 —— 先在音频轨点击一段": (
        "音声クリップが未選択 — 音声トラックのクリップをクリックしてください",
        "No audio clip selected — click one on the audio track"),
    "视频轨": ("映像トラック", "Video track"),
    "音频轨": ("音声トラック", "Audio track"),
    "片段：{name}（BPM/偏移只作用于这一段）": (
        "クリップ：{name}（BPM/オフセットはこのクリップだけに適用）",
        "Clip: {name} (BPM/offset applies to this clip only)"),
    "片段：{name}（无音频）": ("クリップ：{name}（音声なし）", "Clip: {name} (no audio)"),
    "把这一段设为同一个 BPM：": (
        "このクリップ全体を同じ BPM に：", "Set this clip to one BPM:"),
    "先选片段": ("先にクリップを選択", "Select a clip first"),
    "先在视频轨或音频轨点击选中要切分的片段。": (
        "分割するクリップを映像/音声トラックで選択してください。",
        "Select the clip to split on the video or audio track."),
    "切分位置无效": ("分割位置が無効", "Invalid split position"),
    "把当前时间移到片段内部再切分。": (
        "再生位置をクリップの内側に移動してから分割してください。",
        "Move the current time inside the clip before splitting."),
    "先在音频轨点击选中一段音频，再填充音符。": (
        "先に音声トラックのクリップを選択してからノーツを配置してください。",
        "Select an audio clip on the audio track before filling notes."),
    "区间不在片段内": ("範囲がクリップ内にありません", "Range is outside the clip"),
    "框选/当前时间要落在选中的音频片段里。": (
        "選択範囲/再生位置を選択中の音声クリップ内に置いてください。",
        "Keep the selection/current time inside the selected audio clip."),
    "先在音频轨点击选中一段音频。": (
        "先に音声トラックのクリップを選択してください。",
        "Select an audio clip on the audio track first."),
    "位置不在片段内": ("位置がクリップ内にありません", "Position is outside the clip"),
    "先把当前时间放到选中的音频片段里。": (
        "再生位置を選択中の音声クリップ内に移動してください。",
        "Move the current time inside the selected audio clip."),
    "这段音频还没有解码，等媒体加载完再试。": (
        "この音声はまだデコードされていません。読み込み完了後にもう一度試してください。",
        "This audio is not decoded yet; try again after loading finishes."),
    "这段片段里没有可分析的音频。": (
        "このクリップには分析できる音声がありません。",
        "This clip has no analyzable audio."),
    "估计 BPM：{bpm:.2f}（置信度 {conf:.0f}%）\n建议节拍偏移：{off:.1f} ms\n\n"
    "「是」= 这一段统一用这个 BPM 并设好偏移\n「否」= 只在当前时间插入这个 BPM 段": (
        "推定 BPM：{bpm:.2f}（信頼度 {conf:.0f}%）\n推奨オフセット：{off:.1f} ms\n\n"
        "「はい」= このクリップ全体をこの BPM に\n「いいえ」= 再生位置に BPM 区間を追加",
        "Estimated BPM: {bpm:.2f} (confidence {conf:.0f}%)\n"
        "Suggested offset: {off:.1f} ms\n\n"
        "“Yes” = use this BPM for the whole clip\n“No” = insert a segment at the current time"),
    "检查 GitHub 上有没有新版本": ("GitHub に新しい版がないか確認", "Check GitHub for a new version"),
    "打开 Releases 页面": ("Releases ページを開く", "Open the Releases page"),
    "也可以直接打开 Releases 页面手动看看。": (
        "Releases ページを直接開いて確認することもできます。",
        "You can also open the Releases page and check manually."),
    "好": ("OK", "OK"),
    # --------------------------------------------- 区间填充 / 动态提示
    "已自动使用当前框选": ("現在の範囲を自動使用", "Using current selection"),
    "右键打开时已经自动采用当前框选的区间，不需要再点": (
        "右クリックで開いた時点で現在の範囲を使用済みです。もう押す必要はありません。",
        "The current selection is already applied; no extra click needed."),
    "在时间轴上方标尺或波形/频谱区域横向拖一下即可框选区间（单击则定位当前时间）": (
        "タイムライン上部のルーラー、または波形/スペクトルを横にドラッグすると範囲を選択できます（クリックのみなら再生位置を移動）。",
        "Drag across the ruler, waveform, or spectrogram to select a range (a click moves the current time)."),
    "区间（{src}）：{a:.3f}s → {b:.3f}s　共 {dur:.3f}s": (
        "範囲（{src}）：{a:.3f}s → {b:.3f}s　計 {dur:.3f}s",
        "Range ({src}): {a:.3f}s → {b:.3f}s  ·  {dur:.3f}s total"),
    "区间无内容：先在时间轴上框选一段，或点「手动输入区间」": (
        "範囲に内容がありません：タイムラインで範囲を選択するか、「範囲を手入力」を押してください。",
        "Empty range: select a range on the timeline, or use “Enter range manually”."),
    "将生成 {n} 个音符　首尾 {a:.0f} → {b:.0f} ms　实际间隔 {gap:.1f} ms（{bpm:g} BPM）": (
        "ノーツを {n} 個生成　先頭/末尾 {a:.0f} → {b:.0f} ms　実際の間隔 {gap:.1f} ms（{bpm:g} BPM）",
        "Will create {n} notes, {a:.0f} → {b:.0f} ms, spacing {gap:.1f} ms ({bpm:g} BPM)"),
    "提示：已存在的重复位置不会重复添加；上限 20000 个音符。": (
        "ヒント：既にある同じ位置には追加しません（上限 20000 ノーツ）。",
        "Tip: existing positions are skipped; max 20,000 notes."),
    "手动输入": ("手入力", "Manual input"),
    "时间轴框选": ("タイムライン選択", "Timeline selection"),
    "当前：{bpm:g} BPM": ("現在：{bpm:g} BPM", "Current: {bpm:g} BPM"),
    "当前：{bpm:.2f} BPM　（已点 {n} 次）": (
        "現在：{bpm:.2f} BPM　（{n} 回タップ）",
        "Current: {bpm:.2f} BPM  ({n} taps)"),
    "按住 Ctrl：临时放置音符，松开恢复": (
        "Ctrl を押している間は一時的にノーツ配置、離すと元に戻ります",
        "Hold Ctrl to place notes temporarily; release to restore"),
    "鼠标模式：放置音符（按住拖动可连续刷；右键仍可改类型/删除）": (
        "マウス：ノーツ配置（ドラッグで連続配置、右クリックで種類変更/削除）",
        "Mouse: place notes (drag to paint; right-click to change type/delete)"),
    "鼠标模式：框选区间（在任意位置横向拖动选出时间区间，右键可填充/设为循环）": (
        "マウス：範囲選択（横ドラッグで範囲を選択、右クリックで配置/リピート設定）",
        "Mouse: select range (drag horizontally; right-click to fill/set loop)"),
    "鼠标模式：选择 / 拖拽（空白拖动=框选音符，标尺/波形拖动=移动当前时间）": (
        "マウス：選択 / ドラッグ（空白ドラッグ=ノーツ選択、ルーラー/波形ドラッグ=再生位置）",
        "Mouse: select/drag (empty drag = box select, ruler/waveform drag = scrub)"),
    # ------------------------------------------------- 导出体积提示 / 格式
    "MOV · QuickTime 动画 RLE（透明，剪映友好，体积中等，推荐）": (
        "MOV · QuickTime アニメーション RLE（透過・CapCut 向け・中容量・推奨）",
        "MOV · QuickTime Animation RLE (alpha, CapCut-friendly, medium size, recommended)"),
    "WebM · VP9 alpha（透明，体积最小，兼容性一般）": (
        "WebM · VP9 alpha（透過・最小容量・互換性は普通）",
        "WebM · VP9 alpha (alpha, smallest, limited compatibility)"),
    "MOV · ProRes 4444（透明，PR/AE/达芬奇最稳，体积很大）": (
        "MOV · ProRes 4444（透過・PR/AE/DaVinci で最も安定・大容量）",
        "MOV · ProRes 4444 (alpha, most reliable in PR/AE/DaVinci, very large)"),
    "WebM · VP8 alpha（兼容老一点的解码器）": (
        "WebM · VP8 alpha（古いデコーダー向け）", "WebM · VP8 alpha (for older decoders)"),
    "PNG 序列（透明，最保险，体积很大）": (
        "PNG 連番（透過・最も安全・大容量）", "PNG sequence (alpha, safest, very large)"),
    "MP4 · 黑底（无透明，剪辑里用「滤色/变亮」混合模式去黑）": (
        "MP4 · 黒背景（透過なし・スクリーン/比較（明）で黒を除去）",
        "MP4 · black background (no alpha; use Screen/Lighten to remove black)"),
    "ProRes 4444：PR / AE / 达芬奇 直接拖进去就有透明通道，体积很大。": (
        "ProRes 4444：PR / AE / DaVinci にそのままドロップで透過。容量は非常に大きいです。",
        "ProRes 4444: drop straight into PR/AE/DaVinci with alpha. Very large files."),
    "QuickTime 动画：剪映等软件兼容好，纯色图形体积中等，推荐先用这个。": (
        "QuickTime アニメーション：CapCut などとの互換性が良く、単色図形なら中容量。まずこれがおすすめ。",
        "QuickTime Animation: good compatibility, medium size for flat graphics. Recommended first."),
    "VP9 alpha：体积最小（约为 qtrle 的 1/15），Chrome / 部分剪辑软件支持；导入前先试一下。": (
        "VP9 alpha：最小容量（qtrle の約 1/15）。Chrome / 一部の編集ソフトのみ対応。先に試してください。",
        "VP9 alpha: smallest (about 1/15 of qtrle). Chrome and some editors only; test before use."),
    "VP8 alpha：兼容老一点的解码器，体积比 VP9 稍大。": (
        "VP8 alpha：古いデコーダー向け。VP9 より少し大きいです。",
        "VP8 alpha: for older decoders; slightly larger than VP9."),
    "PNG 序列：绝对不会翻车，配合「导入序列」使用，体积很大。": (
        "PNG 連番：最も確実。「連番を読み込み」で使用。容量は非常に大きいです。",
        "PNG sequence: safest; use “Import Sequence”. Very large files."),
    "黑底 MP4：没有透明通道，在剪辑软件里把混合模式设为「滤色 / 变亮」即可去掉黑底，体积小。": (
        "黒背景 MP4：透過なし。編集ソフトでスクリーン/比較（明）にすると黒が消えます。容量は小さいです。",
        "Black MP4: no alpha; set Screen/Lighten in the editor to drop the black. Small files."),
    "粗略体积：约 {size:.0f} MB/分钟（{w}×{h}@{fps}fps；内容不同会有差异）": (
        "概算容量：約 {size:.0f} MB/分（{w}×{h}@{fps}fps、内容により変動）",
        "Approx. size: ~{size:.0f} MB/min ({w}×{h}@{fps}fps; varies with content)"),
    "60fps 的文件体积约为 30fps 的 2 倍；节奏条一般 30fps 就够": (
        "60fps の容量は 30fps の約 2 倍。リズムバーは通常 30fps で十分です。",
        "60fps files are about 2× the size of 30fps; 30fps is usually enough."),
    # ------------------------------------------------- 面板提示 / 工具提示
    "特效 {n}": ("エフェクト {n}", "Effect {n}"),
    "修改特效类型": ("エフェクトの種類を変更", "Change effect type"),
    "纯色": ("単色", "Solid"),
    "线性渐变": ("線形グラデーション", "Linear"),
    "径向渐变": ("円形グラデーション", "Radial"),
    "动态 RGB": ("動く RGB", "Animated RGB"),
    "复制配色": ("配色をコピー", "Copy paint"),
    "粘贴配色": ("配色を貼り付け", "Paste paint"),
    "右键复制或粘贴配色": ("右クリックで配色をコピー・貼り付け", "Right-click to copy or paste paint"),
    "每轮动画的秒数，设为 0 时静止": ("1 周の秒数。0 で停止", "Seconds per cycle. Set to 0 for a static fill."),
    "请输入 3 位或 6 位十六进制颜色": ("3 桁または 6 桁のカラーコードを入力してください", "Enter a 3- or 6-digit hex color."),
    "饱和度与亮度": ("彩度と明度", "Saturation and value"),
    "色相": ("色相", "Hue"),
    "屏幕取色": ("スポイト", "Eyedropper"),
    "单击取色，Esc 取消": ("クリックで色を取得、Esc でキャンセル", "Click to sample, Esc to cancel"),
    "无法读取屏幕颜色": ("画面の色を取得できません", "Cannot sample the screen"),
    "恢复原配色": ("元の配色に戻す", "Restore original paint"),
    "原配色": ("変更前", "Original"),
    "当前配色": ("変更後", "Preview"),
    "点击暂停或继续预览": ("クリックでプレビューを一時停止・再開", "Click to pause or resume preview"),
    "已暂停，点击当前配色继续": ("一時停止中。変更後の色をクリックして再開", "Paused. Click the preview to resume."),
    "点击空白处添加色标，拖动调整位置，右键移除": (
        "クリックで追加、ドラッグで移動、右クリックで削除", "Click to add a stop, drag to move, right-click to remove"),
    "点击色带添加色标，拖动色标调整位置": (
        "グラデーションをクリックして追加、ドラッグして移動", "Click the strip to add a stop. Drag a stop to move it."),
    "添加色标": ("分岐点を追加", "Add stop"),
    "设为 0° 时整块同步变色": ("色相の幅を 0° にすると一色で変化します", "Set hue span to 0° for a single cycling color."),
    "静止": ("静止", "Static"),
    "反向": ("逆方向", "Reverse"),
    "色相跨度": ("色相の幅", "Hue span"),
    "角度": ("角度", "Angle"),
    "周期": ("周期", "Period"),
    "相位": ("位相", "Phase"),
    "常用颜色": ("プリセットカラー", "Presets"),
    "收藏配色": ("お気に入りに追加", "Save paint"),
    "我的收藏": ("お気に入り", "Favorites"),
    "收藏后可在其他工程中使用": ("保存した配色は別のプロジェクトでも使えます", "Save a paint to reuse it across projects."),
    "取消收藏": ("お気に入りから削除", "Unsave"),
    "收藏已满，请先选中一项并取消收藏。": ("お気に入りが一杯です。先に一つ削除してください。", "Favorites are full. Select one and unsave it first."),
    "最近使用": ("最近使った配色", "Recent"),
    "选择颜色": ("色を選択", "Choose Color"),
    "新建一种音符类型": ("新しいノーツ種類を作成", "Create a note type"),
    "删除选中的音符类型（其音符会一起删除）": (
        "選択中のノーツ種類を削除（そのノーツも削除されます）",
        "Delete the selected note type (its notes are removed too)"),
    "第 1 拍（beat 0）所在的时间；波形对不上网格时调它": (
        "1拍目（beat 0）の時刻。波形とグリッドが合わない時に調整します。",
        "Time of beat 0; adjust when the waveform doesn't line up with the grid."),
    "音符从画面边缘走到中间判定点所需时间，越小越快": (
        "ノーツが画面端から判定点まで移動する時間。小さいほど速いです。",
        "Time for a note to travel from the edge to the judge point; smaller = faster."),
    "多种音符类型时，纵向铺开，避免叠在一条线上": (
        "複数のノーツ種類を縦に広げ、同じ線上に重ならないようにします。",
        "Spread multiple note types vertically so they don't overlap on one line."),
    "把节拍偏移设为当前时间位置": (
        "拍オフセットを現在の再生位置に設定", "Set the beat offset to the current time"),
    "不管有没有音符，判定点上都常驻一枚菱形；命中后按音符颜色闪一下": (
        "ノーツがなくても判定点に菱形を常駐。ヒット時にノーツ色で光ります。",
        "Always show a diamond at the judge point; flash in the note color on hit."),
    "命中后先保持原样多久，再开始变残影": (
        "ヒット後、残像に変わるまでの保持時間", "How long to keep the normal look before fading to a ghost"),
    "命中后延迟多久开始变形（0 = 命中瞬间开始）": (
        "ヒット後、変形を始めるまでの遅延（0 = ヒット瞬間から）",
        "Delay before morphing starts (0 = at the hit moment)"),
    "导出整帧（比如 1920×1080）时，条带放在画面的哪个位置": (
        "全体（例：1920×1080）を書き出す時、バーを画面のどこに置くか",
        "Where to place the bar when exporting a full frame (e.g. 1920×1080)"),
    "当前时间和声音对不齐时在这校准：画面比声音慢就调小": (
        "再生位置と音がずれる時の補正。映像が音より遅い場合は小さくします。",
        "A/V calibration: if the picture lags the sound, decrease this."),
    "打点时两次点击小于这个间隔就忽略": (
        "この間隔より短い連続タップは無視します", "Ignore taps closer together than this"),
    "启动约 2.5 秒后查一次 GitHub Release；成功后 6 小时内不重复，失败会稍后重试": (
        "起動約 2.5 秒後に GitHub Release を確認。成功後 6 時間は再確認しません（失敗時は後で再試行）。",
        "Check GitHub Releases ~2.5s after startup; after success at most once per 6 hours (failures retry later)."),
    "选择 ffmpeg.exe": ("ffmpeg.exe を選択", "Select ffmpeg.exe"),
    "选择 ffmpeg": ("ffmpeg を選択", "Select ffmpeg"),
    "选择 PNG 序列输出文件夹": ("PNG 連番の出力フォルダを選択", "Choose PNG sequence output folder"),
    "导出为": ("書き出し先", "Export as"),
    "不吸附": ("スナップなし", "No snapping"),
    "把整首曲子设为同一个 BPM：": ("曲全体を同じ BPM にします：", "Set the whole song to one BPM:"),
    # ------------------------------------------------- 时间轴绘制 / 状态
    "循环 {dur:.2f}s": ("リピート {dur:.2f}s", "Loop {dur:.2f}s"),
    "循环区间：{a} → {b}（播放菜单或循环勾选框可取消）": (
        "リピート範囲：{a} → {b}（再生メニューまたはチェックで解除）",
        "Loop range: {a} → {b} (clear from Playback menu or the checkbox)"),
    "已清除循环区间": ("リピート範囲を解除しました", "Loop range cleared"),
    "框选区间：拖动确定范围（右键可填充/设为循环）": (
        "範囲選択：ドラッグで決定（右クリックで配置/リピート設定）",
        "Selecting range: drag to set (right-click to fill/set loop)"),
    "区间 {a} → {b}（{dur:.3f}s）": (
        "範囲 {a} → {b}（{dur:.3f}s）", "Range {a} → {b} ({dur:.3f}s)"),
    "放置音符：已放 {n} 个": ("ノーツ配置：{n} 個", "Placing notes: {n}"),
    "BPM 段 {i} 起点 {t}": ("BPM 区間 {i} 開始 {t}", "BPM segment {i} start {t}"),
    "已放置 {n} 个音符": ("{n} 個のノーツを配置しました", "Placed {n} notes"),
    "已框选区间 {a} → {b}　右键可「在区间填充音符」": (
        "範囲 {a} → {b} を選択。右クリックで「範囲にノーツを配置」",
        "Selected {a} → {b}. Right-click to “Fill notes in this range”"),
    "定位到 {t}": ("{t} に移動", "Moved to {t}"),
    # ------------------------------------------------- 常用状态栏
    "打点 @ {t}": ("打点 @ {t}", "Tap @ {t}"),
    "已选中 {n} 条特效": ("エフェクト {n} 件を選択中", "{n} effects selected"),
    "已复制 {n} 条特效": ("エフェクト {n} 件をコピー", "Copied {n} effects"),
    "已粘贴 {n} 条特效": ("エフェクト {n} 件を貼り付け", "Pasted {n} effects"),
    "粘贴特效": ("エフェクトを貼り付け", "Paste effects"),
    "删除选中特效": ("選択したエフェクトを削除", "Delete selected effects"),
    "已复制 {n} 个音符": ("{n} 個のノーツをコピー", "Copied {n} notes"),
    "粘贴 {n} 个音符": ("{n} 個のノーツを貼り付け", "Pasted {n} notes"),
    "已填充 {n} 个音符": ("{n} 個のノーツを配置", "Filled {n} notes"),
    "循环区间 {a} → {b}": ("リピート範囲 {a} → {b}", "Loop range {a} → {b}"),
    "循环终点改为 {t}（要重设起点请先清除循环）": (
        "リピート終了を {t} に変更（開始を変えるには先に解除してください）",
        "Loop end changed to {t} (clear the loop to set a new start)"),
    "已打开 {name}": ("{name} を開きました", "Opened {name}"),
    "已保存": ("保存しました", "Saved"),
    "已导出图片：{path}": ("画像を書き出しました：{path}", "Image exported: {path}"),
    "频谱图完成（{sec:.1f}s，{frames} 列）": (
        "スペクトログラム完了（{sec:.1f}s、{frames} 列）",
        "Spectrogram ready ({sec:.1f}s, {frames} frames)"),
    "工程已就绪：{n} 段媒体 / {sec:.1f}s": (
        "プロジェクト準備完了：メディア {n} 個 / {sec:.1f}s",
        "Project ready: {n} clips / {sec:.1f}s"),
    "有 {n} 段媒体文件找不到了，已跳过": (
        "{n} 個のメディアが見つからないためスキップしました",
        "{n} media files not found; skipped"),
    # ------------------------------------------------- 导入 / 错误对话框
    "导入媒体": ("メディアを読み込む", "Import Media"),
    "视频": ("映像", "Video"),
    "音频": ("音声", "Audio"),
    "追加到末尾": ("末尾に追加", "Append to end"),
    "插入到当前时间": ("再生位置に挿入", "Insert at current time"),
    "替换全部": ("すべて置き換え", "Replace all"),
    "正在导入": ("読み込み中", "Importing"),
    "上一段媒体还在解码，请稍等几秒再试。": (
        "前のメディアをデコード中です。数秒待ってから再試行してください。",
        "The previous media is still decoding; wait a few seconds and try again."),
    "缺少 ffmpeg": ("ffmpeg がありません", "ffmpeg missing"),
    "没找到 ffmpeg.exe，请在「设置」标签里指定路径。": (
        "ffmpeg.exe が見つかりません。「設定」タブでパスを指定してください。",
        "ffmpeg.exe not found. Set its path in the Settings tab."),
    "没找到 ffmpeg，请在「设置」标签里指定路径。": (
        "ffmpeg が見つかりません。「設定」タブでパスを指定してください。",
        "ffmpeg not found. Set its path in the Settings tab."),
    "这个文件没有声音": ("このファイルには音声がありません", "This file has no audio"),
    "请换一个音频文件。": ("別の音声ファイルを選んでください。", "Choose another audio file."),
    "还没有参考视频": ("参照映像がありません", "No reference video yet"),
    "先导入一个带声音的视频。": ("音声付きの動画を読み込んでください。", "Import a video with audio first."),
    "这个视频没有声音": ("この動画には音声がありません", "This video has no audio"),
    "视频里没有音轨，请另外载入音频文件。": (
        "動画に音声トラックがありません。別途音声ファイルを読み込んでください。",
        "The video has no audio track; load a separate audio file."),
    "视频声音已经在用了": ("動画の音声は使用中です", "Video audio is already in use"),
    "这个视频导入时已经带声音，不需要再单独提取一遍。": (
        "この動画は読み込み時に音声を含んでいます。改めて抽出する必要はありません。",
        "This video already imported with its sound; no need to extract it again."),
    "开始导出": ("書き出し開始", "Start Export"),
    "预计体积：约 {size:.0f} MB（内容不同会有变化）": (
        "推定容量：約 {size:.0f} MB（内容により変動）",
        "Estimated size: ~{size:.0f} MB (varies with content)"),
    "预计用时：{time}": ("推定時間：{time}", "Estimated time: {time}"),
    "没有可填充的位置": ("配置できる位置がありません", "Nothing to fill"),
    "先在时间轴上框选一段，或点「手动输入区间」。": (
        "タイムラインで範囲を選択するか、「範囲を手入力」を押してください。",
        "Select a range on the timeline, or use “Enter range manually”."),
    "没有音频": ("音声がありません", "No audio"),
    "请先载入音频。": ("先に音声を読み込んでください。", "Load audio first."),
    # ------------------------------------------------- 其它动态模板
    "估计 BPM：{bpm:.2f}（置信度 {conf:.0f}%）\n建议节拍偏移：{off:.1f} ms\n\n"
    "「是」= 整首统一用这个 BPM 并设好偏移\n「否」= 只在当前时间插入这个 BPM 段": (
        "推定 BPM：{bpm:.2f}（信頼度 {conf:.0f}%）\n推奨オフセット：{off:.1f} ms\n\n"
        "「はい」= 曲全体をこの BPM に統一\n「いいえ」= 再生位置に BPM 区間を追加",
        "Estimated BPM: {bpm:.2f} (confidence {conf:.0f}%)\n"
        "Suggested offset: {off:.1f} ms\n\n"
        "“Yes” = use this BPM for the whole song\n“No” = insert a segment at the current time"),
    "格式：{fmt}\n尺寸：{w}×{h} @ {fps}fps（{ss}× 超采样）\n"
    "帧数：{frames}（{dur}）\n预计体积：约 {size:.0f} MB（内容不同会有变化）\n"
    "预计用时：{time}\n\n开始导出？": (
        "形式：{fmt}\nサイズ：{w}×{h} @ {fps}fps（{ss}× スーパーサンプリング）\n"
        "フレーム数：{frames}（{dur}）\n推定容量：約 {size:.0f} MB（内容により変動）\n"
        "推定時間：{time}\n\n書き出しますか？",
        "Format: {fmt}\nSize: {w}×{h} @ {fps}fps ({ss}× supersampling)\n"
        "Frames: {frames} ({dur})\nEstimated size: ~{size:.0f} MB (varies with content)\n"
        "Estimated time: {time}\n\nStart export?"),
    "要导入的{kind}：{name}": ("読み込む{kind}：{name}", "Import {kind}: {name}"),
    "时间轴上已有 {n} 段媒体（总长 {sec:.1f}s）。\n\n"
    "· 追加：接在最后一段之后（保持现有内容）\n"
    "· 替换：清空现有媒体，只留这一段\n"
    "· 插入：放到当前时间位置，其余片段往后顺延": (
        "タイムラインには既に {n} 個のメディア（合計 {sec:.1f}s）があります。\n\n"
        "· 末尾に追加：最後の後ろに追加（既存を保持）\n"
        "· 置き換え：既存メディアを消してこの1つだけ\n"
        "· 挿入：再生位置に挿入し、以降を後ろへずらす",
        "There are already {n} clips on the timeline ({sec:.1f}s total).\n\n"
        "· Append: after the last clip (keep existing)\n"
        "· Replace: clear existing clips\n"
        "· Insert: at the current time, shifting later clips"),
    "导入音视频": ("音声/映像を読み込む", "Import Media"),
    "出错": ("エラー", "Error"),
    "操作失败": ("操作に失敗しました", "Operation failed"),
    "操作失败（详情见控制台）": ("操作に失敗（詳細はコンソール）", "Operation failed (see console)"),
    "已在当前时间插入 {bpm:g} BPM 段": (
        "再生位置に {bpm:g} BPM 区間を挿入しました",
        "Inserted a {bpm:g} BPM segment at the current time"),
    "正在分析 BPM…": ("BPM を分析中…", "Analyzing BPM…"),
    "新工程": ("新規プロジェクト", "New project"),
    "打点太快（最小间隔 {ms:g} ms）": (
        "打点が速すぎます（最小間隔 {ms:g} ms）", "Too fast (min interval {ms:g} ms)"),
    "导出中… {done}/{total} 帧　剩余约 {eta:.0f}s": (
        "書き出し中… {done}/{total} フレーム　残り約 {eta:.0f}s",
        "Exporting… {done}/{total} frames, ~{eta:.0f}s left"),
    "导出完成：{path}": ("書き出し完了：{path}", "Export finished: {path}"),
    "\n文件大小：{size:.1f} MB": ("\nファイルサイズ：{size:.1f} MB", "\nFile size: {size:.1f} MB"),
    "已导出 {frames} 帧，用时 {dur:.1f}s\n{path}{size}\n\n"
    "导入剪辑软件后，把它放在原视频上层即可（透明通道已带）。": (
        "{frames} フレームを書き出しました（{dur:.1f}s）\n{path}{size}\n\n"
        "編集ソフトで元動画の上に置いてください（透過済み）。",
        "Exported {frames} frames in {dur:.1f}s\n{path}{size}\n\n"
        "Put it above the original video in your editor (alpha included)."),
    "已设置循环起点，再按一次 L 设置终点": (
        "リピート開始を設定。もう一度 L で終了を設定します",
        "Loop start set; press L again to set the end"),
    "约 {sec:.0f} 秒": ("約 {sec:.0f} 秒", "~{sec:.0f} s"),
    "约 {sec:.1f} 分钟": ("約 {sec:.1f} 分", "~{sec:.1f} min"),
    "统一 BPM": ("BPM を統一", "Unify BPM"),
    "未命名工程": ("名称未設定", "Untitled"),
    "（空）": ("（なし）", "(empty)"),
    "导入音频": ("音声を読み込む", "Import Audio"),
    "保存工程": ("プロジェクトを保存", "Save Project"),
    "保存失败": ("保存に失敗", "Save failed"),
    "导出当前帧": ("現在のフレームを書き出す", "Export Current Frame"),
    "吸附：开": ("スナップ：オン", "Snap: on"),
    "吸附：关": ("スナップ：オフ", "Snap: off"),
    "先选输出位置": ("出力先を選択", "Choose an output path"),
    "请在「导出」面板里选一个输出文件。": (
        "「書き出し」タブで出力ファイルを指定してください。",
        "Choose an output file in the Export tab."),
    "没测出来": ("測定できませんでした", "Could not detect BPM"),
    "没能估计出 BPM，可以用 Tap 测速手动打。": (
        "BPM を推定できませんでした。Tap で手動測定してください。",
        "Could not estimate BPM; use Tap Tempo to enter it manually."),
    "作者还没有发布任何 Release。\n（仓库一直在更新代码，可以关注 commit）": (
        "まだ Release はありません。\n（リポジトリの commit は更新されています）",
        "No releases yet.\n(The repository is still updated via commits.)"),
    "找不到 ffmpeg，工程里的媒体没有恢复；请在「设置」里指定 ffmpeg 后重新打开": (
        "ffmpeg が見つからないためメディアを復元できません。「設定」で指定してから開き直してください。",
        "ffmpeg not found, so project media was not restored. Set it in Settings and reopen."),
    "已是最新版（v{ver}）。\n最新 Release：{tag}": (
        "最新版です（v{ver}）。\n最新 Release：{tag}",
        "You're up to date (v{ver}).\nLatest release: {tag}"),
    " 拍": (" 拍", " beats"),
    "V / B / R / Tab 切换「选择拖拽 / 放置音符 / 框选区间」三种鼠标模式\n"
    "放置模式：单击加点，按住拖动连续刷（一次撤销）\n"
    "选择模式：空白拖动框选音符，拖音符移动，拖右侧把手变长条\n"
    "标尺或波形处直接拖动 = 移动当前时间；Shift+拖动 或 R 模式 = 框选时间区间\n"
    "空格 播放/暂停      F 打点（播放中随时按）\n"
    "Ctrl+Z / Ctrl+Y 撤销/重做      Del 删除选中\n"
    "Ctrl+A 全选      Ctrl+C/V 复制粘贴      Ctrl+D 向后复制\n"
    "数字键 1~9 切类型      Q/W 上下换行\n"
    "Ctrl+滚轮 缩放      Shift+滚轮 平移      中键拖动 平移\n"
    "L 设循环      M 节拍器      Ctrl+E 导出      Ctrl+Shift+V 导入视频\n"
    "可在下方自定义常用快捷键。": (
        "V / B / R / Tab で「選択ドラッグ / ノーツ配置 / 範囲選択」を切替\n"
        "配置：クリックで追加、ドラッグで連続配置（1回で取消可）\n"
        "選択：空白ドラッグでノーツ選択、ドラッグで移動、右端で長押し化\n"
        "ルーラー/波形のドラッグ＝再生位置移動、Shift+ドラッグまたは R＝範囲選択\n"
        "スペース 再生/一時停止      F 打点（再生中いつでも）\n"
        "Ctrl+Z / Ctrl+Y 元に戻す/やり直し      Del 選択削除\n"
        "Ctrl+A すべて選択      Ctrl+C/V コピー/貼り付け      Ctrl+D 後ろに複製\n"
        "数字 1~9 種類切替      Q/W 行移動\n"
        "Ctrl+ホイール ズーム      Shift+ホイール 平行移動      中ボタンドラッグ 平行移動\n"
        "L リピート      M メトロノーム      Ctrl+E 書き出し      Ctrl+Shift+V 動画読み込み\n"
        "よく使うショートカットは下で変更できます。",
        "V / B / R / Tab: Select / Place notes / Select range\n"
        "Place: click to add, drag to paint (one undo)\n"
        "Select: drag empty space to box-select, drag notes to move, drag the right edge for holds\n"
        "Drag the ruler/waveform to scrub; Shift+drag or R selects a time range\n"
        "Space play/pause      F tap (any time while playing)\n"
        "Ctrl+Z / Ctrl+Y undo/redo      Del delete selected\n"
        "Ctrl+A select all      Ctrl+C/V copy/paste      Ctrl+D duplicate forward\n"
        "1–9 switch type      Q/W previous/next row\n"
        "Ctrl+wheel zoom      Shift+wheel pan      middle-drag pan\n"
        "L loop      M metronome      Ctrl+E export      Ctrl+Shift+V import video\n"
        "Customize common shortcuts below."),
    # 历史记录以中文原文存储，显示时才翻译。
    "量化": ("クオンタイズ", "Quantize"),
    "镜像": ("反転", "Mirror"),
    "微调位置": ("位置を微調整", "Nudge notes"),
    "换行": ("行を変更", "Change lane"),
    "区间填充": ("範囲を埋める", "Fill range"),
    "修改类型": ("種類を変更", "Change type"),
    "调整长条": ("長押しを調整", "Resize hold"),
    "粘贴": ("貼り付け", "Paste"),
    "向后复制": ("後ろに複製", "Duplicate forward"),
    "调整行顺序": ("行を並べ替え", "Reorder lanes"),
    "删除类型": ("種類を削除", "Delete type"),
    "切分 Beats 统计分段": ("拍数の集計区間を分割", "Split beat-count segment"),
    "删除 Beats 统计分段": ("拍数の集計区間を削除", "Delete beat-count segment"),
    "切分判定区分段": ("判定区間を分割", "Split target segment"),
    "删除判定区分段": ("判定区間を削除", "Delete target segment"),
    "写入判定区分段": ("判定区間に書き込む", "Apply to target segment"),
    "载入判定区分段": ("判定区間の設定を適用", "Load target segment"),
    "读取判定区分段": ("判定区間を読み込む", "Import target segments"),
    "移动片段": ("クリップを移動", "Move clip"),
    "放置音符": ("ノーツを配置", "Place notes"),
    "删除音符": ("ノーツを削除", "Delete notes"),
    "添加音符": ("ノーツを追加", "Add note"),
    "拖菱形移动整组，拖色条移动单条，拖右端调整该条时长。Alt 临时关闭吸附。": (
        "ひし形でグループを、バーで個別のエフェクトを移動。右端で長さを調整し、Alt でスナップを一時解除します。",
        "Drag a diamond to move the group, a bar to move one effect, or its right edge to resize it. Hold Alt to bypass snapping."),
    "保存音符与判定样式包": ("ノーツと判定のスタイルを保存", "Save note and target styles"),
    "保存音符与判定样式包…": ("ノーツと判定のスタイルを保存…", "Save note and target styles…"),
    "保存音符种类和判定点设置，稍后从文件菜单导入。": (
        "ノーツの種類と判定設定を保存し、ファイルメニューから読み込めます。",
        "Save note types and target settings for later import from the File menu."),
    "工程已保存。是否在同一文件夹保存音符种类和判定点设置？\n{name}": (
        "プロジェクトを保存しました。ノーツの種類と判定設定を同じフォルダーに保存しますか？\n{name}",
        "Project saved. Save note types and target settings in the same folder?\n{name}"),
    "覆盖样式包": ("スタイルパックを上書き", "Replace style pack"),
    "样式包已存在，是否覆盖？\n{path}": (
        "スタイルパックは既に存在します。上書きしますか？\n{path}", "This style pack already exists. Replace it?\n{path}"),
    "音量、试听速度和安全框仅本次有效，重启后恢复默认值。": (
        "音量、再生速度、セーフエリアは再起動時に初期値に戻ります。",
        "Volume, playback speed and safe area reset when you restart the app."),
    # 编辑、诊断、快捷键与控件提示
    "\n\n请在「导出」面板里换一个目录（例如「视频」或桌面）后重试。": (
        "\n\n「書き出し」で別のフォルダー（ビデオ、デスクトップなど）を選び、再試行してください。", "\n\nChoose a different folder in Export (such as Videos or Desktop) and try again."),
    "PNG 序列：每次在所选目录中新建独立的 frames 子目录，避免覆盖已有图片。": (
        "PNG 連番：既存の画像を上書きしないよう、毎回新しい frames サブフォルダーを作成します。", "PNG sequence: each export creates a separate frames subfolder to protect existing images."),
    "修改": ("変更", "Edit"),
    "修改特效参数": ("エフェクトの設定を変更", "Edit effect parameters"),
    "修改特效强度": ("エフェクトの強さを変更", "Change effect intensity"),
    "修改特效时长": ("エフェクトの長さを変更", "Change effect duration"),
    "全部恢复默认": ("すべて既定値に戻す", "Reset all to defaults"),
    "共 {n} 个状态，当前第 {i} 个；点击任意一行跳过去。": (
        "全 {n} 状態、現在は {i} 番目。行をクリックするとその状態に移動します。", "State {i} of {n}. Click a row to jump to that state."),
    "删除特效点": ("エフェクト点を削除", "Delete effect cue"),
    "功能": ("機能", "Command"),
    "包含的特效": ("含まれるエフェクト", "Effects in this cue"),
    "双击一行（或选中后点「修改」），然后按下新的组合键即可；录制时按 Esc 取消、按 Backspace 清除绑定。\n带 ⚠ 标记的是和其它命令撞键的，改完记得看一眼。": (
        "行をダブルクリックするか「変更」を選び、新しいキーの組み合わせを押してください。Esc で中止、Backspace で割り当てを解除します。\n⚠ は他のコマンドと重複するキーです。", "Double-click a row or select Edit, then press the new key combination. Esc cancels; Backspace clears the binding.\n⚠ marks shortcuts shared by multiple commands."),
    "只对 VP9 / VP8 / MP4 这类有损编码有效": (
        "VP9、VP8、MP4 などの非可逆圧縮でのみ有効", "Applies only to lossy encoding such as VP9, VP8 and MP4"),
    "只重置格式与画面参数，输出路径保留": (
        "形式と映像設定のみをリセットし、出力先は維持します", "Reset format and video settings only. Keep the output path."),
    "在播放头新建": ("再生位置に追加", "Add at playhead"),
    "导入失败": ("読み込み失敗", "Import failed"),
    "导入样式包": ("スタイルパックを読み込む", "Import style pack"),
    "导出已取消（已删除未完成的文件）": ("書き出しを中止しました（未完成のファイルは削除済み）", "Export cancelled. Incomplete files were removed."),
    "导出时按倍数放大再缩回，边缘更干净；3× 明显更慢": (
        "拡大描画後に縮小して輪郭を滑らかにします。3倍では処理に時間がかかります", "Render larger and scale down for smoother edges. 3× takes considerably longer."),
    "导出样式包": ("スタイルパックを書き出す", "Export style pack"),
    "已应用样式包：{name}": ("スタイルパックを適用：{name}", "Applied style pack: {name}"),
    "已新建特效点 @ {t:.2f}s": ("{t:.2f} 秒にエフェクト点を追加", "Added effect cue at {t:.2f}s"),
    "带透明通道：导入剪辑软件后直接叠在画面上": (
        "透過あり：編集ソフトで映像に直接重ねられます", "Alpha channel: overlay directly on the video in your editor"),
    "强度": ("強さ", "Intensity"),
    "当前外观已存为新工程默认值": ("現在の外観を新規プロジェクトの既定値にしました", "Saved appearance as the default for new projects"),
    "快捷键已保存": ("ショートカットを保存しました", "Shortcuts saved"),
    "快捷键已保存，但有 {n} 组撞键": ("保存しましたが、{n} 組のキーが重複しています", "Shortcuts saved with {n} conflicting combinations"),
    "快速（体积大）": ("高速（ファイル大）", "Fast (larger files)"),
    "恢复默认": ("既定値に戻す", "Restore defaults"),
    "我的样式": ("マイスタイル", "My style"),
    "打不开 {path}：{error}": ("{path} を開けません：{error}", "Cannot open {path}: {error}"),
    "按下新键…": ("新しいキーを押してください…", "Press a new key…"),
    "按键": ("キー", "Key"),
    "撞键：{pairs}": ("キーの重複：{pairs}", "Conflicts: {pairs}"),
    "新建特效点": ("エフェクト点を追加", "Add effect cue"),
    "无法写入输出位置": ("出力先に書き込めません", "Cannot write to output location"),
    "无透明通道：导入后把混合模式设为「滤色 / 变亮」去掉黑底": (
        "透過なし：編集ソフトでスクリーンまたは比較（明）を使うと黒背景を除去できます", "No alpha: use Screen or Lighten in your editor to remove the black background"),
    "时长": ("長さ", "Duration"),
    "时间": ("時刻", "Time"),
    "最后一个音符之后再多留一点，剪辑时不容易切断": (
        "最後のノーツの後に余白を付け、編集時の見切れを防ぎます", "Leave extra time after the last note so it is not cut off in editing"),
    "有 {n} 个媒体文件解码失败：{files}": (
        "{n} 個のメディアをデコードできませんでした：{files}", "Failed to decode {n} media files: {files}"),
    "未选中特效点（工程里共 {n} 个）。双击时间轴「特效轨」空白处新建。": (
        "エフェクト点が未選択です（全 {n} 点）。エフェクトトラックの空白をダブルクリックして追加できます。", "No cue selected ({n} in project). Double-click an empty area of the effects track to add one."),
    "样式包已保存：{name}": ("スタイルパックを保存：{name}", "Saved style pack: {name}"),
    "添加": ("追加", "Add"),
    "添加特效": ("エフェクトを追加", "Add effect"),
    "清除绑定": ("割り当て解除", "Clear binding"),
    "点一下就套用尺寸与帧率；帧率越高文件越大，卡点条一般 60fps 足够顺。": (
        "サイズとフレームレートを適用します。高いほどファイルが大きくなります。通常は 60 fps で十分滑らかです。", "Apply size and frame rate. Higher rates increase file size; 60 fps is usually smooth enough."),
    "特效只在「特效轨」上的特效点处触发；多条特效会叠加播放，导出视频时同样生效。": (
        "エフェクトトラック上の点で発動します。複数のエフェクトを重ねられ、書き出しにも反映されます。", "Effects trigger at cues on the effects track. Multiple effects can play together and are included in exports."),
    "特效点": ("エフェクト点", "Effect cue"),
    "特效点 #{i} @ {t:.2f}s · {n} 条特效": (
        "エフェクト点 #{i}・{t:.2f} 秒・{n} 個のエフェクト", "Cue #{i} at {t:.2f}s · Effects: {n}"),
    "特效轨": ("エフェクトトラック", "Effects track"),
    "特效轨：双击这里添加一个特效点": ("エフェクトトラック：ダブルクリックで点を追加", "Effects track: double-click to add a cue"),
    "移动特效点": ("エフェクト点を移動", "Move effect cue"),
    "移除": ("削除", "Remove"),
    "移除特效": ("エフェクトを削除", "Remove effect"),
    "编辑特效": ("エフェクトを編集", "Edit effect"),
    "自动保存失败：{error}": ("自動保存に失敗しました：{error}", "Autosave failed: {error}"),
    "自定义快捷键": ("ショートカットの設定", "Customize shortcuts"),
    "自定义快捷键…": ("ショートカットの設定…", "Customize shortcuts…"),
    "菜单命令": ("メニューコマンド", "Menu command"),
    "设置读写失败：{error}": ("設定の読み書きに失敗しました：{error}", "Cannot read or write settings: {error}"),
    "说明": ("説明", "Description"),
    "预计 {dur:.1f}s · {frames} 帧 · 约 {size:.0f} MB（{w}×{h}@{fps}fps，内容不同会有差异）": (
        "約 {dur:.1f} 秒・{frames} フレーム・約 {size:.0f} MB（{w}×{h}@{fps}fps、内容により変動）", "Est. {dur:.1f}s · {frames} frames · ~{size:.0f} MB ({w}×{h}@{fps}fps, varies by content)"),
    "频谱生成失败：{error}": ("スペクトログラム生成失敗：{error}", "Spectrogram failed: {error}"),
    "（未绑定）": ("（未割り当て）", "(Unassigned)"),
    "A/B/C 最高点": ("A/B/C の最高点", "Peak heights A/B/C"),
    "Beats 计数": ("拍数表示", "Beat counter"),
    "上一行": ("前の行", "Previous lane"),
    "下一行": ("次の行", "Next lane"),
    "位置": ("位置", "Position"),
    "全屏闪白": ("全画面白フラッシュ", "White flash"),
    "全选音符": ("すべてのノーツを選択", "Select all notes"),
    "分模式设置最高点": ("モード別に最高点を設定", "Set peak heights per mode"),
    "切分片段": ("クリップを分割", "Split clip"),
    "切换鼠标模式": ("マウスモードを切替", "Cycle mouse tools"),
    "删除": ("削除", "Delete"),
    "删除选中音符 / 片段": ("選択ノーツ／クリップを削除", "Delete selected notes or clip"),
    "判定点扩散": ("判定点から拡散", "Burst from target"),
    "前进": ("進む", "Seek forward"),
    "历史": ("履歴", "History"),
    "发光脉冲": ("発光パルス", "Glow pulse"),
    "变色渐入": ("色のフェードイン", "Color fade-in"),
    "另存为": ("名前を付けて保存", "Save as"),
    "后退": ("戻る", "Seek backward"),
    "向后复制一份": ("後ろに複製", "Duplicate forward"),
    "吸附开关": ("スナップ切替", "Toggle snapping"),
    "回到开头": ("先頭に戻る", "Go to start"),
    "回到开头（Home）": ("先頭に戻る（Home）", "Go to start (Home)"),
    "圆点膨胀时长": ("円の拡大時間", "Dot expansion duration"),
    "复制音符": ("ノーツをコピー", "Copy notes"),
    "媒体恢复失败": ("メディアの復元失敗", "Media recovery failed"),
    "存为新工程默认外观": ("新規プロジェクトの既定の外観に設定", "Save as default appearance"),
    "导入样式包（.rbarstyle）…": ("スタイルパックを読み込む（.rbarstyle）…", "Import style pack (.rbarstyle)…"),
    "导出样式包（.rbarstyle）…": ("スタイルパックを書き出す（.rbarstyle）…", "Export style pack (.rbarstyle)…"),
    "快捷预设": ("クイックプリセット", "Quick presets"),
    "打点": ("打点", "Tap note"),
    "拍 1": ("拍 1", "Beat 1"),
    "撤销（菜单项）": ("元に戻す（メニュー）", "Undo (menu)"),
    "播放 / 暂停": ("再生／一時停止", "Play / pause"),
    "放大": ("拡大", "Zoom in"),
    "放置音符模式": ("ノーツ配置モード", "Draw notes"),
    "整体放大时长": ("全体の拡大時間", "Overall expansion duration"),
    "无法插入": ("挿入できません", "Cannot insert"),
    "未选中音频片段": ("音声クリップ未選択", "No audio clip selected"),
    "框选区间模式": ("範囲選択モード", "Range selection"),
    "横向扫光": ("横方向の光の帯", "Horizontal sweep"),
    "正在准备媒体，请稍后播放": ("メディアを準備中です。しばらくお待ちください", "Preparing media. Please wait before playing."),
    "特效": ("エフェクト", "Effects"),
    "画面震动": ("画面の揺れ", "Screen shake"),
    "粘贴到这里": ("ここに貼り付け", "Paste here"),
    "粘贴音符": ("ノーツを貼り付け", "Paste notes"),
    "缩小": ("縮小", "Zoom out"),
    "缩放适应": ("全体を表示", "Zoom to fit"),
    "胶囊最高点": ("カプセルの最高点", "Capsule peak height"),
    "胶囊膨胀时长": ("カプセルの拡大時間", "Capsule expansion duration"),
    "设置循环 A / B": ("A/B ループを設定", "Set A/B loop"),
    "跳到选中段起点": ("選択区間の先頭に移動", "Jump to selected segment start"),
    "选中音符上移一行": ("選択ノーツを 1 行上へ", "Move selected notes up one lane"),
    "选中音符下移一行": ("選択ノーツを 1 行下へ", "Move selected notes down one lane"),
    "选中音符向右微调": ("選択ノーツを少し右へ", "Nudge selected notes right"),
    "选中音符向左微调": ("選択ノーツを少し左へ", "Nudge selected notes left"),
    "选择 / 拖拽模式": ("選択／ドラッグモード", "Select / drag"),
    "重做（菜单项）": ("やり直し（メニュー）", "Redo (menu)"),
    "镜像选中区间": ("選択範囲を反転", "Mirror selection"),
    "音符 0": ("ノーツ 0", "Notes 0"),
    "A：圆点膨胀的整段时长（命中前一半渐大、命中后一半渐小）": (
        "A：円が拡大して戻るまでの時間。判定の前後に半分ずつ配分", "A: total dot pulse duration, split evenly before and after impact"),
    "B：抖动持续多久（从命中开始衰减到 0）": ("B：判定後、揺れが収まるまでの時間", "B: time for shake to fade after impact"),
    "B：抖动的频率，越低越晃、越高越碎": (
        "B：揺れの周波数。低いとゆっくり、高いと細かく揺れます", "B: shake frequency. Lower values sway; higher values vibrate faster."),
    "B：整体放大的整段时长（命中前一半渐大、命中后一半渐小）": (
        "B：全体の拡大と縮小の時間。判定の前後に半分ずつ配分", "B: total zoom pulse duration, split evenly before and after impact"),
    "一个节拍内「上升」占的比例，剩下的是下落段": (
        "1 拍のうち上昇に使う割合。残りは下降時間です", "Fraction of each beat spent rising. The remainder is spent falling."),
    "两端圆点的常态半径（相对条高）；嫌小就调大": (
        "両端の円の半径（バーの高さに対する比率）", "Resting radius of both dots relative to bar height"),
    "仅哑铃判定点生效：这类音符命中时，长条下沉到浅处还是深处、以及用哪种命中反馈动画。默认按尺寸给建议，可手动指定。": (
        "ダンベル専用。ノーツごとに沈み込みの深さと反応を選べます。サイズ別の推奨値を変更できます。", "Dumbbell only: choose dip depth and hit feedback for this note type, overriding the size-based suggestion."),
    "以左边输入的时间为界，把所在的段一分为二（两段先沿用同一套配置）": (
        "左の時刻で区間を分割します。両方に同じ設定を引き継ぎます", "Split the segment at the time on the left. Both parts inherit its settings."),
    "光晕半径 = 判定菱形半径 × 该倍率": ("光彩の半径＝判定ひし形の半径×倍率", "Glow radius = target diamond radius × multiplier"),
    "关闭时只显示当前判定区样式相关的选项，避免误调无关参数": (
        "オフにすると現在の判定スタイルの設定だけを表示します", "Turn off to show only settings for the current target style"),
    "切分点的目标时间；可以直接输入或点「取播放头」": (
        "分割位置を入力するか、再生位置を取得してください", "Enter the split time or use the playhead position"),
    "判定菱形描边宽度（× 半径；0 = 无描边）": (
        "ひし形の輪郭幅（半径に対する倍率、0 で非表示）", "Diamond outline width relative to radius; 0 hides it"),
    "判定菱形整体透明度": ("判定ひし形全体の不透明度", "Overall target diamond opacity"),
    "动画 A（浅）：胶囊最低点 = 中轴往下多少倍半长；1.0 正好到下圆点": (
        "A（浅い）：中心軸からの下降量。1.0 で下の円に到達", "A (shallow): dip below the axis in half-lengths. 1.0 reaches the lower dot."),
    "动画 A：命中瞬间两侧圆点的膨胀倍率": ("A：判定時の両端の円の拡大倍率", "A: dot growth factor at impact"),
    "动画 B（深）：胶囊最低点；>1 表示穿过下圆点": (
        "B（深い）：最低点。1 より大きいと下の円を超えます", "B (deep): values above 1 move past the lower dot"),
    "动画 B：命中瞬间整体的放大倍率": ("B：判定時の全体の拡大倍率", "B: overall zoom factor at impact"),
    "动画 B：命中瞬间的抖动幅度（相对条高）": (
        "B：判定時の揺れ幅（バーの高さに対する比率）", "B: shake amplitude relative to bar height at impact"),
    "动画 C（微）：只轻轻下压一点，命中时没有任何特效": (
        "C（微小）：軽く沈むだけで判定時の追加効果はありません", "C (subtle): a small dip with no extra hit effect"),
    "勾选后判定菱形画在横向中轴线之前，中轴线会盖在菱形上方；只在「菱形」判定区样式下生效": (
        "ひし形モードで中心線をひし形より手前に描画します", "Draw the axis over the diamond in diamond mode only"),
    "勾选时描边用各音符类型自己的描边色，忽略上面的颜色": (
        "有効にすると上の色ではなく、各ノーツ固有の輪郭色を使用します", "Use each note type’s outline color instead of the color above"),
    "叠在判定菱形之上、音符之下的小菱形（无描边）": (
        "判定ひし形の上、ノーツの下に輪郭のない小型ひし形を表示", "Small borderless diamond above the target and below the notes"),
    "只影响 Beats 数值；没分段时三种都一样": (
        "拍数の値にのみ適用。区間がなければ 3 モードとも同じです", "Affects the beat count only. Without segments all three modes are equivalent."),
    "命中到底部时胶囊自身的轻微膨胀倍率": ("カプセルが最低点に達したときの拡大倍率", "Capsule growth factor at the bottom of its motion"),
    "命中前多久开始向该 Beat 的颜色渐变": (
        "判定の何秒前からノーツの色に変化し始めるか", "How long before impact to start blending into the note color"),
    "哑铃与胶囊的描边颜色": ("ダンベルとカプセルの輪郭色", "Outline color for the dumbbell and capsule"),
    "哑铃式：上下两个圆点 + 竖杆 + 一根随 Beat 上下滑动的长条，到达最低点时正好是 Beat 命中判定区的瞬间": (
        "上下の円と縦棒の間をカプセルが拍に合わせて動き、最低点で判定します", "Two dots joined by a rod. The capsule moves with the beat and reaches the bottom on impact."),
    "哑铃整体大小：圆点、胶囊、杆宽、长度一起缩放": (
        "円、カプセル、棒の幅と長さをまとめて拡大縮小します", "Scale the dots, capsule, rod width and length together"),
    "哑铃本体的常驻颜色（命中时会按音符颜色短暂染色）": (
        "通常のダンベル色。判定時は一時的にノーツ色になります", "Base dumbbell color, briefly tinted by the note at impact"),
    "哑铃长度：中轴到上下圆点的距离（相对条高）；始终以 Beat 中轴上下对称": (
        "中心軸から各円までの距離。バーの高さに対して上下対称に指定します", "Distance from the center axis to each dot, relative to bar height and symmetric about the axis"),
    "字号，相对节奏条高度": ("バーの高さに対する文字サイズ", "Font size relative to bar height"),
    "开启后显示成 \"Phase 2   BEAT 12\"": (
        "「Phase 2   BEAT 12」のように表示します", "Show the phase, for example “Phase 2   BEAT 12”"),
    "把下面这些判定区参数复制进选中的段落": ("下の判定設定を選択中の区間にコピーします", "Copy these target settings into the selected segment"),
    "把当前外观保存为今后新建工程的初始外观（不影响已有工程）": (
        "新規プロジェクトの既定の外観にします。既存のプロジェクトは変わりません", "Use this appearance for new projects without changing existing ones"),
    "把选中段落的参数载入面板，方便继续编辑": (
        "選択した区間の設定をパネルに読み込んで編集します", "Load the selected segment’s settings into the panel for editing"),
    "描边宽度倍率，0 = 不描边": ("輪郭幅の倍率。0 で非表示", "Outline width multiplier; 0 hides it"),
    "描边宽度；0 = 不描边": ("輪郭の幅。0 で非表示", "Outline width; 0 hides it"),
    "描边透明度": ("輪郭の不透明度", "Outline opacity"),
    "整段过渡时长（边界前后各一半）": ("境界の前後に半分ずつ配分する切替時間", "Total transition time, split evenly across the boundary"),
    "显示在角落的自由输入文字": ("隅に表示する任意の文字列", "Custom text displayed in a corner"),
    "横向位置（0=最左，1=最右；文字以该点为锚）": ("文字の基準点の横位置（0＝左端、1＝右端）", "Horizontal anchor of the text: 0 left, 1 right"),
    "灰块描边宽度 = 音符描边宽度 × 该倍率（0 = 无描边）": (
        "残像の輪郭幅＝ノーツの輪郭幅×倍率（0 で非表示）", "Ghost outline width = note outline width × multiplier; 0 hides it"),
    "相对判定菱形半径；0 = 不显示": ("判定ひし形の半径に対する比率。0 で非表示", "Relative to target diamond radius; 0 hides it"),
    "离开空闲：从最高点落向下一拍的时间（想「快速落下」就调小）": (
        "待機位置から次の拍へ下降する時間。短いほど速く落ちます", "Time to drop from idle to the next beat. Lower values drop faster."),
    "第 1 拍（beat 0）在时间轴上的位置；只作用于当前选中的音频片段": (
        "選択中の音声クリップの第 1 拍（beat 0）の時間軸上の位置", "Timeline position of the first beat (beat 0) for the selected audio clip only"),
    "纵向位置（0=最上，1=最下）": ("縦位置（0＝上端、1＝下端）", "Vertical position: 0 top, 1 bottom"),
    "线宽，相对条高": ("バーの高さに対する線幅", "Line width relative to bar height"),
    "缓入缓出的强度：0 = 等同于匀速，1 = 最明显的减速": (
        "イージングの強さ。0 は等速、1 は最も強い減速", "Easing strength: 0 for constant speed, 1 for maximum slowdown"),
    "胶囊在两端的速度曲线；最低点就是命中点": (
        "両端でのカプセルの速度曲線。最低点で判定します", "Capsule speed curve at each end. The lowest point is the hit position."),
    "胶囊常态最高点（也是空闲停留位置），相对半个哑铃长度": (
        "カプセルの通常の最高点兼待機位置。ダンベルの半分の長さを基準に指定します", "Resting capsule peak and idle position, relative to half the dumbbell length"),
    "胶囊膨胀的整段时长（命中前一半渐大、命中后一半渐小）": (
        "カプセルの拡大と縮小の合計時間。判定の前後に半分ずつ配分", "Total capsule pulse duration, split evenly before and after impact"),
    "距下一颗 Beat 超过这么久时，长条停止往复、静止在最高点": (
        "次の拍までの間隔がこの値を超えると、最高点で待機します", "Pause at the peak if the next beat is farther away than this interval"),
    "边框粗细，相对进度条高度": ("進捗バーの高さに対する枠線の太さ", "Border width relative to progress bar height"),
    "过了判定点之后的速度倍率；1 = 与判定点前一致，越大越快离场": (
        "判定後の速度倍率。1 は判定前と同じで、値が大きいほど速く退場します", "Speed multiplier after crossing the target. 1 keeps the approach speed; higher exits faster."),
    "进入空闲：从最低点缓慢升回最高点的时间（想「慢慢升」就调大）": (
        "最低点から待機位置まで上昇する時間。長いほどゆっくり上がります", "Time to rise from the lowest point to idle. Larger values rise more slowly."),
    "音符 / 水印 / 计数字号的整体缩放基准。调「条带尺寸」只换画布，不会把 Beat 和字体一起放大；要让内容 visibly 更大，用这个滑杆。": (
        "ノーツ、透かし、カウンターの表示倍率。バーのサイズ変更はキャンバスだけに適用されます", "Scale notes, watermark and counter together. Bar dimensions change the canvas, not the content."),
    "没有可用的音视频轨道。": ("再生できる音声または映像トラックがありません。", "No usable audio or video tracks."),
    "插入点位于片段内部，请先切分片段或选择片段边界。": (
        "クリップ内には挿入できません。先に分割するか、境界を選択してください。", "Split the clip first or select a clip boundary."),
    "没找到 {name}，请在「设置」标签里指定路径。": (
        "{name} が見つかりません。「設定」でパスを指定してください。", "Cannot find {name}. Set its path in Settings."),
    "选择 {name}": ("{name} を選択", "Select {name}"),
    "正在导入：{name} …": ("読み込み中：{name} …", "Importing {name} …"),
    "已{mode}：{name}（{duration:.1f}s，{kind}）　时间轴共 {n} 段 / {total:.1f}s": (
        "{mode}：{name}（{duration:.1f} 秒、{kind}）　全 {n} クリップ / {total:.1f} 秒", "{mode}: {name} ({duration:.1f}s, {kind}) · {n} clips / {total:.1f}s"),
    "　保留了 {n} 个未绑定音符": ("　未割り当てのノーツを {n} 個保持しました", " · Kept {n} unbound notes"),
    "替换并载入": ("置換して読み込み", "Replaced and loaded"),
    "视频+分离音频": ("動画と分離音声", "Video + separate audio"),
    "视频（无声）": ("動画（音声なし）", "Video (silent)"),
    "初始状态": ("初期状態", "Initial state"),
    "恢复自动保存": ("自動保存から復元", "Restore autosave"),
}


def current_language() -> str:
    return _LANG


def set_language(code: str) -> None:
    global _LANG
    _LANG = code if code in ("zh", "ja", "en") else "zh"


def tr(text: str) -> str:
    """把中文原文翻成当前语言（找不到就原样返回）。"""
    if _LANG == "zh" or not text:
        return text
    hit = _TABLE.get(text)
    if hit is None:
        return text
    return hit[1] if _LANG == "en" else hit[0]


def trf(template: str, **kw) -> str:
    """先翻译模板再套参数（模板里的占位符用 {name}）。"""
    return tr(template).format(**kw)


# ------------------------------------------------------------------ 控件树翻译
# Some controls are constructed with tr() when starting in English or Japanese.
# Remember the original key, not the already translated label, on the first pass.
_SOURCE = {(lang, value): key for key, translations in _TABLE.items()
           for lang, value in zip(("ja", "en"), translations)}


def _source(current: str) -> str:
    return current if current in _TABLE else _SOURCE.get((_LANG, current), current)


def _remember(obj, name: str, current: str) -> str:
    key = "_zh_" + name
    orig = obj.property(key)
    if not isinstance(orig, str) or current not in (orig, *_TABLE.get(orig, ())):
        orig = _source(current)
        obj.setProperty(key, orig)
    return orig


def _set(obj, getter, setter) -> None:
    try:
        cur = getter()
    except Exception:
        return
    if not isinstance(cur, str) or not cur:
        return
    orig = _remember(obj, getter.__name__, cur)
    new = tr(orig)
    if new != cur:
        try:
            setter(new)
        except Exception as exc:
            logging.debug("控件翻译失败：%s", exc)


def translate_tree(root) -> None:
    """把一棵界面（窗口/对话框/菜单）里的文案全部按当前语言刷新。"""
    if root is None:
        return
    widgets = [root] + list(root.findChildren(QWidget))
    for w in widgets:
        if isinstance(w, QGroupBox):
            _set(w, w.title, w.setTitle)
        elif isinstance(w, (QLabel, QAbstractButton)):
            _set(w, w.text, w.setText)
        _set(w, w.windowTitle, w.setWindowTitle)
        _set(w, w.toolTip, w.setToolTip)
        _set(w, w.statusTip, w.setStatusTip)
        if isinstance(w, QLineEdit):
            _set(w, w.placeholderText, w.setPlaceholderText)
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                cur = w.itemText(i)
                orig = w.itemData(i, Qt.UserRole + 7)
                if not isinstance(orig, str) or not orig:
                    orig = _source(cur)
                    w.setItemData(i, orig, Qt.UserRole + 7)
                new = tr(orig)
                if new != cur:
                    w.setItemText(i, new)
        if isinstance(w, QListWidget):
            for i in range(w.count()):
                it = w.item(i)
                cur = it.text()
                orig = it.data(Qt.UserRole + 7)
                if not isinstance(orig, str) or not orig:
                    orig = _source(cur)
                    it.setData(Qt.UserRole + 7, orig)
                new = tr(orig)
                if new != cur:
                    it.setText(new)
        if isinstance(w, QTabWidget):
            for i in range(w.count()):
                cur = w.tabText(i)
                orig = _remember(w.widget(i), "tabText", cur)
                new = tr(orig)
                if new != cur:
                    w.setTabText(i, new)
        if isinstance(w, QTableWidget):
            for i in range(w.columnCount()):
                it = w.horizontalHeaderItem(i)
                if it is None:
                    continue
                cur = it.text()
                orig = it.data(Qt.UserRole + 7)
                if not isinstance(orig, str) or not orig:
                    orig = _source(cur)
                    it.setData(Qt.UserRole + 7, orig)
                new = tr(orig)
                if new != cur:
                    it.setText(new)
    for act in root.findChildren(QAction):
        _set(act, act.text, act.setText)
        _set(act, act.toolTip, act.setToolTip)
        _set(act, act.statusTip, act.setStatusTip)
