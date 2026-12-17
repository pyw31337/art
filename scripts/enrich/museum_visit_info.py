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
UA = {"User-Agent": "Mozilla/5.0 (compatible; lets-art/1.0)", "Accept-Language": "en"}

CURRENCY = {
    "louvre": "EUR", "louvre_paris": "EUR", "uffizi": "EUR", "prado": "EUR",
    "belvedere": "EUR", "british_museum": "GBP", "oslo": "NOK", "nmk": "KRW",
}
FREE = {"cma", "british_museum", "nmk", "nga", "si_saam", "si_npg", "si_cooper",
        "si_hirshhorn", "si_nmaahc", "si_nmah", "si_african"}
SYMBOL = {"USD": "$", "EUR": "€", "GBP": "£", "NOK": "kr ", "KRW": "₩"}
RANGE = {"USD": (5, 80), "EUR": (3, 60), "GBP": (3, 60), "NOK": (50, 500), "KRW": (1000, 50000)}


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
    r"(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)\s*[\u2013\u2014-]\s*"
    r"(\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?)", re.I)


def parse_hours(text):
    found = []
    for _kw, win in windows(text, ["opening hours", "museum hours", "hours", "open daily", "open"]):
        for a, b in TIME.findall(win):
            if not (":" in a + b or re.search(r"am|pm", a + b, re.I)):
                continue
            norm = lambda s: re.sub(r"\s+", "", s.lower().replace("a.m.", "am").replace("p.m.", "pm"))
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
    if mid in FREE:
        return 0.0
    cur = CURRENCY.get(mid, "USD")
    sym = SYMBOL[cur].strip()
    lo, hi = RANGE[cur]
    pats = [
        re.compile(re.escape(sym) + r"\s*(\d[\d.,]*)") ,
        re.compile(r"(\d[\d.,]*)\s*(?:" + re.escape(sym) + r"|" + cur + r")\b"),
    ]
    scores = Counter()
    for kw, win in windows(text, ["adult", "general admission", "admission", "tickets", "entrance fee", "ticket"]):
        weight = 3 if kw in ("adult", "general admission") else 1
        for pat in pats:
            for raw in pat.findall(win):
                amt = amount_of(raw)
                if amt is not None and lo <= amt <= hi:
                    scores[amt] += weight
    if not scores:
        return None
    return max(scores.items(), key=lambda kv: (kv[1], kv[0]))[0]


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


def main():
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    today = datetime.now(KST).date().isoformat()
    fx_cache = {}
    ok = kept = 0
    for mid, m in data.items():
        if not isinstance(m, dict) or not (m.get("visit") or m.get("url")):
            continue
        url = m.get("visit") or m["url"]
        try:
            page, final_url = fetch(url)
        except Exception as e:  # 한 곳이 막혀도 나머지는 계속 수집한다
            print(f"{mid}: 수집 실패 ({e}) — 기존 값 유지", file=sys.stderr)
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
