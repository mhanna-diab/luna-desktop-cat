"""A small cat that lives on the desktop and tidies it when asked.

Click: pet.  Double-click: tidy the desktop.  Drag: carry the cat.  Right-click: menu.
"""
import ctypes
import json
import os
import random
import sys
import time
import tkinter as tk
import winreg
import zlib
from ctypes import wintypes as w

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except OSError:
    pass

import icons
import tidy

DESKTOP = icons.desktop_folder()
# Not AppData: programs started by a Store app get a private copy of that, so she would forget things.
STATE_DIR = os.path.join(os.path.expanduser("~"), ".desktop-cat")
LOG = os.path.join(STATE_DIR, "undo.json")
SETTINGS = os.path.join(STATE_DIR, "settings.json")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
CLEAR = "#010203"  # this colour is see-through and lets clicks pass
BELL = "DesktopCatBell"  # rung when the launcher is opened while she is already awake
u32 = ctypes.windll.user32
u32.GetForegroundWindow.restype = w.HWND
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateEventW.restype = w.HANDLE
k32.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
k32.SetEvent.argtypes = [w.HANDLE]


GAME_PATHS = ("\\steamapps\\common\\", "\\soulframe\\", "\\epic games\\", "\\riot games\\",
              "\\xboxgames\\", "\\ea games\\", "\\ubisoft game launcher\\games\\")


def save_power():
    """Lowest priority plus Windows' efficiency mode, so games always come first."""
    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = w.HANDLE
    k32.SetPriorityClass.argtypes = [w.HANDLE, w.DWORD]
    k32.SetProcessInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    me = k32.GetCurrentProcess()
    k32.SetPriorityClass(me, 0x40)
    throttle = (w.ULONG * 3)(1, 1, 1)
    k32.SetProcessInformation(me, 4, throttle, ctypes.sizeof(throttle))


def on_battery():
    status = (ctypes.c_ubyte * 12)()
    ctypes.windll.kernel32.GetSystemPowerStatus(status)
    return status[0] == 0


def program_path(hwnd):
    k32 = ctypes.WinDLL("kernel32")
    k32.OpenProcess.restype = w.HANDLE
    pid = w.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc = w.HANDLE(k32.OpenProcess(0x1000, False, pid.value))
    if not proc:
        return ""
    buf, size = ctypes.create_unicode_buffer(600), w.DWORD(600)
    k32.QueryFullProcessImageNameW(proc, 0, buf, ctypes.byref(size))
    k32.CloseHandle(proc)
    return buf.value.lower()


def game_in_front():
    """True while a game (even in a window) or anything full screen is in use."""
    hwnd = w.HWND(u32.GetForegroundWindow())
    if not hwnd:
        return False
    name = ctypes.create_unicode_buffer(64)
    u32.GetClassNameW(hwnd, name, 64)
    if name.value in ("Progman", "WorkerW", "Shell_TrayWnd", "XamlExplorerHostIslandWindow"):
        return False
    r = w.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    if r.left <= 0 and r.top <= 0 and r.right >= u32.GetSystemMetrics(0) \
            and r.bottom >= u32.GetSystemMetrics(1):
        return True
    path = program_path(hwnd)
    return any(part in path for part in GAME_PATHS)


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("width", w.LONG), ("height", w.LONG), ("planes", w.WORD),
                ("bits", w.WORD), ("rest", w.DWORD * 7)]


# poses whose frames follow the next or the last pose by themselves; all others melt into each other
DRAWN = {"hang", "sitdown", "standup", "liedown", "getup", "duck", "pick", "leap", "run", "dash"}
LOW = {"loaf", "sleep", "liedown"}
STANDING = {"walk", "carry", "run", "dash", "pick", "crouch", "leap", "stretch"}


