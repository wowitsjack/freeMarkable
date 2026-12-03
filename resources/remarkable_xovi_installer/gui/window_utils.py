"""
Window helpers: HiDPI scaling and dialog placement that also work on Wayland.

Tk has no Wayland backend, so on Wayland it runs through XWayland. Two things
go wrong there with the defaults:

* Scaling. With fractional scaling and "native" XWayland scaling (Hyprland's
  xwayland:force_zero_scaling, KDE's "apply scaling themselves", GNOME's
  xwayland-native-scaling) X11 apps are drawn 1:1 in physical pixels and must
  scale themselves. CustomTkinter only does that on Windows and macOS, so the
  whole UI comes out too small. detect_display_scale() finds the right factor.

* Dialogs. A compositor only floats a window if it can tell it is a dialog.
  setup_dialog() marks dialogs as transient for their parent with the X11
  dialog window type, centers them over the parent (screen size means little on
  XWayland with several monitors), and grabs input only once the window is
  visible: grab_set() on an unmapped window raises "grab failed: window not
  viewable".

FREEMARKABLE_SCALE=1.5 overrides the detected scale.
"""

import json
import logging
import os
import platform
import shutil
import subprocess
import tkinter as tk
from typing import Optional

import customtkinter as ctk

APP_CLASS_NAME = "freeMarkable"

_logger = logging.getLogger(__name__)
_applied_scale: Optional[float] = None


def _run(cmd) -> Optional[str]:
    if not shutil.which(cmd[0]):
        return None
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def _hyprland_scale() -> Optional[float]:
    """Monitor scale if Hyprland leaves XWayland apps to scale themselves."""
    if not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return None
    try:
        option = json.loads(_run(["hyprctl", "-j", "getoption", "xwayland:force_zero_scaling"]) or "{}")
        # Older Hyprland reports {"int": 1}, newer {"bool": true}
        if not (option.get("bool") or option.get("int")):
            return 1.0  # Hyprland scales XWayland itself; scaling again would double it
        monitors = json.loads(_run(["hyprctl", "-j", "monitors"]) or "[]")
    except ValueError:
        return None
    focused = [m for m in monitors if m.get("focused")] or monitors
    return float(focused[0]["scale"]) if focused else None


def _xft_dpi_scale() -> Optional[float]:
    """Scale from the X resource Xft.dpi (set by KDE, GNOME and many WMs)."""
    out = _run(["xrdb", "-query"])
    for line in (out or "").splitlines():
        if line.startswith("Xft.dpi:"):
            try:
                return float(line.split(":", 1)[1]) / 96.0
            except ValueError:
                return None
    return None


def detect_display_scale() -> float:
    """Return the UI scale factor for this display (1.0 = no scaling)."""
    override = os.environ.get("FREEMARKABLE_SCALE")
    if override:
        try:
            return max(0.75, min(4.0, float(override)))
        except ValueError:
            _logger.warning("Ignoring invalid FREEMARKABLE_SCALE=%r", override)

    if platform.system() != "Linux":
        return 1.0  # CustomTkinter handles DPI on Windows and macOS

    for source in (_hyprland_scale, _xft_dpi_scale):
        scale = source()
        if scale:
            return max(1.0, min(4.0, round(scale, 3)))

    try:
        gdk_scale = float(os.environ.get("GDK_SCALE", "1"))
        if gdk_scale > 1:
            return min(4.0, gdk_scale)
    except ValueError:
        pass
    return 1.0


def apply_display_scaling() -> float:
    """Apply the detected scale to CustomTkinter. Call before creating windows."""
    global _applied_scale
    if _applied_scale is None:
        _applied_scale = detect_display_scale()
        if _applied_scale != 1.0:
            ctk.set_widget_scaling(_applied_scale)
            ctk.set_window_scaling(_applied_scale)
        _logger.info("UI scale: %.2f", _applied_scale)
    return _applied_scale


def configure_root(root: tk.Misc) -> None:
    """Scale plain Tk widgets (fonts in points) to match CustomTkinter."""
    scale = apply_display_scaling()
    if scale != 1.0:
        try:
            root.tk.call("tk", "scaling", scale * 96.0 / 72.0)
        except tk.TclError:
            pass


def _mark_as_dialog(window: tk.Misc) -> None:
    if platform.system() == "Linux":
        try:
            window.wm_attributes("-type", "dialog")
        except tk.TclError:
            pass


def center_over(window: tk.Misc, parent: Optional[tk.Misc],
                size: Optional[tuple] = None) -> None:
    """Center window over parent (or the screen when there is no parent).

    size is the window's size in physical pixels; pass it when the window is
    not mapped yet, because Tk only reports a real size after mapping.
    """
    window.update_idletasks()
    if size:
        width, height = size
    else:
        width = window.winfo_width() if window.winfo_width() > 1 else window.winfo_reqwidth()
        height = window.winfo_height() if window.winfo_height() > 1 else window.winfo_reqheight()

    if parent is not None and parent.winfo_viewable():
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 2
    else:
        x = (window.winfo_screenwidth() - width) // 2
        y = (window.winfo_screenheight() - height) // 2

    # Positions are physical pixels; CustomTkinter only scales width/height.
    tk.Wm.geometry(window, f"+{max(0, x)}+{max(0, y)}")


def _grab_when_visible(window: tk.Misc, attempts: int = 20) -> None:
    try:
        if not window.winfo_exists():
            return
        if window.winfo_viewable():
            window.grab_set()
            window.focus_force()
            return
    except tk.TclError:
        pass  # not viewable yet
    if attempts > 0:
        window.after(50, lambda: _grab_when_visible(window, attempts - 1))


def setup_dialog(dialog: tk.Misc, parent: Optional[tk.Misc], width: int, height: int,
                 modal: bool = True, resizable: bool = False) -> None:
    """Size, float, center and (optionally) make a dialog modal.

    width and height are unscaled; CustomTkinter windows apply the UI scale.
    """
    _mark_as_dialog(dialog)
    if parent is not None:
        dialog.transient(parent)

    dialog.geometry(f"{width}x{height}")
    dialog.resizable(resizable, resizable)
    if resizable:
        dialog.minsize(min(width, 360), min(height, 240))

    scale = apply_display_scaling() if isinstance(dialog, (ctk.CTk, ctk.CTkToplevel)) else 1.0
    center_over(dialog, parent, (round(width * scale), round(height * scale)))
    dialog.lift()
    if modal:
        _grab_when_visible(dialog)
