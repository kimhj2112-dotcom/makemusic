"""고를 수 있는 장르 · 분위기 · 목소리 · 빠르기. 항목을 늘리려면 여기에 한 줄 추가하면 화면에도 바로 나온다.

style  = Gemini · Suno 에 보내는 영어 스타일 문구
synth  = 이 PC에서 연주곡을 만들 때 쓰는 편성 (studio/synth.py)
         drums: 16칸 리듬 이름 · comp: 반주 악기 · lead: 멜로디 악기 · bass: 베이스 주법 · prog: 코드 진행
"""

GENRES = {
    "ballad": {"label": "발라드", "bpm": 72, "style": "Korean ballad, piano and strings, emotional build",
               "synth": {"drums": "soft", "comp": "piano", "lead": "strings", "bass": "long", "prog": "pop"}},
    "kpop": {"label": "K-팝 댄스", "bpm": 122, "style": "K-pop dance, punchy synths, catchy hook, polished production",
             "synth": {"drums": "four", "comp": "stab", "lead": "saw", "bass": "eighth", "prog": "royal"}},
    "trot": {"label": "트로트", "bpm": 132, "style": "Korean trot, bouncy ppongjjak rhythm, accordion and brass, singalong melody",
             "synth": {"drums": "polka", "comp": "accordion", "lead": "brass", "bass": "twobeat", "prog": "trot", "mode": "minor"}},
    "indie": {"label": "인디 팝", "bpm": 108, "style": "Korean indie pop, jangly guitars, warm and intimate, live drums",
              "synth": {"drums": "rock", "comp": "guitar", "lead": "bell", "bass": "eighth", "prog": "pop"}},
    "rock": {"label": "록", "bpm": 138, "style": "Korean rock, driving electric guitars, live drums, big chorus",
             "synth": {"drums": "rock", "comp": "power", "lead": "saw", "bass": "eighth", "prog": "pop", "mode": "minor"}},
    "hiphop": {"label": "힙합", "bpm": 88, "style": "Korean hip hop, boom bap drums, deep bass, rhythmic flow",
               "synth": {"drums": "boombap", "comp": "ep", "lead": "bell", "bass": "sub", "prog": "minor", "mode": "minor", "swing": 0.14}},
    "rnb": {"label": "R&B", "bpm": 84, "style": "Korean R&B, smooth electric piano, laid-back groove, lush harmonies",
            "synth": {"drums": "boombap", "comp": "ep", "lead": "flute", "bass": "sub", "prog": "royal", "seventh": True, "swing": 0.1}},
    "citypop": {"label": "시티팝", "bpm": 112, "style": "Korean city pop, funky bass, chorus guitar, glossy 80s synths",
                "synth": {"drums": "funk", "comp": "ep", "lead": "brass", "bass": "funk", "prog": "royal", "seventh": True}},
    "folk": {"label": "어쿠스틱 포크", "bpm": 96, "style": "Korean acoustic folk, fingerpicked guitar, natural and close",
             "synth": {"drums": "none", "comp": "guitar", "lead": "flute", "bass": "long", "prog": "pop"}},
    "jazz": {"label": "재즈", "bpm": 116, "style": "jazz trio with swing drums, walking bass and piano, Korean lyrics",
             "synth": {"drums": "swing", "comp": "piano", "lead": "brass", "bass": "walk", "prog": "jazz", "seventh": True, "swing": 0.32}},
    "bossa": {"label": "보사노바", "bpm": 124, "style": "bossa nova, nylon guitar, soft percussion, breezy, Korean lyrics",
              "synth": {"drums": "bossa", "comp": "guitar", "lead": "flute", "bass": "twobeat", "prog": "jazz", "seventh": True}},
    "lofi": {"label": "로파이", "bpm": 78, "style": "lo-fi hip hop, dusty drums, mellow electric piano, tape warmth",
             "synth": {"drums": "boombap", "comp": "ep", "lead": "bell", "bass": "long", "prog": "jazz", "seventh": True, "swing": 0.18}},
    "edm": {"label": "EDM 하우스", "bpm": 126, "style": "house EDM, four-on-the-floor, sidechained synths, uplifting drop",
            "synth": {"drums": "four", "comp": "stab", "lead": "pluck", "bass": "off", "prog": "minor", "mode": "minor"}},
    "cinema": {"label": "영화음악", "bpm": 80, "style": "cinematic orchestral, sweeping strings, brass and big percussion",
               "synth": {"drums": "epic", "comp": "pad", "lead": "strings", "bass": "long", "prog": "minor", "mode": "minor"}},
    "gugak": {"label": "국악 퓨전", "bpm": 92, "style": "Korean gugak fusion, gayageum and daegeum, janggu rhythm, modern beat",
              "synth": {"drums": "janggu", "comp": "pluck", "lead": "flute", "bass": "long", "prog": "modal", "mode": "minor"}},
    "kids": {"label": "동요", "bpm": 118, "style": "cheerful Korean children's song, ukulele, glockenspiel, simple melody",
             "synth": {"drums": "polka", "comp": "guitar", "lead": "bell", "bass": "twobeat", "prog": "simple"}},
}

