"""지원사업(K-Startup·기업마당) 수집과 '낼 수 있음' 판정."""
import json
import shutil
import sqlite3
from datetime import date, datetime

import pytest
import yaml

from edu_bid_alert.camp import run_camp
from edu_bid_alert.eligibility import CAN, CANNOT, CHECK, Notice, Profile, judge, load_profile
from edu_bid_alert.mailer import MailConfig
from edu_bid_alert.models import KST
from edu_bid_alert.support import (
    SOURCE_BIZINFO,
    SOURCE_KSTARTUP,
    Support,
    _data_go_kr_error,
    parse_bizinfo,
    parse_kstartup,
)

from conftest import ROOT

TODAY = date(2026, 12, 5)
NOW = datetime(2026, 12, 5, 2, 23, tzinfo=KST)

# 시험용 회사 정보 (실제 값은 GitHub Secret COMPANY_PROFILE 에만 둔다)
PROFILE = Profile(business_type="개인", tax_type="간이", opened=date(2022, 11, 15), youth_until=date(2027, 5, 16),
                  region="부산", district="북구", small_business=True, one_person=True,
                  industries=["교육서비스업", "정보통신업"])


def n(title, **kw):
    return Notice(title=title, **kw)


@pytest.mark.parametrize("notice, verdict", [
    # 부산·전국 + 업력 4년이 들어가는 칸 + 청년 → 낼 수 있음
    (n("2026 부산 청년창업 지원", regions="부산", target="일반기업", years="3년미만,5년미만,7년미만",
       ages="만 20세 이상 ~ 만 39세 이하"), CAN),
    (n("1인 창조기업 지원센터 입주기업 모집", regions="전국", target="1인 창조기업,일반기업",
       years="7년미만"), CAN),
    # 다른 지역만
    (n("서울 창업기업 모집", regions="서울", target="일반기업", years="7년미만"), CANNOT),
    # 업력 3년 미만만 (우리는 4년)
    (n("초기창업패키지", regions="전국", target="일반기업", years="예비창업자,1년미만,2년미만,3년미만"), CANNOT),
    # 예비창업자만
    (n("예비창업패키지", regions="전국", target="예비창업자", years="예비창업자"), CANNOT),
    # 대학생 대상
    (n("대학 창업동아리", regions="전국", target="대학생", years=""), CANNOT),
    # 법인만
    (n("기술혁신 R&D", regions="전국", target="일반기업", target_detail="법인 사업자에 한함", years="7년미만"), CANNOT),
    # 지역을 모름 → 확인 필요
    (n("소상공인 디지털 전환 지원", regions="", target="소상공인"), CHECK),
])
def test_judge(notice, verdict):
    got, reasons, _ = judge(notice, PROFILE, TODAY)
    assert got == verdict, reasons


def test_youth_ends_after_birthday():
    """만 39세 이하 칸은 2027-05-16 까지만, 그 뒤로는 40세 이상 칸이 맞다."""
    youth_only = n("청년 창업", regions="부산", target="일반기업", years="7년미만", ages="만 20세 이상 ~ 만 39세 이하")
    assert judge(youth_only, PROFILE, date(2027, 5, 16))[0] == CAN
    assert judge(youth_only, PROFILE, date(2027, 5, 17))[0] == CANNOT


def test_fit_star_for_our_kind_of_programs():
    assert judge(n("부산 1인 창조기업 플랫폼 고도화 지원", regions="부산"), PROFILE, TODAY)[2] is True
    assert judge(n("수출 바우처 물류비 지원", regions="부산"), PROFILE, TODAY)[2] is False


def test_profile_from_env_json():
    raw = json.dumps({"business_type": "개인", "opened": "2022-11-15", "youth_until": "2027-05-16", "region": "부산",
                      "small_business": True, "industries": ["교육서비스업"]}, ensure_ascii=False)
    p = load_profile(raw)
    assert p.opened == date(2022, 11, 15) and p.region == "부산" and p.small_business
    assert load_profile("") is None
    assert judge(n("아무 공고", regions="부산"), None, TODAY)[0] == CHECK  # 회사 정보 없으면 판정 안 함


