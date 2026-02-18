#!/usr/bin/env python3
"""
窗口检测工具
帮助找到正确的游戏窗口标题和位置信息
"""
import ctypes
import ctypes.wintypes

def list_all_windows():
    """列出所有可见窗口"""
    EnumWindowsProc = ctypes.WINFUNCTYPE(
        ctypes.c_bool, ctypes.c_int, ctypes.POINTER(ctypes.c_int)
    )
    
    windows = []
    
    def callback(hwnd, _):
        if ctypes.windll.user32.IsWindowVisible(hwnd):
            length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
                title = buff.value
                
                # 获取窗口尺寸
                rect = ctypes.wintypes.RECT()
                ctypes.windll.user32.GetClientRect(hwnd, ctypes.byref(rect))
                width = rect.right - rect.left
                height = rect.bottom - rect.top
                
                # 过滤太小的窗口
                if width >= 400 and height >= 300:
                    # 获取屏幕坐标
                    point = ctypes.wintypes.POINT(0, 0)
                    ctypes.windll.user32.ClientToScreen(hwnd, ctypes.byref(point))
                    
                    windows.append({
                        'hwnd': hwnd,
                        'title': title,
                        'width': width,
                        'height': height,
                        'screen_x': point.x,
                        'screen_y': point.y,
                    })
        return True
    
    ctypes.windll.user32.EnumWindows(EnumWindowsProc(callback), 0)
    return windows

def find_game_window(windows):
    """查找可能的游戏窗口"""
    keywords = ['鸣潮', 'wuthering', 'waves', 'game', 'client']
    candidates = []
    
    for win in windows:
        title_lower = win['title'].lower()
        for keyword in keywords:
            if keyword in title_lower:
                candidates.append(win)
                break
    
    return candidates

def main():
    print("=" * 70)
    print("窗口检测工具")
    print("=" * 70)
    print("\n正在扫描所有窗口...")
    
    windows = list_all_windows()
    print(f"找到 {len(windows)} 个可见窗口（尺寸 >= 400x300）\n")
    
    # 查找游戏窗口
    game_windows = find_game_window(windows)
    
    if game_windows:
        print("=" * 70)
        print("可能的游戏窗口:")
        print("=" * 70)
        for i, win in enumerate(game_windows, 1):
            print(f"\n{i}. 窗口标题: \"{win['title']}\"")
            print(f"   窗口句柄: {win['hwnd']}")
            print(f"   窗口尺寸: {win['width']}x{win['height']}")
            print(f"   屏幕位置: ({win['screen_x']}, {win['screen_y']})")
            print(f"   区域范围: ({win['screen_x']}, {win['screen_y']}, "
                  f"{win['screen_x']+win['width']}, {win['screen_y']+win['height']})")
        
        print("\n" + "=" * 70)
        print("配置建议:")
        print("=" * 70)
        if len(game_windows) == 1:
            win = game_windows[0]
            print(f"\n在 config/settings.yaml 中设置:")
            print(f"  window_title: \"{win['title']}\"")
        else:
            print(f"\n找到 {len(game_windows)} 个可能的窗口，请选择正确的窗口标题")
            print(f"在 config/settings.yaml 中设置:")
            print(f"  window_title: \"<选择上面的窗口标题>\"")
    else:
        print("=" * 70)
        print("⚠ 未找到游戏窗口")
        print("=" * 70)
        print("\n可能原因:")
        print("  1. 游戏未启动")
        print("  2. 游戏窗口标题不包含常见关键词")
        print("\n所有窗口列表:")
        print("-" * 70)
        for i, win in enumerate(windows, 1):
            print(f"{i:3d}. \"{win['title']}\" ({win['width']}x{win['height']})")
        
        print("\n" + "=" * 70)
        print("手动查找:")
        print("=" * 70)
        print("请从上面的列表中找到游戏窗口，然后:")
        print("在 config/settings.yaml 中设置:")
        print("  window_title: \"<窗口标题>\"")
    
    print("\n" + "=" * 70)
    print("注意事项:")
    print("=" * 70)
    print("1. 窗口标题必须完全匹配（区分大小写）")
    print("2. 如果游戏窗口标题会变化，可以修改代码支持模糊匹配")
    print("3. 如果找不到窗口，程序会使用全屏截图")
    print("4. 使用全屏截图时，坐标会是屏幕绝对坐标")
    print("\n当前系统屏幕分辨率:")
    screen_w = ctypes.windll.user32.GetSystemMetrics(0)
    screen_h = ctypes.windll.user32.GetSystemMetrics(1)
    print(f"  {screen_w}x{screen_h}")
    print("\n" + "=" * 70)

if __name__ == "__main__":
    main()
