"""
测试 SoM 标注功能
验证模板匹配和标注是否正常工作
"""

import cv2
import sys
from pathlib import Path

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent))

from src.vision.som_annotator import SoMAnnotator


def test_som_with_screenshot():
    """测试SoM标注器"""
    
    # 初始化标注器
    annotator = SoMAnnotator(
        template_threshold=0.60,
        multi_scale=True,
        mark_style="box",
        font_scale=1.2,
        mark_color=(0, 0, 255),  # 红色
    )
    
    # 测试用例1: 使用第一张参考小图
    test_cases = [
        {
            "template": "assets/pre_battle/1.png",
            "description": "测试目标1",
        },
        {
            "template": "assets/pre_battle/2.png",
            "description": "测试目标2",
        },
    ]
    
    print("=" * 60)
    print("SoM标注器测试")
    print("=" * 60)
    
    # 读取一张测试大图（需要您提供）
    # 这里假设您有一个游戏截图用于测试
    test_image_path = "test_screenshot.png"
    
    if not Path(test_image_path).exists():
        print(f"\n[警告] 测试图像不存在: {test_image_path}")
        print("请提供一张游戏截图命名为 'test_screenshot.png' 用于测试")
        print("\n测试模板文件:")
        for case in test_cases:
            template_path = Path(case["template"])
            if template_path.exists():
                template = cv2.imread(str(template_path))
                if template is not None:
                    h, w = template.shape[:2]
                    print(f"  OK {case['template']} - 尺寸: {w}x{h}")
                else:
                    print(f"  FAIL {case['template']} - 无法读取")
            else:
                print(f"  FAIL {case['template']} - 文件不存在")
        return
    
    # 读取测试图像
    frame = cv2.imread(test_image_path)
    if frame is None:
        print(f"[错误] 无法读取测试图像: {test_image_path}")
        return
    
    h, w = frame.shape[:2]
    print(f"\n测试图像: {test_image_path} - 尺寸: {w}x{h}")
    
    # 对每个模板进行测试
    for idx, case in enumerate(test_cases, 1):
        print(f"\n--- 测试用例 {idx}: {case['description']} ---")
        template_path = case["template"]
        
        if not Path(template_path).exists():
            print(f"[跳过] 模板不存在: {template_path}")
            continue
        
        # 执行标注
        annotated, candidates = annotator.annotate_with_template(
            frame, template_path, max_candidates=10
        )
        
        if candidates:
            print(f"找到 {len(candidates)} 个候选位置:")
            for candidate in candidates:
                print(f"  [{candidate['id']}] 坐标=({candidate['x']}, {candidate['y']}) | "
                      f"置信度={candidate['score']:.3f}")
            
            # 保存标注后的图像
            output_path = f"test_som_output_{idx}.png"
            cv2.imwrite(output_path, annotated)
            print(f"标注图像已保存: {output_path}")
            
            # 测试坐标查询
            test_id = 1
            coords = annotator.get_coordinates_by_id(test_id)
            if coords:
                print(f"查询标签[{test_id}]坐标: {coords}")
        else:
            print("未找到匹配的候选位置")
    
    print("\n" + "=" * 60)
    print("测试完成")
    print("=" * 60)


def test_som_config():
    """测试配置读取"""
    from src.config_manager import ConfigManager
    
    print("\n--- 测试配置读取 ---")
    config = ConfigManager()  # 自动使用默认路径
    vlm_conf = config.get_vlm_config()
    
    print(f"SoM启用: {vlm_conf.get('use_som', False)}")
    som_conf = vlm_conf.get("som", {})
    print(f"SoM配置: {som_conf}")


if __name__ == "__main__":
    # 测试配置
    test_som_config()
    
    # 测试标注
    print("\n")
    test_som_with_screenshot()
    
    print("\n[提示] 如果需要完整测试，请:")
    print("  1. 运行游戏并截图保存为 'test_screenshot.png'")
    print("  2. 再次运行此脚本")
