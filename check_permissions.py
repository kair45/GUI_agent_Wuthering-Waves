#!/usr/bin/env python3
"""
权限检查工具
检查当前程序是否以管理员权限运行，以及游戏进程的权限状态
"""
import ctypes
import sys
import psutil

def is_admin():
    """检查当前进程是否以管理员权限运行"""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

def find_game_processes():
    """查找游戏相关进程"""
    game_keywords = ["鸣潮", "wuthering", "client", "game"]
    processes = []
    
    for proc in psutil.process_iter(['pid', 'name', 'username']):
        try:
            name = proc.info['name'].lower()
            for keyword in game_keywords:
                if keyword in name:
                    processes.append(proc.info)
                    break
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    
    return processes

def check_process_elevation(pid):
    """检查进程是否以管理员权限运行（需要管理员权限才能准确检测）"""
    try:
        PROCESS_QUERY_INFORMATION = 0x0400
        handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_INFORMATION, False, pid)
        
        if handle:
            # 尝试获取进程令牌
            token_handle = ctypes.wintypes.HANDLE()
            TOKEN_QUERY = 0x0008
            
            if ctypes.windll.advapi32.OpenProcessToken(handle, TOKEN_QUERY, ctypes.byref(token_handle)):
                elevation = ctypes.wintypes.DWORD()
                TOKEN_ELEVATION = 20
                size = ctypes.wintypes.DWORD()
                
                result = ctypes.windll.advapi32.GetTokenInformation(
                    token_handle,
                    TOKEN_ELEVATION,
                    ctypes.byref(elevation),
                    ctypes.sizeof(elevation),
                    ctypes.byref(size)
                )
                
                ctypes.windll.kernel32.CloseHandle(token_handle)
                ctypes.windll.kernel32.CloseHandle(handle)
                
                if result:
                    return bool(elevation.value)
            
            ctypes.windll.kernel32.CloseHandle(handle)
    except Exception as e:
        pass
    
    return None  # 无法确定

def main():
    print("=" * 70)
    print("权限检查工具")
    print("=" * 70)
    
    # 检查当前程序权限
    current_is_admin = is_admin()
    print(f"\n当前程序状态:")
    if current_is_admin:
        print("  ✓ 以管理员权限运行")
    else:
        print("  ✗ 以普通权限运行")
        print("  ⚠ 可能无法控制以管理员权限运行的程序")
    
    # 查找游戏进程
    print(f"\n正在查找游戏进程...")
    game_procs = find_game_processes()
    
    if not game_procs:
        print("  未找到游戏进程")
        print("  提示: 请先启动游戏再运行此工具")
    else:
        print(f"  找到 {len(game_procs)} 个相关进程:")
        print()
        
        for proc in game_procs:
            pid = proc['pid']
            name = proc['name']
            user = proc.get('username', '?')
            
            print(f"  进程: {name} (PID: {pid})")
            print(f"    用户: {user}")
            
            # 检查进程权限
            is_elevated = check_process_elevation(pid)
            if is_elevated is None:
                if current_is_admin:
                    print(f"    权限: 无法确定")
                else:
                    print(f"    权限: 无法确定（需要管理员权限才能检测）")
            elif is_elevated:
                print(f"    权限: ✓ 管理员")
            else:
                print(f"    权限: ✗ 普通用户")
            print()
    
    # 诊断结果
    print("=" * 70)
    print("诊断结果")
    print("=" * 70)
    
    if not game_procs:
        print("\n⚠ 未检测到游戏进程")
        print("\n建议:")
        print("  1. 启动游戏")
        print("  2. 重新运行此工具")
    else:
        # 检查是否有权限不匹配的情况
        game_elevated_states = [check_process_elevation(p['pid']) for p in game_procs]
        
        if None in game_elevated_states and not current_is_admin:
            print("\n⚠ 权限检测受限")
            print("\n原因:")
            print("  当前程序以普通权限运行，无法准确检测游戏进程权限")
            print("\n建议:")
            print("  以管理员权限运行此工具以获得准确的诊断结果:")
            print("  1. 右键点击 PowerShell")
            print("  2. 选择'以管理员身份运行'")
            print("  3. cd 到程序目录")
            print("  4. 运行: python check_permissions.py")
        
        elif True in game_elevated_states and not current_is_admin:
            print("\n❌ 权限不匹配！")
            print("\n问题:")
            print("  游戏以管理员权限运行")
            print("  但程序以普通权限运行")
            print("\n影响:")
            print("  Windows 安全机制(UIPI)会阻止低权限进程向高权限进程发送输入")
            print("  这就是鼠标无法移动的原因！")
            print("\n解决方案:")
            print("  方案1（推荐）: 以管理员权限运行程序")
            print("    - 右键 main.py 的快捷方式")
            print("    - 属性 → 高级 → 勾选'用管理员身份运行'")
            print("\n  方案2: 以普通权限运行游戏")
            print("    - 右键游戏启动器")
            print("    - 属性 → 兼容性 → 取消勾选'以管理员身份运行'")
            print("    - 重启游戏")
        
        elif current_is_admin and all(s is not None and not s for s in game_elevated_states):
            print("\n⚠ 权限等级不匹配")
            print("\n状态:")
            print("  程序以管理员权限运行")
            print("  游戏以普通权限运行")
            print("\n说明:")
            print("  这种情况通常没有问题，程序应该能正常工作")
            print("  如果仍然无法控制鼠标，可能是其他原因（如安全软件）")
        
        elif current_is_admin and True in game_elevated_states:
            print("\n✓ 权限匹配")
            print("\n状态:")
            print("  程序和游戏都以管理员权限运行")
            print("\n说明:")
            print("  权限方面没有问题")
            print("  如果鼠标仍然无法移动，可能原因:")
            print("    - 安全软件拦截")
            print("    - 游戏反作弊系统")
            print("    - 系统安全策略")
            print("\n建议:")
            print("  1. 运行 diagnose_mouse.py 测试鼠标移动是否可用")
            print("  2. 临时关闭安全软件测试")
            print("  3. 查看 MOUSE_BLOCKED_FIX.md 获取更多解决方案")
        
        else:
            print("\n✓ 权限等级一致")
            print("\n状态:")
            print("  程序和游戏都以普通权限运行")
            print("\n说明:")
            print("  权限方面没有问题")
            print("  如果鼠标仍然无法移动，可能是其他原因")
            print("\n建议:")
            print("  运行 diagnose_mouse.py 测试鼠标控制是否可用")
    
    print("\n" + "=" * 70)
    print("\n下一步:")
    print("  1. 根据上述建议修复权限问题")
    print("  2. 运行 diagnose_mouse.py 测试鼠标移动")
    print("  3. 如果仍有问题，查看 MOUSE_BLOCKED_FIX.md")
    print("\n" + "=" * 70)

if __name__ == "__main__":
    main()
