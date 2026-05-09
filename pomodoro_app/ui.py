"""番茄钟用户界面 - 基于 tkinter 的主窗口及所有视图"""

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import uuid
import ctypes
import ctypes.wintypes
from datetime import datetime, date, timedelta

from .engine import Phase, TimerEngine, Storage, AppSettings


# ── 主题配色（温暖有机番茄调）──────────────────────────

THEMES = {
    "light": {
        "bg": "#F5EDE8",           # 暖奶油背景
        "fg": "#3D2C2A",           # 暖炭灰文字
        "card": "#FFF8F3",         # 暖白卡片
        "card_border": "#E8DDD4",  # 暖米色边框
        "primary": "#D94A3D",      # 番茄红主色
        "primary_light": "#F0A89E", # 浅番茄红
        "accent": "#C17A5E",       # 陶土色点缀
        "success": "#8FAE7A",      # 橄榄绿
        "success_light": "#C4DDB5", # 浅橄榄绿
        "info": "#B8A08E",         # 暖灰褐
        "warning": "#E8B87A",      # 暖琥珀
        "danger": "#C0392B",       # 深红
        "text_secondary": "#9B8070", # 暖褐副文本
        "timer_bg": "#FFF8F3",
        "nav_active": "#D94A3D",
        "nav_inactive": "#B8A08E",
        "nav_bg": "#FFF8F3",
        "ring_bg": "#E8DDD4",
        "ring_fg": "#D94A3D",
        "button_text": "#FFF8F3",
        "hover_overlay": "#F0E6DE",
        "section_title": "#D94A3D",
        "chart_bar": "#D94A3D",
        "chart_bar_empty": "#E8DDD4",
    },
    "dark": {
        "bg": "#2A2020",           # 深暖底色
        "fg": "#EDE0D4",           # 暖奶油文字
        "card": "#3D2C2A",         # 暖深色卡片
        "card_border": "#5A4038",  # 深暖边框
        "primary": "#E8604A",      # 亮番茄红
        "primary_light": "#D96A58",
        "accent": "#C17A5E",       # 陶土色
        "success": "#8FAE7A",      # 橄榄绿
        "success_light": "#6B8A5A",
        "info": "#A08070",
        "warning": "#D4A060",
        "danger": "#E05040",
        "text_secondary": "#A08070",
        "timer_bg": "#3D2C2A",
        "nav_active": "#E8604A",
        "nav_inactive": "#7A6055",
        "nav_bg": "#3D2C2A",
        "ring_bg": "#5A4038",
        "ring_fg": "#E8604A",
        "button_text": "#FFF8F3",
        "hover_overlay": "#4A3532",
        "section_title": "#E8604A",
        "chart_bar": "#E8604A",
        "chart_bar_empty": "#5A4038",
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
    """可绘制圆形进度条的 Canvas 组件（温暖有机风格）"""

    def __init__(self, master, size=220, **kwargs):
        super().__init__(master, width=size, height=size,
                         highlightthickness=0, bg=kwargs.get("bg", "#FFF8F3"))
        self.size = size
        self.line_width = 12
        w = self.line_width
        c = size // 2
        r = (size - w) // 2

        # 外圈装饰性细环（增添层次感）
        self._outer_ring = self.create_oval(
            w - 6, w - 6, size - w + 6, size - w + 6,
            outline="#E8DDD4", width=1, dash=(4, 4)
        )

        # 背景弧环
        self._ring_bg = self.create_arc(
            w, w, size - w, size - w,
            start=90, extent=360,
            outline="#E8DDD4", width=w, style="arc"
        )
        # 前景进度弧环
        self._ring_fg = self.create_arc(
            w, w, size - w, size - w,
            start=90, extent=0,
            outline="#D94A3D", width=w, style="arc"
        )
        # 中心大号时间文字
        self._text = self.create_text(
            c, c - 8, text="25:00",
            font=("Georgia", 40, "bold"), fill="#D94A3D"
        )
        # 阶段副标题
        self._subtitle = self.create_text(
            c, c + 30, text="准备开始",
            font=("Georgia", 13), fill="#9B8070"
        )

    def draw(self, progress=0.0, time_text="25:00", subtitle="准备开始"):
        self.itemconfigure(self._ring_fg, extent=-360 * min(progress, 1.0))
        self.itemconfigure(self._text, text=time_text)
        self.itemconfigure(self._subtitle, text=subtitle)

    def set_colors(self, bg, fg, ring_bg, ring_fg, secondary):
        self.configure(bg=bg)
        self.itemconfigure(self._outer_ring, outline=secondary or ring_bg)
        self.itemconfigure(self._ring_bg, outline=ring_bg)
        self.itemconfigure(self._ring_fg, outline=ring_fg)
        self.itemconfigure(self._text, fill=ring_fg)
        self.itemconfigure(self._subtitle, fill=secondary or fg)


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
        self._nav_frame = tk.Frame(self.root, bg=self._theme["nav_bg"], height=46)
        self._nav_frame.pack(fill="x")
        self._nav_frame.pack_propagate(False)

        # 导航下方细装饰线
        self._nav_line = tk.Frame(self.root, bg=self._theme["card_border"], height=1)
        self._nav_line.pack(fill="x")

        self._content_frame = tk.Frame(self.root, bg=self._theme["bg"])
        self._content_frame.pack(fill="both", expand=True, padx=20, pady=(12, 20))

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
            ("timer",  "计时"),
            ("tasks",  "任务"),
            ("stats",  "统计"),
            ("settings", "设置"),
        ]

        self._nav_btns = {}
        nav_left = tk.Frame(self._nav_frame, bg=self._theme["nav_bg"])
        nav_left.pack(side="left", padx=4)

        for key, label in nav_items:
            btn = tk.Label(
                nav_left, text=label, font=("Georgia", 12),
                bg=self._theme["nav_bg"],
                fg=self._theme["nav_active"] if key == self._current_view else self._theme["nav_inactive"],
                cursor="hand2", padx=18, pady=12
            )
            btn.pack(side="left")
            btn.bind("<Button-1>", lambda e, k=key: self._show_view(k))
            btn.bind("<Enter>", lambda e, b=btn: b.configure(fg=self._theme["primary"]))
            btn.bind("<Leave>", lambda e, b=btn, k=key: b.configure(
                fg=self._theme["nav_active"] if k == self._current_view else self._theme["nav_inactive"]
            ))
            self._nav_btns[key] = btn

        # 窗口关闭按钮在右上角
        right_frame = tk.Frame(self._nav_frame, bg=self._theme["nav_bg"])
        right_frame.pack(side="right", padx=8)

        self._close_btn = tk.Label(
            right_frame, text="✕", font=("Georgia", 14),
            bg=self._theme["nav_bg"], fg=self._theme["text_secondary"],
            cursor="hand2", padx=12
        )
        self._close_btn.pack(side="left")
        self._close_btn.bind("<Button-1>", lambda e: self._on_close())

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

        # 中心区域（垂直居中）
        center = tk.Frame(frame, bg=self._theme["bg"])
        center.pack(expand=True)

        # 计时器卡片
        card = tk.Frame(center, bg=self._theme["card"])
        card.pack(pady=(10, 5))

        # 圆形进度（内嵌阶段文字）
        self._ring = CircularProgress(card, size=230, bg=self._theme["timer_bg"])
        self._ring.set_colors(
            self._theme["timer_bg"], self._theme["fg"],
            self._theme["ring_bg"], self._theme["ring_fg"],
            self._theme["text_secondary"]
        )
        self._ring.pack(pady=(25, 5))

        # 番茄计数（小巧精致）
        self._count_label = tk.Label(
            card, text=f"今日完成  {self.engine.pomodoro_count} 个", font=("Georgia", 10),
            bg=self._theme["timer_bg"], fg=self._theme["text_secondary"]
        )
        self._count_label.pack(pady=(0, 18))

        # 控制按钮
        btn_frame = tk.Frame(card, bg=self._theme["timer_bg"])
        btn_frame.pack(pady=(0, 25))

        self._start_btn = self._mk_btn(btn_frame, "开始", self._on_start,
                                       self._theme["success"], "#7A9E6D")
        self._start_btn.pack(side="left", padx=5)

        self._pause_btn = self._mk_btn(btn_frame, "暂停", self._on_pause,
                                       self._theme["warning"], "#D4A060", state="disabled")
        self._pause_btn.pack(side="left", padx=5)

        self._reset_btn = self._mk_btn(btn_frame, "重置", self._on_reset,
                                       self._theme["accent"], "#A06040")
        self._reset_btn.pack(side="left", padx=5)

        self._skip_btn = self._mk_btn(btn_frame, "跳过", self._on_skip,
                                      self._theme["info"], "#A08070")
        self._skip_btn.pack(side="left", padx=5)

        # 底部信息栏
        bottom = tk.Frame(frame, bg=self._theme["bg"])
        bottom.pack(fill="x")

        info_frame = tk.Frame(bottom, bg=self._theme["card"])
        info_frame.pack(fill="x")

        # 左侧焦点任务
        task_area = tk.Frame(info_frame, bg=self._theme["card"])
        task_area.pack(side="left", padx=14, pady=10)

        tk.Label(
            task_area, text="焦点", font=("Georgia", 9),
            bg=self._theme["card"], fg=self._theme["text_secondary"]
        ).pack(side="left")

        self._task_indicator = tk.Label(
            task_area, text="自由番茄", font=("Georgia", 10, "bold"),
            bg=self._theme["card"], fg=self._theme["primary"]
        )
        self._task_indicator.pack(side="left", padx=(6, 0))

        # 右侧快速切换
        switch_area = tk.Frame(info_frame, bg=self._theme["card"])
        switch_area.pack(side="right", padx=14, pady=10)

        tk.Label(
            switch_area, text="快速切换  ", font=("Georgia", 9),
            bg=self._theme["card"], fg=self._theme["text_secondary"]
        ).pack(side="left")

        for p, label in [("work", "专注"), ("short_break", "短休")]:
            btn = tk.Label(
                switch_area, text=label,
                font=("Georgia", 10), cursor="hand2",
                bg=self._theme["card_border"], fg=self._theme["fg"],
                padx=10, pady=3
            )
            btn.pack(side="left", padx=3)
            btn.bind("<Button-1>", lambda e, ph=p: self._switch_phase(ph))
            btn.bind("<Enter>", lambda e, b=btn: b.configure(bg=self._theme["primary"], fg="white"))
            btn.bind("<Leave>", lambda e, b=btn: b.configure(
                bg=self._theme["card_border"], fg=self._theme["fg"]))

    def _mk_btn(self, parent, text, cmd, color, hover, state="normal", w=8):
        btn = tk.Button(
            parent, text=text, font=("Georgia", 11),
            bg=color, fg=self._theme["button_text"],
            activebackground=hover,
            activeforeground=self._theme["button_text"],
            relief="flat", bd=0,
            padx=18, pady=7, cursor="hand2",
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
            text="继续" if is_paused else "暂停",
            command=self._on_resume if is_paused else self._on_pause
        )

    def _on_resume(self):
        self.engine.resume()
        self._update_btn_state()

    # ── 引擎回调 ──

    def _on_tick(self, remaining, total):
        progress = 1 - (remaining / total) if total > 0 else 0
        phase_names = {Phase.WORK: "专注中", Phase.SHORT_BREAK: "短休",
                       Phase.LONG_BREAK: "长休"}
        name = phase_names.get(self.engine.phase, "")
        self._ring.draw(progress, self.engine.minutes_str(), name)

        # 更新窗标题
        ts = self.engine.minutes_str()
        self.root.title(f"{ts} - {name} - FocusTomato")

        # 更新托盘提示
        if self._tray:
            self._tray.set_tooltip(f"{ts} - {name}")

    def _on_phase_change(self, phase):
        phase_names = {
            Phase.WORK: "专注中",
            Phase.SHORT_BREAK: "短休",
            Phase.LONG_BREAK: "长休",
            Phase.IDLE: "空闲",
        }
        self._update_display()

        if phase == Phase.WORK:
            self._ring.set_colors(
                self._theme["timer_bg"], self._theme["fg"],
                self._theme["ring_bg"], self._theme["primary"],
                self._theme["text_secondary"]
            )
        elif phase in (Phase.SHORT_BREAK, Phase.LONG_BREAK):
            self._ring.set_colors(
                self._theme["timer_bg"], self._theme["fg"],
                self._theme["ring_bg"], self._theme["success"],
                self._theme["text_secondary"]
            )

    def _on_phase_complete(self, phase, task_id):
        if phase == Phase.WORK:
            self._show_notification(
                "专注完成！",
                "休息一下吧，做做伸展"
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
                "休息结束",
                "准备开始下一轮专注吧！"
            )
            if self.settings.auto_start:
                self.engine.start_phase(Phase.WORK, task_id, self.engine.current_task_title)
            else:
                self._update_btn_state()
        self._update_display()

    def _on_pomodoro_count(self, count):
        self._count_label.config(text=f"今日完成  {count} 个")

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
        header.pack(fill="x", pady=(5, 12))
        tk.Label(
            header, text="任务", font=("Georgia", 18, "bold"),
            bg=self._theme["bg"], fg=self._theme["fg"]
        ).pack(side="left")

        self._add_task_btn = tk.Button(
            header, text="+ 新建", font=("Georgia", 11),
            bg=self._theme["primary"], fg=self._theme["button_text"],
            activebackground=self._theme["primary_light"],
            relief="flat", bd=0, padx=14, pady=4, cursor="hand2",
            command=self._add_task
        )
        self._add_task_btn.pack(side="right")

        # 筛选
        filter_frame = tk.Frame(frame, bg=self._theme["bg"])
        filter_frame.pack(fill="x", pady=(0, 10))
        self._task_filter = tk.StringVar(value="all")
        for val, label in [("all", "全部"), ("todo", "待办"), ("done", "已完成")]:
            rb = tk.Radiobutton(
                filter_frame, text=label, variable=self._task_filter, value=val,
                bg=self._theme["bg"], fg=self._theme["fg"],
                selectcolor=self._theme["bg"],
                activebackground=self._theme["bg"],
                font=("Georgia", 10), cursor="hand2",
                command=self._refresh_task_list
            )
            rb.pack(side="left", padx=(0, 16))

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
                self._task_list_frame, text="还没有任务，点击上方「+ 新建」开始",
                font=("Georgia", 11), bg=self._theme["bg"],
                fg=self._theme["text_secondary"]
            ).pack(pady=40)

    def _render_task_item(self, t):
        item = tk.Frame(self._task_list_frame, bg=self._theme["card"])
        item.pack(fill="x", pady=3)

        is_done = t.get("status") == "done"

        # 状态切换（番茄图标替代复选框）
        status_text = "🍅" if is_done else "○"
        status_lbl = tk.Label(item, text=status_text, font=("Georgia", 13),
                              bg=self._theme["card"],
                              fg=self._theme["primary"] if is_done else self._theme["text_secondary"],
                              cursor="hand2")
        status_lbl.pack(side="left", padx=(12, 8), pady=10)
        status_lbl.bind("<Button-1>", lambda e, tid=t["id"], cur=t.get("status"):
                        self._toggle_task(tid, cur))

        # 标题
        title_fg = self._theme["text_secondary"] if is_done else self._theme["fg"]
        title_font = ("Georgia", 11, "overstrike" if is_done else "normal")
        tk.Label(
            item, text=t.get("title", ""), font=title_font,
            bg=self._theme["card"], fg=title_fg
        ).pack(side="left", padx=5, pady=10)

        # 番茄计数
        done = t.get("completed_pomodoros", 0)
        tk.Label(
            item, text=f"  {done}", font=("Georgia", 11),
            bg=self._theme["card"], fg=self._theme["primary"]
        ).pack(side="right", padx=(2, 8), pady=10)

        tk.Label(
            item, text="🍅", font=("Georgia", 9),
            bg=self._theme["card"], fg=self._theme["primary"]
        ).pack(side="right", pady=10)

        # 编辑/删除
        edit_btn = tk.Label(item, text="✎", font=("Georgia", 12),
                            bg=self._theme["card"],
                            fg=self._theme["text_secondary"], cursor="hand2")
        edit_btn.pack(side="right", padx=6, pady=10)
        edit_btn.bind("<Button-1>", lambda e, tt=t: self._edit_task(tt))

        del_btn = tk.Label(item, text="✕", font=("Georgia", 12),
                           bg=self._theme["card"],
                           fg=self._theme["text_secondary"], cursor="hand2")
        del_btn.pack(side="right", padx=(2, 12), pady=10)
        del_btn.bind("<Button-1>", lambda e, tid=t["id"]: self._delete_task(tid))

        # 设为焦点任务（绿色圆点风格）
        focus_btn = tk.Label(
            item, text="专注", font=("Georgia", 9),
            bg=self._theme["success"] if not is_done else self._theme["card_border"],
            fg=self._theme["button_text"] if not is_done else self._theme["text_secondary"],
            padx=10, pady=3, cursor="hand2"
        )
        focus_btn.pack(side="right", padx=8, pady=10)
        if not is_done:
            focus_btn.bind("<Button-1>", lambda e, tid=t["id"], tt=t.get("title", ""):
                           self._set_focus_task(tid, tt))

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
            frame, text="统计", font=("Georgia", 18, "bold"),
            bg=self._theme["bg"], fg=self._theme["fg"]
        ).pack(anchor="w", pady=(5, 15))

        # 统计卡片行
        card_frame = tk.Frame(frame, bg=self._theme["bg"])
        card_frame.pack(fill="x")

        self._stat_cards = {}
        stats = [
            ("today", "今日完成", "0"),
            ("today_time", "专注时长", "0 分钟"),
            ("streak", "连续天数", "0 天"),
            ("total", "总计", "0"),
        ]
        for key, label, value in stats:
            c = tk.Frame(card_frame, bg=self._theme["card"],
                         highlightbackground=self._theme["card_border"],
                         highlightthickness=1, width=180, height=85)
            c.pack(side="left", padx=5, fill="x", expand=True)
            c.pack_propagate(False)
            tk.Label(c, text=label, font=("Georgia", 9),
                     bg=self._theme["card"], fg=self._theme["text_secondary"]
                     ).pack(pady=(10, 0))
            val_lbl = tk.Label(c, text=value, font=("Georgia", 22, "bold"),
                               bg=self._theme["card"], fg=self._theme["primary"])
            val_lbl.pack()
            self._stat_cards[key] = val_lbl

        # 7 天柱状图
        chart_frame = tk.Frame(frame, bg=self._theme["card"])
        chart_frame.pack(fill="both", expand=True, pady=(15, 0))

        tk.Label(
            chart_frame, text="近 7 天", font=("Georgia", 13, "bold"),
            bg=self._theme["card"], fg=self._theme["fg"]
        ).pack(anchor="w", padx=14, pady=(12, 5))

        self._chart_canvas = tk.Canvas(
            chart_frame, bg=self._theme["card"], highlightthickness=0,
            height=200
        )
        self._chart_canvas.pack(fill="x", padx=14, pady=(0, 12))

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
        bar_w = chart_w / len(daily) * 0.5
        gap = chart_w / len(daily)

        for i, (d, count) in enumerate(sorted(daily.items())):
            x = padding["left"] + gap * i + (gap - bar_w) / 2
            bar_h = (count / max_val) * chart_h
            y = padding["top"] + chart_h - bar_h

            # 柱体（圆角矩形效果：用稍窄的主色柱 + 顶部小标记）
            color = self._theme["chart_bar"] if count > 0 else self._theme["chart_bar_empty"]
            self._chart_canvas.create_rectangle(
                x, y, x + bar_w, padding["top"] + chart_h,
                fill=color, outline="", width=0
            )

            # 数值
            if count > 0:
                self._chart_canvas.create_text(
                    x + bar_w / 2, y - 6,
                    text=str(count), font=("Georgia", 9),
                    fill=self._theme["primary"], anchor="s"
                )

            # 日期标签
            short = d[5:]  # MM-DD
            self._chart_canvas.create_text(
                x + bar_w / 2, padding["top"] + chart_h + 10,
                text=short, font=("Georgia", 8),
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
            frame, text="设置", font=("Georgia", 18, "bold"),
            bg=self._theme["bg"], fg=self._theme["fg"]
        ).pack(anchor="w", pady=(5, 15))

        # 设置卡片
        card = tk.Frame(frame, bg=self._theme["card"])
        card.pack(fill="x")

        s = self.settings
        self._settings_widgets = {}

        def add_setting(row_frame, label, widget_builder, key):
            tk.Label(row_frame, text=label, font=("Georgia", 10),
                     bg=self._theme["card"], fg=self._theme["fg"]
                     ).pack(side="left", padx=(14, 10), pady=7)
            w = widget_builder(row_frame)
            w.pack(side="right", padx=14, pady=7)
            self._settings_widgets[key] = w

        # 计时规则
        sep1 = tk.Label(card, text="计时规则", font=("Georgia", 12, "bold"),
                       bg=self._theme["card"], fg=self._theme["section_title"])
        sep1.pack(fill="x", padx=14, pady=(14, 4))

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
        sep2 = tk.Label(card, text="行为", font=("Georgia", 12, "bold"),
                       bg=self._theme["card"], fg=self._theme["section_title"])
        sep2.pack(fill="x", padx=14, pady=(14, 4))

        self._auto_start_var = tk.BooleanVar(value=s.auto_start)
        auto_ck = tk.Checkbutton(card, text="自动开始下一阶段",
                                 variable=self._auto_start_var,
                                 bg=self._theme["card"], fg=self._theme["fg"],
                                 selectcolor=self._theme["bg"],
                                 activebackground=self._theme["card"],
                                 font=("Georgia", 10),
                                 command=lambda: self._on_setting_change("auto_start", self._auto_start_var.get()))
        auto_ck.pack(anchor="w", padx=14, pady=5)

        # 通知与声音
        sep3 = tk.Label(card, text="通知与声音", font=("Georgia", 12, "bold"),
                       bg=self._theme["card"], fg=self._theme["section_title"])
        sep3.pack(fill="x", padx=14, pady=(14, 4))

        self._notif_var = tk.BooleanVar(value=s.notifications_enabled)
        notif_ck = tk.Checkbutton(card, text="启用通知",
                                  variable=self._notif_var,
                                  bg=self._theme["card"], fg=self._theme["fg"],
                                  selectcolor=self._theme["bg"],
                                  activebackground=self._theme["card"],
                                  font=("Georgia", 10),
                                  command=lambda: self._on_setting_change("notifications_enabled", self._notif_var.get()))
        notif_ck.pack(anchor="w", padx=14, pady=5)

        # 外观
        sep4 = tk.Label(card, text="外观", font=("Georgia", 12, "bold"),
                       bg=self._theme["card"], fg=self._theme["section_title"])
        sep4.pack(fill="x", padx=14, pady=(14, 4))

        theme_frame = tk.Frame(card, bg=self._theme["card"])
        theme_frame.pack(fill="x", padx=14, pady=5)
        tk.Label(theme_frame, text="主题:", font=("Georgia", 10),
                bg=self._theme["card"], fg=self._theme["fg"]).pack(side="left")
        self._theme_var = tk.StringVar(value=s.theme)
        for val, label in [("light", "浅色"), ("dark", "深色")]:
            rb = tk.Radiobutton(theme_frame, text=label, variable=self._theme_var,
                                value=val, bg=self._theme["card"], fg=self._theme["fg"],
                                selectcolor=self._theme["bg"],
                                activebackground=self._theme["card"],
                                font=("Georgia", 10),
                                command=lambda: self._on_theme_change())
            rb.pack(side="left", padx=(10, 0))

        # 底部留白
        tk.Label(card, text="", bg=self._theme["card"]).pack(pady=12)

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
        self._nav_frame.configure(bg=self._theme["nav_bg"])
        self._nav_line.configure(bg=self._theme["card_border"])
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
            self._ring.draw(self.engine.progress(), self.engine.minutes_str(), "已暂停")
        elif resp is False:
            self.engine.stop()
            self._update_display()

    # ── 显示更新 ──

    def _update_display(self):
        if self.engine.phase != Phase.IDLE:
            phase_names = {Phase.WORK: "专注中", Phase.SHORT_BREAK: "短休",
                           Phase.LONG_BREAK: "长休"}
            sub = phase_names.get(self.engine.phase, "")
            self._ring.draw(self.engine.progress(), self.engine.minutes_str(), sub)
        else:
            work_m = self.settings.work_minutes
            self._ring.draw(0.0, f"{work_m:02d}:00", "准备开始")

        task_text = self.engine.current_task_title or "自由番茄"
        self._task_indicator.config(text=task_text)
        self._calc_today_count()
        self._count_label.config(text=f"今日完成  {self.engine.pomodoro_count} 个")

        if "stats" in self._views:
            self._refresh_stats()

    def run(self):
        self.root.mainloop()
