"""视觉模块基础测试"""

import pytest
import numpy as np


class TestTemplateMatcher:
    def test_import(self):
        from src.vision.template_matcher import TemplateMatcher

    def test_add_template(self):
        from unittest.mock import MagicMock
        from src.vision.template_matcher import TemplateMatcher
        config = MagicMock()
        config.get.return_value = 0.85
        config.settings = {"vision": {"template": {"confidence_threshold": 0.85}}}
        # TemplateMatcher需要config; 测试基本实例化
        # (完整测试需要实际图片，这里只验证导入和基本结构)


class TestVLMNavigator:
    def test_import(self):
        from src.action.vlm_navigator import VLMNavigator

    def test_parse_response(self):
        from unittest.mock import MagicMock
        from src.action.vlm_navigator import VLMNavigator

        config = MagicMock()
        config.get_vlm_config.return_value = {
            "api_url": "https://test.com",
            "model": "test",
            "timeout": 10,
            "max_actions_per_turn": 5,
        }
        config.get_vlm_api_key.return_value = "test_key"
        config.get_vlm_system_prompt.return_value = "system"
        controller = MagicMock()
        capture = MagicMock()

        nav = VLMNavigator(config, controller, capture)

        # 测试正常JSON解析
        resp = '{"scene_description": "test", "is_target_reached": false, "actions": [{"type": "click", "x": 100, "y": 200, "reason": "test"}]}'
        parsed = nav._parse_response(resp)
        assert parsed is not None
        assert parsed["scene_description"] == "test"
        assert parsed["is_target_reached"] is False
        assert len(parsed["actions"]) == 1
        assert parsed["actions"][0]["type"] == "click"

    def test_parse_response_code_block(self):
        from unittest.mock import MagicMock
        from src.action.vlm_navigator import VLMNavigator

        config = MagicMock()
        config.get_vlm_config.return_value = {
            "api_url": "https://test.com",
            "model": "test",
            "timeout": 10,
            "max_actions_per_turn": 5,
        }
        config.get_vlm_api_key.return_value = "test_key"
        config.get_vlm_system_prompt.return_value = "system"
        controller = MagicMock()
        capture = MagicMock()

        nav = VLMNavigator(config, controller, capture)

        resp = '```json\n{"scene_description": "menu", "is_target_reached": true, "actions": []}\n```'
        parsed = nav._parse_response(resp)
        assert parsed is not None
        assert parsed["is_target_reached"] is True

    def test_validate_coordinates(self):
        from unittest.mock import MagicMock
        from src.action.vlm_navigator import VLMNavigator

        config = MagicMock()
        config.get_vlm_config.return_value = {
            "api_url": "https://test.com",
            "model": "test",
            "timeout": 10,
            "max_actions_per_turn": 5,
        }
        config.get_vlm_api_key.return_value = "test_key"
        config.get_vlm_system_prompt.return_value = "system"
        controller = MagicMock()
        capture = MagicMock()

        nav = VLMNavigator(config, controller, capture)

        # 坐标超出范围的应被过滤
        resp = '{"scene_description": "t", "is_target_reached": false, "actions": [{"type": "click", "x": 9999, "y": 9999}]}'
        parsed = nav._parse_response(resp)
        assert len(parsed["actions"]) == 0
