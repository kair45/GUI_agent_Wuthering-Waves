"""
战斗引擎 (fixed-only)
按配置的按键序列循环执行连招，通过模板匹配检测战斗结束。
"""

import time
import threading
import random
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from loguru import logger

from src.config_manager import ConfigManager


class CombatEngine:
    """战斗引擎 - 仅 fixed 模式。

    精细延迟:
    - hold: 按键按住时间（ms），用于长按重攻击
    - wait_after: 操作完成后等待时间（ms），包含动画/CD
    """

    def __init__(self, config: ConfigManager, controller, vision):
        self._config = config
        self._controller = controller
        self._vision = vision

        # 战斗流程配置
        combat_flow = config.get_combat_flow_config()
        self._end_templates_dir = combat_flow.get("end_templates_dir", "assets/combat_end")
        self._end_check_interval = combat_flow.get("end_check_interval", 2.0)
        self._end_confidence = combat_flow.get("end_confidence", 0.80)
        self._max_duration = combat_flow.get("max_duration", 300)

        # 连招配置
        self._combo_sequence: List[Dict[str, Any]] = []
        self._combo_loop: bool = True
        self._combo_name: str = ""

        # 运行时状态
        self._is_fighting: bool = False
        self._combat_start_time: float = 0.0
        self._combo_cycles: int = 0
        self._steps_since_check: int = 0
        self._stop_event = threading.Event()

        # 加载战斗结束检测模板
        self._end_templates: List[str] = []
        self._load_end_templates()

        # VLM战斗结束检测（可选，通过set_vlm_navigator注入）
        self._vlm_navigator = None
        self._vlm_check_interval: float = float(combat_flow.get("vlm_end_check_interval", 5.0))
        self._vlm_steps_since_check: int = 0

        logger.info("战斗引擎已初始化 (fixed模式)")

    def _load_end_templates(self):
        """加载战斗结束检测模板"""
        from pathlib import Path
        end_dir = Path(self._end_templates_dir)
        if not end_dir.exists():
            logger.debug(f"战斗结束模板目录不存在: {end_dir}")
            return

        exts = {".png", ".jpg", ".jpeg", ".bmp"}
        for filepath in sorted(end_dir.iterdir()):
            if filepath.suffix.lower() in exts:
                img = cv2.imread(str(filepath), cv2.IMREAD_COLOR)
                if img is not None:
                    key = f"_combat_end_{filepath.stem}"
                    self._vision.template.add_template(key, img)
                    self._end_templates.append(key)

        if self._end_templates:
            logger.info(f"已加载 {len(self._end_templates)} 个战斗结束模板")

    def set_vlm_navigator(self, vlm_navigator):
        """注入VLM导航器，用于战斗结束的视觉判断。"""
        self._vlm_navigator = vlm_navigator
        logger.info("[战斗引擎] VLM战斗结束检测已启用")

    def set_combo(self, combo_config: Dict[str, Any]):
        """设置连招配置"""
        self._combo_name = combo_config.get("name", "unnamed")
        self._combo_loop = combo_config.get("loop", True)
        self._combo_sequence = combo_config.get("sequence", [])
        logger.info(
            f"连招: {self._combo_name} ({len(self._combo_sequence)}步, 循环={self._combo_loop})"
        )

    def start_combat(self):
        self._is_fighting = True
        self._combat_start_time = time.time()
        self._combo_cycles = 0
        self._steps_since_check = 0
        self._vlm_steps_since_check = 0
        self._stop_event.clear()
        logger.info("战斗开始")

    def stop_combat(self):
        self._is_fighting = False
        self._stop_event.set()
        elapsed = time.time() - self._combat_start_time
        logger.info(f"战斗结束 | 持续: {elapsed:.1f}s | 连招循环: {self._combo_cycles}")

    @property
    def is_fighting(self) -> bool:
        return self._is_fighting

    def tick(self) -> str:
        """战斗一次迭代。

        Returns: "fighting" | "clear" | "timeout"
        """
        if not self._is_fighting:
            return "clear"

        elapsed = time.time() - self._combat_start_time
        if elapsed > self._max_duration:
            logger.warning(f"战斗超时 ({self._max_duration}s)")
            self.stop_combat()
            return "timeout"

        return self._tick_fixed()

    def _tick_fixed(self) -> str:
        """执行一轮连招"""
        if not self._combo_sequence:
            self._default_attack()
            return self._check_battle_end()

        for i, step in enumerate(self._combo_sequence):
            if self._stop_event.is_set():
                return "clear"

            key = step.get("key", "")
            hold = step.get("hold", 0)
            wait_after = step.get("wait_after", 200)
            desc = step.get("desc", "")

            logger.debug(f"连招[{self._combo_cycles}:{i}] {desc}: {key} (hold={hold}, wait={wait_after})")

            self._controller.key_press(key, hold_ms=hold)
            self._precise_wait(wait_after)

            # 定期检查战斗结束
            self._steps_since_check += 1
            steps_per_check = max(1, int(self._end_check_interval / 0.5))
            if self._steps_since_check >= steps_per_check:
                self._steps_since_check = 0
                status = self._check_battle_end()
                if status == "clear":
                    return "clear"

            # 定期调用VLM检测战斗结束（较模板检测频率更低）
            self._vlm_steps_since_check += 1
            vlm_steps_per_check = max(1, int(self._vlm_check_interval / 0.5))
            if self._vlm_steps_since_check >= vlm_steps_per_check:
                self._vlm_steps_since_check = 0
                if self._check_battle_end_vlm() == "clear":
                    return "clear"

        self._combo_cycles += 1
        return "fighting"

    def _default_attack(self):
        """无连招时的默认攻击"""
        for _ in range(4):
            self._controller.key_press("lmb")
            self._precise_wait(250)
        self._controller.key_press("e")
        self._precise_wait(1200)
        self._controller.key_press("tab")
        self._precise_wait(500)

    def _precise_wait(self, wait_ms: int):
        """精细等待，带微小抖动"""
        if wait_ms <= 0:
            return
        jitter = random.uniform(-0.03, 0.03)
        actual = wait_ms / 1000.0 * (1 + jitter)
        time.sleep(max(0.01, actual))

    def _check_battle_end(self) -> str:
        """模板匹配检测战斗是否结束"""
        if not self._end_templates:
            return "fighting"

        frame = self._vision.capture.grab()
        if frame is None:
            return "fighting"

        result = self._vision.template.match_best(
            frame, self._end_templates, threshold=self._end_confidence
        )
        if result:
            logger.info(f"检测到战斗结束: {result.template_name} ({result.confidence:.3f})")
            return "clear"

        return "fighting"

    def _check_battle_end_vlm(self) -> str:
        """使用VLM检测战斗是否结束（模板检测的补充）"""
        if self._vlm_navigator is None or not self._vlm_navigator.is_available:
            return "fighting"
        try:
            ended = self._vlm_navigator.check_combat_end()
            if ended:
                logger.info("[VLM检测] 战斗已结束")
                return "clear"
        except Exception as e:
            logger.warning(f"[VLM检测] 战斗结束检测异常: {e}")
        return "fighting"

    def run_blocking(self) -> str:
        """阻塞式运行直到战斗结束"""
        self.start_combat()
        result = "fighting"
        while self._is_fighting:
            result = self.tick()
            if result != "fighting":
                break
        return result
