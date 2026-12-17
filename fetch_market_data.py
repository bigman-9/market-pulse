"""
마켓 펄스(Market Pulse) 데이터 수집 스크립트
-----------------------------------------
신뢰할 수 있는 공식/주요 출처에서 정시 스냅샷 데이터를 수집해 data.json으로 저장합니다.
- 미국 지수/종목/VIX/환율: Yahoo Finance (yfinance)
- 한국 투자자별 수급 및 지수: 한국거래소(KRX) 기반 pykrx
- 미국 시장 심리: CNN Business Fear & Greed Index
- 주요 뉴스: 주요 언론사/포털 RSS (각 3건 요약)

실행 방법:
    pip install -r requirements.txt
    python fetch_market_data.py
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
import yfinance as yf

# pykrx는 한국거래소(KRX) 데이터를 조회할 때 사용합니다.
try:
    from pykrx import stock as krx_stock
    HAS_PYKRX = True
except ImportError:
    HAS_PYKRX = False

KST = timezone(timedelta(hours=9))
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Referer": "https://edition.cnn.com/",
}


def calc_rsi_wilder(prices: list[float], period: int = 14) -> float | None:
    """14일 Wilder RSI 계산"""
    if len(prices) < period + 1:
        return None
    deltas = [prices[i] - prices[i - 1] for i in range(1, len(prices))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [abs(min(d, 0.0)) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(deltas)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100.0 - (100.0 / (1.0 + rs)), 1)


def calc_drawdown_and_ma200(prices: list[float], current_price: float) -> tuple[float | None, float | None]:
    """52주 최고가 대비 낙폭(%) 및 200일 이동평균선 이격도(%) 계산"""
    if not prices:
        return None, None
    high_52w = max(prices)
    mdd_pct = round(((current_price - high_52w) / high_52w) * 100.0, 1) if high_52w else None

    ma_window = prices[-200:] if len(prices) >= 200 else prices
    ma200 = sum(ma_window) / len(ma_window)
    disp_pct = round(((current_price - ma200) / ma200) * 100.0, 1) if ma200 else None
    return mdd_pct, disp_pct


def format_price(value: float, currency: str) -> str:
    if currency == "USD":
        return f"${value:,.2f}"
    if currency == "KRW":
        return f"{int(round(value)):,}원"
    return f"{value:,.2f}"


def format_diff(value: float, currency: str) -> str:
    sign = "+" if value >= 0 else "-"
    abs_val = abs(value)
    if currency == "USD":
        return f"{sign}${abs_val:,.2f}"
    if currency == "KRW":
        return f"{sign}{int(round(abs_val)):,}원"
    return f"{sign}{abs_val:,.2f}"


def fetch_asset(
    asset_id: str,
    symbol: str,
    name: str,
    ticker_label: str,
    category: str,
    currency: str = "INDEX",
) -> dict[str, Any] | None:
    """Yahoo Finance에서 최근 1년 일봉 데이터를 받아 지표 계산"""
    try:
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period="1y", interval="1d")
        if hist is None or hist.empty or len(hist) < 2:
            print(f"[경고] {symbol} 데이터를 가져오지 못했습니다.")
            return None

        closes = [round(float(v), 2) for v in hist["Close"].tolist()]
        dates_1y = [idx.strftime("%y.%m.%d") for idx in hist.index]
        dates_1m = [idx.strftime("%m.%d") for idx in hist.index[-22:]]
        history_1m = closes[-22:]

        curr = closes[-1]
        prev = closes[-2]
        diff = curr - prev
        pct = round((diff / prev) * 100.0, 2) if prev else 0.0

        day_high = float(hist["High"].iloc[-1])
        day_low = float(hist["Low"].iloc[-1])
        high_52w = max(float(v) for v in hist["High"].tolist())
        low_52w = min(float(v) for v in hist["Low"].tolist())

        rsi14 = calc_rsi_wilder(closes, 14)
        mdd_pct, ma200_disp_pct = calc_drawdown_and_ma200(closes, curr)

        return {
            "id": asset_id,
            "name": name,
            "ticker": ticker_label,
            "category": category,
            "price": curr,
            "priceFormatted": format_price(curr, currency),
            "diff": round(diff, 2),
            "diffFormatted": format_diff(diff, currency),
            "pct": pct,
            "drawdownPct": mdd_pct,
            "ma200DispPct": ma200_disp_pct,
            "rsi14": rsi14,
            "dates": dates_1m,
            "history": history_1m,
            "dates1y": dates_1y,
            "history1y": closes,
            "meta": [
                {"label": "전일 종가", "value": format_price(prev, currency)},
                {"label": "52주 최고", "value": format_price(high_52w, currency)},
                {"label": "52주 최저", "value": format_price(low_52w, currency)},
            ],
            "dayRange": f"{format_price(day_low, currency)} ~ {format_price(day_high, currency)}",
        }
    except Exception as exc:
        print(f"[오류] {symbol} 조회 실패: {exc}")
        return None


def fetch_cnn_fear_and_greed() -> dict[str, Any] | None:
    """CNN Business 공식 Fear & Greed JSON 조회"""
    url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        fg = resp.json().get("fear_and_greed", {})
        score = round(float(fg.get("score", 0)))
        rating_map = {
            "extreme fear": "극단적 공포 (Extreme Fear)",
            "fear": "공포 (Fear)",
            "neutral": "중립 (Neutral)",
            "greed": "탐욕 (Greed)",
            "extreme greed": "극단적 탐욕 (Extreme Greed)",
        }
        raw_rating = str(fg.get("rating", "")).lower()

        vix_val = None
        try:
            vix_hist = yf.Ticker("^VIX").history(period="5d")
            if not vix_hist.empty:
                vix_val = round(float(vix_hist["Close"].iloc[-1]), 1)
        except Exception:
            pass

        return {
            "score": score,
            "label": rating_map.get(raw_rating, fg.get("rating", "중립")),
            "prevClose": round(float(fg.get("previous_close", score))),
            "weekAgo": round(float(fg.get("previous_1_week", score))),
            "monthAgo": round(float(fg.get("previous_1_month", score))),
            "vix": vix_val,
        }
    except Exception as exc:
        print(f"[오류] CNN 공포탐욕지수 조회 실패: {exc}")
        return None


def fetch_usdkrw() -> dict[str, Any] | None:
    """원/달러 환율 조회 (Yahoo Finance KRW=X)"""
    try:
        hist = yf.Ticker("KRW=X").history(period="5d")
        if hist.empty or len(hist) < 2:
            return None
        curr = round(float(hist["Close"].iloc[-1]), 2)
        prev = round(float(hist["Close"].iloc[-2]), 2)
        pct = round(((curr - prev) / prev) * 100.0, 2) if prev else 0.0
        status = "원화 약세 · 외인 경계" if pct > 0.2 else ("원화 강세 · 우호적" if pct < -0.2 else "보합권")
        return {
            "value": curr,
            "formatted": f"{curr:,.2f}원",
            "pct": pct,
            "closeRef": f"전일 {prev:,.2f}원 기준",
            "status": status,
        }
    except Exception as exc:
        print(f"[오류] 환율 조회 실패: {exc}")
        return None


def fetch_krx_investor_flow(market: str) -> dict[str, Any] | None:
    """KRX 투자자별 순매수 금액(억원) 조회 (pykrx 사용)"""
    if not HAS_PYKRX:
        print("[안내] pykrx 미설치로 수급 조회를 건너뜁니다.")
        return None

    today = datetime.now(KST).date()
    for days_back in range(0, 7):
        target = (today - timedelta(days=days_back)).strftime("%Y%m%d")
        try:
            df = krx_stock.get_market_net_purchases_of_equities_by_ticker(
                target, target, market
            )
            # 일자별 합계 조회가 안정적인 get_market_trading_value_by_date 사용
            trading = krx_stock.get_market_trading_value_by_date(target, target, market)
            if trading is not None and not trading.empty:
                row = trading.iloc[-1]
                def to_eok(val: Any) -> float:
                    return round(float(val) / 100_000_000.0, 1)

                inst = to_eok(row.get("기관합계", 0))
                retail = to_eok(row.get("개인", 0))
                foreign = to_eok(row.get("외국인합계", 0))

                def fmt(v: float) -> str:
                    sign = "+" if v >= 0 else "-"
                    return f"{sign}{abs(round(v)):,}억"

                label_date = f"{target[4:6]}.{target[6:8]}"
                kr_name = "코스피" if market == "KOSPI" else "코스닥"
                return {
                    "label": f"{kr_name} 수급 ({label_date} 마감)",
                    "note": f"기관 {fmt(inst)}, 개인 {fmt(retail)}, 외국인 {fmt(foreign)} 순매매 집계 (KRX 공식).",
                    "items": [
                        {"investor": "기관", "amount": inst, "formatted": fmt(inst)},
                        {"investor": "개인", "amount": retail, "formatted": fmt(retail)},
                        {"investor": "외국인", "amount": foreign, "formatted": fmt(foreign)},
                    ],
                }
        except Exception:
            continue
    print(f"[경고] {market} 수급 데이터를 찾지 못했습니다.")
    return None


def fetch_rss_news(rss_url: str, default_tag: str, limit: int = 3) -> list[dict[str, str]]:
    """RSS 피드에서 헤드라인 3건 추출"""
    try:
        resp = requests.get(rss_url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        items: list[dict[str, str]] = []
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            desc = (item.findtext("description") or "").strip()
            # HTML 태그가 섞여 있는 경우 간단 제거
            import re
            clean_desc = re.sub(r"<[^>]+>", "", desc).strip()
            if len(clean_desc) > 110:
                clean_desc = clean_desc[:107] + "..."
            if title:
                items.append({
                    "tag": default_tag,
                    "title": title,
                    "summary": clean_desc or "주요 시장 뉴스 요약",
                })
        return items
    except Exception as exc:
        print(f"[오류] RSS 뉴스 조회 실패 ({rss_url}): {exc}")
        return []


def build_snapshot() -> dict[str, Any]:
    now_kst = datetime.now(KST)
    print(f"[{now_kst.strftime('%Y-%m-%d %H:%M:%S KST')}] 데이터 수집을 시작합니다...")

    # 미국 시장
    nasdaq = fetch_asset("NASDAQ", "^IXIC", "나스닥 종합", ".IXIC", "지수", "INDEX")
    googl = fetch_asset("GOOGL", "GOOGL", "알파벳 A (구글)", "NASDAQ · GOOGL", "관심 종목", "USD")
    fear_greed = fetch_cnn_fear_and_greed()
    us_news = fetch_rss_news(
        "https://news.google.com/rss/search?q=Nasdaq+OR+US+stock+market&hl=ko&gl=KR&ceid=KR:ko",
        "미국 증시",
        limit=3,
    )

    # 한국 시장
    kospi = fetch_asset("KOSPI", "^KS11", "코스피", "KRX · KOSPI", "지수", "INDEX")
    kosdaq = fetch_asset("KOSDAQ", "^KQ11", "코스닥", "KRX · KOSDAQ", "지수", "INDEX")
    samsung = fetch_asset("SAMSUNG", "005930.KS", "삼성전자", "005930", "대표 종목", "KRW")
    hynix = fetch_asset("HYNIX", "000660.KS", "SK하이닉스", "000660", "대표 종목", "KRW")
    usdkrw = fetch_usdkrw()
    kospi_flow = fetch_krx_investor_flow("KOSPI")
    kosdaq_flow = fetch_krx_investor_flow("KOSDAQ")
    kr_news = fetch_rss_news(
        "https://news.google.com/rss/search?q=%EC%BD%94%EC%8A%A4%ED%94%BC+OR+%EC%82%BC%EC%84%B1%EC%A0%84%EC%9E%90+%EC%A6%9D%EC%8B%9C&hl=ko&gl=KR&ceid=KR:ko",
        "한국 증시",
        limit=3,
    )

    # 심리 요약 문구 자동 생성
    fg_score = fear_greed["score"] if fear_greed else None
    if fg_score is not None and fg_score <= 25:
        us_headline = "극단적 공포 구간 · 무리한 추격보다 분할 매수 관점"
    elif fg_score is not None and fg_score <= 44:
        us_headline = "공포 구간 · 관심 종목 저가 매수 기회 점검"
    elif fg_score is not None and fg_score >= 75:
        us_headline = "극단적 탐욕 구간 · 분할 익절 및 리스크 관리 권장"
    else:
        us_headline = "중립 흐름 · 주요 지표와 뉴스 방향성 확인"

    snapshot: dict[str, Any] = {
        "updatedAt": now_kst.strftime("%Y.%m.%d %H:%M KST"),
        "us": {
            "briefingDate": f"{now_kst.strftime('%Y.%m.%d %H:%M')} 업데이트 (미국 정시 브리핑)",
            "moodHeadline": us_headline,
            "moodSub": "Yahoo Finance 공식 시세와 CNN Business 공포·탐욕 지수 기반 요약입니다.",
            "fearGreed": fear_greed,
            "assets": [a for a in [nasdaq, googl] if a is not None],
            "news": us_news,
        },
        "kr": {
            "briefingDate": f"{now_kst.strftime('%Y.%m.%d %H:%M')} 업데이트 (한국 정시 브리핑)",
            "moodHeadline": "KRX 마감 시세와 투자자별 수급을 확인하세요",
            "moodSub": "한국거래소(KRX) 공식 마감 수급과 환율 흐름으로 외국인 이탈 여부를 함께 점검합니다.",
            "usdkrw": usdkrw,
            "assets": [a for a in [kospi, kosdaq, samsung, hynix] if a is not None],
            "flows": {
                "kospi": kospi_flow,
                "kosdaq": kosdaq_flow,
            },
            "news": kr_news,
        },
    }
    return snapshot


def main() -> None:
    out_path = Path(__file__).parent / "data.json"
    data = build_snapshot()
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[완료] {out_path} 저장 완료!")


if __name__ == "__main__":
    main()
