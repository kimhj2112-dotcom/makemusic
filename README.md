# makemusic 뮤직 스튜디오

장르 · 목소리 · 분위기를 고르고 가사(또는 한 줄 설명)를 넣으면 노래를 만들어 구글 드라이브 `music` 폴더에 저장한다.

## 실행
`start.bat` 더블클릭 → http://localhost:8774

필요한 것: Python 3.12 (`pip install numpy imageio-ffmpeg`), 구글 드라이브 앱, 사용자 환경변수 `GEMINI_API_KEY` (결제가 연결된 프로젝트, 음악용 키를 따로 쓰려면 `GEMINI_MUSIC_KEY`), ego 브라우저에 Suno 로그인(선택), 가사 쓰기용 Claude Code.

### 리눅스
`./start.sh` → http://localhost:8774. 구글 드라이브 `music` 폴더를 rclone(`gdrive:music`)으로 `~/GoogleDrive/music` 에 붙이고(이미 붙어 있으면 그대로) 서버를 켠다. 폴더 · rclone 이름은 `MAKEMUSIC_DIR` · `MAKEMUSIC_REMOTE` 로 바꾼다. 처음 목록을 읽을 때 곡 길이를 재느라 1분쯤 걸린다.
API 키는 `./save-key.sh` 로 넣는다 (붙여 넣은 키는 화면에 안 보이고 `~/.config/makemusic/keys.env` 에 나만 읽게 저장, 환경변수가 있으면 그쪽이 먼저).
리눅스에서 안 되는 것: Heami 음성(Windows 전용 — 키가 없으면 바꾼 가사를 부를 목소리가 없음), Audacity 창 조작, OpenUtau 렌더러(Windows 빌드만), Suno · Flow Music(ego 브라우저 없음).