# ---------------------------------------------------------------- API 응답 읽기

KSTARTUP_PAYLOAD = {
    "currentCount": 3, "totalCount": 3, "page": 1, "perPage": 100,
    "data": [
        {"pbanc_sn": 170001, "biz_pbanc_nm": "2027년 부산 1인 창조기업 지원센터 입주기업 모집", "supt_regin": "부산",
         "aply_trgt": "일반기업,1인 창조기업", "biz_enyy": "1년미만,2년미만,3년미만,5년미만,7년미만",
         "biz_trgt_age": "만 20세 이상 ~ 만 39세 이하,만 40세 이상", "supt_biz_clsfc": "시설ㆍ공간ㆍ보육",
         "pbanc_rcpt_bgng_dt": "20261201", "pbanc_rcpt_end_dt": "20261222", "pbanc_ntrp_nm": "부산창조경제혁신센터",
         "detl_pg_url": "https://www.k-startup.go.kr/web/contents/bizpbanc-ongoing.do?schM=view&pbancSn=170001",
         "rcrt_prgs_yn": "Y"},
        {"pbanc_sn": 170002, "biz_pbanc_nm": "2027 예비창업패키지 예비창업자 모집", "supt_regin": "전국",
         "aply_trgt": "예비창업자", "biz_enyy": "예비창업자", "pbanc_rcpt_end_dt": "20261230",
         "detl_pg_url": "https://www.k-startup.go.kr/x?pbancSn=170002"},
        {"pbanc_sn": 170003, "biz_pbanc_nm": "지난 공고", "supt_regin": "전국", "pbanc_rcpt_end_dt": "20261101",
         "detl_pg_url": "https://www.k-startup.go.kr/x?pbancSn=170003"},
    ],
}

BIZINFO_PAYLOAD = {"jsonArray": [
    {"pblancId": "PBLN_000000000111111", "pblancNm": "[부산] 2027년 소상공인 온라인 판로 지원사업 공고",
     "jrsdInsttNm": "부산광역시", "pldirSportRealmLclasCodeNm": "내수", "reqstBeginEndDe": "2026-12-01 ~ 2026-12-19",
     "trgetNm": "소상공인", "hashtags": "부산,소상공인,온라인", "pblancUrl": "/web/lay1/bbs/S1T122C128/AS/74/view.do?pblancId=PBLN_000000000111111"},
    {"pblancId": "PBLN_000000000222222", "pblancNm": "[경기] 경기도 수출기업 지원", "jrsdInsttNm": "경기도",
     "reqstBeginEndDe": "20261201 ~ 20261231", "trgetNm": "중소기업", "hashtags": "경기,수출"},
]}


def test_parse_kstartup():
    rows = parse_kstartup(KSTARTUP_PAYLOAD)
    first = rows[0]
    assert (first.notice_id, first.source, first.regions, first.end) == ("KS-170001", SOURCE_KSTARTUP, "부산",
                                                                        date(2026, 12, 22))
    assert first.org == "부산창조경제혁신센터" and first.years.endswith("7년미만")
    with pytest.raises(RuntimeError):
        parse_kstartup({"error": "x"})


def test_parse_bizinfo():
    rows = parse_bizinfo(BIZINFO_PAYLOAD)
    assert rows[0].notice_id == "BI-PBLN_000000000111111" and rows[0].regions == "부산"
    assert rows[0].start == date(2026, 12, 1) and rows[0].end == date(2026, 12, 19)
    assert rows[0].url.startswith("https://www.bizinfo.go.kr/web/")
    assert rows[1].regions == "경기"
    with pytest.raises(RuntimeError):
        parse_bizinfo({"reqErr": "인증키를 입력해주세요."})


def test_data_go_kr_error_messages():
    assert _data_go_kr_error('{ "OpenAPI_ServiceResponse": { "cmmMsgHeader": { "errMsg": "SERVICE_KEY_IS_NULL" } } }')
    assert _data_go_kr_error('{"data": []}') is None


