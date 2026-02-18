"""
VLM 导航客户端
用于战斗前（进入副本）和战斗后（领取奖励）的UI导航。
截图 → VLM → JSON操作指令 → 执行。

支持两种模式：
1. 坐标模式：VLM直接返回点击坐标 (x, y)
2. SoM模式：在截图上标注候选位置，VLM返回标签ID
"""

import base64
import ctypes
import json
import re
import time
from typing import Any, Dict, List, Optional

import cv2
import numpy as np
from loguru import logger

from src.config_manager import ConfigManager
from src.vision.som_annotator import SoMAnnotator


class VLMNavigator:
    """VLM 驱动的UI导航器。

    工作流程（每次tick）：
    1. 截取游戏画面
    2. 连同 phase_prompt 发送给 VLM
    3. VLM 返回 JSON:
       {
         "scene_description": "...",
         "is_target_reached": false,
         "actions": [{"type": "click", "x": 960, "y": 540, "reason": "..."}]
       }
    4. 执行 actions 列表中的操作
    5. 如果 is_target_reached=true，表示本阶段完成

    用于：
    - 战斗前：导航进入副本，VLM判断"是否已进入战斗画面"
    - 战斗后：领取奖励，VLM判断"是否已回到主界面"
    """

    def __init__(self, config: ConfigManager, controller, capture):
        """
        Args:
            config: 配置管理器
            controller: GameController 实例
            capture: ScreenCapture 实例
        """
        self._config = config
        self._controller = controller
        self._capture = capture

        vlm_conf = config.get_vlm_config()
        self._api_url = self._normalize_api_url(vlm_conf.get("api_url", ""))
        self._api_key = config.get_vlm_api_key()
        self._model = vlm_conf.get("model", "gpt-4o")
        self._timeout = vlm_conf.get("timeout", 15)
        self._max_actions = vlm_conf.get("max_actions_per_turn", 5)
        self._last_frame_size = (1920, 1080)  # (w, h)

        self._system_prompt = config.get_vlm_system_prompt()
        
        # SoM 配置
        self._use_som = vlm_conf.get("use_som", True)
        self._som_annotator = None
        if self._use_som:
            som_conf = vlm_conf.get("som", {})
            self._som_annotator = SoMAnnotator(
                template_threshold=som_conf.get("threshold", 0.70),
                multi_scale=som_conf.get("multi_scale", True),
                mark_style=som_conf.get("mark_style", "box"),
                font_scale=som_conf.get("font_scale", 1.2),
                mark_color=tuple(som_conf.get("mark_color", [0, 0, 255])),
            )
        
        # 检查窗口捕获状态
        region = getattr(capture, "_region", None)
        if region:
            left, top, right, bottom = region
            width = right - left
            height = bottom - top
            logger.info(
                f"VLM导航器初始化 | 模型={self._model} | "
                f"超时={self._timeout}s | API={'已配置' if self._api_key else '未配置'} | "
                f"SoM={'启用' if self._use_som else '禁用'}"
            )
            logger.info(
                f"窗口捕获: 区域=({left},{top},{right},{bottom}) | 尺寸={width}x{height}"
            )
        else:
            screen_w = ctypes.windll.user32.GetSystemMetrics(0)
            screen_h = ctypes.windll.user32.GetSystemMetrics(1)
            logger.info(
                f"VLM导航器初始化 | 模型={self._model} | "
                f"超时={self._timeout}s | API={'已配置' if self._api_key else '未配置'} | "
                f"SoM={'启用' if self._use_som else '禁用'}"
            )
            logger.warning(
                f"窗口捕获: 未找到游戏窗口，使用全屏 | 屏幕={screen_w}x{screen_h}"
            )
            logger.warning(
                "建议运行 'python find_window.py' 查找正确的窗口标题"
            )

    @staticmethod
    def _normalize_api_url(url: str) -> str:
        raw = (url or "").strip().rstrip("/")
        if not raw:
            return ""
        if raw.endswith("/chat/completions"):
            return raw
        if raw.endswith("/v1"):
            return f"{raw}/chat/completions"
        return raw

    @property
    def is_available(self) -> bool:
        return bool(self._api_key and self._api_url)

    # ============ 核心接口 ============

    def check_loading(self) -> bool:
        """截一帧，让 VLM 判断当前是否处于加载画面。

        Returns:
            True  -> 当前仍在加载中，稍后再试
            False -> 加载已结束，可以执行W前进
        """
        frame = self._capture.grab()
        if frame is None:
            logger.warning("[加载检测] 截图失败，按加载中处理")
            return True

        loading_prompt = self._config.get("vlm_prompts", "loading_check_prompt", default="")
        if not loading_prompt:
            loading_prompt = (
                '判断当前画面是否处于加载状态，只返回JSON：{"is_loading": true/false, "reason": "..."}'
            )

        response = self._call_vlm(frame, loading_prompt)
        if response is None:
            logger.warning("[加载检测] VLM调用失败，按加载中处理")
            return True

        try:
            cleaned = self._sanitize_response_text(response)
            # 尝试从代码块或文本中提取JSON
            match = re.search(r'\{[^{}]*"is_loading"[^{}]*\}', cleaned, re.DOTALL)
            raw = match.group() if match else cleaned.strip()
            data = json.loads(raw)
            is_loading = bool(data.get("is_loading", True))
            reason = data.get("reason", "")
            logger.info(f"[加载检测] is_loading={is_loading} | {reason}")
            return is_loading
        except Exception as e:
            logger.warning(f"[加载检测] 解析失败({e})，按加载中处理 | 原始: {response[:200]}")
            return True

    def check_combat_end(self) -> bool:
        """截一帧，让 VLM 判断战斗是否已结束（看到结算/宝箱/奖励界面）。

        Returns:
            True  -> 战斗已结束
            False -> 战斗仍在进行
        """
        frame = self._capture.grab()
        if frame is None:
            return False

        prompt = self._config.get("vlm_prompts", "combat_end_check_prompt", default="")
        if not prompt:
            prompt = (
                '判断当前游戏画面战斗是否已结束，只返回JSON：{"is_combat_ended": true/false, "reason": "..."}'
            )

        response = self._call_vlm(frame, prompt)
        if response is None:
            return False

        try:
            cleaned = self._sanitize_response_text(response)
            match = re.search(r'\{[^{}]*"is_combat_ended"[^{}]*\}', cleaned, re.DOTALL)
            raw = match.group() if match else cleaned.strip()
            data = json.loads(raw)
            ended = bool(data.get("is_combat_ended", False))
            reason = data.get("reason", "")
            logger.info(f"[战斗结束检测] is_combat_ended={ended} | {reason}")
            return ended
        except Exception as e:
            logger.warning(f"[战斗结束检测] 解析失败({e}) | 原始: {response[:200]}")
            return False

    def tick(
        self,
        phase_prompt: str,
        reference_image_path: Optional[str] = None,
        reference_name: str = "",
        click_with_alt: bool = True,
    ) -> dict:
        """执行一轮 VLM 导航。

        Args:
            phase_prompt: 当前阶段的prompt（战前/战后）

        Returns:
            {
                "is_target_reached": bool,
                "target_matched": bool,
                "scene_description": str,
                "actions_executed": int,
                "clicks_executed": int,
                "error": str | None,
            }
        """
        # 1. 截图
        frame = self._capture.grab()
        if frame is None:
            logger.warning("[VLM导航] 截图失败")
            time.sleep(1)
            return {
                "is_target_reached": False,
                "target_matched": False,
                "scene_description": "",
                "actions_executed": 0,
                "clicks_executed": 0,
                "error": "截图失败",
            }
        
        self._last_frame_size = (frame.shape[1], frame.shape[0])

        # 2. 调用 VLM（如果启用SoM，先标注图像）
        use_annotated_image = False
        annotated_frame = frame
        som_candidates = []
        
        if self._use_som and self._som_annotator and reference_image_path:
            logger.info("[VLM导航] 使用 SoM 模式标注候选位置")
            annotated_frame, som_candidates = self._som_annotator.annotate_with_template(
                frame, reference_image_path, max_candidates=10
            )
            if som_candidates:
                use_annotated_image = True
                logger.info(f"[VLM导航] SoM标注完成，找到 {len(som_candidates)} 个候选位置")
            else:
                logger.warning("[VLM导航] SoM未找到候选位置，回退到原图")
        
        response = self._call_vlm(
            annotated_frame if use_annotated_image else frame,
            phase_prompt,
            reference_image_path=reference_image_path if not use_annotated_image else None,
            reference_name=reference_name,
            som_mode=use_annotated_image,
            som_candidates=som_candidates,
        )
        if response is None:
            return {
                "is_target_reached": False,
                "target_matched": False,
                "scene_description": "",
                "actions_executed": 0,
                "clicks_executed": 0,
                "error": "VLM调用失败",
            }

        # 3. 解析
        parsed = self._parse_response(response, som_mode=use_annotated_image)
        if parsed is None:
            return {
                "is_target_reached": False,
                "target_matched": False,
                "scene_description": "",
                "actions_executed": 0,
                "clicks_executed": 0,
                "error": "解析失败",
            }

        scene_desc = parsed.get("scene_description", "")
        is_target = parsed.get("is_target_reached", False)
        target_matched = parsed.get("target_matched", False)
        actions = parsed.get("actions", [])
        
        # 如果是SoM模式，将标签ID转换为坐标
        if use_annotated_image and som_candidates:
            actions = self._resolve_som_actions(actions, som_candidates)

        if reference_image_path:
            fallback = self._fallback_match_target(frame, reference_image_path)
            if fallback is not None:
                fx, fy, score = fallback
                click_index = next(
                    (idx for idx, action in enumerate(actions) if action.get("type") == "click"),
                    None,
                )

                if click_index is not None:
                    actions[click_index]["reason"] = (
                        f"{actions[click_index].get('reason', '').strip()} | 模板命中验证通过(score={score:.3f})"
                    ).strip(" |")
                    logger.info(
                        f"[VLM导航] 模板命中验证通过，保留VLM原始点击坐标 | 模板中心=({fx}, {fy}) | score={score:.3f}"
                    )
                elif not target_matched:
                    actions = [{
                        "type": "click",
                        "x": fx,
                        "y": fy,
                        "reason": f"模板匹配回退点击(score={score:.3f})",
                    }]
                    logger.info(
                        f"[VLM导航] VLM未提供click，启用模板匹配回退 | 坐标=({fx}, {fy}) | score={score:.3f}"
                    )

                target_matched = True  # 模板命中，无论VLM怎么说都算命中
            else:
                if target_matched:
                    # VLM说命中但模板没找到：信任VLM，保留target_matched，但点击坐标用VLM给的
                    logger.info("[VLM导航] VLM声称命中小图，本地模板未命中，信任VLM判断，保留target_matched")
                # target_matched 维持VLM原始值，不强制置False

        logger.info(
            f"[VLM导航] 场景: {scene_desc} | "
            f"目标达成: {is_target} | 操作数: {len(actions)}"
        )

        if actions:
            click_preview = [a for a in actions if a.get("type") == "click"]
            if click_preview:
                first_click = click_preview[0]
                logger.info(
                    f"[VLM导航] 本轮首个点击: 图内({first_click.get('x')}, {first_click.get('y')})"
                )

        # 4. 目标已达成时，仍然执行本轮动作（如最后一步需要点击退出按钮），再返回
        # （不跳过，确保 is_target_reached=true 的那一步的 click 被实际执行）

        # 5. 执行操作
        if reference_image_path and not target_matched:
            actions = [a for a in actions if a.get("type") != "click"]
            logger.info("[VLM导航] 未确认命中当前小图，跳过本轮click动作")

        # 执行动作前尽量聚焦游戏窗口，避免后台窗口不接收输入
        try:
            window_title = getattr(self._capture, "_window_title", "鸣潮")
            focus_ok = self._controller.focus_game_window(window_title)
            if not focus_ok:
                logger.warning("[VLM执行] 窗口未能置于前台，输入可能不稳定")
            # 额外等待，确保窗口完全激活
            time.sleep(0.2)
        except Exception as e:
            logger.debug(f"[VLM执行] 聚焦窗口失败（忽略）: {e}")

        executed, clicks = self._execute_actions(actions, click_with_alt=click_with_alt)

        return {
            "is_target_reached": is_target,
            "target_matched": target_matched,
            "scene_description": scene_desc,
            "actions_executed": executed,
            "clicks_executed": clicks,
            "error": None,
        }

    # ============ VLM API 调用 ============

    def _call_vlm(
        self,
        frame: np.ndarray,
        phase_prompt: str,
        reference_image_path: Optional[str] = None,
        reference_name: str = "",
        som_mode: bool = False,
        som_candidates: List[Dict] = None,
    ) -> Optional[str]:
        """调用 VLM API"""
        import requests

        image_b64 = self._encode_image(frame)
        ref_b64 = None
        if reference_image_path:
            try:
                ref_bgr = cv2.imread(reference_image_path, cv2.IMREAD_COLOR)
                if ref_bgr is not None:
                    ref_h, ref_w = ref_bgr.shape[:2]
                    logger.info(
                        f"[VLM输入] 小图已读取: {reference_image_path} | 尺寸={ref_w}x{ref_h}"
                    )
                    ref_b64 = self._encode_image(ref_bgr)
                else:
                    logger.warning(f"[VLM] 无法读取参考小图: {reference_image_path}")
            except Exception as e:
                logger.warning(f"[VLM] 读取参考小图失败: {e}")

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }

        frame_h, frame_w = frame.shape[:2]
        if frame_h < 256 or frame_w < 256:
            logger.error(f"[VLM] 截图尺寸过小 ({frame_w}x{frame_h})，跳过API调用")
            return None

        # 组装完整 prompt
        if som_mode and som_candidates:
            # SoM模式：提示VLM根据标注和描述判断点击区域
            candidate_info = "\n".join([
                f"  [{c['id']}] 位置=({c['x']}, {c['y']}), 置信度={c['score']:.2f}"
                for c in som_candidates
            ])
            full_user_prompt = (
                phase_prompt.strip()
                + f"\n\n【SoM模式】图像已标注 {len(som_candidates)} 个候选位置：\n{candidate_info}\n"
                + "请分析当前画面，从标注的候选位置中选择正确的目标。\n\n"
                + "【点击区域判断】根据步骤描述（如md文件内容），判断应该点击标注区域的哪个部分：\n"
                + '- 如果描述提到"右侧"、"右边的按钮"（如"前往按钮在右侧"），设置 click_region=\'right\'\n'
                + '- 如果描述提到"左侧"、"左边"，设置 click_region=\'left\'\n'
                + '- 如果描述提到"上方"、"顶部"，设置 click_region=\'top\'\n'
                + '- 如果描述提到"下方"、"底部"，设置 click_region=\'bottom\'\n'
                + '- 如果没有特别说明或需要点击整个区域，设置 click_region=\'center\'\n\n'
                + "返回JSON格式必须包含：target_id（选中的标签ID）和 click_region（点击区域）。\n"
                + "如果所有候选位置都不正确，设置 target_id 为 0。"
            )
        else:
            # 坐标模式：提示VLM返回坐标
            full_user_prompt = (
                phase_prompt.strip()
                + f"\n\n【坐标系要求】本次返回坐标必须基于第一张大图像素坐标系（宽={frame_w}, 高={frame_h}）。"
            )

        user_content = [
            {"type": "text", "text": full_user_prompt},
            {
                "type": "image_url",
                "image_url": {
                    "url": f"data:image/jpeg;base64,{image_b64}",
                    "detail": "high",
                },
            },
        ]

        # SoM模式：不发送小图，依靠md描述判断click_region
        # 坐标模式：发送小图让VLM定位
        if ref_b64 and not som_mode:
            # 仅坐标模式才附带参考小图
            ref_text = (
                "第二张图是必须要在大图中找到并点击的目标小图（UI图标或按钮），通常位于屏幕右上角或边缘。"
                "【重要要求】\n"
                "1. 必须在大图中找到与小图最相似的图标位置（忽略背景差异，只看形状）。\n"
                "2. 必须返回包含 'click' 类型的 actions 列表，点击该图标的中心坐标。\n"
                "3. 必须将 outer JSON 中的 target_matched 字段设为 true。\n"
                "4. 如果找不到完全一样的，就找最相似的。\n"
            )
            
            if reference_name:
                ref_text += f" 目标名称: {reference_name}。"
            
            ref_text += " 请直接给出点击坐标，不要犹豫。"

            user_content.extend([
                {"type": "text", "text": ref_text},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{ref_b64}",
                        "detail": "high",
                    },
                },
            ])
            logger.info(f"[VLM输入] 已附带目标小图上传: {reference_image_path}")
        else:
            if som_mode:
                logger.info("[VLM输入] SoM模式，依靠标注+md描述判断点击区域")
            elif reference_image_path:
                logger.warning(f"[VLM输入] 本轮未附带小图（读取失败）: {reference_image_path}")
            else:
                logger.info("[VLM输入] 本轮无目标小图")

        messages = [
            {"role": "system", "content": self._system_prompt},
            {"role": "user", "content": user_content},
        ]

        payload = {
            "model": self._model,
            "messages": messages,
            "max_tokens": 500,
            "temperature": 0.1,
        }

        try:
            resp = requests.post(
                self._api_url,
                headers=headers,
                json=payload,
                timeout=self._timeout,
            )
            resp.raise_for_status()

            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            logger.debug(f"[VLM] 原始响应: {content[:500]}")
            return content

        except Exception as e:
            logger.error(f"[VLM] API调用失败: {e}")
            return None

    # ============ 解析 ============

    def _parse_response(self, response: str, som_mode: bool = False) -> Optional[Dict[str, Any]]:
        """解析 VLM 返回的 JSON"""
        cleaned = self._sanitize_response_text(response)
        
        # 如果清理后内容发生变化，记录日志
        if cleaned != response:
            logger.debug(f"[VLM] JSON已自动修复")
            logger.debug(f"[VLM] 修复前: {response[:200]}")
            logger.debug(f"[VLM] 修复后: {cleaned[:200]}")

        # 直接解析
        try:
            data = json.loads(cleaned.strip())
            if isinstance(data, dict):
                return self._validate_parsed(data, som_mode=som_mode)
        except json.JSONDecodeError as e:
            logger.debug(f"[VLM] 直接解析失败: {e}")

        # 从 code block 中提取
        code_match = re.search(r'```(?:json)?\s*(\{[\s\S]*?\})\s*```', cleaned)
        if code_match:
            try:
                data = json.loads(self._sanitize_response_text(code_match.group(1)))
                if isinstance(data, dict):
                    logger.debug("[VLM] 从代码块中解析成功")
                    return self._validate_parsed(data, som_mode=som_mode)
            except json.JSONDecodeError as e:
                logger.debug(f"[VLM] 代码块解析失败: {e}")

        # 从文本中提取 JSON 对象
        json_match = re.search(r'\{[\s\S]*"actions"[\s\S]*\}', cleaned)
        if json_match:
            try:
                data = json.loads(self._sanitize_response_text(json_match.group()))
                if isinstance(data, dict):
                    logger.debug("[VLM] 从文本提取JSON成功")
                    return self._validate_parsed(data, som_mode=som_mode)
            except json.JSONDecodeError as e:
                logger.debug(f"[VLM] JSON提取解析失败: {e}")

        logger.warning(f"[VLM] 无法解析响应: {response[:300]}")
        return None

    def _validate_parsed(self, data: dict, som_mode: bool = False) -> dict:
        """验证和规范化解析后的数据"""
        result = {
            "scene_description": str(data.get("scene_description", "")),
            "is_target_reached": bool(data.get("is_target_reached", False)),
            "target_matched": bool(data.get("target_matched", False)),
            "actions": [],
            "click_region": None,  # 新增：点击区域指示
        }
        
        # SoM模式：提取 target_id 和 click_region
        if som_mode:
            target_id = data.get("target_id")
            if target_id is not None and isinstance(target_id, (int, float)):
                target_id = int(target_id)
                if target_id > 0:
                    # 提取点击区域指示
                    click_region = data.get("click_region", "center")
                    if isinstance(click_region, str):
                        click_region = click_region.lower().strip()
                        valid_regions = {"center", "left", "right", "top", "bottom"}
                        if click_region not in valid_regions:
                            logger.warning(f"[VLM解析] 无效的click_region: {click_region}，使用默认center")
                            click_region = "center"
                        result["click_region"] = click_region
                        logger.info(f"[VLM解析] SoM模式: 选中标签ID={target_id}, 点击区域={click_region}")
                    
                    # 将 target_id 转换为特殊的 click_som 动作，稍后由 _resolve_som_actions 处理
                    result["actions"].append({
                        "type": "click_som",
                        "target_id": target_id,
                        "click_region": result["click_region"],
                        "reason": data.get("reason", f"选择标签[{target_id}]，点击{click_region}区域"),
                    })
                    result["target_matched"] = True
                else:
                    logger.info("[VLM解析] SoM模式: 未选择任何标签 (target_id=0)")
            else:
                logger.warning(f"[VLM解析] SoM模式但未找到有效的target_id字段: {target_id}")
            
            # SoM模式下不处理其他actions（已经通过target_id表达意图）
            return result
        
        # 坐标模式：解析actions列表
        frame_w, frame_h = self._last_frame_size

        raw_actions = data.get("actions", [])
        if not isinstance(raw_actions, list):
            return result

        for action in raw_actions[:self._max_actions]:
            if not isinstance(action, dict):
                continue

            action_type = str(action.get("type", "")).lower()

            if action_type == "click":
                x = action.get("x", 0)
                y = action.get("y", 0)
                # 坐标合法性检查
                if isinstance(x, (int, float)) and isinstance(y, (int, float)):
                    if 0 <= x <= frame_w and 0 <= y <= frame_h:
                        result["actions"].append({
                            "type": "click",
                            "x": int(x),
                            "y": int(y),
                            "reason": str(action.get("reason", "")),
                        })

            elif action_type == "wait":
                seconds = action.get("seconds", 1)
                if isinstance(seconds, (int, float)) and 0 < seconds <= 30:
                    result["actions"].append({
                        "type": "wait",
                        "seconds": float(seconds),
                    })

            elif action_type == "key":
                key = str(action.get("key", "")).lower().strip()
                valid_keys = {
                    "lmb", "rmb", "e", "r", "q", "tab", "space", "shift",
                    "w", "a", "s", "d", "f", "m", "esc", "enter",
                    "1", "2", "3", "4",
                }
                if key in valid_keys:
                    result["actions"].append({
                        "type": "key",
                        "key": key,
                        "reason": str(action.get("reason", "")),
                    })

            elif action_type == "right_drag":
                # 右键拖拽旋转视角，使用相对像素偏移
                dx = action.get("dx", 0)
                dy = action.get("dy", 0)
                duration_ms = action.get("duration_ms", 400)
                if isinstance(dx, (int, float)) and isinstance(dy, (int, float)):
                    # 限制单次转动量，防止VLM返回过大使角色打转
                    dx = max(-1500, min(1500, int(dx)))
                    dy = max(-800, min(800, int(dy)))
                    result["actions"].append({
                        "type": "right_drag",
                        "dx": dx,
                        "dy": dy,
                        "duration_ms": int(duration_ms),
                        "reason": str(action.get("reason", "")),
                    })

        return result

    # ============ 执行操作 ============
    
    def _resolve_som_actions(
        self,
        actions: List[Dict[str, Any]],
        som_candidates: List[Dict],
    ) -> List[Dict[str, Any]]:
        """将SoM的target_id转换为实际坐标，并应用click_region偏移
        
        Args:
            actions: 包含 click_som 类型的动作列表
            som_candidates: SoM标注的候选位置列表
            
        Returns:
            转换后的动作列表（click_som -> click）
        """
        resolved = []
        
        for action in actions:
            if action.get("type") == "click_som":
                target_id = action.get("target_id")
                click_region = action.get("click_region", "center")
                
                # 查找对应的候选位置
                candidate = None
                for c in som_candidates:
                    if c["id"] == target_id:
                        candidate = c
                        break
                
                if candidate:
                    # 获取候选位置的bbox
                    bbox = candidate.get("bbox")  # (x, y, w, h)
                    if bbox:
                        x, y, w, h = bbox
                        
                        # 根据 click_region 计算偏移
                        offset_map = {
                            "center": (0.5, 0.5),
                            "left": (0.2, 0.5),
                            "right": (0.8, 0.5),
                            "top": (0.5, 0.2),
                            "bottom": (0.5, 0.8),
                        }
                        dx_ratio, dy_ratio = offset_map.get(click_region, (0.5, 0.5))
                        
                        final_x = int(x + w * dx_ratio)
                        final_y = int(y + h * dy_ratio)
                        
                        resolved.append({
                            "type": "click",
                            "x": final_x,
                            "y": final_y,
                            "reason": f"{action.get('reason', '')} | 标签[{target_id}]/{click_region}区域",
                        })
                        logger.info(
                            f"[SoM解析] 标签[{target_id}] + {click_region}区域 "
                            f"-> 坐标({final_x}, {final_y})"
                        )
                    else:
                        # 降级到候选位置的中心点
                        coords = (candidate["x"], candidate["y"])
                        resolved.append({
                            "type": "click",
                            "x": coords[0],
                            "y": coords[1],
                            "reason": f"{action.get('reason', '')} | SoM标签[{target_id}]",
                        })
                        logger.info(f"[SoM解析] 标签[{target_id}] -> 坐标{coords}（使用中心点）")
                else:
                    logger.warning(f"[SoM解析] 无效的标签ID: {target_id}")
            else:
                # 保留其他类型的动作
                resolved.append(action)
        
        return resolved

    def _execute_actions(
        self,
        actions: List[Dict[str, Any]],
        click_with_alt: bool = False,
    ) -> tuple[int, int]:
        """执行VLM返回的操作列表。

        Returns:
            (实际执行操作数量, 其中click数量)
        """
        count = 0
        click_count = 0
        alt_held = False

        def _hold_alt():
            nonlocal alt_held
            if click_with_alt and not alt_held:
                self._controller.key_down("alt")
                alt_held = True
                time.sleep(0.03)

        def _release_alt():
            nonlocal alt_held
            if alt_held:
                self._controller.key_up("alt")
                alt_held = False
                time.sleep(0.02)

        if click_with_alt:
            _hold_alt()

        for action in actions:
            action_type = action.get("type", "")
            reason = action.get("reason", "")

            try:
                if action_type == "click":
                    x, y = action["x"], action["y"]
                    screen_x, screen_y = self._to_screen_coords(x, y)
                    logger.info(
                        f"[VLM执行] 点击 图内({x}, {y}) -> 屏幕({screen_x}, {screen_y}) - {reason}"
                    )
                    
                    if click_with_alt:
                        _hold_alt()
                        
                        # 先强制移动，再点击（在部分窗口/权限场景下比SendInput绝对移动更稳定）
                        moved = self._controller.mouse_move_force(screen_x, screen_y)
                        time.sleep(0.15)  # 增加等待时间，确保鼠标到位
                        
                        # 再点击
                        if moved:
                            self._controller.mouse_click()
                            logger.debug("[VLM执行] 鼠标移动成功，已点击")
                        else:
                            # 强制移动失败时，尝试相对移动+点击
                            logger.warning("[VLM执行] 强制移动失败，尝试相对移动+点击")
                            cur_x, cur_y = self._controller._get_cursor_pos()
                            logger.info(f"[VLM执行] 当前鼠标位置: ({cur_x}, {cur_y})")
                            
                            # 使用相对移动作为最后手段
                            self._controller.mouse_move_smooth(
                                screen_x, screen_y, 
                                duration_ms=200, 
                                steps=15, 
                                use_relative=True
                            )
                            time.sleep(0.15)
                            
                            # 验证是否到位
                            final_x, final_y = self._controller._get_cursor_pos()
                            distance = ((final_x - screen_x)**2 + (final_y - screen_y)**2)**0.5
                            logger.info(f"[VLM执行] 移动后位置: ({final_x}, {final_y}), 距离目标: {distance:.1f}px")
                            
                            # 只有距离足够近才点击
                            if distance <= 50:  # 50px容差
                                self._controller.mouse_click()
                                logger.debug("[VLM执行] 已执行点击（使用相对移动）")
                            else:
                                logger.error(f"[VLM执行] 相对移动失败，距离目标太远({distance:.1f}px)，跳过点击")
                                logger.error("[VLM执行] 这可能是系统权限或安全软件阻止了鼠标输入")
                                # 不计入成功操作
                                continue
                    else:
                        self._controller.click_at(screen_x, screen_y)
                    
                    time.sleep(0.5)  # 点击后短暂等待
                    count += 1
                    click_count += 1

                elif action_type == "wait":
                    seconds = action["seconds"]
                    logger.debug(f"[VLM执行] 等待 {seconds}s")
                    time.sleep(seconds)
                    count += 1

                elif action_type == "key":
                    key = action["key"]
                    logger.debug(f"[VLM执行] 按键 {key} - {reason}")
                    # 用户要求：默认全程按住Alt；只有角色移动键w时不按Alt
                    if click_with_alt and key == "w":
                        _release_alt()
                        self._controller.key_press(key)
                        _hold_alt()
                    else:
                        self._controller.key_press(key)
                    time.sleep(0.3)
                    count += 1

                elif action_type == "right_drag":
                    dx = action["dx"]
                    dy = action["dy"]
                    duration_ms = action.get("duration_ms", 400)
                    logger.info(f"[VLM执行] 右键拖拽旋转视角 dx={dx} dy={dy} duration={duration_ms}ms - {reason}")
                    _release_alt()
                    self._controller.right_drag_relative(dx, dy, duration_ms=duration_ms)
                    time.sleep(0.3)
                    count += 1

            except Exception as e:
                logger.error(f"[VLM执行] 操作失败: {e}")
        _release_alt()
        return count, click_count

    def _to_screen_coords(self, x: int, y: int) -> tuple[int, int]:
        """将图内坐标转换为屏幕坐标
        
        如果找到了游戏窗口：图内坐标 + 窗口左上角偏移 = 屏幕坐标
        如果未找到窗口：使用全屏截图，图内坐标 = 屏幕坐标
        
        注意：在高DPI屏幕上需要补偿缩放
        """
        region = getattr(self._capture, "_region", None)
        
        # 获取截图和屏幕尺寸
        frame_w, frame_h = self._last_frame_size
        screen_w = ctypes.windll.user32.GetSystemMetrics(0)
        screen_h = ctypes.windll.user32.GetSystemMetrics(1)
        
        if isinstance(region, tuple) and len(region) == 4:
            # 窗口模式
            left, top, right, bottom = region
            region_w = max(1, right - left)
            region_h = max(1, bottom - top)

            # 仅按窗口采集区域与当前截图尺寸计算缩放，避免错误使用整屏缩放
            scale_x = region_w / frame_w if frame_w > 0 else 1.0
            scale_y = region_h / frame_h if frame_h > 0 else 1.0
            
            # 应用DPI缩放
            scaled_x = int(x * scale_x)
            scaled_y = int(y * scale_y)
            
            screen_x, screen_y = int(left + scaled_x), int(top + scaled_y)
            
            if scale_x != 1.0 or scale_y != 1.0:
                logger.debug(
                    f"[坐标转换] 窗口+DPI: 图内({x},{y}) × 缩放({scale_x:.2f},{scale_y:.2f}) "
                    f"= ({scaled_x},{scaled_y}) + 窗口({left},{top}) = 屏幕({screen_x},{screen_y})"
                )
            else:
                logger.debug(
                    f"[坐标转换] 窗口模式: 图内({x},{y}) + 窗口偏移({left},{top}) = 屏幕({screen_x},{screen_y})"
                )
            return screen_x, screen_y
        else:
            # 全屏模式
            # 全屏时再使用整屏与截图尺寸的缩放
            scale_x = screen_w / frame_w if frame_w > 0 else 1.0
            scale_y = screen_h / frame_h if frame_h > 0 else 1.0

            # 应用DPI缩放
            scaled_x = int(x * scale_x)
            scaled_y = int(y * scale_y)
            
            if scale_x != 1.0 or scale_y != 1.0:
                logger.debug(
                    f"[坐标转换] 全屏+DPI: 图内({x},{y}) × 缩放({scale_x:.2f},{scale_y:.2f}) = 屏幕({scaled_x},{scaled_y})"
                )
                logger.info(
                    f"[DPI补偿] 截图尺寸({frame_w}x{frame_h}) → 屏幕尺寸({screen_w}x{screen_h}), "
                    f"缩放比例: {scale_x:.2f}x"
                )
            else:
                logger.debug(f"[坐标转换] 全屏模式: 图内({x},{y}) = 屏幕({x},{y})")
            
            return scaled_x, scaled_y

    def _fallback_match_target(
        self,
        frame: np.ndarray,
        reference_image_path: str,
    ) -> Optional[tuple[int, int, float]]:
        """当VLM未命中时，使用本地模板匹配兜底返回点击中心坐标。"""
        try:
            template = cv2.imread(reference_image_path, cv2.IMREAD_COLOR)
            if template is None:
                return None

            frame_h, frame_w = frame.shape[:2]
            best_score = -1.0
            best_center = None

            # 小范围多尺度，兼容轻微UI缩放
            for scale in (0.90, 0.95, 1.0, 1.05, 1.10):
                scaled = template
                if scale != 1.0:
                    sw = max(8, int(template.shape[1] * scale))
                    sh = max(8, int(template.shape[0] * scale))
                    scaled = cv2.resize(template, (sw, sh), interpolation=cv2.INTER_LINEAR)

                th, tw = scaled.shape[:2]
                if th >= frame_h or tw >= frame_w:
                    continue

                result = cv2.matchTemplate(frame, scaled, cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = cv2.minMaxLoc(result)
                if max_val > best_score:
                    best_score = float(max_val)
                    cx = int(max_loc[0] + tw / 2)
                    cy = int(max_loc[1] + th / 2)
                    best_center = (cx, cy)

            # 阈值保守，避免误点（0.75以下的匹配通常不可靠）
            if best_center is not None and best_score >= 0.75:
                return best_center[0], best_center[1], best_score
            return None
        except Exception as e:
            logger.debug(f"[VLM导航] 模板匹配回退失败: {e}")
            return None

    @staticmethod
    def _sanitize_response_text(text: str) -> str:
        """修复常见的近似JSON输出问题。"""
        s = text or ""
        
        # 修复1: {"x": 714, "560", "reason": ...} -> {"x": 714, "y": 560, "reason": ...}
        # 匹配 "x": 数字, "数字"（y值被错误加了引号）
        s = re.sub(
            r'("x"\s*:\s*-?\d+(?:\.\d+)?)\s*,\s*"(-?\d+(?:\.\d+)?)"',
            r'\1, "y": \2',
            s,
            flags=re.IGNORECASE,
        )
        
        # 修复2: {"x": 714, 560, "reason": ...} -> {"x": 714, "y": 560, "reason": ...}
        # 匹配 "x": 数字, 数字（缺少"y":键名）
        s = re.sub(
            r'("x"\s*:\s*-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*,',
            r'\1, "y": \2,',
            s,
            flags=re.IGNORECASE,
        )
        
        # 修复3: {"x": 714, 560} -> {"x": 714, "y": 560}
        # 匹配对象结尾的情况
        s = re.sub(
            r'("x"\s*:\s*-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*}',
            r'\1, "y": \2}',
            s,
            flags=re.IGNORECASE,
        )
        
        return s

    # ============ 工具 ============

    @staticmethod
    def _encode_image(frame: np.ndarray, quality: int = 80) -> str:
        """BGR图片 → base64"""
        _, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        return base64.b64encode(buffer).decode("utf-8")
