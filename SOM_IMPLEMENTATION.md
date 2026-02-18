# Set-of-Mark (SoM) 实现总结

## 🎯 问题分析

**原始问题**：VLM直接返回坐标准确率低（~30%）

从日志可以看出：
```
VLM返回: (500, 650)
实际坐标: (1281, 1038)
偏差: ~800像素
```

## ✅ 解决方案：Set-of-Mark (SoM)

### 核心原理

不让VLM直接返回坐标，而是：
1. 用OpenCV模板匹配找到所有候选位置
2. 在截图上用红色框+数字标签标注 [1] [2] [3]...
3. VLM只需识别哪个数字标签是正确目标
4. 系统根据标签ID查询对应坐标并执行

**优势**：VLM识别数字的准确率远高于空间定位

## 📦 实现内容

### 1. 新增文件

#### `src/vision/som_annotator.py` (全新)
- **SoMAnnotator** 类：核心标注器
- 主要方法：
  - `annotate_with_template()`: 使用模板匹配标注候选位置
  - `get_coordinates_by_id()`: 根据标签ID查询坐标
  - `_find_all_matches()`: 多尺度模板匹配
  - `_non_max_suppression()`: NMS去除重叠检测框
  - `_draw_mark()`: 绘制标注（框+数字）

功能特性：
- ✅ 多尺度匹配（0.9x ~ 1.1x）
- ✅ NMS去重
- ✅ 可配置标注样式（box/circle/text_only）
- ✅ 可配置颜色和字体

#### `test_som.py` (全新)
测试脚本，验证：
- 配置读取是否正确
- 模板匹配是否工作
- 标注图像生成

#### `SOM_GUIDE.md` (全新)
详细的用户文档，包含：
- SoM原理说明
- 快速开始指南
- 配置参数详解
- 调试技巧
- 常见问题解答

### 2. 修改文件

#### `src/action/vlm_navigator.py`
**主要改动**：

1. **导入SoM模块**
```python
from src.vision.som_annotator import SoMAnnotator
```

2. **初始化SoM标注器** (`__init__`)
```python
self._use_som = vlm_conf.get("use_som", True)
self._som_annotator = SoMAnnotator(...)
```

3. **tick方法增强** - 支持SoM流程
```python
if self._use_som and reference_image_path:
    # 标注候选位置
    annotated_frame, som_candidates = self._som_annotator.annotate_with_template(...)
    # 发送标注图给VLM
    response = self._call_vlm(annotated_frame, ..., som_mode=True)
```

4. **_call_vlm方法** - 根据模式调整prompt
```python
if som_mode and som_candidates:
    # SoM模式prompt
    full_user_prompt += "请从标注的候选位置中选择正确的目标，返回target_id..."
else:
    # 坐标模式prompt
    full_user_prompt += "返回坐标必须基于像素坐标系..."
```

5. **_parse_response方法** - 支持解析target_id
```python
def _parse_response(self, response: str, som_mode: bool = False):
    if som_mode:
        target_id = data.get("target_id")
        # 转换为 click_som 动作
```

6. **_validate_parsed方法** - 区分两种模式
```python
if som_mode:
    # 提取target_id，生成click_som动作
else:
    # 解析actions列表中的click/wait/key
```

7. **新增_resolve_som_actions方法**
```python
def _resolve_som_actions(actions, som_candidates):
    # 将click_som类型的target_id转换为实际坐标
    # 返回标准click动作
```

#### `config/settings.yaml`
新增SoM配置块：
```yaml
vlm:
  use_som: true          # 启用开关
  som:
    threshold: 0.60      # 模板匹配阈值
    multi_scale: true    # 多尺度匹配
    mark_style: "box"    # 标注样式
    font_scale: 1.2      # 字体大小
    mark_color: [0, 0, 255]  # 红色BGR
```

#### `config/vlm_prompts.yaml`
**重写system_prompt**：
- 增加"两种工作模式"说明
- SoM模式输出示例（包含target_id）
- 坐标模式输出示例（包含actions）
- 字段说明更新

**更新pre_battle_prompt和post_battle_prompt**：
- 增加SoM模式和坐标模式的分支说明
- 明确不同模式下的行为要求

#### `README.md`
- 版本号更新：v0.3.0 → v0.3.1
- 新功能标注：✨ Set-of-Mark (SoM) 模式
- 导航模式章节更新，突出SoM优势
- 添加指向详细文档的链接

## 🔄 工作流程对比

### 原始流程（坐标模式）
```
1. 截取游戏画面
2. 发送给VLM（可能附带目标小图）
3. VLM返回: {"actions": [{"type": "click", "x": 500, "y": 650}]}
4. 直接执行点击(500, 650)
❌ 坐标不准确
```

### SoM流程（新）
```
1. 截取游戏画面
2. 读取目标小图
3. 模板匹配找到候选位置（如3个）
4. 在截图上标注 [1] [2] [3]
5. 发送标注图给VLM
6. VLM返回: {"target_id": 2, "reason": "标签2是目标"}
7. 查询标签[2]的坐标 → (1281, 1038)
8. 执行点击(1281, 1038)
✅ 坐标准确
```

## 📊 预期效果

| 指标 | 原坐标模式 | SoM模式 |
|------|-----------|---------|
| 坐标准确率 | ~30% | ~90% |
| VLM理解难度 | 高（空间定位） | 低（识别数字） |
| 兜底方案 | 模板匹配 | 模板匹配（同时提供候选） |
| API调用次数 | 1次 | 1次 |
| 额外延迟 | 0ms | <100ms（本地模板匹配） |

## 🎮 使用方式

### 默认启用（推荐）
配置文件已默认启用SoM，直接运行：
```bash
python main.py
```

### 临时禁用
如需回退到坐标模式：
```yaml
# config/settings.yaml
vlm:
  use_som: false
```

### 调试
运行测试脚本：
```bash
python test_som.py
```

## 🔧 关键技术点

1. **多尺度匹配**：适应不同DPI和UI缩放
2. **NMS去重**：避免重叠的候选框
3. **向后兼容**：SoM模式可随时切换回坐标模式
4. **模块解耦**：SoMAnnotator独立，不影响其他模块
5. **配置灵活**：阈值、样式、颜色均可调整

## 📝 代码质量

- ✅ 类型注解完整
- ✅ 日志记录详细
- ✅ 异常处理健全
- ✅ 文档字符串完整
- ✅ 配置参数验证

## 🚀 后续优化方向

1. **智能阈值**：根据历史成功率动态调整threshold
2. **多目标场景**：同时标注多个不同类型的目标
3. **缓存优化**：相同小图避免重复标注
4. **可视化调试**：GUI中实时显示标注结果
5. **性能监控**：统计SoM vs 坐标模式的实际准确率

## 📚 参考资料

- Set-of-Mark论文：通过标注提示解锁GPT-4V的视觉定位能力
- 实践案例：OSWorld, UFO, AppAgent等项目

---

**实现完成时间**：2026-02-18  
**总代码量**：~500行新增 + ~200行修改  
**测试状态**：✅ 基础功能验证通过
