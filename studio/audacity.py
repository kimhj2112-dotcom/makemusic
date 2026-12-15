"""Audacity 4 다루기 — 편곡 트랙을 열고 재생 · 멈춤 · 처음으로를 보낸다 (Windows).

REA 와 직접 확인으로 알아낸 것 (Audacity 4.0.2, 2026-12-12):
- Audacity 3 의 스크립트 파이프(mod-script-pipe, \\\\.\\pipe\\ToSrvPipe)는 4.0 에 없다. 모듈 폴더도 없다.
- 실행 파일에 오디오 파일 여러 개를 넘기면 (이미 켜져 있어도) 같은 프로세스에 새 창이 열리고 파일마다 트랙 하나가 생긴다.
  트랙 이름은 파일 이름(확장자 빼고), 창 제목은 「첫 파일 이름 * - Audacity 4.0」.
- 그 창을 앞으로 가져와 키를 보내면 Space = 재생/멈춤, Home = 처음으로, End = 끝으로 가 동작한다.
- 다른 통로: QLocalServer "Audacity4" (MuseScore 틀의 창 사이 통신 ipc_whois · ipc_ping …) 는 내부용이라 쓰지 않는다.
- 효과 · 내보내기 · 저장은 대화상자가 떠서 자동으로 누르지 않는다 → 사람이 Audacity 에서 한다.
"""
import ctypes
import os
import subprocess
import time
from ctypes import wintypes as W
from pathlib import Path

CANDIDATES = [os.environ.get("AUDACITY_EXE", ""), r"C:\Program Files\Audacity 4\bin\Audacity4.exe",
              r"C:\Program Files (x86)\Audacity 4\bin\Audacity4.exe"]
KEYS = {"play": 0x20, "stop": 0x20, "rewind": 0x24, "end": 0x23}  # Space · Home · End


class Missing(Exception):
    pass


def exe():
    for c in CANDIDATES:
        if c and Path(c).is_file():
            return Path(c)
    return None


def _image(pid):
    """프로세스 실행 파일 이름 (tasklist 는 이 컴퓨터에서 30초가 걸려 Win32 로 바로 묻는다)."""
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(600), W.DWORD(600)
        return Path(buf.value).name.lower() if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else ""
    finally:
        k.CloseHandle(h)


def windows():
    """[(hwnd, 제목)] — 보이는 Audacity 4 창 (위에 있는 창부터)."""
    if os.name != "nt":
        return []
    u, out, names = ctypes.windll.user32, [], {}

    @ctypes.WINFUNCTYPE(ctypes.c_bool, W.HWND, W.LPARAM)
    def each(h, _):
        if not u.IsWindowVisible(h):
            return True
        buf = ctypes.create_unicode_buffer(300)
        u.GetWindowTextW(h, buf, 300)
        if "Audacity" not in buf.value:
            return True
        pid = W.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value not in names:
            names[pid.value] = _image(pid.value)
        if names[pid.value] == "audacity4.exe":
            out.append((int(h), buf.value))
        return True

    u.EnumWindows(each, 0)
    return out


def status():
    e = exe()
    wins = windows()
    return {"installed": bool(e), "running": bool(wins), "path": str(e or ""), "windows": [t for _, t in wins]}


def open_tracks(paths, wait=90):
    """파일마다 트랙 하나인 새 Audacity 창을 연다 → (hwnd, 제목). 창을 못 찾으면 hwnd 0.
    긴 트랙은 불러오는 데 30초 넘게 걸리기도 한다 (그동안 제목이 「Audacity 4.0」 인 빈 창이 잠깐 보인다)."""
    e = exe()
    if not e:
        raise Missing("Audacity 4 를 찾지 못했어요. 설치하거나 AUDACITY_EXE 환경변수에 Audacity4.exe 경로를 적어 주세요.")
    before = {h for h, _ in windows()}
    subprocess.Popen([str(e), *[str(p) for p in paths]], close_fds=True)
    heads = [Path(p).stem for p in paths]  # 창 제목은 트랙 중 하나의 이름 (Audacity 가 마지막 파일 이름을 쓰기도 한다)
    head = heads[0]
    end = time.time() + wait
    while time.time() < end:
        time.sleep(0.5)
        for h, t in windows():
            if h not in before and any(t.startswith(x + " ") for x in heads):
                time.sleep(1.5)  # 트랙을 다 불러올 때까지
                return h, t
    return 0, head


def alive(hwnd):
    return bool(hwnd) and os.name == "nt" and bool(ctypes.windll.user32.IsWindow(hwnd)) and any(h == hwnd for h, _ in windows())


def send(hwnd, action):
    """창을 앞으로 가져와 키 하나를 보낸다. play/stop 은 같은 Space (재생 ↔ 멈춤)."""
    if not alive(hwnd):
        raise Missing("편곡을 연 Audacity 창이 닫혔어요. 「Audacity로 열기」를 다시 눌러 주세요.")
    u = ctypes.windll.user32
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)  # SW_RESTORE
    u.keybd_event(0x12, 0, 0, 0)  # Alt 를 한 번 눌렀다 떼야 다른 프로그램 창을 앞으로 가져올 수 있다
    u.keybd_event(0x12, 0, 2, 0)
    u.SetForegroundWindow(hwnd)
    for _ in range(10):
        if u.GetForegroundWindow() == hwnd:
            break
        time.sleep(0.1)
    else:
        raise Missing("Audacity 창을 앞으로 가져오지 못했어요. Audacity 창을 한 번 눌러 준 뒤 다시 시도하세요.")
    time.sleep(0.15)
    vk = KEYS[action]
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, 2, 0)
