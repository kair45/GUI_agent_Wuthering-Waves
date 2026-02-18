"""
任务调度器 - 初始化所有模块并驱动状态机
"""

import time
import threading
from typing import Optional

from loguru import logger

from src.config_manager import ConfigManager
from src.core.state_machine import GameState, StateMachine
from src.tasks.dungeon_task import (
    IdleHandler,
    PreBattleHandler,
    CombatHandler,
    PostBattleHandler,
    FinishedHandler,
    ErrorHandler,
)


class TaskScheduler:
    """任务调度器

    职责:
    1. 初始化各子模块（Vision, Controller, CombatEngine, VLMNavigator 等）
    2. 注入到 StateMachineContext
    3. 注册状态处理器
    4. 驱动主循环
    """

    def __init__(self, config: Optional[ConfigManager] = None):
        self._config = config or ConfigManager.get_instance()
        self._sm = StateMachine()
        self._thread: Optional[threading.Thread] = None

        # 子模块（延迟初始化）
        self._vision = None
        self._controller = None
        self._combat_engine = None
        self._vlm_navigator = None
        self._pre_battle_runner = None
        self._post_battle_runner = None

        self._initialized = False

    @property
    def state_machine(self) -> StateMachine:
        return self._sm

    def initialize(self):
        """初始化所有子模块"""
        if self._initialized:
            return

        logger.info("=== 初始化任务调度器 ===")

        # 1. 视觉管道
        self._init_vision()

        # 2. 游戏控制器
        self._init_controller()

        # 3. 战斗引擎
        self._init_combat_engine()

        # 4. VLM 导航器
        self._init_vlm_navigator()

        # 5. 模板点击序列
        self._init_click_sequences()

        # 6. 注入到 context
        ctx = self._sm.context
        ctx.config = self._config
        ctx.vision = self._vision
        ctx.controller = self._controller
        ctx.combat_engine = self._combat_engine
        ctx.vlm_navigator = self._vlm_navigator
        ctx.pre_battle_runner = self._pre_battle_runner
        ctx.post_battle_runner = self._post_battle_runner

        # 7. 注册状态处理器
        self._sm.register_handler(GameState.IDLE, IdleHandler())
        self._sm.register_handler(GameState.PRE_BATTLE, PreBattleHandler())
        self._sm.register_handler(GameState.COMBAT, CombatHandler())
        self._sm.register_handler(GameState.POST_BATTLE, PostBattleHandler())
        self._sm.register_handler(GameState.FINISHED, FinishedHandler())
        self._sm.register_handler(GameState.ERROR, ErrorHandler())

        self._initialized = True
        logger.info("=== 任务调度器初始化完成 ===")

    def _init_vision(self):
        """初始化视觉管道"""
        try:
            from src.vision.screen_capture import ScreenCapture
            from src.vision.template_matcher import TemplateMatcher

            capture = ScreenCapture(self._config)
            template = TemplateMatcher(self._config)

            # 简单的 vision 容器
            class VisionPipeline:
                def __init__(self, capture, template):
                    self.capture = capture
                    self.template = template

            self._vision = VisionPipeline(capture, template)
            logger.info("视觉管道初始化完成")

        except Exception as e:
            logger.error(f"视觉管道初始化失败: {e}")
            # 创建空白占位
            class DummyVision:
                class DummyCapture:
                    def grab(self): return None
                class DummyTemplate:
                    def add_template(self, *a, **k): pass
                    def match(self, *a, **k): return None
                    def match_best(self, *a, **k): return None
                capture = DummyCapture()
                template = DummyTemplate()
            self._vision = DummyVision()

    def _init_controller(self):
        """初始化游戏控制器"""
        try:
            from src.action.game_controller import GameController
            self._controller = GameController(self._config)
            logger.info("游戏控制器初始化完成")
        except Exception as e:
            logger.error(f"游戏控制器初始化失败: {e}")

            class DummyController:
                def click_at(self, x, y): pass
                def key_press(self, key, hold_ms=0): pass
                def key_down(self, key): pass
                def key_up(self, key): pass
                def mouse_move(self, x, y): pass
            self._controller = DummyController()

    def _init_combat_engine(self):
        """初始化战斗引擎"""
        try:
            from src.action.combat_engine import CombatEngine
            self._combat_engine = CombatEngine(
                self._config, self._controller, self._vision
            )
            logger.info("战斗引擎初始化完成")
        except Exception as e:
            logger.error(f"战斗引擎初始化失败: {e}")
            self._combat_engine = None

    def _init_vlm_navigator(self):
        """初始化 VLM 导航器"""
        vlm_conf = self._config.get_vlm_config()
        api_key = self._config.get_vlm_api_key()

        if not api_key:
            logger.info("VLM API 未配置，VLM导航不可用（可使用template模式）")
            self._vlm_navigator = None
            return

        try:
            from src.action.vlm_navigator import VLMNavigator
            self._vlm_navigator = VLMNavigator(
                self._config, self._controller, self._vision.capture
            )
            logger.info("VLM导航器初始化完成")
            # 将VLM注入战斗引擎，用于战斗结束的视觉判断
            if self._combat_engine is not None:
                self._combat_engine.set_vlm_navigator(self._vlm_navigator)
        except Exception as e:
            logger.error(f"VLM导航器初始化失败: {e}")
            self._vlm_navigator = None

    def _init_click_sequences(self):
        """初始化模板点击序列"""
        try:
            from src.action.click_sequence import ClickSequenceRunner

            pre_config = self._config.get_pre_battle_config()
            post_config = self._config.get_post_battle_config()

            pre_dir = pre_config.get("template_dir", "assets/pre_battle")
            post_dir = post_config.get("template_dir", "assets/post_battle")

            self._pre_battle_runner = ClickSequenceRunner(
                pre_dir, self._vision, self._controller, pre_config
            )
            self._post_battle_runner = ClickSequenceRunner(
                post_dir, self._vision, self._controller, post_config
            )

            logger.info(
                f"点击序列初始化完成 | 战前: {self._pre_battle_runner.total_steps}步 | "
                f"战后: {self._post_battle_runner.total_steps}步"
            )
        except Exception as e:
            logger.error(f"点击序列初始化失败: {e}")
            self._pre_battle_runner = None
            self._post_battle_runner = None

    # ============ 任务控制 ============

    def run_task(
        self,
        combo_id: str = "default",
        loop_count: int = 1,
        pre_battle_mode: str = "template",
        post_battle_mode: str = "template",
        blocking: bool = True,
    ):
        """启动任务"""
        self.initialize()

        self._locate_game_window()

        if pre_battle_mode != "vlm" or post_battle_mode != "vlm":
            raise RuntimeError("当前配置仅支持vlm导航（战前/战后都必须为vlm）")

        # 校验（VLM模式必须可用，不回退template）
        if pre_battle_mode == "vlm" and self._vlm_navigator is None:
            raise RuntimeError("战前导航设置为vlm，但VLM未配置或初始化失败")
        if post_battle_mode == "vlm" and self._vlm_navigator is None:
            raise RuntimeError("战后导航设置为vlm，但VLM未配置或初始化失败")

        self._sm.start(
            combo_id=combo_id,
            loop_count=loop_count,
            pre_battle_mode=pre_battle_mode,
            post_battle_mode=post_battle_mode,
        )

        if blocking:
            self._sm.run_blocking()
        else:
            self._thread = threading.Thread(
                target=self._sm.run_blocking, daemon=True
            )
            self._thread.start()

    def _locate_game_window(self):
        """在任务启动前尽量锁定游戏窗口区域截图。"""
        try:
            capture = getattr(self._vision, "capture", None)
            if capture and hasattr(capture, "find_game_window"):
                region = capture.find_game_window()
                if region:
                    logger.info(f"已锁定游戏窗口截图区域: {region}")
                else:
                    logger.warning("未锁定到游戏窗口，将使用全屏截图")
        except Exception as e:
            logger.warning(f"锁定游戏窗口失败: {e}")

    def stop_task(self, reason: str = "用户停止"):
        self._sm.stop(reason)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def pause_task(self):
        self._sm.pause()

    def resume_task(self):
        self._sm.resume()

    def get_status(self) -> dict:
        status = self._sm.get_status()
        status["vlm_available"] = (
            self._vlm_navigator is not None
            and self._vlm_navigator.is_available
        )
        status["pre_battle_templates"] = (
            self._pre_battle_runner.total_steps
            if self._pre_battle_runner else 0
        )
        status["post_battle_templates"] = (
            self._post_battle_runner.total_steps
            if self._post_battle_runner else 0
        )
        return status

    def get_preview_frame(self):
        """获取一帧用于GUI实时预览。"""
        try:
            capture = getattr(self._vision, "capture", None)
            if capture and hasattr(capture, "grab"):
                return capture.grab()
        except Exception:
            return None
        return None
