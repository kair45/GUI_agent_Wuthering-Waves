"""
鸣潮每日任务Agent - 主入口
三阶段流程: 战斗前导航 -> 战斗连招(fixed) -> 战斗后领奖
导航支持: 模板匹配 / VLM智能导航
"""

import sys
import threading
import traceback
import faulthandler
from pathlib import Path

from loguru import logger

ROOT_DIR = Path(__file__).parent
sys.path.insert(0, str(ROOT_DIR))

from src.config_manager import ConfigManager
from src.logger_setup import setup_logger_from_config


_FAULT_HANDLER_FILE = None


def _setup_crash_handlers(root_dir: Path):
    """安装全局崩溃处理，避免无日志退出。"""
    global _FAULT_HANDLER_FILE

    crash_log_dir = root_dir / "logs"
    crash_log_dir.mkdir(parents=True, exist_ok=True)
    crash_log_path = crash_log_dir / "crash.log"

    _FAULT_HANDLER_FILE = open(crash_log_path, "a", encoding="utf-8")
    faulthandler.enable(file=_FAULT_HANDLER_FILE, all_threads=True)

    def _log_unhandled(exc_type, exc_value, exc_tb):
        try:
            logger.error("未捕获异常(主线程): {}", exc_value)
            logger.error("{}", "".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
        except Exception:
            pass

    def _log_thread_unhandled(args):
        try:
            logger.error("未捕获异常(线程 {}): {}", args.thread.name, args.exc_value)
            logger.error(
                "{}",
                "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)),
            )
        except Exception:
            pass

    sys.excepthook = _log_unhandled
    threading.excepthook = _log_thread_unhandled


def main():
    config = ConfigManager.get_instance(str(ROOT_DIR / "config"))
    setup_logger_from_config(config.settings)
    _setup_crash_handlers(ROOT_DIR)

    logger.info("=" * 50)
    logger.info("鸣潮每日任务Agent v0.3.0 启动")
    logger.info("=" * 50)

    if "--cli" in sys.argv:
        run_cli(config)
    else:
        run_gui(config)


def run_cli(config: ConfigManager):
    """命令行模式"""
    from src.core.task_scheduler import TaskScheduler

    logger.info("CLI模式")

    # 显示可用连招
    combos = config.get_all_combos()
    print("\n可用连招方案:")
    print("-" * 50)
    for idx, (combo_id, info) in enumerate(combos.items(), 1):
        seq_len = len(info.get("sequence", []))
        print(f"  {idx}. {info.get('name', combo_id)} ({seq_len}步)")
    print("-" * 50)

    # 连招选择
    combo_id = config.get_default_combo_id()
    try:
        choice = input(f"\n连招方案编号 (回车用默认 '{combo_id}'): ").strip()
        if choice:
            combo_idx = int(choice) - 1
            combo_id = list(combos.keys())[combo_idx]
    except (ValueError, IndexError):
        pass

    # 导航模式（仅VLM）
    pre_mode = "vlm"
    post_mode = "vlm"
    print(f"\n导航模式固定: 战前={pre_mode} | 战后={post_mode}")

    # VLM 状态（必需）
    api_key = config.get_vlm_api_key()
    if not api_key:
        print("\n[错误] VLM API密钥未配置，无法启动")
        print("  请在 config/settings.yaml 中设置 vlm.api_key")
        print("  或设置环境变量 VLM_API_KEY")
        return

    # 循环次数
    loop_count = config.get("task", "loop_count", default=1)
    loop_input = input(f"\n循环次数 (回车用默认 {loop_count}): ").strip()
    if loop_input.isdigit():
        loop_count = int(loop_input)

    # 显示资产文件夹状态
    pre_dir = Path(config.get_pre_battle_config().get("template_dir", "assets/pre_battle"))
    post_dir = Path(config.get_post_battle_config().get("template_dir", "assets/post_battle"))
    end_dir = Path(config.get_combat_flow_config().get("end_templates_dir", "assets/combat_end"))

    pre_count = _count_images(pre_dir)
    post_count = _count_images(post_dir)
    end_count = _count_images(end_dir)

    print(f"\n流程配置:")
    print(f"  战斗前步骤: {pre_count} 个截图 ({pre_dir}) [模式: {pre_mode}]")
    print(f"  战斗结束检测: {end_count} 个截图 ({end_dir})")
    print(f"  战斗后步骤: {post_count} 个截图 ({post_dir}) [模式: {post_mode}]")
    print(f"  连招: {combo_id} | 循环: {loop_count}")
    if api_key:
        vlm_model = config.get_vlm_config().get("model", "?")
        print(f"  VLM: 已配置 ({vlm_model})")
    else:
        print(f"  VLM: 未配置")

    confirm = input("\n确认开始? (y/n): ").strip().lower()
    if confirm != "y":
        print("已取消")
        return

    scheduler = TaskScheduler(config)
    scheduler.run_task(
        combo_id=combo_id,
        loop_count=loop_count,
        pre_battle_mode=pre_mode,
        post_battle_mode=post_mode,
        blocking=True,
    )


def run_gui(config: ConfigManager):
    """GUI模式"""
    try:
        from PyQt6.QtCore import qInstallMessageHandler
        from PyQt6.QtWidgets import QApplication
        from src.gui.main_window import MainWindow

        def _qt_message_handler(mode, context, message):
            try:
                logger.error(f"Qt消息[{mode}]: {message}")
            except Exception:
                pass

        qInstallMessageHandler(_qt_message_handler)

        logger.info("GUI模式")
        app = QApplication(sys.argv)
        app.setApplicationName("鸣潮每日任务Agent")
        app.setStyle("Fusion")

        window = MainWindow(config)
        window.show()
        exit_code = app.exec()
        logger.info(f"GUI退出，exit_code={exit_code}")
        sys.exit(exit_code)

    except ImportError:
        logger.warning("PyQt6未安装，回退到CLI模式")
        run_cli(config)
    except Exception as e:
        logger.exception(f"GUI主循环异常: {e}")
        raise


def _count_images(directory: Path) -> int:
    """统计目录下的图片文件数"""
    if not directory.exists():
        return 0
    exts = {".png", ".jpg", ".jpeg", ".bmp"}
    return sum(1 for f in directory.iterdir() if f.suffix.lower() in exts)


if __name__ == "__main__":
    main()
