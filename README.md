# Focus Text Counter

Focus Text Counter is a Windows accessibility utility that reads the text from the currently focused control and speaks configurable line and character counts through ZDSR.

**Language:** English | [简体中文](README.zh-CN.md)

## Features

- Read the number of lines in the focused text control.
- Read total characters, including English characters and symbols.
- Read Chinese character counts separately.
- Choose how total-character counting handles punctuation, whitespace, and line breaks:
  - Count every character, including whitespace and line breaks.
  - Exclude whitespace and count only punctuation selected in the custom punctuation field.
  - Exclude all punctuation, whitespace, and line breaks.
- Configure which metrics are spoken independently.
- Enable or disable launch at Windows sign-in.
- Save settings under `%LOCALAPPDATA%\FocusTextCounter\settings.json`.
- Use a global hotkey listener so the utility works while another application has focus.

## Requirements

- Windows 10 or Windows 11, 64-bit.
- Python 3.12 or a packaged executable.
- A working installation of [之多云/ZDSR](https://www.dsr123.com/) with its speech service running.
- The application can use the installed ZDSR DLL at `C:\Program Files (x86)\zdsr\zdsr`. If the DLL is unavailable, it tries the local ZDSR Web API at `http://127.0.0.1:26516`.

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+Alt+Shift+C` | Read the configured counts for the focused text |
| `Ctrl+Alt+Shift+P` | Open settings |
| `Ctrl+Alt+Shift+Q` | Quit the utility |

If all three spoken metrics are disabled, the count shortcut does nothing.

## Installation

Install the Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

Run from source:

```powershell
python focus_text_counter.py
```

Run the ZDSR connectivity check:

```powershell
python focus_text_counter.py --self-test
```

## Building

Install PyInstaller and build the Windows executable:

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --clean FocusTextCounter.spec
```

The resulting executable is written to `dist\FocusTextCounter.exe`.

## Configuration and Logs

The application stores user settings and logs in:

- Settings: `%LOCALAPPDATA%\FocusTextCounter\settings.json`
- Log file: `%LOCALAPPDATA%\FocusTextCounter\app.log`

The startup option is stored in the current user's Windows Run registry key and is updated when settings are saved.

## Development

Run the unit tests with:

```powershell
python -m unittest -v
```

The tests cover line counting, punctuation modes, Chinese-character detection, and announcement construction.

## License

This project is released under the [MIT License](LICENSE).
