# 焦点文本字数朗读器

焦点文本字数朗读器是一款 Windows 无障碍工具，可以读取当前获得焦点的控件中的文本，并通过之多云/ZDSR朗读可配置的行数和字数统计结果。

**语言：** [English](README.md) | 简体中文

## 功能

- 朗读当前焦点文本的总行数。
- 朗读包括英文和符号在内的总字数。
- 单独朗读中文字数。
- 自定义总字数统计对标点、空格和换行的处理方式：
  - 全部计算，包括空格和空行。
  - 不计算空白，只计算自定义标点输入框中指定的标点。
  - 标点、空格和空行全部不计算。
- 独立选择需要朗读的统计项目。
- 设置是否随 Windows 登录自动启动。
- 设置保存在 `%LOCALAPPDATA%\FocusTextCounter\settings.json`。
- 使用全局快捷键监听，即使当前焦点在其他应用中也可以使用。

## 使用要求

- Windows 10 或 Windows 11，64 位。
- Python 3.12，或使用已经打包好的 Windows 可执行文件。
- 已正确安装并运行 [之多云/ZDSR](https://www.dsr123.com/) 及其朗读服务。
- 程序优先使用 `C:\Program Files (x86)\zdsr\zdsr` 中的 ZDSR DLL。DLL 不可用时，会尝试访问本机 ZDSR Web API：`http://127.0.0.1:26516`。

## 快捷键

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl+Alt+Shift+C` | 朗读当前焦点文本中已选中的统计项目 |
| `Ctrl+Alt+Shift+P` | 打开设置窗口 |
| `Ctrl+Alt+Shift+Q` | 退出程序 |

如果三个朗读项目全部取消选择，按统计快捷键不会有任何反应。

## 安装

安装 Python 依赖：

```powershell
python -m pip install -r requirements.txt
```

从源码运行：

```powershell
python focus_text_counter.py
```

检查 ZDSR 是否可以连接：

```powershell
python focus_text_counter.py --self-test
```

## 打包

安装 PyInstaller 并构建 Windows 可执行文件：

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean FocusTextCounter.spec
```

生成的可执行文件位于 `dist\FocusTextCounter.exe`。

## 配置和日志

程序会将设置和日志保存在以下位置：

- 设置：`%LOCALAPPDATA%\FocusTextCounter\settings.json`
- 日志：`%LOCALAPPDATA%\FocusTextCounter\app.log`

开机自动启动选项保存在当前用户的 Windows Run 注册表项中，并在保存设置时同步更新。

## 开发

运行单元测试：

```powershell
python -m unittest -v
```

测试覆盖行数统计、标点统计模式、中文字识别和朗读内容构建。

## 许可证

本项目使用 [MIT License](LICENSE) 开源。
