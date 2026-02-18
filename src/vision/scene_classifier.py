"""
视觉管线 (重构版)
统一管理截屏 + 模板匹配。
VLM 已移除，YOLO/OCR 保留为可选扩展。
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from loguru import logger


@dataclass
class DetectionResult:
    """统一检测结果"""

    found: bool = False
    confidence: float = 0.0
    center: Optional[Tuple[int, int]] = None
    bbox: Optional[Tuple[int, int, int, int]] = None
    label: str = ""
    source: str = ""
    raw_data: Any = None
    all_detections: List[Any] = field(default_factory=list)


class VisionPipeline:
    """视觉管线 - 截屏 + 模板匹配。

    简化版：以模板匹配为核心，YOLO/OCR 作为可选扩展。
    """

    def __init__(self, config: dict):
        self._config = config

        from src.vision.screen_capture import ScreenCapture
        from src.vision.template_matcher import TemplateMatcher

        self.capture = ScreenCapture(config)
        self.template = TemplateMatcher(config)

        # YOLO (可选，延迟加载)
        self._yolo = None
        self._yolo_enabled = False

        # OCR (可选，延迟加载)
        self._ocr = None
        self._ocr_enabled = False

        logger.info("视觉管线初始化完成 (模板匹配为核心)")

    @property
    def yolo(self):
        if self._yolo is None:
            try:
                from src.vision.yolo_detector import YOLODetector
                self._yolo = YOLODetector(self._config)
                self._yolo_enabled = True
            except Exception as e:
                logger.debug(f"YOLO 不可用: {e}")
        return self._yolo

    @property
    def ocr(self):
        if self._ocr is None:
            try:
                from src.vision.ocr_engine import OCREngine
                self._ocr = OCREngine(self._config)
                self._ocr_enabled = True
            except Exception as e:
                logger.debug(f"OCR 不可用: {e}")
        return self._ocr

    def detect(
        self,
        frame: np.ndarray,
        query: str,
        strategy: str = "template",
    ) -> DetectionResult:
        """检测入口。

        Args:
            frame: BGR 截图
            query: 模板名 / 类别名 / 文字
            strategy: template / yolo / ocr

        Returns:
            DetectionResult
        """
        if strategy == "template":
            return self._detect_template(frame, query)
        elif strategy == "yolo":
            return self._detect_yolo(frame, query)
        elif strategy == "ocr":
            return self._detect_ocr(frame, query)
        else:
            return self._detect_template(frame, query)

    def _detect_template(self, frame: np.ndarray, query: str) -> DetectionResult:
        match = self.template.match(frame, query)
        if match:
            return DetectionResult(
                found=True,
                confidence=match.confidence,
                center=match.center,
                bbox=match.bbox,
                label=match.template_name,
                source="template",
                raw_data=match,
            )
        return DetectionResult(found=False, source="template")

    def _detect_yolo(self, frame: np.ndarray, query: str) -> DetectionResult:
        if self.yolo is None:
            return DetectionResult(found=False, source="yolo")
        try:
            detections = self.yolo.detect(frame, target_class=query)
            if detections:
                best = detections[0]
                return DetectionResult(
                    found=True,
                    confidence=best.get("confidence", 0),
                    center=best.get("center"),
                    bbox=best.get("bbox"),
                    label=best.get("class_name", query),
                    source="yolo",
                    raw_data=best,
                    all_detections=detections,
                )
        except Exception as e:
            logger.debug(f"YOLO 检测异常: {e}")
        return DetectionResult(found=False, source="yolo")

    def _detect_ocr(self, frame: np.ndarray, query: str) -> DetectionResult:
        if self.ocr is None:
            return DetectionResult(found=False, source="ocr")
        try:
            results = self.ocr.find_text(frame, query)
            if results:
                best = results[0]
                return DetectionResult(
                    found=True,
                    confidence=best.get("confidence", 0),
                    center=best.get("center"),
                    bbox=best.get("bbox"),
                    label=best.get("text", query),
                    source="ocr",
                    raw_data=best,
                    all_detections=results,
                )
        except Exception as e:
            logger.debug(f"OCR 检测异常: {e}")
        return DetectionResult(found=False, source="ocr")

    def wait_for_template(
        self,
        template_name: str,
        timeout: float = 10.0,
        interval: float = 0.5,
        threshold: float = 0.85,
    ) -> Optional[DetectionResult]:
        """等待指定模板出现。"""
        import time
        start = time.time()
        while time.time() - start < timeout:
            frame = self.capture.grab()
            if frame is not None:
                match = self.template.match(frame, template_name, threshold=threshold)
                if match:
                    return DetectionResult(
                        found=True,
                        confidence=match.confidence,
                        center=match.center,
                        bbox=match.bbox,
                        label=match.template_name,
                        source="template",
                    )
            time.sleep(interval)
        return None
