"""番茄钟用户界面 - 基于 tkinter 的主窗口及所有视图"""

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import uuid
import ctypes
import ctypes.wintypes
from datetime import datetime, date, timedelta

from .engine import Phase, TimerEngine, Storage, AppSettings


# ── 主题配色 ──────────────────────────────────────────────

THEMES = {
    "light": {
        "bg": "#F5F5F5", "fg": "#2D3436",
        "card": "#FFFFFF", "card_border": "#E0E0E0",
        "primary": "#E17055", "primary_light": "#FAB1A0",
        "success": "#00B894", "success_light": "#81ECEC",
        "info": "#0984E3", "info_light": "#74B9FF",
        "warning": "#FDCB6E", "danger": "#D63031",
        "text_secondary": "#636E72",
        "timer_bg": "#FFFFFF",
        "nav_active": "#E17055", "nav_inactive": "#B2BEC3",
        "ring_bg": "#DFE6E9", "ring_fg": "#E17055",
    },
    "dark": {
        "bg": "#1A1A2E", "fg": "#E8E8E8",
        "card": "#16213E", "card_border": "#0F3460",
        "primary": "#E17055", "primary_light": "#FAB1A0",
        "success": "#00B894", "success_light": "#81ECEC",
        "info": "#0984E3", "info_light": "#74B9FF",
        "warning": "#FDCB6E", "danger": "#D63031",
        "text_secondary": "#A0A0A0",
        "timer_bg": "#16213E",
        "nav_active": "#E17055", "nav_inactive": "#636E72",
        "ring_bg": "#0F3460", "ring_fg": "#E17055",
    },
}


# ── 系统托盘 (Windows ctypes) ────────────────────────────

class SystemTray:
    """使用 Win32 API 实现系统托盘（仅 Windows）"""

    _WM_TRAYICON = 0x8000
    _WM_LBUTTONUP = 0x0202
    _WM_RBUTTONUP = 0x0205
    _NIF_MESSAGE = 0x00000001
    _NIF_ICON = 0x00000002
    _NIF_TIP = 0x00000004
    _NIM_ADD = 0x00000000
    _NIM_MODIFY = 0x00000001
    _NIM_DELETE = 0x00000002
    _NIF_SHOWTIP = 0x00000080

    def __init__(self, app_name="番茄钟"):
        self.app_name = app_name
        self._hwnd = None
        self._uid = 0
        self._icon_handle = None
        self._create_hidden_window()
        self._create_icon()

    def _create_hidden_window(self):
        """创建隐藏窗口用于接收托盘消息"""
        hinst = ctypes.windll.kernel32.GetModuleHandleW(None)

        # 注册窗口类
        wc = ctypes.wintypes.WNDCLASSW()
        wc.lpfnWndProc = ctypes.WINFUNCTYPE(
            ctypes.c_int64, ctypes.c_int64, ctypes.c_uint,
            ctypes.c_int64, ctypes.c_int64
        )(self._window_proc)
        wc.hInstance = hinst
        wc.lpszClassName = "PomodoroTrayWindow"
        class_atom = ctypes.windll.user32.RegisterClassW(ctypes.byref(wc))
        if class_atom == 0:
            raise ctypes.WinError()

        self._hwnd = ctypes.windll.user32.CreateWindowExW(
            0, wc.lpszClassName, "PomodoroTrayMsg",
            0, 0, 0, 0, 0, 0, 0, hinst, 0
        )

    def _window_proc(self, hwnd, msg, wparam, lparam):
        if msg == self._WM_TRAYICON:
            if lparam == self._WM_LBUTTONUP:
                if self.on_left_click:
                    self.on_left_click()
            elif lparam == self._WM_RBUTTONUP:
                if self.on_right_click:
                    self.on_right_click()
        return ctypes.windll.user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _create_icon(self):
        """创建简单的托盘图标（使用系统图标）"""
        # 从系统加载一个图标
        self._icon_handle = ctypes.windll.user32.LoadIconW(0, 32512)  # IDI_APPLICATION
        self._uid = id(self) & 0xFFFF
        self._update_icon()

    def _update_icon(self, tip_text="番茄钟"):
        nid = ctypes.create_string_buffer(556)  # NOTIFYICONDATAW size
        ctypes.windll.user32.SendMessageW.argtypes = [ctypes.c_int64, ctypes.c_uint, ctypes.c_int64, ctypes.c_int64]
        ctypes.windll.user32.PostMessageW.argtypes = [ctypes.c_int64, ctypes.c_uint, ctypes.c_int64, ctypes.c_int64]

        nid_data = (
            ctypes.c_int64(self._hwnd),
            ctypes.c_uint(self._uid),
            ctypes.c_uint(self._NIF_MESSAGE | self._NIF_ICON | self._NIF_TIP | self._NIF_SHOWTIP),
            ctypes.c_int64(self._WM_TRAYICON),
            ctypes.c_int64(self._icon_handle),
            tip_text.encode("utf-16-le") + b"\x00" * 256,
        )
        try:
            ctypes.windll.shell32.Shell_NotifyIconW(self._NIM_ADD, nid_data)
        except Exception:
            pass

    def set_tooltip(self, text):
        self._update_icon(text[:127])

    def remove(self):
        nid = (ctypes.c_int64(self._hwnd), ctypes.c_uint(self._uid), 0, 0, 0, b"")
        try:
            ctypes.windll.shell32.Shell_NotifyIconW(self._NIM_DELETE, nid)
        except Exception:
            pass
        if self._hwnd:
            ctypes.windll.user32.DestroyWindow(self._hwnd)


