"""매일 메일 본문: 강사잇다 데일리 리포트와 같은 모양 (울산 강사 공고 메일, 2026-12-06 대표님이 보낸 참고 리포트).

표와 인라인 스타일만 써서 Gmail·네이버 메일에서도 같게 보인다. 색·글꼴은 강사잇다(gangsaitda.com)와 같다.
구성: 머리(제목·날짜) → 숫자 칸 4개 → 읽지 못한 곳 경고 → ★ 바로지원 → 검토 → 참고 → 3일 안 마감
      → 지원사업 → 참여 가능한 교육·행사 → 한눈에 보기(막대) → 수집 현황 → 오늘의 메모 → 바닥글
"""
from __future__ import annotations

from datetime import date
from html import escape

# 강사잇다 색 (울산 저장소 mailer.py 와 같음)
BRAND, ACCENT, INK, SUB, BG, LINE = "#173072", "#e76310", "#191f28", "#4e5968", "#f2f4f6", "#e5e8eb"
GREEN, RED = "#15803d", "#d93025"
FONT = "'NanumSquare Neo','NanumSquareNeo','NanumSquare','나눔스퀘어','Apple SD Gothic Neo','Malgun Gothic',sans-serif"
FONT_CSS = "https://hangeul.pstatic.net/hangeul_static/css/nanum-square-neo.css"
WEEKDAYS = "월화수목금토일"
LIMIT = 30  # 표마다 최대 줄 수

TD = f"padding:9px 6px;border-bottom:1px solid {LINE};vertical-align:top"
TH = f"padding:10px 6px;border-bottom:2px solid {BRAND}"


def _section(title: str, color: str = BRAND) -> str:
    return f"<div style='background:{color};color:#ffffff;font-size:15px;font-weight:700;padding:9px 14px'>{title}</div>"


def _row(inner: str, top: int = 22) -> str:
    return f"<tr><td style='padding:{top}px 32px 0'>{inner}</td></tr>"


def _table(head: str, body: str) -> str:
    return ("<table role='presentation' width='100%' cellpadding='0' cellspacing='0'"
            f" style='font-size:13px;border-collapse:collapse'>{head}{body}</table>")


def _link(title: str, url: str) -> str:
    t = escape(title)
    if not url:
        return t
    return (f"<a href='{escape(url, quote=True)}' target='_blank' style='color:{INK};text-decoration:none;"
            f"border-bottom:1px solid #c9d1e6'>{t}</a> <span style='color:{ACCENT};font-size:11px'>원문 ↗</span>")


def _small(text: str) -> str:
    return f"<div style='color:#8b95a1;font-size:12px;margin-top:3px'>{text}</div>"


def _dday(end: date | None, today: date) -> tuple[str, int]:
    if end is None:
        return "원문 확인", 99
    left = (end - today).days
    return ("D-day" if left == 0 else f"D-{left}" if left > 0 else "마감"), left


def _badge(text: str, left: int) -> str:
    style = (f"background:{ACCENT};color:#fff" if left <= 1
             else f"background:#fde3d2;color:{ACCENT}" if left <= 3 else f"background:{BG};color:{SUB}")
    return f"<span style='{style};font-weight:700;padding:2px 7px;border-radius:10px;white-space:nowrap'>{text}</span>"


def _money(price: int | None, label: str) -> str:
    if not price:
        return f"<span style='color:#8b95a1'>-</span>"
    man = price / 10_000
    text = f"{man:,.0f}만원" if man >= 1 else f"{price:,}원"
    return f"{text}{_small(escape(label))}" if label else text


# ---------------------------------------------------------------- 입찰


