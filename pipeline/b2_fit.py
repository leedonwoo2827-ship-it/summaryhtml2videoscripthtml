# -*- coding: utf-8 -*-
"""B2 줄 맞추기 — **결정론. 돈이 안 든다. 여기서 장이 확정된다.**

자매 앱(`book2summaryhtml`)에서 이 자리는 `b3-write` 였다. 장마다 화면에 뜰 줄을
모델이 **새로 썼고**, 그것이 파이프라인에서 가장 비싼 단계였다(회당 $2.26).

여기서는 모델을 부르지 않는다. 이유 둘:

1. **몸통이 이미 있다.** 입력은 사람이 아홉 회차 모의고사를 풀어 가며 다듬은
   해설이다. 화면에 뜰 줄로 이미 짧게 끊겨 있고(장당 평균 3~4줄), 문번 배지로
   근거까지 달려 있다. 다시 쓸 이유가 없다.
2. **다시 쓰면 잃는다.** 검증된 문구를 모델이 손대면 「특이도 = TN ÷ (TN + FP)」가
   조용히 「TN ÷ (TN + FN)」이 될 수 있다. 그 종류의 잘못은 원고를 봐도 안 보이고
   시험을 틀린 뒤에 보인다. **바꿀 이유가 없는 글은 안 바꾼다.**

그래서 하는 일은 셋뿐이고, 전부 셈으로 판정할 수 있는 것이다.

    1. 리드 세우기      첫 줄을 <p> 로 올려 그 장이 무엇인지 한 줄로 먼저 읽히게
    2. 줄 예산 맞추기   한 판 6줄. 넘치는 장은 h3 를 하나 더 만들어 나눈다
    3. 정리             빈 블록·중복 공백

★ **자르지 않는다. 나눈다.** 자매 앱이 한때 넘치는 줄을 잘랐고 그것을 틀린 태도로
  정리해 두었다 — 지워진 줄은 되찾을 수 없고, 원고는 멀쩡해 보이고, 빠진 것은
  교재와 나란히 놓고 세어야 보인다. 여기서는 장을 쪼갠다(`…-03` → `…-03b`).

★ **이 단계가 대본(b3)보다 앞에 있다.** 거꾸로 두었다가 마른 실행에서
  「data-say 88/95장」이 나왔다 — 쪼개서 생긴 일곱 장에 대본이 없었고, 그 장은
  발표 쇼케이스에서 **저쪽이 지은 짧은 내레이션**을 읽는다. 우리가 쓴 글을 읽히려고
  만든 앱에서 그것이 새어 나가면 안 된다. 쪼개기가 공짜이므로 먼저 한다.

  그래서 이 단계의 산출물이 곧 **목차**다(`registry.outline_of()` 가 이것을 읽는다).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from core import qdoc, workspace as ws
from pipeline.registry import STAGES, cached_data, write_cache

# 한 판이 944 × 507px 안에 들어가는 줄 수. 규약값이다.
MAX_LINES = 6
# 시각물(표 또는 그림)이 한 줄을 먹는다. 그래서 **글은 다섯 줄까지**다.
# ★ 이 앱에서는 시각물이 선택이 아니라 필수(2026-08-20 지시)라, 아직 그림이 없는
#   장도 **한 줄을 미리 비워 둔다.** 안 비워 두면 b4 가 그림을 그려 넣는 순간
#   멀쩡했던 장이 일곱 줄이 되고, 그때는 b7 이 잡아도 고칠 자리가 여기다.
VISUAL_LINES = 1
# 리드로 올릴 만한 첫 줄의 길이 상한. 이보다 길면 화면에서 두 줄로 감겨서
# 「한 줄 요약」이 아니게 된다(16px · 944px 폭에서 대략 이 언저리다).
LEAD_MAX_CHARS = 90
# 리드를 세울 최소 줄 수. 두 줄짜리 장에서 하나를 올리면 남는 것이 하나뿐이다.
LEAD_MIN_LI = 3


def lines_of(blocks: List[Dict[str, Any]]) -> int:
    return sum(qdoc.block_lines(b) for b in blocks)


def promote_lead(blocks: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], bool]:
    """첫 `<li>` 를 리드 `<p>` 로 올린다.

    원고 CSS(`render/manuscript.py::DOC_CSS`)에 이 규칙이 있다:

        .doc > p:first-child { font-weight: 700; color: #1F4E79; }

    장의 첫 요소가 `<p>` 이면 굵은 파랑으로 세워져 「이 장은 무엇인가」가 한 줄로
    먼저 읽힌다. **마크업을 바꾸지 않고 자리로만 고르는** 규칙이라, 여기서 첫
    `<li>` 를 `<p>` 로 바꿔 주기만 하면 된다. 줄 수는 그대로다(1줄 → 1줄).

    ★ 입력 파일 넷 중 둘(1·3과목)은 리드 `<p>` 가 거의 없다(88장 중 11장, 110장 중
      24장). 그 파일들은 첫 `<li>` 가 사실상 정의문이라 올려도 뜻이 안 변한다.
      2·4과목은 이미 장마다 리드가 있어서 이 함수가 아무것도 안 한다.
    """
    if not blocks or blocks[0]["kind"] != "li":
        return blocks, False
    if sum(1 for b in blocks if b["kind"] == "li") < LEAD_MIN_LI:
        return blocks, False
    first = blocks[0]
    if len(qdoc.text_of(first["html"])) > LEAD_MAX_CHARS:
        return blocks, False
    # 「예:」로 시작하는 줄은 리드가 아니다 — 예시가 정의보다 먼저 오면 안 읽힌다.
    if first.get("example"):
        return blocks, False
    return [{"kind": "p", "html": first["html"]}] + blocks[1:], True


def _parts(blocks: List[Dict[str, Any]], budget: int) -> List[List[Dict[str, Any]]]:
    """블록을 예산 안쪽 덩이 여럿으로. **고르게 나눈다.**

    ★ 앞에서부터 예산이 찰 때까지 담으면 꼬리가 한 줄만 남는다 — 여섯 줄짜리 장이
      5줄 + 1줄이 되고, 그 한 줄짜리 장은 27px 짜리 빈 화면이 된다(마른 실행에서
      실제로 나왔다). 필요한 덩이 수를 먼저 세고, **그 수로 고르게 퍼뜨린다**:
      6줄 → 3+3, 8줄 → 4+4, 11줄 → 4+4+3.
    """
    total = lines_of(blocks)
    if total <= budget:
        return [blocks]
    n = -(-total // budget)                      # 올림 나눗셈
    per = -(-total // n)                         # 덩이마다 이만큼 목표

    out: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    used = 0
    for b in blocks:
        k = qdoc.block_lines(b)
        # 남은 덩이 수를 지켜야 한다 — 마지막 덩이에 다 밀어 넣으면 다시 넘친다.
        if cur and used + k > per and len(out) < n - 1:
            out.append(cur)
            cur, used = [], 0
        cur.append(b)
        used += k
    if cur:
        out.append(cur)
    return out


def split_slide(slide: Dict[str, Any], budget: int) -> List[Dict[str, Any]]:
    """넘치는 장을 여러 장으로. 이름표는 `…-03` → `…-03b` → `…-03c`.

    ★ **표는 쪼개지 않는다.** 표 하나가 예산을 넘으면(머리행까지 일곱 행짜리) 그
      표만 한 장에 세운다 — 행을 나누면 머리행이 없는 반쪽 표가 생긴다. 그래서
      쪼갠 뒤에도 예산을 넘는 장이 남을 수 있고, 그것은 로그로 알린다.
    ★ 나눈 장은 **제목을 물려받는다.** 「(이어서)」를 붙이지 않는다: 발표 쇼케이스가
      제목을 자기 CSS 로 다시 그리는데, 거기에 우리 군더더기가 섞이면 화면에 그대로
      뜬다. 대신 `part`/`parts` 를 실어 보내 **대본 쓰는 쪽(b3)이 알게** 한다.
    """
    parts = _parts(slide["blocks"], budget)
    if len(parts) == 1:
        return [{**slide, "blocks": parts[0]}]

    out: List[Dict[str, Any]] = []
    for i, part in enumerate(parts):
        one = dict(slide)
        one["blocks"] = part
        one["part"] = i + 1
        one["parts"] = len(parts)
        if i:
            one["data_id"] = f"{slide['data_id']}{chr(ord('b') + i - 1)}"
            one["from"] = slide["data_id"]
            # 원문 그림은 첫 장 몫이다. 뒤 장은 b4 가 새로 그린다.
            one["svg"] = ""
            # 문번 배지도 첫 장에만 — 같은 배지가 두 번 뜨면 근거가 두 배로 보인다.
            one["refs"] = []
            one["n"] = 0
        out.append(one)
    return out


def run(job, pid: int, slug: str, project: Dict[str, Any], *, force: bool = False):
    stage = STAGES["b2-fit"]
    src = cached_data(pid, slug, "b1-html") or {}
    raw: List[Dict[str, Any]] = [dict(s) for s in (src.get("slides") or [])]
    groups: List[Dict[str, Any]] = list(src.get("groups") or [])
    if not raw:
        raise RuntimeError("글 읽기(b1-html)를 먼저 돌리세요")

    budget = MAX_LINES - VISUAL_LINES
    slides: List[Dict[str, Any]] = []
    n_lead = 0
    n_split = 0
    empty: List[str] = []
    wide: List[str] = []

    for s in raw:
        blocks = [dict(b) for b in (s.get("blocks") or [])
                  if (b.get("html") or "").strip()]
        for b in blocks:
            b["html"] = re.sub(r"\s+", " ", b["html"]).strip()
        if not blocks:
            empty.append(s["data_id"])

        blocks, moved = promote_lead(blocks)
        n_lead += 1 if moved else 0

        pieces = split_slide({**s, "blocks": blocks}, budget)
        n_split += len(pieces) - 1
        for piece in pieces:
            # 표 하나가 예산을 넘는 장 — 쪼갤 수 없으니 알리고 그대로 둔다.
            if lines_of(piece["blocks"]) > budget:
                wide.append(piece["data_id"])
            slides.append(piece)

    title = project.get("title") or src.get("title") or slug
    doc = {"title": title, "groups": groups, "slides": slides}
    # ★ 목차를 파일로도 낸다 — 사람이 열어 보고 손편집의 근거로 삼는 자리다.
    #   손편집은 `outline.overrides.json` 에 따로 쌓인다(이 파일을 고쳐도 안 읽는다).
    ws.write_json(ws.outline_path(pid, slug, create=True), doc)

    lines = {s["data_id"]: lines_of(s["blocks"]) + VISUAL_LINES for s in slides}
    dist = {n: sum(1 for x in lines.values() if x == n)
            for n in sorted(set(lines.values()))}
    warn: List[str] = []
    if empty:
        warn.append(f"몸통이 빈 장 {len(empty)}개: {', '.join(empty[:6])}")
    if wide:
        warn.append(f"표 하나가 예산을 넘어 못 나눈 장 {len(wide)}개: "
                    f"{', '.join(wide[:6])} — 원문에서 표의 행을 줄이세요")

    job.add_log(f"장 {len(raw)}개 → {len(slides)}개 (쪼갠 장 {n_split}개) · "
                f"리드로 올린 줄 {n_lead}개")
    job.add_log(f"줄 예산 {budget}줄 + 시각물 1줄 = {MAX_LINES}줄. "
                + " · ".join(f"{n}줄 {c}장" for n, c in dist.items()))
    job.add_log(f"목차: {ws.outline_path(pid, slug)}")
    for w in warn:
        job.add_log(w)

    return write_cache(pid, slug, "b2-fit",
                       input_hash=stage.input_hash(pid, slug, project),
                       data={**doc, "split": n_split, "lead": n_lead,
                             "lines": lines, "empty": empty, "wide": wide,
                             "budget": budget},
                       code_version=stage.code_version,
                       status="degraded" if warn else "ok", warnings=warn)


STAGES["b2-fit"].run = run
