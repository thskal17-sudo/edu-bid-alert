"""우리 회사가 낼 수 있는 공고인지 판정 (지원사업·입찰 공통).

회사 정보는 공개 저장소에 두지 않고 환경변수 COMPANY_PROFILE(GitHub Secret)에 JSON 으로 둔다.
    {
      "business_type": "개인",          # 개인 / 법인
      "tax_type": "간이",                # 간이 / 일반 (간이면 큰 계약에 '과세 유형 확인' 메모)
      "opened": "2022-11-15",            # 개업일 → 업력
      "youth_until": "2027-05-16",       # 대표가 만 39세 이하인 마지막 날 (청년 공고)
      "region": "부산", "district": "북구",
      "small_business": true,            # 소상공인 확인서 있음
      "small_business_until": "",        # 확인서 끝나는 날 (알면)
      "one_person": true,                # 1인 사업자
      "industries": ["교육서비스업", "정보통신업", "경영 컨설팅업", ...]
    }
없으면 판정하지 않는다 (모두 '확인 필요').

판정
    못 냄       지역·업력·나이·대상(학생·예비창업자·법인만 등)이 분명히 맞지 않음
    낼 수 있음  지역이 맞고(부산 또는 전국), 업력 칸이 있고 맞으며, 나이·대상도 맞거나 따로 제한이 없음
    확인 필요   지역·업력 정보가 없어 원문을 봐야 함 (기업마당 공고 대부분)
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import date

CAN = "낼 수 있음"
CHECK = "확인 필요"
CANNOT = "못 냄"
VERDICTS = (CAN, CHECK, CANNOT)

SIDO = {
    "서울": "서울", "부산": "부산", "대구": "대구", "인천": "인천", "광주": "광주", "대전": "대전", "울산": "울산",
    "세종": "세종", "경기": "경기", "강원": "강원", "충북": "충북", "충청북도": "충북", "충남": "충남", "충청남도": "충남",
    "전북": "전북", "전라북도": "전북", "전북특별자치도": "전북", "전남": "전남", "전라남도": "전남",
    "경북": "경북", "경상북도": "경북", "경남": "경남", "경상남도": "경남", "제주": "제주",
}
# 우리 회사와 잘 맞는 지원사업 (메일에서 ★ 표시, 제목에 있을 때만).
# 12/6 첫 시험에서 '청년·창업·소상공인'까지 넣으니 거의 모든 공고에 ★ 가 붙어 뺐다.
FIT_WORDS = ("1인", "창조기업", "플랫폼", "온라인", "디지털 전환", "교육", "강사", "콘텐츠", "지식서비스", "진로",
             "에듀", "AI 활용", "마케팅")


@dataclass
class Profile:
    business_type: str = ""
    tax_type: str = ""
    opened: date | None = None
    youth_until: date | None = None
    region: str = ""
    district: str = ""
    small_business: bool = False
    small_business_until: date | None = None
    one_person: bool = False
    industries: list[str] = field(default_factory=list)

    def years(self, today: date) -> float | None:
        return None if self.opened is None else (today - self.opened).days / 365.25

    def is_youth(self, today: date) -> bool | None:
        return None if self.youth_until is None else today <= self.youth_until


def _d(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def load_profile(raw: str | None = None) -> Profile | None:
    raw = os.environ.get("COMPANY_PROFILE", "") if raw is None else raw
    if not raw.strip():
        return None
    data = json.loads(raw)
    return Profile(
        business_type=str(data.get("business_type") or ""),
        tax_type=str(data.get("tax_type") or ""),
        opened=_d(data.get("opened")),
        youth_until=_d(data.get("youth_until")),
        region=str(data.get("region") or ""),
        district=str(data.get("district") or ""),
        small_business=bool(data.get("small_business")),
        small_business_until=_d(data.get("small_business_until")),
        one_person=bool(data.get("one_person")),
        industries=[str(x) for x in (data.get("industries") or [])],
    )


@dataclass
class Notice:
    """판정에 쓰는 공고 정보 (모르면 빈칸)."""
    title: str
    regions: str = ""  # 지원 지역 (예: '부산', '전국', '서울,경기')
    target: str = ""  # 신청 대상 (예: '일반기업,1인 창조기업', '대학생')
    target_detail: str = ""  # 대상 설명 글
    years: str = ""  # 업력 (예: '1년미만,2년미만,3년미만')
    ages: str = ""  # 대상 연령 (예: '만 20세 이상 ~ 만 39세 이하')


def _sidos(text: str) -> set[str]:
    return {v for k, v in SIDO.items() if k in (text or "")}


def judge(n: Notice, p: Profile | None, today: date) -> tuple[str, list[str], bool]:
    """(판정, 이유들, 우리와 잘 맞음)."""
    text = " ".join([n.title, n.target, n.target_detail])
    fit = any(w in n.title for w in FIT_WORDS)
    if p is None:
        return CHECK, ["회사 정보(COMPANY_PROFILE) 없음"], fit
    why: list[str] = []
    bad: list[str] = []

    # 지역: '전국' 이거나 우리 시·도가 있으면 됨. 다른 시·도만 있으면 못 냄
    region_text = n.regions or ""
    sidos = _sidos(region_text) | (_sidos(n.title) if not region_text else set())
    if "전국" in region_text or len(sidos) >= 10 or (p.region and p.region in sidos):
        why.append("지역 맞음")
    elif sidos:
        bad.append(f"지역 {'·'.join(sorted(sidos))} 한정")
    else:
        why.append("지역 확인 필요")

    # 업력: 'N년미만' 칸 중 우리 업력보다 큰 것이 하나라도 있으면 됨
    years = p.years(today)
    if n.years and years is not None:
        buckets = [int(x) for x in re.findall(r"(\d+)\s*년\s*미만", n.years)]
        over = re.search(r"(\d+)\s*년\s*이상", n.years)
        if any(b > years for b in buckets) or (over and years >= int(over.group(1))):
            why.append(f"업력 {years:.0f}년 맞음")
        elif buckets or "예비" in n.years:
            bad.append(f"업력 제한 ({n.years})")

    # 나이 (대표): 청년(만 39세 이하) 칸이 있는지
    youth = p.is_youth(today)
    if n.ages and youth is not None:
        ok = ("39세 이하" in n.ages) if youth else ("40세 이상" in n.ages)
        if ok:
            why.append("나이 맞음")
        elif re.search(r"\d+\s*세", n.ages):
            bad.append(f"나이 제한 ({n.ages})")

    # 대상: 학생·예비창업자만, 법인만이면 못 냄
    target = f"{n.target} {n.target_detail}"
    business_words = ("기업", "사업자", "소상공인", "창조기업", "일반인", "중소", "스타트업", "창업자")
    if n.target and not any(w in n.target for w in business_words):
        if re.search(r"대학생|청소년|학생|예비창업", n.target):
            bad.append(f"대상 {n.target}")
    if p.business_type == "개인" and "법인" in target and "개인" not in target:
        bad.append("법인만")
    if p.small_business and "소상공인" in text:
        why.append("소상공인 해당")
    if p.one_person and re.search(r"1인\s*(창조|기업)", text):
        why.append("1인 창조기업 해당")

    if bad:
        return CANNOT, bad, fit
    # 지역이나 업력 칸이 없으면(기업마당 공고 대부분) 원문을 봐야 한다
    unknown = not n.regions or not n.years
    return (CHECK if unknown or "지역 확인 필요" in why else CAN), why, fit
