"""Acquire Windows app icons off the GUI thread."""

from ctypes import POINTER, byref, c_int, c_size_t, c_ssize_t, c_uint, c_void_p
from ctypes.wintypes import BOOL, HWND, LPARAM, UINT, WPARAM
from functools import cache, lru_cache

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

_ICON_SIZE = 48


@cache
def _icon_apis():
    from ctypes import WinDLL

    user32 = WinDLL("user32")
    shell32 = WinDLL("shell32")
    message = user32.SendMessageTimeoutW
    message.argtypes = (HWND, UINT, WPARAM, LPARAM, UINT, UINT, POINTER(c_size_t))
    message.restype = c_ssize_t
    class_icon = user32.GetClassLongPtrW
    class_icon.argtypes = (HWND, c_int)
    class_icon.restype = c_size_t
    extract = shell32.ExtractIconExW
    from ctypes.wintypes import LPCWSTR

    extract.argtypes = (LPCWSTR, c_int, POINTER(c_void_p), POINTER(c_void_p), c_uint)
    extract.restype = c_uint
    destroy = user32.DestroyIcon
    destroy.argtypes = (c_void_p,)
    destroy.restype = BOOL
    return message, class_icon, extract, destroy


@lru_cache(maxsize=128)
def read_windows_icon(
    window: int, executable: str | None, _refresh_period: int
) -> bytes | None:
    message, class_icon, extract, destroy = _icon_apis()
    handle = c_size_t()
    image = QImage()
    # WM_GETICON (ICON_BIG) asks for the icon chosen by the app itself.
    # Abort the request quickly if a foreign window does not respond.
    if message(window, 0x007F, 1, 0, 0x0002, 25, byref(handle)) and handle.value:
        image = QImage.fromHICON(handle.value)
    if image.isNull() and (registered := class_icon(window, -14)):  # GCLP_HICON
        image = QImage.fromHICON(registered)
    if image.isNull() and executable:
        owned = c_void_p()
        if extract(executable, 0, byref(owned), None, 1) == 1 and owned.value:
            try:
                image = QImage.fromHICON(owned.value)
            finally:
                destroy(owned)
    if image.isNull():
        return None
    if max(image.width(), image.height()) > _ICON_SIZE:
        image = image.scaled(
            _ICON_SIZE,
            _ICON_SIZE,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
    result = QBuffer()
    if result.open(QIODevice.OpenModeFlag.WriteOnly) and image.save(result, "PNG"):
        return bytes(result.data())
    return None