## 음악용 API 키
[AI Studio](https://aistudio.google.com/apikey)에서 새 프로젝트의 키를 복사하고 `save-key.bat` 을 실행하면 사용자 환경변수 `GEMINI_MUSIC_KEY` 에 저장된다. 이 키가 있으면 `GEMINI_API_KEY` 대신 쓴다.

## 다른 프로젝트와 같은 키 쓰기
makeshort · higsmake · makelong 은 `make_song.py` 를 불러 여기와 같은 키로 음악을 만든다. 키를 바꾸면 모두 함께 바뀐다.

## 제미나이 사용료 (왼쪽 메뉴 「사용료」, 2026-12-25)
이 PC에서 부른 제미나이를 `data/gemini_usage.jsonl` 에 한 줄씩 적고(`studio/usage.py`) 이번 달 · 오늘 · 전체 · 항목별 · 달마다 · 최근 기록을 보여 준다.
- Lyria 노래 · AI 편집은 구글이 곡을 돌려준 때만 요금으로 센다 (3.5 곡당 0.08달러, 4 요청당 0.10달러 — 코드의 요금표로 어림). 답을 못 받은 요청은 「요금이 나갔을 수 있음」으로 따로. 무료 키 호출은 횟수만.
- 처음 열 때 기록이 없으면 `data/jobs.json` 의 끝난 곡으로 지난 사용을 채운다. `make_song.py` 로 다른 프로젝트가 만든 곡도 이 기록에 들어간다.
- 남은 돈: 구글은 API 키로 잔액을 알려 주지 않는다 → AI Studio 결제 화면에서 본 잔액과 날짜를 적어 두면(`data/gemini_budget.json`) 그 뒤 쓴 돈을 빼서 어림한다. 한 달 예산 · 환율도 적을 수 있다.
- `data/` 는 PC마다 따로라 다른 PC에서 쓴 돈은 그 PC 화면에서 본다. 승인 기다리는 결제 건(gemini_gate)은 보여 주기만 하고, 승인은 대시보드에서.

## 만드는 곳
| | 결과 | 제한 |
|---|---|---|
| Lyria 4 | 노래 mp3 (구글 공식 API, `lyria-4`, 최대 5분, 곡 계획 포함) | 요청당 0.10달러 (편집 한 번도) |
| Gemini | 노래 mp3 (구글 공식 API, Lyria 3.5) | 곡당 0.08달러 |
| Flow Music | 구글 Flow Music 사이트(Lyria 4)를 ego 브라우저로 조작, 한 번에 2곡까지 mp3 | 내 계정(무료), ego 에서 로그인 필요 |
| Suno | 한 번에 두 곡 | 크레딧. 요금제에 다운로드가 없으면 곡 링크와 가사를 `.md` 로 저장 |
| 이 컴퓨터 | 목소리 없는 연주곡 mp3 | 없음 |

저장 단계에서 막힌 노래는 「저장 다시 하기」를 누르면 새로 만들지 않고 이어서 받는다.

## Suno Discover 분석 (2026-12-05)
`https://suno.com/discover` 의 구조는 REA 로, 색 · 크기 · 실제 동작은 로그인한 ego 브라우저로 확인했다.
REA 는 로그인하지 않은 임시 크롬에서 공개 화면만 읽었다 (DOM 1,615개 · 접근성 노드 1,026개, 화면 바깥의 API 는 보지 않음).
배치와 조작 방식만 따르고 로고 · 글꼴 · 이미지는 직접 만들었다.

| Suno Discover | makemusic 홈 |
|---|---|
| 큰 제목 + 노래 설명 입력창 + Create (비어 있으면 꺼짐) | 같음 |
| 주사위: 아이디어를 입력창에 채움 | 같음 (장르 · 분위기도 함께 고름) |
| + (녹음 · 업로드) | 장르 · 목소리 · 분위기 · 만드는 곳 고르기 |
| 새 기능 소개 카드 2개 | 가사 직접 쓰기 · 연주곡 만들기 |
| For You · Staff Picks · Best of v6 (3곡 + See more) | 최근 노래 · 이런 노래 어때요 · 음악 사이트 |
| New Albums 옆으로 넘기기 | 장르로 만들기 (16가지) |
| 아래 재생 바 · 휴대폰 아래 메뉴 | 같음 |

「만들기」 화면은 Suno Create 의 Advanced (가사 · 스타일 · 다른 설정)를 따랐다.

## 노래 편집 (내 노래 → 「편집」)
원곡은 그대로 두고 `제목 v2` 처럼 새 버전을 만든다.

1. **문단별 편집**: 가사를 `[Verse 1]` `[Chorus]` 같은 문단 카드로 나눈다. 되풀이하는 같은 후렴은 한 카드로 묶여 한 번 고치면 모두 바뀐다.
   - 줄마다 원래 음절 수와 다르면 `+2` 처럼 표시. 「멜로디에 맞추기」는 그 문단만 Claude 가 음절 수를 원래 줄과 똑같이 맞춘다.
   - 「이 문단 멜로디 5개」: 그 문단 가사에 음절마다 음을 붙인 후보 5개를 이 컴퓨터에서 만들어 들려준다 (요금 없음, 숫자 1~5 키). 「원곡 멜로디 그대로」도 고를 수 있다. 마음에 안 들면 「마음에 안 들어요 · 다른 5개 추천」: 멜로디 모양 10가지 × 리듬 4가지(40짝) 가운데 그 문단에 아직 들려주지 않은 짝으로 5개를 새로 만든다 (8번 누르면 40짝을 다 들려주고 처음부터). 앞의 추천은 「‹ 이전」 「다음 ›」으로 다시 보고, 고른 멜로디는 새로 추천받아도 그대로 남는다.
   - 「이 문단 임시저장」: `data/drafts` 에 저장하고 그 문단 미리듣기를 만든다. 미리듣기는 원곡 mp3 를 그대로 틀고 고친 줄만 바꿔 부른다(`studio/original.py`): 원곡에서 목소리를 떼고(처음엔 numpy 가운데 소리 분리, 뒤에서 demucs htdemucs 로 다시 떼어 `data/analysis/<열쇠>/vocal-demucs.npy` 에 둠 — CPU 로 3분 곡에 8분쯤), YIN 으로 음높이를, Gemini 로 줄마다 시각을 찾아, 고친 줄의 자리에서 원래 목소리를 빼고 원래 음 높이 · 박자로 새 가사를 얹는다. 템포 · 반주 · 고치지 않은 줄은 원곡과 똑같다. 원곡 소리가 없으면(링크만 있는 곡) 예전처럼 장르 synth 로 연주한다. 몇 번이든 다시 고쳐 임시저장할 수 있고, 「지금까지 고친 대로 새 버전 저장」은 들은 그대로를 '가사 바꿔 부름' 새 버전으로 남긴다(무료). 필요: `pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu demucs` (없으면 numpy 분리만 씀). 「이 문단 듣기」로 그 문단만 듣고, 「임시저장본 전체 듣기」로 모든 문단을 이어 듣는다. 미리듣기에서는 고친 가사를 고른 멜로디로 줄을 통째로 읽힌 음성(Gemini TTS 「Kore」, 키가 없거나 실패하면 Windows 「Microsoft Heami」, `MAKEMUSIC_TTS=heami` 면 Heami 만)을 소리가 움푹 줄어드는 곳에서 음절로 나눠 TD-PSOLA 로 음높이 · 길이를 음표에 맞춰 부른다(`studio/sing.py`, 줄 소리는 `data/voice/*/lines` 에 캐시). 음절을 하나씩 따로 읽히거나 잘라 붙이면 가사가 뭉개진다. 줄 소리를 음절로 나누는 위치는 torchaudio MMS 강제 정렬(`sing.align_syllables`, 한글을 소리대로 로마자로 바꿔 글자마다 시작을 찾음, 모델 1.2GB 첫 사용 때 받음)로 찾는다 — 예전처럼 소리 세기만 보고 짐작하면 음절이 엉뚱한 음표로 밀려 "가로등 밑" 같은 앞부분이 뭉개졌다. 단어 사이 쉼은 앞 음절 꼬리로 보낸다. 음높이 · 박자는 WORLD 보코더(`pip install pyworld`, `sing.sing_line_world`)로 바꾼다 — 음색은 프레임 사이를 섞어 늘이고 음높이는 음표대로 새로 그려, PSOLA 처럼 같은 떨림 조각을 되풀이하며 긴 음에서 '드르르' 깨지는 소리가 나지 않는다. 음절 첫머리(120ms)와 받침(60ms)은 원래 빠르기로 두고 모음 가운데만 늘이며, 무성 자음은 원래 소리를 그대로 붙인다. TTS 앞뒤의 말이 아닌 잡음은 `sing.clean_line` 이 자른다. Gemini 크레딧이 없으면(402) Heami 로 부르고 화면에 알린다. 바꾼 가사가 원래보다 음절이 적으면 이웃 음을 합치되, 합친 음절은 원곡 음들을 그대로 이어 부른다(`original.Note.path`, 멜리스마). 그래서 줄 소리를 끊지 않고 한 번에(연속 PSOLA, `sing.sing_line`) 음절 시작을 음표 시작에 맞추고 자음은 그대로 둔 채 모음만 늘이며 음높이를 옮긴다. 원곡 위에 얹을 때는 목소리를 다듬고(150Hz 아래 줄임 · 3kHz 올림 · 고르게 누름, `original.polish`) 바꾼 줄이 나오는 동안만 반주를 4dB 줄인다(`DUCK_DB`). Gemini 받아쓰기 시험에서 반주와 함께 들을 때 틀린 글자 비율이 0.58 → 0.01 로 줄었다. 새 목소리는 원래 목소리 크기에 맞추고, 반주와 더해 0.97 을 넘을 곳은 새 목소리만 부드럽게 줄인다(`original.limit`, 넘으면 소리가 깨진다). 「편집본 만들기」도 원곡 소리가 있고 스타일 · 만드는 곳을 그대로 두면 이 방식으로 원곡 위에 바꾼 줄만 넣어 임시 보관함에 만든다(`make_original_edit`, 몇 초). 스타일이나 만드는 곳을 바꿨을 때만 Gemini · Suno 가 새 노래를 만든다(원곡과 다른 노래). 음높이 · 박자 바꾸기는 Praat(`pip install praat-parselmouth`, `sing.sing_line_praat`)로 한다 — 성대 떨림 지점을 정확히 잡아 직접 만든 PSOLA 보다 덜 거칠다(HNR 1~3dB 높음). 없으면 `sing.sing_line` 을 쓴다. 선택: Seed-VC(`~/tools/seed-vc`, 자체 .venv, `svc_batch.py`, `studio/svc.py`)로 바꾼 줄을 원곡 가수 목소리처럼 바꿀 수 있다. 이 노트북 CPU 로 4초 줄 하나에 3~9분이고 받아쓰기로는 가사가 조금 덜 또렷해서 기본은 끄고, `MAKEMUSIC_SEEDVC=1` 이면 편집본 만들기에서만 쓴다. 무료 · 오프라인이지만 기계 목소리이고 남성 파트도 여성 음색이다. 멜로디 후보 미리듣기는 반주만 나온다. 목소리 기능 전에 만든 문단 미리듣기(`g<n>.v` 표시 파일이 없는 것)는 들을 때 자동으로 다시 만든다. 진짜 노래 목소리는 편집본을 만들 때 입혀진다. 화면을 닫아도 남아서 「편집 이어서」로 계속한다.
2. **스타일 바꾸기**: 장르 · 분위기 · 목소리 · 빠르기 · 더 원하는 스타일, 만드는 곳. 연주곡은 「멜로디 고르기」로 곡 전체 선율 5개 중에 고른다.
3. **편집본 만들기**: 고친 문단이 모두 임시저장되어야 켜진다. 결과는 **임시 보관함**(`data/edits`)에 생기고, 목록 맨 위에 「저장 전」으로 보인다.
4. 곡마다 **저장 · 삭제** 버튼: 「저장」은 임시 보관함 곡을 구글 드라이브 `music` 폴더로 옮긴다 (이미 있는 곡은 「저장됨」). 「삭제」는 임시 보관함 곡은 지우고, 드라이브 곡은 `data/trash` 로 옮겨 되살릴 수 있게 둔다.

저장할 때 만드는 방법:
- **Suno 곡 (곡 주소가 있을 때)**: 원곡을 오디오 조건으로 붙인다. 가사만 바꾸면 `Edit → Edit lyrics`(같은 멜로디에 새 가사), 스타일을 바꾸면 `Remix → Cover`. 멜로디를 새로 고르면 원곡을 붙이지 않고 멜로디 설명을 스타일에 더해 새로 만든다.
- **Gemini**: 원곡 소리를 보낼 수 없어서 음절 수 · 스타일 · 고른 멜로디 설명을 글로 보낸다. 비슷하게 따라 부르지만 똑같지는 않다.
- **이 컴퓨터**: 고른 멜로디(씨앗)로 연주곡을 다시 만든다.

Suno 곡 주소는 이번 버전부터 `data/songs.json` 의 `url` 에 남는다. 그 전에 Suno 에서 받은 mp3 는 주소가 없어 원곡을 붙일 수 없다 (링크 `.md` 는 된다).

### 편집 기능 참고 (2026-12-11)
- **Suno** (로그인한 ego 브라우저, 크레딧을 쓰는 버튼은 누르지 않음): 곡 메뉴 `Remix`(Cover · Reuse prompt · Mashup · Sample · Inspo · Voice) / `Edit`(Edit lyrics · Extend · Crop · Remove section · Reverse · Adjust speed · Replace section · Remaster 등). 「Edit lyrics」와 「Cover」는 무료 요금제에서도 되고, 원곡을 만들기 폼의 오디오 조건으로 붙인 뒤 가사 · 스타일을 미리 채운다. Edit lyrics 조건에서는 만들기 버튼 이름이 `Edit lyrics` 로 바뀐다. 결과는 늘 새 곡 2개.
- **REA**: 임시 크롬으로 `suno.com/discover` 에 접속은 됐지만, Windows 에서 임시 프로필을 지우지 못해(EPERM) 결과 묶음이 저장되지 않았다. 이 세션에서는 REA 가 스킬로 올라와 있지 않아 플러그인 폴더의 CLI 로 돌렸다.
- **Gemini CLI** 로 「사이트」의 10곳을 조사: 후보는 카드로 나열하고 바로 듣기(Veena 3개 · Suno 2개), 원곡을 덮어쓰지 않고 새 버전으로 분기(Soundtrap · Song Maker · LMMS `-01`), 음절 수 표시로 작사를 돕기. 이 세 가지를 따랐다.

## AI 편집 (내 노래 → 「편집」 → 「AI 편집」 탭, 2026-12-17)
Lyria 4 (2026-12-15 공개)는 곡을 다시 만들지 않고 고친다. 구간 다시 만들기(시작~끝 시각) · 가사 바꾸기(「문단별 편집」에서 고친 줄) · 악기 하나 바꾸기/빼기/더하기 · 뒤로 늘리기 · 앞에 도입 붙이기 · 커버 · 말로 편집.
- **Lyria 4 (API, `studio/lyria4.py`)**: Lyria 4 로 만든 곡은 `songs.json` 의 `lyria.id` 로 `previous_interaction_id` 를 이어 "고친 곳 말고는 그대로" 고친다 (55일 동안). 곡 계획(구간 · 시각 · 가사)은 탭에 보여 준다. Lyria 4 가 만들지 않은 곡은 API 가 목소리 든 소리를 받지 않아서, 원곡 − 목소리(demucs, 없으면 간단 분리) 반주를 참고 소리로 보내 새로 부르게 한다 → 원곡과 다른 녹음. 반주에 목소리가 남으면 `prohibited_content` 로 거절된다 (요금 없음).
- **Flow Music (ego 브라우저, `studio/flowmusic.py`)**: `flow.google.com`(구글 플로우)은 동영상 · 그림용이고 음악은 `flowmusic.app`(Flow Music, 옛 ProducerAI, Lyria 4)에 있다. 공개 API 가 없어 로그인한 ego 브라우저로 「Producer」 대화창을 조작한다: 글을 넣고 Enter → 새 `/song/<id>` 줄이 생기고 길이가 보이면 → More options → Download → MP3 (한 번에 2곡까지). Flow Music 곡은 「Remix」로 붙여 고치고, 다른 곡은 + → Audio 로 원곡을 올린다 (처음 올릴 때 권리 안내 「I agree」는 사람이 ego 창에서 누른다, 3분 기다림). 무료(내 계정). Producer 가 되물으면 그 말을 작업 줄에 보여 준다.
  - 이 컴퓨터에는 ego 가 둘 떠 있다 (작업표시줄의 ego 「내 ego」 프로필, writebase 가 띄운 ego 「Profile 1 / 현진」). `ego-browser` 는 실행마다 둘 중 하나에 붙는데 Flow Music 로그인은 「Profile 1」 쪽에만 있다 → 열기에 성공한 프로필을 `data/flowmusic.json` 에 기억하고, 다른 쪽에 붙으면 바로 끝내고 다시 실행한다. 로그인 쪽을 바꾸면 이 파일을 지우면 된다.
  - 시험 (12-17): 30초 피아노 곡 만들기 → Remix 로 "피아노를 첼로로" → 새 곡 mp3 받기까지 됨 (한 번에 10분쯤, 진행 글은 끝날 때 바뀜). 원곡 올리기는 「I agree」를 사람이 눌러야 해서 아직 시험 안 함.
- 결과는 모두 임시 보관함에 `제목 v2` 로. 원곡은 그대로.

## 파일로 나누기 (내 노래 → 「편집」 → 「문단별 편집」 맨 위)
아이콘 6개로 곡을 나눠 받는다: **가사(.txt) · 악보(.pdf) · 악보 편집용(.musicxml) · MIDI(.mid) · 목소리(.wav) · 연주(.wav)**. 임시저장한 문단은 고친 가사 · 새로 부른 소리로, 나머지는 원곡 그대로 나눈다 (임시저장이 없으면 원곡을 그대로 나눔).
- 목소리 · 연주: 편집 미리듣기가 쓰는 분리를 그대로 쓴다 — 처음엔 numpy 가운데 소리 분리, demucs(htdemucs)가 끝난 뒤에는 그 목소리. 연주 = 원곡 − 원래 목소리, 목소리 + 연주 = 바꿔 부른 곡. 16비트 WAV (3분 곡 하나에 30MB쯤).
- 악보 PDF · MusicXML (`studio/score.py`): 뽑은 음표를 박자에 맞춘다 — 장르 빠르기(catalog.bpm) ±20% 에서 음 시작이 8분음표 칸에 가장 잘 맞는 빠르기 · 박 위치를 고르고, 16분음표 칸으로 맞춰 4/4 마디로 나눈다(마디를 넘으면 붙임줄, 8분 이하의 틈은 앞 음을 늘여 메움, 같은 박 안 8 · 16분음표는 빔). 조표는 음높이 분포로 장조를 짐작(Krumhansl), 낮은 목소리는 한 옥타브 낮게 읽는 높은음자리표. 가사는 음표마다. PDF 는 화면에서 Verovio(`assets/verovio-toolkit-wasm.js`, npm verovio 6.4.1, LGPL, 처음 누를 때만 불러옴)로 A4 쪽마다 그려 200dpi 그림 PDF 로 묶는다. 박자 · 조는 소리에서 짐작한 것이라 MuseScore 에서 MusicXML 을 열어 다듬을 수 있다.
- 악보: 줄마다 원곡 음(YIN 음높이 · 음절 수에 맞춘 음표)에 음절 가사를 붙인 MIDI (`original.write_midi`, 가사 이벤트 포함). 한 음절이 여러 음을 이어 부르면 둘째 음부터 가사 `+`. 120bpm 으로 시각 그대로 적어서 마디선은 원곡 박자와 맞지 않을 수 있다. OpenUtau(가사 붙은 MIDI 가져오기) · MuseScore 에서 열린다.
- 쇼츠 「원곡 멜로디 그대로 가사만 바꾸는 법」의 4단계(Moises 목소리 분리 → Basic Pitch 악보 → 가사 바꾸기 → Audacity 합치기)를 이 사이트는 이미 각각 demucs · YIN 음높이 · 문단별 편집 · 편곡 탭으로 하고 있어서 새로 설치한 것은 없다.
- **Audacity로 보내기** (아이콘 아래 버튼): 목소리 · 연주 · 악보 멜로디 3트랙을 켜져 있는 Audacity 4 의 새 창으로 연다 (`split_to_audacity`, 편곡 탭과 같은 `audacity.open_tracks`). 목소리 + 연주 = 바꿔 부른 곡 그대로(16비트로 줄인 만큼만 다름). Audacity 는 악보 파일(PDF · MusicXML)을 소리로 읽지 못해서, 악보 음표를 플루트 소리로 바꾼 「악보 멜로디」 트랙(-14dB, 안내용)으로 넣는다. 열린 창은 편곡 탭의 재생 · 멈춤 · 가져오기로 그대로 다룬다.
- 결과는 `data/split/<열쇠>/<묶음>/` 에 두고, 같은 내용이면 다시 만들지 않는다 (곡마다 최근 3묶음).

### 고친 파일 다시 넣기 (아이콘 아래 둘째 줄, 아이콘 4개)
받은 파일을 밖에서 고쳐 다시 넣으면 편집을 이어 간다. 원곡은 그대로다.
- **가사(.txt)**: `[Verse 1]` 같은 머리표(없으면 빈 줄)로 나눠 곡 순서대로 문단 카드에 넣는다 (화면에서만, 서버 호출 없음). 되풀이하는 같은 문단은 처음 나온 것으로.
- **악보(.musicxml · .xml · MuseScore 압축 .mxl · .mid)**: `studio/reimport.py` 가 음표 · 가사를 읽고, `server.import_score` 가 받을 때의 악보(같은 임시저장본)와 비교해 **바뀐 줄만** 문단 카드에 넣는다. 가사가 바뀐 줄은 띄어쓰기를 원래 자리에 맞추고, 음높이 · 박자가 바뀐 줄은 그 문단의 멜로디가 「고친 악보 파일」이 된다 (`melody.lines` = 줄마다 줄 길이에 대한 비율 음표, 안 고친 줄은 null → `original.render` 가 그 음표로 부른다). 들어 보고 「이 문단 임시저장」. MusicXML 은 칸 → 초를 악보를 낼 때의 빠르기 · 첫 박(`meta.json` 의 `sheet.tempo` · `sheet.start`)으로 바꾸고, 기준도 같은 칸에 맞춰 비교해서 고치지 않은 음은 바뀐 것으로 잡지 않는다 (여러 번 냈으면 바뀐 곳이 가장 적은 기록). 곡에 처음 나오는 자리의 문단만 본다.
- **목소리 · 연주(.wav · .mp3 · .flac 등)**: 고친 쪽 + 나눌 때의 다른 쪽을 합쳐 임시 보관함에 새 버전(`제목 v2`). 길이가 다르면 뒤를 자르거나 비운다 — 앞을 자르면 박자가 어긋난다. 그 곡을 「편집」해 이어서 고친다.
- 시험 (12-15, 「Style Korean winter」): 받은 그대로 다시 넣으면 MIDI · MusicXML · .mxl 모두 바뀐 줄 0, 한 음절 가사 · 음높이를 고치면 그 한 줄만 잡히고 나눌 때 새 음 · 새 가사로 부른다. 목소리 그대로 넣으면 원곡과 같은 새 버전.

### OpenUtau 목소리 (「파일로 나누기」 맨 아래)
바꾼 가사가 붙은 MIDI 를 [OpenUtau](https://github.com/openutau/OpenUtau) 음원(보이스뱅크)이 부르게 해서, 기존 연주와 함께 Audacity 로 보낸다.
1. 「목소리」에서 음원을 고른다 (「발음」은 보통 「음원에 맞게 자동」 — UTAU 음원은 KO CVVC, DiffSinger 는 DIFFS KO).
2. 「목소리 만들기 → Audacity로」: 임시저장한 대로 나눈 `score.mid`(음표마다 음절 가사, 원곡 시각 그대로) → OpenUtau 렌더 → 원래 목소리 크기에 맞춤 → 켜진 Audacity 4 새 창에 **「OpenUtau 목소리」 · 「연주」** 두 트랙. 같이 재생하면 합친 곡. 3분 곡이 UTAU 음원으로 1분쯤.
3. 아래 아이콘으로 새 목소리 · 합친 곡(.wav, 겹쳐 0.97 을 넘을 곳은 목소리만 줄임) · 연주 · OpenUtau 프로젝트(.ustx — OpenUtau 에서 열어 음 · 표현을 다듬기)를 받는다. Audacity 에서 내보내 「편곡 · Audacity」 탭의 「가져오기」를 누르면 새 버전.
- **음원 설치**: 「음원 설치 (.zip)」로 음원 zip 을 넣거나 음원 폴더(`MAKEMUSIC_OU_SINGERS`, 기본 `%USERPROFILE%\tools\openutau\Singers`)에 음원마다 폴더로 푼다. 시험한 무료 한국어 음원: [Ggamagwi Korean CVVC](https://pretztea.itch.io/ggamagwi) (Pretztea, 곡에 음원 · 작가 이름을 밝혀야 하고 재배포 금지).
- **렌더러** (`ou-render/`): OpenUtau.Core 를 그대로 쓰는 화면 없는 .NET 10 프로그램 `OuRender.exe list <음원폴더>` · `render <job.json>`. `ou-render\build.bat` 이 OpenUtau 소스(`%USERPROFILE%\tools\OpenUtau-src`) · .NET 10 SDK(`%USERPROFILE%\tools\dotnet10`)를 받아 `%USERPROFILE%\tools\ou-render` 에 빌드한다 (경로는 `MAKEMUSIC_OU_RENDER`). 시험(12-15, 「Style Korean winter」): 렌더한 소리의 99% 가 음표 구간 안, 음높이 대부분 MIDI 와 같음.
- **끊김 잡기** (12-15, 「목소리가 깨진다」): ① 음원에 없는 소리는 렌더에서 빠진다 — 발음기는 줄 끝 숨을 `a R` 로 찾는데 Ggamagwi 는 `a -` 라 32곳이 빠져 줄 끝이 뚝 끊겼다 → 렌더러가 음원에 있는 비슷한 소리(`a -` · `a-`, 의→으이/이, 봐→바)로 바꿔 끼운다(.ustx 에도 남음). ② 악보 음표는 원래 목소리의 음높이에서 뽑아 음높이를 놓친 곳이 쉼으로 들어가는데, UTAU 방식은 음표가 끝나면 소리를 그 자리에서 잘라 빈틈마다 「툭」 — 50ms 안쪽 빈틈 14곳 등은 원래 목소리가 소리를 내던 만큼 앞 음표를 늘인다(`openutau.legato`, score.mid 는 그대로). ③ 발음기가 끝소리에 음표 길이의 1/8 만 줘서(0.1초 음표면 12ms) 숨소리가 잘린다 — 뚝 끊기는 곳 앞 40ms 를 부드럽게 줄인다(`openutau.declick`). 3분 곡에서 뚝 끊기는 곳 42 → 1. 긴 모음을 늘인 곳의 높은 배음이 거칠어지는 건 WORLDLINE-R 리샘플러 한계로 남아 있다.
- 바꾼 줄의 음표는 임시저장 미리듣기와 같은 것(원곡 음 + 줄여 합친 음)이라, 그 줄을 먼저 「이 문단 임시저장」해야 바꾼 가사로 부른다.

## 편곡 · Audacity 4 (내 노래 → 「편집」 → 「편곡 · Audacity」)
고친 가사 · 고른 멜로디 · 장르 편성으로 곡을 다시 연주해 **악기별 트랙(노래 · 멜로디 · 반주 · 베이스 · 드럼 WAV)** 으로 나누고, 켜져 있는 Audacity 4 에 새 창으로 연다. 문단별 편집 · 멜로디 추천 · 임시저장은 그대로 쓰고, 이 탭은 지금 고치는 내용(임시저장 전 가사 포함)을 그대로 편곡한다.

- **말로 시키기**: 「드럼 빼고 베이스 크게, 10% 빠르게 해서 후렴만 열어 줘」 「반주를 피아노로」 「후렴 한 번 더 넣고 페이드 아웃」 「재생」 「멈춰」 「처음부터 재생」. 재생 · 멈춤 같은 말은 바로 하고, 나머지는 Claude Code 가 편곡 명령(JSON)으로 바꾼다. Claude 가 없으면 간단한 규칙으로 알아듣는다.
- **손으로**: 트랙마다 소리 크기(dB) · 빼기, 빠르기 70~140%, 키 ±6 반음, 잔향, 반주 · 멜로디 악기, 드럼 · 베이스 틀, 페이드 인 · 아웃, 원곡을 비교용 트랙으로 함께 열기. 「다시 열기」로 Audacity 에 반영, 「브라우저에서 듣기」는 Audacity 없이 믹스만.
- **가져오기**: Audacity 에서 효과 · 자르기를 마치고 「파일 → 내보내기 → 오디오 내보내기」로 `data/audacity/<곡>/내보내기` 에 저장 → 「가져오기」를 누르면 mp3 로 임시 보관함에 새 버전이 생긴다 (원곡은 그대로, 「저장」으로 드라이브에).
- 트랙은 이 컴퓨터가 다시 연주한 소리다. Suno · Gemini 원곡을 악기별로 쪼갠 것이 아니다.
- 3분 곡은 트랙을 만드는 데 30초쯤, Audacity 가 불러오는 데 10~30초 걸린다. 다시 열 때마다 창이 하나 생기니 다 쓴 창은 「저장 안 함」으로 닫는다.

### Audacity 4 분석 (2026-12-12, REA + 직접 확인)
- REA `audit-release-exposure` · 문자열 조사로 `Audacity4.exe` 4.0.2 를 살폈다 (Ghidra · IDA 같은 디컴파일 엔진이 없어 `inspect` 는 못 돌렸다).
- Audacity 3 의 스크립트 파이프(`mod-script-pipe`, `\\.\pipe\ToSrvPipe`)는 **없다**. 명령줄 옵션은 `--import-media-file` · `--session-type` 등, 창 사이 통신은 MuseScore 틀의 `QLocalServer "Audacity4"`(ipc_whois · ipc_ping, 내부용).
- 실제로 해 보니: 실행 파일에 오디오 파일 여러 개를 넘기면 켜진 Audacity 에 **새 창이 열리고 파일마다 트랙**이 생긴다 (트랙 이름 = 파일 이름). 그 창에 Space(재생/멈춤) · Home(처음으로) · End 를 보내면 동작한다.
- 효과 · 저장 · 내보내기는 대화상자가 떠서 자동으로 누르지 않는다. `tasklist` 는 이 컴퓨터에서 30초 걸려 Win32 로 창을 찾는다. Audacity 경로가 다르면 환경변수 `AUDACITY_EXE`.

## 가사 쓰기
- **Claude로 쓰기**: 이 컴퓨터의 Claude Code 가 써서 바로 넣는다. 가사를 비우고 만들어도 Claude 가 쓴다.
- **메타AI로 쓰기**: 요청문을 복사하고 메타AI를 연다. 보내기와 답 복사는 직접 한다 (메타 서비스 약관 3.2 가 자동화된 접근을 금지).

규칙은 `assets/lyrics_rules.txt` 하나를 같이 쓴다.

## 구조
```
server.py            서버 · 작업 줄 · 노래 목록
studio/catalog.py    장르 · 분위기 · 목소리 목록 ← 항목을 늘리려면 여기
studio/engines.py    Gemini · Suno · 가사 쓰기 (사이트 화면이 바뀌면 여기를 고친다)
studio/synth.py      연주곡 합성
studio/arrange.py    편곡 설정 · 악기별 트랙 · 말로 시키기 (data/audacity)
studio/audacity.py   Audacity 4 창 열기 · 키 보내기
studio/openutau.py   OpenUtau 음원 목록 · 설치 · 렌더 (ou-render/ 의 OuRender.exe 를 부른다)
studio/melody.py     편집용 멜로디 후보 5개 · 문단 미리듣기 (data/melodies 최근 10묶음, data/drafts)
data/edits           편집본 임시 보관함 (「저장」을 누르면 드라이브 music 폴더로)
index.html, assets/  화면 (app.js 동작 · art.js 표지 그림 · style.css)
data/                작업 기록 (git 제외)
```
환경변수: `MAKEMUSIC_DIR`(저장 폴더) · `MAKEMUSIC_PORT` · `MAKEMUSIC_HOST`
