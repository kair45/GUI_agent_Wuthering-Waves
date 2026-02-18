"""
SoM 匹配调试工具
用法:
    把 4.png（模板）和游戏结算界面截图放到同一目录，然后运行:
    python tests/test_som_match.py --screen <截图路径> --template <模板路径>

默认值:
    --template  assets/post_battle/4.png
    --screen    tests/screen.png   （把游戏截图放这里）

输出:
    - 控制台输出所有匹配结果（坐标、score）
    - 保存标注后的图片: tests/som_result.png  （绿框=所有候选，红框=最高分）
"""

import argparse
import os

import cv2
import numpy as np


def run_test(screen_path: str, template_path: str, threshold: float = 0.60):
    # ---------- 读取图片 ----------
    frame = cv2.imread(screen_path, cv2.IMREAD_COLOR)
    if frame is None:
        print(f"[ERROR] 无法读取截图: {screen_path}")
        return
    template = cv2.imread(template_path, cv2.IMREAD_COLOR)
    if template is None:
        print(f"[ERROR] 无法读取模板: {template_path}")
        return

    print(f"截图尺寸: {frame.shape[1]}x{frame.shape[0]}")
    print(f"模板尺寸: {template.shape[1]}x{template.shape[0]}")
    print(f"匹配阈值: {threshold}")
    print("-" * 50)

    # ---------- 多尺度模板匹配，收集所有 >= threshold 的结果 ----------
    scales = [0.85, 0.90, 0.95, 1.0, 1.05, 1.10, 1.15]
    frame_h, frame_w = frame.shape[:2]
    all_results = []  # (x, y, w, h, score, scale)

    for scale in scales:
        if scale != 1.0:
            sw = max(8, int(template.shape[1] * scale))
            sh = max(8, int(template.shape[0] * scale))
            scaled = cv2.resize(template, (sw, sh), interpolation=cv2.INTER_LINEAR)
        else:
            scaled = template

        th, tw = scaled.shape[:2]
        if th >= frame_h or tw >= frame_w:
            continue

        result = cv2.matchTemplate(frame, scaled, cv2.TM_CCOEFF_NORMED)

        # 找出所有高于阈值的位置（用 NMS 去重）
        locations = np.where(result >= threshold)
        for pt in zip(*locations[::-1]):  # (x, y)
            x, y = int(pt[0]), int(pt[1])
            score = float(result[y, x])
            all_results.append((x, y, tw, th, score, scale))

    # ---------- NMS 去重 ----------
    all_results.sort(key=lambda r: -r[4])
    kept = []
    for r in all_results:
        x, y, w, h, score, scale = r
        overlap = False
        for kr in kept:
            kx, ky, kw, kh, *_ = kr
            # 简单 IoU 中心距离去重
            if abs(x + w // 2 - kx - kw // 2) < kw * 0.5 and abs(y + h // 2 - ky - kh // 2) < kh * 0.5:
                overlap = True
                break
        if not overlap:
            kept.append(r)

    # ---------- 输出结果 ----------
    if not kept:
        print(f"[结果] 没有找到任何 score >= {threshold} 的匹配")
    else:
        print(f"[结果] 共找到 {len(kept)} 个候选（NMS去重后）:")
        for i, (x, y, w, h, score, scale) in enumerate(kept, 1):
            cx, cy = x + w // 2, y + h // 2
            print(f"  [{i}] 中心=({cx}, {cy})  bbox=({x},{y},{w},{h})  score={score:.4f}  scale={scale:.2f}")

    # ---------- 用不同阈值再扫一次，看最高分是多少 ----------
    print()
    # 找全局最优
    best_scale, best_val, best_loc, best_tw, best_th = None, -1, None, 0, 0
    for scale in scales:
        if scale != 1.0:
            sw = max(8, int(template.shape[1] * scale))
            sh = max(8, int(template.shape[0] * scale))
            scaled = cv2.resize(template, (sw, sh), interpolation=cv2.INTER_LINEAR)
        else:
            scaled = template
        th2, tw2 = scaled.shape[:2]
        if th2 >= frame_h or tw2 >= frame_w:
            continue
        res = cv2.matchTemplate(frame, scaled, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val > best_val:
            best_val = max_val
            best_loc = max_loc
            best_scale = scale
            best_tw, best_th = tw2, th2

    if best_loc:
        bx, by = best_loc
        bcx, bcy = bx + best_tw // 2, by + best_th // 2
        print(f"[全局最优] score={best_val:.4f}  中心=({bcx},{bcy})  scale={best_scale:.2f}")
        if best_val < threshold:
            print(f"  ↑ 最高分仍低于阈值 {threshold}，模板在此界面可能无法可靠匹配")
        elif best_val < 0.75:
            print(f"  ↑ 分数偏低（<0.75），存在误匹配风险，建议换更有区分度的模板截图")

    # ---------- 可视化 ----------
    vis = frame.copy()
    # 画出所有候选（绿框）
    for i, (x, y, w, h, score, scale) in enumerate(kept, 1):
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 0), 2)
        cx, cy = x + w // 2, y + h // 2
        label = f"[{i}] {score:.3f}"
        cv2.putText(vis, label, (x, max(y - 5, 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        cv2.circle(vis, (cx, cy), 6, (0, 255, 0), -1)

    # 最高分用红框特别标出
    if best_loc and best_val >= threshold:
        bx, by = best_loc
        cv2.rectangle(vis, (bx, by), (bx + best_tw, by + best_th), (0, 0, 255), 3)
        cv2.circle(vis, (bx + best_tw // 2, by + best_th // 2), 8, (0, 0, 255), -1)
        cv2.putText(
            vis,
            f"BEST {best_val:.3f}",
            (bx, max(by - 10, 10)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2,
        )

    # 右下角嵌入模板缩略图
    thumb_h = min(120, template.shape[0])
    thumb_w = int(template.shape[1] * thumb_h / template.shape[0])
    thumb = cv2.resize(template, (thumb_w, thumb_h))
    vis_h, vis_w = vis.shape[:2]
    vis[vis_h - thumb_h - 10:vis_h - 10, vis_w - thumb_w - 10:vis_w - 10] = thumb
    cv2.putText(
        vis, "template",
        (vis_w - thumb_w - 10, vis_h - thumb_h - 15),
        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1,
    )

    out_path = os.path.join(os.path.dirname(screen_path), "som_result.png")
    cv2.imwrite(out_path, vis)
    print(f"\n[保存] 标注结果: {out_path}")
    print("  绿框 = 所有候选  |  红框 = 全局最高分")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SoM 模板匹配调试工具")
    parser.add_argument(
        "--screen",
        default=os.path.join(os.path.dirname(__file__), "screen.png"),
        help="游戏截图路径（默认 tests/screen.png）",
    )
    parser.add_argument(
        "--template",
        default=os.path.join(os.path.dirname(__file__), "..", "assets", "post_battle", "4.png"),
        help="模板小图路径（默认 assets/post_battle/4.png）",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.60,
        help="匹配阈值（默认 0.60，会同时显示全局最高分）",
    )
    args = parser.parse_args()

    run_test(
        screen_path=os.path.abspath(args.screen),
        template_path=os.path.abspath(args.template),
        threshold=args.threshold,
    )