# ---------------------------------------------------------------- 매일 실행 → DB·메일


@pytest.fixture
def support_config(tmp_path):
    d = tmp_path / "config"
    shutil.copytree(ROOT / "config", d)
    data = yaml.safe_load((d / "camp.yaml").read_text(encoding="utf-8"))
    data["s2b"]["enabled"] = False
    data["agencies"]["enabled"] = False
    data["support"]["enabled"] = True  # 업종 제외 낱말(exclude)은 실제 설정 그대로
    (d / "camp.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return d


class NoG2B:
    calls = 0

    def list_services(self, begin, end):
        return []

    def regions(self, bid_no, bid_ord):
        return []


def fetchers():
    return {SOURCE_KSTARTUP: lambda: parse_kstartup(KSTARTUP_PAYLOAD),
            SOURCE_BIZINFO: lambda: parse_bizinfo(BIZINFO_PAYLOAD)}


def test_support_goes_to_db_and_mail_even_without_new_bids(support_config, tmp_path, monkeypatch):
    monkeypatch.setenv("COMPANY_PROFILE", json.dumps({
        "business_type": "개인", "tax_type": "간이", "opened": "2022-11-15", "youth_until": "2027-05-16",
        "region": "부산", "small_business": True, "one_person": True}, ensure_ascii=False))
    sent = []
    monkeypatch.setattr("edu_bid_alert.mailer.MailConfig.from_env",
                        classmethod(lambda cls: MailConfig("me@x.com", "pw", ["me@x.com"])))
    monkeypatch.setattr("edu_bid_alert.mailer.send", lambda cfg, msg: sent.append(msg))
    db = tmp_path / "bids.db"

    out = run_camp(db_path=db, send_mail=True, config_dir=support_config, now=NOW, client=NoG2B(),
                   support_fetchers=fetchers())

    # 새 입찰은 없어도 지원사업이 있으면 메일을 보낸다
    assert out.new == [] and out.mailed and len(sent) == 1
    s = out.support
    assert {x.notice_id: x.verdict for x in s.new} == {
        "KS-170001": CAN,  # 부산 1인 창조기업, 업력 7년미만 칸
        "BI-PBLN_000000000111111": CHECK,  # 부산 소상공인 (업력·대상 칸 없음 → 원문 확인)
    }
    assert s.new[0].notice_id == "KS-170001" and s.new[0].fit  # 낼 수 있음 + ★ 이 맨 위
    assert s.cannot == 2  # 예비창업자만, 경기도만 (지난 공고는 아예 저장 안 함)
    assert "지원사업 2건(낼 수 있음 1)" in sent[0]["Subject"]
    html = sent[0].get_body(("html",)).get_content()
    assert "1인 창조기업 지원센터" in html and "낼 수 있음" in html and "경기도 수출기업" not in html

    conn = sqlite3.connect(db)
    rows = dict(conn.execute("SELECT notice_id, verdict FROM support_notices"))
    assert rows == {"KS-170001": CAN, "KS-170002": CANNOT, "BI-PBLN_000000000111111": CHECK,
                    "BI-PBLN_000000000222222": CANNOT}
    assert conn.execute("SELECT COUNT(*) FROM support_notices WHERE reported_at IS NULL").fetchone()[0] == 0
    conn.close()

    # 다음 날: 같은 공고는 다시 보내지 않는다
    out2 = run_camp(db_path=db, send_mail=True, config_dir=support_config,
                    now=datetime(2026, 12, 6, 2, 23, tzinfo=KST), client=NoG2B(), support_fetchers=fetchers())
    assert out2.support.new == [] and not out2.mailed and len(sent) == 1


def test_support_failure_does_not_stop_bid_mail(support_config, tmp_path):
    def broken():
        raise RuntimeError("K-Startup API 오류: SERVICE_KEY_IS_NOT_REGISTERED_ERROR")

    out = run_camp(db_path=tmp_path / "bids.db", send_mail=False, config_dir=support_config, now=NOW, client=NoG2B(),
                   support_fetchers={SOURCE_KSTARTUP: broken})
    assert out.support.errors and "K-Startup" in out.support.errors[0]


def test_without_profile_everything_is_check(support_config, tmp_path):
    out = run_camp(db_path=tmp_path / "bids.db", send_mail=False, config_dir=support_config, now=NOW, client=NoG2B(),
                   support_fetchers=fetchers())
    assert out.support.profile_missing and {x.verdict for x in out.support.new} == {CHECK}


def test_mail_shows_at_most_limit_and_rest_next_time(support_config, tmp_path, monkeypatch):
    from edu_bid_alert import support

    monkeypatch.setattr(support, "MAIL_LIMIT", 1)
    sent = []
    monkeypatch.setattr("edu_bid_alert.mailer.MailConfig.from_env",
                        classmethod(lambda cls: MailConfig("me@x.com", "pw", ["me@x.com"])))
    monkeypatch.setattr("edu_bid_alert.mailer.send", lambda cfg, msg: sent.append(msg))
    db = tmp_path / "bids.db"
    rows = [Support(notice_id=f"KS-{i}", source=SOURCE_KSTARTUP, title=f"부산 창업 지원 {i}", regions="부산",
                    end=date(2026, 12, 20)) for i in range(3)]
    run_camp(db_path=db, send_mail=True, config_dir=support_config, now=NOW, client=NoG2B(),
             support_fetchers={SOURCE_KSTARTUP: lambda: rows})
    out2 = run_camp(db_path=db, send_mail=True, config_dir=support_config,
                    now=datetime(2026, 12, 6, 2, 23, tzinfo=KST), client=NoG2B(),
                    support_fetchers={SOURCE_KSTARTUP: lambda: rows})
    assert len(sent) == 2 and len(out2.support.new) == 2  # 첫 메일에 1건, 나머지 2건은 다음 메일에


def test_parse_events_with_unknown_field_names():
    """행사정보 API 칸 이름은 아직 공식 문서로 확인 못 함 → 'Nm' 으로 끝나는 칸·날짜 칸으로 읽는다."""
    from edu_bid_alert.support import SOURCE_EVENT

    payload = {"jsonArray": [{"eventInfoId": "EVEN_1", "eventInfoNm": "부산 소상공인 온라인 마케팅 교육",
                              "jrsdInsttNm": "부산경제진흥원", "eventBeginEndDt": "2026-12-10 ~ 2026-12-11",
                              "hashtags": "부산,교육"},
                             {"someId": "X2", "weirdTitleNm": "AI 활용 세미나 (서울)", "endDe": "20261220"}]}
    rows = parse_bizinfo(payload, SOURCE_EVENT, "EV")
    assert [(r.notice_id, r.title, r.regions, r.end) for r in rows] == [
        ("EV-EVEN_1", "부산 소상공인 온라인 마케팅 교육", "부산", date(2026, 12, 11)),
        ("EV-AI 활용 세미나 (서울)", "AI 활용 세미나 (서울)", "서울", date(2026, 12, 20)),
    ]


def test_kstartup_refusal_shows_reason(monkeypatch):
    import requests

    monkeypatch.undo()  # conftest 가 막아 둔 실제 fetch_kstartup 을 쓴다 (접속은 아래 가짜가 받음)

    from edu_bid_alert.support import fetch_kstartup

    class Refusing:
        def get(self, url, params=None):
            resp = requests.Response()
            resp.status_code = 403
            resp._content = b"<html>Forbidden</html>"
            raise requests.HTTPError(response=resp)

    with pytest.raises(RuntimeError) as err:
        fetch_kstartup(Refusing(), "key")
    assert "HTTP 403" in str(err.value) and "1~2시간" in str(err.value)


def test_events_get_their_own_mail_section(support_config, tmp_path, monkeypatch):
    from edu_bid_alert.support import SOURCE_EVENT

    sent = []
    monkeypatch.setattr("edu_bid_alert.mailer.MailConfig.from_env",
                        classmethod(lambda cls: MailConfig("me@x.com", "pw", ["me@x.com"])))
    monkeypatch.setattr("edu_bid_alert.mailer.send", lambda cfg, msg: sent.append(msg))
    events = [Support(notice_id="EV-1", source=SOURCE_EVENT, title="부산 1인 창조기업 마케팅 교육", regions="부산",
                      end=date(2026, 12, 12))]
    run_camp(db_path=tmp_path / "bids.db", send_mail=True, config_dir=support_config, now=NOW, client=NoG2B(),
             support_fetchers={SOURCE_KSTARTUP: lambda: parse_kstartup(KSTARTUP_PAYLOAD), SOURCE_EVENT: lambda: events})
    html = sent[0].get_body(("html",)).get_content()
    assert "참여 가능한 교육·행사 (1)" in html and "지원사업 (" in html
    assert html.index("지원사업 (") < html.index("참여 가능한 교육·행사")


# 12/6 기업마당 실제 응답 첫 줄 (공개 공고 정보, 일부 줄임)
REAL_BIZINFO = {"jsonArray": [
    {"trgetNm": "소상공인", "hashtags": "경영,전남광주,소살공인,전남광주통합특별시,2026,임차소상공인,카드수수료,광산구",
     "pblancNm": "[전남광주] 광산구 2026년 임차 소상공인 카드수수료 지원사업 공고", "pblancId": "PBLN_000000000128272",
     "pblancUrl": "https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId=PBLN_000000000128272",
     "jrsdInsttNm": "전남광주통합특별시", "excInsttNm": "기초자치단체", "pldirSportRealmLclasCodeNm": "경영",
     "reqstBeginEndDe": "2026-03-03 ~ 2026-12-31", "bsnsSumryCn": "<p>소상공인 기본법 …</p>"},
    {"trgetNm": "중소기업", "pblancNm": "2026년 2차 해외 온라인 플랫폼 판로지원 사업 참여 소상공인 통합 공고",
     "pblancId": "PBLN_2", "hashtags": "강원,경기,경남,경북,광주,대구,대전,부산,서울,세종,울산,인천,전남,전북,제주,충남,충북",
     "reqstBeginEndDe": "2026-11-20 ~ 2026-12-08", "pldirSportRealmLclasCodeNm": "내수"},
]}
REAL_EVENT = {"jsonArray": [
    {"orginlUrlAdres": "https://www.ggic.kr/pages/community/?category=notice", "hashtags": "인력,경북,중소기업,교육,AI",
     "nttNm": "[경북] 근로자 평생학습 비학위과정 AI를 활용한 디지털 리터러시 실무 역량 강화", "registDe": "20261204",
     "eventBeginEndDe": "20261208 ~ 20261208", "rceptPd": "~ 2026-12-07", "pldirSportRealmLclasCodeNm": "인력",
     "areaNm": "경북", "eventInfoTyNm": "교육", "originEngnNm": "경북경산산학융합원",
     "eventInfoId": "EVEN_000000000069952", "bizinfoUrl": "/web/lay1/bbs/S1T122C127/AX/210/view.do?eventInfoId=EVEN_000000000069952"},
]}


def test_real_bizinfo_fields():
    from edu_bid_alert.support import SOURCE_EVENT

    a, b = parse_bizinfo(REAL_BIZINFO)
    assert (a.notice_id, a.regions, a.end, a.category) == ("BI-PBLN_000000000128272", "광주,전남", date(2026, 12, 31), "경영")
    assert a.url.endswith("PBLN_000000000128272") and a.org == "전남광주통합특별시"
    assert b.regions == "전국"  # 해시태그에 17개 시·도가 다 있으면 전국
    assert judge(Notice(title=b.title, regions=b.regions), PROFILE, TODAY)[1][0] == "지역 맞음"
    (e,) = parse_bizinfo(REAL_EVENT, SOURCE_EVENT, "EV")
    assert (e.notice_id, e.regions, e.end, e.org) == ("EV-EVEN_000000000069952", "경북", date(2026, 12, 7),
                                                      "경북경산산학융합원")  # 마감은 접수기간(rceptPd) 끝
    assert e.category == "교육 · 인력" and e.url.startswith("https://www.bizinfo.go.kr/web/")


def test_unrelated_industries_are_left_out(support_config, tmp_path):
    rows = [Support(notice_id="BI-1", source=SOURCE_BIZINFO, title="[부산] 강서구 2027년 청년어촌정착지원 신청 공고",
                    regions="부산", end=date(2026, 12, 14)),
            Support(notice_id="BI-2", source=SOURCE_BIZINFO, title="[부산] 소상공인 에너지바우처 지급 시행 공고",
                    regions="부산", end=date(2026, 12, 15)),
            Support(notice_id="BI-3", source=SOURCE_BIZINFO, title="2026년 4차 소상공인 온라인 홍보 지원사업 참여기업 모집",
                    regions="전국", end=date(2026, 12, 10))]
    out = run_camp(db_path=tmp_path / "bids.db", send_mail=False, config_dir=support_config, now=NOW, client=NoG2B(),
                   support_fetchers={SOURCE_BIZINFO: lambda: rows})
    assert {s.notice_id for s in out.support.new} == {"BI-2", "BI-3"}  # 어촌은 업종 무관으로 빠짐
    assert [s.fit for s in out.support.new if s.notice_id == "BI-3"] == [True]  # '온라인' → ★
    assert out.support.cannot == 1


def test_once_daily_holds_second_mail_until_next_morning(support_config, tmp_path, monkeypatch):
    """하루 한 통: 아침에 보냈으면 그날 뒤 실행(예비)은 모으기만, 새 공고는 다음 날 아침 메일로."""
    sent = []
    monkeypatch.setattr("edu_bid_alert.mailer.MailConfig.from_env",
                        classmethod(lambda cls: MailConfig("me@x.com", "pw", ["me@x.com"])))
    monkeypatch.setattr("edu_bid_alert.mailer.send", lambda cfg, msg: sent.append(msg))
    db = tmp_path / "bids.db"
    first = [Support(notice_id="BI-1", source=SOURCE_BIZINFO, title="부산 창업 교육 지원", regions="부산",
                     end=date(2026, 12, 20))]
    later = first + [Support(notice_id="BI-2", source=SOURCE_BIZINFO, title="부산 1인 창조기업 교육", regions="부산",
                             end=date(2026, 12, 21))]
    run = lambda now, rows: run_camp(db_path=db, send_mail=True, config_dir=support_config, now=now, client=NoG2B(),
                                     support_fetchers={SOURCE_BIZINFO: lambda: rows}, once_daily=True)
    run(datetime(2026, 12, 7, 2, 23, tzinfo=KST), first)  # 월 02:23 아침 메일
    out = run(datetime(2026, 12, 7, 5, 23, tzinfo=KST), later)  # 같은 날 05:23 예비: 새 공고가 있어도 안 보냄
    assert len(sent) == 1 and out.held and not out.mailed
    out = run(datetime(2026, 12, 8, 2, 23, tzinfo=KST), later)  # 다음 날 아침에 넣어 보냄
    assert len(sent) == 2 and [s.notice_id for s in out.support.new] == ["BI-2"]


def test_report_mail_looks_like_gangsaitda_daily_report(support_config, tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr("edu_bid_alert.mailer.MailConfig.from_env",
                        classmethod(lambda cls: MailConfig("me@x.com", "pw", ["me@x.com"])))
    monkeypatch.setattr("edu_bid_alert.mailer.send", lambda cfg, msg: sent.append(msg))
    run_camp(db_path=tmp_path / "bids.db", send_mail=True, config_dir=support_config, now=NOW, client=NoG2B(),
             support_fetchers=fetchers())
    html = sent[0].get_body(("html",)).get_content()
    for part in ("DAILY REPORT", "교육 입찰·지원사업 데일리 리포트", "2026년 12월 5일 (토)", "★ 바로지원", "지원사업·교육",
                 "3일 안 마감", "🎯 지원사업 (", "🔎 수집 현황", "오늘의 메모", "#e76310", "#173072"):
        assert part in html, part
