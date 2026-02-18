"""
屏幕截取模块
基于 dxcam (DXGI Desktop Duplication) 实现高性能截屏。
备选方案使用 mss 作为兼容后备。
"""

import time
from typing import Optional, Tuple

import numpy as np
from loguru import logger
import ctypes


class ScreenCapture:
    """高性能屏幕截取器。

    优先使用 dxcam（Windows DXGI，最高 240fps），
    如果 dxcam 不可用则回退到 mss。
    """

    def __init__(self, config: dict):
        self._config = self._normalize_config(config)
        game_conf = self._config.get("game", {})
        self._target_width = game_conf.get("resolution", {}).get("width", 1920)
        self._target_height = game_conf.get("resolution", {}).get("height", 1080)
        self._fps = game_conf.get("capture_fps", 30)
        self._window_title = game_conf.get("window_title", "鸣潮")

        self._backend: str = "none"
        self._camera = None  # dxcam camera object
        self._sct = None  # mss instance
        self._region: Optional[Tuple[int, int, int, int]] = None  # (left, top, right, bottom)
        self._screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        self._screen_h = ctypes.windll.user32.GetSystemMetrics(1)
        
        # 设置 DPI 感知，确保坐标系统一致
        self._setup_dpi_awareness()

        self._init_backend()

    @staticmethod
    def _normalize_config(config) -> dict:
        if isinstance(config, dict):
            return config
        settings = getattr(config, "settings", None)
        if isinstance(settings, dict):
            return settings
        return {}
    
    def _setup_dpi_awareness(self):
        """设置进程为 DPI 感知，确保截图和鼠标坐标使用相同的坐标系统"""
        try:
            # 尝试设置为 Per-Monitor DPI Aware V2 (Windows 10 1703+)
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
            logger.debug("DPI感知: 已设置为 Per-Monitor V2")
        except Exception:
            try:
                # 回退到 Per-Monitor DPI Aware (Windows 8.1+)
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
                logger.debug("DPI感知: 已设置为 Per-Monitor V1")
            except Exception:
                try:
                    # 回退到 System DPI Aware (Windows Vista+)
                    ctypes.windll.user32.SetProcessDPIAware()
                    logger.debug("DPI感知: 已设置为 System DPI Aware")
                except Exception as e:
                    logger.warning(f"无法设置DPI感知: {e}")
                    logger.warning("在高DPI屏幕上可能出现坐标偏移问题")

    def _init_backend(self):
        """初始化截图后端，优先 dxcam"""
        # 尝试 dxcam
        try:
            import dxcam

            self._camera = dxcam.create(output_color="BGR")
            self._backend = "dxcam"
            logger.info(f"屏幕截取后端: dxcam (目标 {self._fps}fps)")
            
            # 测试截图尺寸
            test_frame = self._camera.grab()
            if test_frame is not None:
                h, w = test_frame.shape[:2]
                logger.info(f"截图测试: 实际尺寸={w}x{h} | 屏幕分辨率={self._screen_w}x{self._screen_h}")
                if w != self._screen_w or h != self._screen_h:
                    scale_x = self._screen_w / w
                    scale_y = self._screen_h / h
                    logger.warning(
                        f"检测到DPI缩放: X={scale_x:.2f}x, Y={scale_y:.2f} "
                        f"(截图:{w}x{h} vs 屏幕:{self._screen_w}x{self._screen_h})"
                    )
                    logger.warning("这可能导致坐标偏移，程序会自动补偿")
            return
        except ImportError:
            logger.debug("dxcam 未安装，尝试 mss")
        except Exception as e:
            logger.warning(f"dxcam 初始化失败: {e}，尝试 mss")

        # 回退到 mss
        try:
            import mss

            self._sct = mss.mss()
            self._backend = "mss"
            logger.info("屏幕截取后端: mss")
            
            # 测试截图尺寸
            test_shot = self._sct.grab(self._sct.monitors[1])
            w, h = test_shot.width, test_shot.height
            logger.info(f"截图测试: 实际尺寸={w}x{h} | 屏幕分辨率={self._screen_w}x{self._screen_h}")
            if w != self._screen_w or h != self._screen_h:
                scale_x = self._screen_w / w
                scale_y = self._screen_h / h
                logger.warning(
                    f"检测到DPI缩放: X={scale_x:.2f}x, Y={scale_y:.2f} "
                    f"(截图:{w}x{h} vs 屏幕:{self._screen_w}x{self._screen_h})"
                )
                logger.warning("这可能导致坐标偏移，程序会自动补偿")
        except ImportError:
            logger.error("mss 也未安装，截屏模块不可用!")
            self._backend = "none"

    def find_game_window(self) -> Optional[Tuple[int, int, int, int]]:
        """查找游戏窗口位置，返回 (left, top, right, bottom)。

        使用 win32gui 查找窗口标题匹配的窗口。
        """
        try:
            import ctypes
            import ctypes.wintypes

            # FindWindow
            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowW(None, self._window_title)

            if hwnd == 0:
                # 尝试模糊匹配
                logger.debug(f"未找到窗口: '{self._window_title}'，尝试枚举窗口")
                hwnd = self._find_window_fuzzy()

            if hwnd and hwnd != 0:
                rect = ctypes.wintypes.RECT()
                user32.GetClientRect(hwnd, ctypes.byref(rect))
                
                width = rect.right - rect.left
                height = rect.bottom - rect.top
                
                # 过滤掉过小的窗口（可能是隐藏窗口/启动器等）
                if width < 400 or height < 300:
                    logger.warning(f"找到窗口 '{self._window_title}' 但尺寸过小 ({width}x{height})，尝试寻找其他窗口...")
                    hwnd = self._find_window_fuzzy()
                    if hwnd:
                        user32.GetClientRect(hwnd, ctypes.byref(rect))
                        width = rect.right - rect.left
                        height = rect.bottom - rect.top
                
                if width < 400 or height < 300:
                    logger.warning(f"最终窗口尺寸仍过小 ({width}x{height})，放弃窗口定位，使用全屏")
                    self._region = None
                    return None

                # 获取窗口在屏幕上的实际位置
                point = ctypes.wintypes.POINT(0, 0)
                user32.ClientToScreen(hwnd, ctypes.byref(point))

                left = point.x
                top = point.y
                right = left + rect.right
                bottom = top + rect.bottom

                self._region = self._sanitize_region((left, top, right, bottom))
                logger.info(
                    f"游戏窗口已定位: {self._region} "
                    f"[{rect.right}x{rect.bottom}]"
                )
                return self._region

        except Exception as e:
            logger.warning(f"查找游戏窗口失败: {e}")

        logger.warning("未找到游戏窗口，将截取全屏")
        self._region = None
        return None

    def _find_window_fuzzy(self) -> Optional[int]:
        """模糊匹配窗口标题"""
        try:
            import ctypes

            EnumWindowsProc = ctypes.WINFUNCTYPE(
                ctypes.c_bool, ctypes.c_int, ctypes.POINTER(ctypes.c_int)
            )

            found_hwnd = [0]
            target = self._window_title.lower()

            def callback(hwnd, _):
                length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
                    title = buff.value.lower()
                    if "每日任务agent" in title or "task agent" in title:
                        return True
                    if target in title or "wuthering" in title:
                        if ctypes.windll.user32.IsWindowVisible(hwnd):
                            # 增加尺寸过滤，避免选中 1x1 或极小窗口
                            r = ctypes.wintypes.RECT()
                            ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(r))
                            w, h = r.right - r.left, r.bottom - r.top
                            if w > 400 and h > 300:
                                found_hwnd[0] = hwnd
                                return False  # 停止枚举
                return True

            ctypes.windll.user32.EnumWindows(EnumWindowsProc(callback), 0)
            return found_hwnd[0] if found_hwnd[0] != 0 else None

        except Exception:
            return None

    def grab(self) -> Optional[np.ndarray]:
        """截取一帧画面。

        Returns:
            BGR 格式的 numpy 数组 (H, W, 3)，失败返回 None。
        """
        if self._backend == "dxcam":
            return self._grab_dxcam()
        elif self._backend == "mss":
            return self._grab_mss()
        else:
            logger.error("无可用截屏后端")
            return None

    def _grab_dxcam(self) -> Optional[np.ndarray]:
        """使用 dxcam 截屏"""
        try:
            region = self._sanitize_region(self._region)  # (left, top, right, bottom) or None
            frame = self._camera.grab(region=region)
            if frame is not None:
                return frame  # 已经是 BGR numpy array
            # dxcam 返回 None 表示画面无变化，重试
            time.sleep(0.01)
            return self._camera.grab(region=region)
        except Exception as e:
            logger.error(f"dxcam 截屏失败: {e}")
            # 区域异常时回退全屏一次，避免持续卡死
            self._region = None
            try:
                return self._camera.grab(region=None)
            except Exception:
                return None

    def _grab_mss(self) -> Optional[np.ndarray]:
        """使用 mss 截屏"""
        try:
            import cv2

            if self._region:
                left, top, right, bottom = self._region
                monitor = {
                    "left": left,
                    "top": top,
                    "width": right - left,
                    "height": bottom - top,
                }
            else:
                monitor = self._sct.monitors[1]  # 主显示器

            screenshot = self._sct.grab(monitor)
            frame = np.array(screenshot)
            # mss 返回 BGRA，转 BGR
            frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
            return frame
        except Exception as e:
            logger.error(f"mss 截屏失败: {e}")
            return None

    def start_stream(self):
        """启动 dxcam 连续截屏流（仅 dxcam 支持）"""
        if self._backend == "dxcam" and self._camera:
            try:
                self._camera.start(
                    region=self._region,
                    target_fps=self._fps,
                    video_mode=True,
                )
                logger.info(f"dxcam 流模式已启动，目标帧率: {self._fps}")
            except Exception as e:
                logger.warning(f"dxcam 流模式启动失败: {e}")

    def stop_stream(self):
        """停止 dxcam 连续截屏流"""
        if self._backend == "dxcam" and self._camera:
            try:
                self._camera.stop()
                logger.info("dxcam 流模式已停止")
            except Exception:
                pass

    def get_latest_frame(self) -> Optional[np.ndarray]:
        """从 dxcam 流中获取最新帧（流模式下使用）"""
        if self._backend == "dxcam" and self._camera:
            return self._camera.get_latest_frame()
        return self.grab()

    def release(self):
        """释放资源"""
        self.stop_stream()
        if self._backend == "dxcam" and self._camera:
            try:
                del self._camera
                self._camera = None
            except Exception:
                pass
        if self._sct:
            self._sct.close()
            self._sct = None
        logger.info("屏幕截取资源已释放")

    def _sanitize_region(
        self,
        region: Optional[Tuple[int, int, int, int]],
    ) -> Optional[Tuple[int, int, int, int]]:
        """将区域裁剪到当前屏幕范围，避免 dxcam Invalid Region。"""
        if not region:
            return None

        left, top, right, bottom = region
        left = max(0, min(int(left), self._screen_w - 1))
        top = max(0, min(int(top), self._screen_h - 1))
        right = max(1, min(int(right), self._screen_w))
        bottom = max(1, min(int(bottom), self._screen_h))

        if right <= left or bottom <= top:
            logger.warning("截图区域无效，回退全屏截图")
            return None

        return (left, top, right, bottom)
