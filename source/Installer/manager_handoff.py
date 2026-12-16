"""Start and confirm the Manager from this package on Windows."""
import ctypes
from ctypes import wintypes
import os
import subprocess
import time


NOTICE = 'Installerを終了してManagerを起動します！'
MANAGER_PATH = 'Manager/MSoniX_Manager_Rev8_1.exe'
MANAGER_TITLE = 'MSoniX Manager Rev.8.1'


def manager_windows():
    user32 = ctypes.windll.user32
    handles = set()
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = (callback_type, wintypes.LPARAM)
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)

    @callback_type
    def visit(hwnd, _):
        title = ctypes.create_unicode_buffer(128)
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextW(hwnd, title, len(title)):
            if title.value == MANAGER_TITLE:
                handles.add(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return handles


class ManagerLaunch:
    def __init__(self, root):
        root = root.resolve()
        executable = (root / MANAGER_PATH).resolve()
        if not executable.is_relative_to(root) or not executable.is_file():
            raise FileNotFoundError(f'配布フォルダーに {MANAGER_PATH} がありません。')
        self.existing_windows = manager_windows()
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1')
        self.process = subprocess.Popen([str(executable)], cwd=executable.parent, env=env)
        self.deadline = time.monotonic() + 25

    def ready(self):
        code = self.process.poll()
        if code is not None:
            raise RuntimeError(f'Managerが画面を開く前に終了しました（終了コード {code}）。')
        if manager_windows() - self.existing_windows:
            return True
        if time.monotonic() >= self.deadline:
            raise TimeoutError('Managerの画面を確認できませんでした。')
        return False
