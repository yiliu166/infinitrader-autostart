# -*- coding: utf-8 -*-
"""InfiniTrader 定时自启动 v2 —— 句柄驱动版。

流程：清残留进程 → 启动 autoupdate.exe → 等窗 → 登录 → 等 PythonGO 面板就绪
      → 实例管理 → 弹窗全选 → 加载 → 运行。

每一次点击都走三级回退：
  L1 真实控件句柄（BM_CLICK / WM_SETTEXT），零坐标；
  L2 PostMessage 打到宿主句柄的客户区相对坐标，不动物理鼠标、不要求置顶；
  L3 真实光标点击兜底，仅在前两级都校验失败时启用。
每一步都用状态变化来校验，不靠固定 sleep。

用法：
  python infini_launcher.py              完整启动流程
  python infini_launcher.py --probe      只探测已运行实例并 dump 控件树
  python infini_launcher.py --calibrate  交互式校准偏移并写回 config.json
  python infini_launcher.py --no-launch  跳过启动，直接对已运行实例跑后续步骤
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import winctl as W  # noqa: E402

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
LOG_DIR = os.path.join(BASE_DIR, "logs")
SUMMARY_LOG = os.path.join(BASE_DIR, "auto_start_v2.log")

PROC_NAME = "InfiniTrader.exe"
PANEL_CLASS = "CDockWnd"
PANEL_TEXT = "PythonGO"
ERROR_DIALOG_CLASS = "CTIPDLG"
LOGIN_DIALOG_CLASS = "CLOGINDLG"  # 登录窗真实类名，比宽度判断可靠
LOGIN_DESIGN_WIDTH = 640  # 登录窗 96 DPI 基准宽度
LOGIN_DESIGN_HEIGHT = 400
SETTLEMENT_KEYWORDS = ("结算", "结算单", "确认单", "对账单")
SETTLEMENT_CLASSES = ("SETTLEMENT", "CONFIRMVIEW")  # 云上实盘的结算单类名是 CSETTLEMENTVIEW
MAINFRAME_CLASSES = ("MAINFRAME", "MAINWND")
# 结算单「确定」的默认位置。自绘窗口没有原生按钮，只能按几何位置点。
# 数值按云上实盘 1545x945 的结算单量出来：确定在右下角，约 93.5% 宽、95% 高。
SETTLEMENT_CONFIRM_RATIO = [0.935, 0.95]
SETTLEMENT_CONFIRM_MARGIN = [100, 48]  # 备用：距窗口右边界 / 下边界的像素

EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_LAUNCH = 2
EXIT_NO_WINDOW = 3
EXIT_ERROR_DIALOG = 4
EXIT_LOGIN = 5
EXIT_NO_PANEL = 6
EXIT_NO_POPUP = 7
EXIT_LOAD = 8
EXIT_RUN = 9
EXIT_UNEXPECTED = 10
EXIT_SKIP_WEEKEND = 11

EXIT_MEANING = {
    EXIT_OK: "全部完成",
    EXIT_CONFIG: "配置或路径错误",
    EXIT_LAUNCH: "启动 autoupdate.exe 失败",
    EXIT_NO_WINDOW: "超时未等到 InfiniTrader 窗口",
    EXIT_ERROR_DIALOG: "软件弹出错误对话框",
    EXIT_LOGIN: "登录失败",
    EXIT_NO_PANEL: "未找到 PythonGO 面板",
    EXIT_NO_POPUP: "实例管理弹窗未出现",
    EXIT_LOAD: "加载实例未完成",
    EXIT_RUN: "点击运行失败",
    EXIT_UNEXPECTED: "未预期的异常",
    EXIT_SKIP_WEEKEND: "周末跳过",
}


class StepFailed(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- 日志

class Log:
    # 带 BOM 写：不然记事本、PowerShell、各种编辑器会把中文按 GBK 猜错成乱码
    ENCODING = "utf-8-sig"

    def __init__(self, run_id: str):
        os.makedirs(LOG_DIR, exist_ok=True)
        self.run_id = run_id
        self.path = os.path.join(LOG_DIR, f"run_{run_id}.log")
        self._fh = open(self.path, "a", encoding=self.ENCODING)

    def __call__(self, msg: str, level: str = "INFO") -> None:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  [{level}] {msg}"
        self._fh.write(line + "\n")
        self._fh.flush()
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            print(line.encode("gbk", "replace").decode("gbk"), flush=True)

    def raw(self, text: str) -> None:
        """整段写入（控件树 dump），不加时间戳前缀。"""
        self._fh.write(text + "\n")
        self._fh.flush()

    def section(self, title: str) -> None:
        self(f"{'=' * 20} {title} {'=' * 20}")

    def summary(self, msg: str) -> None:
        # 汇总日志是跨次追加的，BOM 只在文件第一次创建时写一次
        encoding = self.ENCODING if not os.path.exists(SUMMARY_LOG) else "utf-8"
        with open(SUMMARY_LOG, "a", encoding=encoding) as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  run={self.run_id}  {msg}\n")

    def close(self) -> None:
        self._fh.close()


def prune_logs(keep_runs: int) -> None:
    if not os.path.isdir(LOG_DIR) or keep_runs <= 0:
        return
    runs = sorted(f for f in os.listdir(LOG_DIR) if f.startswith("run_") and f.endswith(".log"))
    for stale in runs[:-keep_runs]:
        stamp = stale[4:-4]
        for name in os.listdir(LOG_DIR):
            if stamp in name:
                try:
                    os.remove(os.path.join(LOG_DIR, name))
                except OSError:
                    pass


# ---------------------------------------------------------------- 工具

def wait_until(predicate, timeout: float, interval: float = 0.4):
    """轮询直到 predicate 返回真值，返回该值；超时返回 None。"""
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            return None
        time.sleep(interval)


def is_weekend(now: datetime | None = None) -> bool:
    """周六、周日返回 True（weekday: 0=周一 … 5=周六 6=周日）。"""
    dt = now or datetime.now()
    return dt.weekday() >= 5


def should_skip_weekends(cfg: dict, force: bool = False) -> bool:
    if force:
        return False
    return bool(cfg.get("skip_weekends", True)) and is_weekend()


def guess_exe_path() -> str | None:
    """按常见安装位置自动探测 autoupdate.exe（与 v2 放在哪层子目录无关）。"""
    candidates: list[str] = []
    here = BASE_DIR
    for _ in range(6):
        parent = os.path.dirname(here)
        if parent == here:
            break
        candidates.append(os.path.join(parent, "autoupdate.exe"))
        here = parent
    candidates.extend([
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                     "InfiniTrader_WxyAllProgramBetaX64", "autoupdate.exe"),
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     "InfiniTrader_WxyAllProgramBetaX64", "autoupdate.exe"),
        r"D:\InfiniTrader_WxyAllProgramBetaX64\autoupdate.exe",
        os.path.join(os.environ.get("APPDATA", ""),
                     "InfiniTrader_WxyAllProgramBetaX64", "autoupdate.exe"),
    ])
    seen: set[str] = set()
    for path in candidates:
        if not path or path in seen:
            continue
        seen.add(path)
        if os.path.isfile(path):
            return path
    return None


def load_config() -> dict:
    if not os.path.isfile(CONFIG_PATH):
        example = os.path.join(BASE_DIR, "config.example.json")
        hint = f"可复制 {example} 为 config.json" if os.path.isfile(example) else ""
        raise StepFailed(EXIT_CONFIG, f"找不到配置文件 {CONFIG_PATH}。{hint}")
    # utf-8-sig：容忍编辑器保存时加上的 BOM，否则 json 解析会直接报错
    with open(CONFIG_PATH, encoding="utf-8-sig") as fh:
        cfg = json.load(fh)
    exe = cfg.get("exe_path", "")
    if not exe or not os.path.isfile(exe):
        guessed = guess_exe_path()
        if guessed:
            cfg["exe_path"] = guessed
    return cfg


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


# ---------------------------------------------------------------- 主控

class Launcher:
    def __init__(self, cfg: dict, log: Log):
        self.cfg = cfg
        self.log = log
        self.timeouts = cfg.get("timeouts", {})
        self.pid = 0
        self.main_hwnd = 0
        self.panel_hwnd = 0
        self.settlement_done = False
        self.settlements_confirmed = 0
        self._settlement_ignore_hwnd = 0
        self._settlement_ignore_until = 0.0

    def t(self, key: str, default: float) -> float:
        return float(self.timeouts.get(key, default))

    def settlement_count(self) -> int:
        """登录后要确认几张结算单。单账户是 1，两个期货账户的那台配 2。"""
        try:
            count = int(self.cfg.get("settlement_count", 1))
        except (TypeError, ValueError):
            count = 1
        return max(1, count)

    def trader_pids(self) -> list[int]:
        """全部 InfiniTrader 进程。已经锚定的 PID 放前面。

        云上登录成功后，登录窗那一个进程经常只剩下隐藏的消息窗，
        真正的主界面在后起来的另一个 InfiniTrader.exe 里。只盯第一个 PID 会把
        已经登录成功误判成密码没写进去（2026-10-09 云上就是这样）。
        """
        found = W.find_pids(PROC_NAME)
        if self.pid and self.pid in found:
            return [self.pid] + [p for p in found if p != self.pid]
        return found

    def note_pid(self, pid: int, reason: str) -> None:
        if not pid or pid == self.pid:
            return
        if self.pid:
            self.log(f"界面进程从 PID {self.pid} 切到 PID {pid}（{reason}）")
        self.pid = pid

    # ------------------------------------------------------------ 探测

    def dump(self, hwnd: int, title: str) -> None:
        """把控件树写进本次运行日志，失败复盘时不用再复现现场。"""
        try:
            self.log.raw(W.dump_tree(hwnd, title))
        except Exception as exc:
            self.log(f"dump 控件树失败 [{title}]: {exc}", "WARN")

    def dump_top_windows(self, title: str) -> None:
        pids = self.trader_pids()
        if not pids:
            self.log.raw(f"--- {title}：没有 {PROC_NAME} 进程 ---\n")
            return
        chunks = []
        for pid in pids:
            lines = [f"--- {title}：PID {pid} 的顶层窗口 ---"]
            wins = W.top_windows_of_pid(pid, visible_only=False)
            if not wins:
                lines.append("(无顶层窗口)")
            else:
                lines.extend(ctl.describe() for ctl in wins)
            chunks.append("\n".join(lines))
        self.log.raw("\n\n".join(chunks) + "\n")

    def snap(self, tag: str) -> None:
        path = os.path.join(LOG_DIR, f"shot_{self.log.run_id}_{tag}.png")
        if W.screenshot(path):
            self.log(f"已存现场截图 {path}")
        else:
            self.log("截图失败（可能缺 Pillow 或处于无桌面会话）", "WARN")

    def check_error_dialog(self) -> None:
        """软件自己弹错误框时立刻失败，别再往下点一堆无效操作。

        实盘登录后的结算单有时也是 CTIPDLG，标题带「结算」，不当错误。
        """
        for pid in self.trader_pids():
            for ctl in W.top_windows_of_pid(pid):
                if ctl.cls != ERROR_DIALOG_CLASS:
                    continue
                title = ctl.text or ""
                if any(k in title for k in SETTLEMENT_KEYWORDS):
                    continue
                self.note_pid(pid, "错误弹窗")
                self.dump(ctl.hwnd, "错误弹窗")
                self.snap("error_dialog")
                raise StepFailed(EXIT_ERROR_DIALOG, f"检测到错误弹窗 {ctl.cls}：{ctl.text!r}")

    # ------------------------------------------------------------ 三级回退点击

    def _click_control(self, ctl: W.Ctl) -> bool:
        if "button" in ctl.cls.lower():
            self.log(f"  L1 BM_CLICK -> hwnd={ctl.hwnd} {ctl.cls} {ctl.text!r}")
            return W.bm_click(ctl.hwnd)
        cw, ch = W.client_size(ctl.hwnd)
        self.log(f"  L1 消息点击控件中心 -> hwnd={ctl.hwnd} {ctl.cls} {ctl.text!r} 客户区 {cw}x{ch}")
        return W.post_click(ctl.hwnd, max(cw // 2, 1), max(ch // 2, 1))

    def _client_point(self, host: int, design: list) -> tuple[int, int]:
        scale = W.get_dpi_scale(host)
        return round(design[0] * scale), round(design[1] * scale)

    def _click_offset(self, host: int, design: list) -> bool:
        cx, cy = self._client_point(host, design)
        cw, ch = W.client_size(host)
        if not (0 <= cx < cw and 0 <= cy < ch):
            self.log(f"  L2 放弃：目标点 ({cx},{cy}) 落在宿主客户区 {cw}x{ch} 之外，偏移已失效", "WARN")
            return False
        self.log(f"  L2 PostMessage -> hwnd={host} 客户区({cx},{cy}) 缩放x{W.get_dpi_scale(host):.2f}")
        return W.post_click(host, cx, cy)

    def _click_physical(self, host: int, design: list) -> bool:
        # 置前的必须是 host 所属的顶层窗。弹窗上的按钮如果把主窗提到前面，
        # 主窗会盖住弹窗，物理点击就点到主窗上去了。
        cx, cy = self._client_point(host, design)
        cw, ch = W.client_size(host)
        if not (0 <= cx < cw and 0 <= cy < ch):
            self.log(
                f"  L3 放弃：目标点 ({cx},{cy}) 落在宿主客户区 {cw}x{ch} 之外，偏移已失效",
                "WARN",
            )
            return False
        top = W.root_owner(host)
        W.bring_to_front(top)
        time.sleep(0.4)
        cx, cy = self._client_point(host, design)
        cw, ch = W.client_size(host)
        if not (0 <= cx < cw and 0 <= cy < ch):
            self.log(
                f"  L3 放弃：置前后目标点 ({cx},{cy}) 仍在客户区 {cw}x{ch} 之外",
                "WARN",
            )
            return False
        ox, oy = W.client_origin_on_screen(host)
        sx, sy = ox + cx, oy + cy
        if not W.point_on_screen(sx, sy):
            self.log(f"  L3 放弃：屏幕坐标 ({sx},{sy}) 不在屏幕范围内", "WARN")
            return False
        self.log(f"  L3 物理鼠标 -> 屏幕({sx},{sy})，已置前顶层窗 hwnd={top}", "WARN")
        return W.physical_click(sx, sy)

    def smart_click(self, name: str, host: int, design=None, l1: W.Ctl | None = None,
                    verify=None, verify_timeout: float = 10.0,
                    settle: float = 0.6) -> bool:
        """按 L1 → L2 → L3 依次尝试，每级点完都校验，通过就返回。"""
        self.log(f"点击 [{name}]")
        levels = []
        if l1 is not None:
            levels.append(("L1", lambda: self._click_control(l1)))
        if design:
            levels.append(("L2", lambda: self._click_offset(host, design)))
            if self.cfg.get("allow_physical_mouse", True):
                levels.append(("L3", lambda: self._click_physical(host, design)))

        if not levels:
            self.log(f"[{name}] 既没找到控件句柄，配置里也没有偏移量，无法点击。"
                     f"请先跑 python infini_launcher.py --calibrate 校准。", "ERROR")
            return False

        for tag, action in levels:
            try:
                sent = action()
            except Exception as exc:
                self.log(f"  {tag} 抛异常：{exc}", "WARN")
                sent = False
            if not sent:
                continue
            time.sleep(settle)
            self.check_error_dialog()
            if verify is None:
                self.log(f"  {tag} 已投递（该步无可观测校验点）")
                return True
            if wait_until(verify, verify_timeout):
                self.log(f"  {tag} 校验通过")
                return True
            self.log(f"  {tag} 校验未通过，降级重试", "WARN")

        self.log(f"[{name}] 三级全部失败", "ERROR")
        return False

    # ------------------------------------------------------------ 步骤

    def kill_leftovers(self) -> None:
        self.log.section("清理残留进程")
        deadline = time.monotonic() + self.t("kill_wait", 8)
        for name in self.cfg.get("kill_processes", []):
            while True:
                pids = W.find_pids(name)
                if not pids:
                    break
                self.log(f"结束残留进程 {name} PID={pids}")
                for pid in pids:
                    W.kill_pid(pid)
                time.sleep(1.0)
                if time.monotonic() > deadline:
                    self.log(f"{name} 在超时内没能全部结束，继续往下走", "WARN")
                    break
        self.log("残留进程清理完毕")

    def launch(self) -> None:
        self.log.section("启动软件")
        exe = self.cfg.get("exe_path", "")
        if not os.path.isfile(exe):
            raise StepFailed(EXIT_CONFIG, f"exe_path 指向的文件不存在：{exe}")
        workdir = os.path.dirname(exe)
        # 用 ShellExecute 语义启动，和手动双击快捷方式一致；
        # 之前直接跑 InfiniTrader.exe 会弹 Parsing Data Err，必须走 autoupdate.exe。
        try:
            os.startfile(exe, cwd=workdir)
        except TypeError:
            import subprocess

            subprocess.Popen([exe], cwd=workdir, close_fds=True)
        except OSError as exc:
            raise StepFailed(EXIT_LAUNCH, f"启动失败：{exc}") from exc
        self.log(f"已启动 {exe}（工作目录 {workdir}）")

    def wait_for_window(self) -> int:
        self.log.section("等待主进程窗口")
        timeout = self.t("window_appear", 180)

        def _probe():
            pids = W.find_pids(PROC_NAME)
            if not pids:
                return None
            self.check_error_dialog()
            found: list[tuple[int, W.Ctl]] = []
            for pid in pids:
                for ctl in W.top_windows_of_pid(pid):
                    if ctl.rect[2] > 200 and ctl.rect[3] > 150:
                        found.append((pid, ctl))
            if not found:
                return None
            # 登录窗优先：结算单比它大，按面积挑会锚错窗口
            logins = [item for item in found if LOGIN_DIALOG_CLASS in item[1].cls.upper()]
            pid, win = logins[0] if logins else max(
                found, key=lambda item: item[1].rect[2] * item[1].rect[3])
            self.pid = pid
            return win

        found = wait_until(_probe, timeout, interval=0.6)
        if not found:
            self.snap("no_window")
            raise StepFailed(EXIT_NO_WINDOW, f"{timeout:.0f}s 内未等到 {PROC_NAME} 的可见窗口")

        self.main_hwnd = found.hwnd
        self.log(f"命中窗口 hwnd={found.hwnd} class={found.cls} "
                 f"text={found.text!r} rect={found.rect} pid={self.pid}")
        self.dump_top_windows("窗口出现时")
        return found.hwnd

    def find_panel(self) -> W.Ctl | None:
        """PythonGO 面板是主界面里唯一稳定可锚定的真实句柄。

        每个 InfiniTrader 进程都看，命中后把 self.pid 换到面板所在的那个进程。
        """
        for pid in self.trader_pids():
            for top in W.top_windows_of_pid(pid):
                hits = W.find_in_tree(top.hwnd, cls_contains=PANEL_CLASS, text_contains=PANEL_TEXT)
                if hits:
                    self.note_pid(pid, "找到 PythonGO 面板")
                    self.main_hwnd = top.hwnd
                    return hits[0]
        return None

    def is_login_window(self, hwnd: int) -> bool:
        cls = W.window_class(hwnd)
        if LOGIN_DIALOG_CLASS.lower() in cls.lower() or "login" in cls.lower():
            self.log(f"按窗口类判定为登录窗 class={cls}")
            return True
        width = W.client_size(hwnd)[0]
        # 150% 缩放下登录窗客户区正好是 640*1.5=960；用 <= 否则 960==960 会被判成主界面
        threshold = LOGIN_DESIGN_WIDTH * W.get_dpi_scale(hwnd) * 1.5
        is_login = width <= threshold
        self.log(f"窗口类={cls} 客户区宽 {width}px 阈值 {threshold:.0f}px → "
                 f"{'登录窗' if is_login else '非登录窗'}")
        return is_login

    def do_login(self, hwnd: int) -> None:
        self.log.section("登录")
        password = str(self.cfg.get("password", ""))
        if not password:
            raise StepFailed(EXIT_CONFIG, "config.json 里没有配置 password")

        account = str(self.cfg.get("account", "")).strip()
        # 登录窗是自绘的，Clear 不可靠。日常只点密码框填密码，不碰账号框（软件已保存账号）。
        # account 仅在前一种方式失败时作兜底重填。
        methods = ["post_password"]
        if account:
            methods.append("post_account_tab")
        methods.append("physical_account_tab")
        self.log("登录方式：只填密码，不重填账号（软件已保存账号时最安全）")

        panel = None
        accepted = False
        for method in methods:
            if not W.is_window(hwnd):
                accepted = True
                self.log("登录窗已经关掉，不再重填密码")
                break
            self.log(f"登录尝试 method={method}")
            if method == "post_password":
                self._login_post_password(hwnd, password)
            elif method == "post_account_tab":
                self._login_post_account_tab(hwnd, account, password)
            else:
                self._login_physical_account_tab(hwnd, account, password)

            panel = self._wait_login_result(self.t("login_verify", 25))
            if panel:
                break
            if not W.is_window(hwnd):
                accepted = True
                self.log("登录窗已关闭，密码已被接受，接着等主界面", "WARN")
                break
            self.log(f"  method={method} 未进入主界面，登录窗仍在=True", "WARN")

        # 登录窗关掉只说明密码过了。云上主界面经常要一两分钟，而且可能换进程。
        if not panel and accepted:
            extra = self.t("panel_ready", 120)
            self.log(f"改为在全部 {PROC_NAME} 进程里等 PythonGO 面板，最多 {extra:.0f}s")
            self.dump_top_windows("登录窗消失时")
            panel = self._wait_login_result(extra, heartbeat=True)

        if not panel:
            self.dump(hwnd, "登录失败时的登录窗")
            self.dump_top_windows("登录失败时")
            self.snap("login_failed")
            if accepted or not W.is_window(hwnd):
                raise StepFailed(
                    EXIT_NO_PANEL,
                    "登录窗已关闭，但超时仍未出现 PythonGO 面板",
                )
            raise StepFailed(EXIT_LOGIN, "登录后未出现 PythonGO 面板（自绘登录窗密码未写入）")
        self.panel_hwnd = panel.hwnd
        self.log(f"登录成功，PythonGO 面板 hwnd={panel.hwnd} rect={panel.rect}")

    def _wait_login_result(self, timeout: float, heartbeat: bool = False) -> W.Ctl | None:
        """等一次登录的结果，面板出现或结算单弹出都算登录已通过。

        实盘的顺序是：密码正确 → 弹结算单 → 点确认之后才建主界面和 PythonGO 面板，
        而且这期间登录窗一直还在。只盯面板会误判成登录失败，还会拿着已经登录成功的
        窗口一遍遍重填账号密码（云上 2026-09-01 那次就是这么挂的）。

        另一种云上顺序是：密码正确后登录窗先关掉，主界面过一会儿才出现，
        而且可能不在原来的进程里。这种不能当成密码没写进去。
        """
        deadline = time.monotonic() + timeout
        next_beat = time.monotonic() + 20
        while True:
            # 结算单比面板优先：多账户时主界面可能已经在，下一张结算单还盖在上面
            dlg = self.find_settlement_dialog()
            if dlg:
                self.log(f"登录已通过，弹出结算单 hwnd={dlg.hwnd} class={dlg.cls} text={dlg.text!r}")
                closed = self.dismiss_settlement(dlg)
                panel = self._wait_panel_after_settlement(self.t("panel_ready", 120))
                if panel:
                    return panel
                self.dump_top_windows("结算单处理后仍无面板")
                self.snap("settlement_no_panel")
                raise StepFailed(
                    EXIT_NO_PANEL,
                    f"结算单{'已确认' if closed else '未能确认'}"
                    f"（{self.settlements_confirmed}/{self.settlement_count()}），"
                    "但没等到 PythonGO 面板",
                )

            panel = self.find_panel()
            if panel:
                return panel

            now = time.monotonic()
            if heartbeat and now >= next_beat and now < deadline:
                self.log(f"仍在等主界面，{PROC_NAME} PID={self.trader_pids()}")
                next_beat = now + 20
            if now >= deadline:
                return None
            time.sleep(0.8)

    def _login_client_point(self, hwnd: int, design: list) -> tuple[int, int]:
        """按登录窗实际客户区相对 640x400 缩放。

        云上 2012 R2 的 GetDpiForWindow 常常仍返回 96，但窗口已经是 960x600。
        用 DPI 去乘会点到 (507,177)，密码框实际在大约 (760,266)。
        """
        cw, ch = W.client_size(hwnd)
        cx = round(design[0] * cw / LOGIN_DESIGN_WIDTH)
        cy = round(design[1] * ch / LOGIN_DESIGN_HEIGHT)
        self.log(f"  登录窗客户区 {cw}x{ch}，设计坐标 {design} → 实际 ({cx},{cy})")
        return cx, cy

    def _post_click_login(self, hwnd: int, design: list, name: str) -> None:
        """消息投递点击登录窗内的某个位置，不动物理鼠标。"""
        cx, cy = self._login_client_point(hwnd, design)
        self.log(f"  消息点击 [{name}] 客户区({cx},{cy})")
        W.post_click(hwnd, cx, cy)

    def _physical_click_login(self, hwnd: int, design: list, name: str) -> None:
        # 先置前再取坐标：登录窗创建后会自己居中，先算坐标会拿到移动前的旧位置
        W.bring_to_front(hwnd)
        time.sleep(0.3)
        cx, cy = self._login_client_point(hwnd, design)
        ox, oy = W.client_origin_on_screen(hwnd)
        self.log(f"  物理点击 [{name}] 屏幕({ox + cx},{oy + cy})", "WARN")
        W.physical_click(ox + cx, oy + cy)

    def _login_post_password(self, hwnd: int, password: str) -> None:
        """实测可用的主路径：投递点击密码框 + WM_CHAR 输入 + 回车。"""
        design = self.cfg.get("login_offsets", {}).get("password_field") or [507, 177]
        self._post_click_login(hwnd, design, "密码框")
        time.sleep(0.4)
        W.post_clear_field(hwnd, max_len=24)
        W.send_chars(hwnd, password)
        time.sleep(0.3)
        self._submit_login_post(hwnd)

    def _login_post_account_tab(self, hwnd: int, account: str, password: str) -> None:
        """投递点击账号框 → 重填账号 → Tab → 填密码 → 提交。

        账号每次重填，所以之前坐标点偏、把密码打进账号框的情况能自动纠正回来。
        """
        design = self.cfg.get("login_offsets", {}).get("account_field") or [507, 130]
        self._post_click_login(hwnd, design, "账号框")
        time.sleep(0.4)
        if account:
            W.post_clear_field(hwnd, max_len=24)
            W.send_chars(hwnd, account)
            time.sleep(0.25)
        W.send_vkey(hwnd, W.VK_TAB)
        time.sleep(0.35)
        W.post_clear_field(hwnd, max_len=24)
        W.send_chars(hwnd, password)
        time.sleep(0.3)
        self._submit_login_post(hwnd)

    def _login_physical_account_tab(self, hwnd: int, account: str, password: str) -> None:
        """最后兜底：真实鼠标键盘。只有消息投递被忽略时才会走到这里。"""
        design = self.cfg.get("login_offsets", {}).get("account_field") or [507, 130]
        self._physical_click_login(hwnd, design, "账号框")
        time.sleep(0.35)
        if account:
            W.select_all_and_type(account)
            time.sleep(0.25)
        W.send_vk_input(W.VK_TAB)
        time.sleep(0.3)
        W.select_all_and_type(password)
        time.sleep(0.3)
        btn = self.cfg.get("login_offsets", {}).get("login_button")
        if btn:
            self._physical_click_login(hwnd, btn, "登录按钮")
        else:
            W.send_vk_input(W.VK_RETURN)

    def _submit_login_post(self, hwnd: int) -> None:
        btn = self.cfg.get("login_offsets", {}).get("login_button")
        if btn:
            self._post_click_login(hwnd, btn, "登录按钮")
        # 回车总是补一发：自绘登录按钮可能不吃投递的鼠标消息，但对话框认回车
        W.send_vkey(hwnd, W.VK_RETURN)

    def _panel_click_points(self, hwnd: int) -> list[tuple[str, int, int]]:
        """主面板上要点的客户区坐标。未配置的按钮跳过。"""
        labels = (
            ("instance_manager", "实例管理"),
            ("select_all", "全选"),
            ("run", "运行"),
        )
        offsets = self.cfg.get("panel_offsets", {})
        points = []
        for key, label in labels:
            design = offsets.get(key)
            if not design or len(design) < 2:
                continue
            cx, cy = self._client_point(hwnd, design)
            points.append((label, cx, cy))
        return points

    def wait_panel_layout(self) -> None:
        """等到 PythonGO 面板宽到能包住按钮。

        新服务器冷启动时，行情图会先把 PythonGO 停靠条挤成右侧一条（实测 82px）。
        「实例管理」在客户区 x=111，「运行」在 x=280。面板还是窄条时，
        这两点都在客户区外面，物理点击会落到屏幕外，弹窗不会出现。
        关掉软件再开之所以正常，是上次退出时布局已经展开并保存了。
        面板一开始就够宽时这里马上返回。
        """
        timeout = self.t("panel_layout", 180)
        deadline = time.monotonic() + timeout
        next_beat = 0.0
        last = None
        while True:
            panel = self.find_panel()
            if panel:
                self.panel_hwnd = panel.hwnd
                cw, ch = W.client_size(panel.hwnd)
                outside = [
                    (name, cx, cy)
                    for name, cx, cy in self._panel_click_points(panel.hwnd)
                    if not (0 <= cx < cw and 0 <= cy < ch)
                ]
                last = (panel, cw, ch, outside)
                if not outside:
                    self.log(
                        f"面板已展开 hwnd={panel.hwnd} rect={panel.rect} 客户区={cw}x{ch}"
                    )
                    return
            now = time.monotonic()
            if now >= next_beat:
                if last:
                    panel, cw, ch, outside = last
                    detail = "、".join(f"{name}({cx},{cy})" for name, cx, cy in outside)
                    self.log(
                        f"面板仍是窄条：客户区 {cw}x{ch} rect={panel.rect}，"
                        f"点在外面：{detail}。继续等布局展开，剩余 {max(0.0, deadline - now):.0f}s",
                        "WARN",
                    )
                else:
                    self.log("等布局时暂时找不到 PythonGO 面板", "WARN")
                next_beat = now + 15.0
            if now >= deadline:
                break
            time.sleep(1.0)

        cw = ch = 0
        detail = "按钮坐标还在客户区外"
        rect = None
        if last:
            panel, cw, ch, outside = last
            rect = panel.rect
            if outside:
                detail = "、".join(
                    f"{name}需要宽度>{cx} 高度>{cy}" for name, cx, cy in outside
                )
        self.dump(self.main_hwnd, "面板布局未展开")
        self.snap("panel_narrow")
        raise StepFailed(
            EXIT_NO_PANEL,
            f"PythonGO 面板停在客户区 {cw}x{ch} rect={rect}，{detail}。"
            f"{timeout:.0f}s 内没有展开，点「实例管理」会落到屏幕外。"
            f"把 timeouts.panel_layout 调大再试；宽度若一直不变，"
            f"手动把 PythonGO 面板拉宽到能看见「运行」，关掉软件让布局保存后再跑。",
        )

    def wait_panel_ready(self) -> None:
        self.log.section("等待 PythonGO 面板就绪")
        panel = wait_until(self.find_panel, self.t("panel_ready", 120), interval=1.0)
        if not panel:
            self.dump_top_windows("面板未就绪")
            self.snap("no_panel")
            raise StepFailed(EXIT_NO_PANEL, f"未找到 {PANEL_CLASS}『{PANEL_TEXT}』面板")
        self.panel_hwnd = panel.hwnd

        W.ensure_restored_and_maximized(self.main_hwnd)
        self.wait_panel_layout()

        settle = self.t("post_login_settle", 20)
        panel = self.find_panel() or panel
        self.panel_hwnd = panel.hwnd
        self.log(f"主窗 hwnd={self.main_hwnd} 已最大化，面板 hwnd={panel.hwnd} "
                 f"rect={panel.rect} 客户区={W.client_size(panel.hwnd)}；再等 {settle:.0f}s 让行情和引擎加载完")
        self._sleep_dismissing_settlements(settle)

        panel = self.find_panel()
        if panel:
            self.panel_hwnd = panel.hwnd
            self.log(f"面板最终 hwnd={panel.hwnd} rect={panel.rect} 客户区={W.client_size(panel.hwnd)}")
        # 等引擎时行情图可能再把停靠条挤窄，点之前再确认一次
        self.wait_panel_layout()
        self.dump(self.main_hwnd, "主界面就绪")

    def _settlement_candidates(self) -> list[tuple[int, W.Ctl]]:
        """主窗和登录窗之外、够大的可见顶层窗，结算单只可能在这里面。"""
        out: list[tuple[int, W.Ctl]] = []
        for pid in self.trader_pids():
            for c in W.top_windows_of_pid(pid):
                if not c.visible or c.rect[2] < 200 or c.rect[3] < 80:
                    continue
                cls_up = c.cls.upper()
                # 结算单比登录窗大，--no-launch 时可能被当成主窗锚定，这种情况不能排除掉
                if c.hwnd == self.main_hwnd and not any(h in cls_up for h in SETTLEMENT_CLASSES):
                    continue
                if LOGIN_DIALOG_CLASS in cls_up or "LOGIN" in cls_up:
                    continue
                if any(h in cls_up for h in MAINFRAME_CLASSES):
                    continue
                out.append((pid, c))
        return out

    def find_settlement_dialog(self) -> W.Ctl | None:
        """找实盘登录后的结算单，只认类名和标题关键字。

        不再用「主窗之外多出来的那个就是结算单」去猜：本地 2026-08-31 那次就把
        `CDockWnd 通知` 当成了结算单，白折腾一轮；现在还会拿物理鼠标点它右下角，
        更不能猜。真遇到认不出的结算单，日志里有顶层窗 dump，把类名加进
        SETTLEMENT_CLASSES 即可。
        """
        if not self.trader_pids():
            return None
        cands = self._settlement_candidates()
        # 刚确认掉的那张可能还残留一两秒，不能把它当成下一户
        now = time.monotonic()
        if now < self._settlement_ignore_until:
            cands = [item for item in cands if item[1].hwnd != self._settlement_ignore_hwnd]

        for pid, c in cands:
            if any(h in c.cls.upper() for h in SETTLEMENT_CLASSES):
                self.note_pid(pid, "弹出结算单")
                return c

        for pid, c in cands:
            blob = c.text or ""
            try:
                for node in W.build_tree(c.hwnd, max_depth=3).walk():
                    if node.text:
                        blob += node.text
            except Exception:
                pass
            if any(k in blob for k in SETTLEMENT_KEYWORDS):
                self.note_pid(pid, "弹出结算单")
                return c
        return None

    def _settlement_points(self, hwnd: int) -> list[tuple[str, tuple[int, int]]]:
        """算「确定」的候选位置，返回结算单的客户区坐标。

        结算单是自绘的，没有原生按钮，只能按几何位置点。按比例和按右下角定距
        各算一个点：窗口尺寸不变时两者重合，被拉伸过时至少有一个还落在按钮上。
        """
        offsets = self.cfg.get("settlement_offsets", {})
        ratio = offsets.get("confirm_ratio") or SETTLEMENT_CONFIRM_RATIO
        margin = offsets.get("confirm_from_bottom_right") or SETTLEMENT_CONFIRM_MARGIN

        wl, wt, ww, wh = W.window_rect(hwnd)
        ox, oy = W.client_origin_on_screen(hwnd)
        out: list[tuple[str, tuple[int, int]]] = []
        for tag, sx, sy in (
            ("按比例", wl + round(ww * ratio[0]), wt + round(wh * ratio[1])),
            ("按右下角定距", wl + ww - margin[0], wt + wh - margin[1]),
        ):
            point = (sx - ox, sy - oy)
            if point not in [p for _, p in out]:
                out.append((tag, point))
        return out

    def _settlement_enter_physical(self, hwnd: int) -> bool:
        """「确定」是高亮的默认按钮，置前之后敲真回车通常就能确认。"""
        W.bring_to_front(hwnd)
        time.sleep(0.3)
        self.log("  置前后发真实回车", "WARN")
        W.send_vk_input(W.VK_RETURN)
        return True

    def _settlement_click_physical(self, hwnd: int, point: tuple[int, int]) -> bool:
        W.bring_to_front(hwnd)
        time.sleep(0.3)
        ox, oy = W.client_origin_on_screen(hwnd)
        self.log(f"  物理点击 [确定] 屏幕({ox + point[0]},{oy + point[1]})", "WARN")
        return W.physical_click(ox + point[0], oy + point[1])

    def _settlement_actions(self, hwnd: int):
        """确认结算单的手段，按「误点风险」从低到高排。

        结算单也是自绘的，没有原生 Button，直接回车 + 坐标点击。
        """
        yield "消息回车", lambda: W.send_vkey(hwnd, W.VK_RETURN)

        points = self._settlement_points(hwnd)
        for tag, point in points:
            yield (f"消息点击 [确定 {tag}] 客户区{point}",
                   lambda p=point: W.post_click(hwnd, p[0], p[1]))

        if not self.cfg.get("allow_physical_mouse", True):
            return
        yield "真实回车", lambda: self._settlement_enter_physical(hwnd)
        for tag, point in points:
            yield (f"物理点击 [确定 {tag}]",
                   lambda p=point: self._settlement_click_physical(hwnd, p))

    def _wait_panel_after_settlement(self, timeout: float) -> W.Ctl | None:
        """结算单确认后等面板。下一张结算单如果这时才弹出，先确认再继续等。"""
        deadline = time.monotonic() + timeout
        while True:
            dlg = self.find_settlement_dialog()
            if dlg:
                self.log(f"等面板时又弹出结算单 hwnd={dlg.hwnd} class={dlg.cls} text={dlg.text!r}")
                self._confirm_one_settlement(dlg)
                continue
            panel = self.find_panel()
            if panel:
                return panel
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.8)

    def _sleep_dismissing_settlements(self, seconds: float) -> None:
        """固定等待期间如果又弹出结算单，先确认，总时长不变。"""
        if seconds <= 0:
            return
        deadline = time.monotonic() + seconds
        while True:
            dlg = self.find_settlement_dialog()
            if dlg:
                self.log(f"等待期间弹出结算单 hwnd={dlg.hwnd}，先确认")
                self._confirm_one_settlement(dlg)
            if time.monotonic() >= deadline:
                return
            time.sleep(0.5)

    def _confirm_visible_settlements(self) -> None:
        """已经挡在前面的结算单逐张确认。没有就不等。"""
        for _ in range(self.settlement_count()):
            dlg = self.find_settlement_dialog()
            if dlg is None:
                return
            self.log(f"后续步骤前还有结算单 hwnd={dlg.hwnd} class={dlg.cls} text={dlg.text!r}")
            if not self._confirm_one_settlement(dlg):
                return

    def _confirm_one_settlement(self, dlg: W.Ctl) -> bool:
        """确认眼前这一张结算单。窗口关掉才算这一户完成。"""
        hwnd = dlg.hwnd
        if not (W.is_window(hwnd) and W.is_visible(hwnd)):
            return False
        # 弹出的瞬间内容还在渲染，太早按确认可能被丢掉
        time.sleep(min(self.t("settlement_wait", 2), 3.0))
        if not (W.is_window(hwnd) and W.is_visible(hwnd)):
            self.log(f"结算单 hwnd={hwnd} 在确认前已经关掉，算这一户已完成")
            self._mark_settlement_closed(hwnd)
            self.settlements_confirmed += 1
            return True

        self.log(f"结算单 hwnd={hwnd} class={dlg.cls} text={dlg.text!r} rect={dlg.rect} "
                 f"客户区={W.client_size(hwnd)}")
        self.dump(hwnd, "结算单")

        def gone():
            return not (W.is_window(hwnd) and W.is_visible(hwnd))

        for label, action in self._settlement_actions(hwnd):
            self.log(f"  尝试确认：{label}")
            try:
                sent = action()
            except Exception as exc:  # noqa: BLE001
                self.log(f"  {label} 抛异常：{exc}", "WARN")
                continue
            if not sent:
                continue
            if wait_until(gone, 6, interval=0.4):
                self.log(f"结算单已关闭（{label}）")
                self._mark_settlement_closed(hwnd)
                self.settlements_confirmed += 1
                return True
            self.log(f"  {label} 没能关掉结算单，换下一种方式", "WARN")

        self.log("所有方式都没能关掉这张结算单，继续往下走（可能是非模态提示）", "WARN")
        self.snap("settlement_stuck")
        return False

    def _mark_settlement_closed(self, hwnd: int) -> None:
        """关掉后短时间内别再把同一窗口认成下一张结算单。"""
        self._settlement_ignore_hwnd = hwnd
        self._settlement_ignore_until = time.monotonic() + 1.5

    def dismiss_settlement(self, dlg: W.Ctl | None = None) -> bool:
        """确认实盘登录后的结算单。

        settlement_count 是要确认的张数：单账户为 1，登录两个期货账户的那台为 2。
        每确认一张就等下一张，账户之间不用另填账号密码。模拟盘没有这张单，等不到就跳过。
        dlg 由登录阶段传进来时说明第一张已经找到了。
        """
        self.log.section("处理结算单")
        if dlg is None and self.settlement_done:
            self.log("已在登录阶段确认过，跳过")
            return True

        expected = self.settlement_count()
        self.log(f"本机结算单张数 settlement_count={expected}")
        confirmed_here = 0
        failed = False
        current = dlg

        while confirmed_here < expected:
            if current is None:
                if confirmed_here == 0:
                    appear_timeout = self.t("settlement_appear", 8)
                    paint_wait = min(self.t("settlement_wait", 2), 3)
                    self.log(f"轮询结算单，最多 {appear_timeout:.0f}s（模拟盘没有会直接跳过）")
                    if paint_wait > 0:
                        time.sleep(paint_wait)
                else:
                    appear_timeout = self.t("settlement_next", 20)
                    self.log(f"等待第 {confirmed_here + 1}/{expected} 张结算单，最多 {appear_timeout:.0f}s")
                current = wait_until(self.find_settlement_dialog, appear_timeout, interval=0.4)
                if current is None:
                    if confirmed_here == 0:
                        self.log("未出现结算单（模拟盘正常），继续往下走")
                    else:
                        self.log(
                            f"只确认了 {confirmed_here}/{expected} 张结算单，没有再弹出下一张，继续往下走",
                            "WARN",
                        )
                    break

            if self._confirm_one_settlement(current):
                confirmed_here += 1
                self.log(f"第 {confirmed_here}/{expected} 张结算单已确认")
                current = None
                continue

            failed = True
            break

        self.settlement_done = True
        return not failed

    def other_windows(self) -> list[W.Ctl]:
        """主窗之外的可见顶层窗，用来识别弹出的对话框。全部 InfiniTrader 进程都算。"""
        found = []
        seen: set[int] = set()
        for pid in self.trader_pids():
            for c in W.top_windows_of_pid(pid):
                if c.hwnd == self.main_hwnd or c.hwnd in seen:
                    continue
                if c.rect[2] > 200 and c.rect[3] > 150:
                    seen.add(c.hwnd)
                    found.append(c)
        return found

    def dialog_candidates(self) -> list[W.Ctl]:
        """所有可能是对话框的窗口：主窗之外的顶层窗，加上主窗下够大的可见子窗。

        实例管理弹窗既可能是独立顶层窗，也可能是挂在主窗下的子窗，
        两种都收进来，靠点击前后做集合差集来认出新出现的那个。
        """
        found = list(self.other_windows())
        if W.is_window(self.main_hwnd):
            for node in W.build_tree(self.main_hwnd, max_depth=3).walk():
                if node.hwnd != self.main_hwnd and node.visible \
                        and node.rect[2] > 200 and node.rect[3] > 150:
                    found.append(node)
        return found

    def open_instance_manager(self) -> W.Ctl:
        self.log.section("打开实例管理")
        self._confirm_visible_settlements()
        known = {c.hwnd for c in self.dialog_candidates()}

        def _new_dialog():
            fresh = [c for c in self.dialog_candidates()
                     if c.hwnd not in known and c.cls != ERROR_DIALOG_CLASS]
            if not fresh:
                return None
            # 顶层弹窗优先，其次挑面积最大的
            top_level = {c.hwnd for c in self.other_windows()}
            fresh.sort(key=lambda c: (c.hwnd in top_level, c.rect[2] * c.rect[3]), reverse=True)
            return fresh[0]

        offsets = self.cfg.get("panel_offsets", {})
        ok = self.smart_click(
            "实例管理", host=self.panel_hwnd, design=offsets.get("instance_manager"),
            verify=_new_dialog, verify_timeout=self.t("popup_appear", 30),
        )
        popup = _new_dialog()
        if not ok or popup is None:
            self.dump(self.panel_hwnd, "实例管理点击失败时的面板")
            self.dump_top_windows("实例管理点击失败时")
            self.snap("no_popup")
            raise StepFailed(EXIT_NO_POPUP, "点击实例管理后没有出现新对话框")

        self.log(f"实例管理弹窗 hwnd={popup.hwnd} class={popup.cls} "
                 f"text={popup.text!r} rect={popup.rect}")
        self.dump(popup.hwnd, "实例管理弹窗")
        return popup

    def select_all_and_load(self, popup: W.Ctl) -> None:
        self.log.section("弹窗内全选并加载")
        offsets = self.cfg.get("popup_offsets", {})
        # 实例管理弹窗按钮也是自绘的，无原生 Button，直接走 L2 坐标。
        self.smart_click(
            "全选(弹窗)", host=popup.hwnd, design=offsets.get("select_all"),
            verify=None, settle=0.5,
        )

        popup_hwnd = popup.hwnd
        ok = self.smart_click(
            "加载", host=popup_hwnd, design=offsets.get("load"),
            verify=lambda: not (W.is_window(popup_hwnd) and W.is_visible(popup_hwnd)),
            verify_timeout=self.t("load_finish", 180), settle=1.0,
        )
        if not ok:
            self.dump(popup_hwnd, "加载后仍未关闭的弹窗")
            self.snap("load_failed")
            raise StepFailed(EXIT_LOAD, "点了加载但弹窗一直没关闭，实例可能没加载成功")
        self.log("弹窗已关闭，实例加载完成")

        # 弹窗关掉只说明加载指令发出去了，策略进程和依赖库还在后台创建。
        # 立刻点运行会得到「部分实例未能成功创建，请检查代码或者相关依赖库」。
        settle = self.t("post_load_settle", 2)
        self.log(f"加载后先等 {settle:.0f}s，让实例和依赖库创建完再点运行")
        time.sleep(settle)

    def run_all(self) -> None:
        self.log.section("运行实例")
        self._confirm_visible_settlements()
        offsets = self.cfg.get("panel_offsets", {})

        panel = self.find_panel()
        if panel:
            self.panel_hwnd = panel.hwnd

        if self.cfg.get("click_main_select_all", False):
            self.smart_click("全选(主界面)", host=self.panel_hwnd,
                             design=offsets.get("select_all"), verify=None, settle=0.5)
        else:
            self.log("按配置跳过主界面全选（加载后通常已自动勾选，再点会取消勾选）")

        if not self.smart_click("运行", host=self.panel_hwnd, design=offsets.get("run"),
                                verify=None, settle=1.0):
            self.dump(self.panel_hwnd, "运行点击失败时的面板")
            self.snap("run_failed")
            raise StepFailed(EXIT_RUN, "运行按钮点击失败")

        settle = self.t("post_run_settle", 3)
        if settle > 0:
            time.sleep(settle)
        self.check_error_dialog()
        self.snap("after_run")
        self.log("运行指令已发出，已存运行后截图供核对")

    # ------------------------------------------------------------ 编排

    def run_full(self, skip_launch: bool = False) -> None:
        if not skip_launch:
            self.kill_leftovers()
            self.launch()
        hwnd = self.wait_for_window()

        if self.find_panel():
            self.log("已经是登录后的主界面，跳过登录")
        elif self.is_login_window(hwnd):
            self.do_login(hwnd)
        else:
            self.log("窗口不像登录窗但也没有 PythonGO 面板，先等面板出现", "WARN")

        self.dismiss_settlement()
        self.wait_panel_ready()
        popup = self.open_instance_manager()
        self.select_all_and_load(popup)
        self.run_all()


# ---------------------------------------------------------------- 探测 / 校准

def attach_running(log: Log) -> Launcher:
    cfg = load_config()
    launcher = Launcher(cfg, log)
    if not W.find_pids(PROC_NAME):
        raise StepFailed(EXIT_NO_WINDOW, f"{PROC_NAME} 没在运行，请先手动启动软件")
    if launcher.find_panel():
        return launcher
    best: tuple[int, int, W.Ctl] | None = None
    for pid in launcher.trader_pids():
        for ctl in W.top_windows_of_pid(pid):
            if ctl.rect[2] <= 200 or ctl.rect[3] <= 150:
                continue
            area = ctl.rect[2] * ctl.rect[3]
            if best is None or area > best[0]:
                best = (area, pid, ctl)
    if best is None:
        raise StepFailed(EXIT_NO_WINDOW, "找到进程但没有可见窗口")
    launcher.pid = best[1]
    launcher.main_hwnd = best[2].hwnd
    return launcher


def do_probe(log: Log) -> int:
    launcher = attach_running(log)
    log.section("探测已运行实例")
    log(f"PID={launcher.pid} 主窗 hwnd={launcher.main_hwnd}")
    launcher.dump_top_windows("全部顶层窗")
    for top in W.top_windows_of_pid(launcher.pid):
        launcher.dump(top.hwnd, f"顶层窗 {top.cls} {top.text!r}")
    panel = launcher.find_panel()
    if panel:
        log(f"PythonGO 面板 hwnd={panel.hwnd} 屏幕rect={panel.rect} "
            f"客户区={W.client_size(panel.hwnd)} 缩放x{W.get_dpi_scale(panel.hwnd):.2f}")
    else:
        log("未找到 PythonGO 面板（可能还停在登录窗）", "WARN")
    log(f"完整结果已写入 {log.path}")
    return EXIT_OK


def _record_point(log: Log, label: str, host_hwnd: int,
                  design_size: tuple[int, int] | None = None) -> list[int] | None:
    """等一次 F1，把光标位置换算成宿主客户区的设计坐标。

    design_size 为 None 时按 DPI 缩放归一化（面板、弹窗用）；
    给了设计稿尺寸就按「客户区实际尺寸 / 设计尺寸」归一化（登录窗用），
    因为 2012 R2 上 GetDpiForWindow 常常仍返回 96，靠它换算会算错。
    """
    print(f"\n>>> 把鼠标移到 [{label}] 上，按 F1 记录；按 Esc 跳过这一项")
    while True:
        if W.key_pressed(W.VK_ESCAPE):
            while W.key_pressed(W.VK_ESCAPE):
                time.sleep(0.05)
            print(f"    跳过 [{label}]，保留原值")
            return None
        if W.key_pressed(W.VK_F1):
            while W.key_pressed(W.VK_F1):
                time.sleep(0.05)
            sx, sy = W.cursor_pos()
            cx, cy = W.screen_to_client(host_hwnd, sx, sy)
            if design_size:
                cw, ch = W.client_size(host_hwnd)
                design = [round(cx * design_size[0] / cw), round(cy * design_size[1] / ch)]
                basis = f"客户区{cw}x{ch} -> 设计稿{design_size[0]}x{design_size[1]}"
            else:
                scale = W.get_dpi_scale(host_hwnd)
                design = [round(cx / scale), round(cy / scale)]
                basis = f"缩放x{scale:.2f}"
            log(f"校准 [{label}] 屏幕({sx},{sy}) 宿主客户区({cx},{cy}) {basis} -> 设计坐标{design}")
            print(f"    已记录 [{label}] = {design}")
            return design
        time.sleep(0.05)


def do_calibrate_login(log: Log) -> int:
    """登录窗校准。软件必须停在登录界面，不要先登录。"""
    launcher = attach_running(log)
    cfg = launcher.cfg
    log.section("登录窗校准")

    hwnd = launcher.main_hwnd
    if not launcher.is_login_window(hwnd):
        raise StepFailed(EXIT_LOGIN, "当前不是登录窗。请先关掉软件重新启动，停在登录界面再跑这个命令")

    cw, ch = W.client_size(hwnd)
    log(f"登录窗 hwnd={hwnd} class={W.window_class(hwnd)} 客户区={cw}x{ch}")
    launcher.dump(hwnd, "校准时的登录窗")

    print("=" * 70)
    print(f"登录窗客户区 {cw}x{ch}，记录的坐标会归一化到 {LOGIN_DESIGN_WIDTH}x{LOGIN_DESIGN_HEIGHT} 设计稿。")
    print("依次把鼠标移到三个位置上按 F1（不要点击，移过去按键就行）。")
    print("=" * 70)

    targets = (
        ("account_field", "账号框"),
        ("password_field", "密码框"),
        ("login_button", "登录按钮"),
    )
    for key, label in targets:
        point = _record_point(log, label, hwnd,
                              design_size=(LOGIN_DESIGN_WIDTH, LOGIN_DESIGN_HEIGHT))
        if point:
            cfg.setdefault("login_offsets", {})[key] = point

    save_config(cfg)
    log(f"登录窗校准结果已写回 {CONFIG_PATH}")
    print(f"\n完成，已写回 {CONFIG_PATH}")
    return EXIT_OK


def do_calibrate(log: Log) -> int:
    launcher = attach_running(log)
    cfg = launcher.cfg
    log.section("交互式校准")

    panel = launcher.find_panel()
    if not panel:
        raise StepFailed(EXIT_NO_PANEL, "没找到 PythonGO 面板，请先登录进主界面再校准")
    W.ensure_restored_and_maximized(launcher.main_hwnd)
    time.sleep(0.5)
    panel = launcher.find_panel()
    log(f"面板 hwnd={panel.hwnd} rect={panel.rect} 客户区={W.client_size(panel.hwnd)} "
        f"缩放x{W.get_dpi_scale(panel.hwnd):.2f}")

    print("=" * 70)
    print("校准分两段。记录的是相对句柄客户区的偏移，换机器换缩放都通用。")
    print("第一段：PythonGO 面板上的按钮，现在就能点。")
    print("=" * 70)

    for key, label in (("instance_manager", "实例管理"), ("run", "运行")):
        point = _record_point(log, label, panel.hwnd)
        if point:
            cfg.setdefault("panel_offsets", {})[key] = point

    known = {c.hwnd for c in launcher.dialog_candidates()}
    print("\n" + "=" * 70)
    print("第二段：实例管理弹窗里的按钮。")
    print("请现在手动点开「实例管理」，等弹窗出来后回到这里按回车继续。")
    print("=" * 70)
    input()

    popup_list = [c for c in launcher.dialog_candidates() if c.hwnd not in known]
    if not popup_list:
        log("没检测到新出现的实例管理弹窗，跳过弹窗校准", "WARN")
    else:
        popup = max(popup_list, key=lambda c: c.rect[2] * c.rect[3])
        log(f"弹窗 hwnd={popup.hwnd} class={popup.cls} rect={popup.rect} "
            f"客户区={W.client_size(popup.hwnd)}")
        launcher.dump(popup.hwnd, "校准时的实例管理弹窗")
        for key, label in (("select_all", "弹窗-全选"), ("load", "弹窗-加载")):
            point = _record_point(log, label, popup.hwnd)
            if point:
                cfg.setdefault("popup_offsets", {})[key] = point

    save_config(cfg)
    log(f"校准结果已写回 {CONFIG_PATH}")
    print(f"\n完成，已写回 {CONFIG_PATH}")
    return EXIT_OK


# ---------------------------------------------------------------- 入口

def main() -> int:
    parser = argparse.ArgumentParser(description="InfiniTrader 句柄驱动自启动")
    parser.add_argument("--probe", action="store_true", help="只探测已运行实例并 dump 控件树")
    parser.add_argument("--calibrate", action="store_true", help="校准面板和弹窗偏移，需已登录进主界面")
    parser.add_argument("--calibrate-login", action="store_true",
                        help="校准登录窗坐标，需停在登录界面")
    parser.add_argument("--no-launch", action="store_true", help="跳过启动，对已运行实例跑后续步骤")
    parser.add_argument("--force", action="store_true",
                        help="忽略周末跳过（手动测试时用）")
    args = parser.parse_args()

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = Log(run_id)
    awareness = W.enable_dpi_awareness()
    log.section("开始")
    log(f"DPI 感知等级={awareness}  Python={sys.version.split()[0]}  日志={log.path}")

    code = EXIT_UNEXPECTED
    detail = ""
    try:
        if args.probe:
            code = do_probe(log)
        elif args.calibrate_login:
            code = do_calibrate_login(log)
        elif args.calibrate:
            code = do_calibrate(log)
        else:
            cfg = load_config()
            if should_skip_weekends(cfg, force=args.force):
                weekday = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")[datetime.now().weekday()]
                log(f"今天是{weekday}，skip_weekends=true，跳过启动（手动测试请加 --force）")
                code = EXIT_SKIP_WEEKEND
            else:
                log(f"环境={cfg.get('environment')}  exe={cfg.get('exe_path')}  "
                    f"物理鼠标兜底={cfg.get('allow_physical_mouse')}  "
                    f"主界面全选={cfg.get('click_main_select_all')}")
                launcher = Launcher(cfg, log)
                launcher.run_full(skip_launch=args.no_launch)
                code = EXIT_OK
    except StepFailed as exc:
        code, detail = exc.code, str(exc)
        log(detail, "FATAL")
    except KeyboardInterrupt:
        code, detail = EXIT_UNEXPECTED, "被手动中断"
        log(detail, "WARN")
    except Exception as exc:  # noqa: BLE001
        import traceback

        code, detail = EXIT_UNEXPECTED, f"{type(exc).__name__}: {exc}"
        log(detail, "FATAL")
        log.raw(traceback.format_exc())

    result = EXIT_MEANING.get(code, "未知")
    log(f"退出码 {code}（{result}）{'：' + detail if detail else ''}")
    log.section("结束")
    log.summary(f"exit={code} {result}{' | ' + detail if detail else ''}")
    log.close()

    try:
        prune_logs(int(load_config().get("keep_runs", 30)))
    except Exception:
        pass
    return code


if __name__ == "__main__":
    sys.exit(main())
