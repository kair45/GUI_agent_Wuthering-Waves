"""
YOLO 目标检测模块
使用 ultralytics YOLOv8/v11 检测游戏中的动态目标（怪物、交互物等）。
"""

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from loguru import logger


class YOLODetector:
    """基于 YOLO 的目标检测器。

    用于检测:
    - 怪物 (enemy)
    - 可交互物体 (interactable)
    - 奖励物品 (reward_item)
    - NPC
    - 传送点 (teleport)
    """

    # 默认类别映射（需要根据训练数据调整）
    DEFAULT_CLASSES = {
        0: "enemy",
        1: "interactable",
        2: "reward_item",
        3: "npc",
        4: "teleport",
        5: "boss",
        6: "chest",
        7: "skill_ready",
        8: "hp_bar",
        9: "stamina_icon",
    }

    def __init__(self, config: dict):
        self._config = config
        yolo_conf = config.get("vision", {}).get("yolo", {})

        self._model_path = yolo_conf.get("model_path", "assets/yolo_models/wuthering_v1.pt")
        self._confidence = yolo_conf.get("confidence_threshold", 0.7)
        self._device = yolo_conf.get("device", "cuda")

        self._model = None
        self._classes = self.DEFAULT_CLASSES.copy()

        self._load_model()

    def _load_model(self):
        """加载 YOLO 模型"""
        if not os.path.exists(self._model_path):
            logger.warning(
                f"YOLO 模型文件不存在: {self._model_path}. "
                f"请训练模型后放置到此路径。检测功能暂不可用。"
            )
            return

        try:
            from ultralytics import YOLO

            self._model = YOLO(self._model_path)
            # 设置设备
            if self._device == "cuda":
                try:
                    import torch
                    if not torch.cuda.is_available():
                        logger.warning("CUDA 不可用，回退到 CPU")
                        self._device = "cpu"
                except ImportError:
                    self._device = "cpu"

            logger.info(
                f"YOLO 模型已加载: {self._model_path} | 设备: {self._device}"
            )
        except ImportError:
            logger.warning("ultralytics 未安装，YOLO 检测不可用")
        except Exception as e:
            logger.error(f"YOLO 模型加载失败: {e}")

    @property
    def is_available(self) -> bool:
        return self._model is not None

    def detect(
        self,
        frame: np.ndarray,
        target_class: Optional[str] = None,
        confidence: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """在画面中检测目标。

        Args:
            frame: BGR 截图
            target_class: 只返回指定类别的检测结果（None=返回全部）
            confidence: 置信度阈值

        Returns:
            检测结果列表，每项包含:
            {
                "class_id": int,
                "class_name": str,
                "confidence": float,
                "bbox": (x1, y1, x2, y2),
                "center": (cx, cy),
            }
        """
        if self._model is None:
            return []

        confidence = confidence or self._confidence

        try:
            results = self._model.predict(
                frame,
                conf=confidence,
                device=self._device,
                verbose=False,
            )

            detections = []

            for result in results:
                if result.boxes is None:
                    continue

                for box in result.boxes:
                    cls_id = int(box.cls[0])
                    cls_name = self._classes.get(cls_id, f"class_{cls_id}")
                    conf = float(box.conf[0])

                    x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                    x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
                    cx = (x1 + x2) // 2
                    cy = (y1 + y2) // 2

                    # 如果指定了目标类别，过滤
                    if target_class and cls_name != target_class:
                        continue

                    detections.append({
                        "class_id": cls_id,
                        "class_name": cls_name,
                        "confidence": conf,
                        "bbox": (x1, y1, x2, y2),
                        "center": (cx, cy),
                    })

            # 按置信度排序
            detections.sort(key=lambda d: d["confidence"], reverse=True)
            return detections

        except Exception as e:
            logger.error(f"YOLO 检测异常: {e}")
            return []

    def detect_enemies(self, frame: np.ndarray) -> List[Dict[str, Any]]:
        """检测画面中的所有敌人"""
        return self.detect(frame, target_class="enemy")

    def detect_interactables(self, frame: np.ndarray) -> List[Dict[str, Any]]:
        """检测画面中的可交互物体"""
        return self.detect(frame, target_class="interactable")

    def has_enemies(self, frame: np.ndarray) -> bool:
        """画面中是否存在敌人"""
        enemies = self.detect_enemies(frame)
        return len(enemies) > 0

    def get_nearest_enemy(
        self,
        frame: np.ndarray,
        reference_point: Optional[Tuple[int, int]] = None,
    ) -> Optional[Dict[str, Any]]:
        """获取最近的敌人。

        Args:
            frame: 截图
            reference_point: 参考点（默认画面中心）

        Returns:
            最近的敌人检测结果
        """
        enemies = self.detect_enemies(frame)
        if not enemies:
            return None

        if reference_point is None:
            h, w = frame.shape[:2]
            reference_point = (w // 2, h // 2)

        ref_x, ref_y = reference_point

        def distance(det):
            cx, cy = det["center"]
            return ((cx - ref_x) ** 2 + (cy - ref_y) ** 2) ** 0.5

        return min(enemies, key=distance)

    def set_classes(self, class_map: Dict[int, str]):
        """更新类别映射"""
        self._classes = class_map
        logger.info(f"YOLO 类别映射已更新: {class_map}")


# ============================================================
# 数据收集辅助工具
# ============================================================


class YOLODataCollector:
    """YOLO 训练数据收集器。

    在游戏运行时自动截图并保存，用于后续人工标注。
    """

    def __init__(self, save_dir: str = "data/yolo_raw"):
        self._save_dir = Path(save_dir)
        self._save_dir.mkdir(parents=True, exist_ok=True)
        self._count = 0
        logger.info(f"YOLO 数据收集器: {self._save_dir}")

    def save_frame(self, frame: np.ndarray, label: str = ""):
        """保存截图用于标注。

        Args:
            frame: BGR 截图
            label: 可选标签（用于子目录分类）
        """
        import cv2
        from datetime import datetime

        if label:
            save_path = self._save_dir / label
            save_path.mkdir(exist_ok=True)
        else:
            save_path = self._save_dir

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{timestamp}.jpg"

        filepath = save_path / filename
        cv2.imwrite(str(filepath), frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        self._count += 1

        if self._count % 100 == 0:
            logger.info(f"已收集 {self._count} 张截图")

    @property
    def count(self) -> int:
        return self._count