def _bid_rows(bids, today: date, limit: int = LIMIT, cfg=None) -> str:
    from .camp import license_label

    rows = []
    for b in bids[:limit]:
        org = escape(b.demand_org or b.org)
        if b.org and b.demand_org and b.org != b.demand_org:
            org += _small(f"공고: {escape(b.org)}")
        tag = (f"<span style='color:{BRAND};font-size:11px;font-weight:700'>[교육]</span> "
               if b.topic == "교육" else "")
        number = b.bid_no.removeprefix("S2B-")
        meta = f"{escape(b.source)} · {escape(b.method or '-')} · 공고번호 {escape(number)} · 참가지역 {escape(b.region_text)}"
        lic = license_label(b, cfg) if cfg is not None else ""
        if lic:
            color = "#c0392b" if lic.endswith("내 업종 아님") else "#1a7f37" if lic.endswith("내 업종 맞음") else SUB
            meta += f" · <span style='color:{color}'>{escape(lic)}</span>"
        label, left = _dday(b.close_at.date() if b.close_at else None, today)
        close = (_badge(label, left) + _small(f"{b.close_at:%m/%d %H:%M}")) if b.close_at else \
            "<span style='color:#8b95a1'>원문 확인</span>"
        rows.append(
            f"<tr><td style='{TD};color:{SUB};width:24%'>{org}</td>"
            f"<td style='{TD}'>{tag}{_link(b.title, b.url)}{_small(meta)}</td>"
            f"<td style='{TD};text-align:right;white-space:nowrap'>{_money(b.price, b.price_label)}</td>"
            f"<td style='{TD};text-align:right;white-space:nowrap'>{close}</td></tr>"
        )
    more = (f"<tr><td colspan='4' style='padding:8px 6px;color:{SUB}'>…외 {len(bids) - limit}건</td></tr>"
            if len(bids) > limit else "")
    head = (f"<tr style='color:{BRAND};font-weight:700'><td style='{TH}'>수요기관</td><td style='{TH}'>공고</td>"
            f"<td style='{TH};text-align:right'>금액</td><td style='{TH};text-align:right'>마감</td></tr>")
    return _table(head, "".join(rows) + more)


def _bid_section(title: str, note: str, bids, today: date, color: str = BRAND, cfg=None) -> str:
    if not bids:
        return ""
    return _row(_section(f"{title} {len(bids)}건", color)
                + f"<div style='font-size:12px;color:{SUB};padding:6px 6px 0'>{escape(note)}</div>"
                + _bid_rows(bids, today, cfg=cfg))


def _closing(bids, today: date) -> str:
    if not bids:
        return ""
    rows = []
    for b in bids[:LIMIT]:
        label, left = _dday(b.close_at.date() if b.close_at else None, today)
        rows.append(
            f"<tr><td style='{TD};width:62px'>{_badge(label, left)}</td>"
            f"<td style='{TD}'><span style='color:{SUB}'>{escape(b.demand_org or b.org)}</span> · {_link(b.title, b.url)}"
            f"{_small(escape(b.tier) + ' · ' + escape(b.source))}</td>"
            f"<td style='{TD};text-align:right;white-space:nowrap'>{b.close_at:%m/%d %H:%M}</td></tr>"
        )
    return _row(_section(f"⏰ 3일 안에 마감 {len(bids)}건 (이미 알린 바로지원·검토)", ACCENT) + _table("", "".join(rows)))


# ---------------------------------------------------------------- 지원사업·행사


def _verdict(v: str) -> str:
    style = (f"background:#e3f4e8;color:{GREEN}" if v == "낼 수 있음" else f"background:#fde3d2;color:{ACCENT}")
    return f"<span style='{style};font-weight:700;padding:2px 7px;border-radius:10px;white-space:nowrap'>{escape(v)}</span>"


def _support_section(title: str, note: str, items, today: date) -> str:
    if not items:
        return ""
    rows = []
    for s in items:
        star = f"<b style='color:{ACCENT}'>★</b> " if s.fit else ""
        meta = " · ".join(escape(x) for x in (s.source, s.org, s.category) if x)
        why = f"{escape(s.regions or '지역 확인 필요')}" + (f" · {escape(s.reasons)}" if s.reasons else "")
        label, left = _dday(s.end, today)
        close = (_badge(label, left) + _small(f"{s.end:%m/%d}")) if s.end else "<span style='color:#8b95a1'>원문 확인</span>"
        rows.append(
            f"<tr><td style='{TD};width:74px'>{_verdict(s.verdict)}</td>"
            f"<td style='{TD}'>{star}{_link(s.title, s.url)}{_small(meta)}{_small(why)}</td>"
            f"<td style='{TD};text-align:right;white-space:nowrap'>{close}</td></tr>"
        )
    head = (f"<tr style='color:{BRAND};font-weight:700'><td style='{TH}'>판정</td><td style='{TH}'>제목</td>"
            f"<td style='{TH};text-align:right'>마감</td></tr>")
    return _row(_section(f"{title} ({len(items)})")
                + f"<div style='font-size:12px;color:{SUB};padding:6px 6px 0'>{note}</div>"
                + _table(head, "".join(rows)))


