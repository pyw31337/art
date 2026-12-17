"""한국 화가 이름 통일 — 출처마다 '김홍도', '傳김홍도', '단원 김홍도' 로 달리 적어 작가 페이지가 둘로 갈라지는 것을 막는다."""
import re

# 기본 이름 → (화면에 쓸 이름, 영어 이름). 흔한 이름과 겹치는 것(이정·전기 등)은 넣지 않는다.
CANON = {
    "김홍도": ("단원 김홍도", "Kim Hong-do"), "신윤복": ("혜원 신윤복", "Shin Yun-bok"), "정선": ("겸재 정선", "Jeong Seon"),
    "김정희": ("추사 김정희", "Kim Jeong-hui"), "장승업": ("오원 장승업", "Jang Seung-eop"), "김득신": ("긍재 김득신", "Kim Deuk-sin"),
    "심사정": ("현재 심사정", "Sim Sa-jeong"), "강세황": ("표암 강세황", "Kang Se-hwang"), "윤두서": ("공재 윤두서", "Yun Du-seo"),
    "조희룡": ("조희룡", "Jo Hui-ryong"), "김명국": ("김명국", "Kim Myeong-guk"), "허련": ("소치 허련", "Heo Ryeon"),
    "안견": ("안견", "An Gyeon"), "이인문": ("이인문", "Yi In-mun"), "윤덕희": ("윤덕희", "Yun Deok-hui"),
}
# 한자로만 적힌 같은 화가 — 한글 표기와 한 작가로 모은다.
_HANJA = {"金弘道": "김홍도", "金明國": "김명국", "尹德熙": "윤덕희"}
_HONOR = {v[0]: k for k, v in CANON.items()}


def _base(artist):
    s = re.sub(r"[一-鿿]+", "", artist or "")      # 한자(傳·鄭敾) 제거
    return re.sub(r"\([^)]*\)", "", s).strip()           # 괄호 덧말


def canon(artist: str):
    """작가 칸 문자열 → (한글 이름, 영어 이름) 또는 None.
    '전(傳) 김홍도'는 '전해지는' 작품이라 확정 작품과 섞지 않고, 표기만 '전 김홍도' 하나로 모은다."""
    for _k, _v in _HANJA.items():
        artist = (artist or "").replace(_k, _v)
    if re.match(r"\s*(傳|전\s)", artist or ""):
        b = re.sub(r"^\s*(傳|전\s)\s*", "", _base(re.sub(r"^\s*傳", "", artist)) or "").strip()
        b = _HONOR.get(b, b)
        if b in CANON:
            return ("전 " + b, "Attributed to " + CANON[b][1])
        return None
    s = _base(artist)
    if s in CANON:
        return CANON[s]
    if s in _HONOR:
        return CANON[_HONOR[s]]
    return None


# 사람이 아닌 '작가' — e뮤지엄 같은 기록물 소장처는 작가 칸에 기관(광업소·교육청·학교)이나 판본 종류(활자본·목판본)를 적는다.
# 이런 값은 작가가 아니므로 '작가 미상'으로 돌리고 작가 목록에서 뺀다(작품은 그대로 둔다).
_ORG = re.compile(
    r"(광업소|교육청|교육위원회|국민학교|초등학교|중학교|고등학교|상공실무학교|대학교|시청|도청|군청|사무소|지사$|위원회|연구원|연구소|연구회|협회|출판사|노트사|레코오드사|주식회사|공단|공사|광산지도부|과학원|학생회|산림청|전매청|문교부|산업부|산업자원부|상공부|농림부|^\\(사\\)|^사단법인|廳|庁|院|學會|硏究|研究|協會)"
)
_FORMAT = re.compile(r"^(신식활자본|목활자본|금속활자본|활자본|목판본|번각본|염입본|필사본|사본|인쇄본|석판본|영인본|간본)$")
_PLACE = {"강원"}


def is_nonperson(name: str) -> bool:
    n = re.sub(r"\s+", "", name or "")
    return bool(n) and (n in _PLACE or bool(_FORMAT.match(n)) or bool(_ORG.search(n)))


