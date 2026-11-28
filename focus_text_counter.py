from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wintypes
import io
import json
import logging
import math
import os
import struct
import sys
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import wave
import winreg
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import comtypes
import pygame
import uiautomation as automation
import wx


APP_NAME = "焦点文本字数朗读器"
COUNT_HOTKEY = "ctrl+alt+shift+c"
SETTINGS_HOTKEY = "ctrl+alt+shift+p"
QUIT_HOTKEY = "ctrl+alt+shift+q"
ZDSR_DIR = Path(r"C:\Program Files (x86)\zdsr\zdsr")
APP_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FocusTextCounter"
LOG_FILE = APP_DATA_DIR / "app.log"
CONFIG_FILE = APP_DATA_DIR / "settings.json"
STARTUP_REGISTRY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME = "FocusTextCounter"
DEFAULT_CUSTOM_PUNCTUATION = "，。！？；：、,.!?;:\"'“”‘’（）()【】[]《》<>…—-"

HOTKEY_COUNT_ID = 1
HOTKEY_QUIT_ID = 2
HOTKEY_SETTINGS_ID = 3
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_USER = 0x0400
PM_NOREMOVE = 0x0000
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
PUNCTUATION_ALL = "all"
PUNCTUATION_CUSTOM = "custom"
PUNCTUATION_NONE = "none"
PUNCTUATION_MODES = {PUNCTUATION_ALL, PUNCTUATION_CUSTOM, PUNCTUATION_NONE}


def configure_logging() -> None:
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_FILE,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )


@dataclass(frozen=True)
class Settings:
    read_lines: bool = True
    read_total_chars: bool = True
    read_chinese_chars: bool = False
    startup_enabled: bool = False
    punctuation_mode: str = PUNCTUATION_ALL
    custom_punctuation: str = DEFAULT_CUSTOM_PUNCTUATION

    @property
    def has_spoken_metrics(self) -> bool:
        return self.read_lines or self.read_total_chars or self.read_chinese_chars


def _read_bool(data: dict[str, object], key: str, default: bool) -> bool:
    value = data.get(key, default)
    return value if isinstance(value, bool) else default


def load_settings() -> Settings:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("设置文件的根节点不是对象")
        punctuation_mode = data.get("punctuation_mode", PUNCTUATION_ALL)
        if punctuation_mode not in PUNCTUATION_MODES:
            punctuation_mode = PUNCTUATION_ALL
        custom_punctuation = data.get("custom_punctuation", DEFAULT_CUSTOM_PUNCTUATION)
        if not isinstance(custom_punctuation, str):
            custom_punctuation = DEFAULT_CUSTOM_PUNCTUATION
        return Settings(
            read_lines=_read_bool(data, "read_lines", True),
            read_total_chars=_read_bool(data, "read_total_chars", True),
            read_chinese_chars=_read_bool(data, "read_chinese_chars", False),
            startup_enabled=_read_bool(data, "startup_enabled", False),
            punctuation_mode=punctuation_mode,
            custom_punctuation=custom_punctuation,
        )
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        logging.exception("Failed to load settings")
        return Settings()


def save_settings(settings: Settings) -> None:
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary_file = CONFIG_FILE.with_suffix(".tmp")
    temporary_file.write_text(
        json.dumps(asdict(settings), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_file.replace(CONFIG_FILE)


def get_startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}"'
    return f'"{Path(sys.executable).resolve()}" "{Path(__file__).resolve()}"'


def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REGISTRY_PATH) as key:
            winreg.QueryValueEx(key, STARTUP_VALUE_NAME)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        logging.exception("Failed to read startup registry value")
        return False


def apply_startup_setting(enabled: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, STARTUP_REGISTRY_PATH) as key:
        if enabled:
            winreg.SetValueEx(key, STARTUP_VALUE_NAME, 0, winreg.REG_SZ, get_startup_command())
            return
        try:
            winreg.DeleteValue(key, STARTUP_VALUE_NAME)
        except FileNotFoundError:
            pass


