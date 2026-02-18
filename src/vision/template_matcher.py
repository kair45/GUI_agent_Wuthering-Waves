"""
模板匹配模块
使用 OpenCV matchTemplate 实现快速UI元素和场景特征匹配。
"""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
from loguru import logger


@dataclass
class MatchResult:
    """单个模板匹配结果"""

    template_name: str
    confidence: float
    center: Tuple[int, int]  # (x, y) 匹配中心点坐标
    bbox: Tuple[int, int, int, int]  # (x1, y1, x2, y2) 边界框
    template_size: Tuple[int, int]  # (w, h) 模板尺寸


class TemplateMatcher:
    """基于 OpenCV 的模板匹配器。

    支持：
    - 多模板批量加载
    - 多尺度匹配
    - 灰度 / 彩色匹配
    - 匹配结果缓存
    """

    def __init__(self, config: dict):
        self._config = self._normalize_config(config)
        vision_conf = self._config.get("vision", {}).get("template", {})
        self._threshold = vision_conf.get("confidence_threshold", 0.85)
        self._template_dir = Path(vision_conf.get("template_dir", "assets/templates"))
        self._method = cv2.TM_CCOEFF_NORMED

        # 模板缓存: {name: (bgr_image, gray_image)}
        self._templates: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}

        # 预加载所有模板
        self._preload_templates()

    @staticmethod
    def _normalize_config(config) -> dict:
        if isinstance(config, dict):
            return config
        settings = getattr(config, "settings", None)
        if isinstance(settings, dict):
            return settings
        return {}

    def _preload_templates(self):
        """预加载模板目录下的所有图片"""
        if not self._template_dir.exists():
            logger.warning(f"模板目录不存在: {self._template_dir}")
            return

        count = 0
        for root, _, files in os.walk(self._template_dir):
            for filename in files:
                if filename.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
                    filepath = Path(root) / filename
                    # 生成模板名称：相对路径去掉后缀
                    rel_path = filepath.relative_to(self._template_dir)
                    name = str(rel_path.with_suffix("")).replace("\\", "/")
                    self._load_template(name, str(filepath))
                    count += 1

        logger.info(f"已预加载 {count} 个模板图片")

    def _load_template(self, name: str, filepath: str) -> bool:
        """加载单个模板图片"""
        try:
            bgr = cv2.imread(filepath, cv2.IMREAD_COLOR)
            if bgr is None:
                logger.warning(f"无法读取模板: {filepath}")
                return False
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            self._templates[name] = (bgr, gray)
            return True
        except Exception as e:
            logger.error(f"加载模板失败 [{name}]: {e}")
            return False

    def add_template(self, name: str, image: np.ndarray):
        """动态添加模板（从截图中裁剪）"""
        if len(image.shape) == 3:
            bgr = image
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        else:
            gray = image
            bgr = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        self._templates[name] = (bgr, gray)
        logger.debug(f"动态添加模板: {name} ({image.shape})")

    def match(
        self,
        frame: np.ndarray,
        template_name: str,
        threshold: Optional[float] = None,
        use_gray: bool = True,
        region: Optional[Tuple[int, int, int, int]] = None,
    ) -> Optional[MatchResult]:
        """在画面中匹配指定模板。

        Args:
            frame: BGR 格式的截图
            template_name: 模板名称
            threshold: 置信度阈值，None则使用默认值
            use_gray: 是否使用灰度匹配（更快）
            region: 搜索区域 (x1, y1, x2, y2)，限定搜索范围提升速度

        Returns:
            MatchResult 或 None（未找到）
        """
        if template_name not in self._templates:
            logger.debug(f"模板不存在: {template_name}")
            return None

        threshold = threshold or self._threshold
        bgr_tpl, gray_tpl = self._templates[template_name]

        # 裁剪搜索区域
        search_frame = frame
        offset_x, offset_y = 0, 0
        if region:
            x1, y1, x2, y2 = region
            search_frame = frame[y1:y2, x1:x2]
            offset_x, offset_y = x1, y1

        # 执行匹配
        if use_gray:
            frame_gray = cv2.cvtColor(search_frame, cv2.COLOR_BGR2GRAY)
            result = cv2.matchTemplate(frame_gray, gray_tpl, self._method)
            tpl_h, tpl_w = gray_tpl.shape[:2]
        else:
            result = cv2.matchTemplate(search_frame, bgr_tpl, self._method)
            tpl_h, tpl_w = bgr_tpl.shape[:2]

        _, max_val, _, max_loc = cv2.minMaxLoc(result)

        if max_val >= threshold:
            x, y = max_loc
            center_x = offset_x + x + tpl_w // 2
            center_y = offset_y + y + tpl_h // 2
            bbox = (
                offset_x + x,
                offset_y + y,
                offset_x + x + tpl_w,
                offset_y + y + tpl_h,
            )
            return MatchResult(
                template_name=template_name,
                confidence=float(max_val),
                center=(center_x, center_y),
                bbox=bbox,
                template_size=(tpl_w, tpl_h),
            )

        return None

    def match_best(
        self,
        frame: np.ndarray,
        template_names: List[str],
        threshold: Optional[float] = None,
    ) -> Optional[MatchResult]:
        """在多个模板中找到最佳匹配。

        Args:
            frame: 截图
            template_names: 候选模板名称列表

        Returns:
            最高置信度的 MatchResult 或 None
        """
        best: Optional[MatchResult] = None
        for name in template_names:
            result = self.match(frame, name, threshold=threshold)
            if result and (best is None or result.confidence > best.confidence):
                best = result
        return best

    def match_all(
        self,
        frame: np.ndarray,
        template_name: str,
        threshold: Optional[float] = None,
        max_results: int = 20,
    ) -> List[MatchResult]:
        """查找画面中所有匹配位置（同一模板的多个实例）。

        使用非极大值抑制去除重叠检测。
        """
        if template_name not in self._templates:
            return []

        threshold = threshold or self._threshold
        _, gray_tpl = self._templates[template_name]
        tpl_h, tpl_w = gray_tpl.shape[:2]

        frame_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        result = cv2.matchTemplate(frame_gray, gray_tpl, self._method)

        # 找到所有高于阈值的位置
        locations = np.where(result >= threshold)
        matches = []

        for y, x in zip(*locations):
            confidence = float(result[y, x])
            center_x = x + tpl_w // 2
            center_y = y + tpl_h // 2
            bbox = (x, y, x + tpl_w, y + tpl_h)
            matches.append(
                MatchResult(
                    template_name=template_name,
                    confidence=confidence,
                    center=(center_x, center_y),
                    bbox=bbox,
                    template_size=(tpl_w, tpl_h),
                )
            )

        # 按置信度排序，NMS 去重
        matches.sort(key=lambda m: m.confidence, reverse=True)
        filtered = self._nms(matches, iou_threshold=0.3)

        return filtered[:max_results]

    @staticmethod
    def _nms(
        matches: List[MatchResult], iou_threshold: float = 0.3
    ) -> List[MatchResult]:
        """非极大值抑制"""
        if not matches:
            return []

        keep = []
        used = set()

        for i, m in enumerate(matches):
            if i in used:
                continue
            keep.append(m)
            for j in range(i + 1, len(matches)):
                if j in used:
                    continue
                if _iou(m.bbox, matches[j].bbox) > iou_threshold:
                    used.add(j)

        return keep

    def match_multi_scale(
        self,
        frame: np.ndarray,
        template_name: str,
        scales: Optional[List[float]] = None,
        threshold: Optional[float] = None,
    ) -> Optional[MatchResult]:
        """多尺度模板匹配，用于应对不同分辨率。"""
        if template_name not in self._templates:
            return None

        if scales is None:
            scales = [0.8, 0.9, 1.0, 1.1, 1.2]

        threshold = threshold or self._threshold
        _, gray_tpl = self._templates[template_name]
        frame_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        best_result: Optional[MatchResult] = None
        best_val = 0.0

        for scale in scales:
            h, w = gray_tpl.shape[:2]
            new_w = int(w * scale)
            new_h = int(h * scale)
            if new_w < 10 or new_h < 10:
                continue

            scaled_tpl = cv2.resize(gray_tpl, (new_w, new_h))

            if scaled_tpl.shape[0] > frame_gray.shape[0] or scaled_tpl.shape[1] > frame_gray.shape[1]:
                continue

            result = cv2.matchTemplate(frame_gray, scaled_tpl, self._method)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)

            if max_val > best_val and max_val >= threshold:
                best_val = max_val
                x, y = max_loc
                best_result = MatchResult(
                    template_name=template_name,
                    confidence=float(max_val),
                    center=(x + new_w // 2, y + new_h // 2),
                    bbox=(x, y, x + new_w, y + new_h),
                    template_size=(new_w, new_h),
                )

        return best_result

    @property
    def template_names(self) -> List[str]:
        """获取所有已加载的模板名称"""
        return list(self._templates.keys())

    def has_template(self, name: str) -> bool:
        return name in self._templates


def _iou(box1: Tuple[int, int, int, int], box2: Tuple[int, int, int, int]) -> float:
    """计算两个边界框的 IoU"""
    x1 = max(box1[0], box2[0])
    y1 = max(box1[1], box2[1])
    x2 = min(box1[2], box2[2])
    y2 = min(box1[3], box2[3])

    inter = max(0, x2 - x1) * max(0, y2 - y1)
    if inter == 0:
        return 0.0

    area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
    area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
    union = area1 + area2 - inter

    return inter / union if union > 0 else 0.0
