"""
OCR 文字识别模块
使用 PaddleOCR 识别游戏中的文字信息（体力值、副本名称、按钮文字等）。
"""

import re
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from loguru import logger


class OCREngine:
    """基于 PaddleOCR 的文字识别引擎。

    用于识别:
    - 体力数值
    - 副本名称
    - 按钮文字
    - 对话内容
    - 各类数值（伤害数字、金币等）
    """

    def __init__(self, config: dict):
        self._config = config
        ocr_conf = config.get("vision", {}).get("ocr", {})
        self._lang = ocr_conf.get("lang", "ch")
        self._use_gpu = ocr_conf.get("use_gpu", True)

        self._ocr = None
        self._init_ocr()

    def _init_ocr(self):
        """初始化 PaddleOCR"""
        try:
            from paddleocr import PaddleOCR

            self._ocr = PaddleOCR(
                use_angle_cls=True,
                lang=self._lang,
                use_gpu=self._use_gpu,
                show_log=False,
            )
            logger.info(f"OCR 引擎已初始化 | 语言={self._lang} | GPU={self._use_gpu}")
        except ImportError:
            logger.warning("PaddleOCR 未安装，OCR 功能不可用")
        except Exception as e:
            logger.error(f"OCR 初始化失败: {e}")

    @property
    def is_available(self) -> bool:
        return self._ocr is not None

    def recognize(
        self,
        frame: np.ndarray,
        region: Optional[Tuple[int, int, int, int]] = None,
    ) -> List[Dict[str, Any]]:
        """识别画面中的所有文字。

        Args:
            frame: BGR 截图
            region: 识别区域 (x1, y1, x2, y2)，None=全图

        Returns:
            识别结果列表:
            [
                {
                    "text": "识别文字",
                    "confidence": 0.95,
                    "bbox": (x1, y1, x2, y2),  # 文字边界框
                    "center": (cx, cy),
                    "points": [(x1,y1), (x2,y2), (x3,y3), (x4,y4)],  # 四角坐标
                },
                ...
            ]
        """
        if self._ocr is None:
            return []

        # 裁剪区域
        if region:
            x1, y1, x2, y2 = region
            frame = frame[y1:y2, x1:x2]
            offset_x, offset_y = x1, y1
        else:
            offset_x, offset_y = 0, 0

        try:
            results = self._ocr.ocr(frame, cls=True)

            parsed = []
            if results and results[0]:
                for line in results[0]:
                    points, (text, conf) = line

                    # 计算边界框和中心
                    xs = [p[0] for p in points]
                    ys = [p[1] for p in points]
                    bbox_x1 = int(min(xs)) + offset_x
                    bbox_y1 = int(min(ys)) + offset_y
                    bbox_x2 = int(max(xs)) + offset_x
                    bbox_y2 = int(max(ys)) + offset_y
                    center_x = (bbox_x1 + bbox_x2) // 2
                    center_y = (bbox_y1 + bbox_y2) // 2

                    parsed.append({
                        "text": text,
                        "confidence": float(conf),
                        "bbox": (bbox_x1, bbox_y1, bbox_x2, bbox_y2),
                        "center": (center_x, center_y),
                        "points": [
                            (int(p[0]) + offset_x, int(p[1]) + offset_y)
                            for p in points
                        ],
                    })

            return parsed

        except Exception as e:
            logger.error(f"OCR 识别异常: {e}")
            return []

    def find_text(
        self,
        frame: np.ndarray,
        target_text: str,
        region: Optional[Tuple[int, int, int, int]] = None,
        fuzzy: bool = True,
    ) -> List[Dict[str, Any]]:
        """在画面中查找指定文字。

        Args:
            frame: 截图
            target_text: 要查找的文字
            region: 搜索区域
            fuzzy: 是否模糊匹配

        Returns:
            匹配到的文字结果列表
        """
        all_text = self.recognize(frame, region=region)

        matches = []
        target_lower = target_text.lower()

        for item in all_text:
            text = item["text"]
            text_lower = text.lower()

            if fuzzy:
                # 模糊匹配：目标文字是否包含在识别结果中，或反之
                if target_lower in text_lower or text_lower in target_lower:
                    matches.append(item)
            else:
                # 精确匹配
                if target_lower == text_lower:
                    matches.append(item)

        # 按置信度排序
        matches.sort(key=lambda m: m["confidence"], reverse=True)
        return matches

    def read_number(
        self,
        frame: np.ndarray,
        region: Tuple[int, int, int, int],
    ) -> Optional[int]:
        """从指定区域读取数字。

        常用于读取体力值、金币等数值。

        Args:
            frame: 截图
            region: 数字区域 (x1, y1, x2, y2)

        Returns:
            识别到的数字，失败返回 None
        """
        results = self.recognize(frame, region=region)

        for item in results:
            text = item["text"].strip()
            # 提取数字
            digits = re.sub(r'[^\d]', '', text)
            if digits:
                try:
                    return int(digits)
                except ValueError:
                    continue

        return None

    def read_fraction(
        self,
        frame: np.ndarray,
        region: Tuple[int, int, int, int],
    ) -> Optional[Tuple[int, int]]:
        """读取分数格式的数字（如 120/240）。

        常用于读取体力 当前/最大 值。

        Returns:
            (current, maximum) 或 None
        """
        results = self.recognize(frame, region=region)

        for item in results:
            text = item["text"].strip()
            # 匹配 数字/数字 格式
            match = re.search(r'(\d+)\s*[/／]\s*(\d+)', text)
            if match:
                current = int(match.group(1))
                maximum = int(match.group(2))
                return (current, maximum)

        return None

    def find_button(
        self,
        frame: np.ndarray,
        button_text: str,
    ) -> Optional[Tuple[int, int]]:
        """查找带有指定文字的按钮，返回中心坐标。

        Args:
            button_text: 按钮上的文字

        Returns:
            (x, y) 按钮中心坐标，未找到返回 None
        """
        results = self.find_text(frame, button_text, fuzzy=True)
        if results:
            return results[0]["center"]
        return None
