# -*- coding: utf-8 -*-
"""분량 — **재기만 한다. 판정하지 않는다.**

이 앱은 자매 앱(`book2summaryhtml`)에서 갈라져 나왔다. 저쪽은 단행본 한 장(章)으로
15·30·60분짜리 강의를 만드는 것이 목적이라, **목표 길이를 정하고 거기서 거꾸로**
장 수와 장당 말 길이를 뽑았다(`plan()` · `options()` · `verdict()`).

여기는 다르다. 입력이 **문제집 해설요약**이고, 장 나누기는 이미 원문의 `h3` 가 해
놓았다. 개념이 422개면 슬라이드가 422장이고, 그만큼 말하면 그만큼 길어진다. 길이를
목표로 걸면 두 가지 중 하나가 반드시 일어난다:

  - 목표가 짧으면 → 개념을 버려야 한다. 시험 범위를 버리는 것이다.
  - 목표가 길면  → 할 말이 없는 장에 말을 채워야 한다. 물을 붓는 것이다.

둘 다 이 교재에서는 손해다. 그래서 **목표를 안 건다.**

★ 그래도 길이는 **잰다.** 「89장 · 24,300자 · 약 74분」 은 사실이고, 사람이 영상을
  몇 편으로 끊을지 정할 때 필요한 숫자다. 「짧다」는 판정이라 안 한다. 그 구별이
  이 파일에 남은 것과 사라진 것을 가른다.

★ 재는 방법은 **한 곳에만 둔다.** 어디서는 공백을 세고 어디서는 안 세면 같은 원고가
  화면마다 다른 길이로 보인다. `render/manuscript.py::count_say` 가 이것과 같은
  셈법이어야 하는 이유다.
"""
from __future__ import annotations

import re

# 자/분. **330 = 5.5자/초.** 영상을 만드는 쪽이 알려 준 값이다:
#
#     분 = 공백 뺀 글자 수 ÷ 5.5 ÷ 60
#
# 계측 기준은 voicewright F2 실측 5.47자/초다
# (`260812-summary-shocase/docs/02-원고-보내실-때.md`).
#
# ★ 이 값은 **목표가 아니라 환산율**이다. 글자 수를 분으로 바꿔 보여 줄 때만 쓴다.
CHARS_PER_MIN = 330


def count(text: str) -> int:
    """공백을 뺀 글자 수."""
    return len(re.sub(r"\s+", "", text or ""))


def count_all(texts) -> int:
    return sum(count(t) for t in texts if t)


def minutes_of(say_chars: int) -> float:
    return round((say_chars or 0) / CHARS_PER_MIN, 1)


def clock(say_chars: int) -> str:
    """「74분 12초」. 사람이 영상 재생시간과 나란히 놓고 보는 값이라 초까지 적는다."""
    total = int(round((say_chars or 0) / CHARS_PER_MIN * 60))
    return f"{total // 60}분 {total % 60:02d}초"