class Sprites:
    """The drawn frames, shown with smooth see-through edges by Windows itself.

    Each picture holds only the part of the frame that is not empty, which saves most of the memory.
    """

    def __init__(self):
        with open(os.path.join(HERE, "sprites.bin"), "rb") as f:
            info = json.loads(f.readline())
            data = zlib.decompress(f.read())
        self.w, self.h, self.stride = info["w"], info["h"], info["stride"]
        ptr, num = ctypes.c_void_p, ctypes.c_int
        self.gdi = ctypes.WinDLL("gdi32")
        self.gdi.CreateCompatibleDC.restype = self.gdi.CreateDIBSection.restype = ptr
        self.gdi.CreateCompatibleDC.argtypes = [ptr]
        self.gdi.CreateDIBSection.argtypes = [ptr, ptr, w.UINT, ctypes.POINTER(ptr), ptr, w.DWORD]
        self.gdi.SelectObject.argtypes = [ptr, ptr]
        self.gdi.StretchBlt.argtypes = [ptr, num, num, num, num, ptr, num, num, num, num, w.DWORD]
        self.update = ctypes.WinDLL("user32").UpdateLayeredWindow
        self.update.argtypes = [w.HWND, ptr, ptr, ptr, ptr, ptr, w.DWORD, ptr, w.DWORD]
        self.mix = ctypes.WinDLL("msimg32").AlphaBlend
        self.mix.argtypes = [ptr, num, num, num, num, ptr, num, num, num, num, w.DWORD]
        self.reader = self.gdi.CreateCompatibleDC(None)
        self.stages = []  # full-size surfaces: this frame, the one before it, and a mix of both
        for _ in range(3):
            dc = self.gdi.CreateCompatibleDC(None)
            handle, pixels = self.bitmap(self.w, self.h)
            self.gdi.SelectObject(dc, handle)
            self.stages.append((dc, pixels))
        pictures, pos = [], 0
        for x, y, wide, high in info["boxes"]:
            handle, pixels = self.bitmap(wide, high)
            ctypes.memmove(pixels, data[pos:pos + wide * high * 4], wide * high * 4)
            pos += wide * high * 4
            pictures.append((handle, x, y, wide, high))
        self.frames = {pose: [pictures[i] for i in order] for pose, order in info["poses"].items()}

    def bitmap(self, wide, high):
        info = BITMAPINFO(40, wide, -high, 1, 32)
        where = ctypes.c_void_p()
        return self.gdi.CreateDIBSection(None, ctypes.byref(info), 0, ctypes.byref(where), None, 0), where

    def stage(self, frame, slot):
        """Put one (picture, mirrored) frame on a full-size surface."""
        (handle, x, y, wide, high), flip = frame
        dc, pixels = self.stages[slot]
        ctypes.memset(pixels, 0, self.w * self.h * 4)
        self.gdi.SelectObject(self.reader, handle)
        left, across = (self.w - x - 1, -wide) if flip else (x, wide)
        self.gdi.StretchBlt(dc, left, y, across, high, self.reader, 0, 0, wide, high, 0xCC0020)
        return dc

    def show(self, hwnd, frame, x, y, old=None, old_part=255, new_part=255):
        """Draw a frame; with 'old', a mix of the previous pose and this one."""
        dc = self.stage(frame, 0)
        if old:
            mixed, pixels = self.stages[2]
            ctypes.memset(pixels, 0, self.w * self.h * 4)
            for one, part in ((self.stage(old, 1), old_part), (dc, new_part)):
                self.mix(mixed, 0, 0, self.w, self.h, one, 0, 0, self.w, self.h, 0x01000000 | part << 16)
            dc = mixed
        at, size, zero = w.POINT(x, y), w.SIZE(self.w, self.h), w.POINT(0, 0)
        blend = (ctypes.c_ubyte * 4)(0, 0, 255, 1)
        return self.update(hwnd, None, ctypes.byref(at), ctypes.byref(size), dc, ctypes.byref(zero), 0, blend, 2)


