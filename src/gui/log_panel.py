"""
日志面板
显示运行时日志，支持滚动和过滤。
"""

from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QTextCursor, QColor
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QTextEdit,
    QLabel,
    QPushButton,
    QComboBox,
)

from loguru import logger


class LogPanel(QWidget):
    """日志显示面板"""

    log_received = pyqtSignal(str, str)

    # 日志级别颜色映射
    LEVEL_COLORS = {
        "DEBUG": "#666",
        "INFO": "#aaddaa",
        "WARNING": "#dddd66",
        "ERROR": "#dd6666",
        "CRITICAL": "#ff4444",
    }

    def __init__(self):
        super().__init__()
        self._max_lines = 500
        self._auto_scroll = True
        self._setup_ui()
        self.log_received.connect(self.append_log)
        self._setup_loguru_sink()

    def _setup_ui(self):
        """构建界面"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        # 工具栏
        toolbar = QHBoxLayout()

        label = QLabel("运行日志")
        label.setFont(QFont("Microsoft YaHei", 10, QFont.Weight.Bold))
        label.setStyleSheet("color: #aac;")
        toolbar.addWidget(label)

        toolbar.addStretch()

        # 日志级别过滤
        self._level_filter = QComboBox()
        self._level_filter.addItems(["全部", "DEBUG", "INFO", "WARNING", "ERROR"])
        self._level_filter.setCurrentText("全部")
        self._level_filter.setFixedWidth(90)
        toolbar.addWidget(self._level_filter)

        # 清空按钮
        btn_clear = QPushButton("清空")
        btn_clear.setFixedWidth(60)
        btn_clear.clicked.connect(self._clear)
        toolbar.addWidget(btn_clear)

        # 自动滚动
        self._btn_scroll = QPushButton("自动滚动: 开")
        self._btn_scroll.setFixedWidth(100)
        self._btn_scroll.clicked.connect(self._toggle_auto_scroll)
        toolbar.addWidget(self._btn_scroll)

        layout.addLayout(toolbar)

        # 日志文本区域
        self._text_edit = QTextEdit()
        self._text_edit.setReadOnly(True)
        self._text_edit.setFont(QFont("Consolas", 9))
        self._text_edit.setStyleSheet(
            "QTextEdit {"
            "  background-color: #0a0a1a;"
            "  color: #aaa;"
            "  border: 1px solid #2a2a4a;"
            "  border-radius: 4px;"
            "  padding: 4px;"
            "}"
        )
        layout.addWidget(self._text_edit)

    def _setup_loguru_sink(self):
        """添加 loguru sink 以接收日志"""
        logger.add(
            self._loguru_sink,
            format="{time:HH:mm:ss} | {level: <8} | {message}",
            level="DEBUG",
            colorize=False,
            enqueue=False,
        )

    def _loguru_sink(self, message):
        """loguru 自定义 sink"""
        try:
            record = message.record
            level = record["level"].name
            text = str(message).strip()
            self.log_received.emit(text, level)
        except Exception:
            pass

    def append_log(self, text: str, level: str = "INFO"):
        """追加一条日志。

        Args:
            text: 日志文本
            level: 日志级别
        """
        # 级别过滤
        filter_level = self._level_filter.currentText()
        if filter_level != "全部":
            levels_order = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
            try:
                filter_idx = levels_order.index(filter_level)
                current_idx = levels_order.index(level.upper()) if level.upper() in levels_order else 1
                if current_idx < filter_idx:
                    return
            except ValueError:
                pass

        # 颜色
        color = self.LEVEL_COLORS.get(level.upper(), "#aaa")

        # 如果文本中没有时间戳，加上
        if not text[:2].isdigit():
            timestamp = datetime.now().strftime("%H:%M:%S")
            text = f"{timestamp} | {text}"

        # 追加HTML格式文本
        html = f'<span style="color: {color};">{self._escape_html(text)}</span><br>'
        self._text_edit.insertHtml(html)

        # 限制行数
        if self._text_edit.document().blockCount() > self._max_lines:
            cursor = self._text_edit.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            cursor.movePosition(
                QTextCursor.MoveOperation.Down,
                QTextCursor.MoveMode.KeepAnchor,
                self._text_edit.document().blockCount() - self._max_lines,
            )
            cursor.removeSelectedText()

        # 自动滚动
        if self._auto_scroll:
            scrollbar = self._text_edit.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    @staticmethod
    def _escape_html(text: str) -> str:
        """转义 HTML 特殊字符"""
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace(" ", "&nbsp;")
        )

    def _clear(self):
        """清空日志"""
        self._text_edit.clear()

    def _toggle_auto_scroll(self):
        """切换自动滚动"""
        self._auto_scroll = not self._auto_scroll
        self._btn_scroll.setText(
            f"自动滚动: {'开' if self._auto_scroll else '关'}"
        )

    def get_text(self) -> str:
        """获取全部日志文本"""
        return self._text_edit.toPlainText()
