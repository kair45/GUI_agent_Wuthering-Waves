"""
日志系统初始化
使用 loguru 提供结构化日志，支持控制台 + 文件输出。
"""

import sys
from pathlib import Path
from typing import Optional

from loguru import logger


def setup_logger(
    level: str = "INFO",
    log_dir: str = "logs",
    max_log_files: int = 30,
    console_output: bool = True,
) -> None:
    """初始化日志系统。

    Args:
        level: 日志级别 (DEBUG/INFO/WARNING/ERROR)
        log_dir: 日志文件目录
        max_log_files: 最大保留日志文件数
        console_output: 是否输出到控制台
    """
    # 移除默认 handler
    logger.remove()

    # 控制台输出
    if console_output:
        logger.add(
            sys.stderr,
            level=level,
            format=(
                "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
                "<level>{level: <8}</level> | "
                "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
                "<level>{message}</level>"
            ),
            colorize=True,
        )

    # 文件输出
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    logger.add(
        str(log_path / "wuthering_agent_{time:YYYY-MM-DD}.log"),
        level=level,
        format=(
            "{time:YYYY-MM-DD HH:mm:ss.SSS} | "
            "{level: <8} | "
            "{name}:{function}:{line} | "
            "{message}"
        ),
        rotation="00:00",  # 每天轮转
        retention=f"{max_log_files} days",
        encoding="utf-8",
        enqueue=False,
    )

    logger.info(f"日志系统已初始化 | 级别={level} | 目录={log_path.absolute()}")


def setup_logger_from_config(config_dict: Optional[dict] = None) -> None:
    """从配置字典初始化日志系统"""
    if config_dict is None:
        config_dict = {}

    logging_conf = config_dict.get("logging", {})
    setup_logger(
        level=logging_conf.get("level", "INFO"),
        log_dir=logging_conf.get("log_dir", "logs"),
        max_log_files=logging_conf.get("max_log_files", 30),
        console_output=logging_conf.get("console_output", True),
    )
