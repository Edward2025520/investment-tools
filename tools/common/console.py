"""兜住 Windows GBK 控制台的打印崩溃。

背景：valuation cli.py 打印数学减号 U+2212 时，中文 Windows 默认控制台
（cp936/GBK）直接抛 UnicodeEncodeError 并以退出码 1 结束，整条分析白跑。
仓库里 14 处 U+2212 已改回 ASCII "-"，但上游数据里照样可能冒出别的非 GBK
字符（akshare 返回的怪符号、以后新加的文案），所以从 stdout/stderr 这层兜底。

策略：只放宽 errors，不强制 utf-8 —— 保留控制台原编码，中文不会乱码，
个别无法编码的字符输出成 "?" 而不是让进程崩掉。
"""

import sys

_installed = False


def ensure_console() -> None:
    """幂等：把 stdout/stderr 的编码错误策略改成 replace。"""
    global _installed
    if _installed:
        return
    _installed = True
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
