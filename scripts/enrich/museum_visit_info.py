#!/usr/bin/env python3
"""미술관 관람시간·입장료를 공식 방문 페이지에서 매일 수집한다.

config/museums_visit.json 의 각 미술관 visit(없으면 url) 페이지를 읽어
관람시간(hours)과 성인 입장료(admission)를 최신화한다. 입장료는 현지
가격과 함께 Frankfurter(유럽중앙은행 기준) 환율로 환산한 원화를 적는다.
수집에 실패한 항목은 기존 값을 지우지 않고 그대로 둔다.
"""
import html
import json
import re
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config" / "museums_visit.json"
KST = timezone(timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36", "Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.9,ko;q=0.8"}

CURRENCY = {
    "louvre": "EUR", "louvre_paris": "EUR", "uffizi": "EUR", "prado": "EUR",
    "belvedere": "EUR", "british_museum": "GBP", "oslo": "NOK", "nmk": "KRW",
}
FREE_ADMISSION = re.compile(
    r"\b(?:free\s+(?:admission|entry|tickets?|timed[- ]entry passes?)|"
    r"(?:admission|entry)\s+(?:is|are)\s+(?:always\s+)?free|"
    r"no\s+(?:admission|entry)\s+(?:fee|charge))\b",
    re.I,
)
SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£", "NOK": "kr ", "KRW": "₩"}
RANGE = {"USD": (5, 80), "EUR": (3, 60), "GBP": (3, 60), "NOK": (50, 500), "KRW": (1000, 50000)}
# 방문 페이지가 막히거나 비어 있을 때 추가로 시도할 공식 주소
ALT = {
    "nga": "https://www.nga.gov/visit.html",
    "si_npg": "https://npg.si.edu/visit",
    "si_hirshhorn": "https://hirshhorn.si.edu/visit/",
    "si_nmaahc": "https://nmaahc.si.edu/visit",
    "si_nmah": "https://americanhistory.si.edu/visit",
    "si_african": "https://africa.si.edu/visit",
}


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read(3_000_000).decode("utf-8", "ignore"), r.geturl()


def text_of(page):
    page = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", page)
    page = re.sub(r"(?s)<[^>]+>", " ", page)
    return re.sub(r"\s+", " ", html.unescape(page)).strip()


def windows(text, keywords, width=420):
    low = text.lower()
    out = []
    for kw in keywords:
        start = 0
        while True:
            i = low.find(kw, start)
            if i < 0:
                break
            out.append((kw, text[max(0, i - 80):i + width]))
            start = i + len(kw)
    return out


TIME = re.compile(
    r"(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)\s*[\u2013\u2014-]\s*"
    r"(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)", re.I)


def parse_hours(text):
    found = []
    for _kw, win in windows(text, ["opening hours", "museum hours", "hours", "open daily", "open", "관람시간", "관람 시간", "운영시간"]):
        for a, b in TIME.findall(win):
            if not (re.search(r"[:.]\d{2}", a + b) or re.search(r"am|pm", a + b, re.I)):
                continue
            norm = lambda s: re.sub(r"(\d)\.(\d{2})", r"\1:\2", re.sub(r"\s+", "", s.lower().replace("a.m.", "am").replace("p.m.", "pm")))
            item = f"{norm(a)}–{norm(b)}"
            if item not in found:
                found.append(item)
        if len(found) >= 3:
            break
    return " · ".join(found[:3])


def amount_of(raw):
    raw = raw.strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d{1,2})?", raw):
        raw = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d+,\d{1,2}", raw):
        raw = raw.replace(",", ".")
    else:
        raw = raw.replace(",", "")
    try:
        return float(raw)
    except ValueError:
        return None