class Cat:
    def __init__(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        self.rules = tidy.load_rules()
        self.name = self.rules.get("cat_name", "Cat")
        self.settings = {"on_top": True, "auto": False, "leave": []}
        try:
            with open(SETTINGS, encoding="utf-8") as f:
                self.settings.update(json.load(f))
        except (OSError, ValueError):
            pass

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("Desktop Cat")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", self.settings["on_top"])
        self.dpi = self.root.winfo_fpixels("1i") / 96
        self.sprites = Sprites()
        self.cw, self.ch = self.sprites.w, self.sprites.h
        self.root.geometry(f"{self.cw}x{self.ch}")
        self.canvas = tk.Canvas(self.root, width=self.cw, height=self.ch, highlightthickness=0)
        self.canvas.pack()
        self.root.update_idletasks()
        self.hwnd = u32.GetAncestor(self.root.winfo_id(), 2)
        u32.SetWindowLongW(self.hwnd, -20, u32.GetWindowLongW(self.hwnd, -20) | 0x80000)

        self.bubble = tk.Toplevel(self.root, bg=CLEAR)
        self.bubble.withdraw()
        self.bubble.overrideredirect(True)
        self.bubble.attributes("-transparentcolor", CLEAR)
        self.bubble.attributes("-topmost", self.settings["on_top"])
        self.words = tk.Canvas(self.bubble, bg=CLEAR, highlightthickness=0)
        self.words.pack()

        left, _, right, bottom = icons.work_area()
        self.x, self.y = float(random.randint(left + 300, right - 300)), float(bottom)
        self.pose, self.flip, self.frame = "sit", False, 0
        self.bubble_until = 0
        self.next_look = time.time() + 5
        self.told = 0
        self.hidden = False
        self.drag = None
        self.old_icons = None
        self.bell = k32.CreateEventW(None, False, False, BELL)
        self.job = None
        self.life = self.live()
        self.build_menu()
        for event, fn in (("<ButtonPress-1>", self.press), ("<B1-Motion>", self.motion),
                          ("<ButtonRelease-1>", self.release), ("<Double-Button-1>", self.double),
                          ("<Button-3>", self.popup)):
            self.canvas.bind(event, fn)
        self.draw()
        if not game_in_front():  # never flash up over a game
            self.root.deiconify()
            self.say(f"Meow! I'm {self.name}", 4)
        self.job = self.show("wave", 3.5)
        self.tick()

    # ---------- drawing ----------
    def draw(self):
        frames = self.sprites.frames[self.pose]
        frame = frames[self.frame % len(frames)], self.flip
        at = int(self.x - self.cw / 2), int(self.y - self.ch) + 6  # 6: rows under her paws
        kind = self.pose.split("_")[0]
        if (frame, at) != self.shown:  # redraw only when something changed
            turned = self.shown and self.flip != self.shown[0][1]
            if self.shown and (kind != self.kind or turned) and not {kind, self.kind} & DRAWN:
                for old, new in ((255, 90), (255, 180), (130, 255)):  # melt into the new pose
                    self.sprites.show(self.hwnd, frame, *at, self.shown[0], old, new)
                    time.sleep(0.03)
            self.shown, self.kind = (frame, at), kind
            self.sprites.show(self.hwnd, frame, *at)
            if self.bubble_until:
                self.put_bubble()

    def say(self, text, seconds=3):
        self.words.delete("all")
        dot, pad = 2, 14  # drawn in the same pixels as she is
        label = self.words.create_text(0, 0, text=text, anchor="nw", justify="center", fill="#33303f",
                                       width=int(240 * self.dpi), font=("Segoe UI Semibold", 10))
        _, _, tw, th = self.words.bbox(label)
        bw, bh = (tw + 2 * pad) // 4 * 4, (th + 16) // 2 * 2
        self.words.config(width=bw, height=bh + 5 * dot)
        box = []
        for colour, edge in (("#6f6a8f", 0), ("#fffaf0", dot)):
            for cut, down in ((3, 0), (1, 1), (0, 3)):  # corners in steps, like the rest of her
                box.append(self.words.create_rectangle(edge + cut * dot, edge + down * dot, bw - edge - cut * dot,
                                                       bh - edge - down * dot, fill=colour, width=0))
        for n in range(5):  # the tip, one pixel narrower on every row
            wide = (5 - n) * dot
            box.append(self.words.create_rectangle(bw // 2 - wide, bh - dot + n * dot, bw // 2 + wide, bh + n * dot, fill="#6f6a8f", width=0))
            if n < 4:
                box.append(self.words.create_rectangle(bw // 2 - wide + dot, bh - dot + n * dot, bw // 2 + wide - dot, bh + n * dot, fill="#fffaf0", width=0))
        self.words.tag_raise(label)
        self.words.move(label, (bw - tw) // 2, 7)
        self.bubble_size = bw, bh + 5 * dot
        self.bubble_until = time.time() + seconds
        self.put_bubble()
        self.bubble.deiconify()

    def put_bubble(self):
        left, top, right, _ = icons.work_area()
        bw, bh = self.bubble_size
        lift = {"sleep": .5, "loaf": .57, "liedown": .7, "getup": .7, "duck": .62, "walk": .72, "carry": .72, "pick": .72, "run": .72, "dash": .72,
                "crouch": .56, "belly": .66, "stretch": .82, "hang": .97}.get(self.pose.split("_")[0], .81)
        x = min(max(int(self.x - bw / 2), left), right - bw)
        self.bubble.geometry(f"+{x}+{max(top, int(self.y - self.ch * lift - bh + 4 * self.dpi))}")

    # ---------- behaviour: generators that yield seconds until the next step ----------
    def settle(self, pose):
        """Sit down, lie down or stand up properly before the next pose."""
        now, new = self.pose.split("_")[0], pose.split("_")[0]
        if now in ("hang", "belly") or new in ("hang", "belly"):
            return
        if now in STANDING and new not in STANDING:
            yield from self.play("sitdown", 0.09)
        if now not in LOW and new in LOW:
            yield from self.play("liedown", 0.09)
        if new == "sleep" and now != "sleep" or now == "sleep" and new != "sleep":  # eyes shut before she curls up
            self.pose, self.frame = "loaf_blink", 1
            yield 0.6
        if now in LOW and new not in LOW:
            yield from self.play("getup", 0.09)
        if now not in STANDING and new in STANDING:
            yield from self.play("standup", 0.08)
        if new == "crouch":
            yield from self.play("duck", 0.08)

    def show(self, pose, seconds, step=0.12):
        yield from self.settle(pose)
        self.pose, self.frame = pose, 0
        end = time.time() + seconds
        while time.time() < end:
            yield step
            self.frame += 1

    def idle(self, pose, seconds):
        """Breathe, and at random moments blink, swish or twitch an ear."""
        yield from self.settle(pose)
        extras = {"sit": ("sit_blink", "sit_blink", "sit_tail", "sit_ear", None), "loaf": ("loaf_blink", None)}[pose]
        end, slow = time.time() + seconds, on_battery()
        while time.time() < end:
            step = 0.7 if slow else 0.35
            for k in range(8):  # one breath, with her eyes on the mouse
                self.pose, self.frame = pose + ("" if slow else self.gaze()), k
                yield step
            extra = random.choice(extras)
            if extra:
                yield from self.play(extra, 0.09)

    def gaze(self):
        """Which way she looks: at the mouse when it is to one side of her, not too far away."""
        mx, my = self.root.winfo_pointerxy()
        side = (mx - self.x) * (-1 if self.flip else 1)
        if abs(side) < 110 or abs(side) > 900 or my < self.y - 700:
            return ""
        return "_right" if side > 0 else "_left"

    def play(self, pose, step):
        """Every frame of a pose, once."""
        self.pose = pose
        for self.frame in range(len(self.sprites.frames[pose])):
            yield step

    def go(self, x, y, speed=None, pose="walk"):
        left, _, right, bottom = icons.work_area()
        x = min(max(x, left + self.cw / 2), right - self.cw / 2)
        y = min(max(y, self.ch), bottom)
        speed = (speed or 4.5) * self.dpi
        fast = {"walk": "run", "carry": "dash"}.get(pose)
        if abs(x - self.x) + abs(y - self.y) > 8:
            yield from self.settle(pose)
        pace, walked = 1.5, 0
        soft = 6 if speed < 10 * self.dpi else 2  # brisk when there is work to do
        while True:
            dx, dy = x - self.x, y - self.y
            dist = (dx * dx + dy * dy) ** 0.5
            pace = min(speed, pace + speed / soft, 1.5 + dist * 1.5 / soft)  # ease in and out
            if dist <= pace:
                self.x, self.y = x, y
                return
            if abs(dx) > 2:
                self.flip = dx < 0
            self.x += dx / dist * pace
            self.y += dy / dist * pace
            running = fast and pace > 13 * self.dpi
            self.pose = fast if running else pose
            walked += 0.6 if running else min(pace / self.sprites.stride, 3)  # paws never slide over the ground
            self.frame = int(walked)
            yield 0.05

    def leap(self, x):
        """One jump to x: push off, fly in a low arc, land."""
        start, ground, steps = self.x, self.y, 9
        self.pose, self.frame = "leap", 0
        yield 0.08
        for i in range(1, steps + 1):
            part = i / steps
            self.frame = 1 if part < .3 else 2 if part < .8 else 3
            self.x, self.y = start + (x - start) * part, ground - 190 * part * (1 - part)
            yield 0.04
        self.frame = 4
        yield 0.1
        self.frame = 3
        yield 0.06

    def live(self):
        while True:
            left, _, right, bottom = icons.work_area()
            if abs(self.y - bottom) > 2:
                yield from self.go(self.x, bottom, 24, "hang")  # drops back down
            what = random.choices(("sit", "loaf", "groom", "walk", "sleep", "chase"),
                                  (2, 3, 1, 0, 8, 0) if on_battery() else (3, 4, 2, 2, 5, 1))[0]
            if what == "walk":
                yield from self.go(random.randint(left, right), bottom)
            elif what == "sleep":
                yield from self.show("sleep", random.randint(60, 180), 0.8)
                yield from self.show("stretch", 2.4, 0.15)
                yield from self.show("yawn", 1.6, 0.15)
            elif what == "chase":
                yield from self.chase()
            elif what == "loaf":
                yield from self.idle("loaf", random.randint(15, 40))
            elif what == "groom":
                yield from self.show("groom", random.randint(4, 8), 0.16)
            else:
                yield from self.idle("sit", random.randint(6, 18))

    def chase(self):
        """Pounce towards the mouse when it is close by, stopping short so she never covers it."""
        bottom = icons.work_area()[3]
        mx, my = self.root.winfo_pointerxy()
        gap = mx - self.x
        if my < bottom - 350 or not 250 < abs(gap) < 800:
            return
        self.flip = gap < 0
        there = mx - (170 if gap > 0 else -170)
        edge = self.cw / 2
        there = min(max(there, icons.work_area()[0] + edge), icons.work_area()[2] - edge)
        yield from self.show("crouch", 1.8, 0.1)
        if abs(there - self.x) > 260:  # too far for one jump: run closer first
            yield from self.go(there - (220 if gap > 0 else -220), bottom, 15)
        yield from self.leap(there)
        yield from self.show("up", 3, 0.15)

    def belly(self):
        self.say("Okay, belly rubs!", 3)
        yield from self.show("belly", 5.4, 0.18)

    def notice(self):
        yield from self.show("up", 6, 0.15)

    def pet(self):
        self.say(random.choice(("Purrr...", "Mrrp!", "More, please", "Purr purr", "Meow!")), 2)
        yield from self.show("happy", 2.4, 0.1)

    def found(self, asked=False):
        """Loose files to tidy. By herself she leaves alone what was put back with Undo."""
        if asked and self.settings["leave"]:
            self.keep(leave=[])
        return [c for c in tidy.find_clutter(DESKTOP, self.rules, asked) if c[0] not in self.settings["leave"]]

    def clean(self, clutter=None):
        clutter = clutter or self.found(asked=True)
        if not clutter:
            self.say("All tidy already!", 3)
            yield from self.show("happy", 2.5)
            return
        self.say(f"Time to tidy {len(clutter)} file{'s' * (len(clutter) > 1)}!", 2)
        yield from self.show("happy", 1)
        clean_id, done, skipped = time.time(), 0, 0
        brisk = len(clutter) > 12  # with many files she skips the picking up and putting down
        speed = 60 if brisk else 30
        for name, folder in clutter:
            spots = self.spots()
            spot = spots.get(name) or spots.get(os.path.splitext(name)[0])
            home = spots.get(folder.split("\\")[0])
            if spot:
                yield from self.go(spot[0], spot[1] + self.ch / 2, speed)
                if not brisk:
                    yield from self.pick(0, 1)
            moved = tidy.move(DESKTOP, name, folder)
            if not moved:
                skipped += 1
                continue
            tidy.remember(LOG, clean_id, moved)
            done += 1
            if home:
                if not brisk:
                    yield from self.pick(2)
                yield from self.go(home[0], home[1] + self.ch / 2, speed, "carry")
                if not brisk:
                    yield from self.pick(1, 0)
            yield 0.05
        note = f"\n{skipped} in use, left alone" if skipped else ""
        self.say(f"Done! {done} tidied{note}", 5)
        yield from self.show("happy", 3)

    def pick(self, *frames):
        """Bend down for a paper (0, 1), lift it (2), or put it down again (1, 0)."""
        self.pose = "pick"
        for self.frame in frames:
            yield 0.08

    def spots(self):
        try:
            return icons.screen_positions()
        except OSError:
            return {}

    def line_up(self):
        try:
            names = list(os.scandir(DESKTOP))
            folders = {e.name for e in names if e.is_dir()}
            links = set()
            for place in (DESKTOP, os.path.join(os.environ["PUBLIC"], "Desktop")):
                links |= {os.path.splitext(n)[0] for n in os.listdir(place)
                          if n.lower().endswith(tidy.SHORTCUTS)}
            new, old = icons.neat_layout(folders, links)
            icons.place(new)
            self.old_icons = old
            self.say("Everything in line!", 3)
        except OSError:
            self.say("I couldn't reach the icons", 3)
        yield from self.show("happy", 2.5)

    def icons_back(self):
        if self.old_icons:
            try:
                icons.place(self.old_icons)
                self.old_icons = None
                self.say("Icons are back", 3)
            except OSError:
                self.say("I couldn't reach the icons", 3)
        else:
            self.say("No icon change to undo", 3)
        yield from self.idle("sit", 2)

    def undo(self):
        back, left = tidy.undo_last(LOG)
        if back:
            self.keep(leave=sorted({os.path.basename(p) for p in back}.union(self.settings["leave"])))
        text = f"Put {len(back)} back.\nI'll leave them there" if back or left else "Nothing to undo"
        self.say(text + (f"\n{left} couldn't move" if left else ""), 4)
        yield from self.idle("sit", 3)

    def start(self, job):
        """Run something the person asked for. A clean in progress is never cut short."""
        if self.job and self.busy:
            return
        self.job, self.busy = job, job.__name__ in ("clean", "line_up", "undo", "icons_back")

    busy = False
    gaming = False
    pets = ()
    next_game_check = 0
    shown = None
    kind = "sit"

    # ---------- main loop ----------
    def tick(self):
        delay = 0.1
        try:
            now = time.time()
            if self.bubble_until and now > self.bubble_until:
                self.bubble.withdraw()
                self.bubble_until = 0
            if now > self.next_game_check:
                self.next_game_check = now + 1
                self.gaming = game_in_front()
            hide = self.gaming and not (self.job and self.busy)
            if hide != self.hidden:
                self.hidden = hide
                if hide:
                    self.root.withdraw()
                    self.bubble.withdraw()
                else:
                    self.root.deiconify()
                    self.root.update_idletasks()
                    self.shown = None
            if hide:
                delay = 4  # asleep: one tiny check every 4 seconds
            elif self.drag:
                if self.drag[4]:
                    self.frame += 1
                    self.draw()
            else:
                if k32.WaitForSingleObject(self.bell, 0) == 0:
                    self.root.lift()
                    self.say("I'm right here!", 3)
                    self.start(self.show("wave", 3))
                if now > self.next_look and not self.job:
                    self.look()
                try:
                    delay = next(self.job or self.life)
                except StopIteration:
                    self.job, self.busy = None, False
                    self.life = self.live()
                self.draw()
        except Exception as err:  # keep the cat alive, but leave a trace
            self.job, self.busy, self.life = None, False, self.live()
            with open(os.path.join(STATE_DIR, "errors.txt"), "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M')} {type(err).__name__}: {err}\n")
            delay = 2
        self.root.after(int(delay * 1000), self.tick)

    def look(self):
        self.next_look = time.time() + 60
        leave = self.settings["leave"]
        if leave:  # forget names that are gone, so a new file with an old name is still tidied
            here = [n for n in leave if os.path.exists(os.path.join(DESKTOP, n))]
            if here != leave:
                self.keep(leave=here)
        clutter = self.found()
        count = len(clutter)
        if count and self.settings["auto"]:
            self.start(self.clean(clutter))
        elif count > self.told:
            self.say(f"{count} loose file{'s' * (count > 1)} here.\nDouble-click me to tidy", 7)
            self.start(self.notice())
        self.told = count

    # ---------- mouse ----------
    def press(self, e):
        self.drag = [e.x_root, e.y_root, self.x, self.y, False]

    def motion(self, e):
        if self.drag and not self.busy:
            dx, dy = e.x_root - self.drag[0], e.y_root - self.drag[1]
            if self.drag[4] or abs(dx) + abs(dy) > 8:
                self.drag[4] = True
                self.pose = "hang"  # held by the scruff
                self.x, self.y = float(e.x_root), float(e.y_root + self.ch * .9)
                self.draw()

    def release(self, _):
        moved = self.drag and self.drag[4]
        self.drag = None
        if moved:
            self.life = self.live()
            return
        now = time.time()
        self.pets = [t for t in self.pets if now - t < 8] + [now]
        if len(self.pets) >= 3:
            self.pets = []
            self.start(self.belly())
        elif not self.job:
            self.start(self.pet())

    def double(self, _):
        self.drag = None
        self.told = 0
        self.start(self.clean())

    # ---------- menu ----------
    def build_menu(self):
        self.menu = tk.Menu(self.root, tearoff=0)
        self.on_top = tk.BooleanVar(value=self.settings["on_top"])
        self.auto = tk.BooleanVar(value=self.settings["auto"])
        self.startup = tk.BooleanVar(value=self.starts_with_windows())
        add = self.menu.add_command
        add(label="Tidy my desktop", command=lambda: self.double(None))
        add(label="Undo last tidy", command=lambda: self.start(self.undo()))
        self.menu.add_separator()
        add(label="Line up icons", command=lambda: self.start(self.line_up()))
        add(label="Undo icon line-up", command=lambda: self.start(self.icons_back()))
        self.menu.add_separator()
        check = self.menu.add_checkbutton
        check(label="Tidy by itself", variable=self.auto, command=self.save)
        check(label="Stay above windows", variable=self.on_top, command=self.save)
        check(label="Start with Windows", variable=self.startup, command=self.set_startup)
        self.menu.add_separator()
        add(label="Edit sorting rules", command=lambda: os.startfile(os.path.join(HERE, "rules.json"), "edit"))
        add(label="Goodbye (close)", command=self.root.destroy)

    def popup(self, e):
        self.menu.tk_popup(e.x_root, e.y_root)
        self.menu.grab_release()

    def save(self):
        self.keep(on_top=self.on_top.get(), auto=self.auto.get())
        self.told = 0
        self.root.attributes("-topmost", self.settings["on_top"])
        self.bubble.attributes("-topmost", self.settings["on_top"])

    def keep(self, **changes):
        self.settings.update(changes)
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(self.settings, f)

    def starts_with_windows(self):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            try:
                winreg.QueryValueEx(key, "DesktopCat")
                return True
            except FileNotFoundError:
                return False

    def set_startup(self):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if self.startup.get():
                exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
                winreg.SetValueEx(key, "DesktopCat", 0, winreg.REG_SZ, f'"{exe}" "{os.path.abspath(__file__)}"')
                self.say("See you after every restart!", 3)
            else:
                winreg.DeleteValue(key, "DesktopCat")


if __name__ == "__main__":
    lock = k32.CreateMutexW(None, False, "DesktopCatIsHome")
    if ctypes.get_last_error() == 183:  # a cat is already running: let her know someone called
        k32.SetEvent(k32.CreateEventW(None, False, False, BELL))
    else:
        save_power()
        Cat().root.mainloop()
