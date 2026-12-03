"""Open the acquisition preview on a secondary Windows monitor."""
import ctypes
from ctypes import wintypes

import cv2


def monitor_rectangles():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    # Ask for physical monitor coordinates before opening any preview windows.
    if hasattr(user32, "SetProcessDpiAwarenessContext"):
        user32.SetProcessDpiAwarenessContext.argtypes = (wintypes.HANDLE,)
        user32.SetProcessDpiAwarenessContext(wintypes.HANDLE(-4))
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE,
                                      wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                      wintypes.LPARAM)

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    user32.GetMonitorInfoW.argtypes = (wintypes.HANDLE, ctypes.POINTER(MonitorInfo))
    user32.EnumDisplayMonitors.argtypes = (wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                          callback_type, wintypes.LPARAM)
    monitors = []

    @callback_type
    def collect(handle, _dc, _rect, _param):
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            r = info.monitor
            monitors.append((bool(info.flags & 1), (r.left, r.top, r.right, r.bottom)))
        return True

    user32.EnumDisplayMonitors(None, None, collect, 0)
    return monitors


def open_preview(name, first_frame, coordinates):
    monitors = [] if coordinates else monitor_rectangles()
    primary = next((rect for is_primary, rect in monitors if is_primary), None)
    secondary = next((rect for is_primary, rect in monitors if not is_primary), None)
    cv2.namedWindow(name, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
    cv2.resizeWindow(name, 1100, 620)
    cv2.imshow(name, first_frame)
    if coordinates:
        cv2.moveWindow(name, *coordinates)
    elif secondary or primary:
        left, top, _, _ = secondary or primary
        cv2.moveWindow(name, left+32, top+32)
        cv2.waitKey(1)
        cv2.setWindowProperty(name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    cv2.waitKey(1)
    return secondary or primary