# ---------------------------------------------------------------- 한눈에·현황


def _bars(title: str, counts: list[tuple[str, int]], color: str, label_width: int) -> str:
    counts = [(k, v) for k, v in counts if v]
    if not counts:
        return f"<div style='font-weight:700;color:{BRAND}'>{title}</div><div style='color:{SUB}'>없음</div>"
    top = max(v for _, v in counts) or 1
    rows = "".join(
        f"<tr><td style='width:{label_width}px;padding:4px 6px 4px 0;font-size:13px;white-space:nowrap'>{escape(k)}</td>"
        f"<td style='padding:4px 0'><div style='background:{color};height:14px;width:{max(round(v * 100 / top), 3)}%'></div></td>"
        f"<td style='width:28px;text-align:right;font-size:13px'>{v}</td></tr>"
        for k, v in counts
    )
    return (f"<div style='font-weight:700;color:{BRAND};margin-bottom:6px'>{title}</div>"
            f"<table role='presentation' width='100%' cellpadding='0' cellspacing='0'>{rows}</table>")


def _overview(out, programs, events) -> str:
    sources = [("나라장터", 0), ("S2B", 0), ("기관 입찰", 0)]
    by = dict(sources)
    for b in out.new:
        key = b.source if b.source in ("나라장터", "S2B") else "기관 입찰"
        by[key] = by.get(key, 0) + 1
    left = [(k, by[k]) for k, _ in sources] + [("지원사업", len(programs)), ("교육·행사", len(events))]
    kinds = [("바로지원", sum(b.tier == "바로지원" for b in out.new)), ("검토", sum(b.tier == "검토" for b in out.new)),
             ("참고", sum(b.tier == "참고" for b in out.new)),
             ("낼 수 있음", sum(s.verdict == "낼 수 있음" for s in programs + events)),
             ("확인 필요", sum(s.verdict == "확인 필요" for s in programs + events))]
    total = len(out.new) + len(programs) + len(events)
    return _row(
        _section(f"📊 오늘 새로 알리는 {total}건 한눈에 보기")
        + "<table role='presentation' width='100%' cellpadding='0' cellspacing='0' style='font-size:13px;margin-top:10px'><tr>"
        f"<td width='50%' valign='top' style='padding-right:12px'>{_bars('어디서', left, BRAND, 70)}</td>"
        f"<td width='50%' valign='top' style='padding-left:12px'>{_bars('판단별', kinds, ACCENT, 70)}</td></tr></table>"
    )


def _status(out, cfg) -> str:
    """수집처마다 읽은 글 · 키워드(조건)에 맞은 것 · 오늘 새로 알리는 것. 읽지 못한 곳은 빨갛게."""
    failed = " ".join(out.errors + (out.support.errors if out.support is not None else []))
    rows = [("나라장터 용역 입찰", out.scanned, out.matched, sum(b.source == "나라장터" for b in out.new), "나라장터")]
    if cfg.s2b.get("enabled"):
        rows.append(("S2B 학교 견적", out.s2b_scanned, out.s2b_matched, sum(b.source == "S2B" for b in out.new), "S2B"))
    if cfg.agencies.get("enabled"):
        rows.append(("기관 입찰 게시판", out.agency_scanned, out.agency_matched,
                     sum(b.source not in ("나라장터", "S2B") for b in out.new), "기관"))
    if out.support is not None:
        names = {"K-Startup": "K-Startup 지원사업", "기업마당": "기업마당 지원사업", "기업마당 행사": "기업마당 교육·행사"}
        for src, label in names.items():
            if src in out.support.scanned or src in failed:
                new = sum(s.source == src for s in out.support.new)
                rows.append((label, out.support.scanned.get(src, 0), None, new, src))
    body = []
    for label, read, matched, new, key in rows:
        bad = key in failed and not read
        state = (f"<span style='color:{RED};font-weight:700'>읽지 못함</span>" if bad else f"{read:,}")
        body.append(
            f"<tr><td style='{TD}'>{escape(label)}</td><td style='{TD};text-align:right'>{state}</td>"
            f"<td style='{TD};text-align:right'>{'-' if matched is None else matched}</td>"
            f"<td style='{TD};text-align:right" + (f";color:{ACCENT};font-weight:700" if new else "") + f"'>{new}</td></tr>"
        )
    head = (f"<tr style='color:{BRAND};font-weight:700'><td style='{TH}'>수집처</td><td style='{TH};text-align:right'>읽은 글</td>"
            f"<td style='{TH};text-align:right'>키워드 일치</td><td style='{TH};text-align:right'>새로 알림</td></tr>")
    return _row(_section("🔎 수집 현황") + _table(head, "".join(body)))


