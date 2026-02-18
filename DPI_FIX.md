# 🖥️ DPI 缩放问题解决方案

## 问题现象

鼠标移动到了错误的位置，坐标"刚好只有一半"：

```
VLM 返回: (710, 580)
实际应该: (1420, 1160) ≈ (710, 580) × 2
```

这是典型的 **DPI 缩放问题**！

## 根本原因

Windows 高DPI显示器（如 4K、2K）通常会设置**显示缩放**来让界面更大更清晰：

| 设置路径 | 值 |
|---------|---|
| Windows 设置 → 显示 → 缩放 | 150%, 200%, 等 |

### 技术细节

Windows 有两套坐标系统：

1. **逻辑像素（DIP）**：应用程序看到的坐标，考虑了缩放
2. **物理像素**：屏幕实际的像素

**示例（200% 缩放）：**

| 项目 | 逻辑像素 | 物理像素 |
|------|---------|---------|
| 屏幕分辨率 | 1280x800 | 2560x1600 |
| 截图尺寸 | 1280x800 | 1280x800 或 2560x1600（取决于DPI感知） |
| 鼠标坐标API | 1280x800 | 2560x1600（取决于DPI感知） |

如果程序不是 **DPI 感知**的：
- 截图获得 1280x800 的图像
- VLM 分析返回 (710, 580)（基于 1280x800）
- 鼠标 API 需要 (1420, 1160)（基于 2560x1600）
- **结果：点击位置错误！**

## 解决方案

### 已自动修复 ✅

程序已经自动实现了以下修复：

#### 1. **设置 DPI 感知**

程序启动时会自动设置为 DPI 感知：

```python
# 尝试顺序：
1. Per-Monitor DPI Aware V2 (Windows 10 1703+) - 最佳
2. Per-Monitor DPI Aware (Windows 8.1+)
3. System DPI Aware (Windows Vista+)
```

**效果：** 所有 Windows API（包括截图和鼠标）使用统一的物理像素坐标。

#### 2. **自动 DPI 补偿**

即使 DPI 感知设置失败，程序会自动计算缩放比例并补偿：

```python
scale_x = 屏幕物理宽度 / 截图宽度
scale_y = 屏幕物理高度 / 截图高度

屏幕坐标 = 图内坐标 × 缩放比例 + 窗口偏移
```

**示例（200% 缩放）：**
```
截图尺寸: 1280x800
屏幕尺寸: 2560x1600
缩放比例: 2.0x

VLM 坐标: (710, 580)
补偿后: (710, 580) × 2.0 = (1420, 1160) ✓
```

### 验证修复

重启程序后，查看日志：

#### 成功设置 DPI 感知

```
DPI感知: 已设置为 Per-Monitor V2
截图测试: 实际尺寸=2560x1600 | 屏幕分辨率=2560x1600
```

**说明：** 截图和屏幕尺寸一致，使用物理像素，无需额外补偿。

#### 检测到 DPI 缩放

```
DPI感知: 无法设置DPI感知: ...
截图测试: 实际尺寸=1280x800 | 屏幕分辨率=2560x1600
检测到DPI缩放: X=2.00x, Y=2.00x (截图:1280x800 vs 屏幕:2560x1600)
这可能导致坐标偏移，程序会自动补偿
```

**说明：** 程序检测到了缩放，会自动进行补偿。

#### 坐标转换日志

```
[坐标转换] 全屏+DPI: 图内(710,580) × 缩放(2.00,2.00) = 屏幕(1420,1160)
[DPI补偿] 截图尺寸(1280x800) → 屏幕尺寸(2560x1600), 缩放比例: 2.00x
```

**说明：** 坐标已自动补偿。

## 手动检查 DPI 设置

### 检查系统 DPI 缩放

**Windows 11/10:**

1. 右键桌面 → "显示设置"
2. 查看"缩放"选项
3. 记录当前值（如 150%, 200%）

**PowerShell 命令：**

```powershell
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public class Display {
    [DllImport("user32.dll")] public static extern int GetSystemMetrics(int nIndex);
    [DllImport("gdi32.dll")] public static extern int GetDeviceCaps(IntPtr hdc, int nIndex);
}
"@

$screenW = [Display]::GetSystemMetrics(0)
$screenH = [Display]::GetSystemMetrics(1)
Write-Host "屏幕分辨率: ${screenW}x${screenH}"
```

### 检查程序 DPI 感知状态

创建 `check_dpi.py`：

