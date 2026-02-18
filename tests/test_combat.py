"""战斗引擎测试"""

import pytest
from unittest.mock import MagicMock


class TestCombatEngine:
    def _make_engine(self):
        from src.config_manager import ConfigManager

        config = MagicMock(spec=ConfigManager)
        config.get_combat_flow_config.return_value = {
            "end_templates_dir": "assets/combat_end",
            "end_check_interval": 2.0,
            "end_confidence": 0.80,
            "max_duration": 300,
        }

        controller = MagicMock()
        vision = MagicMock()
        vision.template.add_template = MagicMock()
        vision.capture.grab.return_value = None

        from src.action.combat_engine import CombatEngine
        engine = CombatEngine(config, controller, vision)
        return engine, controller, vision

    def test_set_combo(self):
        engine, _, _ = self._make_engine()
        combo = {
            "name": "测试连招",
            "loop": True,
            "sequence": [
                {"key": "lmb", "wait_after": 200},
                {"key": "e", "wait_after": 1000},
            ],
        }
        engine.set_combo(combo)
        assert engine._combo_name == "测试连招"
        assert len(engine._combo_sequence) == 2

    def test_start_stop(self):
        engine, _, _ = self._make_engine()
        engine.start_combat()
        assert engine.is_fighting is True
        engine.stop_combat()
        assert engine.is_fighting is False

    def test_tick_without_combo(self):
        engine, controller, _ = self._make_engine()
        engine.start_combat()
        # With empty combo and no end templates, should still run
        result = engine.tick()
        assert result in ("fighting", "clear", "timeout")
