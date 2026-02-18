"""
有限状态机 (FSM) - 简化三阶段流程
PRE_BATTLE -> COMBAT -> POST_BATTLE，支持循环。
"""

import time
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from loguru import logger


class GameState(Enum):
    """游戏自动化状态"""

    IDLE = "idle"                   # 空闲 / 等待启动
    PRE_BATTLE = "pre_battle"       # 战斗前：按顺序点击图标
    COMBAT = "combat"               # 战斗中：执行连招
    POST_BATTLE = "post_battle"     # 战斗后：领取奖励点击图标
    FINISHED = "finished"           # 任务完成
    ERROR = "error"                 # 异常
    PAUSED = "paused"               # 暂停


# 合法状态转换表
_VALID_TRANSITIONS = {
    (GameState.IDLE, GameState.PRE_BATTLE),
    (GameState.IDLE, GameState.FINISHED),
    (GameState.PRE_BATTLE, GameState.COMBAT),
    (GameState.PRE_BATTLE, GameState.ERROR),
    (GameState.COMBAT, GameState.POST_BATTLE),
    (GameState.COMBAT, GameState.ERROR),
    (GameState.POST_BATTLE, GameState.IDLE),       # 循环回 IDLE 检查是否继续
    (GameState.POST_BATTLE, GameState.FINISHED),
    (GameState.POST_BATTLE, GameState.ERROR),
    (GameState.ERROR, GameState.IDLE),              # 恢复重试
    (GameState.ERROR, GameState.FINISHED),          # 放弃
    (GameState.PAUSED, GameState.IDLE),             # 恢复
}
# 任何状态都可以进入 ERROR / PAUSED
for _s in GameState:
    _VALID_TRANSITIONS.add((_s, GameState.ERROR))
    _VALID_TRANSITIONS.add((_s, GameState.PAUSED))


class StateHandler:
    """状态处理器基类"""

    def on_enter(self, context: "StateMachineContext"):
        pass

    def on_tick(self, context: "StateMachineContext") -> Optional[GameState]:
        raise NotImplementedError

    def on_exit(self, context: "StateMachineContext"):
        pass


class StateMachineContext:
    """状态机上下文 - 在状态间共享的运行时数据"""

    def __init__(self):
        # 任务配置
        self.combo_id: str = "default"
        self.loop_count: int = 1              # 总循环次数
        self.current_loop: int = 0            # 当前第几轮

        # 导航模式
        self.pre_battle_mode: str = "template"    # template | vlm
        self.post_battle_mode: str = "template"   # template | vlm

        # 错误追踪
        self.error_count: int = 0
        self.max_retries: int = 3
        self.last_error: str = ""

        # 时间
        self.state_enter_time: float = 0.0
        self.task_start_time: float = 0.0

        # 控制标记
        self.is_running: bool = False
        self.is_paused: bool = False
        self.should_stop: bool = False

        # 外部模块引用（由 TaskScheduler 注入）
        self.vision = None
        self.controller = None
        self.config = None
        self.vlm_navigator = None             # VLMNavigator 实例
        self.pre_battle_runner = None         # ClickSequenceRunner 实例
        self.post_battle_runner = None        # ClickSequenceRunner 实例
        self.combat_engine = None             # CombatEngine 实例

    def time_in_state(self) -> float:
        return time.time() - self.state_enter_time

    def total_elapsed(self) -> float:
        return time.time() - self.task_start_time


