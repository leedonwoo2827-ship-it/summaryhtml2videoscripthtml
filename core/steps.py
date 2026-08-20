# -*- coding: utf-8 -*-
"""순서 번호 — **이 표가 유일한 출처다.**

구조는 `260812-summary-shocase/core/steps.py` 그대로다. 거기서 얻은 규칙:
자리마다 이름이 조금씩 달라도 **번호가 둘을 잇는다.** 다음 숫자를 누르면 된다.

★ 번호는 실행 순서(registry.ORDER)가 아니라 **사람이 누르는 순서**다.
  여기서는 둘이 거의 같지만, 같아 보인다고 registry 를 직접 읽지 않는다 —
  나중에 순서가 갈릴 때 화면이 조용히 틀린 번호를 보여 주게 된다.
★ 이름은 **단계 라벨의 낱말을 그대로** 쓴다.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

STEPS: List[Dict[str, Any]] = [
    {"n": 1, "name": "글 읽기",
     "tip": "해설요약 HTML 의 h2·h3 를 읽어 옵니다. 돈은 안 듭니다",
     "keys": ["b1-html"]},
    {"n": 2, "name": "줄 맞추기",
     "tip": "한 판 여섯 줄에 맞춥니다. 넘치는 장은 나눕니다. 돈은 안 듭니다",
     "keys": ["b2-fit"]},
    {"n": 3, "name": "대본과 그림",
     "tip": "장마다 말할 글을 쓰고, 표나 그림을 하나씩 채웁니다",
     "keys": ["b3-say", "b4-figure"]},
    {"n": 4, "name": "마무리 — 조립하고 재기",
     "tip": "원고 한 파일로 묶고 944×507 을 실제로 잽니다. 돈은 안 듭니다",
     "keys": ["b6-assemble", "b7-check"]},
]

BY_KEY: Dict[str, Dict[str, Any]] = {}
for _s in STEPS:
    for _k in _s["keys"]:
        BY_KEY[_k] = _s

# 손으로 고친 것은 순서에 없다 — 아무 때나 일어난다. 다만 **어느 단계보다 앞이냐**
# 는 정해야 낡음을 판정할 수 있다. 목차·몸통을 손보는 일이므로 마무리(4) 앞이다.
HAND_BEFORE = 4


def of(key: Optional[str]) -> Optional[Dict[str, Any]]:
    """스테이지 키(또는 산출물 파일 이름) → 그 단계. 모르면 None."""
    if not key:
        return None
    hit = BY_KEY.get(key)
    if hit:
        return hit
    s = str(key).lower()
    # 산출물 파일은 전부 마무리 단계가 쓴다(원고·대본은 b6, 실측은 b7).
    if s.endswith(".html") or s.endswith(".json") or s.endswith(".txt"):
        return BY_KEY["b6-assemble"]
    return None


def n_of(key: Optional[str]) -> Optional[int]:
    st = of(key)
    return st["n"] if st else None