def parse_price(mid, text):
    cur = CURRENCY.get(mid, "USD")
    sym = SYMBOL[cur].strip()
    lo, hi = RANGE[cur]
    pats = [
        re.compile(re.escape(sym) + r"\s*(\d[\d.,]*)") ,
        re.compile(r"(\d[\d.,]*)\s*(?:" + re.escape(sym) + r"|" + cur + r")\b"),
        re.compile(r"(\d[\d.,]*)\s*,-"),
    ]
    # '성인' 글자 바로 뒤에 붙은 금액이 있으면 그것이 성인 요금이다. 넓은 창에서 많이 나온 금액을 고르면
    # 학생·장애인 요금($6)이 성인 요금($18)을 이긴다(쿠퍼 휴잇, 2026-12-23).
    s = re.escape(sym)
    adult = Counter()
    for raw in re.findall(r"(?i)(?<!older )\badults?\b((?:(?!" + s + r"|senior|student|child|youth|member|disabilit|free).){0,60}?" + s + r"\s*\d[\d.,]*)", text):
        amt = amount_of(re.search(r"(\d[\d.,]*)$", raw).group(1).rstrip(".,"))
        if amt is not None and lo <= amt <= hi:
            adult[amt] += 1
    if adult:
        # 횟수가 같으면 먼저 나온 표(일반 입장)를 쓴다 — 시카고 미술관은 뒤에 지역민·빠른 입장 표가 이어진다
        return adult.most_common(1)[0][0]
    scores = Counter()
    for kw, win in windows(text, ["adult", "general admission", "admission", "tickets", "entrance fee", "ticket"]):
        weight = 3 if kw in ("adult", "general admission") else 1
        for pat in pats:
            for raw in pat.findall(win):
                amt = amount_of(raw)
                if amt is not None and lo <= amt <= hi:
                    scores[amt] += weight
    if scores:
        return max(scores.items(), key=lambda kv: (kv[1], kv[0]))[0]
    if FREE_ADMISSION.search(text):
        return 0.0
    return None


def fx_rate(cur):
    if cur == "KRW":
        return 1.0, datetime.now(KST).date().isoformat()
    url = f"https://api.frankfurter.app/latest?from={cur}&to=KRW"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    return float(data["rates"]["KRW"]), data.get("date", "")


def fmt_amount(amt):
    return f"{amt:,.0f}" if amt == int(amt) else f"{amt:,.2f}"


def fetch_any(urls):
    last = None
    for url in urls:  # 방문 페이지가 막히면 대체·홈 주소까지 시도한다
        try:
            return fetch(url)
        except Exception as e:
            last = e
            print(f"{url} 수집 실패 ({e})", file=sys.stderr)
    raise last


def main():
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    today = datetime.now(KST).date().isoformat()
    fx_cache = {}
    ok = kept = 0
    for mid, m in data.items():
        if not isinstance(m, dict) or not (m.get("visit") or m.get("url")):
            continue
        urls = list(dict.fromkeys([u for u in (m.get("visit"), ALT.get(mid), m.get("url")) if u]))
        page = final_url = None
        for url in urls:  # 방문 페이지가 막히면 대체·홈 주소까지 시도한다
            try:
                page, final_url = fetch_any(urls)
                break
            except Exception as e:
                print(f"{mid}: {url} 수집 실패 ({e})", file=sys.stderr)
        if page is None:
            kept += 1
            continue
        text = text_of(page)
        hours = parse_hours(text)
        if hours:
            m["hours"] = hours
        amt = parse_price(mid, text)
        if amt is not None:
            cur = CURRENCY.get(mid, "USD")
            m["admission_amount"] = amt
            m["admission_currency"] = cur
            if amt == 0:
                if "무료" not in str(m.get("admission", "")):
                    m["admission"] = "무료"
                m.pop("admission_krw", None)
            else:
                local = f"{SYMBOL[cur]}{fmt_amount(amt)}"
                try:
                    if cur not in fx_cache:
                        fx_cache[cur] = fx_rate(cur)
                    rate, fx_date = fx_cache[cur]
                    krw = round(amt * rate)
                    m["admission_krw"] = krw
                    m["fx_rate_krw"] = rate
                    m["fx_date"] = fx_date
                    m["admission"] = f"성인 {local} (약 {krw:,}원 · {fx_date} 환율)"
                except Exception as e:
                    print(f"{mid}: 환율 조회 실패 ({e})", file=sys.stderr)
                    m["admission"] = f"성인 {local}"
        m["visit_checked_at"] = today
        m["visit_source"] = final_url
        ok += 1
        print(f"{mid}: hours={m.get('hours', '-')!r} admission={m.get('admission', '-')!r}")
    CONFIG.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"완료: {ok}곳 수집, {kept}곳 기존 값 유지")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
