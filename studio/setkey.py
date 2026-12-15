"""복사해 둔 구글 API 키를 음악용 키(GEMINI_MUSIC_KEY)로 저장. save-key.bat 이 실행한다.

키는 화면에 보여 주지 않고 프로젝트 폴더에도 남기지 않는다. Windows 사용자 환경변수에만 저장한다.
"""
import json
import re
import sys
import tkinter
import urllib.error
import urllib.request
import winreg

NAME = "GEMINI_MUSIC_KEY"
KEY_RE = re.compile(r"(AIza|AQ\.)[\w.-]{30,200}", re.A)


def check(key):
    """음악 모델을 볼 수 있는 키인지 확인 (목록 조회라 요금 없음). 문제가 있으면 이유를 돌려준다."""
    req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000", headers={"x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            names = [m["name"] for m in json.load(r)["models"]]
    except urllib.error.HTTPError as e:
        return f"구글이 이 키를 받아 주지 않아요 ({e.code}). 키를 다시 복사해 주세요."
    except OSError:
        return "구글에 연결하지 못했어요. 인터넷을 확인하고 다시 실행하세요."
    return None if "models/lyria-3.5" in names else "이 키로는 음악 모델을 쓸 수 없어요."


def save(key):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, key)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    win = tkinter.Tk()
    win.withdraw()
    try:
        key = win.clipboard_get().strip()
    except tkinter.TclError:
        key = ""
    if not KEY_RE.fullmatch(key):
        return print("복사된 API 키가 없어요. AI Studio에서 키를 복사한 뒤 다시 실행하세요.")
    problem = check(key)
    if problem:
        return print(problem)
    save(key)
    win.clipboard_clear()
    win.update()
    print("음악용 키를 저장했어요. 다음 노래부터 이 키로 만들어요.\n복사해 둔 키는 클립보드에서 지웠어요.")


if __name__ == "__main__":
    main()
