# 参与贡献

感谢你愿意一起完善 mPy 文件管理器。这个项目专注于 MicroPython 板卡的
文件管理与高速传输，不是完整 IDE，也不打算替代 Thonny、VSCode 或 mpremote。

## 开发环境

- Windows 10/11（主要开发平台；Qt 代码也具备跨平台基础）
- Python 3.10+
- 一块可通过串口访问 REPL 的 MicroPython 板卡，推荐 ESP32 / RP2040
- `pip install -r requirements.txt`

开发时直接运行：

```powershell
python run.py
```

不接板卡也可以运行和修改界面。没有设备时，涉及串口的操作会保持不可用。

## 在开始之前

1. 先搜索现有 issue，避免重复。
2. 对较大的功能先开 issue 描述使用场景，再开始实现。
3. 修改串口、传输协议或分块大小时，请在真实板卡上测试，并在 PR 中注明
   板卡型号、固件版本、操作系统和串口芯片（如 CH340、CP210x、USB-CDC）。
4. 不要提交打包产物、虚拟环境、设备测试产生的文件或真实用户目录路径。

## 代码结构

```
mpy_file_manager/
  app.py         主窗口、连接流程、传输编排、右键菜单
  device.py      mpytool 会话、传输计划、文件操作
  service.py     单线程串口任务调度（Qt 信号桥）
  widgets.py     文件表格、双栏面板、进度面板、多选框选
  launcher.py    应用启动入口
  icons.py       程序内绘制图标
  theme.py       深色调色板与样式
  utils.py       路径、大小格式化
```

串口调用必须经过 `DeviceService` 的单线程 executor。不要在 GUI 线程直接调用
`DeviceSession`，也不要并发访问同一个串口。

## 测试

不接板卡的测试：

```powershell
python tests/test_selection.py
python tests/test_filter.py
```

需要板卡的测试（会写入并清理测试目录）：

```powershell
python tests/test_backend.py --port COM7
python tests/gui_smoke.py --port COM7
```

提交前至少运行：

```powershell
python -m pyflakes mpy_file_manager run.py tests
python tests/test_selection.py
python tests/test_filter.py
```

## 代码风格

- 保持界面文字为中文，代码标识符为英文。
- 传输相关的异常要区分“可恢复的设备错误”和“连接中断”。
- 界面更新通过 Qt 信号回到主线程，不要直接跨线程操作 QWidget。
- 新增用户可见行为时，同步更新 README 和快捷键表。
- 涉及串口分块大小、压缩或协议时序的改动，需要对 CH340 等高 DPI / 低速
  桥接芯片保持兼容；当前 4 KiB 分块是有意为之。

## 提交 PR

- 一个 PR 尽量只做一件事。
- 描述改动、测试方式和可能的兼容性影响。
- 如果修改了界面，附上截图或简短的录屏说明。
- 保持 `.gitignore` 中的构建产物和本地截图不被提交。

## 许可证

提交的代码默认以 MIT License 发布，详见 [LICENSE](LICENSE)。