# ── 圆形进度条组件 ───────────────────────────────────────

class CircularProgress(tk.Canvas):
    """可绘制圆形进度条的 Canvas 组件（使用 itemconfigure 增量更新）"""

    def __init__(self, master, size=200, **kwargs):
        super().__init__(master, width=size, height=size,
                         highlightthickness=0, bg=kwargs.get("bg", "#FFFFFF"))
        self.size = size
        self.line_width = 10
        w = self.line_width
        c = size // 2

        # 一次性创建所有 Canvas 项，后续用 itemconfigure 更新
        self._ring_bg = self.create_arc(
            w, w, size - w, size - w,
            start=90, extent=360,
            outline="#DFE6E9", width=w, style="arc"
        )
        self._ring_fg = self.create_arc(
            w, w, size - w, size - w,
            start=90, extent=0,
            outline="#E17055", width=w, style="arc"
        )
        self._text = self.create_text(
            c, c, text="00:00", font=("Consolas", 36, "bold"), fill="#E17055"
        )

    def draw(self, progress=0.0, time_text="00:00"):
        self.itemconfigure(self._ring_fg, extent=-360 * min(progress, 1.0))
        self.itemconfigure(self._text, text=time_text)

    def set_colors(self, bg, fg, ring_bg, ring_fg):
        self.configure(bg=bg)
        self.itemconfigure(self._ring_bg, outline=ring_bg)
        self.itemconfigure(self._ring_fg, outline=ring_fg)
        self.itemconfigure(self._text, fill=ring_fg)


# ── 主应用 ────────────────────────────────────────────────

class PomodoroApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("FocusTomato - 番茄钟")
        self.root.geometry("860x600+200+100")
        self.root.minsize(860, 600)

        # 数据层
        self.storage = Storage()
        self.settings = self.storage.load_settings()
        self.engine = TimerEngine(self.storage)
        self._theme = THEMES[self.settings.theme]

        # 状态
        self._current_view = "timer"
        self._is_quitting = False
        self._tray_visible = False

        # 设置引擎回调
        self.engine.on_tick = self._on_tick
        self.engine.on_phase_change = self._on_phase_change
        self.engine.on_complete = self._on_phase_complete
        self.engine.on_pomodoro_count = self._on_pomodoro_count

        # 计算今日番茄数
        self._calc_today_count()

        # 构建 UI
        self._build_ui()

        # 系统托盘
        self._init_tray()

        # 绑定窗口事件
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # 如果崩溃恢复有未完成的计时，弹出提示
        if self.engine.is_paused and self.engine.remaining > 0:
            self.root.after(500, self._show_recovery_dialog)

    # ── 界面构建 ──

    def _build_ui(self):
        self.root.configure(bg=self._theme["bg"])

        # 主布局
        self._nav_frame = tk.Frame(self.root, bg=self._theme["card"], height=48)
        self._nav_frame.pack(fill="x")
        self._nav_frame.pack_propagate(False)

        self._content_frame = tk.Frame(self.root, bg=self._theme["bg"])
        self._content_frame.pack(fill="both", expand=True, padx=16, pady=(8, 16))

        # 导航
        self._build_nav()

        # 视图容器
        self._views = {}
        self._build_timer_view()
        self._build_task_view()
        self._build_stats_view()
        self._build_settings_view()
        self._show_view("timer")

    def _build_nav(self):
        for w in self._nav_frame.winfo_children():
            w.destroy()

        nav_items = [
            ("timer",  "⏱  计时"),
            ("tasks",  "📋  任务"),
            ("stats",  "📊  统计"),
            ("settings", "⚙  设置"),
        ]

        self._nav_btns = {}
        nav_left = tk.Frame(self._nav_frame, bg=self._theme["card"])
        nav_left.pack(side="left", padx=8)

        for key, label in nav_items:
            btn = tk.Label(
                nav_left, text=label, font=("Segoe UI", 11),
                bg=self._theme["card"],
                fg=self._theme["nav_active"] if key == self._current_view else self._theme["nav_inactive"],
                cursor="hand2", padx=14, pady=10
            )
            btn.pack(side="left")
            btn.bind("<Button-1>", lambda e, k=key: self._show_view(k))
            btn.bind("<Enter>", lambda e, b=btn: b.configure(fg=self._theme["primary"]))
            btn.bind("<Leave>", lambda e, b=btn, k=key: b.configure(
                fg=self._theme["nav_active"] if k == self._current_view else self._theme["nav_inactive"]
            ))
            self._nav_btns[key] = btn

        # 窗口关闭按钮在右上角
        right_frame = tk.Frame(self._nav_frame, bg=self._theme["card"])
        right_frame.pack(side="right", padx=8)

        self._minimize_btn = tk.Label(
            right_frame, text="━", font=("Segoe UI", 14),
            bg=self._theme["card"], fg=self._theme["text_secondary"],
            cursor="hand2", padx=8
        )
        self._minimize_btn.pack(side="left")
        self._minimize_btn.bind("<Button-1>", lambda e: self._on_close())

        self._close_btn = tk.Label(
            right_frame, text="✕", font=("Segoe UI", 14),
            bg=self._theme["card"], fg=self._theme["text_secondary"],
            cursor="hand2", padx=8
        )
        self._close_btn.pack(side="left")
        self._close_btn.bind("<Button-1>", lambda e: self._on_quit())

    _VIEW_BUILDERS = {
        "timer": "_build_timer_view",
        "tasks": "_build_task_view",
        "stats": "_build_stats_view",
        "settings": "_build_settings_view",
    }

    def _show_view(self, key):
        self._current_view = key
        # 更新导航高亮
        for k, btn in self._nav_btns.items():
            btn.configure(fg=self._theme["nav_active"] if k == key else self._theme["nav_inactive"])
        # 如果视图已被销毁（主题切换后），延迟重建
        if key not in self._views:
            getattr(self, self._VIEW_BUILDERS[key])()
        # 切换视图
        for k, frame in self._views.items():
            frame.pack_forget() if k != key else frame.pack(fill="both", expand=True)

    # ── 计时器视图 ──

    def _build_timer_view(self):
        frame = tk.Frame(self._content_frame, bg=self._theme["bg"])
        self._views["timer"] = frame

        # 计时器卡片
        card = tk.Frame(frame, bg=self._theme["card"],
                        highlightbackground=self._theme["card_border"],
                        highlightthickness=1)
        card.pack(pady=(20, 10), ipady=20)

        # 圆形进度
        self._ring = CircularProgress(card, size=220, bg=self._theme["timer_bg"])
        self._ring.set_colors(
            self._theme["timer_bg"], self._theme["fg"],
            self._theme["ring_bg"], self._theme["ring_fg"]
        )
        self._ring.pack(pady=(30, 5))

        # 阶段标签
        self._phase_label = tk.Label(
            card, text="准备开始", font=("Segoe UI", 14),
            bg=self._theme["timer_bg"], fg=self._theme["text_secondary"]
        )
        self._phase_label.pack()

        # 番茄计数
        self._count_label = tk.Label(
            card, text=f"今日完成: {self.engine.pomodoro_count} 个", font=("Segoe UI", 11),
            bg=self._theme["timer_bg"], fg=self._theme["text_secondary"]
        )
        self._count_label.pack(pady=(0, 10))

        # 控制按钮
        btn_frame = tk.Frame(card, bg=self._theme["timer_bg"])
        btn_frame.pack(pady=(5, 25))

        self._start_btn = self._mk_btn(btn_frame, "▶ 开始", self._on_start,
                                       self._theme["success"], "#00C9A7")
        self._start_btn.pack(side="left", padx=4)

        self._pause_btn = self._mk_btn(btn_frame, "⏸ 暂停", self._on_pause,
                                       self._theme["warning"], "#F39C12", state="disabled")
        self._pause_btn.pack(side="left", padx=4)

        self._reset_btn = self._mk_btn(btn_frame, "↺ 重置", self._on_reset,
                                       self._theme["danger"], "#E17055")
        self._reset_btn.pack(side="left", padx=4)

        self._skip_btn = self._mk_btn(btn_frame, "⏭ 跳过", self._on_skip,
                                      self._theme["text_secondary"], "#636E72")
        self._skip_btn.pack(side="left", padx=4)

        # 底部快速切换 + 任务选择
        bottom = tk.Frame(frame, bg=self._theme["bg"])
        bottom.pack(fill="x", pady=(5, 0))

        info_frame = tk.Frame(bottom, bg=self._theme["card"],
                              highlightbackground=self._theme["card_border"],
                              highlightthickness=1)
        info_frame.pack(fill="x")

        tk.Label(
            info_frame, text="当前焦点任务:", font=("Segoe UI", 10),
            bg=self._theme["card"], fg=self._theme["text_secondary"]
        ).pack(side="left", padx=(12, 4), pady=8)

        self._task_indicator = tk.Label(
            info_frame, text="无（自由番茄）", font=("Segoe UI", 10, "bold"),
            bg=self._theme["card"], fg=self._theme["primary"]
        )
        self._task_indicator.pack(side="left", pady=8)

        tk.Label(
            info_frame, text="  |  ", font=("Segoe UI", 10),
            bg=self._theme["card"], fg=self._theme["text_secondary"]
        ).pack(side="left", pady=8)

        self._phase_switch_frame = tk.Frame(info_frame, bg=self._theme["card"])
        self._phase_switch_frame.pack(side="left", pady=8)

        for p, label in [("work", "专注"), ("short_break", "短休")]:
            btn = tk.Label(
                self._phase_switch_frame, text=label,
                font=("Segoe UI", 9), cursor="hand2",
                bg=self._theme["card_border"], fg=self._theme["fg"],
                padx=8, pady=2
            )
            btn.pack(side="left", padx=2)
            btn.bind("<Button-1>", lambda e, ph=p: self._switch_phase(ph))

    def _mk_btn(self, parent, text, cmd, color, hover, state="normal", w=9):
        btn = tk.Button(
            parent, text=text, font=("Segoe UI", 10, "bold"),
            bg=color, fg="white", activebackground=hover,
            activeforeground="white", relief="flat", bd=0,
            padx=12, pady=6, cursor="hand2",
            command=cmd, state=state, width=w
        )
        btn.bind("<Enter>", lambda e, c=hover: self._btn_hover(btn, c))
        btn.bind("<Leave>", lambda e, c=color: self._btn_leave(btn, c))
        return btn

    @staticmethod
    def _btn_hover(btn, color):
        if btn["state"] != "disabled":
            btn["bg"] = color

    @staticmethod
    def _btn_leave(btn, color):
        btn["bg"] = color

    # ── 计时器控制 ──

    def _on_start(self):
        if self.engine.is_paused:
            self.engine.resume()
            self._update_btn_state()
            return
        if self.engine.is_running:
            return
        self.engine.start_phase(
            Phase.WORK,
            self.engine.current_task_id,
            self.engine.current_task_title
        )
        self._update_btn_state()

    def _on_pause(self):
        if self.engine.is_running:
            self.engine.pause()
        elif self.engine.is_paused:
            self.engine.resume()
        self._update_btn_state()

    def _on_reset(self):
        self.engine.stop()
        self.engine.current_task_id = ""
        self.engine.current_task_title = ""
        self.engine.phase = Phase.IDLE
        self._update_display()
        self._update_btn_state()
        self._phase_label.config(text="已重置")

    def _on_skip(self):
        if self.engine.is_running or self.engine.is_paused:
            self.engine.skip()

    def _switch_phase(self, phase_name):
        if self.engine.is_running:
            return
        phase_map = {"work": Phase.WORK, "short_break": Phase.SHORT_BREAK}
        self.engine.start_phase(
            phase_map[phase_name],
            self.engine.current_task_id,
            self.engine.current_task_title
        )
        self._update_btn_state()

    def _update_btn_state(self):
        is_running = self.engine.is_running
        is_paused = self.engine.is_paused
        is_active = is_running or is_paused

        self._start_btn.config(state="disabled" if is_running else "normal")
        self._pause_btn.config(
            state="normal" if is_active else "disabled",
            text="▶ 继续" if is_paused else "⏸ 暂停",
            command=self._on_resume if is_paused else self._on_pause
        )

    def _on_resume(self):
        self.engine.resume()
        self._update_btn_state()

    # ── 引擎回调 ──

    def _on_tick(self, remaining, total):
        progress = 1 - (remaining / total) if total > 0 else 0
        self._ring.draw(progress, self.engine.minutes_str())

        # 更新窗标题
        phase_names = {Phase.WORK: "工作中", Phase.SHORT_BREAK: "短休",
                       Phase.LONG_BREAK: "长休"}
        name = phase_names.get(self.engine.phase, "")
        ts = self.engine.minutes_str()
        self.root.title(f"{ts} - {name} - FocusTomato")

        # 更新托盘提示
        if self._tray:
            self._tray.set_tooltip(f"{ts} - {name}")

    def _on_phase_change(self, phase):
        phase_names = {
            Phase.WORK: "工作中 💪",
            Phase.SHORT_BREAK: "短休中 ☕",
            Phase.LONG_BREAK: "长休中 🌿",
            Phase.IDLE: "空闲",
        }
        self._phase_label.config(text=phase_names.get(phase, ""))
        self._update_display()

        if phase == Phase.WORK:
            self._ring.set_colors(
                self._theme["timer_bg"], self._theme["fg"],
                self._theme["ring_bg"], self._theme["primary"]
            )
        elif phase in (Phase.SHORT_BREAK, Phase.LONG_BREAK):
            self._ring.set_colors(
                self._theme["timer_bg"], self._theme["fg"],
                self._theme["ring_bg"], self._theme["success"]
            )

    def _on_phase_complete(self, phase, task_id):
        if phase == Phase.WORK:
            self._show_notification(
                "✅ 专注完成！",
                "休息一下吧，做做伸展 🌿"
            )
            # 自动开始休息
            if self.settings.auto_start:
                next_phase = Phase.LONG_BREAK if \
                    self.engine.cycle_count % self.settings.long_break_interval == 0 \
                    else Phase.SHORT_BREAK
                self.engine.start_phase(next_phase, task_id, self.engine.current_task_title)
            else:
                self._update_btn_state()
        else:
            self._show_notification(
                "☕ 休息结束",
                "准备开始下一轮专注吧！"
            )
            if self.settings.auto_start:
                self.engine.start_phase(Phase.WORK, task_id, self.engine.current_task_title)
            else:
                self._update_btn_state()
        self._update_display()

    def _on_pomodoro_count(self, count):
        self._count_label.config(text=f"今日完成: {count} 个")

    # ── 通知 ──

    def _show_notification(self, title, message):
        if not self.settings.notifications_enabled:
            return
        try:
            ctypes.windll.user32.MessageBoxW(0, message, title, 0x40 | 0x1000)
        except Exception:
            pass

    # ── 任务视图 ──

    def _build_task_view(self):
        frame = tk.Frame(self._content_frame, bg=self._theme["bg"])
        self._views["tasks"] = frame

        # 头部
        header = tk.Frame(frame, bg=self._theme["bg"])
        header.pack(fill="x", pady=(10, 10))
        tk.Label(
            header, text="📋 任务管理", font=("Segoe UI", 16, "bold"),
            bg=self._theme["bg"], fg=self._theme["fg"]
        ).pack(side="left")

        self._add_task_btn = tk.Button(
            header, text="+ 添加任务", font=("Segoe UI", 10),
            bg=self._theme["primary"], fg="white",
            activebackground=self._theme["primary_light"],
            relief="flat", bd=0, padx=12, pady=4, cursor="hand2",
            command=self._add_task
        )
        self._add_task_btn.pack(side="right")

        # 筛选
        filter_frame = tk.Frame(frame, bg=self._theme["bg"])
        filter_frame.pack(fill="x", pady=(0, 8))
        self._task_filter = tk.StringVar(value="all")
        for val, label in [("all", "全部"), ("todo", "待办"), ("done", "已完成")]:
            rb = tk.Radiobutton(
                filter_frame, text=label, variable=self._task_filter, value=val,
                bg=self._theme["bg"], fg=self._theme["fg"],
                selectcolor=self._theme["bg"],
                activebackground=self._theme["bg"],
                font=("Segoe UI", 10), cursor="hand2",
                command=self._refresh_task_list
            )
            rb.pack(side="left", padx=(0, 12))

        # 任务列表（滚动）
        self._task_canvas = tk.Canvas(frame, bg=self._theme["bg"],
                                       highlightthickness=0)
        self._task_scroll = ttk.Scrollbar(frame, orient="vertical",
                                           command=self._task_canvas.yview)
        self._task_list_frame = tk.Frame(self._task_canvas, bg=self._theme["bg"])
        self._task_list_frame.bind("<Configure>",
            lambda e: self._task_canvas.configure(scrollregion=self._task_canvas.bbox("all")))
        self._task_canvas.create_window((0, 0), window=self._task_list_frame, anchor="nw", width=780)
        self._task_canvas.configure(yscrollcommand=self._task_scroll.set)
        self._task_canvas.pack(side="left", fill="both", expand=True)
        self._task_scroll.pack(side="right", fill="y")

        self._refresh_task_list()

    def _refresh_task_list(self):
        for w in self._task_list_frame.winfo_children():
            w.destroy()

        tasks = self.storage.load_tasks()
        filter_val = self._task_filter.get()

        for t in reversed(tasks):
            if filter_val == "todo" and t.get("status") == "done":
                continue
            if filter_val == "done" and t.get("status") != "done":
                continue
            self._render_task_item(t)

        if not tasks:
            tk.Label(
                self._task_list_frame, text="还没有任务，点击上方「+ 添加任务」开始",
                font=("Segoe UI", 11), bg=self._theme["bg"],
                fg=self._theme["text_secondary"]
            ).pack(pady=40)

    def _render_task_item(self, t):
        item = tk.Frame(self._task_list_frame, bg=self._theme["card"],
                        highlightbackground=self._theme["card_border"],
                        highlightthickness=1)
        item.pack(fill="x", pady=3)

        # 状态切换（复选框模拟）
        status_text = "✅" if t.get("status") == "done" else "⬜"
        status_lbl = tk.Label(item, text=status_text, font=("Segoe UI", 14),
                              bg=self._theme["card"], cursor="hand2")
        status_lbl.pack(side="left", padx=(10, 5), pady=8)
        status_lbl.bind("<Button-1>", lambda e, tid=t["id"], cur=t.get("status"):
                        self._toggle_task(tid, cur))

        # 标题
        title_fg = self._theme["text_secondary"] if t.get("status") == "done" else self._theme["fg"]
        title_font = ("Segoe UI", 11, "overstrike" if t.get("status") == "done" else "normal")
        tk.Label(
            item, text=t.get("title", ""), font=title_font,
            bg=self._theme["card"], fg=title_fg
        ).pack(side="left", padx=5, pady=8)

        # 番茄计数
        done = t.get("completed_pomodoros", 0)
        estimated = t.get("estimated_pomodoros", 0)
        prog_text = f"🍅 {done}" + (f"/{estimated}" if estimated else "")
        tk.Label(
            item, text=prog_text, font=("Segoe UI", 10),
            bg=self._theme["card"], fg=self._theme["primary"]
        ).pack(side="right", padx=5, pady=8)

        # 设为焦点任务
        focus_btn = tk.Label(
            item, text="🎯 专注", font=("Segoe UI", 9),
            bg=self._theme["success"], fg="white", padx=8, pady=2,
            cursor="hand2"
        )
        focus_btn.pack(side="right", padx=5, pady=8)
        focus_btn.bind("<Button-1>", lambda e, tid=t["id"], tt=t.get("title", ""):
                       self._set_focus_task(tid, tt))

        # 编辑/删除
        edit_btn = tk.Label(item, text="✏️", font=("Segoe UI", 10),
                            bg=self._theme["card"], cursor="hand2")
        edit_btn.pack(side="right", padx=2, pady=8)
        edit_btn.bind("<Button-1>", lambda e, tt=t: self._edit_task(tt))

        del_btn = tk.Label(item, text="🗑️", font=("Segoe UI", 10),
                           bg=self._theme["card"], cursor="hand2")
        del_btn.pack(side="right", padx=(2, 10), pady=8)
        del_btn.bind("<Button-1>", lambda e, tid=t["id"]: self._delete_task(tid))

    def _add_task(self):
        title = simpledialog.askstring("添加任务", "任务名称:", parent=self.root)
        if not title:
            return
        estimated = simpledialog.askinteger("添加任务", "预计番茄数（0=不设限制）:",
                                            minvalue=0, maxvalue=99, parent=self.root)
        group = simpledialog.askstring("添加任务", "分组（可选，留空跳过）:", parent=self.root)

        tasks = self.storage.load_tasks()
        tasks.append({
            "id": str(uuid.uuid4()),
            "title": title.strip(),
            "estimated_pomodoros": estimated or 0,
            "completed_pomodoros": 0,
            "status": "todo",
            "group": group.strip() if group else "",
            "created_at": datetime.now().isoformat(),
        })
        self.storage.save_tasks(tasks)
        self._refresh_task_list()

    def _edit_task(self, t):
        title = simpledialog.askstring("编辑任务", "任务名称:",
                                       initialvalue=t.get("title", ""), parent=self.root)
        if not title:
            return
        estimated = simpledialog.askinteger("编辑任务", "预计番茄数:",
                                            minvalue=0, maxvalue=99,
                                            initialvalue=t.get("estimated_pomodoros", 0),
                                            parent=self.root)
        tasks = self.storage.load_tasks()
        for task in tasks:
            if task["id"] == t["id"]:
                task["title"] = title.strip()
                task["estimated_pomodoros"] = estimated or 0
                break
        self.storage.save_tasks(tasks)
        self._refresh_task_list()

    def _delete_task(self, task_id):
        if not messagebox.askyesno("确认删除", "确定要删除这个任务吗？", parent=self.root):
            return
        tasks = self.storage.load_tasks()
        tasks = [t for t in tasks if t["id"] != task_id]
        self.storage.save_tasks(tasks)
        self._refresh_task_list()
        # 如果删除的是当前焦点任务
        if self.engine.current_task_id == task_id:
            self.engine.current_task_id = ""
            self.engine.current_task_title = ""
            self._task_indicator.config(text="无（自由番茄）")

    def _toggle_task(self, task_id, current_status):
        tasks = self.storage.load_tasks()
        for t in tasks:
            if t["id"] == task_id:
                t["status"] = "done" if current_status == "todo" else "todo"
                break
        self.storage.save_tasks(tasks)
        self._refresh_task_list()

    def _set_focus_task(self, task_id, title):
        self.engine.current_task_id = task_id
        self.engine.current_task_title = title
        self._task_indicator.config(text=title)
        # 切换到计时视图
        self._show_view("timer")

    # ── 统计视图 ──

    def _build_stats_view(self):
        frame = tk.Frame(self._content_frame, bg=self._theme["bg"])
        self._views["stats"] = frame

        tk.Label(
            frame, text="📊 统计概览", font=("Segoe UI", 16, "bold"),
            bg=self._theme["bg"], fg=self._theme["fg"]
        ).pack(anchor="w", pady=(10, 15))

        # 统计卡片
        card_frame = tk.Frame(frame, bg=self._theme["bg"])
        card_frame.pack(fill="x")

        self._stat_cards = {}
        stats = [
            ("today", "今日番茄", "0"),
            ("today_time", "今日专注", "0 分钟"),
            ("streak", "连续天数", "0 天"),
            ("total", "总计番茄", "0"),
        ]
        for key, label, value in stats:
            c = tk.Frame(card_frame, bg=self._theme["card"],
                         highlightbackground=self._theme["card_border"],
                         highlightthickness=1, width=180, height=90)
            c.pack(side="left", padx=5, fill="x", expand=True)
            c.pack_propagate(False)
            tk.Label(c, text=label, font=("Segoe UI", 10),
                     bg=self._theme["card"], fg=self._theme["text_secondary"]
                     ).pack(pady=(12, 0))
            val_lbl = tk.Label(c, text=value, font=("Segoe UI", 20, "bold"),
                               bg=self._theme["card"], fg=self._theme["primary"])
            val_lbl.pack()
            self._stat_cards[key] = val_lbl

        # 7 天柱状图
        chart_frame = tk.Frame(frame, bg=self._theme["card"],
                               highlightbackground=self._theme["card_border"],
                               highlightthickness=1)
        chart_frame.pack(fill="both", expand=True, pady=(15, 0))

        tk.Label(
            chart_frame, text="近 7 天专注统计", font=("Segoe UI", 12, "bold"),
            bg=self._theme["card"], fg=self._theme["fg"]
        ).pack(anchor="w", padx=12, pady=(10, 5))

        self._chart_canvas = tk.Canvas(
            chart_frame, bg=self._theme["card"], highlightthickness=0,
            height=200
        )
        self._chart_canvas.pack(fill="x", padx=12, pady=(0, 10))

        self._refresh_stats()

    def _refresh_stats(self):
        today_sessions = self.storage.get_today_completed_work_sessions()
        all_work = self.storage.get_completed_work_sessions()

        today_count = len(today_sessions)
        today_minutes = sum(s.get("duration_minutes", 0) for s in today_sessions)
        self._stat_cards["today"].config(text=str(today_count))
        self._stat_cards["today_time"].config(text=f"{today_minutes} 分钟")
        self._stat_cards["total"].config(text=str(len(all_work)))

        # 连续天数
        dates = self.storage.get_work_session_dates()
        streak = 0
        for i in range(365):
            if (date.today() - timedelta(days=i)).isoformat() in dates:
                streak += 1
            else:
                break
        self._stat_cards["streak"].config(text=f"{streak} 天")

        # 绘制 7 天柱状图
        self._draw_weekly_chart(self.storage.get_daily_counts(7))

    def _draw_weekly_chart(self, daily):
        self._chart_canvas.delete("all")
        w = self._chart_canvas.winfo_width() or 760
        h = 180
        padding = {"left": 40, "right": 20, "top": 20, "bottom": 30}
        chart_w = w - padding["left"] - padding["right"]
        chart_h = h - padding["top"] - padding["bottom"]

        max_val = max(daily.values()) or 1
        bar_w = chart_w / len(daily) * 0.6
        gap = chart_w / len(daily)

        for i, (d, count) in enumerate(sorted(daily.items())):
            x = padding["left"] + gap * i + (gap - bar_w) / 2
            bar_h = (count / max_val) * chart_h
            y = padding["top"] + chart_h - bar_h

            # 柱体
            color = self._theme["primary_light"] if count > 0 else self._theme["card_border"]
            self._chart_canvas.create_rectangle(
                x, y, x + bar_w, padding["top"] + chart_h,
                fill=color, outline="", width=0
            )

            # 数值
            if count > 0:
                self._chart_canvas.create_text(
                    x + bar_w / 2, y - 5,
                    text=str(count), font=("Segoe UI", 8),
                    fill=self._theme["primary"], anchor="s"
                )

            # 日期标签
            short = d[5:]  # MM-DD
            self._chart_canvas.create_text(
                x + bar_w / 2, padding["top"] + chart_h + 10,
                text=short, font=("Segoe UI", 8),
                fill=self._theme["text_secondary"], anchor="n"
            )

    def _calc_today_count(self):
        s = self.storage.get_today_completed_work_sessions()
        self.engine.pomodoro_count = len(s)
        return self.engine.pomodoro_count

    # ── 设置视图 ──

    def _build_settings_view(self):
        frame = tk.Frame(self._content_frame, bg=self._theme["bg"])
        self._views["settings"] = frame

        tk.Label(
            frame, text="⚙ 设置", font=("Segoe UI", 16, "bold"),
            bg=self._theme["bg"], fg=self._theme["fg"]
        ).pack(anchor="w", pady=(10, 15))

        # 设置卡片
        card = tk.Frame(frame, bg=self._theme["card"],
                        highlightbackground=self._theme["card_border"],
                        highlightthickness=1)
        card.pack(fill="x")

        s = self.settings
        self._settings_widgets = {}

        def add_setting(row_frame, label, widget_builder, key):
            tk.Label(row_frame, text=label, font=("Segoe UI", 10),
                     bg=self._theme["card"], fg=self._theme["fg"]
                     ).pack(side="left", padx=(12, 10), pady=6)
            w = widget_builder(row_frame)
            w.pack(side="right", padx=12, pady=6)
            self._settings_widgets[key] = w

        # 计时规则
        sep1 = tk.Label(card, text="⏱ 计时规则", font=("Segoe UI", 11, "bold"),
                       bg=self._theme["card"], fg=self._theme["fg"])
        sep1.pack(fill="x", padx=12, pady=(12, 0))

        rows = [
            ("专注时长 (分钟):", lambda p: tk.Spinbox(p, from_=1, to=120, width=5,
                textvariable=(v := tk.IntVar(value=s.work_minutes)),
                command=lambda: self._on_setting_change("work_minutes", v.get())),
             "work_minutes"),
            ("短休时长 (分钟):", lambda p: tk.Spinbox(p, from_=1, to=60, width=5,
                textvariable=(v := tk.IntVar(value=s.short_break_minutes)),
                command=lambda: self._on_setting_change("short_break_minutes", v.get())),
             "short_break_minutes"),
            ("长休时长 (分钟):", lambda p: tk.Spinbox(p, from_=1, to=120, width=5,
                textvariable=(v := tk.IntVar(value=s.long_break_minutes)),
                command=lambda: self._on_setting_change("long_break_minutes", v.get())),
             "long_break_minutes"),
            ("长休间隔 (番茄数):", lambda p: tk.Spinbox(p, from_=1, to=10, width=5,
                textvariable=(v := tk.IntVar(value=s.long_break_interval)),
                command=lambda: self._on_setting_change("long_break_interval", v.get())),
             "long_break_interval"),
        ]

        for label, builder, key in rows:
            r = tk.Frame(card, bg=self._theme["card"])
            r.pack(fill="x")
            add_setting(r, label, builder, key)

        # 行为
        sep2 = tk.Label(card, text="🎯 行为", font=("Segoe UI", 11, "bold"),
                       bg=self._theme["card"], fg=self._theme["fg"])
        sep2.pack(fill="x", padx=12, pady=(12, 0))

        self._auto_start_var = tk.BooleanVar(value=s.auto_start)
        auto_ck = tk.Checkbutton(card, text="自动开始下一阶段",
                                 variable=self._auto_start_var,
                                 bg=self._theme["card"], fg=self._theme["fg"],
                                 selectcolor=self._theme["bg"],
                                 activebackground=self._theme["card"],
                                 command=lambda: self._on_setting_change("auto_start", self._auto_start_var.get()))
        auto_ck.pack(anchor="w", padx=12, pady=4)

        # 通知与声音
        sep3 = tk.Label(card, text="🔔 通知与声音", font=("Segoe UI", 11, "bold"),
                       bg=self._theme["card"], fg=self._theme["fg"])
        sep3.pack(fill="x", padx=12, pady=(12, 0))

        self._notif_var = tk.BooleanVar(value=s.notifications_enabled)
        notif_ck = tk.Checkbutton(card, text="启用通知",
                                  variable=self._notif_var,
                                  bg=self._theme["card"], fg=self._theme["fg"],
                                  selectcolor=self._theme["bg"],
                                  activebackground=self._theme["card"],
                                  command=lambda: self._on_setting_change("notifications_enabled", self._notif_var.get()))
        notif_ck.pack(anchor="w", padx=12, pady=4)

        # 外观
        sep4 = tk.Label(card, text="🎨 外观", font=("Segoe UI", 11, "bold"),
                       bg=self._theme["card"], fg=self._theme["fg"])
        sep4.pack(fill="x", padx=12, pady=(12, 0))

        theme_frame = tk.Frame(card, bg=self._theme["card"])
        theme_frame.pack(fill="x", padx=12, pady=4)
        tk.Label(theme_frame, text="主题:", font=("Segoe UI", 10),
                bg=self._theme["card"], fg=self._theme["fg"]).pack(side="left")
        self._theme_var = tk.StringVar(value=s.theme)
        for val, label in [("light", "浅色"), ("dark", "深色")]:
            rb = tk.Radiobutton(theme_frame, text=label, variable=self._theme_var,
                                value=val, bg=self._theme["card"], fg=self._theme["fg"],
                                selectcolor=self._theme["bg"],
                                activebackground=self._theme["card"],
                                command=lambda: self._on_theme_change())
            rb.pack(side="left", padx=(10, 0))

        # 底部留白
        tk.Label(card, text="", bg=self._theme["card"]).pack(pady=10)

    def _on_setting_change(self, key, value):
        setattr(self.settings, key, value)
        self.storage.save_settings(self.settings)
        # 同步到引擎
        self.engine.settings = self.settings

    def _on_theme_change(self):
        self.settings.theme = self._theme_var.get()
        self.storage.save_settings(self.settings)
        self._theme = THEMES[self.settings.theme]
        self._apply_theme()

    def _apply_theme(self):
        self.root.configure(bg=self._theme["bg"])
        self._nav_frame.configure(bg=self._theme["card"])
        self._content_frame.configure(bg=self._theme["bg"])
        self._build_nav()
        # 销毁非当前视图，当前视图立即重建，其余视图延迟重建
        current = self._current_view
        for key in list(self._views.keys()):
            if key != current:
                self._views[key].destroy()
            else:
                self._views[key].destroy()
        self._views.clear()
        getattr(self, self._VIEW_BUILDERS[current])()
        self._views[current].pack(fill="both", expand=True)
        self._update_display()

    # ── 系统托盘 ──

    def _init_tray(self):
        try:
            self._tray = SystemTray("FocusTomato")
            self._tray.on_left_click = self._toggle_window
            self._tray.on_right_click = self._show_tray_menu
            self._tray.set_tooltip("FocusTomato - 番茄钟")
            self._tray_visible = True
        except Exception:
            self._tray = None
            self._tray_visible = False

    def _toggle_window(self):
        if self.root.state() == "withdrawn" or self.root.state() == "iconic":
            self.root.deiconify()
            self.root.lift()
        else:
            self.root.withdraw()

    def _show_tray_menu(self):
        """右键弹出简易菜单（通过 tkinter 的 Menu，需在主线程）"""
        self.root.after(0, self._do_tray_menu)

    def _do_tray_menu(self):
        menu = tk.Menu(self.root, tearoff=0, bg=self._theme["card"],
                       fg=self._theme["fg"])
        menu.add_command(label="显示主窗口", command=lambda: self.root.deiconify())
        if self.engine.is_running:
            menu.add_command(label="暂停计时", command=self._on_pause)
        else:
            menu.add_command(label="开始计时", command=self._on_start)
        menu.add_command(label="重置", command=self._on_reset)
        menu.add_separator()
        menu.add_command(label="退出", command=self._on_quit)
        # 在鼠标位置弹出
        try:
            x = self.root.winfo_pointerx()
            y = self.root.winfo_pointery()
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def _on_close(self):
        if self.settings.minimize_to_tray and self._tray_visible:
            self.root.withdraw()
        else:
            self._on_quit()

    def _on_quit(self):
        if self._is_quitting:
            return
        self._is_quitting = True
        self.engine.cleanup()
        if self._tray:
            self._tray.remove()
        self.root.destroy()

    # ── 恢复对话框 ──

    def _show_recovery_dialog(self):
        resp = messagebox.askyesnocancel(
            "恢复计时",
            f"检测到未完成的计时（{self.engine.minutes_str()}）\n是否恢复？\n\n"
            "「是」= 恢复并继续\n「否」= 丢弃\n「取消」= 暂不操作",
            parent=self.root
        )
        if resp is True:
            self._update_display()
            self._update_btn_state()
            self._phase_label.config(text="已恢复 ⏸")
        elif resp is False:
            self.engine.stop()
            self._update_display()

    # ── 显示更新 ──

    def _update_display(self):
        if self.engine.phase != Phase.IDLE:
            self._ring.draw(self.engine.progress(), self.engine.minutes_str())
        else:
            work_m = self.settings.work_minutes
            self._ring.draw(0.0, f"{work_m:02d}:00")

        task_text = self.engine.current_task_title or "无（自由番茄）"
        self._task_indicator.config(text=task_text)
        self._calc_today_count()
        self._count_label.config(text=f"今日完成: {self.engine.pomodoro_count} 个")

        if "stats" in self._views:
            self._refresh_stats()

    def run(self):
        self.root.mainloop()
