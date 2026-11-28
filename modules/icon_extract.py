# -*- coding: utf-8 -*-
"""真实程序图标提取模块（Windows Shell / GDI 原生能力）。

能力：
    1. extract_exe_icon 从 exe 资源中提取图标（ExtractIconExW）
    2. extract_shell_icon 用 Shell 关联提取任意文件/文件夹图标（SHGetFileInfoW）
    3. get_icon_for_app 依据卸载信息中的 DisplayIcon / 安装目录推断应用图标
    4. get_icon_for_command 从命令行文本（启动项 / 进程命令行）解析出 exe 后取图标
    5. parse_command_exe 解析命令行中的可执行文件路径

实现要点：
    HICON -> PIL.Image 走"32bpp DIB Section + DrawIconEx"路线，GDI 会自动应用老式
    图标掩码；若结果 alpha 全为 0（无 alpha 通道的旧图标），再用 hbmMask 或颜色键兜底
    修补透明度。所有失败均返回 None，调用方按"无图标"降级处理，不影响功能。
"""

import ctypes
import os
from ctypes import wintypes

from PIL import Image

# ---------------------------------------------------------------- Win32 结构
DI_NORMAL = 0x0003

SHGFI_ICON = 0x000000100
SHGFI_LARGEICON = 0x000000000
SHGFI_SMALLICON = 0x000000001
SHGFI_USEFILEATTRIBUTES = 0x000000010
SHGFI_SHELLICONSIZE = 0x000000004
FILE_ATTRIBUTE_NORMAL = 0x00000080
FILE_ATTRIBUTE_DIRECTORY = 0x00000010


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


class BITMAP(ctypes.Structure):
    _fields_ = [
        ("bmType", wintypes.LONG),
        ("bmWidth", wintypes.LONG),
        ("bmHeight", wintypes.LONG),
        ("bmWidthBytes", wintypes.LONG),
        ("bmPlanes", wintypes.WORD),
        ("bmBitsPixel", wintypes.WORD),
        ("bmBits", ctypes.c_void_p),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", wintypes.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", wintypes.DWORD),
        ("szDisplayName", wintypes.WCHAR * 260),
        ("szTypeName", wintypes.WCHAR * 80),
    ]


# ---------------------------------------------------------------- 库配置
_user32 = None
_gdi32 = None
_shell32 = None

_ICON_CACHE = {}
_CACHE_LIMIT = 600


def _libs():
    global _user32, _gdi32, _shell32
    if _user32 is None:
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        g32 = ctypes.WinDLL("gdi32", use_last_error=True)
        s32 = ctypes.WinDLL("shell32", use_last_error=True)

        u32.GetDC.argtypes = [wintypes.HWND]
        u32.GetDC.restype = wintypes.HDC
        u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        u32.ReleaseDC.restype = ctypes.c_int
        u32.GetIconInfo.argtypes = [wintypes.HICON, ctypes.POINTER(ICONINFO)]
        u32.GetIconInfo.restype = wintypes.BOOL
        u32.DrawIconEx.argtypes = [
            wintypes.HDC,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HICON,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
            wintypes.HBRUSH,
            wintypes.UINT,
        ]
        u32.DrawIconEx.restype = wintypes.BOOL
        u32.DestroyIcon.argtypes = [wintypes.HICON]
        u32.DestroyIcon.restype = wintypes.BOOL
        u32.GetIconInfo.restype = wintypes.BOOL

        g32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g32.CreateCompatibleDC.restype = wintypes.HDC
        g32.DeleteDC.argtypes = [wintypes.HDC]
        g32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g32.SelectObject.restype = wintypes.HGDIOBJ
        g32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g32.GetObjectW.argtypes = [wintypes.HGDIOBJ, ctypes.c_int, ctypes.c_void_p]
        g32.GetObjectW.restype = ctypes.c_int
        g32.CreateDIBSection.argtypes = [
            wintypes.HDC,
            ctypes.POINTER(BITMAPINFOHEADER),
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.HANDLE,
            wintypes.DWORD,
        ]
        g32.CreateDIBSection.restype = wintypes.HBITMAP
        g32.GetDIBits.argtypes = [
            wintypes.HDC,
            wintypes.HBITMAP,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
            ctypes.POINTER(BITMAPINFOHEADER),
            wintypes.UINT,
        ]
        g32.GetDIBits.restype = ctypes.c_int

        s32.ExtractIconExW.argtypes = [
            wintypes.LPCWSTR,
            ctypes.c_int,
            ctypes.POINTER(wintypes.HICON),
            ctypes.POINTER(wintypes.HICON),
            wintypes.UINT,
        ]
        s32.ExtractIconExW.restype = wintypes.UINT
        s32.SHGetFileInfoW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.POINTER(SHFILEINFOW),
            wintypes.UINT,
            wintypes.UINT,
        ]
        s32.SHGetFileInfoW.restype = ctypes.c_void_p

        _user32, _gdi32, _shell32 = u32, g32, s32
    return _user32, _gdi32, _shell32