# 작가 칸에 '누구인지 모른다'는 뜻으로 적힌 영문 표기 — Unidentified·Anonymous·'American 19th Century'·'French Painter' 같은 값.
# 사람 이름이 아니므로 작가 목록에서 빼고 '작가 미상'으로 돌린다(작품은 그대로 둔다).
_UNK_START = re.compile(r"^(unidentified|unknown|anonymous|anon\b|artist unknown|-+$|\d+_person$|\d+\s*-\s)", re.I)
_NATIONS = (
    "american british english french german italian dutch flemish spanish japanese chinese korean indian russian swiss austrian "
    "netherlandish danish swedish norwegian polish hungarian bohemian portuguese mexican persian turkish egyptian greek roman "
    "florentine venetian paduan sienese bolognese lombard neapolitan genoese umbrian ferrarese north south central "
    "northern southern eastern western italian deruta nuremberg augsburg cologne scottish irish belgian flanders brabant "
    "catalan islamic byzantine etruscan tuscan emilian"
).split()
_DESCR = set("painter sculptor artist printmaker school master potter draftsman goldsmith engraver illuminator photographer designer "
             "dynasty qing ming song tang yuan joseon or and after the antique century early late mid".split())
_CENTURY = re.compile(r"^\d{1,2}(st|nd|rd|th)$")
_FIRM = re.compile(
    r"\b(company|manufactory|factory|lithograph\w*|ltd\.?|société anonyme|bank note|wood engraving|porcelain|pottery|theatre|"
    r"aeronautics and space|tobacco|publishing house|summit|& co\b)|\bco\.($|,|\s)|\bstudio$",
    re.I,
)
_CULTURE = re.compile(r"^[A-Z][a-z]+ artist$")


# '누구인지 모른다'는 다른 언어 표기(독·스웨덴·루마니아), 자동차·카메라 상표, 사진 컬렉션 제목.
_UNK_WORDS = {"anonim", "unbekannt", "okänd", "n.n.", "n.n", "nn"}
_BRANDS = {"nikon", "mercedes benz", "volkswagen", "peugeot", "lancia", "renault", "citroën", "citroen", "fiat", "opel", "volvo", "saab",
           "porsche", "bmw", "audi", "toyota", "honda", "canon", "kodak", "leica", "lowestoft", "saint-jean-du-désert"}
_COLLECTION = re.compile(r"^(fotografier|fotografisamling|fotografi)\b|bilder$|-bild$|\s(19|20)\d\d$", re.I)
_DESCRIBED = re.compile(r"^[^,]*\b(painter|artist|style|group|blacksmith|numu)\s*(,.*)?$", re.I)
_CENTURY_END = re.compile(r"\b\d{1,2}(st|nd|rd|th) century$", re.I)
_KEEP_PREFIX = ("master", "attributed", "style of", "follower", "circle of", "workshop", "school of", "after", "manner of", "copy after")


def is_unknown_en(name: str) -> bool:
    n = (name or "").strip()
    if not n:
        return False
    low = n.lower()
    if low in _UNK_WORDS or low in _BRANDS or _COLLECTION.search(n):
        return True
    if not low.startswith(_KEEP_PREFIX) and len(n.split()) <= 9 and (_DESCRIBED.match(n) or _CENTURY_END.search(n)):
        return True
    if _UNK_START.search(n) or _FIRM.search(n) or _CULTURE.match(n) or _FOUNDED.search(n):
        return True
    toks = [t for t in re.split(r"[\s,()/]+", n.lower()) if t]
    if toks and toks[0] in _NATIONS:   # 'Italian 16th Century' / 'French Painter' / 'Netherlandish 17th or 18th Century'
        return all(t in _NATIONS or t in _DESCR or _CENTURY.match(t) or t in ("century", "centuries") for t in toks)
    return False


