"""미술관 카드용 짧은 소개(short). 전체 설명(desc)은 그대로 두고, 카드에는 끝까지 읽히는 한두 문장만 쓴다."""
import re

LIMIT = 66  # 카드 두 줄에 들어가는 글자 수(공백 포함)


def _sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", t.strip()) if s.strip()]


def _clause(s):
    """긴 첫 문장을 '~이며/~이고/~이자' 같은 연결형 앞에서 끊고 문장으로 닫는다."""
    best = None
    for m in re.finditer(r"(이며|이고|이자|인데)[\s,]", s):
        head = s[:m.start()] + "이다."
        if 14 <= len(head) <= LIMIT:
            best = head
    return best


# 자동으로 줄일 수 없는 긴 첫 문장은 한 줄로 새로 썼다(원문 설명의 사실만 사용).
MANUAL = {
    "clark": "미국 매사추세츠주 윌리엄스타운의 미술관이자 연구 기관이다.",
    "skd": "드레스덴 국립미술관 연합의 대표 전시관으로 알테 마이스터 회화관을 포함한다.",
    "oslo": "노르웨이 오슬로에 있는 국립 예술·건축·디자인 박물관이다.",
    "tretyakov": "러시아 모스크바에 있는, 러시아 미술을 가장 많이 소장한 미술관이다.",
    "famsf": "드 영 미술관과 리전 오브 아너 미술관으로 이루어진 샌프란시스코 최대의 공공 미술 기관이다.",
    "kunstmuseum_basel": "세계에서 가장 오래된 공공 미술 컬렉션을 소장한 스위스의 대표 미술관이다.",
    "van_gogh": "네덜란드 암스테르담에서 반 고흐와 동시대 예술가의 작품을 전문으로 다루는 미술관이다.",
    "frans_hals": "네덜란드 하를럼에 있는, 프란스 할스의 그림을 다수 소장한 미술관이다.",
    "art_gallery_nsw": "시드니 도메인에 있는, 오스트레일리아에서 두 번째로 큰 미술관이다.",
    "capodimonte": "이탈리아 나폴리의 카포디몬테 궁전에 있는 미술관이다.",
    "brera": "이탈리아 밀라노 브레라궁에 있는, 이탈리아 회화의 정수를 전시하는 미술관이다.",
    "nmwa_tokyo": "일본 도쿄 우에노 공원 안에 있는 서양 미술 전문 국립미술관이다.",
    "wallace": "영국 런던 맨체스터 광장의 하트퍼드 하우스에 있는 박물관이다.",
    "nelson_atkins": "미국 캔자스시티에 있는, 동양 미술 컬렉션으로 유명한 미술관이다.",
    "tokyo_nm": "1872년에 설립된 일본에서 가장 오래된 박물관으로 도쿄 우에노 공원에 있다.",
    "palace_museum": "베이징 자금성에 자리 잡은 중국의 대규모 국립 박물관이다.",
}


def short_blurb(desc, mid=None):
    if mid in MANUAL:
        return MANUAL[mid]
    t = re.sub(r"\s+", " ", desc or "").strip()
    if not t:
        return ""
    if len(t) <= LIMIT:
        return t
    out = ""
    for s in _sentences(t):
        cand = (out + " " + s).strip()
        if len(cand) <= LIMIT:
            out = cand
        else:
            break
    if out:
        return out
    return _clause(_sentences(t)[0]) or ""
