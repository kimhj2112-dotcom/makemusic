#!/usr/bin/env bash
# 리눅스: 구글 API 키를 음악용 키(GEMINI_MUSIC_KEY)로 ~/.config/makemusic/keys.env 에 저장한다 (save-key.bat 과 같은 일).
cd "$(dirname "$0")"
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
exec "$PY" -m studio.setkey