class StateMachine:
    """简化三阶段状态机"""

    def __init__(self):
        self._state: GameState = GameState.IDLE
        self._handlers: Dict[GameState, StateHandler] = {}
        self._context = StateMachineContext()
        self._callbacks: Dict[str, List[Callable]] = {
            "on_state_change": [],
            "on_error": [],
            "on_tick": [],
            "on_finished": [],
        }
        self._tick_interval: float = 0.1

        logger.info("状态机已初始化")

    @property
    def state(self) -> GameState:
        return self._state

    @property
    def context(self) -> StateMachineContext:
        return self._context

    @property
    def is_running(self) -> bool:
        return self._context.is_running

    def register_handler(self, state: GameState, handler: StateHandler):
        self._handlers[state] = handler
        logger.debug(f"注册处理器: {state.value} -> {handler.__class__.__name__}")

    def on(self, event: str, callback: Callable):
        if event in self._callbacks:
            self._callbacks[event].append(callback)

    def _emit(self, event: str, *args, **kwargs):
        for cb in self._callbacks.get(event, []):
            try:
                cb(*args, **kwargs)
            except Exception as e:
                logger.error(f"回调异常 [{event}]: {e}")

    def transition(self, new_state: GameState, reason: str = ""):
        old_state = self._state

        if (old_state, new_state) not in _VALID_TRANSITIONS:
            logger.warning(f"非法转换: {old_state.value} -> {new_state.value}")
            return

        # 退出旧状态
        old_handler = self._handlers.get(old_state)
        if old_handler:
            try:
                old_handler.on_exit(self._context)
            except Exception as e:
                logger.error(f"退出异常 [{old_state.value}]: {e}")

        self._state = new_state
        self._context.state_enter_time = time.time()

        logger.info(
            f"状态: {old_state.value} -> {new_state.value}"
            + (f" ({reason})" if reason else "")
        )

        # 进入新状态
        new_handler = self._handlers.get(new_state)
        if new_handler:
            try:
                new_handler.on_enter(self._context)
            except Exception as e:
                logger.error(f"进入异常 [{new_state.value}]: {e}")

        self._emit("on_state_change", old_state, new_state, reason)

    def start(
        self,
        combo_id: str = "default",
        loop_count: int = 1,
        pre_battle_mode: str = "template",
        post_battle_mode: str = "template",
    ):
        """启动任务"""
        self._context.combo_id = combo_id
        self._context.loop_count = loop_count
        self._context.pre_battle_mode = pre_battle_mode
        self._context.post_battle_mode = post_battle_mode
        self._context.current_loop = 0
        self._context.error_count = 0
        self._context.is_running = True
        self._context.is_paused = False
        self._context.should_stop = False
        self._context.task_start_time = time.time()

        logger.info(
            f"任务启动 | 连招={combo_id} | 循环={loop_count} | "
            f"战前={pre_battle_mode} | 战后={post_battle_mode}"
        )
        self.transition(GameState.PRE_BATTLE, "任务启动")

    def stop(self, reason: str = "用户停止"):
        self._context.should_stop = True
        self._context.is_running = False
        logger.info(f"任务停止: {reason}")
        self._state = GameState.FINISHED
        self._emit("on_finished", reason)

    def pause(self):
        if self._context.is_running and not self._context.is_paused:
            self._context.is_paused = True
            self.transition(GameState.PAUSED, "暂停")

    def resume(self):
        if self._context.is_paused:
            self._context.is_paused = False
            self.transition(GameState.IDLE, "恢复")

    def tick(self) -> bool:
        """主循环一次迭代。返回 True=继续, False=结束。"""
        if not self._context.is_running:
            return False
        if self._context.is_paused:
            time.sleep(0.5)
            return True
        if self._context.should_stop:
            return False

        handler = self._handlers.get(self._state)
        if handler is None:
            if self._state == GameState.FINISHED:
                self._context.is_running = False
                self._emit("on_finished", "正常完成")
                return False
            return True

        try:
            next_state = handler.on_tick(self._context)
            if next_state is not None and next_state != self._state:
                self.transition(next_state)
            self._emit("on_tick", self._state)
        except Exception as e:
            logger.error(f"Tick 异常 [{self._state.value}]: {e}")
            self._context.last_error = str(e)
            self._context.error_count += 1
            self._emit("on_error", self._state, e)
            if self._context.error_count >= self._context.max_retries:
                self.stop("错误过多")
                return False
            self.transition(GameState.ERROR, f"异常: {e}")

        time.sleep(self._tick_interval)
        return True

    def run_blocking(self):
        """阻塞式运行直到完成"""
        logger.info("进入阻塞运行")
        while self.tick():
            pass
        logger.info(
            f"任务结束 | 耗时: {self._context.total_elapsed():.1f}s | "
            f"完成: {self._context.current_loop}/{self._context.loop_count}"
        )

    def get_status(self) -> Dict[str, Any]:
        return {
            "state": self._state.value,
            "is_running": self._context.is_running,
            "is_paused": self._context.is_paused,
            "current_loop": self._context.current_loop,
            "loop_count": self._context.loop_count,
            "error_count": self._context.error_count,
            "elapsed": round(self._context.total_elapsed(), 1),
            "time_in_state": round(self._context.time_in_state(), 1),
            "combo_id": self._context.combo_id,
            "pre_battle_mode": self._context.pre_battle_mode,
            "post_battle_mode": self._context.post_battle_mode,
        }
