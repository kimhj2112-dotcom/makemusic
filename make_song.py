"""다른 프로젝트(makeshort · higsmake · makelong)가 makemusic 과 같은 키로 제미나이 음악을 만들 때 쓴다.

  python C:/Users/T470/makemusic/make_song.py <저장할 mp3> "<음악 설명>"

키는 studio.engines.api_key() 한 곳에서 읽는다 (GEMINI_MUSIC_KEY → 없으면 GEMINI_API_KEY).
곡당 요금이 든다. 저장할 파일이 이미 있으면 새로 만들지 않고, 실패해도 자동으로 다시 부르지 않는다.
종료 코드 0 = 파일 있음, 2 = 만들지 못함 (이유를 출력).
"""
import sys
from pathlib import Path

from studio import engines


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3 or not sys.argv[2].strip():
        sys.exit(__doc__)
    out = Path(sys.argv[1]).resolve()
    if out.is_file():
        return print(f"이미 있어서 새로 만들지 않음: {out}")
    part = out.with_name(out.name + ".part")
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        part.touch()  # 저장할 수 없는 곳이면 요금이 들기 전에 멈춘다
        part.write_bytes(engines.lyria(sys.argv[2]))
        part.replace(out)
    except (engines.Stop, OSError) as e:
        if part.is_file() and not part.stat().st_size:
            part.unlink()
        print(f"음악을 만들지 못함: {e}", file=sys.stderr)
        sys.exit(2)
    print(f"저장: {out}")


if __name__ == "__main__":
    main()
