# BeatBar-Studio 开发、验证与发布

下列命令从仓库根目录运行。建议使用独立虚拟环境，确保 `python`、`pip` 和 PyInstaller 来自同一解释器。运行依赖见 `requirements.txt`；构建时安装 `requirements-build.txt`，无需在用户环境中安装 PyInstaller。

## 本地验证

```shell
python -m pip install -r requirements.txt
python -B -X utf8 devtools/run_tests.py
python -B -X utf8 devtools/audit.py
```

`run_tests.py` 为每个脚本创建独立进程和临时目录，使用 Qt offscreen、隔离设置和临时用户目录，并禁用启动自动更新。单脚本限时 120 秒。非零退出码、超时、stderr 中的未处理 Python traceback 都会使本次回归失败。不要直接用个人工程做破坏性测试。

| 参数 | 用途 |
|---|---|
| `--group model` | 编辑命令、工程往返、诊断、更新、内置评分 |
| `--group gui` | Qt 界面、渲染、快捷键、时间轴、三语覆盖和占位符 |
| `--group media` | 跨线程播放、媒体切换、真实 FFmpeg 导出、失败保护与启动冒烟；`ffmpeg`、`ffprobe` 必须都在 PATH 中 |
| `--group reference --reference-dir <路径>` | 独立评分对拍。参数指向包含 `beatbar_score/` 的可信源码目录，会导入其中的 Python 代码。显式指定后缺少文件或对拍被跳过即失败 |
| `test_i18n.py test_updater.py` | 只执行指定脚本；不能与分组模式混用 |

默认运行所有脚本。若无独立评分工具，内置评分仍执行，对拍部分单列跳过。也可设置 `RBAR_SCORE_REFERENCE` 或把独立工具放在仓库的同级 `BeatBarScore/`。中文文案由 `rbar/i18n.py` 管理；`test_i18n.py` 检查字面量调用、控件静态标签、键位和特效名称、英日译文、重复键和格式字段。动态拼接、用户数据与完整布局仍需人工复核。

### 性能与跨版本对照

```shell
python -B -X utf8 devtools/benchmark.py
python -B -X utf8 devtools/benchmark.py --full
python -B -X utf8 devtools/compare_refactor.py <可信的旧版源码目录>
python -B -X utf8 devtools/compare_upstream.py <上游克隆目录>
```

`--full` 会分配最长 30 分钟的双声道样本并执行 1080p 导出，请预留足够内存。对照工具会分别启动两个版本，比较演示项目的帧摘要、音频输出与 JSON；源码目录必须可信且支持自检环境变量。源码差异工具只读上游克隆的 HEAD，可通过 `--local` 指定其他本地副本。

## 构建与产物验证

### Windows x64 四包构建

1. 在 `rbar/__init__.py` 设置 `__version__`，格式为 `主版本.次版本.修订号`。运行 `build_release.bat`，自动任务可设置 `CI=1` 跳过暂停。
2. 脚本优先使用 `.venv`，安装构建依赖并用 PyInstaller 在临时目录生成一份程序。它用同一套程序运行回归检查，打包两个 ZIP 并从解压目录验证启动、打开工程和透明视频导出，再调用 [Inno Setup 脚本](../installer/BeatBar-Studio.iss) 编译两个安装程序。
3. 成功后，`dist/release/v<版本>/` 包含 `BeatBar-Studio-v<版本>-Win64-` 开头的 `Setup-Full.exe`、`Setup-Lite.exe`、`Portable-Full.zip`、`Portable-Lite.zip` 和 `SHA256SUMS.txt`。同版本重建会使用带唯一后缀的目录，取控制台最后输出的路径。发布前核对校验值，按发布流程手动上传。

