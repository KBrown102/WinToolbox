# -*- coding: utf-8 -*-
"""无边框窗口管理：移除系统标题栏，并补齐被一并移除的系统级交互能力。

设计说明：
    使用 Tk 的 overrideredirect(True) 去掉系统标题栏与边框后，窗口会顺带
    丢掉若干系统能力，本类负责逐项补齐：
        1. 任务栏 / Alt+Tab 可见性 —— 补回 WS_EX_APPWINDOW 扩展样式并重新
           映射窗口，让 Shell 重新登记；同时补 CS_DROPSHADOW 类样式保留投影；
        2. 拖动、双击最大化 —— 由标题栏区域的鼠标事件驱动；
        3. 系统最小化 —— overrideredirect 窗口无法直接 iconify，先临时恢复
           系统装饰再最小化，并在窗口重新映射后自动恢复无边框；
        4. 窗口缩放 —— 在窗口边缘由鼠标事件手动改写几何尺寸。
"""

import ctypes
import tkinter as tk

GWL_EXSTYLE = -20
GCL_STYLE = -26
WS_EX_APPWINDOW = 0x00040000
WS_EX_TOOLWINDOW = 0x00000080
CS_DROPSHADOW = 0x00020000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020
SPI_GETWORKAREA = 0x0030

RESIZE_MARGIN = 6

_CURSORS = {
    "nw": "size_nw_se",
    "se": "size_nw_se",
    "ne": "size_ne_sw",
    "sw": "size_ne_sw",
    "n": "size_ns",
    "s": "size_ns",
    "w": "size_we",
    "e": "size_we",
}


