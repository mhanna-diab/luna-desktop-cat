"""Reads and sets desktop icon positions by talking to Explorer's icon list."""
import ctypes
import os
from ctypes import wintypes as w

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)

u32.FindWindowW.restype = u32.FindWindowExW.restype = w.HWND
u32.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
u32.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
u32.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, ctypes.c_size_t, ctypes.c_ssize_t,
                                    w.UINT, w.UINT, ctypes.POINTER(ctypes.c_size_t)]
u32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
u32.ClientToScreen.argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
u32.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
k32.OpenProcess.restype = w.HANDLE
k32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
k32.CloseHandle.argtypes = [w.HANDLE]
k32.VirtualAllocEx.restype = ctypes.c_void_p
k32.VirtualAllocEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, w.DWORD, w.DWORD]
k32.VirtualFreeEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, w.DWORD]
for fn in (k32.ReadProcessMemory, k32.WriteProcessMemory):
    fn.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t,
                   ctypes.POINTER(ctypes.c_size_t)]

COUNT, GETPOS, SETPOS, SPACING, GETTEXT = 0x1004, 0x1010, 0x100F, 0x1033, 0x1073


class LVITEM(ctypes.Structure):
    _fields_ = [("mask", w.UINT), ("iItem", ctypes.c_int), ("iSubItem", ctypes.c_int),
                ("state", w.UINT), ("stateMask", w.UINT), ("pszText", ctypes.c_void_p),
                ("cchTextMax", ctypes.c_int), ("iImage", ctypes.c_int), ("lParam", ctypes.c_ssize_t),
                ("rest", ctypes.c_byte * 40)]


def _send(hwnd, msg, wp=0, lp=0):
    out = ctypes.c_size_t()
    ok = u32.SendMessageTimeoutW(hwnd, msg, wp, lp, 2, 1000, ctypes.byref(out))
    if not ok:
        raise OSError("Explorer did not answer")
    return out.value


def _list_window():
    view = u32.FindWindowExW(u32.FindWindowW("Progman", None), None, "SHELLDLL_DefView", None)
    worker = None
    while not view:
        worker = u32.FindWindowExW(None, worker, "WorkerW", None)
        if not worker:
            raise OSError("desktop icon list not found")
        view = u32.FindWindowExW(worker, None, "SHELLDLL_DefView", None)
    return u32.FindWindowExW(view, None, "SysListView32", None)


def read():
    """[(index, label, x, y)] in the icon list's own pixels."""
    hwnd = _list_window()
    pid = w.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc = k32.OpenProcess(0x0008 | 0x0010 | 0x0020, False, pid.value)
    if not proc:
        raise OSError("cannot open Explorer")
    mem = k32.VirtualAllocEx(proc, None, 4096, 0x3000, 0x04)
    try:
        if not mem:
            raise OSError("no memory in Explorer")
        result = []
        for i in range(_send(hwnd, COUNT)):
            pt, text = w.POINT(), ctypes.create_unicode_buffer(260)
            _send(hwnd, GETPOS, i, mem)
            k32.ReadProcessMemory(proc, mem, ctypes.byref(pt), ctypes.sizeof(pt), None)
            item = LVITEM(pszText=mem + 512, cchTextMax=260)
            k32.WriteProcessMemory(proc, mem, ctypes.byref(item), ctypes.sizeof(item), None)
            _send(hwnd, GETTEXT, i, mem)
            k32.ReadProcessMemory(proc, mem + 512, text, 520, None)
            result.append((i, text.value, pt.x, pt.y))
        return result
    finally:
        if mem:
            k32.VirtualFreeEx(proc, mem, 0, 0x8000)
        k32.CloseHandle(proc)


def screen_positions():
    """{label: (x, y)} at the middle of each icon, in screen pixels."""
    hwnd = _list_window()
    origin = w.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(origin))
    return {name: (x + origin.x + 24, y + origin.y + 24) for _, name, x, y in read()}


def place(positions, passes=6):
    """Move icons to {label: (x, y)}. Returns how many could not reach their spot.

    Explorer bumps an icon along when its spot is still taken, so repeat until all have landed.
    """
    hwnd = _list_window()
    for _ in range(passes):
        wrong = [(positions[name], i) for i, name, x, y in read()
                 if name in positions and tuple(positions[name]) != (x, y)]
        if not wrong:
            return 0
        for (x, y), i in sorted(wrong):
            _send(hwnd, SETPOS, i, ((y & 0xFFFF) << 16) | (x & 0xFFFF))
    return sum(1 for _, name, x, y in read()
               if name in positions and tuple(positions[name]) != (x, y))


def neat_layout(folders, shortcuts):
    """Column by column from the top left: system icons, folders, shortcuts, then loose files."""
    items = read()
    if not items:
        return {}, {}
    hwnd = _list_window()
    spacing = _send(hwnd, SPACING)
    dx, dy = spacing & 0xFFFF, (spacing >> 16) & 0xFFFF
    rect = w.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(rect))
    left = min(x for _, _, x, _ in items) % dx
    top = min(y for _, _, _, y in items) % dy
    rows = max(1, (work_area()[3] - top) // dy)
    known_files = set(os.listdir(desktop_folder()))
    stems = {os.path.splitext(n)[0] for n in known_files} | known_files

    def group(name):
        if name in folders:
            return 1
        if name in shortcuts:
            return 2
        return 3 if name in stems else 0

    order = sorted(items, key=lambda it: (group(it[1]), it[1].lower()))
    new = {it[1]: (left + dx * (n // rows), top + dy * (n % rows)) for n, it in enumerate(order)}
    old = {name: (x, y) for _, name, x, y in items}
    return new, old


def desktop_folder():
    """Where Windows keeps this person's desktop, also when OneDrive has taken it over."""
    path = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, path)
    return path.value


def work_area():
    r = w.RECT()
    u32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)
    return r.left, r.top, r.right, r.bottom