# ---------------------------------------------------------------- 전체


def report_html(out, cfg, sources_label: str) -> str:
    from .support import MAIL_LIMIT, SOURCE_EVENT

    today = out.now.replace(tzinfo=None).date()
    day = f"{today.year}년 {today.month}월 {today.day}일 ({WEEKDAYS[today.weekday()]})"
    by_tier = {t: [b for b in out.new if b.tier == t] for t in ("바로지원", "검토", "참고")}
    shown = out.support.new[:MAIL_LIMIT] if out.support is not None else []
    programs = [s for s in shown if s.source != SOURCE_EVENT]
    events = [s for s in shown if s.source == SOURCE_EVENT]

    parts = [
        "<html><head><meta charset='utf-8'>"
        f"<link rel='stylesheet' href='{FONT_CSS}'>"
        f"<style>body,table,td,div,a,span{{font-family:{FONT}}}</style></head>"
        f"<body style=\"margin:0;padding:24px 12px;background:{BG};font-family:{FONT};color:{INK}\">"
        "<table role='presentation' width='100%' cellpadding='0' cellspacing='0'"
        f" style='max-width:680px;margin:0 auto;background:#ffffff;border-top:6px solid {ACCENT}'>",
        "<tr><td style='padding:28px 32px 8px;text-align:center'>"
        f"<div style='font-size:13px;font-weight:700;letter-spacing:2px;color:{ACCENT}'>교육 입찰 알리미 · DAILY REPORT</div>"
        f"<div style='font-size:26px;font-weight:800;color:{BRAND};margin-top:6px'>교육 입찰·지원사업 데일리 리포트</div>"
        f"<div style='font-size:15px;font-weight:700;color:{SUB};margin-top:6px'>{day} · {escape(sources_label)}</div></td></tr>",
    ]
    # 3일 안 마감: 오늘 새로 알리는 바로지원·검토 + 이미 알린 것 중 마감이 가까운 것
    soon_new = [b for b in out.new if b.tier in ("바로지원", "검토") and b.close_at
                and 0 <= (b.close_at.date() - today).days <= cfg.closing_soon_days]
    soon_n = len(soon_new) + len(out.closing_soon) + sum(
        1 for s in shown if s.end and 0 <= (s.end - today).days <= cfg.closing_soon_days)
    boxes = [("★ 바로지원", len(by_tier["바로지원"]), ACCENT), ("검토", len(by_tier["검토"]), BRAND),
             ("지원사업·교육", len(shown), GREEN), ("3일 안 마감", soon_n, BRAND)]
    cells = "".join(
        f"<td width='25%' style='background:{BG};padding:14px 12px;border-right:4px solid #ffffff'>"
        f"<div style='font-size:13px;color:{SUB}'>{label}</div>"
        f"<div style='font-size:26px;font-weight:800;color:{color}'>{n}<span style='font-size:15px'>건</span></div></td>"
        for label, n, color in boxes
    )
    parts.append("<tr><td style='padding:16px 32px 8px'><table role='presentation' width='100%' cellpadding='0'"
                 f" cellspacing='0' style='border-top:3px solid {BRAND}'><tr>{cells}</tr></table></td></tr>")

    errors = out.errors + (out.support.errors if out.support is not None else [])
    if errors:
        items = "".join(f"<li>{escape(e[:220])}</li>" for e in errors)
        parts.append(
            "<tr><td style='padding:8px 32px 0'><div style='background:#fdecea;border-left:4px solid #d93025;"
            f"padding:10px 14px;font-size:13px'><b>⚠ 이번에 읽지 못한 곳 {len(errors)}곳</b>"
            f" — 다음 실행 때 다시 읽습니다<ul style='margin:4px 0'>{items}</ul></div></td></tr>"
        )

    home = "·".join(cfg.home_regions)
    small = f"{cfg.small_max // 10_000:,}만원"
    if not out.new and not shown:
        parts.append(_row(f"<div style='color:{SUB};padding:8px 0'>오늘은 새로 알릴 공고가 없어요.</div>", 12))
    parts.append(_bid_section("★ 바로지원", f"{home} 또는 지역 제한 없음 + 수의계약이거나 추정가격 {small} 이하",
                              by_tier["바로지원"], today, ACCENT, cfg))
    parts.append(_bid_section("🔍 검토", "참가 가능하지만 금액이 큰 입찰, 참가지역·금액·마감을 읽지 못한 공고 (원문 확인)",
                              by_tier["검토"], today, cfg=cfg))
    parts.append(_bid_section("📎 참고", "다른 지역 업체나 학교가 미리 정한 업체('지정 업체')만 낼 수 있는 공고 — 견적 기준·영업 대상으로 참고",
                              by_tier["참고"], today, SUB, cfg))
    parts.append(_closing(out.closing_soon, today))
    legend = (f"<b style='color:{GREEN}'>낼 수 있음</b> · <b style='color:{ACCENT}'>확인 필요</b>만 보여요. "
              f"<b style='color:{ACCENT}'>★</b> 는 교육·1인·플랫폼·온라인·콘텐츠처럼 우리와 잘 맞는 것")
    parts.append(_support_section("🎯 지원사업", "K-Startup·기업마당 새 지원사업 공고 — " + legend, programs, today))
    parts.append(_support_section("🎓 참여 가능한 교육·행사", "기업마당 행사정보(교육·세미나·전시회) — " + legend, events, today))
    if out.new or shown:
        parts.append(_overview(out, programs, events))
    parts.append(_status(out, cfg))

    memo = [
        f"나라장터 용역 공고 {out.scanned:,}건 중 {out.matched}건"
        + (f", S2B 학교 용역 견적 {out.s2b_scanned:,}건 중 {out.s2b_matched}건" if cfg.s2b.get("enabled") else "")
        + (f", 기관 게시판 글 {out.agency_scanned:,}건 중 {out.agency_matched}건" if cfg.agencies.get("enabled") else "")
        + "이 키워드에 맞았어요",
        "[교육] 표시는 진로·취업·창업 밖의 교육 운영 공고예요",
    ]
    if out.region_errors:
        memo.append(f"참가 가능 범위를 읽지 못한 공고 {out.region_errors}건은 '검토'로 넣었어요")
    if out.support is not None:
        if out.support.cannot:
            memo.append(f"지원사업·행사 중 지역·업력·대상·업종이 안 맞는 {out.support.cannot}건은 뺐어요")
        if len(out.support.new) > MAIL_LIMIT:
            memo.append(f"지원사업·행사 외 {len(out.support.new) - MAIL_LIMIT}건은 다음 메일에서 이어서 보여 드려요")
        if out.support.profile_missing:
            memo.append("회사 정보(COMPANY_PROFILE)가 없어 지원사업은 모두 '확인 필요'로 넣었어요")
    memo += ["공고 제목을 누르면 원문이 열려요", "키워드·제외어는 config/camp.yaml 에서 바꿀 수 있어요"]
    bullet = f"<span style='font-family:Arial,sans-serif;color:{ACCENT}'>•</span> "
    parts.append(
        f"<tr><td style='padding:22px 32px 28px'><div style='background:#fdf0e7;border-left:4px solid {ACCENT};"
        "padding:14px 18px;font-size:13px;line-height:1.7'>"
        f"<div style='font-weight:800;color:{BRAND};margin-bottom:4px'>오늘의 메모</div>"
        + "<br>".join(bullet + escape(m) for m in memo)
        + "</div></td></tr>"
    )
    parts.append(
        f"<tr><td style='background:{BRAND};color:#c9d1e6;font-size:12px;text-align:center;padding:14px'>"
        "교육 입찰 알리미 · 한국엑스퍼트교육원 &nbsp;|&nbsp; 매일 아침 자동 발송</td></tr></table></body></html>"
    )
    return "".join(parts)
