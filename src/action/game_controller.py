"""
游戏操控模块
使用 ctypes 封装 Windows SendInput API，实现 DirectInput 级别的键鼠模拟。
鸣潮等游戏使用 DirectInput 读取输入，普通 pyautogui 的按键不会被识别。
"""

import ctypes
import ctypes.wintypes
import random
import time
from enum import IntEnum
from typing import Optional, Tuple

from loguru import logger

# ============================================================
# Windows API 常量与结构体定义
# ============================================================

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

# 键盘标志
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001

# 鼠标标志
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_ABSOLUTE = 0x8000

# DirectInput 扫描码映射
SCAN_CODES = {
    "esc": 0x01, "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05,
    "5": 0x06, "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A,
    "0": 0x0B, "q": 0x10, "w": 0x11, "e": 0x12, "r": 0x13,
    "t": 0x14, "y": 0x15, "u": 0x16, "i": 0x17, "o": 0x18,
    "p": 0x19, "a": 0x1E, "s": 0x1F, "d": 0x20, "f": 0x21,
    "g": 0x22, "h": 0x23, "j": 0x24, "k": 0x25, "l": 0x26,
    "z": 0x2C, "x": 0x2D, "c": 0x2E, "v": 0x2F, "b": 0x30,
    "n": 0x31, "m": 0x32, "tab": 0x0F, "space": 0x39,
    "shift": 0x2A, "lshift": 0x2A, "rshift": 0x36,
    "ctrl": 0x1D, "lctrl": 0x1D, "alt": 0x38, "lalt": 0x38,
    "enter": 0x1C, "backspace": 0x0E, "capslock": 0x3A,
    "f1": 0x3B, "f2": 0x3C, "f3": 0x3D, "f4": 0x3E,
    "f5": 0x3F, "f6": 0x40, "f7": 0x41, "f8": 0x42,
    "f9": 0x43, "f10": 0x44, "f11": 0x57, "f12": 0x58,
}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.wintypes.LONG),
        ("dy", ctypes.wintypes.LONG),
        ("mouseData", ctypes.wintypes.DWORD),
        ("dwFlags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.wintypes.WORD),
        ("wScan", ctypes.wintypes.WORD),
        ("dwFlags", ctypes.wintypes.DWORD),
        ("time", ctypes.wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.wintypes.DWORD),
        ("wParamL", ctypes.wintypes.WORD),
        ("wParamH", ctypes.wintypes.WORD),
    ]


class INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.wintypes.DWORD),
        ("union", INPUT_UNION),
    ]


# ============================================================
# GameController
# ============================================================


