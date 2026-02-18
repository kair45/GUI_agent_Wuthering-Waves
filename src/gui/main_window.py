"""
主窗口
鸣潮每日任务Agent 的 PyQt6 主界面。
"""

import sys
import threading
import ctypes
from typing import Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject, QSize
from PyQt6.QtGui import QFont, QIcon, QPixmap, QImage, QPainter, QColor, QLinearGradient, QPen
from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTabWidget,
    QStatusBar,
    QMenuBar,
    QMessageBox,
    QLabel,
    QPushButton,
    QSplitter,
)

from loguru import logger

from src.config_manager import ConfigManager
from src.gui.task_panel import TaskPanel
from src.gui.log_panel import LogPanel


class StatusSignals(QObject):
    """用于线程安全的状态更新信号"""
    status_updated = pyqtSignal(dict)
    log_message = pyqtSignal(str)
    task_finished = pyqtSignal(str)
    frame_updated = pyqtSignal(object)  # numpy array


class MainWindow(QMainWindow):
    """主窗口"""

    def __init__(self, config: ConfigManager):
        super().__init__()
        self._config = config
        self._scheduler = None
        self._signals = StatusSignals()

        self._setup_ui()
        self._connect_signals()
        self._setup_timer()

        logger.info("主窗口初始化完成")

    def _setup_ui(self):
        """构建界面"""
        self.setWindowTitle("鸣潮每日任务Agent v0.3.0")
        self.setMinimumSize(1000, 700)
        self.resize(1200, 800)

        # 菜单栏
        self._create_menu_bar()

        # 中央布局
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)

        # 顶部标题区
        header = self._create_header()
        main_layout.addWidget(header)

        # 主体分割区
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # 左侧：任务配置 + 控制
        left_panel = self._create_left_panel()
        splitter.addWidget(left_panel)

        # 右侧：状态监控 + 日志
        right_panel = self._create_right_panel()
        splitter.addWidget(right_panel)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)

        main_layout.addWidget(splitter, 1)

        # 底部控制栏
        bottom_bar = self._create_bottom_bar()
        main_layout.addWidget(bottom_bar)

        # 状态栏
        self.statusBar().showMessage("就绪")

        # 样式
        self._apply_style()

    def _create_menu_bar(self):
        """创建菜单栏"""
        menu_bar = self.menuBar()

        # 文件菜单
        file_menu = menu_bar.addMenu("文件(&F)")
        file_menu.addAction("重新加载配置", self._reload_config)
        file_menu.addSeparator()
        file_menu.addAction("退出(&Q)", self.close)

        # 工具菜单
        tool_menu = menu_bar.addMenu("工具(&T)")
        tool_menu.addAction("截图测试", self._test_capture)
        tool_menu.addAction("模板匹配测试", self._test_template)

        # 帮助菜单
        help_menu = menu_bar.addMenu("帮助(&H)")
        help_menu.addAction("关于", self._show_about)

    def _create_header(self) -> QWidget:
        """创建标题头部"""
        header = QWidget()
        layout = QHBoxLayout(header)
        layout.setContentsMargins(0, 0, 0, 0)

        title_label = QLabel("鸣潮 · 每日任务Agent")
        title_label.setFont(QFont("Microsoft YaHei", 16, QFont.Weight.Bold))

        status_label = QLabel()
        status_label.setObjectName("headerStatus")
        status_label.setText("● 就绪")
        status_label.setFont(QFont("Microsoft YaHei", 11))
        self._header_status = status_label

        layout.addWidget(title_label)
        layout.addStretch()
        layout.addWidget(status_label)

        return header

    def _create_left_panel(self) -> QWidget:
        """创建左侧面板：任务配置"""
        self._task_panel = TaskPanel(self._config)
        return self._task_panel

    def _create_right_panel(self) -> QWidget:
        """创建右侧面板：监控 + 日志"""
        right = QWidget()
        layout = QVBoxLayout(right)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # 选项卡
        tabs = QTabWidget()

        # 实时画面
        preview_widget = QWidget()
        preview_layout = QVBoxLayout(preview_widget)
        self._preview_label = QLabel("实时画面预览\n（启动任务后显示）")
        self._preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_label.setMinimumHeight(300)
        self._preview_label.setStyleSheet(
            "background-color: #1a1a2e; color: #666; border-radius: 8px;"
        )
        preview_layout.addWidget(self._preview_label)
        tabs.addTab(preview_widget, "实时画面")

        # 状态信息
        status_widget = QWidget()
        status_layout = QVBoxLayout(status_widget)
        self._status_info = QLabel("暂无运行状态")
        self._status_info.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._status_info.setWordWrap(True)
        self._status_info.setFont(QFont("Consolas", 10))
        status_layout.addWidget(self._status_info)
        tabs.addTab(status_widget, "运行状态")

        layout.addWidget(tabs, 2)

        # 日志面板
        self._log_panel = LogPanel()
        layout.addWidget(self._log_panel, 1)

        return right

    def _create_bottom_bar(self) -> QWidget:
        """创建底部控制按钮栏"""
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 4, 0, 0)

        # 开始按钮
        self._btn_start = QPushButton("▶ 开始任务")
        self._btn_start.setFixedHeight(40)
        self._btn_start.setFont(QFont("Microsoft YaHei", 11, QFont.Weight.Bold))
        self._btn_start.setObjectName("startButton")
        self._btn_start.clicked.connect(self._on_start)

        # 暂停按钮
        self._btn_pause = QPushButton("⏸ 暂停")
        self._btn_pause.setFixedHeight(40)
        self._btn_pause.setEnabled(False)
        self._btn_pause.clicked.connect(self._on_pause)

        # 停止按钮
        self._btn_stop = QPushButton("⏹ 停止")
        self._btn_stop.setFixedHeight(40)
        self._btn_stop.setEnabled(False)
        self._btn_stop.setObjectName("stopButton")
        self._btn_stop.clicked.connect(self._on_stop)

        layout.addWidget(self._btn_start, 2)
        layout.addWidget(self._btn_pause, 1)
        layout.addWidget(self._btn_stop, 1)

        return bar

    def _apply_style(self):
        """应用全局样式"""
        self.setStyleSheet("""
            QMainWindow {
                background-color: #0f0f23;
            }
            QWidget {
                color: #e0e0e0;
                font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
            }
            QTabWidget::pane {
                border: 1px solid #2a2a4a;
                border-radius: 4px;
                background: #16162b;
            }
            QTabBar::tab {
                background: #1a1a35;
                color: #aaa;
                padding: 8px 20px;
                border: 1px solid #2a2a4a;
                border-bottom: none;
                border-radius: 4px 4px 0 0;
            }
            QTabBar::tab:selected {
                background: #16162b;
                color: #fff;
            }
            QPushButton {
                background-color: #2a2a4a;
                border: 1px solid #3a3a5a;
                border-radius: 6px;
                padding: 8px 16px;
                color: #e0e0e0;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #3a3a5a;
                border-color: #5a5a8a;
            }
            QPushButton:pressed {
                background-color: #1a1a35;
            }
            QPushButton:disabled {
                background-color: #1a1a30;
                color: #555;
                border-color: #2a2a40;
            }
            QPushButton#startButton {
                background-color: #1a5a2a;
                border-color: #2a8a3a;
            }
            QPushButton#startButton:hover {
                background-color: #2a7a3a;
            }
            QPushButton#stopButton {
                background-color: #5a1a1a;
                border-color: #8a2a2a;
            }
            QPushButton#stopButton:hover {
                background-color: #7a2a2a;
            }
            QComboBox {
                background-color: #1a1a35;
                border: 1px solid #3a3a5a;
                border-radius: 4px;
                padding: 6px 12px;
                color: #e0e0e0;
            }
            QComboBox::drop-down {
                border: none;
            }
            QComboBox QAbstractItemView {
                background-color: #1a1a35;
                color: #e0e0e0;
                selection-background-color: #3a3a6a;
            }
            QSpinBox {
                background-color: #1a1a35;
                border: 1px solid #3a3a5a;
                border-radius: 4px;
                padding: 6px;
                color: #e0e0e0;
            }
            QGroupBox {
                border: 1px solid #2a2a4a;
                border-radius: 6px;
                margin-top: 12px;
                padding-top: 16px;
                font-weight: bold;
                color: #aac;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 8px;
            }
            QLabel {
                color: #ccc;
            }
            QSplitter::handle {
                background: #2a2a4a;
                width: 2px;
            }
            QStatusBar {
                background: #0a0a1a;
                color: #888;
            }
            QMenuBar {
                background: #0f0f23;
                color: #ccc;
            }
            QMenuBar::item:selected {
                background: #2a2a4a;
            }
            QMenu {
                background: #1a1a35;
                color: #ccc;
                border: 1px solid #3a3a5a;
            }
            QMenu::item:selected {
                background: #3a3a6a;
            }
        """)

    # ============ 信号连接 ============

    def _connect_signals(self):
        """连接信号和槽"""
        self._signals.status_updated.connect(self._update_status_display)
        self._signals.log_message.connect(self._log_panel.append_log)
        self._signals.task_finished.connect(self._on_task_finished_slot)
        self._signals.frame_updated.connect(self._update_preview)

    def _setup_timer(self):
        """设置状态刷新定时器"""
        self._timer = QTimer()
        self._timer.timeout.connect(self._poll_status)
        self._timer.setInterval(500)  # 500ms

    # ============ 控制按钮事件 ============

    def _on_start(self):
        """开始任务"""
        task_config = self._task_panel.get_task_config()
        if not task_config:
            QMessageBox.warning(self, "配置错误", "请检查任务配置")
            return

        combo_id = task_config["combo_id"]
        loop_count = task_config["loop_count"]
        pre_mode = task_config["pre_battle_mode"]
        post_mode = task_config["post_battle_mode"]

        combo_info = self._config.get_combo(combo_id)
        combo_name = combo_info.get("name", combo_id) if combo_info else combo_id
        pre_label = "模板匹配" if pre_mode == "template" else "VLM导航"
        post_label = "模板匹配" if post_mode == "template" else "VLM导航"

        confirmed = self._show_start_confirm_dialog(
            combo_name=combo_name,
            loop_count=loop_count,
            pre_label=pre_label,
            post_label=post_label,
        )

        if not confirmed:
            return

        self._focus_game_window_before_start()

        self._btn_start.setEnabled(False)
        self._btn_pause.setEnabled(True)
        self._btn_stop.setEnabled(True)
        self._header_status.setText("● 运行中")
        self._header_status.setStyleSheet("color: #4a4;")

        from src.core.task_scheduler import TaskScheduler
        self._scheduler = TaskScheduler(self._config)

        self._log_panel.append_log(
            f"任务启动: {combo_name} | x{loop_count} | "
            f"战前={pre_label} | 战后={post_label}"
        )

        self._timer.start()

        self._run_thread = threading.Thread(
            target=self._run_task,
            args=(combo_id, loop_count, pre_mode, post_mode),
            daemon=True,
        )
        self._run_thread.start()

    def _show_start_confirm_dialog(
        self,
        combo_name: str,
        loop_count: int,
        pre_label: str,
        post_label: str,
    ) -> bool:
        """显示更清晰的开始确认弹窗。"""
        dialog = QMessageBox(self)
        dialog.setWindowTitle("确认开始")
        dialog.setIconPixmap(self._build_start_confirm_icon(56))
        dialog.setTextFormat(Qt.TextFormat.RichText)
        dialog.setText(
            """
            <div style='font-size:28px; font-weight:700; color:#f3f6ff; margin-bottom:10px;'>
              即将开始任务
            </div>
            <div style='font-size:16px; color:#cfd6ff; line-height:1.8;'>
              <b style='color:#ffffff;'>连招方案：</b>{combo}<br/>
              <b style='color:#ffffff;'>循环次数：</b>{loops}<br/>
              <b style='color:#ffffff;'>战斗前导航：</b>{pre}<br/>
              <b style='color:#ffffff;'>战斗后导航：</b>{post}
            </div>
            <div style='margin-top:14px; padding:10px 12px; border:1px solid #3a4270; border-radius:8px; color:#dbe4ff; font-size:15px;'>
              请确保游戏已打开。
            </div>
            """.format(combo=combo_name, loops=loop_count, pre=pre_label, post=post_label)
        )
        dialog.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        dialog.setDefaultButton(QMessageBox.StandardButton.Yes)
        dialog.setMinimumWidth(680)

        dialog.setStyleSheet(
            """
            QMessageBox {
                background-color: #16162b;
            }
            QMessageBox QLabel {
                color: #f0f2ff;
                font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
                font-size: 16px;
            }
            QMessageBox QPushButton {
                min-width: 116px;
                min-height: 42px;
                background-color: #2d3157;
                border: 1px solid #40497a;
                color: #f2f5ff;
                font-size: 17px;
                font-weight: 700;
                border-radius: 10px;
                padding: 6px 12px;
            }
            QMessageBox QPushButton:hover {
                background-color: #3a3f6d;
                border-color: #59629a;
            }
            QMessageBox QPushButton:pressed {
                background-color: #24294d;
            }
            """
        )

        yes_button = dialog.button(QMessageBox.StandardButton.Yes)
        no_button = dialog.button(QMessageBox.StandardButton.No)
        if yes_button:
            yes_button.setText("开始")
        if no_button:
            no_button.setText("取消")

        return dialog.exec() == QMessageBox.StandardButton.Yes

    @staticmethod
    def _build_start_confirm_icon(size: int = 56) -> QPixmap:
        pixmap = QPixmap(QSize(size, size))
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        gradient = QLinearGradient(0, 0, size, size)
        gradient.setColorAt(0.0, QColor("#47b4ff"))
        gradient.setColorAt(1.0, QColor("#2274f3"))
        painter.setBrush(gradient)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(0, 0, size, size)

        painter.setPen(QPen(QColor("#ffffff"), max(2, size // 14)))
        font = QFont("Segoe UI", max(18, size // 2), QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "?")
        painter.end()

        return pixmap

    def _focus_game_window_before_start(self):
        """任务启动前将游戏窗口置前，优先使用配置标题（含空格）。"""
        window_title = str(self._config.get("game", "window_title", default="鸣潮  "))
        titles = [window_title]
        stripped = window_title.strip()
        if stripped and stripped != window_title:
            titles.append(stripped)

        user32 = ctypes.windll.user32
        SW_RESTORE = 9

        for title in titles:
            try:
                hwnd = user32.FindWindowW(None, title)
                if hwnd == 0:
                    continue

                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.SetForegroundWindow(hwnd)
                logger.info(f"开始前已尝试置前游戏窗口: '{title}'")
                return
            except Exception as e:
                logger.warning(f"开始前置前游戏窗口异常: title='{title}' | {e}")

        logger.warning(
            f"开始前未找到游戏窗口，标题尝试={titles}；任务将继续启动"
        )

    def _run_task(
        self,
        combo_id: str,
        loop_count: int,
        pre_mode: str,
        post_mode: str,
    ):
        """在工作线程中执行任务"""
        try:
            self._scheduler.run_task(
                combo_id=combo_id,
                loop_count=loop_count,
                pre_battle_mode=pre_mode,
                post_battle_mode=post_mode,
                blocking=True,
            )
            self._signals.task_finished.emit("任务正常完成")
        except BaseException as e:
            logger.error(f"任务执行异常: {e}")
            self._signals.task_finished.emit(f"异常: {e}")

    def _on_pause(self):
        """暂停/恢复"""
        if self._scheduler:
            status = self._scheduler.get_status()
            if status.get("is_paused"):
                self._scheduler.resume_task()
                self._btn_pause.setText("⏸ 暂停")
                self._header_status.setText("● 运行中")
                self._header_status.setStyleSheet("color: #4a4;")
                self._log_panel.append_log("任务已恢复")
            else:
                self._scheduler.pause_task()
                self._btn_pause.setText("▶ 恢复")
                self._header_status.setText("● 已暂停")
                self._header_status.setStyleSheet("color: #aa4;")
                self._log_panel.append_log("任务已暂停")

    def _on_stop(self):
        """停止任务"""
        if self._scheduler:
            reply = QMessageBox.question(
                self, "确认停止",
                "确定要停止当前任务吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._scheduler.stop_task()
                self._log_panel.append_log("用户停止任务")

    def _on_task_finished_slot(self, reason: str):
        """任务完成回调（UI线程）"""
        self._timer.stop()
        self._btn_start.setEnabled(True)
        self._btn_pause.setEnabled(False)
        self._btn_stop.setEnabled(False)
        self._btn_pause.setText("⏸ 暂停")
        self._header_status.setText("● 已完成")
        self._header_status.setStyleSheet("color: #88f;")
        self._log_panel.append_log(f"任务结束: {reason}")
        self.statusBar().showMessage(f"任务结束: {reason}")

    # ============ 状态更新 ============

    def _poll_status(self):
        """定时轮询状态"""
        if self._scheduler:
            status = self._scheduler.get_status()
            self._signals.status_updated.emit(status)

            frame = self._scheduler.get_preview_frame()
            if frame is not None:
                self._signals.frame_updated.emit(frame)

    def _update_status_display(self, status: dict):
        """更新状态信息显示"""
        pre_mode = status.get("pre_battle_mode", "template")
        post_mode = status.get("post_battle_mode", "template")
        vlm_ok = status.get("vlm_available", False)

        info_text = (
            f"当前状态: {status.get('state', '-')}\n"
            f"运行中: {status.get('is_running', False)}\n"
            f"已暂停: {status.get('is_paused', False)}\n"
            f"当前进度: {status.get('current_loop', 0)}/{status.get('loop_count', 0)}\n"
            f"连招: {status.get('combo_id', '-')}\n"
            f"战前导航: {pre_mode} | 战后导航: {post_mode}\n"
            f"VLM可用: {'是' if vlm_ok else '否'}\n"
            f"战前模板: {status.get('pre_battle_templates', 0)}个\n"
            f"战后模板: {status.get('post_battle_templates', 0)}个\n"
            f"错误次数: {status.get('error_count', 0)}\n"
            f"总耗时: {status.get('elapsed', 0)}s\n"
            f"当前状态持续: {status.get('time_in_state', 0)}s"
        )
        self._status_info.setText(info_text)
        self.statusBar().showMessage(
            f"状态: {status.get('state', '-')} | "
            f"进度: {status.get('current_loop', 0)}/{status.get('loop_count', 0)}"
        )

    def _update_preview(self, frame):
        """更新实时画面预览"""
        if frame is None:
            return
        try:
            import cv2
            h, w = frame.shape[:2]
            preview_w = self._preview_label.width()
            preview_h = self._preview_label.height()
            scale = min(preview_w / w, preview_h / h, 1.0)
            new_w = int(w * scale)
            new_h = int(h * scale)
            resized = cv2.resize(frame, (new_w, new_h))

            rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            qimg = QImage(
                rgb.data, new_w, new_h,
                new_w * 3, QImage.Format.Format_RGB888
            )
            self._preview_label.setPixmap(QPixmap.fromImage(qimg))
        except Exception:
            pass

    # ============ 菜单操作 ============

    def _reload_config(self):
        """重新加载配置"""
        self._config.reload()
        self._task_panel.refresh_config()
        self._log_panel.append_log("配置已重新加载")
        self.statusBar().showMessage("配置已重新加载")

    def _test_capture(self):
        """截图测试"""
        self._log_panel.append_log("截图测试...")
        try:
            from src.vision.screen_capture import ScreenCapture
            cap = ScreenCapture(self._config)
            cap.find_game_window()
            frame = cap.grab()
            if frame is not None:
                self._signals.frame_updated.emit(frame)
                self._log_panel.append_log(
                    f"截图成功: {frame.shape[1]}x{frame.shape[0]}"
                )
            else:
                self._log_panel.append_log("截图失败: 返回 None")
            cap.release()
        except Exception as e:
            self._log_panel.append_log(f"截图测试异常: {e}")

    def _test_template(self):
        """模板匹配测试"""
        self._log_panel.append_log("模板匹配测试...")
        try:
            from src.vision.template_matcher import TemplateMatcher
            matcher = TemplateMatcher(self._config)
            names = matcher.template_names
            self._log_panel.append_log(f"已加载 {len(names)} 个模板: {names[:10]}...")
        except Exception as e:
            self._log_panel.append_log(f"模板匹配测试异常: {e}")

    def _show_about(self):
        """关于对话框"""
        QMessageBox.about(
            self,
            "关于",
            "鸣潮每日任务Agent v0.3.0\n\n"
            "三阶段自动化: 战前导航 > 战斗连招 > 战后领奖\n"
            "导航模式: 模板匹配 / VLM智能导航\n"
            "战斗模式: 固定连招 (fixed)\n\n"
            "仅供学习交流使用。",
        )

    # ============ 窗口事件 ============

    def closeEvent(self, event):
        """窗口关闭事件"""
        if self._scheduler and self._scheduler.get_status().get("is_running"):
            reply = QMessageBox.question(
                self,
                "确认退出",
                "任务正在运行中，确定要退出吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._scheduler.stop_task()

        self._timer.stop()
        event.accept()
