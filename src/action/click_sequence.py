"""
图标点击序列引擎 (ClickSequenceRunner)
按文件名顺序加载模板截图，依次在屏幕上匹配并点击。
用于战斗前（进副本UI流程）和战斗后（领取奖励）阶段。
"""

import os
import time
from pathlib import Path
from typing import List, Optional, Tuple

from loguru import logger


class ClickStep:
    """单步点击信息"""

    def __init__(self, index: int, name: str, filepath: str):
        self.index = index
        self.name = name            # 文件名（去后缀）
        self.filepath = filepath     # 完整文件路径
        self.completed = False
        self.attempts = 0


class ClickSequenceRunner:
    """图标点击序列执行器。

    工作方式:
    1. 扫描指定目录下的所有图片文件，按文件名排序
    2. 依次将每张图片作为模板，在屏幕截图中查找匹配
    3. 找到后点击匹配位置，等待UI响应，进入下一步
    4. 所有图标点击完成后返回

    文件命名约定:
      01_打开地图.png
      02_选择副本.png
      03_确认进入.png
    按字母/数字序排列即为执行顺序。
    """

    def __init__(self, template_dir: str, vision, controller, config: dict):
        """
        Args:
            template_dir: 截图模板目录路径
            vision: VisionPipeline 实例（只用 capture + template_matcher）
            controller: GameController 实例
            config: 阶段配置（来自 flow.yaml 的 pre_battle 或 post_battle 节）
        """
        self._template_dir = Path(template_dir)
        self._vision = vision
        self._controller = controller

        self._confidence = config.get("confidence", 0.85)
        self._match_timeout = config.get("match_timeout", 15)
        self._click_delay = config.get("click_delay", 1.5)
        self._retry_on_fail = config.get("retry_on_fail", True)
        self._max_retries = config.get("max_retries", 3)

        # 加载步骤
        self._steps: List[ClickStep] = []
        self._current_step: int = 0
        self._load_steps()

    def _load_steps(self):
        """扫描目录加载所有模板图片"""
        if not self._template_dir.exists():
            logger.warning(f"模板目录不存在: {self._template_dir}")
            return

        image_extensions = {".png", ".jpg", ".jpeg", ".bmp"}
        files = sorted(
            f for f in self._template_dir.iterdir()
            if f.suffix.lower() in image_extensions
        )

        for idx, filepath in enumerate(files):
            name = filepath.stem  # 文件名不含后缀
            step = ClickStep(index=idx, name=name, filepath=str(filepath))
            self._steps.append(step)

            # 将图片加载到模板匹配器中
            import cv2
            img = cv2.imread(str(filepath), cv2.IMREAD_COLOR)
            if img is not None:
                template_key = f"_seq_{self._template_dir.name}_{idx}_{name}"
                self._vision.template.add_template(template_key, img)
                step._template_key = template_key
            else:
                logger.warning(f"无法读取模板图片: {filepath}")

        logger.info(
            f"已加载 {len(self._steps)} 个点击步骤 "
            f"(目录: {self._template_dir.name})"
        )
        for s in self._steps:
            logger.debug(f"  [{s.index}] {s.name}")

    @property
    def total_steps(self) -> int:
        return len(self._steps)

    @property
    def current_step_index(self) -> int:
        return self._current_step

    @property
    def is_complete(self) -> bool:
        return self._current_step >= len(self._steps)

    def reset(self):
        """重置序列（用于循环执行）"""
        self._current_step = 0
        for step in self._steps:
            step.completed = False
            step.attempts = 0

    def tick(self) -> str:
        """执行一步。

        Returns:
            "running"  - 还有步骤待执行
            "complete" - 全部步骤已完成
            "error"    - 当前步骤失败且超过重试上限
        """
        if self.is_complete:
            return "complete"

        if not self._steps:
            logger.info("无点击步骤，直接完成")
            return "complete"

        step = self._steps[self._current_step]
        step.attempts += 1

        logger.info(
            f"[点击序列] 步骤 {step.index + 1}/{self.total_steps}: "
            f"{step.name} (第{step.attempts}次尝试)"
        )

        # 截图
        frame = self._vision.capture.grab()
        if frame is None:
            logger.warning("截图失败")
            time.sleep(1)
            return "running"

        # 模板匹配
        template_key = getattr(step, "_template_key", "")
        if not template_key:
            logger.error(f"步骤 {step.name} 无有效模板")
            return self._handle_fail(step)

        result = self._vision.template.match(
            frame, template_key, threshold=self._confidence
        )

        if result:
            # 找到了，点击
            x, y = result.center
            logger.info(
                f"[点击序列] 匹配到 {step.name} @ ({x}, {y}) "
                f"置信度: {result.confidence:.3f}"
            )
            self._controller.click_at(x, y)

            # 等待UI响应
            time.sleep(self._click_delay)

            step.completed = True
            self._current_step += 1

            if self.is_complete:
                logger.info("[点击序列] 全部步骤完成!")
                return "complete"
            return "running"
        else:
            # 没匹配到
            logger.debug(
                f"[点击序列] 未匹配到 {step.name} (尝试 {step.attempts})"
            )

            # 等一会儿再试（可能画面还没加载出来）
            time.sleep(1)

            if step.attempts >= self._max_retries and not self._retry_on_fail:
                return self._handle_fail(step)

            # 如果超过 match_timeout
            time_waited = step.attempts * 1.5  # 粗略估算
            if time_waited > self._match_timeout:
                logger.warning(
                    f"[点击序列] 步骤 {step.name} 等待超时 ({self._match_timeout}s)"
                )
                return self._handle_fail(step)

            return "running"

    def _handle_fail(self, step: ClickStep) -> str:
        """处理匹配失败"""
        if self._retry_on_fail and step.attempts < self._max_retries * 3:
            # 继续重试
            return "running"

        logger.error(f"[点击序列] 步骤 {step.name} 失败，已尝试 {step.attempts} 次")
        return "error"

    def run_blocking(self) -> bool:
        """阻塞式运行整个序列。

        Returns:
            True = 全部完成, False = 出错
        """
        logger.info(
            f"[点击序列] 开始执行 {self.total_steps} 个步骤 "
            f"(目录: {self._template_dir.name})"
        )

        while True:
            result = self.tick()
            if result == "complete":
                return True
            elif result == "error":
                return False
            # running -> 继续

    def get_progress(self) -> dict:
        """获取进度信息"""
        return {
            "current": self._current_step,
            "total": self.total_steps,
            "phase": self._template_dir.name,
            "current_step_name": (
                self._steps[self._current_step].name
                if self._current_step < len(self._steps)
                else "完成"
            ),
        }
