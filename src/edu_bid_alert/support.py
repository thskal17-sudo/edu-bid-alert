"""정부·지자체 지원사업 공고 수집 (K-Startup·기업마당) → 우리 회사가 낼 수 있는지 표시해 메일에 함께 넣는다.

K-Startup (창업진흥원, 공공데이터포털 15125364 '창업진흥원_K-Startup 조회서비스')
    GET https://apis.data.go.kr/B552735/kisedKstartupService01/getAnnouncementInformation01
        ServiceKey=<G2B_API_KEY 와 같은 공공데이터포털 키> page=N perPage=100 returnType=json rcrt_prgs_yn=Y(모집 중)
    → {"data": [{biz_pbanc_nm, intg_pbanc_biz_nm, supt_biz_clsfc, aply_trgt, aply_trgt_ctnt, supt_regin,
                 pbanc_rcpt_bgng_dt(YYYYMMDD), pbanc_rcpt_end_dt, biz_enyy, biz_trgt_age, detl_pg_url, ...}],
        "totalCount": N}
    공공데이터포털에서 이 데이터셋 '활용신청'을 해야 같은 키로 열린다. 지역 필터는 서버가 무시하므로 받아서 거른다.
기업마당 (중소벤처기업부, bizinfo.go.kr '정책정보 개방' 지원사업정보 API)
    GET https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do  crtfcKey=<BIZINFO_API_KEY> dataType=json searchCnt=N
    키는 기업마당에서 따로 받는다. 없으면 건너뛴다.
2026-12-05 GitHub 서버에서 둘 다 접속 확인 (robots.txt 가 API 주소를 막지 않음).
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from html import escape

import requests

from .eligibility import CAN, CANNOT, CHECK, Notice, Profile, judge, load_profile
from .http import Http

log = logging.getLogger(__name__)

KSTARTUP_URL = "https://apis.data.go.kr/B552735/kisedKstartupService01/getAnnouncementInformation01"
BIZINFO_URL = "https://www.bizinfo.go.kr/uss/rss/bizinfoApi.do"
BIZINFO_EVENT_URL = "https://www.bizinfo.go.kr/uss/rss/bizinfoEventApi.do"  # 행사정보 API (교육·세미나·전시회)
SOURCE_KSTARTUP = "K-Startup"
SOURCE_BIZINFO = "기업마당"
SOURCE_EVENT = "기업마당 행사"
MAIL_LIMIT = 40  # 메일에 보여 줄 최대 건수 (나머지는 '외 N건')

SCHEMA = """
CREATE TABLE IF NOT EXISTS support_notices (
    notice_id     TEXT PRIMARY KEY,   -- 'KS-<번호>' / 'BI-<번호>'
    source        TEXT NOT NULL,
    title         TEXT NOT NULL,
    org           TEXT,
    category      TEXT,
    regions       TEXT,
    target        TEXT,
    start_date    TEXT,
    end_date      TEXT,
    url           TEXT,
    verdict       TEXT,               -- 낼 수 있음 / 확인 필요 / 못 냄
    reasons       TEXT,
    fit           INTEGER,            -- 1 이면 우리와 잘 맞음(★)
    first_seen_at TEXT NOT NULL,
    reported_at   TEXT
);
"""


@dataclass
class Support:
    notice_id: str
    source: str
    title: str
    org: str = ""
    category: str = ""
    regions: str = ""
    target: str = ""
    start: date | None = None
    end: date | None = None
    url: str = ""
    years: str = ""
    ages: str = ""
    target_detail: str = ""
    verdict: str = CHECK
    reasons: str = ""
    fit: bool = False


def _ymd(text) -> date | None:
    m = re.search(r"(\d{4})[-./]?(\d{2})[-./]?(\d{2})", str(text or ""))
    try:
        return date(int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:
        return None


def _s(item: dict, *keys: str) -> str:
    for k in keys:
        v = item.get(k)
        if v not in (None, ""):
            return re.sub(r"\s+", " ", str(v)).strip()
    return ""


# ---------------------------------------------------------------- K-Startup


def parse_kstartup(payload: dict) -> list[Support]:
    if "data" not in payload:
        raise RuntimeError(f"K-Startup 응답 모양이 다름: {str(payload)[:200]}")
    out = []
    for it in payload.get("data") or []:
        title = _s(it, "biz_pbanc_nm", "intg_pbanc_biz_nm")
        url = _s(it, "detl_pg_url")
        key = _s(it, "pbanc_sn", "biz_pbanc_sn", "pbanc_no") or (re.search(r"pbancSn=(\d+)", url) or [None, ""])[1] or title
        if not title:
            continue
        out.append(Support(
            notice_id=f"KS-{key}", source=SOURCE_KSTARTUP, title=title,
            org=_s(it, "pbanc_ntrp_nm", "sprv_inst", "biz_prch_dprt_nm"),
            category=_s(it, "supt_biz_clsfc"), regions=_s(it, "supt_regin"),
            target=_s(it, "aply_trgt"), target_detail=_s(it, "aply_trgt_ctnt"),
            start=_ymd(it.get("pbanc_rcpt_bgng_dt")), end=_ymd(it.get("pbanc_rcpt_end_dt")),
            url=url, years=_s(it, "biz_enyy"), ages=_s(it, "biz_trgt_age"),
        ))
    return out


def _data_go_kr_error(text: str) -> str | None:
    if text.lstrip().startswith("<") or "OpenAPI_ServiceResponse" in text:
        m = re.search(r"<returnAuthMsg>([^<]*)|\"errMsg\"\s*:\s*\"([^\"]*)", text)
        return (m.group(1) or m.group(2)) if m else text[:200]
    return None


def fetch_kstartup(http: Http, key: str, max_pages: int = 10) -> list[Support]:
    rows: list[Support] = []
    for page in range(1, max_pages + 1):
        try:
            resp = http.get(KSTARTUP_URL, params={"ServiceKey": key, "page": page, "perPage": 100,
                                                  "returnType": "json", "rcrt_prgs_yn": "Y"})
        except requests.HTTPError as exc:
            body = exc.response.content.decode("utf-8", errors="replace") if exc.response is not None else ""
            status = exc.response.status_code if exc.response is not None else "?"
            why = _data_go_kr_error(body) or re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()[:150]
            hint = (" — 활용신청 승인이 서버에 반영되기까지 1~2시간 걸릴 수 있어요. 계속되면 활용신청 현황을 확인해 주세요"
                    if status in (401, 403) else "")
            raise RuntimeError(f"K-Startup API 거절 (HTTP {status}): {why or '이유 없음'}{hint}") from None
        text = resp.content.decode("utf-8", errors="replace")
        err = _data_go_kr_error(text)
        if err:
            if "SERVICE_KEY_IS_NOT_REGISTERED" in err or "등록되지 않은" in err:
                err += " (공공데이터포털에서 'K-Startup 조회서비스' 활용신청이 필요합니다)"
            raise RuntimeError(f"K-Startup API 오류: {err}")
        payload = json.loads(text)
        got = parse_kstartup(payload)
        rows += got
        total = int(payload.get("totalCount") or payload.get("matchCount") or 0)
        if not got or page * 100 >= total:
            break
    return rows


# ---------------------------------------------------------------- 기업마당


def _first_named(it: dict) -> str:
    """칸 이름을 모를 때: 이름이 'Nm' 으로 끝나는 칸 중 가장 긴 값 (공고명·행사명)."""
    names = [str(v) for k, v in it.items() if k.endswith("Nm") and v and not k.endswith("InsttNm")]
    return max(names, key=len) if names else ""


def parse_bizinfo(payload: dict, source: str = SOURCE_BIZINFO, prefix: str = "BI") -> list[Support]:
    """기업마당 지원사업정보·행사정보 응답. 칸 이름은 공식 문서로 확인하지 못해서 후보를 넓게 본다."""
    items = payload.get("jsonArray")
    if items is None:
        raise RuntimeError(f"{source} 응답 모양이 다름: {str(payload)[:200]}")
    if isinstance(items, dict):
        items = items.get("item") or [items]
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        # 12/6 실제 응답으로 확인: 지원사업 pblancNm·pblancId·pblancUrl·reqstBeginEndDe('YYYY-MM-DD ~ YYYY-MM-DD')
        #   행사 nttNm·eventInfoId·bizinfoUrl·rceptPd('~ YYYY-MM-DD' 접수 마감)·eventBeginEndDe·areaNm·eventInfoTyNm
        title = _s(it, "pblancNm", "nttNm", "eventNm", "eventInfoNm", "title") or _first_named(it)
        if not title:
            continue
        period = _s(it, "reqstBeginEndDe", "rceptPd", "reqstDt", "eventBeginEndDe", "eventBeginEndDt", "eventDe")
        if not period:
            period = " ".join(str(v) for k, v in it.items() if re.search(r"(De|Dt|Date)$", k) and v)
        dates = re.findall(r"\d{4}[-./]?\d{2}[-./]?\d{2}", period)
        tags = _s(it, "hashtags", "hashTags")
        key = _s(it, "pblancId", "eventInfoId", "eventId", "seq", "id") or title
        kind = _s(it, "eventInfoTyNm")  # 행사 종류 (교육·세미나·전시회 등)
        out.append(Support(
            notice_id=f"{prefix}-{key}", source=source, title=title,
            org=_s(it, "jrsdInsttNm", "originEngnNm", "excInsttNm", "author", "orgNm"),
            category=" · ".join(x for x in (kind, _s(it, "pldirSportRealmLclasCodeNm")) if x),
            regions=_s(it, "areaNm") if _s(it, "areaNm") in ("전국",) else
            _bizinfo_regions(" ".join([tags, _s(it, "areaNm")]), title),
            target=_s(it, "trgetNm", "target"),
            target_detail=re.sub(r"<[^>]+>", " ", _s(it, "bsnsSumryCn", "nttCn", "description"))[:300],
            start=_ymd(dates[0]) if len(dates) > 1 else None, end=_ymd(dates[-1]) if dates else None,
            url=_bizinfo_url(_s(it, "pblancUrl", "bizinfoUrl", "orginlUrlAdres", "link", "url")),
        ))
    return out


def _bizinfo_url(url: str) -> str:
    return url if not url or url.startswith("http") else "https://www.bizinfo.go.kr" + url


def _bizinfo_regions(tags: str, title: str) -> str:
    """해시태그에 시·도 이름이 있으면 그것, 제목이 '[부산]' 처럼 시작하면 그것, 없으면 빈칸(확인 필요)."""
    from .eligibility import _sidos

    # 제목 맨 앞('[부산] …')이나 괄호 속('… (서울)')의 지명만 본다 ('서울대학교' 같은 이름 속 지명은 빼려고)
    bracketed = " ".join(re.findall(r"[\[\(（]\s*([가-힣]{2,8})\s*[\]\)）]", title))
    found = _sidos(tags) or _sidos(title[:6]) or _sidos(bracketed)
    if "전국" in tags or len(found) >= 10:  # 전국 공고는 해시태그에 17개 시·도가 다 붙어 온다
        return "전국"
    return ",".join(sorted(found))


def fetch_bizinfo(http: Http, key: str, count: int = 300, url: str = BIZINFO_URL,
                  source: str = SOURCE_BIZINFO, prefix: str = "BI") -> list[Support]:
    resp = http.get(url, params={"crtfcKey": key, "dataType": "json", "searchCnt": count})
    payload = json.loads(resp.content.decode("utf-8", errors="replace"))
    if payload.get("reqErr"):
        raise RuntimeError(f"{source} API 오류: {payload['reqErr']}")
    items = payload.get("jsonArray")
    if isinstance(items, dict):
        items = items.get("item") or [items]
    if isinstance(items, list) and items and isinstance(items[0], dict):
        # 칸 이름을 공식 문서로 확인하지 못했으므로 실제 응답의 첫 줄(공개 공고 정보)을 실행 기록에 남긴다
        sample = {k: (str(v)[:60] if v is not None else None) for k, v in items[0].items()}
        log.info("%s 응답 %d건, 첫 줄 칸: %s", source, len(items), json.dumps(sample, ensure_ascii=False))
    return parse_bizinfo(payload, source, prefix)


def fetch_bizinfo_events(http: Http, key: str, count: int = 300) -> list[Support]:
    return fetch_bizinfo(http, key, count, url=BIZINFO_EVENT_URL, source=SOURCE_EVENT, prefix="EV")


# ---------------------------------------------------------------- 저장·판정


class SupportStore:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        conn.executescript(SCHEMA)

    def known(self, notice_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM support_notices WHERE notice_id = ?", (notice_id,)).fetchone() is not None

    def save(self, s: Support, now: datetime) -> None:
        self.conn.execute(
            """INSERT INTO support_notices (notice_id, source, title, org, category, regions, target, start_date, end_date,
                   url, verdict, reasons, fit, first_seen_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(notice_id) DO UPDATE SET title = excluded.title, end_date = excluded.end_date,
                   url = excluded.url, verdict = excluded.verdict, reasons = excluded.reasons, fit = excluded.fit""",
            (s.notice_id, s.source, s.title, s.org, s.category, s.regions, s.target,
             s.start.isoformat() if s.start else None, s.end.isoformat() if s.end else None, s.url, s.verdict,
             s.reasons, int(s.fit), now.isoformat(timespec="seconds")),
        )

    def unreported(self, today: date) -> list[Support]:
        rows = self.conn.execute(
            "SELECT * FROM support_notices WHERE reported_at IS NULL AND (end_date IS NULL OR end_date >= ?)",
            (today.isoformat(),),
        ).fetchall()
        return [Support(notice_id=r["notice_id"], source=r["source"], title=r["title"], org=r["org"] or "",
                        category=r["category"] or "", regions=r["regions"] or "", target=r["target"] or "",
                        start=_ymd(r["start_date"]), end=_ymd(r["end_date"]), url=r["url"] or "",
                        verdict=r["verdict"] or CHECK, reasons=r["reasons"] or "", fit=bool(r["fit"])) for r in rows]

    def mark_reported(self, ids: list[str], now: datetime) -> None:
        ts = now.isoformat(timespec="seconds")
        self.conn.executemany("UPDATE support_notices SET reported_at = ? WHERE notice_id = ?", [(ts, i) for i in ids])


def unrelated_word(s: Support, words: list[str]) -> str:
    """우리 업종(교육·IT 서비스·컨설팅)과 관계없는 공고면 걸린 낱말 (config/camp.yaml support.exclude)."""
    text = f"{s.title} {s.category}"
    return next((w for w in words if w and w in text), "")


@dataclass
class SupportOutcome:
    scanned: dict
    new: list[Support]  # 이번 메일에 넣을 것 (못 냄 제외, 정렬됨)
    cannot: int  # 못 냄이라 메일에서 뺀 새 공고 수
    errors: list[str]
    profile_missing: bool


def collect_support(conn: sqlite3.Connection, now: datetime, http: Http | None = None,
                    profile: Profile | None = None, fetchers: dict | None = None,
                    exclude: list[str] | None = None) -> SupportOutcome:
    """K-Startup·기업마당을 읽어 저장·판정하고, 아직 안 알린 것 중 메일에 넣을 것을 돌려준다.

    fetchers: 시험용 {source: callable() -> list[Support]}. 없으면 환경변수 키로 실제 API 를 부른다."""
    conn.row_factory = sqlite3.Row
    store = SupportStore(conn)
    today = now.replace(tzinfo=None).date()
    profile = profile if profile is not None else load_profile()
    log.info("지원사업 판정용 회사 정보: %s", "있음" if profile is not None else "없음 (모두 '확인 필요')")
    if fetchers is None:
        http = http or Http(min_interval=0.5, max_seconds=60, kr_proxy="")
        fetchers = {}
        data_key = os.environ.get("G2B_API_KEY", "").strip()
        if data_key:
            from .camp import service_key

            fetchers[SOURCE_KSTARTUP] = lambda: fetch_kstartup(http, service_key())
        biz_key = os.environ.get("BIZINFO_API_KEY", "").strip()
        if biz_key:
            fetchers[SOURCE_BIZINFO] = lambda: fetch_bizinfo(http, biz_key)
        event_key = os.environ.get("BIZINFO_EVENT_API_KEY", "").strip() or biz_key
        if event_key:
            fetchers[SOURCE_EVENT] = lambda: fetch_bizinfo_events(http, event_key)
    scanned: dict = {}
    errors: list[str] = []
    for source, fetch in fetchers.items():
        try:
            rows = fetch()
        except (requests.ConnectionError, requests.Timeout) as exc:
            errors.append(f"{source}: 접속 실패 ({type(exc).__name__})")
            continue
        except Exception as exc:  # noqa: BLE001 - 한 곳이 막혀도 다른 곳·입찰 메일은 보낸다
            log.exception("%s 수집 실패", source)
            errors.append(f"{source}: {exc}"[:300])
            continue
        scanned[source] = len(rows)
        for s in rows:
            if s.end and s.end < today:
                continue
            verdict, reasons, fit = judge(
                Notice(title=s.title, regions=s.regions, target=s.target, target_detail=s.target_detail,
                       years=s.years, ages=s.ages), profile, today)
            s.verdict, s.reasons, s.fit = verdict, ", ".join(reasons), fit
            word = unrelated_word(s, exclude or [])
            if word:
                s.verdict, s.reasons, s.fit = CANNOT, f"우리 업종과 무관 ({word})", False
            store.save(s, now)
    conn.commit()
    pending = store.unreported(today)
    order = {CAN: 0, CHECK: 1, CANNOT: 2}
    shown = sorted((s for s in pending if s.verdict != CANNOT),
                   key=lambda s: (order[s.verdict], not s.fit, s.end or date.max))
    # 못 냄은 메일에 넣지 않고 알린 것으로 처리한다 (다음에 다시 세지 않게)
    cannot = [s for s in pending if s.verdict == CANNOT]
    return SupportOutcome(scanned=scanned, new=shown, cannot=len(cannot), errors=errors,
                          profile_missing=profile is None)


def mark_reported(conn: sqlite3.Connection, out: SupportOutcome, now: datetime, all_pending: bool = True) -> None:
    """메일에 보인 것(최대 MAIL_LIMIT 건)과 못 냄만 알린 것으로 표시한다. 나머지는 다음 메일에 이어서 나온다."""
    store = SupportStore(conn)
    ids = [s.notice_id for s in out.new[:MAIL_LIMIT]]
    if all_pending:
        today = now.replace(tzinfo=None).date()
        ids += [s.notice_id for s in store.unreported(today) if s.verdict == CANNOT]
    store.mark_reported(ids, now)
    conn.commit()


# ---------------------------------------------------------------- 메일


def _rows_html(items: list[Support], today: date) -> str:
    th = "style='background:#5b3a8c;color:#fff;padding:4px 8px;text-align:left;white-space:nowrap'"
    td = "style='border-top:1px solid #ddd;padding:6px 8px;vertical-align:top'"
    color = {CAN: "#15803d", CHECK: "#b45309"}
    rows = []
    for s in items:
        left = (s.end - today).days if s.end else None
        close = "원문확인" if s.end is None else (f"D-{left}" if left > 0 else "D-day") + \
            f"<br><span style='color:#888;font-size:12px'>{s.end:%m/%d}</span>"
        star = "<b style='color:#c2410c'>★</b> " if s.fit else ""
        title = f"<a href='{escape(s.url, quote=True)}'>{escape(s.title)}</a>" if s.url else escape(s.title)
        meta = " · ".join(x for x in (s.source, s.org, s.category) if x)
        rows.append(
            "<tr>"
            f"<td {td} nowrap><b style='color:{color.get(s.verdict, '#222')}'>{escape(s.verdict)}</b></td>"
            f"<td {td} nowrap>{close}</td>"
            f"<td {td}>{star}{title}<br><span style='color:#888;font-size:12px'>{escape(meta)}</span></td>"
            f"<td {td}>{escape(s.regions or '-')}<br><span style='color:#888;font-size:12px'>"
            f"{escape(s.reasons)}</span></td>"
            "</tr>"
        )
    return (
        "<table cellspacing='0' style='border-collapse:collapse;border:1px solid #ddd'>"
        f"<tr><th {th}>판정</th><th {th}>마감</th><th {th}>제목</th><th {th}>지역 · 이유</th></tr>"
        + "".join(rows) + "</table>"
    )


def support_html(out: SupportOutcome, today: date) -> str:
    if not out.new and not out.errors:
        return ""
    shown = out.new[:MAIL_LIMIT]
    programs = [s for s in shown if s.source != SOURCE_EVENT]
    events = [s for s in shown if s.source == SOURCE_EVENT]
    legend = ("<b style='color:#15803d'>낼 수 있음</b> 또는 <b style='color:#b45309'>확인 필요</b>인 것만. "
              "<b style='color:#c2410c'>★</b> 는 1인·플랫폼·교육·소상공인·청년 창업 등 우리와 잘 맞는 것")
    parts = []
    if out.profile_missing:
        parts.append("<p style='color:#b45309'>회사 정보(COMPANY_PROFILE)가 없어 모두 '확인 필요'로 넣었습니다.</p>")
    if programs:
        parts.append(f"<h3 style='margin:22px 0 4px'>지원사업 ({len(programs)})</h3>"
                     f"<p style='margin:0 0 6px;color:#555'>K-Startup·기업마당 새 지원사업 공고 중 {legend}</p>"
                     + _rows_html(programs, today))
    if events:
        parts.append(f"<h3 style='margin:22px 0 4px'>참여 가능한 교육·행사 ({len(events)})</h3>"
                     f"<p style='margin:0 0 6px;color:#555'>기업마당 행사정보(교육·세미나·전시회) 새 글 중 {legend}</p>"
                     + _rows_html(events, today))
    notes = []
    if out.cannot:
        notes.append(f"지역·업력·대상이 안 맞아 뺀 것 {out.cannot}건")
    if len(out.new) > MAIL_LIMIT:
        notes.append(f"외 {len(out.new) - MAIL_LIMIT}건은 다음 메일에서 이어서 보여 드려요")
    if notes:
        parts.append("<p style='color:#555'>" + " · ".join(notes) + "</p>")
    if out.errors:
        parts.append("<p style='color:#b45309'>⚠ 지원사업·행사를 읽지 못한 곳: " + escape(" / ".join(out.errors)) + "</p>")
    return "".join(parts)


def support_text(out: SupportOutcome) -> str:
    lines = []
    for s in out.new[:MAIL_LIMIT]:
        end = f"{s.end:%m/%d}" if s.end else "원문확인"
        lines.append(f"[지원사업·{s.verdict}]{' ★' if s.fit else ''} ~{end} | {s.source} | {s.title} | {s.regions or '-'}"
                     f"\n  {s.url}")
    return "\n".join(lines)