```python
import ctypes

def check_dpi_awareness():
    try:
        # 获取当前进程的 DPI 感知状态
        awareness = ctypes.c_int()
        ctypes.windll.shcore.GetProcessDpiAwareness(0, ctypes.byref(awareness))
        
        states = {
            0: "PROCESS_DPI_UNAWARE (不感知)",
            1: "PROCESS_SYSTEM_DPI_AWARE (系统DPI)",
            2: "PROCESS_PER_MONITOR_DPI_AWARE (每显示器DPI)"
        }
        
        print(f"当前DPI感知状态: {states.get(awareness.value, '未知')}")
        return awareness.value
    except Exception as e:
        print(f"无法获取DPI感知状态: {e}")
        return None

def get_screen_info():
    screen_w = ctypes.windll.user32.GetSystemMetrics(0)
    screen_h = ctypes.windll.user32.GetSystemMetrics(1)
    print(f"屏幕分辨率: {screen_w}x{screen_h}")
    
    # 获取 DPI
    try:
        hdc = ctypes.windll.user32.GetDC(0)
        dpi_x = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
        dpi_y = ctypes.windll.gdi32.GetDeviceCaps(hdc, 90)  # LOGPIXELSY
        ctypes.windll.user32.ReleaseDC(0, hdc)
        
        scale_x = dpi_x / 96  # 96 DPI = 100%
        scale_y = dpi_y / 96
        
        print(f"DPI: {dpi_x}x{dpi_y}")
        print(f"缩放比例: {scale_x:.2f}x (X) / {scale_y:.2f}x (Y)")
        print(f"缩放百分比: {scale_x*100:.0f}%")
    except Exception as e:
        print(f"无法获取DPI: {e}")

if __name__ == "__main__":
    print("=" * 50)
    print("DPI 信息检查")
    print("=" * 50)
    check_dpi_awareness()
    print()
    get_screen_info()
    print("=" * 50)
```

## 常见问题

### Q1: 为什么有时候准确，有时候不准？

A: 可能原因：
1. 窗口在不同显示器上（多显示器且DPI不同）
2. 游戏在不同分辨率模式下运行
3. 程序重启后 DPI 感知状态改变

### Q2: 坐标补偿不是 2.0x，而是 1.5x 或其他值？

A: 这取决于你的 Windows 缩放设置：
- 100% = 1.0x
- 125% = 1.25x
- 150% = 1.5x
- 175% = 1.75x
- 200% = 2.0x

### Q3: 日志显示"无法设置DPI感知"怎么办？

A: 程序会自动使用 DPI 补偿，通常不影响使用。但如果坐标仍然不准：

1. 以管理员权限运行（某些 DPI API 需要权限）
2. 检查是否有其他程序占用了 DPI 感知设置

### Q4: 多显示器环境下怎么办？

A: 确保游戏窗口在**主显示器**上，或者：
1. 将游戏所在显示器设置为主显示器
2. 确保所有显示器使用相同的缩放比例

## 降级方案

如果自动补偿仍然不准确，可以手动禁用DPI缩放：

### 方案 1：修改 Windows 缩放设置

1. 右键桌面 → 显示设置
2. 将缩放改为 100%
3. 重启程序

⚠️ 注意：这会让整个系统界面变小。

### 方案 2：禁用程序 DPI 缩放

1. 右键 `python.exe` 或程序快捷方式
2. 属性 → 兼容性
3. 勾选"替代高 DPI 缩放行为"
4. 选择"应用程序"
5. 确定并重启程序

### 方案 3：将游戏改为窗口模式

某些全屏模式会绕过 DPI 设置：

1. 进入游戏设置
2. 显示 → 窗口模式
3. 选择"无边框窗口"

## 测试脚本

创建 `test_coordinates.py` 来测试坐标是否准确：

```python
import ctypes
import time

def get_cursor_pos():
    point = ctypes.wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y

print("请手动移动鼠标到游戏中的某个按钮")
print("按 Enter 记录坐标...")
input()
x, y = get_cursor_pos()
print(f"\n实际坐标: ({x}, {y})")
print(f"\n如果程序日志中的坐标是: ({x//2}, {y//2})")
print(f"则说明有 2.0x DPI 缩放")
```

## 验证清单

- [ ] 重启程序，查看是否有 "DPI感知" 日志
- [ ] 查看 "截图测试" 日志中的尺寸对比
- [ ] 查看点击时的 "[坐标转换]" 日志
- [ ] 测试点击是否准确
- [ ] 如果不准，运行 `check_dpi.py` 查看详细信息

## 需要帮助？

如果坐标仍然不准确，请提供：

1. 程序启动时的完整日志（包括 DPI 相关）
2. 点击时的坐标转换日志
3. `check_dpi.py` 的输出
4. Windows 显示设置中的缩放值
5. 是否使用多显示器

---

**快速测试：**

```bash
# 1. 重启程序，查看 DPI 相关日志
python main.py

# 2. 查看启动日志中是否有：
#    "DPI感知: 已设置为..."
#    "截图测试: 实际尺寸=..."

# 3. 测试点击，查看坐标转换日志
#    "[坐标转换] ...× 缩放(X.XX,X.XX)..."
```
