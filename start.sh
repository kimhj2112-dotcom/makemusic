#!/usr/bin/env bash
# 리눅스: 구글 드라이브 music 폴더를 rclone 으로 붙이고(아직 안 붙었으면) 스튜디오를 켠다 (start.bat 과 같은 일).
#   MAKEMUSIC_DIR    노래 저장 폴더 (기본 ~/GoogleDrive/music)
#   MAKEMUSIC_REMOTE rclone 의 드라이브 music 폴더 (기본 gdrive:music, 비우면 붙이지 않음)
cd "$(dirname "$0")"
export MAKEMUSIC_DIR="${MAKEMUSIC_DIR:-$HOME/GoogleDrive/music}"
REMOTE="${MAKEMUSIC_REMOTE-gdrive:music}"
PORT="${MAKEMUSIC_PORT:-8774}"
# 노래가 이미 보이면(드라이브 전체를 ~/GoogleDrive 에 붙여 둔 경우 등) 그대로 쓴다. 비어 있거나 없을 때만 붙인다.
if [ -n "$REMOTE" ] && [ -z "$(timeout 20 ls -A "$MAKEMUSIC_DIR" 2>/dev/null | head -1)" ]; then
  if command -v rclone >/dev/null; then
    mkdir -p "$MAKEMUSIC_DIR"
    echo "구글 드라이브 $REMOTE → $MAKEMUSIC_DIR 붙이는 중"
    rclone mount "$REMOTE" "$MAKEMUSIC_DIR" --daemon --vfs-cache-mode writes --dir-cache-time 30s \
      || echo "드라이브를 붙이지 못했어요 (rclone config 의 gdrive 를 확인하세요)"
  else
    echo "rclone 이 없어 드라이브를 붙이지 못했어요"
  fi
fi
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
( sleep 2; command -v xdg-open >/dev/null && xdg-open "http://localhost:$PORT" >/dev/null 2>&1 ) &
exec "$PY" server.py
