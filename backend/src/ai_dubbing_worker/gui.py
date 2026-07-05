from __future__ import annotations

import ctypes.util
import os
import platform


def resolve_gui_backend() -> str:
    backend = os.environ.get("AI_DUBBING_GUI", "qt").strip().lower()
    return backend if backend in {"qt", "tk"} else "qt"


def linux_qt_prerequisite_error() -> str:
    if platform.system() != "Linux":
        return ""
    if ctypes.util.find_library("xcb-cursor"):
        return ""
    return (
        "Qt needs the Linux package libxcb-cursor0 to start on this machine. "
        "Install it with: sudo apt install libxcb-cursor0"
    )


def main() -> int:
    backend = resolve_gui_backend()
    if backend == "qt":
        prerequisite_error = linux_qt_prerequisite_error()
        if prerequisite_error:
            raise SystemExit(prerequisite_error)
        try:
            from ai_dubbing_worker.gui_qt import main as run_qt_gui
        except ModuleNotFoundError as exc:
            if exc.name and exc.name.startswith("PySide6"):
                raise SystemExit(
                    "PySide6 is not installed in this Python runtime. "
                    "Install requirements again, or set AI_DUBBING_GUI=tk "
                    "to use the Tk fallback."
                ) from exc
            raise
        return run_qt_gui()

    try:
        from ai_dubbing_worker.gui_tk import main as run_tk_gui
    except ModuleNotFoundError as exc:
        if exc.name == "tkinter":
            raise SystemExit(
                "Tkinter is not available in this Python runtime. "
                "On Ubuntu install python3-tk, or use a Windows portable Python "
                "runtime that includes Tcl/Tk."
            ) from exc
        raise
    return run_tk_gui()


if __name__ == "__main__":
    raise SystemExit(main())
