"""状态机测试"""

import pytest
from src.core.state_machine import GameState, StateMachine, StateHandler, StateMachineContext


class TestGameState:
    def test_all_states(self):
        states = [s.value for s in GameState]
        assert "idle" in states
        assert "pre_battle" in states
        assert "combat" in states
        assert "post_battle" in states
        assert "finished" in states
        assert "error" in states
        assert "paused" in states


class TestStateMachineContext:
    def test_defaults(self):
        ctx = StateMachineContext()
        assert ctx.combo_id == "default"
        assert ctx.loop_count == 1
        assert ctx.pre_battle_mode == "template"
        assert ctx.post_battle_mode == "template"
        assert ctx.is_running is False

    def test_time_tracking(self):
        ctx = StateMachineContext()
        import time
        ctx.task_start_time = time.time()
        ctx.state_enter_time = time.time()
        time.sleep(0.01)
        assert ctx.total_elapsed() > 0
        assert ctx.time_in_state() > 0


class TestStateMachine:
    def test_initial_state(self):
        sm = StateMachine()
        assert sm.state == GameState.IDLE

    def test_start(self):
        sm = StateMachine()
        # Register a minimal handler so transition works
        class MinHandler(StateHandler):
            def on_tick(self, ctx):
                return None
        sm.register_handler(GameState.PRE_BATTLE, MinHandler())
        sm.start(combo_id="test", loop_count=3, pre_battle_mode="vlm")
        assert sm.state == GameState.PRE_BATTLE
        assert sm.context.combo_id == "test"
        assert sm.context.loop_count == 3
        assert sm.context.pre_battle_mode == "vlm"

    def test_valid_transition(self):
        sm = StateMachine()
        class MinHandler(StateHandler):
            def on_tick(self, ctx):
                return None
        sm.register_handler(GameState.PRE_BATTLE, MinHandler())
        sm.register_handler(GameState.COMBAT, MinHandler())
        sm.start()
        sm.transition(GameState.COMBAT, "测试")
        assert sm.state == GameState.COMBAT

    def test_invalid_transition(self):
        sm = StateMachine()
        sm.transition(GameState.POST_BATTLE)  # IDLE -> POST_BATTLE invalid
        assert sm.state == GameState.IDLE

    def test_stop(self):
        sm = StateMachine()
        class MinHandler(StateHandler):
            def on_tick(self, ctx):
                return None
        sm.register_handler(GameState.PRE_BATTLE, MinHandler())
        sm.start()
        sm.stop("test stop")
        assert sm.state == GameState.FINISHED
        assert sm.context.is_running is False

    def test_get_status(self):
        sm = StateMachine()
        status = sm.get_status()
        assert "state" in status
        assert "pre_battle_mode" in status
        assert "post_battle_mode" in status
        assert "combo_id" in status