# ---------------------------------------------------------------- 路径解析
def parse_command_exe(command: str) -> str:
    """从命令行文本中解析出可执行文件路径（失败返回空串）。"""
    if not command:
        return ""
    text = str(command).strip()
    if text.lower().startswith("shell:"):
        return ""
    exe = ""
    if text.startswith('"'):
        end = text.find('"', 1)
        exe = text[1:end] if end > 1 else text[1:]
    else:
        lowered = text.lower()
        cut = len(text)
        for token in (" -", " /", ","):
            index = lowered.find(token)
            if index > 0:
                cut = min(cut, index)
        exe = text[:cut]
    exe = exe.strip().strip('"').rstrip(",")
    exe = os.path.expandvars(exe)
    if exe.lower().endswith(".exe"):
        return exe
    return ""


def exe_from_pid(pid: int) -> str:
    """按 PID 取可执行文件路径（失败返回空串）。"""
    try:
        import psutil

        proc = psutil.Process(pid)
        return proc.exe() or ""
    except Exception:  # noqa: BLE001
        try:
            import psutil

            return psutil.Process(pid).info.get("exe") or ""
        except Exception:  # noqa: BLE001
            return ""


# ---------------------------------------------------------------- HICON -> PIL
def _dib_render(hicon, user32, gdi32, width, height):
    hdc_screen = user32.GetDC(None)
    memdc = gdi32.CreateCompatibleDC(hdc_screen)
    header = BITMAPINFOHEADER()
    header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    header.biWidth = width
    header.biHeight = -height
    header.biPlanes = 1
    header.biBitCount = 32
    header.biCompression = 0
    bits = ctypes.c_void_p()
    hbmp = gdi32.CreateDIBSection(
        memdc, ctypes.byref(header), 0, ctypes.byref(bits), None, 0
    )
    if not hbmp or not bits:
        gdi32.DeleteDC(memdc)
        user32.ReleaseDC(None, hdc_screen)
        return None
    old = gdi32.SelectObject(memdc, hbmp)
    user32.DrawIconEx(memdc, 0, 0, hicon, width, height, 0, None, DI_NORMAL)
    buffer = ctypes.string_at(bits, width * height * 4)
    gdi32.SelectObject(memdc, old)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(None, hdc_screen)
    return Image.frombuffer("RGBA", (width, height), buffer, "raw", "BGRA", 0, 1).copy()


def _mask_alpha(info, gdi32, width, height):
    """从掩码位图生成 alpha（1 表示透明）。"""
    if not info.hbmMask:
        return None
    bmp = BITMAP()
    if not gdi32.GetObjectW(info.hbmMask, ctypes.sizeof(BITMAP), ctypes.byref(bmp)):
        return None
    mask_height = int(bmp.bmHeight)
    mask_width = int(bmp.bmWidth)
    if mask_width < width or mask_height < height:
        return None

    header = BITMAPINFOHEADER()
    header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    header.biWidth = mask_width
    header.biHeight = -height
    header.biPlanes = 1
    header.biBitCount = 1
    header.biCompression = 0
    stride = ((mask_width + 31) // 32) * 4
    buffer = ctypes.create_string_buffer(stride * height)
    memdc = gdi32.CreateCompatibleDC(None)
    old = gdi32.SelectObject(memdc, info.hbmMask)
    ok = gdi32.GetDIBits(memdc, info.hbmMask, 0, height, buffer, ctypes.byref(header), 0)
    gdi32.SelectObject(memdc, old)
    gdi32.DeleteDC(memdc)
    if not ok:
        return None

    alpha = Image.new("L", (width, height), 255)
    pixels = alpha.load()
    data = buffer.raw
    for y in range(height):
        row = data[y * stride: (y + 1) * stride]
        for x in range(width):
            if row[x >> 3] & (0x80 >> (x & 7)):
                pixels[x, y] = 0
    return alpha


def _hicon_to_image(hicon, target_size):
    """把 HICON 转成指定边长的 PIL RGBA 图像。"""
    user32, gdi32, _ = _libs()
    info = ICONINFO()
    if not user32.GetIconInfo(hicon, ctypes.byref(info)):
        return None
    try:
        bmp = BITMAP()
        width = height = 32
        if info.hbmColor and gdi32.GetObjectW(
            info.hbmColor, ctypes.sizeof(BITMAP), ctypes.byref(bmp)
        ):
            width, height = int(bmp.bmWidth), int(bmp.bmHeight)
        elif info.hbmMask and gdi32.GetObjectW(
            info.hbmMask, ctypes.sizeof(BITMAP), ctypes.byref(bmp)
        ):
            width = int(bmp.bmWidth)
            raw_height = int(bmp.bmHeight)
            height = raw_height // 2 if raw_height == width * 2 else raw_height

        if width <= 0 or height <= 0 or width > 512 or height > 512:
            return None

        image = _dib_render(hicon, user32, gdi32, width, height)
        if image is None:
            return None

        if image.getchannel("A").getextrema()[1] == 0:
            alpha = None
            try:
                alpha = _mask_alpha(info, gdi32, width, height)
            except Exception:  # noqa: BLE001
                alpha = None
            if alpha is not None:
                image.putalpha(alpha)
            else:
                gray = image.convert("L")
                image.putalpha(gray.point(lambda value: 255 if value > 8 else 0))
    finally:
        try:
            if info.hbmColor:
                gdi32.DeleteObject(info.hbmColor)
            if info.hbmMask:
                gdi32.DeleteObject(info.hbmMask)
        except Exception:  # noqa: BLE001
            pass

    if image.size != (target_size, target_size):
        image = image.resize((target_size, target_size), Image.LANCZOS)
    return image


# ---------------------------------------------------------------- 对外接口
def extract_exe_icon(exe_path: str, size: int = 32, index: int = 0):
    """从 exe/dll 资源中提取图标；失败返回 None。"""
    if not exe_path or not os.path.isfile(exe_path):
        return None
    key = ("exe", os.path.normcase(exe_path), int(index), int(size))
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]

    image = None
    try:
        user32, _, shell32 = _libs()
        large = wintypes.HICON()
        small = wintypes.HICON()
        count = shell32.ExtractIconExW(
            exe_path, int(index), ctypes.byref(large), ctypes.byref(small), 1
        )
        handle = large if large.value else small
        if count and handle.value:
            image = _hicon_to_image(handle, size)
        for candidate in (large, small):
            if candidate.value:
                try:
                    user32.DestroyIcon(candidate)
                except Exception:  # noqa: BLE001
                    pass
    except Exception:  # noqa: BLE001
        image = None

    _remember(key, image)
    return image


