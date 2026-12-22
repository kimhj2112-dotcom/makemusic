"""바꾼 줄을 원곡 가수 목소리로 (Seed-VC, 노래 음성 변환 · 학습 없이).

합성 목소리(TTS → Praat 로 음높이 · 박자를 맞춘 가이드)는 가사 · 음높이 · 박자는 맞지만 기계 소리라 반주 위에서
뭉개지고 거칠게 들린다. Seed-VC 가 가이드의 발음 · 음높이를 그대로 두고 목소리 결만 원곡 가수(demucs 로 뗀 목소리)로
바꿔 사람이 부른 소리처럼 만든다.

- Seed-VC 는 따로 설치한다 (자체 파이썬 환경): C:\\Users\\<이름>\\tools\\seed-vc (.venv, svc_batch.py). SEEDVC_DIR 로 바꿀 수 있다.
- CPU 로는 느리다 (이 노트북에서 4초 줄 하나에 3~9분). 시험에서 목소리 결은 원곡 가수에 가까워지지만
  첫소리가 흐려져 가사는 Praat 가이드보다 덜 또렷했다(받아쓰기 0% → 22% 틀림). 그래서 기본은 끄고,
  MAKEMUSIC_SEEDVC=1 일 때 편집본 만들기에서만 쓴다. 그래서 임시저장하면 뒤에서 바꾸고, 다 되면 미리듣기 · 편집본이 그것을 쓴다.
  아직이면 가이드(합성 목소리)를 쓴다. 결과는 data/analysis/<열쇠>/svc/ 에 둔다 (가이드가 같으면 다시 쓴다).
"""
import hashlib
import json
import os
import subprocess
import threading
from pathlib import Path

import numpy as np

SR = 44100
HOME = Path(os.environ.get("SEEDVC_DIR") or Path.home() / "tools" / "seed-vc")
PY = HOME / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
STEPS = int(os.environ.get("SEEDVC_STEPS") or 20)
lock = threading.Lock()  # 한 번에 하나만 (CPU 를 다 쓴다)
_busy = set()


def available():
    return (HOME / "svc_batch.py").is_file() and PY.is_file()


def _wav(path, y):
    import soundfile as sf
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), y.astype(np.float32), SR)


def _read(path):
    import soundfile as sf
    y, sr = sf.read(str(path), dtype="float32")
    if y.ndim == 2:
        y = y.mean(1)
    if sr != SR:
        y = np.interp(np.arange(int(len(y) * SR / sr)) * sr / SR, np.arange(len(y)), y).astype(np.float32)
    return y


PAD = 0.2  # 가이드 앞뒤 조용한 부분 (변환이 첫소리를 먹지 않게)


def tag(y):
    """가이드 소리 → 결과 파일 이름 (같은 가이드는 다시 바꾸지 않는다)."""
    return hashlib.sha1(np.round(y[:: 7], 3).tobytes() + str(STEPS).encode()).hexdigest()[:16]


def ref_path(s):
    """참조 목소리: 원곡에서 목소리가 큰 줄들을 이어 붙인 20초 남짓 (반주 없는 demucs 목소리면 더 좋다)."""
    p = s.dir / "svc" / ("ref-clean.wav" if getattr(s, "clean", False) else "ref.wav")
    if p.is_file():
        return p
    V = s.vocal.mean(1) if s.vocal.ndim == 2 else s.vocal
    spans = sorted(s.times, key=lambda ab: -s.level(*ab))  # 목소리가 또렷한 줄부터
    parts, total = [], 0.0
    for a, b in spans:
        if total > 12:  # 참조가 길수록 느리다 (12초면 충분)
            break
        parts.append(V[int(a * SR): int(b * SR)])
        total += b - a
    ref = np.concatenate(parts) if parts else V[: SR * 20]
    _wav(p, ref / (np.abs(ref).max() + 1e-9) * 0.9)
    return p


def done(s, y):
    """이미 바꿔 둔 결과 (없으면 None). 가이드와 같은 길이 · 크기로 맞춰 돌려준다."""
    p = s.dir / "svc" / f"{tag(y)}.wav"
    if not p.is_file():
        return None
    z = _read(p)
    pad = int(PAD * SR)
    z = z[pad: pad + len(y)]
    if len(z) < len(y):
        z = np.pad(z, (0, len(y) - len(z)))
    # 소리 크기는 가이드에 맞추고, 가이드가 조용한 곳(쉼표)은 조용히
    env = np.convolve(np.abs(y), np.ones(882) / 882, "same")
    gate = np.clip(env / (env.max() * 0.02 + 1e-9), 0, 1)
    z = z * gate
    rz, ry = np.sqrt((z ** 2).mean()), np.sqrt((y ** 2).mean())
    return (z * (ry / (rz + 1e-9))).astype(np.float32)


def convert(s, guides, wait=False):
    """가이드들([모노 44.1k])을 원곡 가수 목소리로. wait=False 면 뒤에서 하고 바로 돌아온다."""
    if not available():
        return False
    todo = [y for y in guides if not (s.dir / "svc" / f"{tag(y)}.wav").is_file()]
    if not todo:
        return True
    key = s.dir.name + ":" + ",".join(sorted(tag(y) for y in todo))
    if key in _busy and not wait:
        return False

    def run():
        with lock:
            try:
                ref = ref_path(s)
                jobs = []
                for y in todo:
                    t = tag(y)
                    src = s.dir / "svc" / f"{t}-guide.wav"
                    if (s.dir / "svc" / f"{t}.wav").is_file():
                        continue
                    pad = np.zeros(int(PAD * SR), np.float32)
                    g = np.concatenate([pad, y, pad])
                    _wav(src, g / (np.abs(g).max() + 1e-9) * 0.9)
                    jobs.append({"source": str(src), "target": str(ref), "output": str(s.dir / "svc" / f"{t}.wav")})
                if not jobs:
                    return
                spec = s.dir / "svc" / "jobs.json"
                spec.write_text(json.dumps({"steps": STEPS, "cfg": 0.7, "jobs": jobs}, ensure_ascii=False), encoding="utf-8")
                env = {**os.environ, "PYTHONIOENCODING": "utf-8", "HF_HUB_DISABLE_SYMLINKS_WARNING": "1"}
                r = subprocess.run([str(PY), "svc_batch.py", str(spec)], cwd=str(HOME),
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=3600)
                if r.returncode:
                    print("[svc] 실패:", r.stderr[-600:], flush=True)
                else:
                    print("[svc]", r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "끝", flush=True)
            except Exception as e:
                print("[svc] 실패:", e, flush=True)
            finally:
                _busy.discard(key)

    _busy.add(key)
    if wait:
        run()
        return all((s.dir / "svc" / f"{tag(y)}.wav").is_file() for y in guides)
    threading.Thread(target=run, daemon=True, name="svc").start()
    return False


def busy():
    return bool(_busy)