class _Rect(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class FramelessWindow:
    """给 Tk 顶层窗口提供无边框外观 + 自绘标题栏行为。"""

    def __init__(self, root, min_width=1020, min_height=660):
        self.root = root
        self.min_width = min_width
        self.min_height = min_height
        self.maximized = False
        self._normal_geometry = None
        self._drag_offset = None
        self._resize_mode = None
        self._resize_origin = None
        self._resize_geometry = None

    # ------------------------------------------------------------ 句柄 / 样式
    def hwnd(self):
        handle = ctypes.windll.user32.GetParent(self.root.winfo_id())
        return handle or self.root.winfo_id()

    def apply(self):
        """去掉系统标题栏并使窗口重新出现在任务栏。"""
        try:
            self.root.overrideredirect(True)
        except tk.TclError:
            return False
        self.root.update_idletasks()
        self._register_taskbar()
        # 窗口映射与分层属性设置可能会覆盖扩展样式，映射完成后补一次
        self.root.after(300, self._register_taskbar)
        return True

    def _register_taskbar(self):
        try:
            user32 = ctypes.windll.user32
            handle = self.hwnd()
            ex_style = user32.GetWindowLongW(handle, GWL_EXSTYLE)
            ex_style = (ex_style | WS_EX_APPWINDOW) & ~WS_EX_TOOLWINDOW
            user32.SetWindowLongW(handle, GWL_EXSTYLE, ex_style)
            class_style = user32.GetClassLongW(handle, GCL_STYLE)
            user32.SetClassLongW(handle, GCL_STYLE, class_style | CS_DROPSHADOW)
            user32.SetWindowPos(
                handle, 0, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
            )
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ 位置
    def center(self):
        self.root.update_idletasks()
        width = max(self.root.winfo_width(), self.min_width)
        height = max(self.root.winfo_height(), self.min_height)
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = max(0, (screen_w - width) // 2)
        y = max(0, int((screen_h - height) / 3))
        self.root.geometry("+%d+%d" % (x, y))

    def work_area(self):
        rect = _Rect()
        try:
            ok = ctypes.windll.user32.SystemParametersInfoW(
                SPI_GETWORKAREA, 0, ctypes.byref(rect), 0
            )
            if ok:
                return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
        except Exception:  # noqa: BLE001
            pass
        return 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    # ------------------------------------------------------------ 拖动 / 双击
    def bind_drag(self, *widgets):
        for widget in widgets:
            if widget is None:
                continue
            widget.bind("<Button-1>", self._on_press, add="+")
            widget.bind("<B1-Motion>", self._on_drag, add="+")
            widget.bind("<ButtonRelease-1>", self._on_drag_end, add="+")
            widget.bind("<Double-Button-1>", self._on_double, add="+")

    def _on_press(self, event):
        if self.maximized:
            self._drag_offset = None
            return
        self._drag_offset = (
            event.x_root - self.root.winfo_x(),
            event.y_root - self.root.winfo_y(),
        )

    def _on_drag(self, event):
        if self._drag_offset is None or self.maximized or self._resize_mode:
            return
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self.root.geometry("+%d+%d" % (x, y))

    def _on_drag_end(self, _event):
        self._drag_offset = None

    def _on_double(self, _event):
        self.toggle_maximize()
        return "break"

    # ------------------------------------------------------------ 最大化 / 还原
    def toggle_maximize(self):
        if self.maximized:
            self.restore()
        else:
            self.maximize()

    def maximize(self):
        if self.maximized:
            return
        self._normal_geometry = (
            self.root.winfo_x(),
            self.root.winfo_y(),
            self.root.winfo_width(),
            self.root.winfo_height(),
        )
        x, y, width, height = self.work_area()
        self.root.geometry("%dx%d+%d+%d" % (width, height, x, y))
        self.maximized = True

    def restore(self):
        if not self.maximized:
            return
        self.maximized = False
        if self._normal_geometry:
            x, y, width, height = self._normal_geometry
            width = max(width, self.min_width)
            height = max(height, self.min_height)
            self.root.geometry("%dx%d+%d+%d" % (width, height, x, y))

    # ------------------------------------------------------------ 显示 / 唤起
    def show(self):
        """deiconify 之后的 Win32 兜底，确保无边框窗口真正显示并置前。

        overrideredirect 窗口在部分场景（被外部隐藏、从托盘唤起）下
        deiconify 不会重新映射，且重新映射后 Z 序可能落到桌面图标层之后，
        这里直接调用 ShowWindow + SetWindowPos 提升到普通窗口最前。
        """
        handle = self.hwnd()
        try:
            user32 = ctypes.windll.user32
            SW_RESTORE = 9
            SW_SHOW = 5
            HWND_TOP = 0
            HWND_TOPMOST = -1
            HWND_NOTOPMOST = -2
            SWP_NOSIZE = 0x0001
            SWP_NOMOVE = 0x0002
            SWP_SHOWWINDOW = 0x0040
            flags = SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
            user32.ShowWindow(handle, SW_RESTORE)
            # 提到普通窗口组最前（HWND_TOP=0）
            user32.SetWindowPos(handle, HWND_TOP, 0, 0, 0, 0, flags)
            # 短暂过顶再取消，突破系统前台锁，保证在桌面图标层之上
            user32.SetWindowPos(handle, HWND_TOPMOST, 0, 0, 0, 0, flags)
            user32.SetWindowPos(handle, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
            user32.SetForegroundWindow(handle)
            user32.BringWindowToTop(handle)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ 最小化
    def minimize(self):
        """无边框窗口需先临时恢复系统装饰，系统才会接受最小化请求。"""
        try:
            self.root.overrideredirect(False)
            self.root.update_idletasks()
            self.root.iconify()
            self.root.bind("<Map>", self._after_map, add="+")
        except tk.TclError:
            pass

    def _after_map(self, event):
        if event.widget is not self.root:
            return
        try:
            self.root.unbind("<Map>")
        except tk.TclError:
            pass
        if self.root.state() == "normal":
            try:
                self.root.overrideredirect(True)
            except tk.TclError:
                return
            self._register_taskbar()

    # ------------------------------------------------------------ 边缘缩放
    def bind_resize(self, widget):
        widget.bind("<Motion>", self._on_motion, add="+")
        widget.bind("<Button-1>", self._on_resize_press, add="+")
        widget.bind("<B1-Motion>", self._on_resize_drag, add="+")
        widget.bind("<ButtonRelease-1>", self._on_resize_release, add="+")

    def _edge_at(self, x, y):
        width = self.root.winfo_width()
        height = self.root.winfo_height()
        margin = RESIZE_MARGIN
        left = x <= margin
        right = x >= width - margin
        top = y <= margin
        bottom = y >= height - margin
        if left and top:
            return "nw"
        if right and top:
            return "ne"
        if left and bottom:
            return "sw"
        if right and bottom:
            return "se"
        if left:
            return "w"
        if right:
            return "e"
        if top:
            return "n"
        if bottom:
            return "s"
        return None

    def _on_motion(self, event):
        if self.maximized or self._resize_mode:
            return
        edge = self._edge_at(event.x, event.y)
        try:
            self.root.configure(cursor=_CURSORS.get(edge, ""))
        except tk.TclError:
            pass

    def _on_resize_press(self, event):
        if self.maximized:
            return
        edge = self._edge_at(event.x, event.y)
        if edge is None:
            return
        self._resize_mode = edge
        self._resize_origin = (event.x_root, event.y_root)
        self._resize_geometry = (
            self.root.winfo_x(),
            self.root.winfo_y(),
            self.root.winfo_width(),
            self.root.winfo_height(),
        )
        self._drag_offset = None

    def _on_resize_drag(self, event):
        if self._resize_mode is None:
            return
        x0, y0 = self._resize_origin
        gx, gy, gw, gh = self._resize_geometry
        dx = event.x_root - x0
        dy = event.y_root - y0
        left, top, right, bottom = gx, gy, gx + gw, gy + gh
        if "w" in self._resize_mode:
            left += dx
        if "e" in self._resize_mode:
            right += dx
        if "n" in self._resize_mode:
            top += dy
        if "s" in self._resize_mode:
            bottom += dy
        if right - left < self.min_width:
            if "w" in self._resize_mode:
                left = right - self.min_width
            else:
                right = left + self.min_width
        if bottom - top < self.min_height:
            if "n" in self._resize_mode:
                top = bottom - self.min_height
            else:
                bottom = top + self.min_height
        self.root.geometry("%dx%d+%d+%d" % (right - left, bottom - top, left, top))

    def _on_resize_release(self, _event):
        self._resize_mode = None


def set_title_text(root, text):
    """让任务栏悬停提示显示正确标题（无边框窗口不会自动继承 title）。"""
    try:
        ctypes.windll.user32.SetWindowTextW(
            ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id(), text
        )
    except Exception:  # noqa: BLE001
        pass
