import sys, ctypes
from ctypes import wintypes
import keyboard

THBF_ENABLED = 0x0
THB_FLAGS = 0x8
THB_TOOLTIP = 0x4
WM_COMMAND = 0x0111
GWLP_WNDPROC = -4

ID_PREV, ID_PLAY, ID_NEXT = 4001, 4002, 4003

class THUMBBUTTON(ctypes.Structure):
    _fields_ = [
        ("dwMask", wintypes.DWORD),
        ("iId", wintypes.UINT),
        ("iBitmap", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 260),
        ("dwFlags", wintypes.DWORD),
    ]

class WindowsMediaBridge:
    def __init__(self, tk_window, callbacks):
        self.win = tk_window
        self.cb = callbacks
        self._hooks = []
        self._old_wndproc = None
        self._new_wndproc = None
        self._bind_media_keys()
        if sys.platform == "win32":
            self.win.after(300, self._init_taskbar_buttons)

    def _bind_media_keys(self):
        key_map = {
            "play/pause media": self.cb["play_pause"],
            "next track": self.cb["next"],
            "previous track": self.cb["prev"],
            "stop media": self.cb["stop"],
        }
        for key_name, fn in key_map.items():
            try:
                h = keyboard.on_press_key(key_name, lambda e, f=fn: self.win.after(0, f))
                self._hooks.append(h)
            except Exception:
                pass

    def _init_taskbar_buttons(self):
        try:
            hwnd = ctypes.windll.user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            # Subclass WndProc to capture thumbnail button clicks (WM_COMMAND)
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            def wnd_proc(h, msg, wparam, lparam):
                if msg == WM_COMMAND:
                    cmd_id = wparam & 0xFFFF
                    if cmd_id == ID_PREV:
                        self.win.after(0, self.cb["prev"])
                        return 0
                    if cmd_id == ID_PLAY:
                        self.win.after(0, self.cb["play_pause"])
                        return 0
                    if cmd_id == ID_NEXT:
                        self.win.after(0, self.cb["next"])
                        return 0
                return ctypes.windll.user32.CallWindowProcW(self._old_wndproc, h, msg, wparam, lparam)

            self._new_wndproc = WNDPROC(wnd_proc)
            self._old_wndproc = ctypes.windll.user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, self._new_wndproc)

            # Initialize COM ITaskbarList3 to attach 3 thumbnail buttons
            ctypes.windll.ole32.CoInitialize(None)
            clsid = ctypes.create_string_buffer(16)
            iid = ctypes.create_string_buffer(16)
            ctypes.windll.ole32.CLSIDFromString("{56FDF344-FD6D-11d0-958A-006097C9A090}", clsid)
            ctypes.windll.ole32.IIDFromString("{EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF}", iid)

            tb_ptr = ctypes.c_void_p()
            if ctypes.windll.ole32.CoCreateInstance(clsid, None, 1, iid, ctypes.byref(tb_ptr)) == 0 and tb_ptr:
                vtbl = ctypes.cast(tb_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                hr_init = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)(vtbl[3])
                thumb_add = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, wintypes.HWND, wintypes.UINT, ctypes.POINTER(THUMBBUTTON))(vtbl[15])
                hr_init(tb_ptr)

                btns = (THUMBBUTTON * 3)()
                specs = [(ID_PREV, "Previous Block"), (ID_PLAY, "Play / Pause"), (ID_NEXT, "Next Block")]
                for idx, (bid, tip) in enumerate(specs):
                    btns[idx].dwMask = THB_TOOLTIP | THB_FLAGS
                    btns[idx].iId = bid
                    btns[idx].szTip = tip
                    btns[idx].dwFlags = THBF_ENABLED
                thumb_add(tb_ptr, hwnd, 3, btns)
        except Exception:
            pass

    def close(self):
        for h in self._hooks:
            try:
                keyboard.unhook(h)
            except Exception:
                pass
