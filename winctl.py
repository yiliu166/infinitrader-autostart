# -*- coding: utf-8 -*-
"""InfiniTrader 自启动 v2 —— Win32 窗口 / 控件封装层。

只依赖标准库 ctypes，截图部分可选依赖 Pillow。

设计要点
--------
1. 全程 Per-Monitor-V2 DPI 感知，拿到的坐标一律是物理像素，
   本地 150% 缩放和云上 100% 缩放不会再出现坐标虚拟化偏移。
2. 窗口锚定一律走「进程 PID 反查顶层窗」，不用标题模糊匹配，
   避免误命中其它程序标题里含「无限易」的窗口。
3. 点击优先用 PostMessage 打到具体控件句柄的客户区坐标，
   不移动物理鼠标、不要求窗口置顶、不受遮挡影响。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from dataclasses import dataclass, field

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

# ---------------------------------------------------------------- 常量

WM_SETTEXT = 0x000C
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_CHAR = 0x0102
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
BM_CLICK = 0x00F5
BM_GETCHECK = 0x00F0
BM_SETCHECK = 0x00F1

MK_LBUTTON = 0x0001
EN_CHANGE = 0x0300

SW_RESTORE = 9
SW_SHOW = 5
SW_MAXIMIZE = 3

MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

VK_RETURN = 0x0D
VK_TAB = 0x09
VK_CONTROL = 0x11
VK_A = 0x41
VK_BACK = 0x08
VK_DELETE = 0x2E
VK_END = 0x23
VK_F1 = 0x70
VK_ESCAPE = 0x1B

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
INPUT_KEYBOARD = 1

GWL_STYLE = -16
ES_PASSWORD = 0x0020

_DPI_PER_MONITOR_AWARE_V2 = -4

# ---------------------------------------------------------------- 原型声明

WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.EnumChildWindows.argtypes = [wt.HWND, WNDENUMPROC, wt.LPARAM]
user32.EnumChildWindows.restype = wt.BOOL
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.ScreenToClient.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindow.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.IsZoomed.argtypes = [wt.HWND]
user32.GetParent.argtypes = [wt.HWND]
user32.GetParent.restype = wt.HWND
user32.GetDlgCtrlID.argtypes = [wt.HWND]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.PostMessageW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
user32.SendMessageW.argtypes = [wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM]
user32.SendMessageW.restype = wt.LPARAM
user32.SendMessageTimeoutW.argtypes = [
    wt.HWND, ctypes.c_uint, wt.WPARAM, wt.LPARAM,
    ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_ulong),
]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.mouse_event.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_void_p]
user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
user32.SetFocus.argtypes = [wt.HWND]
user32.SetFocus.restype = wt.HWND
user32.SendInput.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_int]
user32.SendInput.restype = ctypes.c_uint


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = (
        ("wVk", wt.WORD),
        ("wScan", wt.WORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    )


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = (
        ("dx", wt.LONG),
        ("dy", wt.LONG),
        ("mouseData", wt.DWORD),
        ("dwFlags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    )


class _INPUTUNION(ctypes.Union):
    _fields_ = (("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT))


class _INPUT(ctypes.Structure):
    _fields_ = (("type", wt.DWORD), ("union", _INPUTUNION))


def _make_lparam(x: int, y: int) -> int:
    """把客户区坐标打包成鼠标消息的 lParam。"""
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


# ---------------------------------------------------------------- DPI

def enable_dpi_awareness() -> str:
    """开启 Per-Monitor-V2 DPI 感知，返回实际生效的等级说明。

    必须在创建任何窗口 / 取任何坐标之前调用。不这么做的话，
    在 150% 缩放的机器上系统会把坐标按 1/1.5 虚拟化，
    导致同一份偏移在 100% 缩放的云服务器上完全对不上。
    """
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(_DPI_PER_MONITOR_AWARE_V2)):
            return "PerMonitorV2"
    except AttributeError:
        pass
    try:
        shcore = ctypes.WinDLL("shcore")
        if shcore.SetProcessDpiAwareness(2) == 0:
            return "PerMonitor"
    except Exception:
        pass
    try:
        if user32.SetProcessDPIAware():
            return "System"
    except Exception:
        pass
    return "None"


def get_dpi_scale(hwnd: int) -> float:
    """取窗口所在显示器的缩放比例，96 DPI 为 1.0。"""
    try:
        dpi = user32.GetDpiForWindow(wt.HWND(hwnd))
        if dpi:
            return dpi / 96.0
    except AttributeError:
        pass
    try:
        hdc = user32.GetDC(None)
        dpi = gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
        user32.ReleaseDC(None, hdc)
        if dpi:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0


# ---------------------------------------------------------------- 基础查询

def window_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(wt.HWND(hwnd), buf, 256)
    return buf.value


def window_text(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(wt.HWND(hwnd), buf, 512)
    return buf.value


def control_text(hwnd: int, timeout_ms: int = 1000) -> str:
    """用 WM_GETTEXT 读控件内容，跨进程且带超时，避免目标卡死时一起挂住。"""
    buf = ctypes.create_unicode_buffer(512)
    result = ctypes.c_ulong(0)
    ok = user32.SendMessageTimeoutW(
        wt.HWND(hwnd), WM_GETTEXT, 512, ctypes.cast(buf, wt.LPARAM),
        0x0002, timeout_ms, ctypes.byref(result),
    )
    return buf.value if ok else ""


def is_visible(hwnd: int) -> bool:
    return bool(user32.IsWindowVisible(wt.HWND(hwnd)))


def is_window(hwnd: int) -> bool:
    return bool(hwnd) and bool(user32.IsWindow(wt.HWND(hwnd)))


def is_minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(wt.HWND(hwnd)))


def is_maximized(hwnd: int) -> bool:
    return bool(user32.IsZoomed(wt.HWND(hwnd)))


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    """返回屏幕坐标 (left, top, width, height)。"""
    r = wt.RECT()
    user32.GetWindowRect(wt.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def client_size(hwnd: int) -> tuple[int, int]:
    r = wt.RECT()
    user32.GetClientRect(wt.HWND(hwnd), ctypes.byref(r))
    return r.right - r.left, r.bottom - r.top


def client_origin_on_screen(hwnd: int) -> tuple[int, int]:
    p = wt.POINT(0, 0)
    user32.ClientToScreen(wt.HWND(hwnd), ctypes.byref(p))
    return p.x, p.y


def point_on_screen(x: int, y: int) -> bool:
    """点是否落在虚拟屏幕内。多显示器时用整块虚拟屏幕，不只看主屏。"""
    left = user32.GetSystemMetrics(76)   # SM_XVIRTUALSCREEN
    top = user32.GetSystemMetrics(77)    # SM_YVIRTUALSCREEN
    width = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
    height = user32.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
    if width <= 0 or height <= 0:
        return True
    return left <= int(x) < left + width and top <= int(y) < top + height


def screen_to_client(hwnd: int, x: int, y: int) -> tuple[int, int]:
    p = wt.POINT(x, y)
    user32.ScreenToClient(wt.HWND(hwnd), ctypes.byref(p))
    return p.x, p.y


def pid_of_window(hwnd: int) -> int:
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(wt.HWND(hwnd), ctypes.byref(pid))
    return pid.value


def root_owner(hwnd: int) -> int:
    """取顶层祖先窗口。子控件要置前时必须置前它所属的顶层窗，而不是别的窗。"""
    root = user32.GetAncestor(wt.HWND(hwnd), 2)  # GA_ROOT
    return root if root else hwnd


def window_style(hwnd: int) -> int:
    try:
        user32.GetWindowLongPtrW.restype = ctypes.c_longlong
        return user32.GetWindowLongPtrW(wt.HWND(hwnd), GWL_STYLE) & 0xFFFFFFFF
    except AttributeError:
        return user32.GetWindowLongW(wt.HWND(hwnd), GWL_STYLE) & 0xFFFFFFFF


def is_password_edit(hwnd: int) -> bool:
    """靠 ES_PASSWORD 样式位认密码框，比按位置猜可靠。"""
    return bool(window_style(hwnd) & ES_PASSWORD)


def cursor_pos() -> tuple[int, int]:
    p = wt.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def key_pressed(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


# ---------------------------------------------------------------- 枚举

@dataclass
class Ctl:
    """一个真实 Win32 窗口 / 控件。"""

    hwnd: int
    cls: str
    text: str
    depth: int
    rect: tuple[int, int, int, int]
    ctrl_id: int
    visible: bool
    children: list["Ctl"] = field(default_factory=list)

    def describe(self) -> str:
        l, t, w, h = self.rect
        return (
            f"{'  ' * self.depth}{self.cls:<32} id={self.ctrl_id:<8} "
            f"{'vis' if self.visible else 'hid'} "
            f"rect=({l},{t}) {w}x{h}  hwnd={self.hwnd}  text={self.text!r}"
        )

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


def _make_ctl(hwnd: int, depth: int) -> Ctl:
    return Ctl(
        hwnd=hwnd,
        cls=window_class(hwnd),
        text=window_text(hwnd),
        depth=depth,
        rect=window_rect(hwnd),
        ctrl_id=user32.GetDlgCtrlID(wt.HWND(hwnd)),
        visible=is_visible(hwnd),
    )


def build_tree(hwnd: int, depth: int = 0, max_depth: int = 12) -> Ctl:
    """递归构建以 hwnd 为根的真实控件树。"""
    node = _make_ctl(hwnd, depth)
    if depth >= max_depth:
        return node

    kids: list[int] = []

    def _cb(child, _lparam):
        # EnumChildWindows 会递归到所有后代，这里只收直接子级自己再往下递归，
        # 保证树的层级关系是准的。
        if user32.GetParent(wt.HWND(child)) == hwnd:
            kids.append(child)
        return True

    user32.EnumChildWindows(wt.HWND(hwnd), WNDENUMPROC(_cb), 0)
    for k in kids:
        node.children.append(build_tree(k, depth + 1, max_depth))
    return node


def dump_tree(hwnd: int, title: str = "") -> str:
    """把控件树渲染成可读文本，用于日志留证。"""
    if not is_window(hwnd):
        return f"--- {title} hwnd={hwnd} 已失效 ---\n"
    root = build_tree(hwnd)
    lines = [f"--- {title} hwnd={hwnd} class={root.cls} text={root.text!r} ---"]
    lines.extend(n.describe() for n in root.walk())
    lines.append(f"--- 共 {sum(1 for _ in root.walk())} 个节点 ---")
    return "\n".join(lines) + "\n"


def top_windows_of_pid(pid: int, visible_only: bool = True) -> list[Ctl]:
    """按 PID 反查顶层窗口。比标题匹配可靠得多。"""
    found: list[int] = []

    def _cb(hwnd, _lparam):
        if pid_of_window(hwnd) == pid:
            if not visible_only or is_visible(hwnd):
                found.append(hwnd)
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return [_make_ctl(h, 0) for h in found]


def find_in_tree(root_hwnd: int, cls_contains: str = "", text_contains: str = "",
                 visible_only: bool = True) -> list[Ctl]:
    """在控件树里按类名 / 文本子串查找，全部小写不敏感匹配。"""
    if not is_window(root_hwnd):
        return []
    cls_k = cls_contains.lower()
    txt_k = text_contains.lower()
    hits = []
    for node in build_tree(root_hwnd).walk():
        if node.hwnd == root_hwnd:
            continue
        if visible_only and not node.visible:
            continue
        if cls_k and cls_k not in node.cls.lower():
            continue
        if txt_k and txt_k not in node.text.lower():
            continue
        hits.append(node)
    return hits


# ---------------------------------------------------------------- 点击 / 输入

def post_click(hwnd: int, cx: int, cy: int, double: bool = False,
               settle_ms: int = 60) -> bool:
    """把左键点击 PostMessage 给指定句柄，坐标是该句柄的客户区坐标。

    先补一条 WM_MOUSEMOVE，很多自绘控件靠它更新 hover 态后才认后续按下。
    全程不动物理鼠标，也不要求窗口在前台。
    """
    if not is_window(hwnd):
        return False
    lp = _make_lparam(cx, cy)
    user32.PostMessageW(wt.HWND(hwnd), WM_MOUSEMOVE, 0, lp)
    time.sleep(settle_ms / 1000.0)
    user32.PostMessageW(wt.HWND(hwnd), WM_LBUTTONDOWN, MK_LBUTTON, lp)
    time.sleep(settle_ms / 1000.0)
    user32.PostMessageW(wt.HWND(hwnd), WM_LBUTTONUP, 0, lp)
    if double:
        time.sleep(settle_ms / 1000.0)
        user32.PostMessageW(wt.HWND(hwnd), WM_LBUTTONDBLCLK, MK_LBUTTON, lp)
        user32.PostMessageW(wt.HWND(hwnd), WM_LBUTTONUP, 0, lp)
    return True


def bm_click(hwnd: int) -> bool:
    """标准按钮控件：直接发 BM_CLICK，零坐标。"""
    if not is_window(hwnd):
        return False
    user32.PostMessageW(wt.HWND(hwnd), BM_CLICK, 0, 0)
    return True


def physical_click(sx: int, sy: int, settle_ms: int = 80) -> bool:
    """兜底：真实移动光标并点击。只在前两级都验证失败时才用。"""
    user32.SetCursorPos(int(sx), int(sy))
    time.sleep(settle_ms / 1000.0)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
    time.sleep(settle_ms / 1000.0)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
    return True


def set_control_text(hwnd: int, text: str, notify_parent: bool = True) -> bool:
    """WM_SETTEXT 写入控件内容。

    WM_SETTEXT 不会触发 EN_CHANGE，有些对话框靠这个通知才认为「用户输入过」，
    所以默认补发一条 WM_COMMAND/EN_CHANGE 给父窗。
    """
    if not is_window(hwnd):
        return False
    buf = ctypes.create_unicode_buffer(text)
    result = ctypes.c_ulong(0)
    ok = user32.SendMessageTimeoutW(
        wt.HWND(hwnd), WM_SETTEXT, 0, ctypes.cast(buf, wt.LPARAM),
        0x0002, 2000, ctypes.byref(result),
    )
    if ok and notify_parent:
        parent = user32.GetParent(wt.HWND(hwnd))
        if parent:
            ctrl_id = user32.GetDlgCtrlID(wt.HWND(hwnd))
            wparam = ((EN_CHANGE & 0xFFFF) << 16) | (ctrl_id & 0xFFFF)
            user32.PostMessageW(wt.HWND(parent), WM_COMMAND, wparam, hwnd)
    return bool(ok)


def send_chars(hwnd: int, text: str, gap_ms: int = 40) -> bool:
    """逐字符 WM_CHAR 发给控件，会自然产生 EN_CHANGE，兼容性比 WM_SETTEXT 好。"""
    if not is_window(hwnd):
        return False
    for ch in text:
        user32.PostMessageW(wt.HWND(hwnd), WM_CHAR, ord(ch), 1)
        time.sleep(gap_ms / 1000.0)
    return True


def send_vkey(hwnd: int, vk: int, gap_ms: int = 40) -> bool:
    if not is_window(hwnd):
        return False
    user32.PostMessageW(wt.HWND(hwnd), WM_KEYDOWN, vk, 1)
    time.sleep(gap_ms / 1000.0)
    user32.PostMessageW(wt.HWND(hwnd), WM_KEYUP, vk, 0xC0000001)
    return True


def post_clear_field(hwnd: int, max_len: int = 32, gap_ms: int = 15) -> bool:
    """用 End + 连续退格清空当前焦点所在的输入框。

    PostMessage 带不了 Ctrl 的按下状态，Ctrl+A 全选那套在跨进程时不可靠，
    退格是最稳的清空方式，而且不会误伤别的控件。
    """
    if not is_window(hwnd):
        return False
    send_vkey(hwnd, VK_END, gap_ms)
    for _ in range(max_len):
        user32.PostMessageW(wt.HWND(hwnd), WM_KEYDOWN, VK_BACK, 1)
        user32.PostMessageW(wt.HWND(hwnd), WM_KEYUP, VK_BACK, 0xC0000001)
        time.sleep(gap_ms / 1000.0)
    return True


def _send_input(inp: _INPUT) -> None:
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


def send_vk_input(vk: int, gap_ms: int = 40) -> None:
    """发给前台窗口的真实按键，自绘控件收不到 PostMessage 时用这个。"""
    down = _INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(
        ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=None)))
    up = _INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(
        ki=_KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)))
    _send_input(down)
    time.sleep(gap_ms / 1000.0)
    _send_input(up)


def send_unicode_input(text: str, gap_ms: int = 30) -> None:
    """SendInput 逐字输入，走系统焦点，不依赖目标是否有 Edit 句柄。"""
    for ch in text:
        code = ord(ch)
        down = _INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(
            ki=_KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=None)))
        up = _INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(
            ki=_KEYBDINPUT(wVk=0, wScan=code,
                           dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)))
        _send_input(down)
        _send_input(up)
        time.sleep(gap_ms / 1000.0)


def select_all_and_type(text: str) -> None:
    """Ctrl+A 清空当前焦点框，再输入。"""
    down_ctrl = _INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(
        ki=_KEYBDINPUT(wVk=VK_CONTROL, wScan=0, dwFlags=0, time=0, dwExtraInfo=None)))
    up_ctrl = _INPUT(type=INPUT_KEYBOARD, union=_INPUTUNION(
        ki=_KEYBDINPUT(wVk=VK_CONTROL, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)))
    _send_input(down_ctrl)
    send_vk_input(VK_A, gap_ms=20)
    _send_input(up_ctrl)
    time.sleep(0.08)
    send_unicode_input(text)


def focus_control(hwnd: int) -> bool:
    """跨线程 SetFocus 需要先 AttachThreadInput，否则无效。"""
    target_tid = user32.GetWindowThreadProcessId(wt.HWND(hwnd), None)
    cur_tid = kernel32.GetCurrentThreadId()
    attached = user32.AttachThreadInput(cur_tid, target_tid, True)
    try:
        user32.SetFocus(wt.HWND(hwnd))
        return True
    finally:
        if attached:
            user32.AttachThreadInput(cur_tid, target_tid, False)


# ---------------------------------------------------------------- 窗口状态

def ensure_restored_and_maximized(hwnd: int) -> bool:
    """确保主窗不是最小化，并处于最大化。

    只在窗口最小化时才 Restore。对已最大化的窗口调 SW_RESTORE 会「退出最大化」，
    这正是旧脚本登录后坐标全偏的原因。
    """
    if not is_window(hwnd):
        return False
    if is_minimized(hwnd):
        user32.ShowWindow(wt.HWND(hwnd), SW_RESTORE)
        time.sleep(0.6)
    if not is_maximized(hwnd):
        user32.ShowWindow(wt.HWND(hwnd), SW_MAXIMIZE)
        time.sleep(0.6)
    return is_maximized(hwnd)


def bring_to_front(hwnd: int) -> bool:
    """尽量置前，失败也不影响 PostMessage 路径，所以不当作硬性条件。"""
    if not is_window(hwnd):
        return False
    if is_minimized(hwnd):
        user32.ShowWindow(wt.HWND(hwnd), SW_RESTORE)
        time.sleep(0.4)
    user32.SetForegroundWindow(wt.HWND(hwnd))
    return user32.GetForegroundWindow() == hwnd


# ---------------------------------------------------------------- 进程

TH32CS_SNAPPROCESS = 0x00000002


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wt.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def find_pids(exe_name: str) -> list[int]:
    """按映像名查 PID，不用外挂 tasklist。"""
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == -1:
        return []
    pids = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile.lower() == exe_name.lower():
                pids.append(entry.th32ProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return pids


def kill_pid(pid: int) -> bool:
    handle = kernel32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
    if not handle:
        return False
    try:
        return bool(kernel32.TerminateProcess(handle, 1))
    finally:
        kernel32.CloseHandle(handle)


# ---------------------------------------------------------------- 截图

def screenshot(path: str) -> bool:
    """整个虚拟桌面截图，失败只返回 False，不打断主流程。"""
    try:
        from PIL import ImageGrab

        img = ImageGrab.grab(all_screens=True)
        img.save(path)
        return True
    except Exception:
        return False