MOODS = {
    "bright": {"label": "밝고 신나게", "style": "bright and joyful", "mode": "major"},
    "warm": {"label": "따뜻하게", "style": "warm and comforting", "mode": "major"},
    "flutter": {"label": "설레게", "style": "fluttering, romantic", "mode": "major"},
    "calm": {"label": "잔잔하게", "style": "calm and gentle", "mode": None},
    "sad": {"label": "애절하게", "style": "sorrowful and longing", "mode": "minor"},
    "strong": {"label": "강렬하게", "style": "intense and powerful", "mode": "minor"},
}

# part: 노래방 자막 색 (여 · 남 · 듀엣 · 연주)
VOICES = {
    "f_warm": {"label": "따뜻한 여성", "part": "female", "style": "warm female vocal"},
    "f_clear": {"label": "맑고 높은 여성", "part": "female", "style": "clear bright high female vocal"},
    "f_power": {"label": "힘 있는 여성", "part": "female", "style": "powerful belting female vocal"},
    "m_soft": {"label": "부드러운 남성", "part": "male", "style": "soft gentle male vocal"},
    "m_husky": {"label": "허스키한 남성", "part": "male", "style": "husky raspy male vocal"},
    "m_rap": {"label": "랩하는 남성", "part": "male", "style": "male rap vocal with melodic hook"},
    "duet": {"label": "남녀 듀엣", "part": "duet", "style": "male and female duet"},
    "choir": {"label": "합창", "part": "duet", "style": "group choir vocals"},
    "none": {"label": "목소리 없이", "part": "none", "style": "instrumental, no vocals"},
}

TEMPOS = {
    "slow": {"label": "느리게", "mul": 0.85},
    "normal": {"label": "보통", "mul": 1.0},
    "fast": {"label": "빠르게", "mul": 1.15},
}

ENGINES = {
    "lyria4": {"label": "Lyria 4", "desc": "구글 최신 음악 모델(공식 API). 곡 계획을 세워 최대 5분까지 만들고, 나중에 「AI 편집」으로 구간 · 가사 · 악기 하나만 고칠 수 있어요. 한 곡(편집 한 번)에 0.10달러."},
    "gemini": {"label": "Gemini", "desc": "구글 공식 API(Lyria 3.5)로 3분 안팎의 노래를 만들어요. 한 곡에 0.08달러(약 110원)가 들어요."},
    "flowmusic": {"label": "Flow Music", "desc": "구글 Flow Music(Lyria 4) 사이트를 ego 브라우저로 조작해 만들어요. 내 계정으로 무료, 로그인이 필요해요."},
    "suno": {"label": "Suno", "desc": "한 번에 두 곡을 만들어요. 요금제에 다운로드가 없으면 곡 링크와 가사를 저장해요."},
    "local": {"label": "이 컴퓨터", "desc": "장르, 분위기, 빠르기에 맞춰 연주곡을 1분 안에 만들어요. 횟수 제한이 없고, 적은 설명은 제목으로만 써요."},
}

KINDS = {"genre": GENRES, "mood": MOODS, "voice": VOICES, "tempo": TEMPOS, "engine": ENGINES}


def public():
    """화면에 보낼 목록."""
    keep = ("label", "desc", "part")
    return {k: [{"id": i, **{x: v[x] for x in keep if x in v}} for i, v in t.items()] for k, t in KINDS.items()}


def bpm(spec):
    return round(GENRES[spec["genre"]]["bpm"] * TEMPOS[spec["tempo"]]["mul"])


def style(spec):
    parts = [GENRES[spec["genre"]]["style"], MOODS[spec["mood"]]["style"], VOICES[spec["voice"]]["style"], f"{bpm(spec)} bpm"]
    if spec.get("extra"):
        parts.append(spec["extra"])
    return ", ".join(parts)[:1000]  # Suno 스타일 칸 한도


def labels(spec):
    return [KINDS[k][spec[k]]["label"] for k in ("genre", "mood", "voice")]
