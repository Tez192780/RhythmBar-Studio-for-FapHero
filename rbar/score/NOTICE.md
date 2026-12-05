# 第三方代码署名 · BeatBar Difficulty Scorer

`rbar/score/` 下的评分引擎是从独立工具 **BeatBar Difficulty Scorer v0.10** 移植而来：

- 上游位置（本工作区）：`BeatBarScore/beatbar_score/`
- 移植文件：`model.py`（逐行移植）、`data.py`、`card.py`、`i18n.py`（文案）
- 移植原则：**不改常数、不改语义**，以保证同一个作品在本程序与独立工具中得到完全相同的分数；
  由 `devtools/test_score.py` 逐指标对拍（S / S_peak / R60 / T_hi / N_ch / W / rest / brake_tier / T / 速率）。
- 本程序新增：Qt 面板（`rbar/ui/score_panel.py`）、PNG 评分卡（`rbar/score/png.py`）、
  JSON 导出、批量对比。

## License

MIT License

Copyright (c) 2026 BeatBarScore contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
