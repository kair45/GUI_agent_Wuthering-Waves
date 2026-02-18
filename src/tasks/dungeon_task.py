"""
副本任务处理器 - 三阶段流程

IDLE -> PRE_BATTLE -> COMBAT -> POST_BATTLE -> (循环或FINISHED)

PRE_BATTLE / POST_BATTLE 支持两种模式:
  - template: ClickSequenceRunner 按序点击图标
  - vlm: VLMNavigator 截图发给VLM，执行返回的操作

COMBAT: 仅 fixed 模式（CombatEngine 按连招执行）
"""

import ctypes
import ctypes.wintypes
import time
from pathlib import Path
from typing import Optional

from loguru import logger

from src.core.state_machine import GameState, StateHandler, StateMachineContext


class IdleHandler(StateHandler):
    """空闲状态 - 判断是否开始/继续循环"""

    def on_enter(self, context: StateMachineContext):
        pass

    def on_tick(self, context: StateMachineContext) -> GameState:
        if context.should_stop:
            return GameState.FINISHED

        if context.current_loop < context.loop_count:
            context.current_loop += 1
            logger.info(f"=== 开始第 {context.current_loop}/{context.loop_count} 轮 ===")
            return GameState.PRE_BATTLE
        else:
            return GameState.FINISHED


