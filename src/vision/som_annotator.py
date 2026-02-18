"""
Set-of-Mark (SoM) 标注器
在截图上标注可点击目标，让VLM返回标签ID而不是坐标。
"""

import cv2
import numpy as np
from typing import List, Optional, Tuple, Dict
from loguru import logger


class SoMAnnotator:
    """Set-of-Mark 标注器
    
    在截图上标注可交互元素，生成带数字标签的图像。
    VLM返回标签ID，系统通过ID查找实际坐标。
    """
    
    def __init__(
        self,
        template_threshold: float = 0.50,
        multi_scale: bool = True,
        scales: Optional[List[float]] = None,
        mark_style: str = "box",  # "box" | "circle" | "text_only"
        font_scale: float = 1.2,
        font_thickness: int = 3,
        mark_color: Tuple[int, int, int] = (0, 0, 255),  # BGR: 红色
        box_thickness: int = 3,
    ):
        """
        Args:
            template_threshold: 模板匹配置信度阈值
            multi_scale: 是否使用多尺度匹配
            scales: 缩放比例列表
            mark_style: 标注样式
            font_scale: 字体大小
            font_thickness: 字体粗细
            mark_color: 标注颜色 (BGR)
            box_thickness: 边框粗细
        """
        self.template_threshold = template_threshold
        self.multi_scale = multi_scale
        self.scales = scales or [0.90, 0.95, 1.0, 1.05, 1.10]
        self.mark_style = mark_style
        self.font_scale = font_scale
        self.font_thickness = font_thickness
        self.mark_color = mark_color
        self.box_thickness = box_thickness
        
        self.candidates: List[Dict] = []  # 保存所有候选位置
        
    def annotate_with_template(
        self,
        frame: np.ndarray,
        template_path: str,
        max_candidates: int = 10,
        click_offset: Optional[Tuple[float, float]] = None,
    ) -> Tuple[np.ndarray, List[Dict]]:
        """使用模板匹配在大图上标注候选位置
        
        Args:
            frame: 游戏截图（大图）
            template_path: 目标小图路径
            max_candidates: 最多标注多少个候选位置
            click_offset: 点击偏移量 (dx_ratio, dy_ratio)，相对于模板宽高的比例
                         例如 (0.5, 0) 表示向右偏移半个模板宽度
            
        Returns:
            (标注后的图像, 候选位置列表)
            候选位置格式: [{"id": 1, "x": 100, "y": 200, "score": 0.85, "bbox": (x,y,w,h)}, ...]
        """
        self.candidates = []
        
        # 读取模板
        template = cv2.imread(template_path, cv2.IMREAD_COLOR)
        if template is None:
            logger.warning(f"[SoM] 无法读取模板: {template_path}")
            return frame, []
        
        # 多尺度模板匹配
        all_matches = self._find_all_matches(frame, template, max_candidates)
        
        if not all_matches:
            logger.info(f"[SoM] 未找到匹配位置 (threshold={self.template_threshold})")
            return frame, []
        
        # 生成标注图像
        annotated = frame.copy()
        
        for idx, match in enumerate(all_matches, start=1):
            x, y, w, h, score = match
            center_x = int(x + w // 2)
            center_y = int(y + h // 2)
            
            # 应用偏移量
            if click_offset:
                dx_ratio, dy_ratio = click_offset
                offset_x = int(w * dx_ratio)
                offset_y = int(h * dy_ratio)
                center_x += offset_x
                center_y += offset_y
                logger.debug(f"[SoM] 应用偏移: ({dx_ratio}, {dy_ratio}) -> 偏移像素({offset_x}, {offset_y})")
            
            candidate = {
                "id": idx,
                "x": center_x,
                "y": center_y,
                "score": float(score),
                "bbox": (int(x), int(y), int(w), int(h)),
            }
            self.candidates.append(candidate)
            
            # 绘制标注
            self._draw_mark(annotated, idx, x, y, w, h)
        
        logger.info(f"[SoM] 找到 {len(self.candidates)} 个候选位置")
        return annotated, self.candidates
    
    def get_coordinates_by_id(self, mark_id: int) -> Optional[Tuple[int, int]]:
        """根据标签ID获取坐标
        
        Args:
            mark_id: VLM返回的标签ID
            
        Returns:
            (x, y) 中心点坐标，如果ID无效则返回None
        """
        for candidate in self.candidates:
            if candidate["id"] == mark_id:
                return candidate["x"], candidate["y"]
        return None
    
    def _find_all_matches(
        self,
        frame: np.ndarray,
        template: np.ndarray,
        max_results: int = 10,
    ) -> List[Tuple[int, int, int, int, float]]:
        """在大图中找到所有匹配位置
        
        Returns:
            [(x, y, w, h, score), ...] 按score降序排列
        """
        frame_h, frame_w = frame.shape[:2]
        all_results = []
        
        scales = self.scales if self.multi_scale else [1.0]
        
        for scale in scales:
            # 缩放模板
            scaled_template = template
            if scale != 1.0:
                sw = max(8, int(template.shape[1] * scale))
                sh = max(8, int(template.shape[0] * scale))
                scaled_template = cv2.resize(
                    template, (sw, sh), interpolation=cv2.INTER_LINEAR
                )
            
            th, tw = scaled_template.shape[:2]
            if th >= frame_h or tw >= frame_w:
                continue
            
            # 模板匹配
            result = cv2.matchTemplate(frame, scaled_template, cv2.TM_CCOEFF_NORMED)
            
            # 找到所有高于阈值的位置
            locations = np.where(result >= self.template_threshold)
            
            for pt_y, pt_x in zip(*locations):
                score = result[pt_y, pt_x]
                all_results.append((pt_x, pt_y, tw, th, float(score)))
        
        if not all_results:
            return []
        
        # 非极大值抑制（NMS）- 去除重叠框
        filtered = self._non_max_suppression(all_results, overlap_thresh=0.3)
        
        # 按score降序排序
        filtered.sort(key=lambda x: x[4], reverse=True)
        
        return filtered[:max_results]
    
    @staticmethod
    def _non_max_suppression(
        boxes: List[Tuple[int, int, int, int, float]],
        overlap_thresh: float = 0.3,
    ) -> List[Tuple[int, int, int, int, float]]:
        """非极大值抑制，去除重叠的检测框"""
        if not boxes:
            return []
        
        # 转换为 numpy 数组
        boxes_array = np.array([(x, y, x+w, y+h, s) for x, y, w, h, s in boxes])
        
        x1 = boxes_array[:, 0]
        y1 = boxes_array[:, 1]
        x2 = boxes_array[:, 2]
        y2 = boxes_array[:, 3]
        scores = boxes_array[:, 4]
        
        areas = (x2 - x1 + 1) * (y2 - y1 + 1)
        order = scores.argsort()[::-1]
        
        keep = []
        while order.size > 0:
            i = order[0]
            keep.append(i)
            
            # 计算IoU
            xx1 = np.maximum(x1[i], x1[order[1:]])
            yy1 = np.maximum(y1[i], y1[order[1:]])
            xx2 = np.minimum(x2[i], x2[order[1:]])
            yy2 = np.minimum(y2[i], y2[order[1:]])
            
            w = np.maximum(0.0, xx2 - xx1 + 1)
            h = np.maximum(0.0, yy2 - yy1 + 1)
            inter = w * h
            
            iou = inter / (areas[i] + areas[order[1:]] - inter)
            
            # 保留IoU小于阈值的框
            inds = np.where(iou <= overlap_thresh)[0]
            order = order[inds + 1]
        
        # 转换回原格式
        result = []
        for i in keep:
            x, y, w, h, s = boxes[i]
            result.append((x, y, w, h, s))
        
        return result
    
    def _draw_mark(
        self,
        image: np.ndarray,
        mark_id: int,
        x: int,
        y: int,
        w: int,
        h: int,
    ):
        """在图像上绘制标注
        
        Args:
            image: 要标注的图像（会被修改）
            mark_id: 标签ID
            x, y: 左上角坐标
            w, h: 宽度和高度
        """
        center_x = int(x + w // 2)
        center_y = int(y + h // 2)
        
        # 绘制边框
        if self.mark_style in ["box", "circle"]:
            if self.mark_style == "box":
                cv2.rectangle(
                    image,
                    (x, y),
                    (x + w, y + h),
                    self.mark_color,
                    self.box_thickness,
                )
            else:  # circle
                radius = max(w, h) // 2
                cv2.circle(
                    image,
                    (center_x, center_y),
                    radius,
                    self.mark_color,
                    self.box_thickness,
                )
        
        # 绘制标签文字
        text = f"[{mark_id}]"
        font = cv2.FONT_HERSHEY_DUPLEX
        
        # 计算文字位置（左上角，避免被框遮挡）
        text_size = cv2.getTextSize(text, font, self.font_scale, self.font_thickness)[0]
        text_x = max(5, x - 10)
        text_y = max(text_size[1] + 5, y - 10)
        
        # 绘制文字背景（白色）
        cv2.rectangle(
            image,
            (text_x - 2, text_y - text_size[1] - 2),
            (text_x + text_size[0] + 2, text_y + 2),
            (255, 255, 255),
            -1,
        )
        
        # 绘制文字
        cv2.putText(
            image,
            text,
            (text_x, text_y),
            font,
            self.font_scale,
            self.mark_color,
            self.font_thickness,
        )
