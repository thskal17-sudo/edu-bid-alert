import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def fixture_bytes():
    def read(name: str) -> bytes:
        return (FIXTURES / name).read_bytes()

    return read


class _NoS2B:
    """테스트 중에는 S2B 에 실제로 접속하지 않는다 (목록 0건)."""

    def __init__(self, *args, **kwargs):
        self.calls = 0

    def list_page(self, region, start, end, page):
        return [], 1

    def detail(self, code, kind):
        raise AssertionError("상세 조회가 일어나면 안 됨")


@pytest.fixture(autouse=True)
def _offline_s2b(monkeypatch):
    from edu_bid_alert import s2b

    monkeypatch.setattr(s2b, "S2BClient", _NoS2B)


class _NoAgency:
    """테스트 중에는 기관 게시판에 실제로 접속하지 않는다 (관계없는 글 한 줄만 있는 목록)."""

    EMPTY = ("<table><tr><th>번호</th><th>제목</th><th>등록일</th></tr>"
             "<tr><td>1</td><td><a href='/view?no=1'>홈페이지 점검 안내</a></td><td>2020-01-01</td></tr></table>")

    def __init__(self, *args, **kwargs):
        self.calls = 0

    EMPTY_JSON = ('{"status":"success","data":{"result":[{"rtitle":"청사 시설 점검","pname":"시험공사",'
                  '"bidInfoEndDt":"2020.01.10","bdate":"2020.01.01","seq":1}],"page":{"totalPage":1}}}')

    def get(self, url, encoding=""):
        return (self.EMPTY_JSON if ".json" in url else self.EMPTY), url


@pytest.fixture(autouse=True)
def _offline_agency(monkeypatch):
    from edu_bid_alert import agency

    monkeypatch.setattr(agency, "AgencyClient", _NoAgency)


@pytest.fixture(autouse=True)
def _offline_support(monkeypatch):
    """테스트 중에는 K-Startup·기업마당에 실제로 접속하지 않는다 (시험은 fetchers 로 자료를 넣는다)."""
    from edu_bid_alert import support

    monkeypatch.delenv("COMPANY_PROFILE", raising=False)
    monkeypatch.delenv("BIZINFO_API_KEY", raising=False)
    monkeypatch.setattr(support, "fetch_kstartup", lambda *a, **k: [])
    monkeypatch.setattr(support, "fetch_bizinfo", lambda *a, **k: [])
    monkeypatch.setattr(support, "fetch_bizinfo_events", lambda *a, **k: [])
    monkeypatch.delenv("BIZINFO_EVENT_API_KEY", raising=False)
