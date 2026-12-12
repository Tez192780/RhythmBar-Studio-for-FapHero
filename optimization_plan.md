# RhythmBar Studio — 代码分析与优化方案

> 文档生成日期：2026-12-12  
> 分析范围：`rbar/` 全部源文件  
> 状态：**待实施**（收到指令后开始修改）

---

## 目录

1. [工程文件保存逻辑优化](#1-工程文件保存逻辑优化)
2. [配置文件 / 工程文件职责分离](#2-配置文件--工程文件职责分离)
3. [皮肤图像嵌入工程文件](#3-皮肤图像嵌入工程文件)
4. [视频预览帧率问题](#4-视频预览帧率问题)
5. [其他优化项](#5-其他优化项)

---

## 1. 工程文件保存逻辑优化

### 1.1 保存不是原子操作 — 断电/崩溃会损坏工程文件

**位置**：[rbar/model.py:561](../rbar/model.py)

**现状**：`Project.save()` 直接 `open(path, "w")` 写入，中途进程终止即得到半截 JSON，文件彻底损坏。`AppSettings._save_file()` 已经用了"写临时文件 → `os.replace()`"的原子写法，工程保存却没有跟上。

```python
# 现在（有损坏风险）
with open(path, "w", encoding="utf-8") as f:
    json.dump(d, f, ensure_ascii=False, indent=1)

# 应改为
tmp = path + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(d, f, ensure_ascii=False, indent=2)
os.replace(tmp, path)
```

### 1.2 自动保存文件名套娃 — 每次在上一次的名字上再追加后缀

**位置**：[rbar/ui/mainwindow.py:1986](../rbar/ui/mainwindow.py)

`_autosave_path(path)` 直接返回 `path + ".autosave.rbarproj"`，没有检查 `path` 本身是否已经是自动保存文件。如果用户打开了一个 `.autosave.rbarproj` 文件（或 `self.doc.project.path` 因某种原因指向了自动保存文件），下一次自动保存就产生 `.autosave.rbarproj.autosave.rbarproj`，无限嵌套。

**修复**：在 `_autosave()` 里先剥离路径末尾所有 `.autosave.rbarproj` 后缀，只用原始工程路径计算自动保存路径：

```python
@staticmethod
def _canonical_project_path(path: str) -> str:
    """剥离自动保存后缀，返回原始工程路径，防止套娃。"""
    p = os.path.abspath(path)
    suffix = ".autosave" + PROJECT_EXT
    while p.lower().endswith(suffix.lower()):
        p = p[:-len(suffix)]
    return p
```

### 1.3 自动保存没有脏检查

**位置**：[rbar/ui/mainwindow.py:2036](../rbar/ui/mainwindow.py)

**现状**：`_autosave()` 在定时器触发时无条件写文件，即使工程自上次自动保存后没有任何改动，每次也仍会启动写盘。应加 `if not self.doc.dirty: return` 保护。

### 1.3 `ExportSettings.output`（绝对输出路径）被写进工程文件

**位置**：[rbar/model.py:303](../rbar/model.py)，[rbar/model.py:561](../rbar/model.py)

**现状**：`ExportSettings.to_dict()` 用的是 `asdict(self)`，会把 `output`（机器绝对路径）一并写入 `.rbarproj`。把工程发给别人，对方打开后导出路径直接指向你本机的某个目录。

**修复**：`Project.save()` 时把 `export.output` 置空后再序列化（和已经对 `clips[*].path` 做相对路径转换的处理一致），或在 `to_dict()` 里单独排除。

### 1.4 `indent=1` 非标准，产生可读性差的 JSON

**位置**：[rbar/model.py:572](../rbar/model.py)

`json.dump(..., indent=1)` 比 `indent=2` 节省的空间可忽略，却让手动查看/编辑工程文件非常难读。建议统一改成 `indent=2`，与 `rbar_settings.json` 一致。

---

## 2. 配置文件 / 工程文件职责分离

### 当前状况

| 存储位置 | 现在存了什么 |
|---|---|
| `rbar_settings.json` | ffmpeg路径、音量、延迟、语言、更新状态、最近文件、`theme`（完整外观字典）、`export`（`CONFIG_EXPORT_KEYS` 子集） |
| `.rbarproj` | `chart`、`render`、`theme`、`export`（全量包括output路径）、`clips` |

### 2.1 应固化到配置文件（不随工程变）

以下字段是**用户偏好/设备偏好**，不是工程内容，应只存配置文件、新建工程时读取为默认值，不写进工程文件：

| 字段 | 位置 | 原因 |
|---|---|---|
| `export.fmt` | `ExportSettings` | 用户习惯的输出格式，与工程内容无关 |
| `export.fps` | `ExportSettings` | 同上 |
| `export.supersample` | `ExportSettings` | 质量偏好 |
| `export.quality` | `ExportSettings` | 质量偏好 |
| `export.open_after` | `ExportSettings` | UI行为偏好 |
| `export.bar_valign` | `ExportSettings` | 通常每个用户固定一个值 |
| `render.width`/`height` | `RenderSettings` | 目标分辨率，通常每个项目组固定 |

**目前 `CONFIG_EXPORT_KEYS` 已经定义了这个子集**（mainwindow.py:77），但工程保存时仍用 `asdict(self)` 全量写出。需要在 `Project.save()` 里把 `export` 中属于配置层的字段按需写入或在加载时把工程文件里的这些字段忽略/降权。

### 2.2 应只存工程文件（不写配置）

| 字段 | 原因 |
|---|---|
| `export.output` | 本机路径，工程文件中存相对路径或不存 |
| `export.range_mode` / `t_start` / `t_end` | 是针对这个工程内容的导出范围 |
| `export.padding_ms` | 片尾留白，属于谱面创作决策 |
| `export.background` / `bg_color` | 属于外观，可以考虑并入 theme |
| 完整 `theme` | 创作风格，100% 属于工程 |
| 完整 `render`（approach_s、flow 等） | 渲染参数直接决定视觉效果，属于工程 |

### 2.3 `theme` 在配置文件中的角色应明确

`AppSettings.theme` 存的是"新建工程时的默认外观"。这个语义是对的，但每次修改外观都会调 `_capture_project_defaults()` 把当前工程外观覆盖到设置里（mainwindow.py:619-625），导致所有后续新工程都继承你最后一次在某工程里调的外观。这个行为应该是**用户明确选择"存为默认外观"**时才触发，而不是每次改动都自动覆盖。建议：

- 移除 `_on_style_changed()` 里的自动 `_capture_project_defaults()` 调用
- 在"外观"面板加一个"存为默认外观"按钮

---

## 3. 皮肤图像嵌入工程文件

### 现状

**位置**：[rbar/theme.py:33](../rbar/theme.py)，[rbar/settings.py:36](../rbar/settings.py)

`NoteStyle.image` 和 `JudgeStyle.image` 存储的是**本机文件路径字符串**（从 `skins_dir()` 下取的绝对路径）。工程文件只记路径，不记图像本身。

**问题**：
1. 把 `.rbarproj` 发给别人，皮肤全部失效（路径不存在）
2. 把工程移动到另一台电脑或换了系统用户名，皮肤失效
3. `skins_dir()` 返回的路径与 `_config_dir()` 绑定，而 `_config_dir()` 在非 macOS 下返回 `os.getcwd()`，配置文件实际目录随启动位置变化

### 方案

**嵌入方式**（推荐）：保存工程时，读取 `NoteStyle.image` 指向的文件，以 base64 编码嵌入工程字典；加载时若字段是 base64 数据则解码写到临时目录或直接在内存解码为 `QPixmap`。

```python
# to_dict() 里
import base64, os
def _embed_image(path: str) -> str:
    """返回 'data:image/png;base64,...' 或原路径（文件不存在时）。"""
    if not path or path.startswith("data:"):
        return path
    try:
        with open(path, "rb") as f:
            return "data:image/png;base64," + base64.b64encode(f.read()).decode()
    except OSError:
        return path
```

加载时检测 `image` 字段是否以 `"data:"` 开头，是则解码到内存 `QImage`，否则按原路径加载（向后兼容）。

**工程文件大小影响**：一张 256×256 PNG 皮肤大约 20–80 KB，base64 后约 27–110 KB 文本。几个皮肤合计不到 500 KB，对 JSON 大小影响可接受。

---

## 4. 视频预览帧率问题

### 4.1 胶片条帧率：函数默认值与主窗口常量不一致

**位置**：[rbar/video.py:148](../rbar/video.py)，[rbar/ui/mainwindow.py:73](../rbar/ui/mainwindow.py)

`extract_filmstrip()` 的参数默认值是 `target_fps=4.0`，主窗口定义了 `FILMSTRIP_FPS = 12.0` 并传入。这没有问题——但 `video.py` 的默认值若被其他调用方（devtools、测试脚本）不传参调用，仍会得到 4fps 胶片条。建议把函数默认值改为 `12.0` 与常量同步，或把常量引用进去。

### 4.2 `RefFrameWidget` 的 key 分辨率与胶片条步长不匹配

**位置**：[rbar/ui/preview.py:288](../rbar/ui/preview.py)

```python
key = int(self.t_ms // 40)   # 40ms = 25fps 粒度
```

胶片条在 12fps 下步长约 83ms，但精确帧定时器的 key 以 40ms 为槽。暂停后轻微拖动时间（即便没跨胶片帧），key 仍会变化，重启 320ms 单次定时器，造成取帧请求比必要的频繁。建议把 key 步长与胶片条实际步长对齐：

```python
# 用胶片条自己的步长做 key，避免不必要的精确帧请求
step = int(fs.step_ms) if fs is not None and fs.step_ms > 0 else 83
key = int(self.t_ms // step)
```

### 4.3 PreviewWidget（节奏条预览）每 16ms 无条件全量重绘

**位置**：[rbar/ui/preview.py:71](../rbar/ui/preview.py)，[rbar/ui/mainwindow.py:139](../rbar/ui/mainwindow.py)

主窗口的 `_timer` 以 16ms（≈60fps）触发 `_tick()`，每 tick 都对预览条调 `set_position()` → `update()` → `paintEvent()`，全量执行一次软件渲染（`BarRenderer.render()`）。

**问题**：暂停状态下时间不变，但预览仍以 60fps 在重绘，白白消耗 CPU。

**修复**：在 `set_position()` 里比较新旧时间，时间没变就跳过 `update()`；或者在 `_tick()` 里只在播放中、或时间/工程实际发生变化时才推送位置到预览：

```python
def set_position(self, ms: float) -> None:
    if abs(ms - self.t_ms) < 0.5:   # 0.5ms 内不重绘
        return
    self.t_ms = float(ms)
    self.update()
```

### 4.4 精确取帧每次都启动新的 ffmpeg 子进程

**位置**：[rbar/video.py:218](../rbar/video.py)，[rbar/ui/preview.py:309](../rbar/ui/preview.py)

`decode_frame()` 通过 `subprocess.run()` 启动一个 ffmpeg 进程取单帧，有 50–200ms 的进程启动开销。当用户快速拖动时间轴时，会排队多个取帧任务。

**现有保护**：`_busy` 标志让当前有任务时跳过新请求——这已经是合理的防抖。可以进一步：
- 取帧完成后检查"当前位置是否已经偏移"，如果偏了就立刻再取一次当前位置，而不是等用户再次停止
- 把精确帧缓存的驱逐策略从"丢最旧 20 条"改为"保留以当前位置为中心的 ±N 秒范围内的帧"，使来回擦洗时命中率更高

---

## 5. 其他优化项

### 5.1 `os.getcwd()` 作为配置目录 — 路径不稳定

**位置**：[rbar/settings.py:18](../rbar/settings.py)

`_config_dir()` 在非 macOS 下返回 `os.getcwd()`。用快捷方式、从不同目录启动，配置文件就会出现在不同地方，导致设置丢失或出现多份。

**修复**：Windows 下改用 `%APPDATA%\RhythmBarStudio\`，Linux/其他改用 `~/.config/RhythmBarStudio/`：

```python
def _config_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        d = os.path.join(base, "RhythmBarStudio")
    elif sys.platform == "darwin" and getattr(sys, "frozen", False):
        d = os.path.join(os.path.expanduser("~"), "Library", "Application Support", APP)
    else:
        d = os.path.join(os.path.expanduser("~"), ".config", "RhythmBarStudio")
    os.makedirs(d, exist_ok=True)
    return d
```

### 5.2 双写 QSettings + JSON — QSettings 是冗余的历史遗留

**位置**：[rbar/settings.py:192](../rbar/settings.py)

`AppSettings.save()` 同时写 QSettings（Windows 注册表）和 JSON 文件，`__init__` 先读 QSettings 再让 JSON 覆盖。QSettings 只剩 `geometry`（窗口几何）还没有迁移到 JSON。建议：
- 把 `geometry` 也存进 JSON（`bytes` → base64 字符串）
- 完全去掉 QSettings，减少一个存储层

### 5.3 撤销栈存了冗余数据

**位置**：[rbar/model.py:596](../rbar/model.py)

`UndoStack` 每步存 `(label, before, after)` 两份深拷贝，第 N 步的 `after` 与第 N+1 步的 `before` 完全相同，内存浪费一倍。可改为只存 `before` 快照链：

```python
# 每步只存 before，after 从下一步的 before 取
self._undo: list[tuple[str, dict]] = []  # (label, before_snapshot)
```

150 步上限 × 一份谱面快照，内存减半。对于音符数量较多的工程（1000+ 音符）这个差距是可感知的。

### 5.4 `Chart.add()` 每次添加一个音符都调 `sort()`

**位置**：[rbar/model.py:72](../rbar/model.py)

```python
def add(self, note: Note) -> Note:
    self.notes.append(note)
    self.sort()   # O(n log n)，批量添加时每次都调
    return note
```

批量打点（区间填充）每添一个音符就全排序一次，整体复杂度 O(n² log n)。`add_many()` 已经存在，调用方应优先使用它。在 `add()` 内部可用 `bisect.insort` 替代 `sort()`，把单次插入降到 O(n)。

### 5.5 自动保存无脏检查，始终写盘

**位置**：[rbar/ui/mainwindow.py:2036](../rbar/ui/mainwindow.py)

`_autosave()` 没有检查 `self.doc.dirty`，每隔自动保存间隔就无条件写文件。对未改动的工程也会写盘，徒增 I/O。

```python
def _autosave(self) -> None:
    if not self.doc.dirty:   # 加这一行
        return
    ...
```

### 5.6 `Filmstrip._qimages` 缓存驱逐策略粗暴

**位置**：[rbar/video.py:126](../rbar/video.py)

```python
if len(self._qimages) > 4000:
    self._qimages.clear()   # 一次清光
```

超出阈值时清空全部缓存，立刻触发下一次访问的全量重建。应改为 LRU 或简单地删除距当前位置最远的一半，保留"最近访问"的帧：

```python
if len(self._qimages) > 4000:
    # 保留最新 2000 个索引
    keys = sorted(self._qimages.keys())
    for k in keys[:2000]:
        del self._qimages[k]
```

### 5.7 外观/导出改动立即覆盖"默认主题"设置

**位置**：[rbar/ui/mainwindow.py:619](../rbar/ui/mainwindow.py)

`_capture_project_defaults()` 在每次外观变化后都把当前工程的 theme 写进 `rbar_settings.json`，让之后**所有新工程都继承当前工程的外观**。这个行为对多项目用户来说是意外副作用。

**建议**：只在用户明确点击"设为新工程默认外观"按钮时调用，取消自动触发。

### 5.8 `_on_style_changed` 在 UI 未就绪时也会触发

**位置**：[rbar/ui/mainwindow.py:613](../rbar/ui/mainwindow.py)

`if not getattr(self, "_ui_ready", False): return` 的保护已经存在，但写法依赖 `getattr` 而不是明确的类属性初始化（`self._ui_ready = False` 在 `__init__` 里确实有）。这没有 bug，但 `_schedule_config_save` 在 `_ui_ready=False` 路径下被跳过，导致某些初始化期间的合理状态变化不会被持久化——需要确认这是有意为之。

### 5.9 `probe_video` / `probe_audio_stream` 丢弃了 stderr

**位置**：[rbar/video.py:38](../rbar/video.py)

```python
out = subprocess.run([fp, ...], capture_output=True, ...).stdout
```

`capture_output=True` 会收集 stderr，但当前代码直接丢弃。ffprobe 对损坏/不兼容文件的错误信息也被丢弃，只能看到空返回。建议在 `except Exception` 里或调用后把 stderr 记录到日志，便于排查"为什么这个视频识别不出来"。

### 5.10 `_drain` 线程每次取帧都新建，无生命周期管理

**位置**：[rbar/video.py:174](../rbar/video.py)

每次 `extract_filmstrip()` 都创建一个 daemon 线程用来抽排 stderr，线程对象没有被持有，靠 daemon 属性在进程退出时自动终止。如果 `extract_filmstrip` 被快速多次调用（如用户快速换视频），会短暂积累多个 drain 线程。可改用 `threading.Thread` 配合 `join(timeout=0)` 检查或复用同一个 stderr 收集方式。

---

## 优先级汇总

| # | 问题 | 严重性 | 实施难度 |
|---|---|---|---|
| 1.1 | 工程保存非原子（可损坏文件） | 🔴 高 | 低 |
| 3 | 皮肤图像未嵌入工程 | 🔴 高 | 中 |
| 2.1/2.2 | 配置/工程字段分离 | 🟡 中 | 中 |
| 1.3 | output路径写入工程文件 | 🟡 中 | 低 |
| 5.1 | 配置目录不稳定 | 🟡 中 | 低 |
| 4.3 | 预览条暂停时仍60fps重绘 | 🟡 中 | 低 |
| 4.2 | 精确帧key粒度不合理 | 🟢 低 | 低 |
| 5.3 | 撤销栈内存冗余 | 🟢 低 | 中 |
| 5.4 | Chart.add()每次sort | 🟢 低 | 低 |
| 1.2/5.5 | 自动保存无脏检查 | 🟢 低 | 低 |
| 5.2 | QSettings双写冗余 | 🟢 低 | 中 |
| 5.7 | 外观改动自动覆盖默认主题 | 🟢 低 | 低 |
| 1.4 | indent=1 → indent=2 | 🟢 低 | 低 |
| 5.6 | 帧缓存清空策略粗暴 | 🟢 低 | 低 |
| 4.1 | 函数默认fps=4与常量不一致 | 🟢 低 | 低 |
| 5.9 | ffprobe stderr被丢弃 | 🟢 低 | 低 |
