#!/usr/bin/env python3
"""FocusTomato - 桌面番茄钟
基于需求规格说明书 v1.0 实现 (MVP)
"""

import sys
import os

# 确保可以导入包
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pomodoro_app.ui import PomodoroApp


def main():
    app = PomodoroApp()
    app.run()


if __name__ == "__main__":
    main()