# 작가 이름 뒤에 생몰·국적·출생지가 붙은 표기 — 'Thomas Eakins, American, b. Philadelphia, 1844–1916',
# 'Rodin, Auguste (1840-1917)' 처럼 같은 사람이 이름만 쓴 항목과 따로 갈라지는 것을 이름 하나로 모은다.
_YEAR = re.compile(r"\b(1[0-9]{3}|20[0-2][0-9])\b")
_SUFFIX = re.compile(r"^(jr\.?|sr\.?|ii|iii|iv)$", re.I)
# 'Moore, Henry (1898-1986)' · 'Galle, Philippe, (1537-1612),' → '성, 이름' 순서 + 괄호 안 생몰
_LASTFIRST = re.compile(r"^([^,()]+),\s*([^,()]+?)\s*,?\s*\((?:active\s*|c\.\s*|fl\.\s*)?[-\d?c. –—]+\)\s*,?\s*$", re.I)
_FOUNDED = re.compile(r",\s*(founded|established)\s+\d{4}", re.I)


def strip_bio(name: str) -> str:
    n = (name or "").strip()
    if not n or not re.match(r"[A-Za-zÀ-ɏ]", n):
        return name
    m = _LASTFIRST.match(n)
    if m:
        return f"{m.group(2).strip()} {m.group(1).strip()}"
    if "," in n:
        parts = [p.strip() for p in n.split(",")]
        if _YEAR.search(", ".join(parts[1:])):
            keep = [parts[0]]
            for p in parts[1:]:
                if _SUFFIX.match(p):
                    keep.append(p)
                else:
                    break
            return ", ".join(keep)
    return n


_NATION_SET = set(_NATIONS)
_TAIL = re.compile(r",\s*(n\.?\s?d\.?|[A-Za-z]+)\s*$")
_STOPRIGHT = ("called", "after", "and", "comte", "fot")
_SUFFIX_SET = {"jr", "sr", "i", "ii", "iii", "iv"}
_PLACEY = re.compile(r"museum|gallery|library|archive|universit|institut|collection|society|academy|church|cathedral|castle|palace|college", re.I)
_SURGIVEN = re.compile(r"^([^,()\d&]+),\s*([^,()\d&]+)$")


def tidy_name(name: str) -> str:
    """strip_bio 뒤에 한 번 더 — 'Alexandre Bida, French' → 'Alexandre Bida', 'Dürer, Albrecht' → 'Albrecht Dürer'."""
    n = (name or "").strip()
    if not n or not re.match(r"[A-Za-zÀ-ɏ]", n):
        return name
    n = n.rstrip(",").strip()
    n = re.sub(r",\s*Fotograf.*$", "", n)
    while True:                                       # 국적·n.d. 꼬리를 모두 떼기
        m = _TAIL.search(n)
        if m and (m.group(1).lower().replace(" ", "").replace(".", "") == "nd" or m.group(1).lower() in _NATION_SET):
            n = n[: m.start()].rstrip(",").strip()
            continue
        break
    m = _SURGIVEN.match(n)
    if m:
        left, right = m.group(1).strip(), m.group(2).strip()
        if re.fullmatch(r"\w{3,}\.", right):
            right = right[:-1]
        lw, rw = left.split(), right.split()
        first = rw[0].lower().rstrip(".") if rw else ""
        if (1 <= len(lw) <= 3 and 1 <= len(rw) <= 3 and first not in _STOPRIGHT and first not in _SUFFIX_SET
                and right.lower() not in _NATION_SET and left[0].isupper() and right[0].isupper() and not re.search(r"\.\s+\w", right)
                and not _PLACEY.search(n)):
            return f"{right} {left}"
    return n


# 같은 사람인데 풀네임(중간 이름 포함)으로 적힌 영문 표기 → 이미 있는 작가 표기로 모은다.
ALIAS = {
    "thomas cowperthwaite eakins": ("토마스 에이킨스", "Thomas Eakins"),
}


def alias(artist: str):
    return ALIAS.get(re.sub(r"\s+", " ", (artist or "").strip()).lower())