def _make_tone_wav(frequency: int, duration_ms: int, sample_rate: int = 44100) -> bytes:
    frame_count = int(sample_rate * duration_ms / 1000)
    frames = bytearray()
    fade_frames = min(int(sample_rate * 0.008), frame_count // 2)
    for index in range(frame_count):
        envelope = 1.0
        if fade_frames:
            envelope = min(envelope, (index + 1) / fade_frames)
            envelope = min(envelope, (frame_count - index) / fade_frames)
        sample = int(0.38 * 32767 * envelope * math.sin(2 * math.pi * frequency * index / sample_rate))
        frames.extend(struct.pack("<h", sample))
    output = io.BytesIO()
    with wave.open(output, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(frames)
    return output.getvalue()


_pygame_audio_ready = False
_pygame_audio_lock = threading.Lock()


def play_event_sound(frequency: int, duration_ms: int, wait: bool = False) -> None:
    """Play a synthesized tone through pygame's audio mixer."""
    global _pygame_audio_ready
    try:
        with _pygame_audio_lock:
            if not _pygame_audio_ready:
                pygame.mixer.pre_init(frequency=44100, size=-16, channels=1, buffer=512)
                pygame.mixer.init()
                _pygame_audio_ready = True
            sound = pygame.mixer.Sound(buffer=_make_tone_wav(frequency, duration_ms))
            channel = sound.play()
        if wait and channel is not None:
            while channel.get_busy():
                time.sleep(0.01)
    except Exception:
        logging.exception("Could not play pygame event sound")


class ZDSRReader:
    """Call the installed ZDSR API, with a local Web API fallback."""

    def __init__(self) -> None:
        self._dll = None
        self._initialized = False
        self._lock = threading.RLock()
        self._load_dll()

    def _load_dll(self) -> None:
        dll_name = "ZDSRAPI_x64.dll" if ctypes.sizeof(ctypes.c_void_p) == 8 else "ZDSRAPI.dll"
        dll_path = ZDSR_DIR / dll_name
        if not dll_path.exists():
            logging.warning("ZDSR DLL not found: %s", dll_path)
            return
        try:
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(ZDSR_DIR))
            self._dll = ctypes.WinDLL(str(dll_path))
            self._dll.InitTTS.argtypes = [ctypes.c_int, ctypes.c_wchar_p, wintypes.BOOL]
            self._dll.InitTTS.restype = ctypes.c_int
            self._dll.Speak.argtypes = [ctypes.c_wchar_p, wintypes.BOOL]
            self._dll.Speak.restype = ctypes.c_int
            self._dll.StopSpeak.argtypes = []
            self._dll.StopSpeak.restype = None
            self._dll.GetSpeakState.argtypes = []
            self._dll.GetSpeakState.restype = ctypes.c_int
        except OSError:
            logging.exception("Failed to load ZDSR DLL: %s", dll_path)
            self._dll = None

    def initialize(self) -> tuple[bool, str]:
        with self._lock:
            if self._dll is not None:
                result = int(self._dll.InitTTS(0, None, True))
                if result == 0:
                    self._initialized = True
                    return True, "DLL"
                logging.warning("ZDSR InitTTS returned %s", result)
            try:
                request = urllib.request.Request("http://127.0.0.1:26516/api?action=GetSpeakState&channel=0")
                with urllib.request.urlopen(request, timeout=1.5) as response:
                    if response.status == 200:
                        self._initialized = True
                        return True, "Web API"
            except Exception:
                logging.debug("ZDSR Web API is unavailable", exc_info=True)
        return False, "未检测到正在运行的之多云读屏或 API 未授权"

    def speak(self, text: str, interrupt: bool = True) -> tuple[bool, str]:
        if not text:
            return False, "没有可朗读的文字"
        with self._lock:
            if not self._initialized:
                ok, source = self.initialize()
                if not ok:
                    return False, source
            if self._dll is not None:
                result = int(self._dll.Speak(text, bool(interrupt)))
                if result == 0:
                    return True, ""
                if result == 2:
                    return False, "之多云没有运行或没有授权"
                if result == 9:
                    return False, "之多云独立通道尚未就绪"
                return False, f"ZDSR Speak 返回错误码 {result}"
            try:
                query = urllib.parse.urlencode(
                    {"action": "Speak", "text": text, "channel": "0", "interrupt": "1" if interrupt else "0"}
                )
                request = urllib.request.Request(f"http://127.0.0.1:26516/api?{query}")
                with urllib.request.urlopen(request, timeout=2) as response:
                    body = response.read().decode("utf-8", errors="replace").strip()
                    if response.status == 200 and body not in {"2", "9"}:
                        return True, ""
                    return False, f"ZDSR Web API 返回 {body or response.status}"
            except Exception as exc:
                logging.exception("ZDSR Web API Speak failed")
                return False, f"朗读接口调用失败：{exc}"

    def stop(self) -> None:
        if self._dll is not None:
            try:
                self._dll.StopSpeak()
            except Exception:
                logging.exception("ZDSR StopSpeak failed")


def get_native_window_text(hwnd: int) -> str:
    if not hwnd:
        return ""
    user32 = ctypes.windll.user32
    length = int(user32.GetWindowTextLengthW(hwnd))
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def get_focused_text() -> tuple[str, str]:
    control = automation.GetFocusedControl()
    if control is None:
        return "", "未找到当前焦点控件"

    # Edit controls commonly expose ValuePattern, while rich editors expose TextPattern.
    try:
        value_pattern = control.GetPattern(automation.PatternId.ValuePattern)
        if value_pattern is not None:
            value = value_pattern.Value or ""
            if value:
                return value, control.Name or control.ControlTypeName
    except Exception:
        logging.debug("ValuePattern read failed", exc_info=True)

    try:
        text_pattern = control.GetPattern(automation.PatternId.TextPattern)
        if text_pattern is not None:
            value = text_pattern.DocumentRange.GetText(-1) or ""
            if value:
                return value, control.Name or control.ControlTypeName
    except Exception:
        logging.debug("TextPattern read failed", exc_info=True)

    try:
        value = get_native_window_text(int(control.NativeWindowHandle))
        if value:
            return value, control.Name or control.ControlTypeName
    except Exception:
        logging.debug("WM_GETTEXT read failed", exc_info=True)

    return "", control.Name or control.ControlTypeName or "当前控件"


def is_chinese_character(char: str) -> bool:
    code_point = ord(char)
    return (
        0x3400 <= code_point <= 0x4DBF
        or 0x4E00 <= code_point <= 0x9FFF
        or 0xF900 <= code_point <= 0xFAFF
        or 0x20000 <= code_point <= 0x2EBEF
        or 0x30000 <= code_point <= 0x323AF
    )


def count_lines(text: str) -> int:
    if not text:
        return 0
    normalized_text = text.replace("\r\n", "\n").replace("\r", "\n")
    return normalized_text.count("\n") + 1


def count_total_characters(text: str, punctuation_mode: str, custom_punctuation: str) -> int:
    if punctuation_mode == PUNCTUATION_ALL:
        return len(text)

    custom_characters = set(custom_punctuation)
    count = 0
    for char in text:
        if char.isspace():
            continue
        is_punctuation = unicodedata.category(char).startswith("P")
        if not is_punctuation:
            count += 1
        elif punctuation_mode == PUNCTUATION_CUSTOM and char in custom_characters:
            count += 1
    return count


def build_announcement(text: str, settings: Settings) -> str:
    parts: list[str] = []
    if settings.read_lines:
        parts.append(f"总行数 {count_lines(text)} 行")
    if settings.read_total_chars:
        total_characters = count_total_characters(
            text,
            settings.punctuation_mode,
            settings.custom_punctuation,
        )
        parts.append(f"总字数 {total_characters} 个")
    if settings.read_chinese_chars:
        chinese_characters = sum(1 for char in text if is_chinese_character(char))
        parts.append(f"中文字数 {chinese_characters} 个")
    return "，".join(parts) + ("。" if parts else "")


class SettingsDialog(wx.Dialog):
    def __init__(self, parent: wx.Window | None, settings: Settings) -> None:
        super().__init__(parent, title="设置", style=wx.DEFAULT_DIALOG_STYLE)

        content_static_box = wx.StaticBox(self, label="朗读内容")
        punctuation_static_box = wx.StaticBox(self, label="总字数中的标点统计")

        self.read_lines = wx.CheckBox(content_static_box, label="朗读总行数")
        self.read_total_chars = wx.CheckBox(content_static_box, label="朗读总字数（包括英文/符号）")
        self.read_chinese_chars = wx.CheckBox(content_static_box, label="朗读总字数（只包括中文字）")
        self.startup_enabled = wx.CheckBox(self, label="开机自动启动")

        punctuation_choices = [
            (PUNCTUATION_ALL, "全部计算（包括空格和空行）"),
            (PUNCTUATION_CUSTOM, "只计算自定义标点符号"),
            (PUNCTUATION_NONE, "全部不计算（空格和空行也不计算）"),
        ]
        self.punctuation_mode = wx.ComboBox(
            punctuation_static_box,
            choices=[label for _, label in punctuation_choices],
            style=wx.CB_READONLY,
        )
        self.punctuation_modes = [mode for mode, _ in punctuation_choices]
        self.custom_punctuation_label = wx.StaticText(punctuation_static_box, label="自定义标点符号：")
        self.custom_punctuation = wx.TextCtrl(punctuation_static_box)

        self.read_lines.SetValue(settings.read_lines)
        self.read_total_chars.SetValue(settings.read_total_chars)
        self.read_chinese_chars.SetValue(settings.read_chinese_chars)
        self.startup_enabled.SetValue(settings.startup_enabled)
        self.punctuation_mode.SetSelection(self.punctuation_modes.index(settings.punctuation_mode))
        self.custom_punctuation.SetValue(settings.custom_punctuation)
        self.punctuation_mode.Bind(wx.EVT_COMBOBOX, self.on_punctuation_changed)

        content_box = wx.StaticBoxSizer(content_static_box, wx.VERTICAL)
        content_box.Add(self.read_lines, 0, wx.ALL, 5)
        content_box.Add(self.read_total_chars, 0, wx.ALL, 5)
        content_box.Add(self.read_chinese_chars, 0, wx.ALL, 5)

        punctuation_box = wx.StaticBoxSizer(punctuation_static_box, wx.VERTICAL)
        punctuation_box.Add(self.punctuation_mode, 0, wx.EXPAND | wx.ALL, 5)

        custom_row = wx.BoxSizer(wx.HORIZONTAL)
        custom_row.Add(self.custom_punctuation_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
        custom_row.Add(self.custom_punctuation, 1, wx.EXPAND)
        punctuation_box.Add(custom_row, 0, wx.EXPAND | wx.ALL, 5)

        main_sizer = wx.BoxSizer(wx.VERTICAL)
        main_sizer.Add(content_box, 0, wx.EXPAND | wx.ALL, 10)
        main_sizer.Add(punctuation_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        main_sizer.Add(self.startup_enabled, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 15)
        confirm_button = wx.Button(self, wx.ID_OK, "确定")
        cancel_button = wx.Button(self, wx.ID_CANCEL, "取消")
        button_sizer = wx.StdDialogButtonSizer()
        button_sizer.AddButton(confirm_button)
        button_sizer.AddButton(cancel_button)
        button_sizer.Realize()
        main_sizer.Add(wx.StaticLine(self), 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 10)
        main_sizer.Add(button_sizer, 0, wx.ALIGN_RIGHT | wx.ALL, 10)

        self.SetSizerAndFit(main_sizer)
        self.SetMinSize((520, self.GetSize().height))
        self.update_custom_punctuation_state()
        self.read_lines.SetFocus()
        self.CentreOnScreen()

    def on_punctuation_changed(self, event: wx.CommandEvent) -> None:
        self.update_custom_punctuation_state()

    def update_custom_punctuation_state(self) -> None:
        enabled = self.punctuation_mode.GetSelection() >= 0 and (
            self.punctuation_modes[self.punctuation_mode.GetSelection()] == PUNCTUATION_CUSTOM
        )
        self.custom_punctuation_label.Enable(enabled)
        self.custom_punctuation.Enable(enabled)

    def get_settings(self) -> Settings:
        punctuation_mode = self.punctuation_modes[self.punctuation_mode.GetSelection()]
        return Settings(
            read_lines=self.read_lines.GetValue(),
            read_total_chars=self.read_total_chars.GetValue(),
            read_chinese_chars=self.read_chinese_chars.GetValue(),
            startup_enabled=self.startup_enabled.GetValue(),
            punctuation_mode=punctuation_mode,
            custom_punctuation=self.custom_punctuation.GetValue(),
        )


class GlobalHotkeyListener(threading.Thread):
    HOTKEYS = (
        (HOTKEY_COUNT_ID, ord("C"), COUNT_HOTKEY),
        (HOTKEY_SETTINGS_ID, ord("P"), SETTINGS_HOTKEY),
        (HOTKEY_QUIT_ID, ord("Q"), QUIT_HOTKEY),
    )

    def __init__(self, callback: Callable[[int], None]) -> None:
        super().__init__(daemon=True, name="global-hotkey-listener")
        self.callback = callback
        self.ready = threading.Event()
        self.startup_error: str | None = None
        self.thread_id: int | None = None
        self._stopping = threading.Event()
        self._registered_ids: list[int] = []

    def run(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        message = wintypes.MSG()
        self.thread_id = kernel32.GetCurrentThreadId()

        # Force creation of this thread's message queue before stop() can post WM_QUIT.
        user32.PeekMessageW(ctypes.byref(message), None, WM_USER, WM_USER, PM_NOREMOVE)
        modifiers = MOD_CONTROL | MOD_ALT | MOD_SHIFT
        try:
            for hotkey_id, key_code, description in self.HOTKEYS:
                if not user32.RegisterHotKey(None, hotkey_id, modifiers, key_code):
                    error_code = kernel32.GetLastError()
                    self.startup_error = (
                        f"无法注册全局快捷键：{description}（Windows 错误 {error_code}）"
                    )
                    return
                self._registered_ids.append(hotkey_id)

            self.ready.set()
            while not self._stopping.is_set():
                result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
                if result == -1:
                    logging.error("读取全局快捷键消息失败：Windows 错误 %s", kernel32.GetLastError())
                    break
                if result == 0:
                    break
                if message.message == WM_HOTKEY and not self._stopping.is_set():
                    wx.CallAfter(self.callback, int(message.wParam))
        except Exception:
            logging.exception("Global hotkey listener failed")
            if not self.ready.is_set():
                self.startup_error = "启动全局快捷键监听时发生错误，请查看日志文件。"
        finally:
            for hotkey_id in self._registered_ids:
                user32.UnregisterHotKey(None, hotkey_id)
            self._registered_ids.clear()
            self.ready.set()

    def stop(self) -> None:
        self._stopping.set()
        if self.thread_id is not None and self.is_alive():
            ctypes.windll.user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)


def bring_window_to_foreground(window: wx.TopLevelWindow) -> None:
    window.Show()
    window.Update()
    window.Raise()

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    window_handle = int(window.GetHandle())
    foreground_handle = user32.GetForegroundWindow()
    current_thread_id = kernel32.GetCurrentThreadId()
    foreground_thread_id = (
        user32.GetWindowThreadProcessId(foreground_handle, None) if foreground_handle else 0
    )
    threads_attached = False
    if foreground_thread_id and foreground_thread_id != current_thread_id:
        threads_attached = bool(
            user32.AttachThreadInput(current_thread_id, foreground_thread_id, True)
        )
    try:
        user32.ShowWindow(window_handle, 9)  # SW_RESTORE
        user32.BringWindowToTop(window_handle)
        user32.SetForegroundWindow(window_handle)
        user32.SetActiveWindow(window_handle)
        user32.SetFocus(window_handle)
    finally:
        if threads_attached:
            user32.AttachThreadInput(current_thread_id, foreground_thread_id, False)


class FocusTextCounterController:
    def __init__(self) -> None:
        loaded_settings = load_settings()
        self.settings = replace(loaded_settings, startup_enabled=is_startup_enabled())
        self.settings_lock = threading.Lock()
        self.busy_lock = threading.Lock()
        self.reader = ZDSRReader()
        self.hotkey_listener: GlobalHotkeyListener | None = None
        self.settings_dialog: SettingsDialog | None = None
        self.shutting_down = False

    def start_hotkeys(self) -> bool:
        listener = GlobalHotkeyListener(self.handle_hotkey)
        self.hotkey_listener = listener
        listener.start()
        if not listener.ready.wait(timeout=5):
            listener.stop()
            logging.error("等待全局快捷键监听线程启动超时")
            wx.MessageBox("启动全局快捷键监听超时。", APP_NAME, wx.OK | wx.ICON_ERROR)
            return False
        if listener.startup_error:
            logging.error("无法启动全局快捷键监听：%s", listener.startup_error)
            wx.MessageBox(listener.startup_error, APP_NAME, wx.OK | wx.ICON_ERROR)
            return False
        return True

    def stop_hotkeys(self) -> None:
        listener = self.hotkey_listener
        self.hotkey_listener = None
        if listener is None:
            return
        listener.stop()
        listener.join(timeout=5)
        if listener.is_alive():
            logging.error("全局快捷键监听线程未能及时退出")

    def initialize_reader(self) -> None:
        ok, source = self.reader.initialize()
        if not ok:
            logging.warning("ZDSR initialization failed: %s", source)
        else:
            logging.info("ZDSR initialized through %s", source)

    def announce(self, text: str) -> None:
        ok, error = self.reader.speak(text, interrupt=True)
        if not ok:
            logging.error("%s", error)

    def handle_hotkey(self, hotkey_id: int) -> None:
        if hotkey_id == HOTKEY_COUNT_ID:
            with self.settings_lock:
                settings = self.settings
            if not settings.has_spoken_metrics:
                return
            threading.Thread(
                target=self.count_focused_text,
                args=(settings,),
                daemon=True,
                name="focus-text-counter",
            ).start()
        elif hotkey_id == HOTKEY_SETTINGS_ID:
            self.show_settings()
        elif hotkey_id == HOTKEY_QUIT_ID:
            self.shutdown()

    def count_focused_text(self, settings: Settings) -> None:
        if not self.busy_lock.acquire(blocking=False):
            return
        com_initialized = False
        try:
            comtypes.CoInitialize()
            com_initialized = True
            text, control_name = get_focused_text()
            if not text:
                self.announce(f"未能读取{control_name}中的文字。请把焦点放在文本框后重试。")
                return
            message = build_announcement(text, settings)
            logging.info(
                "Read %s: lines=%d total=%d chinese=%d punctuation_mode=%s",
                control_name,
                count_lines(text),
                count_total_characters(text, settings.punctuation_mode, settings.custom_punctuation),
                sum(1 for char in text if is_chinese_character(char)),
                settings.punctuation_mode,
            )
            self.announce(message)
        except Exception:
            logging.exception("Failed to read focused text")
            self.announce("读取当前焦点文本时发生错误，请查看日志文件。")
        finally:
            if com_initialized:
                comtypes.CoUninitialize()
            self.busy_lock.release()

    def show_settings(self) -> None:
        if self.settings_dialog is not None:
            bring_window_to_foreground(self.settings_dialog)
            return
        with self.settings_lock:
            current_settings = self.settings
        dialog = SettingsDialog(None, current_settings)
        self.settings_dialog = dialog
        try:
            bring_window_to_foreground(dialog)
            if dialog.ShowModal() != wx.ID_OK:
                return
            new_settings = dialog.get_settings()
            try:
                apply_startup_setting(new_settings.startup_enabled)
                save_settings(new_settings)
            except OSError as exc:
                logging.exception("Failed to save settings")
                wx.MessageBox(f"保存设置失败：{exc}", "设置", wx.OK | wx.ICON_ERROR, dialog)
                return
            with self.settings_lock:
                self.settings = new_settings
            logging.info("Settings saved")
        finally:
            dialog.Destroy()
            self.settings_dialog = None

    def shutdown(self, exit_main_loop: bool = True, play_sound: bool = True) -> None:
        if self.shutting_down:
            return
        self.shutting_down = True
        dialog = self.settings_dialog
        if dialog is not None:
            if dialog.IsModal():
                dialog.EndModal(wx.ID_CANCEL)
            else:
                dialog.Hide()
        self.stop_hotkeys()
        self.reader.stop()
        if play_sound:
            play_event_sound(440, 220, wait=True)


class FocusTextCounterApp(wx.App):
    def OnInit(self) -> bool:
        self.started = False
        self.SetExitOnFrameDelete(False)
        self.controller = FocusTextCounterController()
        if not self.controller.start_hotkeys():
            self.controller.shutdown(exit_main_loop=False, play_sound=False)
            return False
        play_event_sound(880, 120)
        self.controller.initialize_reader()
        logging.info(
            "Started. Count=%s Settings=%s Quit=%s",
            COUNT_HOTKEY,
            SETTINGS_HOTKEY,
            QUIT_HOTKEY,
        )
        self.started = True
        return True

    def run_event_loop(self) -> None:
        try:
            while not self.controller.shutting_down:
                wx.YieldIfNeeded()
                time.sleep(0.01)
        finally:
            self.controller.shutdown(exit_main_loop=False, play_sound=False)

    def OnExit(self) -> int:
        self.controller.shutdown(exit_main_loop=False, play_sound=False)
        return 0


def self_test() -> int:
    configure_logging()
    reader = ZDSRReader()
    ok, source = reader.initialize()
    print(f"ZDSR 初始化：{'成功' if ok else '失败'} ({source})")
    if ok:
        speak_ok, error = reader.speak("焦点文本字数朗读器测试成功。", interrupt=True)
        print(f"ZDSR 朗读：{'成功' if speak_ok else '失败'}{f'：{error}' if error else ''}")
        return 0 if speak_ok else 2
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--self-test", action="store_true", help="测试 ZDSR API 后退出")
    args = parser.parse_args()
    configure_logging()
    if args.self_test:
        return self_test()
    app = FocusTextCounterApp(redirect=False)
    if not app.started:
        return 1
    app.run_event_loop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
