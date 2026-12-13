# mPy 文件管理器

> 为 MicroPython 板卡打造的双栏图形化文件管理器。拖拽、批量传输、压缩加速，
> 底层由 [mpytool](https://github.com/cortexm/mpytool) 驱动。

> **注意：本项目完全由 DeepSeek-V4.1-Flash 制作**


![已连接设备](screenshots/connected.png)

上传与下载都有独立进度条、速度、剩余时间，并且支持取消：

![上传进度](screenshots/upload_progress.png)

![下载进度](screenshots/download_progress.png)

多选和框选可以直接从文件列表左侧的空白边条开始；左侧边条同时是“放到当前
文件夹”的拖放区域：

![多选框选](screenshots/selection_marquee.png)

## 为什么做这个项目

MicroPython 生态里有优秀的 IDE（Thonny、VSCode/MicroPico）、命令行工具
（mpremote、ampy、rshell）和零散的脚本，但“经常需要把一整个项目目录搬来搬去”
这件事仍然没有一个专注、顺手、对高 DPI 友好的双栏图形工具。

mPy 文件管理器把精力集中在**文件工作流**本身：

- 它不试图取代 IDE，而是把板卡文件操作做成一个真正的图形化文件管理器。
- 它用 mpytool 的原生传输能力，而不是在 GUI 层拼一串 `cat`/`echo`。
- 它针对 CH340/ESP32 这类常见组合调整了分块策略，并允许文本文件走 deflate
  压缩，尽量在可靠性和速度之间取得平衡。
- 它愿意花时间打磨交互：鼠标框选、`Ctrl`/`Shift` 多选、整组拖拽、高 DPI
  拖拽预览、空白边条拖放和清晰的串口占用提示。

## 它有什么优势

### 1. 面向批量文件操作，而不是单文件传输

- 左右双栏：本机和设备同时可见，路径、磁盘空间和文件列表一目了然。
- 可以把多个文件/文件夹一次拖到另一侧，或者拖到某个带蓝色高亮的文件夹上。
- 列表最左侧固定保留空白边条。即使文件夹塞满整个可见区域，也能从边条框选，
  或把文件拖到边条上直接放入当前目录。
- 目标已有同名项目时统一询问：覆盖、跳过同名或取消。

### 2. mpytool 驱动的传输和压缩

- 上传使用 mpytool 的分块写入，在设备支持时自动启用 deflate 压缩。
- 下载使用经过优化的 Base64 读取路径，避免二进制数据被 `repr()` 放大。
- 4 KiB 输入分块是为了避开部分 CH340 + ESP32 板卡在长 REPL 命令上的输入
  缓冲溢出；它不是“更慢”的妥协——在 115200 baud 下仍然接近线路速度。
- 相同条件和真实板卡上的实测：

  | 数据 | 大小 | 耗时 | 速度 |
  | --- | ---: | ---: | ---: |
  | 可压缩文本 | 256 KiB | 4.32 s | 约 59 KB/s |
  | 不可压缩随机数据 | 64 KiB | 8.49 s | 约 7.5 KB/s |
  | 混合项目（含空文件/空目录/中文名） | 74,036 B | 上传 9.4 s / 下载 9.0 s | 约 8 KB/s |

  测试环境为 ESP32-S3、CH340、MicroPython 1.29.0、115200 baud。实际速度受
  固件、文件内容、电脑和串口芯片影响。

### 3. 交互和视觉细节

- 多选：`Ctrl+单击` 加选/取消，`Shift+单击` 连选，`Ctrl+A` 全选。
- 左键拖动空白区域进行框选，并自动滚动到列表边缘。
- 选中整组后按住任意一个已选文件拖动，拖拽载荷包含所有选中项目。
- 高 DPI 下拖拽预览按当前屏幕 `devicePixelRatio` 渲染，文字不糊。
- 深色界面、文件类型图标、设备可用空间、传输速度和进度实时更新。

### 4. 对串口错误更友好

串口是独占资源。若 COM7 被 VSCode 的 REPL、串口监视器、Thonny 或另一个
本工具实例占用，程序会明确提示“串口被占用”，并给出 **重试连接** 按钮，
而不是只显示一个难以理解的 traceback。

### 5. 文件管理之外的板卡操作

- 停止当前运行的程序，回到 REPL。
- 重启并运行：软复位板卡，让它重新执行 `boot.py` / `main.py`，同时本工具
  主动断开串口，方便切回 VSCode。
- 查看设备信息：芯片、MicroPython 版本、唯一 ID、RAM、文件系统空间、
  传输分块和压缩状态。
- 每个文件列表都有实时筛选框（`Ctrl+F`），大目录里也能快速定位。

## 与常见工具的关系

| 工具 | 主要定位 | mPy 的差异 |
| --- | --- | --- |
| Thonny | 完整 MicroPython IDE，编辑器 + 调试器 + 文件面板 | mPy 不替代 IDE；它把双栏文件管理、批量拖拽、传输队列和进度做得更专注 |
| mpremote | 命令行自动化工具 | mPy 提供可视化双栏、拖拽、多选和冲突处理，适合日常手工操作 |
| ampy / rshell | 较早期的命令行文件工具 | mPy 使用 mpytool 的现代传输路径，并带图形界面和高 DPI 支持 |
| VSCode + 插件 | 编辑器/工程管理与 REPL 集成 | mPy 可作为独立的串口文件管理器，与 VSCode 交替使用；同时用会争用串口 |

**建议组合**：用自己熟悉的编辑器写代码，用 mPy 做批量上传、下载、清理和部署。

## 功能

- 本地 / 设备双栏浏览，支持前进、后退、上一级、主目录/根目录。
- 拖拽上传/下载，支持把项目拖到目标文件夹，也支持拖到左侧空白边条上传到
  当前目录。
- 空文件、空文件夹、嵌套目录和中文文件名的递归传输。
- 多选、框选、`Ctrl`/`Shift` 选择、`Ctrl+A` 全选、整组拖拽（含高 DPI 预览）。
- 上传/下载的总体和当前文件进度、速度、剩余时间；支持取消和半截文件清理。
- 同名文件 **覆盖 / 跳过 / 取消** 策略。
- 本地和设备端新建文件夹；设备端重命名、递归删除；本地端重命名。
- 右键复制路径、打开本地文件、在资源管理器中显示。
- 设备端：停止程序、重启并运行、设备信息、设备存储空间。
- 本地/设备文件筛选（`Ctrl+F`）。
- 启动时自动连接上次串口；串口被占用时给出可操作提示和重试按钮。

## 安装

要求 Windows 10/11、Python 3.10+，以及一台可通过串口访问 REPL 的 MicroPython
板卡。当前主要开发和测试平台是 Windows。

### 从源码运行

```powershell
python -m pip install -r requirements.txt
python run.py
```

也可以双击 `start.bat`。

### 作为 Python 包安装

```powershell
python -m pip install -e .
mpy-file-manager
```

本仓库不包含 PyInstaller 打包的 exe；推荐直接使用源码运行或 `pip` 安装。

## 快速上手

1. 连接板卡，在右上角选择串口（例如 `COM7 · USB-SERIAL CH340`），点击 **连接**。
2. 左侧进入本地目录，右侧进入设备目录。
3. 在任意一侧选中文件：
   - 空白处或最左侧空白边条按住左键拖动框选；
   - `Ctrl+单击` 加选/取消；
   - `Shift+单击` 连选；
   - `Ctrl+A` 全选。
4. 拖动任意已选项目到另一侧；拖到文件夹行会放进该文件夹，拖到左侧空白边条
   会放进当前目录。
5. 也可以使用中间的 **上传 / 下载** 按钮，或在右侧菜单查看设备信息、停止
   程序、重启并运行。
6. 上传/下载进度显示在窗口底部，可随时点击 **取消**。

首次连接时，mpytool 会中断板卡上正在运行的程序并进入 raw REPL；这是正常
现象。请在文件管理期间保持串口专用，不要同时打开 VSCode REPL、Thonny 或
其他串口监视器。

## 快捷键

| 快捷键 | 操作 |
| --- | --- |
| `Ctrl+U` | 上传所选本地项目 |
| `Ctrl+D` | 下载所选设备项目 |
| `Ctrl+A` | 全选当前文件列表 |
| `Ctrl+F` | 筛选当前聚焦的文件列表 |
| `F5` | 刷新 |
| `Ctrl+Shift+N` | 新建文件夹 |
| `Ctrl+L` | 聚焦当前路径栏 |
| `Delete` | 删除所选设备项目（焦点在设备面板） |
| `F2` | 重命名所选设备项目（焦点在设备面板） |
| `Enter` | 打开当前聚焦的文件夹 |

路径栏可以直接编辑后按 `Enter` 跳转。

## 串口被占用怎么办

Windows 下同一个 COM 号同一时间只能被一个程序打开。如果启动时提示
“串口被占用”：

1. 在 VSCode 中断开 MicroPython / Pymakr REPL，关闭串口监视器；必要时完全
   关闭 VSCode。
2. 确认没有另一个 mPy 文件管理器实例仍占用该串口。
3. 回到本工具，点击错误窗口里的 **重试连接**；或关闭窗口后点右上角 **连接**。
4. 仍然失败时，拔插一次 USB，点击串口旁的刷新按钮再试。

## 传输实现

`mpy_file_manager/device.py` 负责串口会话、文件传输和路径计划，
`mpy_file_manager/service.py` 用一个单线程 executor 保证所有 REPL 调用串行
执行，GUI 线程不会被阻塞。

- 上传：mpytool `Mpy.put()`，4 KiB 分块，Base64，可用时强制 deflate。
- 下载：基于 mpytool 的 `ConnSerial` / `MpyComm`，16 KiB 一次读取并 Base64
  编码，避免二进制数据经 `repr()` 膨胀。
- 为什么是 4 KiB：某些 CH340 + ESP32 组合在 16 KiB 以上的 REPL 输入命令上会
  因 UART/输入缓冲溢出丢失尾部，随后 REPL 长时间不响应。4 KiB 在目标板上
  稳定，并仍然能利用压缩。
- 所有串口错误会区分“可恢复的文件错误”和“连接中断”；连接中断时界面会
  给出重新连接提示。
- 进度事件以约 20 Hz 送到 GUI，避免刷新过快挤占主线程。

## 测试

不接板卡也可以运行的选择/筛选测试：

```powershell
python tests/test_selection.py
python tests/test_filter.py
```

真机后端测试（会操作并清理 `/__mpy_manager_test__`）：

```powershell
python tests/test_backend.py --port COM7
```

GUI 端到端测试（模拟真实拖拽、上传/下载并截图，最后清理
`/__mpy_gui_smoke__`）：

```powershell
python tests/gui_smoke.py --port COM7
```

CI 在 Windows 上以 Qt offscreen 模式运行无硬件测试，详见
`.github/workflows/ci.yml`。

## 项目结构

```
run.py                         源码启动入口
mpy_file_manager/
  app.py                       主窗口、连接、传输编排、菜单
  device.py                    mpytool 会话、计划与执行
  service.py                   单线程串口任务桥
  widgets.py                   文件表格、双栏、进度、多选
  launcher.py                  pip 入口
  icons.py / theme.py          图标和样式
  utils.py                     路径和大小格式化
tests/
  test_selection.py            多选、框选、整组拖拽（无硬件）
  test_filter.py               文件筛选（无硬件）
  test_backend.py              真机传输集成测试
  gui_smoke.py                 真机 GUI 端到端测试
screenshots/                   界面截图
```

## 路线图

- 目录同步：只传输新增或内容变化的文件，并提供预览/确认。
- 传输后可选的 SHA-256 校验。
- 内置只读预览器/轻量编辑器。
- 更完善的串口自动识别和非 CH340 芯片测试。
- Linux/macOS 实机验证。

欢迎在 issue 中补充你的板卡、固件、串口芯片和使用场景。

## 贡献

欢迎提交 issue 和 PR。请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，并优先
在真实板卡上验证串口、传输或分块相关的改动。

## 许可证

本项目使用 MIT License，详见 [LICENSE](LICENSE)。

## 致谢

- [mpytool](https://github.com/cortexm/mpytool) 提供串口传输、压缩和文件系统
  交互能力。
- 所有参与测试和建议的 MicroPython 社区成员。
