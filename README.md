# 鸣潮每日任务Agent v0.3.1

自动化鸣潮（Wuthering Waves）每日任务的桌面Agent。

**✨ 新功能：Set-of-Mark (SoM) 模式 - 大幅提升坐标定位准确性！**

## 核心流程

```
IDLE -> PRE_BATTLE -> COMBAT -> POST_BATTLE -> (循环 or 完成)
```

| 阶段 | 模式 | 说明 |
|------|------|------|
| 战斗前 (PRE_BATTLE) | `vlm` | VLM智能导航进入副本（支持大图+小图定位点击） |
| 战斗中 (COMBAT) | `fixed` | 按预设连招循环执行，模板检测战斗结束 |
| 战斗后 (POST_BATTLE) | `vlm` | VLM智能导航领取奖励（支持大图+小图定位点击） |

## 快速开始

```bash
# 安装依赖
pip install -r requirements.txt

# GUI模式
python main.py

# CLI模式
python main.py --cli
```

## 项目结构

```
vlm_agent/
├── main.py                      # 入口
├── config/
│   ├── settings.yaml            # 全局配置
│   ├── flow.yaml                # 流程配置（超时、阈值等）
│   ├── combos.yaml              # 连招定义
│   └── vlm_prompts.yaml         # VLM prompt定义
├── assets/
│   ├── pre_battle/              # 战斗前UI截图（按序号命名）
│   ├── combat_end/              # 战斗结束检测截图
│   └── post_battle/             # 战斗后UI截图（按序号命名）
├── src/
│   ├── config_manager.py        # 配置管理
│   ├── logger_setup.py          # 日志
│   ├── core/
│   │   ├── state_machine.py     # FSM状态机
│   │   └── task_scheduler.py    # 任务调度
│   ├── vision/
│   │   ├── screen_capture.py    # 屏幕截取
│   │   ├── template_matcher.py  # 模板匹配
│   │   └── scene_classifier.py  # 视觉管道
│   ├── action/
│   │   ├── game_controller.py   # 键鼠控制
│   │   ├── combat_engine.py     # 战斗引擎(fixed)
│   │   ├── click_sequence.py    # 模板点击序列
│   │   └── vlm_navigator.py     # VLM导航客户端
│   ├── tasks/
│   │   └── dungeon_task.py      # 副本任务处理器
│   └── gui/
│       ├── main_window.py       # 主窗口
│       ├── task_panel.py        # 任务配置面板
│       └── log_panel.py         # 日志面板
└── tests/                       # 测试
```

## 导航模式（仅VLM）

### VLM（视觉语言模型）+ SoM
- **推荐使用 Set-of-Mark (SoM) 模式**，坐标准确率从30%提升到90%+
- SoM原理：在截图上标注候选位置[1][2][3]，VLM返回标签ID而不是坐标
- 截取游戏画面发送给VLM API
- 可附带目标小图（参考图），让VLM在当前大图中定位并点击
- VLM返回JSON操作指令（标签ID或点击坐标、按键、等待）
- VLM判断是否达成阶段目标（进入战斗/回到主界面）
- 需要配置 `config/settings.yaml` 中的 `vlm.api_key`
- 支持OpenAI兼容API

📖 **详细文档**: [SOM_GUIDE.md](SOM_GUIDE.md)

## VLM大图+小图点击技能（战前/战后）

### 1) 准备参考小图
- 战前目标小图放到 `assets/pre_battle/`，按序号命名：
  - `01_打开地图.png`
  - `02_选择副本.png`
  - `03_开始挑战.png`
- 战后目标小图放到 `assets/post_battle/`，按序号命名：
  - `01_领取奖励.png`
  - `02_确认.png`
  - `03_退出.png`

### 2) 运行机制
- 第一张图：当前游戏实时大图（全屏/窗口截图）
- 第二张图：当前步骤目标小图（来自 assets）
- VLM按提示词执行：先看大图，再在大图中定位小图对应位置并点击
- 每次点击成功后自动推进到下一张小图
- pre_battle 支持步骤策略：
  - 默认在目标步骤 `5`、`8` 之前先按 `W` 前进，直到目标更容易出现
  - VLM点击默认按住 `ALT`（`W` 前进不按 ALT）
  - 对步骤 `3` 增加“多前往按钮时仅点目标条目右侧按钮”的约束

### 2.1) 每张小图的 Skill Prompt（同名 .md）
- 现在支持为每张小图提供同名 Markdown 说明，作为该步骤的专属 prompt。
- 放置规则：与图片同目录、同文件名、后缀为 `.md`。
  - 例如：
    - `assets/pre_battle/05_进入副本.png`
    - `assets/pre_battle/05_进入副本.md`
    - `assets/post_battle/02_确认奖励.png`
    - `assets/post_battle/02_确认奖励.md`
- 运行时会自动读取并拼接到该步骤的 VLM 请求中；若未提供同名 `.md`，则按原有全局 prompt 正常执行。
- `.md` 内容建议写“识别特征 + 点击规则 + 禁止误点规则”，例如：
  - 识别“带金色边框的确认按钮”，不要点灰色禁用按钮。
  - 若有多个同名按钮，只点与目标小图结构一致的那个。
  - 找不到目标时返回 `wait`，不要盲点。

### 3) 必要配置
- `config/settings.yaml`:
  - `navigation.pre_battle_mode: "vlm"`
  - `navigation.post_battle_mode: "vlm"`
  - `vlm.api_url` / `vlm.api_key` / `vlm.model`
- 或设置环境变量 `VLM_API_KEY`

### 3.1) 启动热键（防止把GUI画面发给VLM）
- 默认开启热键门控：首次进入 `pre_battle` 会等待热键再开始发图给VLM
- 默认热键：`F8`
- 配置位置：`config/settings.yaml` -> `task`
  - `require_start_hotkey: true`
  - `start_hotkey: "f8"`
- 使用方式：点击开始任务后，先切到游戏窗口，再按 `F8`

### 4) 可调参数（pre_battle）
- 配置文件：`config/flow.yaml` -> `pre_battle.vlm_skill`
- `click_with_alt`: 是否点击时按住 ALT
- `forward_before_targets`: 到指定步骤前先按 W 前进（默认 `[6, 9]`）
- `forward_hold_ms`: 每次按 W 按住时长

## 连招自定义

在 `config/combos.yaml` 中定义:

```yaml
combos:
  my_combo:
    name: "自定义连招"
    loop: true
    sequence:
      - key: "lmb"
        wait_after: 300      # 普攻后等待300ms
      - key: "e"
        wait_after: 1200     # 技能动画1.2s
      - key: "r"
        hold: 200            # 长按200ms
        wait_after: 5000     # 大招动画5s
```

## 技术栈

- **屏幕截取**: dxcam (DXGI) / mss
- **视觉识别**: OpenCV模板匹配 + VLM
- **键鼠控制**: DirectInput (ctypes SendInput)
- **状态管理**: 自建FSM
- **GUI**: PyQt6
- **VLM**: OpenAI兼容API
- **配置**: YAML

## 注意事项

- 仅供学习交流使用
- 需要Windows系统
- 游戏窗口需在前台运行
- VLM模式需要网络连接和API密钥
