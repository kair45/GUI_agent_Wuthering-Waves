"""
配置管理器 - 加载和管理所有YAML配置文件
"""

import os
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from loguru import logger


class ConfigManager:
    """统一配置管理器"""

    _instance: Optional["ConfigManager"] = None

    def __init__(self, config_dir: Optional[str] = None):
        if config_dir is None:
            config_dir = str(Path(__file__).parent.parent / "config")
        self.config_dir = Path(config_dir)
        self._settings: Dict[str, Any] = {}
        self._flow: Dict[str, Any] = {}
        self._combos: Dict[str, Any] = {}
        self._vlm_prompts: Dict[str, Any] = {}
        self._load_all()

    @classmethod
    def get_instance(cls, config_dir: Optional[str] = None) -> "ConfigManager":
        if cls._instance is None:
            cls._instance = cls(config_dir)
        return cls._instance

    @classmethod
    def reset(cls):
        cls._instance = None

    def _load_yaml(self, filename: str) -> Dict[str, Any]:
        filepath = self.config_dir / filename
        if not filepath.exists():
            logger.warning(f"配置文件不存在: {filepath}")
            return {}
        with open(filepath, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        logger.info(f"已加载配置: {filepath}")
        return data or {}

    def _load_all(self):
        self._settings = self._load_yaml("settings.yaml")
        self._flow = self._load_yaml("flow.yaml")
        self._combos = self._load_yaml("combos.yaml")
        self._vlm_prompts = self._load_yaml("vlm_prompts.yaml")

    def reload(self):
        self._load_all()
        logger.info("所有配置已重新加载")

    # -------- 通用访问 --------
    @property
    def settings(self) -> Dict[str, Any]:
        return self._settings

    @property
    def flow(self) -> Dict[str, Any]:
        return self._flow

    @property
    def combos(self) -> Dict[str, Any]:
        return self._combos

    @property
    def vlm_prompts(self) -> Dict[str, Any]:
        return self._vlm_prompts

    def get(self, *keys: str, default: Any = None) -> Any:
        """点分路径获取 settings 嵌套值"""
        obj: Any = self._settings
        for key in keys:
            if isinstance(obj, dict):
                obj = obj.get(key)
            else:
                return default
            if obj is None:
                return default
        return obj

    # -------- 导航模式 --------
    def get_pre_battle_mode(self) -> str:
        return self.get("navigation", "pre_battle_mode", default="template")

    def get_post_battle_mode(self) -> str:
        return self.get("navigation", "post_battle_mode", default="template")

    # -------- 连招 --------
    def get_combo(self, combo_id: str) -> Optional[Dict[str, Any]]:
        return self._combos.get("combos", {}).get(combo_id)

    def get_all_combos(self) -> Dict[str, Any]:
        return self._combos.get("combos", {})

    def get_default_combo_id(self) -> str:
        return self.get("combat", "combo_id", default="default")

    def get_key_mapping(self) -> Dict[str, Any]:
        return self._combos.get("key_mapping", {})

    # -------- 流程 --------
    def get_pre_battle_config(self) -> Dict[str, Any]:
        return self._flow.get("pre_battle", {})

    def get_combat_flow_config(self) -> Dict[str, Any]:
        return self._flow.get("combat", {})

    def get_post_battle_config(self) -> Dict[str, Any]:
        return self._flow.get("post_battle", {})

    # -------- VLM --------
    def get_vlm_config(self) -> Dict[str, Any]:
        return self._settings.get("vlm", {})

    def get_vlm_api_key(self) -> str:
        env_key = os.environ.get("VLM_API_KEY", "")
        if env_key:
            return env_key
        return self.get("vlm", "api_key", default="")

    def get_vlm_system_prompt(self) -> str:
        return self._vlm_prompts.get("system_prompt", "")

    def get_vlm_pre_battle_prompt(self) -> str:
        return self._vlm_prompts.get("pre_battle_prompt", "")

    def get_vlm_post_battle_prompt(self) -> str:
        return self._vlm_prompts.get("post_battle_prompt", "")

    def get_vlm_scene_judge_prompt(self) -> str:
        return self._vlm_prompts.get("scene_judge_prompt", "")