class PreBattleHandler(StateHandler):
    """战斗前处理 - 支持 template / vlm 双模式"""

    def __init__(self):
        self._initialized = False
        self._vlm_targets = []
        self._vlm_target_idx = 0
        self._forward_actions: dict = {}
        self._forward_done_steps: set = set()
        self._forward_key = "w"
        self._click_with_alt = True
        self._require_start_hotkey = True
        self._start_hotkey = "f8"
        self._start_hotkey_vk = 0x77
        self._start_hotkey_modifiers = []
        self._start_hotkey_mod_flags = 0
        self._hotkey_unlocked = False
        self._hotkey_down_latch = False
        self._hotkey_id = 0x1777
        self._hotkey_registered = False
        self._no_target_retry_wait = 3.0
        self._wait_for_loading_steps: set = set()
        self._loading_check_interval: float = 1.5
        self._loading_check_timeout: float = 60.0

    def on_enter(self, context: StateMachineContext):
        self._initialized = False
        mode = context.pre_battle_mode
        logger.info(f"[战斗前] 模式: {mode}")

        if mode == "template":
            runner = context.pre_battle_runner
            if runner:
                runner.reset()
                if runner.total_steps == 0:
                    logger.warning("[战斗前] template模式但无模板，将直接跳到战斗")
            else:
                logger.warning("[战斗前] ClickSequenceRunner 未初始化")
        elif mode == "vlm":
            nav = context.vlm_navigator
            if nav is None or not nav.is_available:
                logger.error("[战斗前] VLM不可用，当前仅支持vlm模式")
                context.last_error = "战斗前VLM不可用"

            pre_conf = context.config.get_pre_battle_config()
            skill_conf = pre_conf.get("vlm_skill", {})
            
            # 读取前进动作配置（字典格式：步骤 -> 时长）
            self._forward_actions = skill_conf.get("forward_actions", {})
            if self._forward_actions:
                logger.info(f"[战斗前] 已加载前进动作配置: {self._forward_actions}")

            # 读取等待加载配置
            raw_loading_steps = skill_conf.get("wait_for_loading_steps", [])
            self._wait_for_loading_steps = set(int(s) for s in raw_loading_steps)
            self._loading_check_interval = float(skill_conf.get("loading_check_interval_sec", 3))
            self._loading_check_timeout = float(skill_conf.get("loading_check_timeout_sec", 60))
            if self._wait_for_loading_steps:
                logger.info(f"[战斗前] 等待加载结束后才按W的步骤: {sorted(self._wait_for_loading_steps)}")

            self._forward_done_steps = set()
            self._forward_key = str(skill_conf.get("forward_key", "w"))
            self._click_with_alt = bool(skill_conf.get("click_with_alt", True))
            self._no_target_retry_wait = float(skill_conf.get("no_target_retry_wait_sec", 3))

            self._require_start_hotkey = bool(
                context.config.get("task", "require_start_hotkey", default=True)
            )
            self._start_hotkey = str(
                context.config.get("task", "start_hotkey", default="f8")
            ).lower()
            (
                self._start_hotkey_vk,
                self._start_hotkey_modifiers,
                self._start_hotkey_mod_flags,
            ) = self._parse_hotkey(
                self._start_hotkey
            )
            self._hotkey_unlocked = (not self._require_start_hotkey) or (context.current_loop > 1)
            self._hotkey_down_latch = False
            self._unregister_hotkey()

            if self._require_start_hotkey and context.current_loop <= 1:
                self._register_hotkey()

            if self._require_start_hotkey and context.current_loop <= 1:
                logger.info(
                    f"[战斗前] 等待启动热键 {self._start_hotkey.upper()}，"
                    f"请切到游戏窗口后按键开始"
                )

            self._vlm_targets = self._load_vlm_targets(
                context.config.get_pre_battle_config().get("template_dir", "assets/pre_battle")
            )
            self._vlm_target_idx = 0
            logger.info(f"[战斗前] VLM参考小图: {len(self._vlm_targets)} 张")

        self._initialized = True

    def on_tick(self, context: StateMachineContext) -> GameState:
        if context.should_stop:
            return GameState.FINISHED

        mode = context.pre_battle_mode

        if mode == "template":
            return self._tick_template(context)
        elif mode == "vlm":
            return self._tick_vlm(context)
        else:
            logger.error(f"[战斗前] 未知模式: {mode}")
            return GameState.ERROR

    def _tick_template(self, context: StateMachineContext) -> GameState:
        """模板匹配模式"""
        runner = context.pre_battle_runner
        if runner is None:
            logger.error("[战斗前] ClickSequenceRunner 未初始化")
            return GameState.ERROR

        if runner.total_steps == 0:
            return GameState.COMBAT

        result = runner.tick()
        if result == "complete":
            logger.info("[战斗前] 模板点击序列完成，进入战斗")
            return GameState.COMBAT
        elif result == "error":
            context.last_error = "战斗前模板匹配失败"
            return GameState.ERROR

        return None  # 继续当前状态

    def _tick_vlm(self, context: StateMachineContext) -> GameState:
        """VLM导航模式"""
        nav = context.vlm_navigator
        if nav is None or not nav.is_available:
            logger.error("[战斗前] VLMNavigator 未初始化")
            return GameState.ERROR

        if not self._hotkey_unlocked:
            if self._is_hotkey_triggered():
                self._hotkey_unlocked = True
                self._unregister_hotkey()
                logger.info(f"[战斗前] 检测到热键 {self._start_hotkey.upper()}，开始导航")
            return None

        prompt = context.config.get_vlm_pre_battle_prompt()
        target_path, target_name, target_step, target_skill_prompt = self._current_target()
        if target_path:
            logger.info(
                f"[战斗前] 当前目标小图: step={target_step} | name={target_name} | path={target_path}"
            )
        else:
            logger.info("[战斗前] 当前无目标小图（已用完或目录为空）")

        if target_step in self._forward_actions and target_step not in self._forward_done_steps:
            hold_ms = self._forward_actions[target_step]
            # 如果该步骤需要等待加载结束，先轮询VLM直到不再是加载画面
            if target_step in self._wait_for_loading_steps:
                deadline = time.time() + self._loading_check_timeout
                logger.info(f"[战斗前] 步骤{target_step}: 等待加载画面结束后再按W")
                while time.time() < deadline:
                    if context.should_stop:
                        return None
                    if not nav.check_loading():
                        logger.info(f"[战斗前] 步骤{target_step}: 加载已结束，开始按W")
                        break
                    logger.info(f"[战斗前] 步骤{target_step}: 仍在加载中，{self._loading_check_interval:.1f}s后再检测")
                    time.sleep(self._loading_check_interval)
                else:
                    logger.warning(f"[战斗前] 步骤{target_step}: 等待加载超时({self._loading_check_timeout:.0f}s)，强制按W")
            logger.info(
                f"[战斗前] 步骤{target_step}前进: 按{self._forward_key.upper()} {hold_ms}ms"
            )
            context.controller.key_press(self._forward_key, hold_ms=hold_ms)
            self._forward_done_steps.add(target_step)

        enhanced_prompt = self._build_prebattle_step_prompt(
            prompt,
            target_step,
            target_name,
            target_skill_prompt=target_skill_prompt,
        )
        result = nav.tick(
            enhanced_prompt,
            reference_image_path=target_path,
            reference_name=target_name,
            click_with_alt=self._click_with_alt,
        )

        if result.get("error"):
            logger.warning(f"[战斗前] VLM错误: {result['error']}")
            # VLM偶尔出错不立即失败，等下一次tick重试
            return None

        if result.get("is_target_reached"):
            logger.info("[战斗前] VLM判定已进入战斗画面")
            return GameState.COMBAT

        if result.get("target_matched", False) and self._vlm_target_idx < len(self._vlm_targets):
            self._vlm_target_idx += 1
            logger.info(
                f"[战斗前] 参考小图推进: {self._vlm_target_idx}/{len(self._vlm_targets)}"
            )
            if self._vlm_target_idx >= len(self._vlm_targets):
                logger.info("[战斗前] 所有参考小图已完成，直接进入战斗")
                return GameState.COMBAT
        elif self._vlm_target_idx < len(self._vlm_targets):
            logger.info(
                f"[战斗前] 当前大图未匹配到目标小图，{self._no_target_retry_wait:.1f}s后重试上传"
            )
            time.sleep(self._no_target_retry_wait)

        return None  # 继续等VLM下一步

    def _current_target(self):
        if self._vlm_target_idx >= len(self._vlm_targets):
            return None, "", None, ""

        target = self._vlm_targets[self._vlm_target_idx]
        return (
            target.get("image_path"),
            target.get("name", ""),
            target.get("step"),
            target.get("skill_prompt", ""),
        )

    @staticmethod
    def _build_prebattle_step_prompt(
        base_prompt: str,
        target_step,
        target_name: str,
        target_skill_prompt: str = "",
    ) -> str:
        hints = [
            "",
            "【执行约束】",
            "- 若有多个相似按钮，必须先定位与目标小图一致的卡片/条目，再点击该条目右侧按钮。",
            "- 不要点击其他条目的同名按钮。",
            "- 若当前大图中未找到目标小图，禁止返回click动作，仅返回wait或必要按键。",
            "- 仅当已确认命中当前小图并执行对应点击时，target_matched 才能为 true。",
        ]

        if target_step is not None:
            hints.append(f"- 当前目标步骤: {target_step} ({target_name})")

        if target_step == 3:
            hints.append("- 当前为步骤3：存在多个“前往”按钮时，只能点击与目标小图对应条目右侧的“前往”。")

        if target_skill_prompt:
            hints.extend([
                "",
                "【当前步骤Skill提示（来自同名.md）】",
                target_skill_prompt,
            ])

        return base_prompt + "\n" + "\n".join(hints)

    @classmethod
    def _resolve_virtual_key(cls, key_name: str) -> int:
        name = key_name.lower().strip()
        if name.startswith("f") and name[1:].isdigit():
            idx = int(name[1:])
            if 1 <= idx <= 24:
                return 0x6F + idx
        if name == "alt":
            return 0x12
        if name == "ctrl":
            return 0x11
        if name == "shift":
            return 0x10
        if len(name) == 1 and name.isalpha():
            return ord(name.upper())
        if len(name) == 1 and name.isdigit():
            return ord(name)
        return 0x77  # 默认F8

    @classmethod
    def _parse_hotkey(cls, hotkey: str):
        parts = [p.strip().lower() for p in hotkey.split("+") if p.strip()]
        if not parts:
            return 0x77, [], 0

        if len(parts) == 1:
            return cls._resolve_virtual_key(parts[0]), [], 0

        modifiers = []
        mod_flags = 0
        main_key = None
        for part in parts:
            if part in {"alt", "ctrl", "shift"}:
                vk = cls._resolve_virtual_key(part)
                modifiers.append(vk)
                if part == "alt":
                    mod_flags |= 0x0001
                elif part == "ctrl":
                    mod_flags |= 0x0002
                elif part == "shift":
                    mod_flags |= 0x0004
            else:
                main_key = cls._resolve_virtual_key(part)

        if main_key is None:
            main_key = 0x77
        return main_key, modifiers, mod_flags

    def _register_hotkey(self):
        """注册系统级热键，解决轮询漏检问题。"""
        try:
            user32 = ctypes.windll.user32
            ok = user32.RegisterHotKey(
                None,
                self._hotkey_id,
                self._start_hotkey_mod_flags,
                self._start_hotkey_vk,
            )
            self._hotkey_registered = bool(ok)
            if self._hotkey_registered:
                logger.info(f"[战斗前] 热键已注册: {self._start_hotkey.upper()}")
            else:
                logger.warning(
                    f"[战斗前] 热键注册失败: {self._start_hotkey.upper()}，将回退按键轮询"
                )
        except Exception as e:
            self._hotkey_registered = False
            logger.warning(f"[战斗前] 热键注册异常，将回退按键轮询: {e}")

    def _unregister_hotkey(self):
        if not self._hotkey_registered:
            return
        try:
            ctypes.windll.user32.UnregisterHotKey(None, self._hotkey_id)
        except Exception:
            pass
        finally:
            self._hotkey_registered = False

    def _is_hotkey_triggered(self) -> bool:
        """优先读取系统热键消息，失败时回退到按键轮询。"""
        if self._hotkey_registered:
            try:
                user32 = ctypes.windll.user32
                msg = ctypes.wintypes.MSG()
                PM_REMOVE = 0x0001
                WM_HOTKEY = 0x0312
                while user32.PeekMessageW(ctypes.byref(msg), None, WM_HOTKEY, WM_HOTKEY, PM_REMOVE):
                    if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                        return True
            except Exception:
                pass
        return self._is_hotkey_pressed_once()

    def _is_hotkey_pressed_once(self) -> bool:
        try:
            for mod_vk in self._start_hotkey_modifiers:
                mod_state = ctypes.windll.user32.GetAsyncKeyState(mod_vk)
                if (mod_state & 0x8000) == 0:
                    self._hotkey_down_latch = False
                    return False

            state = ctypes.windll.user32.GetAsyncKeyState(self._start_hotkey_vk)
            is_down = (state & 0x8000) != 0
            was_pressed_since_last_check = (state & 0x0001) != 0
            pressed_once = was_pressed_since_last_check or (is_down and not self._hotkey_down_latch)
            self._hotkey_down_latch = is_down
            return pressed_once
        except Exception:
            return True

    @staticmethod
    def _load_vlm_targets(directory: str):
        d = Path(directory)
        if not d.exists():
            return []
        exts = {".png", ".jpg", ".jpeg", ".bmp"}
        targets = []
        for image_path in sorted(d.iterdir()):
            if image_path.suffix.lower() not in exts:
                continue

            stem = image_path.stem
            step_no = None
            prefix = stem.split("_", 1)[0]
            if prefix.isdigit():
                step_no = int(prefix)

            skill_prompt = PreBattleHandler._load_target_skill_prompt(image_path)
            targets.append(
                {
                    "image_path": str(image_path),
                    "name": stem,
                    "step": step_no,
                    "skill_prompt": skill_prompt,
                }
            )
        return targets

    @staticmethod
    def _load_target_skill_prompt(image_path: Path) -> str:
        md_path = image_path.with_suffix(".md")
        if not md_path.exists():
            return ""
        try:
            text = md_path.read_text(encoding="utf-8").strip()
            if text:
                logger.info(f"[战斗前] 读取步骤Skill提示: {md_path.name}")
            return text
        except Exception as e:
            logger.warning(f"[战斗前] 读取步骤Skill提示失败: {md_path} | {e}")
            return ""

    def on_exit(self, context: StateMachineContext):
        self._unregister_hotkey()
        logger.debug("[战斗前] 阶段结束")


