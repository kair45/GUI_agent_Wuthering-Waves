#!/usr/bin/env python3
"""
鼠标移动诊断工具
用于测试各种鼠标移动方法在当前系统环境下的可用性
"""
import ctypes
import ctypes.wintypes
import time

def get_cursor_pos():
    """获取当前鼠标位置"""
    point = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y

def test_setcursorpos(target_x, target_y):
    """测试 SetCursorPos"""
    print(f"\n测试 SetCursorPos 到 ({target_x}, {target_y})")
    start_x, start_y = get_cursor_pos()
    print(f"  起始位置: ({start_x}, {start_y})")
    
    result = ctypes.windll.user32.SetCursorPos(target_x, target_y)
    time.sleep(0.05)
    
    end_x, end_y = get_cursor_pos()
    print(f"  结束位置: ({end_x}, {end_y})")
    print(f"  API返回值: {result}")
    print(f"  距离目标: {((end_x-target_x)**2 + (end_y-target_y)**2)**0.5:.1f}px")
    
    if abs(end_x - target_x) <= 3 and abs(end_y - target_y) <= 3:
        print(f"  结果: ✓ 成功")
        return True
    else:
        print(f"  结果: ✗ 失败")
        return False

def test_sendinput_absolute(target_x, target_y):
    """测试 SendInput 绝对移动"""
    print(f"\n测试 SendInput (绝对) 到 ({target_x}, {target_y})")
    start_x, start_y = get_cursor_pos()
    print(f"  起始位置: ({start_x}, {start_y})")
    
    screen_w = ctypes.windll.user32.GetSystemMetrics(0)
    screen_h = ctypes.windll.user32.GetSystemMetrics(1)
    
    # 归一化到 0-65535
    nx = int(round(target_x * 65535 / max(1, screen_w - 1)))
    ny = int(round(target_y * 65535 / max(1, screen_h - 1)))
    
    # 定义结构
    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.wintypes.LONG),
            ("dy", ctypes.wintypes.LONG),
            ("mouseData", ctypes.wintypes.DWORD),
            ("dwFlags", ctypes.wintypes.DWORD),
            ("time", ctypes.wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]
    
    class INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT)]
    
    class INPUT(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.wintypes.DWORD),
            ("union", INPUT_UNION),
        ]
    
    mi = MOUSEINPUT(
        dx=nx, dy=ny, mouseData=0,
        dwFlags=0x0001 | 0x8000,  # MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE
        time=0,
        dwExtraInfo=ctypes.pointer(ctypes.c_ulong(0))
    )
    inp = INPUT(type=0)
    inp.union.mi = mi
    
    send_input = ctypes.windll.user32.SendInput
    result = send_input(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    time.sleep(0.05)
    
    end_x, end_y = get_cursor_pos()
    print(f"  结束位置: ({end_x}, {end_y})")
    print(f"  API返回值: {result}")
    print(f"  距离目标: {((end_x-target_x)**2 + (end_y-target_y)**2)**0.5:.1f}px")
    
    if abs(end_x - target_x) <= 3 and abs(end_y - target_y) <= 3:
        print(f"  结果: ✓ 成功")
        return True
    else:
        print(f"  结果: ✗ 失败")
        return False

def test_sendinput_relative(dx, dy):
    """测试 SendInput 相对移动"""
    print(f"\n测试 SendInput (相对) 偏移 ({dx}, {dy})")
    start_x, start_y = get_cursor_pos()
    print(f"  起始位置: ({start_x}, {start_y})")
    target_x, target_y = start_x + dx, start_y + dy
    print(f"  目标位置: ({target_x}, {target_y})")
    
    # 定义结构
    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.wintypes.LONG),
            ("dy", ctypes.wintypes.LONG),
            ("mouseData", ctypes.wintypes.DWORD),
            ("dwFlags", ctypes.wintypes.DWORD),
            ("time", ctypes.wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]
    
    class INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT)]
    
    class INPUT(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.wintypes.DWORD),
            ("union", INPUT_UNION),
        ]
    
    mi = MOUSEINPUT(
        dx=dx, dy=dy, mouseData=0,
        dwFlags=0x0001,  # MOUSEEVENTF_MOVE
        time=0,
        dwExtraInfo=ctypes.pointer(ctypes.c_ulong(0))
    )
    inp = INPUT(type=0)
    inp.union.mi = mi
    
    send_input = ctypes.windll.user32.SendInput
    result = send_input(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    time.sleep(0.05)
    
    end_x, end_y = get_cursor_pos()
    print(f"  结束位置: ({end_x}, {end_y})")
    print(f"  API返回值: {result}")
    print(f"  实际偏移: ({end_x - start_x}, {end_y - start_y})")
    print(f"  距离目标: {((end_x-target_x)**2 + (end_y-target_y)**2)**0.5:.1f}px")
    
    if abs(end_x - target_x) <= 3 and abs(end_y - target_y) <= 3:
        print(f"  结果: ✓ 成功")
        return True
    else:
        print(f"  结果: ✗ 失败")
        return False

def main():
    print("=" * 60)
    print("鼠标移动诊断工具")
    print("=" * 60)
    print("\n请确保:")
    print("  1. 鼠标当前位于屏幕中央附近")
    print("  2. 没有全屏应用遮挡")
    print("  3. 可以看到鼠标移动")
    print("\n测试将在 3 秒后开始...")
    time.sleep(3)
    
    current_x, current_y = get_cursor_pos()
    print(f"\n当前鼠标位置: ({current_x}, {current_y})")
    
    screen_w = ctypes.windll.user32.GetSystemMetrics(0)
    screen_h = ctypes.windll.user32.GetSystemMetrics(1)
    print(f"屏幕分辨率: {screen_w}x{screen_h}")
    
    # 测试目标：向右下移动 200px
    target_x = current_x + 200
    target_y = current_y + 200
    
    results = {}
    
    # 测试 1: SetCursorPos
    results['SetCursorPos'] = test_setcursorpos(target_x, target_y)
    time.sleep(0.5)
    
    # 回到起点
    ctypes.windll.user32.SetCursorPos(current_x, current_y)
    time.sleep(0.5)
    
    # 测试 2: SendInput 绝对移动
    results['SendInput_Absolute'] = test_sendinput_absolute(target_x, target_y)
    time.sleep(0.5)
    
    # 回到起点
    ctypes.windll.user32.SetCursorPos(current_x, current_y)
    time.sleep(0.5)
    
    # 测试 3: SendInput 相对移动
    results['SendInput_Relative'] = test_sendinput_relative(200, 200)
    time.sleep(0.5)
    
    # 总结
    print("\n" + "=" * 60)
    print("测试总结")
    print("=" * 60)
    for method, success in results.items():
        status = "✓ 可用" if success else "✗ 不可用"
        print(f"  {method:25s}: {status}")
    
    print("\n建议:")
    if not any(results.values()):
        print("  ⚠ 所有方法均失败！可能原因:")
        print("    - 以管理员权限运行的程序阻止了输入")
        print("    - 安全软件拦截")
        print("    - UAC限制")
        print("  建议尝试以管理员权限运行此工具")
    elif results['SendInput_Relative']:
        print("  ✓ 相对移动可用，程序应该能正常工作")
    elif results['SendInput_Absolute']:
        print("  ✓ 绝对移动可用，程序应该能正常工作")
    elif results['SetCursorPos']:
        print("  ✓ SetCursorPos可用，程序应该能正常工作")
    
    print("\n" + "=" * 60)

if __name__ == "__main__":
    main()