def extract_shell_icon(path: str, size: int = 32, large: bool = True):
    """用 Shell 关联提取文件/文件夹图标（支持不存在的扩展名关联）。"""
    if not path:
        return None
    api_size = 32 if large else 16
    flags = SHGFI_ICON | (SHGFI_LARGEICON if large else SHGFI_SMALLICON)
    exists = os.path.exists(path)
    if not exists:
        flags |= SHGFI_USEFILEATTRIBUTES
    key = ("shell", os.path.normcase(path), api_size, bool(exists), int(size))
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]

    image = None
    try:
        user32, _, shell32 = _libs()
        info = SHFILEINFOW()
        attribute = FILE_ATTRIBUTE_DIRECTORY if os.path.isdir(path) else FILE_ATTRIBUTE_NORMAL
        result = shell32.SHGetFileInfoW(
            path,
            attribute,
            ctypes.byref(info),
            ctypes.sizeof(SHFILEINFOW),
            flags,
        )
        if result and info.hIcon:
            image = _hicon_to_image(info.hIcon, size)
            try:
                user32.DestroyIcon(info.hIcon)
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        image = None

    _remember(key, image)
    return image


def get_icon_for_app(app: dict, size: int = 32):
    """按卸载信息推断应用图标：DisplayIcon -> 安装目录 exe -> 卸载程序 exe -> 通用 exe 图标。"""
    if not app:
        return None

    display = (app.get("display_icon") or "").strip()
    index = 0
    target = ""
    if display:
        target = display
        if "," in target:
            path_part, _, index_part = target.rpartition(",")
            if index_part.strip().isdigit():
                target = path_part
                index = int(index_part.strip())
        target = target.strip().strip('"')
        target = os.path.expandvars(target)
    if target.lower().endswith(".ico") and os.path.isfile(target):
        key = ("ico", os.path.normcase(target), int(size))
        if key in _ICON_CACHE:
            return _ICON_CACHE[key]
        try:
            image = Image.open(target).convert("RGBA").resize((size, size), Image.LANCZOS)
        except Exception:  # noqa: BLE001
            image = None
        _remember(key, image)
        if image is not None:
            return image
    elif target.lower().endswith((".exe", ".dll")) and os.path.isfile(target):
        image = extract_exe_icon(target, size, index)
        if image is not None:
            return image

    candidates = []
    location = (app.get("install_location") or "").strip().strip('"')
    if location and os.path.isdir(location):
        try:
            for entry in sorted(os.listdir(location)):
                if entry.lower().endswith(".exe"):
                    candidates.append(os.path.join(location, entry))
        except OSError:
            pass
    command_exe = parse_command_exe(app.get("uninstall_string") or "")
    if command_exe:
        candidates.append(command_exe)

    for candidate in candidates:
        image = extract_exe_icon(candidate, size)
        if image is not None:
            return image
    if command_exe:
        return extract_shell_icon(command_exe, size)
    return None


def get_icon_for_command(command: str, size: int = 32):
    """从命令行文本提取图标（启动项等）。"""
    exe = parse_command_exe(command)
    if not exe:
        return None
    image = extract_exe_icon(exe, size)
    if image is not None:
        return image
    return extract_shell_icon(exe, size)


def get_icon_for_path(path: str, size: int = 32):
    """任意文件/目录图标。"""
    return extract_shell_icon(path, size)


# ---------------------------------------------------------------- 缓存
def _remember(key, image):
    if len(_ICON_CACHE) >= _CACHE_LIMIT:
        _ICON_CACHE.clear()
    _ICON_CACHE[key] = image


def clear_cache():
    _ICON_CACHE.clear()


def cache_size() -> int:
    return len(_ICON_CACHE)
