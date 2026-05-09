"""番茄钟核心引擎 - 独立于UI的计时状态机"""

import time
import threading
import json
from pathlib import Path
from dataclasses import dataclass, asdict
from datetime import datetime, date, timedelta
from enum import Enum


class Phase(Enum):
    IDLE = "idle"
    WORK = "work"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"


# ── 数据模型 ──────────────────────────────────────────────

@dataclass
class AppSettings:
    work_minutes: int = 25
    short_break_minutes: int = 5
    long_break_minutes: int = 15
    long_break_interval: int = 4
    auto_start: bool = True
    sound_enabled: bool = True
    notifications_enabled: bool = True
    theme: str = "light"          # light | dark
    volume: float = 0.8
    minimize_to_tray: bool = True
    always_on_top: bool = False


# ── 持久化存储 ────────────────────────────────────────────

DATA_DIR = Path.home() / ".pomodoro"


class Storage:
    def __init__(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._settings_file = DATA_DIR / "settings.json"
        self._tasks_file = DATA_DIR / "tasks.json"
        self._sessions_file = DATA_DIR / "sessions.json"
        self._state_file = DATA_DIR / "state.json"
        self._lock = threading.Lock()

    # 设置
    def load_settings(self) -> AppSettings:
        try:
            data = json.loads(self._settings_file.read_text(encoding="utf-8"))
            return AppSettings(**{k: data[k] for k in AppSettings.__dataclass_fields__ if k in data})
        except (FileNotFoundError, json.JSONDecodeError):
            return AppSettings()

    def save_settings(self, s: AppSettings):
        with self._lock:
            self._settings_file.write_text(json.dumps(asdict(s), ensure_ascii=False, indent=2), encoding="utf-8")

    # 任务
    def load_tasks(self) -> list:
        try:
            return json.loads(self._tasks_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def save_tasks(self, tasks: list):
        with self._lock:
            self._tasks_file.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")

    # 会话历史
    def load_sessions(self) -> list:
        try:
            return json.loads(self._sessions_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return []

    def add_session(self, session: dict):
        sessions = self.load_sessions()
        sessions.append(session)
        with self._lock:
            self._sessions_file.write_text(json.dumps(sessions, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── 会话查询助手（避免 ui.py 重复过滤逻辑）──

    def get_completed_work_sessions(self) -> list:
        return [s for s in self.load_sessions()
                if s.get("phase") == "work" and s.get("completed")]

    def get_today_completed_work_sessions(self) -> list:
        today_str = date.today().isoformat()
        return [s for s in self.get_completed_work_sessions()
                if s.get("started_at", "").startswith(today_str)]

    def get_work_session_dates(self) -> set:
        dates = set()
        for s in self.get_completed_work_sessions():
            try:
                d = s["started_at"][:10]
                dates.add(d)
            except (KeyError, IndexError):
                pass
        return dates

    def get_daily_counts(self, days=7) -> dict:
        daily = {}
        for i in range(days - 1, -1, -1):
            d = (date.today() - timedelta(days=i)).isoformat()
            daily[d] = 0
        for s in self.get_completed_work_sessions():
            try:
                d = s["started_at"][:10]
                if d in daily:
                    daily[d] += 1
            except (KeyError, IndexError):
                pass
        return daily

    # 运行状态（崩溃恢复用）
    def save_running_state(self, state: dict):
        with self._lock:
            self._state_file.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    def load_running_state(self) -> dict:
        try:
            return json.loads(self._state_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def clear_running_state(self):
        try:
            self._state_file.unlink()
        except FileNotFoundError:
            pass


# ── 计时引擎 ──────────────────────────────────────────────

class TimerEngine:
    """独立线程运行的精确计时器，通过回调与 UI 通信"""

    def __init__(self, storage: Storage):
        self.storage = storage
        self.settings = storage.load_settings()

        self.phase = Phase.IDLE
        self.remaining = 0          # 剩余秒数
        self.total = 0              # 当前阶段总秒数
        self._running = False
        self._paused = False
        self._thread = None
        self._pause_event = threading.Event()
        self._stop_event = threading.Event()

        # 循环计数
        self.pomodoro_count = 0      # 今日完成的番茄数（从会话统计）
        self.cycle_count = 0         # 当前周期内完成的专注数

        # 当前关联任务
        self.current_task_id = ""
        self.current_task_title = ""

        # 阶段开始时间（用于准确记录会话时长）
        self._session_started_at = ""

        # 回调
        self.on_tick = None          # func(remaining, total)
        self.on_phase_change = None  # func(phase)
        self.on_complete = None      # func(phase, task_id)
        self.on_pomodoro_count = None

        # 恢复崩溃状态
        self._recover_state()

    def _recover_state(self):
        state = self.storage.load_running_state()
        if state and state.get("phase") != "idle" and state.get("remaining", 0) > 0:
            self.phase = Phase(state["phase"])
            self.remaining = state["remaining"]
            self.total = state["total"]
            self.current_task_id = state.get("task_id", "")
            self.current_task_title = state.get("task_title", "")
            self.cycle_count = state.get("cycle_count", 0)
            self._session_started_at = state.get("session_started_at", "")
            self._running = True
            self._paused = True
            if self.on_phase_change:
                self.on_phase_change(self.phase)

    # ── 控制接口 ──

    def start_phase(self, phase: Phase, task_id="", task_title=""):
        self.stop()
        self.phase = phase
        self.current_task_id = task_id
        self.current_task_title = task_title

        if phase == Phase.WORK:
            self.total = self.settings.work_minutes * 60
        elif phase == Phase.SHORT_BREAK:
            self.total = self.settings.short_break_minutes * 60
        elif phase == Phase.LONG_BREAK:
            self.total = self.settings.long_break_minutes * 60
        else:
            return

        self.remaining = self.total
        self._running = True
        self._paused = False
        self._stop_event.clear()
        self._pause_event.set()
        self._session_started_at = datetime.now().isoformat()

        if self.on_phase_change:
            self.on_phase_change(phase)

        self._save_state()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def pause(self):
        if self._running and not self._paused:
            self._paused = True
            self._pause_event.clear()
            self._save_state()

    def resume(self):
        if self._running and self._paused:
            self._paused = False
            self._pause_event.set()

    def stop(self):
        self._running = False
        self._paused = False
        self._stop_event.set()
        self._pause_event.set()
        self.storage.clear_running_state()

    def skip(self):
        """跳过当前阶段"""
        if self._running:
            self.remaining = 0

    def reset_counters(self):
        self.pomodoro_count = 0
        self.cycle_count = 0

    @property
    def is_running(self):
        return self._running and not self._paused

    @property
    def is_paused(self):
        return self._running and self._paused

    # ── 内部线程 ──

    def _run(self):
        deadline = time.monotonic() + self.remaining
        while self._running and self.remaining > 0:
            # 等待暂停恢复
            self._pause_event.wait()

            if self._stop_event.is_set():
                return

            # 精确休眠
            sleep_time = min(0.2, self.remaining)
            time.sleep(sleep_time)

            now = time.monotonic()
            new_remaining = max(0, int(deadline - now))

            if new_remaining != self.remaining:
                self.remaining = new_remaining
                if self.on_tick:
                    self.on_tick(self.remaining, self.total)

            if self.remaining <= 0:
                break

        if self._running and self.remaining <= 0:
            self._running = False
            self.storage.clear_running_state()
            self._on_phase_complete()

    def _on_phase_complete(self):
        if self.phase == Phase.WORK:
            self.pomodoro_count += 1
            self.cycle_count += 1
            if self.on_pomodoro_count:
                self.on_pomodoro_count(self.pomodoro_count)

            # 记录会话
            session = {
                "task_id": self.current_task_id,
                "task_title": self.current_task_title,
                "phase": "work",
                "started_at": self._session_started_at,
                "ended_at": datetime.now().isoformat(),
                "duration_minutes": self.settings.work_minutes,
                "completed": True,
            }
            self.storage.add_session(session)

            # 更新任务番茄数
            if self.current_task_id:
                self._increment_task_pomodoro(self.current_task_id)

        if self.on_complete:
            self.on_complete(self.phase, self.current_task_id)

    def _increment_task_pomodoro(self, task_id):
        tasks = self.storage.load_tasks()
        for t in tasks:
            if t["id"] == task_id:
                t["completed_pomodoros"] = t.get("completed_pomodoros", 0) + 1
                break
        self.storage.save_tasks(tasks)

    def _save_state(self):
        self.storage.save_running_state({
            "phase": self.phase.value,
            "remaining": self.remaining,
            "total": self.total,
            "task_id": self.current_task_id,
            "task_title": self.current_task_title,
            "cycle_count": self.cycle_count,
            "session_started_at": self._session_started_at,
        })

    # ── 工具 ──

    def minutes_str(self):
        m = self.remaining // 60
        s = self.remaining % 60
        return f"{m:02d}:{s:02d}"

    def progress(self) -> float:
        if self.total == 0:
            return 0
        return 1 - (self.remaining / self.total)

    def cleanup(self):
        self.stop()
        self.storage.clear_running_state()
