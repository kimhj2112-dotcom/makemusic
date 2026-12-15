"""OpenUtau 로 바꾼 가사 · MIDI 를 진짜 노래 합성 음원으로 부르게 한다 (「OpenUtau 목소리」).

화면 없는 렌더러 `ou-render` (OpenUtau.Core 를 그대로 쓰는 작은 .NET 프로그램, ou-render/ 폴더 · build.bat 으로 빌드)를 부른다.
  - 음원(보이스뱅크) 폴더: 환경변수 MAKEMUSIC_OU_SINGERS (기본 ~/tools/openutau/Singers). OpenUtau 처럼 음원마다 폴더 하나.
  - 렌더러: 환경변수 MAKEMUSIC_OU_RENDER (기본 ~/tools/ou-render/OuRender.exe)
"""
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

import numpy as np

HOME = Path.home()
SINGERS = Path(os.environ.get("MAKEMUSIC_OU_SINGERS") or HOME / "tools" / "openutau" / "Singers")
EXE = Path(os.environ.get("MAKEMUSIC_OU_RENDER") or HOME / "tools" / "ou-render" / "OuRender.exe")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class Missing(Exception):
    """렌더러나 음원이 없거나, 렌더가 실패했다 (화면에 그대로 보여 줄 말)."""


def _run(args, timeout):
    if not EXE.is_file():
        raise Missing(f"OpenUtau 렌더러가 없어요 ({EXE}). makemusic 폴더의 ou-render\\build.bat 을 한 번 실행해 주세요.")
    r = subprocess.run([str(EXE), *map(str, args)], capture_output=True, timeout=timeout, creationflags=NO_WINDOW, cwd=str(EXE.parent))
    out = r.stdout.decode("utf-8", "replace")
    err = r.stderr.decode("utf-8", "replace")
    if r.returncode:
        why = [l[6:] for l in err.splitlines() if l.startswith("ERROR ")]
        raise Missing(("OpenUtau: " + why[0]) if why else f"OpenUtau 렌더러가 실패했어요 (코드 {r.returncode}): {err.strip()[-300:]}")
    return out, err


_cache = {}


def _stamp():
    """음원 폴더가 바뀌었는지 (폴더를 넣고 빼면 바뀐다)."""
    if not SINGERS.is_dir():
        return ()
    return tuple(sorted((p.name, int(p.stat().st_mtime)) for p in SINGERS.iterdir()))


def singers():
    """설치된 음원 · 한국어 발음기 → {"singers": [{id, name, type, author, phonemizer}], "phonemizers": [{id, name, tag}], "folder"}."""
    SINGERS.mkdir(parents=True, exist_ok=True)
    st = _stamp()
    if _cache.get("stamp") != st or "data" not in _cache:
        out, _ = _run(["list", SINGERS], timeout=180)
        line = [l for l in out.splitlines() if l.startswith("{")]
        data = json.loads(line[-1]) if line else {"singers": [], "phonemizers": []}
        _cache.update(stamp=st, data=data)
    return {**_cache["data"], "folder": str(SINGERS)}


def render(midi, singer, phonemizer, out_wav, ustx=None, timeout=1800):
    """MIDI(가사 포함) → 고른 음원이 부른 목소리 WAV. ustx 를 주면 OpenUtau 에서 열어 다듬을 수 있는 프로젝트도 남긴다."""
    out_wav = Path(out_wav)
    job = out_wav.with_suffix(".job.json")
    job.write_text(json.dumps({"singers": str(SINGERS), "input": str(midi), "singer": singer, "phonemizer": phonemizer or "",
                               "out": str(out_wav), "ustx": str(ustx or "")}, ensure_ascii=False), encoding="utf-8")
    try:
        out, err = _run(["render", job], timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Missing(f"OpenUtau 가 {timeout // 60}분 안에 끝내지 못했어요") from None
    finally:
        job.unlink(missing_ok=True)
    line = [l for l in out.splitlines() if l.startswith("{")]
    return json.loads(line[-1]) if line else {"out": str(out_wav)}


def install(name, data):
    """음원 .zip 을 음원 폴더에 푼다 (OpenUtau 의 「음원 설치」처럼). → 새로 생긴 폴더 이름들."""
    import io
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise Missing("zip 파일이 아니에요. 음원 zip 을 골라 주세요.") from None
    SINGERS.mkdir(parents=True, exist_ok=True)
    names = []
    for info in z.infolist():
        n = info.filename
        if not info.flag_bits & 0x800:  # UTF-8 표시가 없으면 cp437 로 읽힌 것 → 한국어 · 일본어 윈도우 인코딩으로 다시
            raw = n.encode("cp437", "replace")
            for enc in ("utf-8", "cp949", "shift_jis"):
                try:
                    n = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
        names.append((info, n.replace("\\", "/")))
    files = [n for _, n in names if not n.endswith("/")]
    if not any(re.search(r"(^|/)(character\.txt|character\.yaml|oto\.ini|dsconfig\.yaml)$", n, re.I) for n in files):
        raise Missing("음원 zip 이 아닌 것 같아요 (character.txt · oto.ini · dsconfig.yaml 이 없어요)")
    # zip 안에 음원 폴더가 하나로 묶여 있지 않으면 zip 이름으로 폴더를 만든다
    tops = {n.split("/")[0] for n in files}
    base = SINGERS if len(tops) == 1 and all("/" in n for n in files) else SINGERS / re.sub(r'[\\/:*?"<>|]', "", Path(name).stem or "voice")
    root = SINGERS.resolve()
    made = set()
    for info, n in names:
        dst = (base / n).resolve()
        if root not in dst.parents:  # zip 밖으로 나가는 경로는 막는다
            continue
        made.add(dst.relative_to(root).parts[0])
        if n.endswith("/"):
            dst.mkdir(parents=True, exist_ok=True)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        with z.open(info) as src, open(dst, "wb") as f:
            shutil.copyfileobj(src, f)
    _cache.clear()
    return sorted(made)


def fit(wav, n, sr, like=None):
    """렌더한 목소리를 원곡 길이 n · 스테레오 · sr 로 맞추고, like(원래 목소리)와 소리 크기를 맞춘다.
    렌더는 0초에서 시작하므로 원곡 시각 그대로다. 길면 뒤를 자르고 짧으면 뒤를 비운다."""
    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(wav), "-f", "f32le", "-ac", "2", "-ar", str(sr), "-"],
                       capture_output=True, creationflags=NO_WINDOW)
    if r.returncode or not r.stdout:
        raise Missing("OpenUtau 가 만든 목소리 파일을 읽지 못했어요")
    y = np.frombuffer(r.stdout, np.float32).reshape(-1, 2)
    out = np.zeros((n, 2), np.float32)
    out[: min(n, len(y))] = y[:n]
    if like is not None:
        def rms(x):  # 부르는 곳만 (조용한 곳은 빼고)
            m = np.abs(x).mean(1)
            on = m > max(1e-4, np.percentile(m, 99) * 0.05)
            return float(np.sqrt((x[on] ** 2).mean())) if on.any() else 0.0
        a, b = rms(out), rms(like)
        if a > 1e-6 and b > 1e-6:
            out *= min(8.0, b / a)
    return out