class GameController:
    """游戏操控器 - 通过 DirectInput 模拟键鼠操作。

    所有操作都加入了人类化随机延迟，降低被检测风险。
    """

    def __init__(self, config: dict):
        self._config = self._normalize_config(config)
        ctrl_conf = self._config.get("controller", {})

        # 延迟参数
        action_delay = ctrl_conf.get("action_delay", {})
        self._action_delay_min = action_delay.get("min_ms", 50) / 1000.0
        self._action_delay_max = action_delay.get("max_ms", 150) / 1000.0

        click_delay = ctrl_conf.get("click_delay", {})
        self._click_delay_min = click_delay.get("min_ms", 30) / 1000.0
        self._click_delay_max = click_delay.get("max_ms", 80) / 1000.0

        self._humanize = ctrl_conf.get("humanize", True)

        # SendInput 函数
        self._send_input = ctypes.windll.user32.SendInput
        self._send_input.argtypes = [
            ctypes.c_uint,
            ctypes.POINTER(INPUT),
            ctypes.c_int,
        ]
        self._send_input.restype = ctypes.c_uint

        # 屏幕尺寸（用于绝对坐标鼠标移动）
        self._screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        self._screen_h = ctypes.windll.user32.GetSystemMetrics(1)

        logger.info(
            f"GameController 已初始化 | 屏幕: {self._screen_w}x{self._screen_h} | "
            f"人类化延迟: {self._humanize}"
        )

    @staticmethod
    def _normalize_config(config) -> dict:
        if isinstance(config, dict):
            return config
        settings = getattr(config, "settings", None)
        if isinstance(settings, dict):
            return settings
        return {}

    # ============ 基础延迟 ============

    def _random_delay(self, min_s: float, max_s: float):
        """人类化随机延迟"""
        if self._humanize:
            delay = random.uniform(min_s, max_s)
            time.sleep(delay)

    def _action_pause(self):
        """操作间的通用延迟"""
        self._random_delay(self._action_delay_min, self._action_delay_max)

    def _click_pause(self):
        """点击按下和释放之间的延迟"""
        self._random_delay(self._click_delay_min, self._click_delay_max)

    # ============ 底层 SendInput ============

    def _send_keyboard_input(self, scan_code: int, key_up: bool = False):
        """发送键盘 DirectInput 扫描码"""
        flags = KEYEVENTF_SCANCODE
        if key_up:
            flags |= KEYEVENTF_KEYUP

        ki = KEYBDINPUT(
            wVk=0,
            wScan=scan_code,
            dwFlags=flags,
            time=0,
            dwExtraInfo=ctypes.pointer(ctypes.c_ulong(0)),
        )
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.union.ki = ki
        sent = self._send_input(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        if sent != 1:
            err = ctypes.GetLastError()
            logger.warning(f"SendInput 键盘事件发送失败: sent={sent}, err={err}")

    def _send_mouse_input(
        self,
        flags: int,
        dx: int = 0,
        dy: int = 0,
        mouse_data: int = 0,
    ):
        """发送鼠标输入"""
        mi = MOUSEINPUT(
            dx=dx,
            dy=dy,
            mouseData=mouse_data,
            dwFlags=flags,
            time=0,
            dwExtraInfo=ctypes.pointer(ctypes.c_ulong(0)),
        )
        inp = INPUT(type=INPUT_MOUSE)
        inp.union.mi = mi
        sent = self._send_input(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        if sent != 1:
            err = ctypes.GetLastError()
            logger.warning(
                f"SendInput 鼠标事件发送失败: sent={sent}, err={err}, flags={flags}, dx={dx}, dy={dy}"
            )

    # ============ 键盘操作 ============

    def key_down(self, key: str):
        """按下键盘按键"""
        scan = self._resolve_scan_code(key)
        if scan is not None:
            self._send_keyboard_input(scan, key_up=False)

    def key_up(self, key: str):
        """释放键盘按键"""
        scan = self._resolve_scan_code(key)
        if scan is not None:
            self._send_keyboard_input(scan, key_up=True)

    def key_press(self, key: str, hold_ms: int = 0):
        """按下并释放一个按键。

        Args:
            key: 按键名称（如 'e', 'tab', 'space'）或 'lmb'/'rmb'
            hold_ms: 按住时间（毫秒），0表示点按
        """
        if key in ("lmb", "mouse_left"):
            self.mouse_click(hold_ms=hold_ms)
            return
        if key in ("rmb", "mouse_right"):
            self.mouse_right_click(hold_ms=hold_ms)
            return

        self.key_down(key)
        if hold_ms > 0:
            time.sleep(hold_ms / 1000.0)
        else:
            self._click_pause()
        self.key_up(key)
        self._action_pause()

    def _resolve_scan_code(self, key: str) -> Optional[int]:
        """将按键名称转换为扫描码"""
        key_lower = key.lower().strip()
        scan = SCAN_CODES.get(key_lower)
        if scan is None:
            # 尝试直接用整数
            try:
                scan = int(key, 0)
            except (ValueError, TypeError):
                logger.warning(f"未知按键: '{key}'")
                return None
        return scan

    # ============ 鼠标操作 ============

    def mouse_move(self, x: int, y: int, absolute: bool = True):
        """移动鼠标到指定位置。

        Args:
            x, y: 目标坐标
            absolute: True 为屏幕绝对坐标，False 为相对移动
        """
        if absolute:
            x = max(0, min(int(x), self._screen_w - 1))
            y = max(0, min(int(y), self._screen_h - 1))
            # Windows 绝对坐标需要归一化到 0-65535
            nx = int(round(x * 65535 / max(1, self._screen_w - 1)))
            ny = int(round(y * 65535 / max(1, self._screen_h - 1)))
            self._send_mouse_input(
                MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, dx=nx, dy=ny
            )
        else:
            self._send_mouse_input(MOUSEEVENTF_MOVE, dx=x, dy=y)

    def _get_cursor_pos(self) -> Tuple[int, int]:
        point = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def _cursor_is_near(self, x: int, y: int, tolerance: int = 3) -> bool:
        cur_x, cur_y = self._get_cursor_pos()
        return abs(cur_x - x) <= tolerance and abs(cur_y - y) <= tolerance

    def mouse_move_force(self, x: int, y: int) -> bool:
        """强制移动鼠标到屏幕坐标，失败时自动回退其他方案。"""
        x = max(0, min(int(x), self._screen_w - 1))
        y = max(0, min(int(y), self._screen_h - 1))

        cur_x, cur_y = self._get_cursor_pos()
        
        # 方案1: SetCursorPos
        ok = bool(ctypes.windll.user32.SetCursorPos(x, y))
        time.sleep(0.02)
        if self._cursor_is_near(x, y):
            return True

        # 如果 SetCursorPos 声称成功但实际未移动（后台窗口常见问题）
        if ok:
            logger.debug(f"SetCursorPos 返回成功但鼠标未到位: 目标=({x},{y}) 当前=({cur_x},{cur_y})")

        # 方案2: SendInput 绝对移动
        self.mouse_move(x, y, absolute=True)
        time.sleep(0.02)
        cur_x, cur_y = self._get_cursor_pos()
        if self._cursor_is_near(x, y):
            logger.debug("SetCursorPos失败后，SendInput绝对移动成功")
            return True
        logger.debug(f"SendInput绝对移动后: ({cur_x}, {cur_y}), 目标: ({x}, {y})")

        # 方案3: 平滑移动兜底（绝对坐标）
        self.mouse_move_smooth(x, y, duration_ms=120, steps=8)
        time.sleep(0.02)
        cur_x, cur_y = self._get_cursor_pos()
        if self._cursor_is_near(x, y, tolerance=8):
            logger.debug("SetCursorPos/绝对移动失败后，平滑移动兜底成功")
            return True
        logger.debug(f"平滑绝对移动后: ({cur_x}, {cur_y}), 目标: ({x}, {y})")

        # 方案4: 尝试多次 SendInput（有时需要多次尝试）
        for attempt in range(3):
            self.mouse_move(x, y, absolute=True)
            time.sleep(0.03)
            cur_x, cur_y = self._get_cursor_pos()
            if self._cursor_is_near(x, y, tolerance=10):
                logger.debug(f"多次SendInput尝试后成功 (第{attempt+1}次)")
                return True
        logger.debug(f"多次SendInput后: ({cur_x}, {cur_y}), 目标: ({x}, {y})")

        # 方案5: 使用相对移动（终极回退）
        logger.warning("绝对移动全部失败，尝试相对移动")
        start_x, start_y = self._get_cursor_pos()
        logger.debug(f"相对移动起点: ({start_x}, {start_y}), 目标: ({x}, {y})")
        
        self.mouse_move_smooth(x, y, duration_ms=150, steps=12, use_relative=True)
        time.sleep(0.03)
        
        end_x, end_y = self._get_cursor_pos()
        logger.debug(f"相对移动后: ({end_x}, {end_y}), 实际移动: ({end_x-start_x}, {end_y-start_y})")
        
        if self._cursor_is_near(x, y, tolerance=15):
            logger.info(f"相对移动成功: ({start_x},{start_y}) → ({end_x},{end_y})")
            return True

        err = ctypes.windll.kernel32.GetLastError()
        logger.error(
            f"鼠标移动完全失败: 目标=({x},{y}) 当前=({end_x},{end_y}) setpos_ok={ok} err={err}"
        )
        logger.error("所有移动方案均失败，可能是权限问题或安全软件拦截")
        logger.error("建议: 1) 以管理员权限运行  2) 检查安全软件  3) 手动将鼠标移到目标位置")
        return False

    def mouse_move_smooth(
        self,
        x: int,
        y: int,
        duration_ms: int = 200,
        steps: int = 15,
        use_relative: bool = False,
    ):
        """平滑移动鼠标到目标位置（模拟人类轨迹）
        
        Args:
            x, y: 目标坐标
            duration_ms: 移动持续时间
            steps: 移动步数
            use_relative: 使用相对移动（当绝对移动被阻止时）
        """
        # 获取当前鼠标位置
        point = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
        start_x, start_y = point.x, point.y

        step_delay = duration_ms / 1000.0 / steps

        for i in range(1, steps + 1):
            t = i / steps
            # 贝塞尔缓动
            t_ease = t * t * (3 - 2 * t)  # smoothstep
            cur_x = int(start_x + (x - start_x) * t_ease)
            cur_y = int(start_y + (y - start_y) * t_ease)

            # 加入微小随机偏移
            if self._humanize and i < steps:
                cur_x += random.randint(-2, 2)
                cur_y += random.randint(-2, 2)

            if use_relative:
                # 相对移动：计算偏移量
                prev_x, prev_y = self._get_cursor_pos()
                dx = cur_x - prev_x
                dy = cur_y - prev_y
                self.mouse_move(dx, dy, absolute=False)
            else:
                # 绝对移动
                self.mouse_move(cur_x, cur_y, absolute=True)
            
            time.sleep(step_delay)

    def mouse_click(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        hold_ms: int = 0,
    ):
        """鼠标左键点击。

        Args:
            x, y: 点击位置（None 则在当前位置点击）
            hold_ms: 按住时间
        """
        if x is not None and y is not None:
            self.mouse_move_smooth(x, y)
            self._random_delay(0.02, 0.05)

        self._send_mouse_input(MOUSEEVENTF_LEFTDOWN)
        if hold_ms > 0:
            time.sleep(hold_ms / 1000.0)
        else:
            self._click_pause()
        self._send_mouse_input(MOUSEEVENTF_LEFTUP)
        self._action_pause()

    def mouse_right_click(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        hold_ms: int = 0,
    ):
        """鼠标右键点击"""
        if x is not None and y is not None:
            self.mouse_move_smooth(x, y)
            self._random_delay(0.02, 0.05)

        self._send_mouse_input(MOUSEEVENTF_RIGHTDOWN)
        if hold_ms > 0:
            time.sleep(hold_ms / 1000.0)
        else:
            self._click_pause()
        self._send_mouse_input(MOUSEEVENTF_RIGHTUP)
        self._action_pause()

    def mouse_scroll(self, amount: int):
        """鼠标滚轮滚动。

        Args:
            amount: 正数向上，负数向下（120 为一个标准单位）
        """
        self._send_mouse_input(MOUSEEVENTF_WHEEL, mouse_data=amount)
        self._action_pause()

    # ============ 复合操作 ============

    def click_at(self, x: int, y: int, double: bool = False):
        """点击指定坐标位置"""
        self.mouse_click(x, y)
        if double:
            self._random_delay(0.05, 0.1)
            self.mouse_click(x, y)

    def drag(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        duration_ms: int = 300,
    ):
        """鼠标拖拽操作"""
        self.mouse_move_smooth(start_x, start_y)
        self._random_delay(0.02, 0.05)
        self._send_mouse_input(MOUSEEVENTF_LEFTDOWN)
        time.sleep(0.05)
        self.mouse_move_smooth(end_x, end_y, duration_ms=duration_ms)
        time.sleep(0.05)
        self._send_mouse_input(MOUSEEVENTF_LEFTUP)
        self._action_pause()

    def right_drag_relative(self, dx: int, dy: int, duration_ms: int = 400):
        """按住右键并相对拖拽，用于旋转游戏视角。

        Args:
            dx: 水平偏移像素（正=向右转，负=向左转）
            dy: 垂直偏移像素（正=向下看，负=向上看）
            duration_ms: 拖拽持续时间
        """
        steps = max(8, duration_ms // 20)
        step_delay = duration_ms / 1000.0 / steps

        self._send_mouse_input(MOUSEEVENTF_RIGHTDOWN)
        time.sleep(0.04)

        step_dx = dx / steps
        step_dy = dy / steps
        for i in range(steps):
            jitter_x = random.randint(-1, 1) if self._humanize else 0
            jitter_y = random.randint(-1, 1) if self._humanize else 0
            self._send_mouse_input(
                MOUSEEVENTF_MOVE,
                dx=int(step_dx) + jitter_x,
                dy=int(step_dy) + jitter_y,
            )
            time.sleep(step_delay)

        self._send_mouse_input(MOUSEEVENTF_RIGHTUP)
        self._action_pause()

    def execute_key_sequence(self, sequence: list, loop: bool = False):
        """执行按键序列（用于连招等）。

        Args:
            sequence: [{"key": "e", "hold": 0, "wait": 500}, ...]
            loop: 是否循环（外部需自行控制停止）
        """
        for step in sequence:
            key = step.get("key", "")
            hold = step.get("hold", 0)
            wait = step.get("wait", 200)

            logger.debug(f"按键序列: {key} (hold={hold}ms, wait={wait}ms)")
            self.key_press(key, hold_ms=hold)

            if wait > 0:
                # 加入随机波动
                jitter = random.uniform(-0.05, 0.05) if self._humanize else 0
                time.sleep(wait / 1000.0 * (1 + jitter))

    # ============ 窗口管理 ============

    def focus_game_window(self, window_title: str = "鸣潮") -> bool:
        """将游戏窗口置于前台（增强版，处理后台窗口权限限制）"""
        try:
            hwnd = ctypes.windll.user32.FindWindowW(None, window_title)
            if hwnd == 0:
                logger.warning(f"未找到窗口: {window_title}")
                return False
            
            # 方法1: 标准前台激活
            ctypes.windll.user32.SetForegroundWindow(hwnd)
            time.sleep(0.15)
            
            # 检查是否成功
            foreground_hwnd = ctypes.windll.user32.GetForegroundWindow()
            if foreground_hwnd == hwnd:
                logger.info(f"已将窗口 '{window_title}' 置于前台")
                return True
            
            # 方法2: 组合技巧（解决 Windows 10/11 的前台窗口限制）
            # 先最小化再恢复，可以绕过某些限制
            SW_MINIMIZE = 6
            SW_RESTORE = 9
            ctypes.windll.user32.ShowWindow(hwnd, SW_MINIMIZE)
            time.sleep(0.05)
            ctypes.windll.user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.1)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
            time.sleep(0.15)
            
            foreground_hwnd = ctypes.windll.user32.GetForegroundWindow()
            if foreground_hwnd == hwnd:
                logger.info(f"已将窗口 '{window_title}' 置于前台（使用恢复技巧）")
                return True
            
            # 方法3: 使用 Alt 键技巧
            # 按下 Alt 键会临时允许 SetForegroundWindow 成功
            ctypes.windll.user32.keybd_event(0x12, 0, 0, 0)  # Alt down
            time.sleep(0.02)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
            time.sleep(0.1)
            ctypes.windll.user32.keybd_event(0x12, 0, 2, 0)  # Alt up
            time.sleep(0.15)
            
            foreground_hwnd = ctypes.windll.user32.GetForegroundWindow()
            if foreground_hwnd == hwnd:
                logger.info(f"已将窗口 '{window_title}' 置于前台（使用Alt技巧）")
                return True
            
            logger.warning(f"无法将窗口 '{window_title}' 置于前台（可能被系统安全策略阻止）")
            return False
            
        except Exception as e:
            logger.error(f"聚焦窗口失败: {e}")
            return False
