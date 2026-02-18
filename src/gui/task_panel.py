"""
任务配置面板 (v3)
导航模式选择 + 连招选择 + 循环次数 + 资产状态
"""

from pathlib import Path
from typing import Any, Dict, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QLabel,
    QComboBox,
    QSpinBox,
    QFormLayout,
    QPushButton,
)

from loguru import logger

from src.config_manager import ConfigManager


class TaskPanel(QWidget):
    """任务配置面板"""

    def __init__(self, config: ConfigManager):
        super().__init__()
        self._config = config
        self._setup_ui()
        self._populate_data()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 0, 4, 0)
        layout.setSpacing(8)

        title = QLabel("任务配置")
        title.setFont(QFont("Microsoft YaHei", 13, QFont.Weight.Bold))
        title.setStyleSheet("color: #aac; padding: 4px 0;")
        layout.addWidget(title)

        # --- 导航模式组 ---
        nav_group = QGroupBox("导航模式（战斗前/战斗后）")
        nav_layout = QFormLayout()
        nav_layout.setSpacing(10)

        self._combo_pre_mode = QComboBox()
        self._combo_pre_mode.setMinimumHeight(32)
        self._combo_pre_mode.addItem("VLM智能导航 (vlm)", "vlm")
        nav_layout.addRow("战斗前:", self._combo_pre_mode)

        self._combo_post_mode = QComboBox()
        self._combo_post_mode.setMinimumHeight(32)
        self._combo_post_mode.addItem("VLM智能导航 (vlm)", "vlm")
        nav_layout.addRow("战斗后:", self._combo_post_mode)

        self._vlm_status = QLabel("")
        self._vlm_status.setWordWrap(True)
        self._vlm_status.setStyleSheet(
            "color: #888; font-size: 11px; padding: 4px; "
            "background: #12122a; border-radius: 4px;"
        )
        nav_layout.addRow("", self._vlm_status)

        nav_group.setLayout(nav_layout)
        layout.addWidget(nav_group)

        # --- 连招组 ---
        combo_group = QGroupBox("战斗连招 (fixed)")
        combo_layout = QFormLayout()
        combo_layout.setSpacing(10)

        self._combo_combo = QComboBox()
        self._combo_combo.setMinimumHeight(32)
        self._combo_combo.currentIndexChanged.connect(self._on_combo_changed)
        combo_layout.addRow("连招方案:", self._combo_combo)

        self._combo_info = QLabel("")
        self._combo_info.setWordWrap(True)
        self._combo_info.setStyleSheet(
            "color: #888; font-size: 11px; padding: 4px; "
            "background: #12122a; border-radius: 4px;"
        )
        combo_layout.addRow("", self._combo_info)

        combo_group.setLayout(combo_layout)
        layout.addWidget(combo_group)

        # --- 任务参数组 ---
        params_group = QGroupBox("任务参数")
        params_layout = QFormLayout()
        params_layout.setSpacing(10)

        self._spin_loop = QSpinBox()
        self._spin_loop.setRange(1, 99)
        self._spin_loop.setValue(1)
        self._spin_loop.setMinimumHeight(32)
        params_layout.addRow("循环次数:", self._spin_loop)

        params_group.setLayout(params_layout)
        layout.addWidget(params_group)

        # --- 资产文件夹状态 ---
        assets_group = QGroupBox("流程截图 (assets)")
        assets_layout = QVBoxLayout()
        assets_layout.setSpacing(6)

        self._label_pre = QLabel("")
        self._label_end = QLabel("")
        self._label_post = QLabel("")

        for label in (self._label_pre, self._label_end, self._label_post):
            label.setStyleSheet(
                "color: #aaa; font-size: 11px; padding: 4px; "
                "background: #12122a; border-radius: 4px;"
            )
            assets_layout.addWidget(label)

        btn_refresh = QPushButton("刷新资产状态")
        btn_refresh.clicked.connect(self._refresh_assets)
        assets_layout.addWidget(btn_refresh)

        assets_group.setLayout(assets_layout)
        layout.addWidget(assets_group)

        # --- 使用说明 ---
        help_group = QGroupBox("使用说明")
        help_layout = QVBoxLayout()
        help_label = QLabel(
            "1. 将战斗前要点击的UI截图放入\n"
            "   assets/pre_battle/ (按序号命名)\n"
            "2. 将战斗结束画面截图放入\n"
            "   assets/combat_end/\n"
            "3. 将战后领奖要点击的截图放入\n"
            "   assets/post_battle/\n"
            "4. 导航模式固定为: vlm\n"
            "5. 确保游戏在前台，点击「开始」\n\n"
            "VLM模式需配置API (settings.yaml)"
        )
        help_label.setWordWrap(True)
        help_label.setStyleSheet("color: #999; font-size: 11px; line-height: 1.6;")
        help_layout.addWidget(help_label)
        help_group.setLayout(help_layout)
        layout.addWidget(help_group)

        layout.addStretch()

    def _populate_data(self):
        # 连招
        combos = self._config.get_all_combos()
        self._combo_combo.clear()
        for combo_id, info in combos.items():
            name = info.get("name", combo_id)
            self._combo_combo.addItem(name, combo_id)

        # 导航模式默认值
        pre_mode = self._config.get_pre_battle_mode()
        idx = self._combo_pre_mode.findData(pre_mode)
        if idx >= 0:
            self._combo_pre_mode.setCurrentIndex(idx)

        post_mode = self._config.get_post_battle_mode()
        idx = self._combo_post_mode.findData(post_mode)
        if idx >= 0:
            self._combo_post_mode.setCurrentIndex(idx)

        # 连招默认值
        default_combo = self._config.get_default_combo_id()
        idx = self._combo_combo.findData(default_combo)
        if idx >= 0:
            self._combo_combo.setCurrentIndex(idx)

        self._spin_loop.setValue(
            self._config.get("task", "loop_count", default=1)
        )

        # VLM 状态
        api_key = self._config.get_vlm_api_key()
        vlm_conf = self._config.get_vlm_config()
        if api_key:
            model = vlm_conf.get("model", "?")
            self._vlm_status.setText(f"VLM: 已配置 ({model})")
            self._vlm_status.setStyleSheet(
                "color: #4a4; font-size: 11px; padding: 4px; "
                "background: #12122a; border-radius: 4px;"
            )
        else:
            self._vlm_status.setText("VLM: 未配置API密钥 (选vlm模式会回退到template)")
            self._vlm_status.setStyleSheet(
                "color: #a84; font-size: 11px; padding: 4px; "
                "background: #12122a; border-radius: 4px;"
            )

        self._on_combo_changed()
        self._refresh_assets()

    def _on_combo_changed(self):
        combo_id = self._combo_combo.currentData()
        if combo_id:
            info = self._config.get_combo(combo_id)
            if info:
                seq = info.get("sequence", [])
                total_ms = sum(
                    s.get("hold", 0) + s.get("wait_after", 0) for s in seq
                )
                text = (
                    f"{info.get('description', '')}\n"
                    f"步数: {len(seq)} | "
                    f"单轮时长: ~{total_ms / 1000:.1f}s | "
                    f"循环: {'是' if info.get('loop') else '否'}"
                )
                self._combo_info.setText(text)

    def _refresh_assets(self):
        pre_dir = Path(self._config.get_pre_battle_config().get(
            "template_dir", "assets/pre_battle"
        ))
        end_dir = Path(self._config.get_combat_flow_config().get(
            "end_templates_dir", "assets/combat_end"
        ))
        post_dir = Path(self._config.get_post_battle_config().get(
            "template_dir", "assets/post_battle"
        ))

        self._label_pre.setText(
            f"战斗前 (pre_battle): {self._count_images(pre_dir)} 张截图"
        )
        self._label_end.setText(
            f"战斗结束 (combat_end): {self._count_images(end_dir)} 张截图"
        )
        self._label_post.setText(
            f"战斗后 (post_battle): {self._count_images(post_dir)} 张截图"
        )

    @staticmethod
    def _count_images(d: Path) -> int:
        if not d.exists():
            return 0
        exts = {".png", ".jpg", ".jpeg", ".bmp"}
        return sum(1 for f in d.iterdir() if f.suffix.lower() in exts)

    def get_task_config(self) -> Optional[Dict[str, Any]]:
        combo_id = self._combo_combo.currentData() or "default"
        loop_count = self._spin_loop.value()
        pre_mode = self._combo_pre_mode.currentData() or "template"
        post_mode = self._combo_post_mode.currentData() or "template"
        return {
            "combo_id": combo_id,
            "loop_count": loop_count,
            "pre_battle_mode": pre_mode,
            "post_battle_mode": post_mode,
        }

    def refresh_config(self):
        self._combo_combo.clear()
        self._populate_data()