首次构建时脚本下载并校验 [Inno Setup 6.7.4](https://github.com/jrsoftware/issrc/releases/tag/is-6_7_4) 和对应的简体中文翻译，编译器以便携模式放入 `build/inno-6.7.4/`。也可以将环境变量 `ISCC` 设为本机 `ISCC.exe` 完整路径。6.6 及以上支持跟随系统的深色模式。使用旧版中文编译器时会读取它的 `Default.isl` 和 `Languages/English.isl`。安装向导支持简中、英文、日文。

如需单独编译安装程序，可先运行 `build_exe.bat`，再用 Inno Setup 打开脚本。默认编译 Full，命令行传 `/DEdition=Lite` 可编译 Lite。两个安装版共用 AppId，升级时请沿用安装范围和路径。Lite 便携包自检示例：

```powershell
python -B -X utf8 devtools/check_package.py "解压目录\BeatBar-Studio\BeatBar-Studio.exe" --external-tools "C:\ffmpeg\bin"
```

### 构建依赖与自检

Windows x64 的 `package.spec` 调用 `devtools/windows_ffmpeg.py`，从 [GyanD 的版本发布页](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) 获取固定版本的 Essentials 压缩包，并验证 SHA-256。离线构建可预先将 `ffmpeg-9.1-essentials_build.zip` 放进 `build/`。原包中的 `ffmpeg.exe`、`ffprobe.exe`、`LICENSE` 和 `README.txt` 会一同打包到应用目录的 `ffmpeg/` 下。

- Windows：运行 `build_exe.bat`；自动任务设置 `CI=1` 跳过暂停，并检查退出码。`Install Python dependencies.bat` 只安装运行依赖。两个脚本优先使用 `.venv`。
- macOS：运行 `bash build_app.sh`。脚本创建或使用 `.venv`，生成图标、打包、执行 ad-hoc 签名与校验，再用 `ditto` 创建架构对应的 ZIP。签名校验不是 Apple 公证。
- 共用配置在 `devtools/package_common.py`；平台入口为 `package.spec`、`package_mac.spec`。不要在包含个人文件的目录中打包：构建会替换同名产物。

```shell
python -B -X utf8 devtools/check_package.py
```

macOS 用 `.venv/bin/python`。可传入实际的 EXE 或 `.app` 路径。该检查在临时目录内启动两次：第一次冷启动，第二次打开含中文和空格的演示工程并导出 MOV；Windows 自检将应用的 PATH 限制在系统目录，使用随包的 FFprobe 校验 QTRLE、320×48、4 帧及 alpha 格式。`RBAR_SELFTEST_MS`、`RBAR_SELFTEST_EXPORT` 仅供自动验证，正常启动不要设置。`RBAR_CONFIG_DIR` 可用于隔离试用配置，会关闭自动更新。

[GitHub Actions 工作流](../.github/workflows/verify.yml) 在面向 `main` 的 PR、推送 `main` 及手动触发时执行。Windows 分别测试 Python 3.10 + PySide6 6.6.0 + NumPy 1.24.0 和 Python 3.14，后者额外构建并启动 EXE。macOS 构建、验签并启动 APP。工作流只验证，不发布、不上传二进制文件、不创建标签。

## 发布前检查清单

- [ ] 确定发布提交，核对 `rbar/__init__.py` 的版本、更新说明、目标平台和附件名。应用版本号与工程内部格式版本相互独立。
- [ ] 确认该提交的 CI 结果；记录缺失的参考资源、可选对拍跳过项和人工检查结果。需要发布评分模型改动时，必须另行完成独立对拍。
- [ ] 用旧版工程副本做打开、另存为、重新打开与自动保存恢复测试；检查相对路径、音符归属、BPM、区间、样式、特效和撤销历史。不要覆盖用户原件。
- [ ] 在实体设备上验证声卡、延迟、循环、变速、素材切换、长片混音与导出同步。切换中、英、日三种语言，确认按钮、提示和菜单可读，输入内容未被翻译。
- [ ] 在 Windows 验证四种发行包，检查 Full 和 Lite 双向覆盖、工程关联、卸载后共享配置的保留与清理。
- [ ] 生成 SHA-256 校验值，核对许可证、评分模块声明和 Full 包内的 FFmpeg 源码指引。检查压缩包中没有个人工程、配置、素材或日志。
- [ ] 在发布页草稿中核对版本与下载链接，验证旧版能发现新版、跳过和稍后提醒正常。经维护者确认后再发正式 Release，并保留上一版产物供回退。
