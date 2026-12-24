"""File sorting for the desktop cat. Moves only: nothing is ever deleted or overwritten."""
import json
import os
import re
import stat
import time

HERE = os.path.dirname(os.path.abspath(__file__))
UNFINISHED = (".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload")
SHORTCUTS = (".lnk", ".url")


def load_rules(path=os.path.join(HERE, "rules.json")):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def destination(name, rules, desktop):
    """Folder for a file name: inside the main folder, unless that folder is already out on the desktop."""
    stem, ext = os.path.splitext(name)
    folder = next((r["folder"] for r in rules["by_name"] if re.search(r["match"], name, re.IGNORECASE)), None)
    folder = folder or next((place for place, exts in rules["by_type"].items() if ext.lower() in exts),
                            rules["anything_else"])
    folder = folder.replace("{name}", stem.strip(" ."))
    if os.path.isdir(os.path.join(desktop, folder.split("\\")[0])):
        return folder
    return os.path.join(rules["main_folder"], folder)


def in_use(path):
    """Renaming a file to its own name fails on Windows while another program holds it open."""
    try:
        os.rename(path, path)
        return False
    except OSError:
        return True


def find_clutter(desktop, rules, asked=False):
    """[(file name, folder)] for loose files that are safe to move right now.

    When the person asks, only unfinished files are left out. By herself she also leaves open files,
    waits a minute for new ones, and waits an hour for unknown kinds and for kinds people keep saving
    as they work: moving those too early would leave two copies.
    """
    entries = list(os.scandir(desktop))
    downloading = any(e.name.lower().endswith(UNFINISHED) for e in entries)
    found = []
    now = time.time()
    for entry in entries:
        low = entry.name.lower()
        if low.startswith(("~$", ".")) or low.endswith(UNFINISHED + SHORTCUTS):
            continue
        try:
            if not entry.is_file():
                continue
            info = entry.stat()
        except OSError:
            continue
        if info.st_file_attributes & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM):
            continue
        if downloading and not info.st_size:
            continue  # Firefox holds the name with an empty file until the download is done
        folder = destination(entry.name, rules, desktop)
        if not asked:
            slow = os.path.basename(folder) == rules["anything_else"] or low.endswith(tuple(rules["wait_an_hour"]))
            if now - max(info.st_mtime, info.st_ctime) < (3600 if slow else 60) or in_use(entry.path):
                continue
        found.append((entry.name, folder))
    return sorted(found, key=lambda x: (x[1], x[0].lower()))


def free_name(folder, name):
    stem, ext = os.path.splitext(name)
    candidate, n = name, 2
    while os.path.exists(os.path.join(folder, candidate)):
        candidate = f"{stem} ({n}){ext}"
        n += 1
    return os.path.join(folder, candidate)


def move(desktop, name, folder):
    """Move one file. Returns [from, to], or None if it is gone or open in a program."""
    src = os.path.join(desktop, name)
    if not os.path.isfile(src) or in_use(src):
        return None
    dst_dir = os.path.join(desktop, folder)
    try:
        os.makedirs(dst_dir, exist_ok=True)
        dst = free_name(dst_dir, name)
        os.rename(src, dst)  # on Windows this refuses to overwrite
    except OSError:
        return None
    return [src, dst]


def _read_log(log):
    try:
        with open(log, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def _write_log(log, data):
    with open(log + ".new", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(log + ".new", log)


def remember(log, clean_id, moved):
    """Record a move straight away, so undo still works if the cat is closed mid-clean."""
    data = _read_log(log)
    if not data or data[-1]["id"] != clean_id:
        data.append({"id": clean_id, "when": time.strftime("%Y-%m-%d %H:%M"), "moves": []})
    data[-1]["moves"].append(moved)
    _write_log(log, data[-50:])


def undo_last(log):
    """Put the last clean back. Returns (paths that are back, how many could not be moved)."""
    data = _read_log(log)
    if not data:
        return [], 0
    back, left = [], []
    for src, dst in reversed(data[-1]["moves"]):
        try:
            if os.path.exists(src):
                raise OSError("something else has that name now")
            os.rename(dst, src)
            back.append(src)
        except OSError:
            left.insert(0, [src, dst])
    if left:
        data[-1]["moves"] = left
    else:
        data.pop()
    _write_log(log, data)
    return back, len(left)