class CombatHandler(StateHandler):
    """战斗阶段 - fixed连招"""

    def on_enter(self, context: StateMachineContext):
        engine = context.combat_engine
        if engine is None:
            logger.error("[战斗] CombatEngine 未初始化")
            return

        # 设置连招
        combo = context.config.get_combo(context.combo_id)
        if combo:
            engine.set_combo(combo)
        else:
            logger.warning(f"[战斗] 找不到连招 '{context.combo_id}'，使用默认攻击")

        engine.start_combat()

    def on_tick(self, context: StateMachineContext) -> GameState:
        if context.should_stop:
            engine = context.combat_engine
            if engine:
                engine.stop_combat()
            return GameState.FINISHED

        engine = context.combat_engine
        if engine is None:
            return GameState.ERROR

        result = engine.tick()

        if result == "clear":
            logger.info("[战斗] 战斗结束，进入奖励领取")
            engine.stop_combat()
            return GameState.POST_BATTLE
        elif result == "timeout":
            logger.warning("[战斗] 战斗超时")
            context.last_error = "战斗超时"
            return GameState.ERROR

        return None  # 继续战斗

    def on_exit(self, context: StateMachineContext):
        engine = context.combat_engine
        if engine and engine.is_fighting:
            engine.stop_combat()


class PostBattleHandler(StateHandler):
    """战斗后处理 - 支持 template / vlm 双模式"""

    def __init__(self):
        self._initialized = False
        self._vlm_targets = []
        self._vlm_target_idx = 0
        self._no_target_retry_wait = 3.0
        self._forward_actions: dict = {}
        self._forward_done_steps: set = set()
        self._forward_key: str = "w"
        self._wait_for_loading_steps: set = set()
        self._loading_check_interval: float = 1.5
        self._loading_check_timeout: float = 30.0
        self._walk_to_target: dict = {}
        self._walk_to_target_timeout: float = 30.0
        self._walk_to_target_confidence: float = 0.75
        self._walk_done_steps: set = set()
        self._step_post_delay: dict = {}

    def on_enter(self, context: StateMachineContext):
        self._initialized = False
        mode = context.post_battle_mode
        logger.info(f"[战斗后] 模式: {mode}")

        if mode == "template":
            runner = context.post_battle_runner
            if runner:
                runner.reset()
                if runner.total_steps == 0:
                    logger.warning("[战斗后] template模式但无模板，将直接完成")
            else:
                logger.warning("[战斗后] ClickSequenceRunner 未初始化")
        elif mode == "vlm":
            nav = context.vlm_navigator
            if nav is None or not nav.is_available:
                logger.error("[战斗后] VLM不可用，当前仅支持vlm模式")
                context.last_error = "战斗后VLM不可用"
            post_conf = context.config.get_post_battle_config()
            skill_conf = post_conf.get("vlm_skill", {})
            self._no_target_retry_wait = float(skill_conf.get("no_target_retry_wait_sec", 2))
            self._forward_actions = skill_conf.get("forward_actions", {})
            self._forward_done_steps = set()
            self._forward_key = str(skill_conf.get("forward_key", "w"))
            raw_loading_steps = skill_conf.get("wait_for_loading_steps", [])
            self._wait_for_loading_steps = set(int(s) for s in raw_loading_steps)
            self._loading_check_interval = float(skill_conf.get("loading_check_interval_sec", 1.5))
            self._loading_check_timeout = float(skill_conf.get("loading_check_timeout_sec", 30))
            self._walk_to_target = skill_conf.get("walk_to_target", {})
            self._walk_to_target_timeout = float(skill_conf.get("walk_to_target_timeout_sec", 30))
            self._walk_to_target_confidence = float(skill_conf.get("walk_to_target_confidence", 0.75))
            self._walk_done_steps = set()
            self._step_post_delay = {int(k): float(v) for k, v in skill_conf.get("step_post_delay", {}).items()}
            self._vlm_targets = self._load_vlm_targets(
                context.config.get_post_battle_config().get("template_dir", "assets/post_battle")
            )
            self._vlm_target_idx = 0
            logger.info(f"[战斗后] VLM参考小图: {len(self._vlm_targets)} 张")

        self._initialized = True

    def on_tick(self, context: StateMachineContext) -> GameState:
        if context.should_stop:
            return GameState.FINISHED

        mode = context.post_battle_mode

        if mode == "template":
            return self._tick_template(context)
        elif mode == "vlm":
            return self._tick_vlm(context)
        else:
            logger.error(f"[战斗后] 未知模式: {mode}")
            return GameState.ERROR

    def _tick_template(self, context: StateMachineContext) -> GameState:
        """模板匹配模式"""
        runner = context.post_battle_runner
        if runner is None:
            logger.error("[战斗后] ClickSequenceRunner 未初始化")
            return GameState.ERROR

        if runner.total_steps == 0:
            return self._loop_or_finish(context)

        result = runner.tick()
        if result == "complete":
            logger.info("[战斗后] 奖励领取完成")
            return self._loop_or_finish(context)
        elif result == "error":
            context.last_error = "战斗后模板匹配失败"
            return GameState.ERROR

        return None

    def _tick_vlm(self, context: StateMachineContext) -> GameState:
        """VLM导航模式"""
        nav = context.vlm_navigator
        if nav is None or not nav.is_available:
            logger.error("[战斗后] VLMNavigator 未初始化")
            return GameState.ERROR

        prompt = context.config.get_vlm_post_battle_prompt()
        target_path, target_name, target_skill_prompt = self._current_target()
        if target_path:
            logger.info(f"[战斗后] 当前目标小图: name={target_name} | path={target_path}")
        else:
            logger.info("[战斗后] 当前无目标小图（已用完或目录为空）")

        # 执行当前步骤的forward动作（如果配置）
        step_key = self._vlm_target_idx  # 用当前目标索引作步骤标识
        if step_key in self._forward_actions and step_key not in self._forward_done_steps:
            hold_ms = self._forward_actions[step_key]
            if step_key in self._wait_for_loading_steps:
                deadline = time.time() + self._loading_check_timeout
                logger.info(f"[战斗后] 步骤{step_key}: 等待加载结束后再按W")
                while time.time() < deadline:
                    if context.should_stop:
                        return None
                    if not nav.check_loading():
                        break
                    logger.info(f"[战斗后] 步骤{step_key}: 仍在加载中，{self._loading_check_interval:.1f}s后再检测")
                    time.sleep(self._loading_check_interval)
            logger.info(f"[战斗后] 步骤{step_key}前进: 按{self._forward_key.upper()} {hold_ms}ms")
            context.controller.key_press(self._forward_key, hold_ms=hold_ms)
            self._forward_done_steps.add(step_key)

        # walk_to_target: 按W 1步 → 模板检测下一目标 → 未检测到则继续走
        _int_step_key = int(step_key) if not isinstance(step_key, int) else step_key
        _walk_ms = self._walk_to_target.get(_int_step_key)
        if _walk_ms is not None and _int_step_key not in self._walk_done_steps:
            # target_path 即为当前要走到才会显示出来的图（_vlm_targets[step_key] 的图）
            next_target_path = target_path  # 当前待匹配的参考图就是"走到才能见到"的目标
            if next_target_path and context.vision and context.vision.template:
                import cv2 as _cv2
                _template_key = f"__walk_{_int_step_key}"
                _img = _cv2.imread(str(next_target_path))
                if _img is not None:
                    context.vision.template.add_template(_template_key, _img)
                    deadline = time.time() + self._walk_to_target_timeout
                    logger.info(
                        f"[战斗后] 步骤{_int_step_key}: 开始walk_to_target循环，"
                        f"每次W {_walk_ms}ms，置信度{self._walk_to_target_confidence}"
                    )
                    # 先静止检测一次，避免角色已在目标旁边时多走
                    _pre_frame = context.vision.capture.grab()
                    if _pre_frame is not None and context.vision.template.match(
                        _pre_frame, _template_key, threshold=self._walk_to_target_confidence
                    ):
                        logger.info(f"[战斗后] 步骤{_int_step_key}: 静止检测已命中目标图，无需前进")
                    else:
                        _found = False
                        while time.time() < deadline:
                            if context.should_stop:
                                return None
                            context.controller.key_press(self._forward_key, hold_ms=_walk_ms)
                            time.sleep(0.5)  # 等待角色停步、画面稳定后再截图
                            frame = context.vision.capture.grab()
                            if frame is not None:
                                match_res = context.vision.template.match(
                                    frame, _template_key,
                                    threshold=self._walk_to_target_confidence
                                )
                                if match_res:
                                    logger.info(f"[战斗后] 步骤{_int_step_key}: 检测到目标图，停止前进")
                                    _found = True
                                    break
                                else:
                                    logger.info(f"[战斗后] 步骤{_int_step_key}: 未检测到目标，继续前进{_walk_ms}ms")
                        if not _found:
                            logger.warning(f"[战斗后] 步骤{_int_step_key}: walk_to_target超时，强制继续")
                else:
                    logger.warning(f"[战斗后] 步骤{_int_step_key}: 无法加载模板图 {next_target_path}，跳过循环")
            else:
                logger.warning(f"[战斗后] 步骤{_int_step_key}: 目标路径或vision未就绪，跳过walk_to_target")
            self._walk_done_steps.add(_int_step_key)

        enhanced_prompt = self._build_postbattle_step_prompt(
            prompt,
            target_name,
            target_skill_prompt=target_skill_prompt,
        )
        result = nav.tick(
            enhanced_prompt,
            reference_image_path=target_path,
            reference_name=target_name,
        )

        if result.get("error"):
            logger.warning(f"[战斗后] VLM错误: {result['error']}")
            return None

        if result.get("is_target_reached"):
            logger.info("[战斗后] VLM判定奖励已领取完毕")
            return self._loop_or_finish(context)

        if result.get("target_matched", False) and self._vlm_target_idx < len(self._vlm_targets):
            prev_idx = self._vlm_target_idx
            self._vlm_target_idx += 1
            logger.info(
                f"[战斗后] 参考小图推进: {self._vlm_target_idx}/{len(self._vlm_targets)}"
            )
            # 如果配置了该步骤完成后的等待时间，先等待再进行下一步
            delay = self._step_post_delay.get(prev_idx)
            if delay:
                logger.info(f"[战斗后] 步骤{prev_idx}完成，等待{delay:.1f}s让界面渲染")
                time.sleep(delay)
            if self._vlm_target_idx >= len(self._vlm_targets):
                logger.info("[战斗后] 所有参考小图已完成，直接结束")
                return self._loop_or_finish(context)
        elif self._vlm_target_idx < len(self._vlm_targets):
            logger.info(
                f"[战斗后] 当前大图未匹配到目标小图，{self._no_target_retry_wait:.1f}s后重试上传"
            )
            time.sleep(self._no_target_retry_wait)

        return None

    def _current_target(self):
        if self._vlm_target_idx >= len(self._vlm_targets):
            return None, "", ""
        target = self._vlm_targets[self._vlm_target_idx]
        return (
            target.get("image_path"),
            target.get("name", ""),
            target.get("skill_prompt", ""),
        )

    @staticmethod
    def _build_postbattle_step_prompt(
        base_prompt: str,
        target_name: str,
        target_skill_prompt: str = "",
    ) -> str:
        hints = []
        if target_name:
            hints.append(f"- 当前目标步骤: {target_name}")

        if target_skill_prompt:
            hints.extend([
                "",
                "【当前步骤Skill提示（来自同名.md）】",
                target_skill_prompt,
            ])

        if not hints:
            return base_prompt

        return base_prompt + "\n\n【步骤补充说明】\n" + "\n".join(hints)

    @staticmethod
    def _load_vlm_targets(directory: str):
        d = Path(directory)
        if not d.exists():
            return []
        exts = {".png", ".jpg", ".jpeg", ".bmp"}
        targets = []
        for image_path in sorted(d.iterdir()):
            if image_path.suffix.lower() not in exts:
                continue
            skill_prompt = PostBattleHandler._load_target_skill_prompt(image_path)
            targets.append(
                {
                    "image_path": str(image_path),
                    "name": image_path.stem,
                    "skill_prompt": skill_prompt,
                }
            )
        return targets

    @staticmethod
    def _load_target_skill_prompt(image_path: Path) -> str:
        md_path = image_path.with_suffix(".md")
        if not md_path.exists():
            return ""
        try:
            text = md_path.read_text(encoding="utf-8").strip()
            if text:
                logger.info(f"[战斗后] 读取步骤Skill提示: {md_path.name}")
            return text
        except Exception as e:
            logger.warning(f"[战斗后] 读取步骤Skill提示失败: {md_path} | {e}")
            return ""

    def _loop_or_finish(self, context: StateMachineContext) -> GameState:
        """判断是循环还是结束
        
        注意: start() 直接进入 PRE_BATTLE，跳过了 IDLE，
        所以 current_loop 始终为 0（未被增量）。
        第一轮完成时 current_loop=0, loop_count=1 表示应该结束。
        如需循环 N 轮，则每轮结束后 current_loop += 1 再判断。
        """
        context.current_loop += 1
        if context.current_loop >= context.loop_count:
            logger.info(f"[战斗后] 全部 {context.loop_count} 轮完成!")
            return GameState.FINISHED
        else:
            logger.info(
                f"[战斗后] 第 {context.current_loop}/{context.loop_count} 轮完成，继续下一轮"
            )
            return GameState.PRE_BATTLE  # 跳过 IDLE 直接进行下一轮

    def on_exit(self, context: StateMachineContext):
        logger.debug("[战斗后] 阶段结束")


class FinishedHandler(StateHandler):
    """完成状态"""

    def on_enter(self, context: StateMachineContext):
        context.is_running = False
        logger.info(
            f"任务完成 | 总耗时: {context.total_elapsed():.1f}s | "
            f"完成: {context.current_loop}/{context.loop_count} 轮"
        )

    def on_tick(self, context: StateMachineContext) -> GameState:
        return None  # 停留在FINISHED


class ErrorHandler(StateHandler):
    """错误状态 - 尝试恢复或放弃"""

    def on_enter(self, context: StateMachineContext):
        logger.error(
            f"进入错误状态 | 原因: {context.last_error} | "
            f"错误次数: {context.error_count}/{context.max_retries}"
        )

    def on_tick(self, context: StateMachineContext) -> GameState:
        if context.error_count >= context.max_retries:
            logger.error("错误次数达到上限，放弃任务")
            return GameState.FINISHED

        logger.info("尝试恢复，回到战斗前开始")
        return GameState.PRE_BATTLE
