import json
import os
from datetime import datetime, timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import feedparser
import requests

KST = ZoneInfo("Asia/Seoul")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; RetailBriefBot/1.0)"}

# 1. 부처·기관 공식 RSS
MINISTRY_RSS_FEEDS = [
    {
        "source": "재정경제부",
        "url": "https://mofe.go.kr/com/detailRssTagService.do?bbsId=MOSFBBS_000000000028",
    },
    {
        "source": "국가데이터처",
        "url": "https://mods.go.kr/board.es?mid=a10301010000&bid=a103010100&act=rss",
    },
    {
        "source": "KOSIS 월간동향",
        "url": "https://kosis.kr/rss/trend_rss.jsp",
    },
    {
        "source": "식품의약품안전처",
        "url": "https://www.mfds.go.kr/www/rss/brd.do?brdId=ntc0021",
    },
    {
        "source": "농림축산식품부",
        "url": "https://www.mafra.go.kr/bbs/home/792/rssList.do?row=50",
    },
    {
        "source": "산업통상부",
        "url": "https://www.motir.go.kr/kor/article/ATCL3f49a5a8c#rss",
    },
]

# 2. 구글 뉴스 키워드 목록
GOOGLE_NEWS_KEYWORDS = [
    "유통업계",
    "백화점 매출",
    "이커머스",
    "편의점 신제품",
    "면세점",
    "식품업계",
    "공정거래위원회 유통",
]

# 3. DART 공시 관심 기업명 (출입처에 맞게 추가/삭제)
DART_WATCHLIST = [
    "롯데쇼핑", "신세계", "현대백화점", "이마트", "BGF리테일", "GS리테일",
    "CJ제일제당", "농심", "오뚜기", "롯데칠성", "교촌에프앤비", "한섬",
    "아모레퍼시픽", "LG생활건강", "신세계인터내셔날", "에이피알", "F&F",
]

# 4. 업태 자동 태깅 규칙
TAG_RULES = {
    "백화점·면세": ["백화점", "면세", "롯데백화점", "신세계", "현대백화점"],
    "마트·편의점": ["마트", "이마트", "롯데마트", "편의점", "CU", "GS25", "세븐일레븐", "BGF", "GS리테일"],
    "이커머스": ["이커머스", "쿠팡", "네이버", "알리", "테무", "SSG", "컬리", "무신사", "온라인쇼핑"],
    "F&B·식품": ["식품", "음료", "치킨", "커피", "프랜차이즈", "식약처", "식품의약품안전처", "농림축산식품부", "외식", "농심", "오뚜기", "교촌"],
    "패션·뷰티": ["패션", "뷰티", "화장품", "올리브영", "한섬", "유니클로", "아모레", "LG생활건강", "에이피알", "F&F"],
    "정책·통계": ["공정위", "공정거래위원회", "산업통상", "국가데이터처", "재정경제부", "KOSIS", "물가", "소비자원", "소매판매"],
}


def detect_tags(text: str) -> list[str]:
    tags = [tag for tag, kws in TAG_RULES.items() if any(kw in text for kw in kws)]
    return tags if tags else ["유통일반"]


def fetch_rss_items(url: str, category: str, source_name: str, limit: int = 10) -> list[dict]:
    items = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        for entry in feed.entries[:limit]:
            title = entry.get("title", "").strip()
            link = entry.get("link", "").strip()
            published = entry.get("published", "") or entry.get("updated", "")
            summary = entry.get("summary", "").strip()
            if not title or not link:
                continue
            items.append({
                "category": category,
                "source": source_name,
                "title": title,
                "link": link,
                "published": published,
                "tags": detect_tags(f"{title} {source_name}"),
                "summary": summary[:200],
            })
    except Exception as e:
        print(f"[WARN] RSS 수집 실패 ({source_name}): {e}")
    return items


def fetch_dart_disclosures() -> list[dict]:
    api_key = os.environ.get("DART_API_KEY", "").strip()
    if not api_key:
        print("[INFO] DART_API_KEY 미등록 - DART 수집 건너뜀")
        return []

    today = datetime.now(KST)
    bgn_de = (today - timedelta(days=3)).strftime("%Y%m%d")
    url = "https://opendart.fss.or.kr/api/list.json"

    items = []
    try:
        for page_no in range(1, 6):
            params = {
                "crtfc_key": api_key,
                "bgn_de": bgn_de,
                "page_no": page_no,
                "page_count": 100,
            }
            resp = requests.get(url, params=params, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            if data.get("status") != "000":
                break
            rows = data.get("list", [])
            for row in rows:
                corp = row.get("corp_name", "")
                if not any(target in corp for target in DART_WATCHLIST):
                    continue
                rcept_no = row.get("rcept_no", "")
                report_nm = row.get("report_nm", "")
                rcept_dt = row.get("rcept_dt", "")
                items.append({
                    "category": "dart",
                    "source": f"DART · {corp}",
                    "title": f"[{corp}] {report_nm}",
                    "link": f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}",
                    "published": f"{rcept_dt[:4]}-{rcept_dt[4:6]}-{rcept_dt[6:]}",
                    "tags": detect_tags(f"{corp} {report_nm}"),
                    "summary": f"접수번호 {rcept_no} 공시 원문",
                })
            if page_no >= int(data.get("total_page", 1)):
                break
    except Exception as e:
        print(f"[WARN] DART 수집 실패: {e}")
    return items


def main():
    collected = []

    # 1) 당국 브리핑 RSS
    for feed in MINISTRY_RSS_FEEDS:
        collected.extend(fetch_rss_items(feed["url"], "gov", feed["source"], limit=10))

    # 2) DART 공시
    collected.extend(fetch_dart_disclosures())

    # 3) 구글 뉴스 키워드 RSS
    for kw in GOOGLE_NEWS_KEYWORDS:
        encoded = quote(kw)
        rss_url = f"https://news.google.com/rss/search?q={encoded}+when:1d&hl=ko&gl=KR&ceid=KR:ko"
        collected.extend(fetch_rss_items(rss_url, "news", f"구글뉴스 · {kw}", limit=8))

    # URL·제목 기준 중복 제거
    seen_links = set()
    seen_titles = set()
    unique_items = []
    for item in collected:
        norm_title = item["title"].split(" - ")[0].strip()
        if item["link"] in seen_links or norm_title in seen_titles:
            continue
        seen_links.add(item["link"])
        seen_titles.add(norm_title)
        unique_items.append(item)

    output = {
        "updated_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
        "count": len(unique_items),
        "items": unique_items,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"[OK] 총 {len(unique_items)}건 저장 완료 ({output['updated_at']})")


if __name__ == "__main__":
    main()
