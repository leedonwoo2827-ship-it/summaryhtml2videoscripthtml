# -*- coding: utf-8 -*-
"""B4 그림 — **장마다 하나씩. 선택이 아니다.**

2026-08-20 지시: **「슬라이드 한 장마다 SVG 나 표가 필수인 원칙을 따라야 해요.」**

그래서 이 단계는 「그림을 붙일 만한 장에 붙이는」 일이 아니라 **모든 장의 시각물을
채우는** 일이다. 순서는 이렇다.

    원문에 그림이 이미 있는 장   그것을 쓴다 (b1 이 뽑아 둔 5개)
    원문에 표가 이미 있는 장     표가 그 자리를 맡는다 (22장)
    나머지 전부                  여기서 만든다

★ 만드는 것이 **둘**이다 — 도식(`svg`)과 표(`table`). 자매 앱은 SVG 만 만들었는데,
  이 교재에는 견줄 것도 순서도 없는 **순수 정의** 장이 많다(「완전성 지표」·「유일성
  지표」). 그런 장에 억지로 도식을 그리면 상자 하나에 낱말 하나가 들어간 그림이
  나온다 — 아무것도 안 보이게 하는 그림이다. 그때는 **구분/내용 두 칸 표**가 더
  읽힌다. 무엇을 그릴지는 b3 이 정해 둔 `kind` 가 고른다:

      대조 · 절차 · 층위 · 관계 · 인과   →  도식(svg)
      정의                               →  표(table), 그릴 관계가 보이면 도식

★ 그림은 **여섯 장씩** 묶어 부른다. SVG 는 출력이 길어서(한 장에 700~1,500자) 여덟
  장을 묶으면 뒤쪽 그림의 좌표가 뭉개진다 — 상자가 겹치거나 viewBox 를 벗어난다.
  b3 보다 묶음을 작게 두는 이유가 이것이다.

★ 나온 SVG 는 **파싱해서 검사한다.** 뚫린 태그, 바깥 파일 참조, 세로로 긴 viewBox
  는 여기서 버린다. 원고에 들어간 뒤에는 브라우저가 조용히 삼켜서, 사람이 발표
  중에야 그림이 없다는 것을 안다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree as ET

from core import config, qdoc, workspace as ws
from llm.claude_provider import ClaudeProvider
from pipeline.registry import STAGES, cached_data, outline_of, write_cache

BATCH = 6
# 원고 CSS 는 `svg{max-height:240px; width:auto}` 다. 세로로 긴 그림은 **잘리는 게
# 아니라 통째로 작아진다** — 높이 240 에 맞춰 줄면서 폭도 같이 줄어, 944px 짜리 판
# 한가운데 손바닥만 한 그림이 앉고 글자는 못 읽는다. 그래서 비율에서 막는다.
# 520×220 이 0.42 다. 0.55 는 520×286 — 여기부터 눈에 띄게 작아진다.
MAX_H_RATIO = 0.55
# 표로 채울 때의 행 상한. 머리행 + 본문 4행 = 5줄이고, 시각물 예산이 그만큼이다
# (b3 가 글을 5줄로 맞췄으니 표만 있는 장이 아니면 이만큼 못 쓴다 — b3 가 이미
# 나눠 두었으므로 여기서는 상한만 지킨다).
MAX_TABLE_ROWS = 6

_ALLOWED = {"svg", "g", "defs", "marker", "rect", "circle", "ellipse", "line",
            "polyline", "polygon", "path", "text", "tspan", "title", "desc"}
_EXTERNAL = re.compile(r"<image\b|@import|url\s*\(\s*['\"]?https?:|<style\b", re.I)
_VIEWBOX = re.compile(r'viewBox\s*=\s*"([-\d.\s]+)"')
_TABLE_OK = re.compile(r"^<table\b", re.I)

SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "figures": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "data_id": {"type": "string"},
                    # ★ 둘 중 **하나만** 채운다. 스키마로 강제할 수 없어서(oneOf 를
                    #   쓰면 모델이 자주 헤맨다) 코드가 판정한다: 둘 다 오면 svg 를
                    #   쓰고, 둘 다 비면 경고로 남긴다.
                    "svg": {"type": "string"},
                    "table": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["data_id", "svg", "table", "why"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["figures"],
    "additionalProperties": False,
}


def check_svg(svg: str) -> tuple[Optional[str], str]:
    """(쓸 수 있는 SVG, 못 쓰는 이유). 둘 중 하나는 빈 값이다."""
    s = (svg or "").strip()
    if not s.startswith("<svg"):
        return None, "svg 태그로 시작하지 않습니다"
    if _EXTERNAL.search(s):
        return None, "바깥 파일이나 style 블록을 씁니다"

    m = _VIEWBOX.search(s)
    if not m:
        return None, "viewBox 가 없습니다"
    try:
        _, _, w, h = (float(x) for x in m.group(1).split())
    except ValueError:
        return None, f"viewBox 를 못 읽었습니다: {m.group(1)}"
    if w <= 0 or h <= 0:
        return None, "viewBox 의 크기가 0 입니다"
    if h / w > MAX_H_RATIO:
        return None, f"세로로 깁니다 ({w:.0f}×{h:.0f}) — 가로로 긴 꼴이어야 합니다"

    # ★ 진짜 파서를 쓴다. 정규식으로 뚫린 태그를 잡으려다 놓치면 원고 전체의
    #   HTML 이 그 지점부터 무너진다(닫히지 않은 <g> 가 뒤 내용을 통째로 삼킨다).
    try:
        root = ET.fromstring(s)
    except ET.ParseError as e:
        return None, f"XML 이 깨졌습니다: {e}"

    bad = {t.rsplit("}", 1)[-1] for t in (e.tag for e in root.iter())} - _ALLOWED
    if bad:
        return None, "쓸 수 없는 요소: " + ", ".join(sorted(bad))

    # `<svg width height>` 가 박혀 있으면 폭에 맞춰 늘어나지 않는다 — 지우고 쓴다.
    # ★ **여는 `<svg>` 태그 안에서만** 지운다. 예전에 문자열 전체에서 앞의 두 개를
    #   지웠더니, 루트에 width·height 가 없는(=규약을 잘 지킨) 그림에서 **첫
    #   `<rect>` 의 width·height 가 대신 날아갔다.** 크기 없는 사각형은 안 그려지고,
    #   XML 도 멀쩡해서 검사에 안 걸린다 — 발표 화면에서야 빈 자리로 보인다.
    head_end = s.index(">")
    head = re.sub(r'\s(width|height)\s*=\s*"[^"]*"', "", s[:head_end])
    return head + s[head_end:], ""


def check_table(table: str) -> tuple[Optional[str], str]:
    """표도 검사한다. **행 수와 태그**만 본다 — 내용은 사람이 원문과 대조한다."""
    s = (table or "").strip()
    if not s:
        return None, ""
    if not _TABLE_OK.match(s):
        return None, "table 태그로 시작하지 않습니다"
    try:
        ET.fromstring(s)
    except ET.ParseError as e:
        return None, f"표의 XML 이 깨졌습니다: {e}"
    rows = len(re.findall(r"<tr\b", s, re.I))
    if rows < 2:
        return None, f"행이 {rows}개입니다 — 머리행과 본문이 있어야 표입니다"
    if rows > MAX_TABLE_ROWS:
        return None, f"행이 {rows}개입니다 — {MAX_TABLE_ROWS}행까지만 한 판에 들어갑니다"
    return qdoc.clean_html(s, table=True), ""


def build_brief(project: Dict[str, Any], batch: List[Dict[str, Any]]) -> str:
    lines = ["# 교재", project.get("book") or "",
             "\n# 과목", project.get("title") or "", "\n# 채울 장"]
    for s in batch:
        rows = "\n".join(f"  - {qdoc.text_of(b['html'])}"
                         for b in (s.get("blocks") or []))
        lines += [
            f"\n## {s['data_id']}   ({s.get('no') or ''} {s.get('title') or ''})",
            f"- 이 장이 말하는 꼴: **{s.get('kind') or '정의'}**",
            f"- 그릴 것: {s.get('visual_note') or '(정해지지 않았습니다)'}",
            f"- 말할 것: {s.get('say') or ''}",
            "- 이 장의 화면 문구(시각물은 이것과 같은 것을 말해야 한다):",
            rows or "  (없음)",
        ]
    return "\n".join(lines)


def run(job, pid: int, slug: str, project: Dict[str, Any], *, force: bool = False):
    stage = STAGES["b4-figure"]
    cfg = config.load()
    outline = outline_of(pid, slug)
    slides: List[Dict[str, Any]] = list(outline.get("slides") or [])
    if not slides:
        raise RuntimeError("줄 맞추기(b2-fit)를 먼저 돌리세요")
    says = (cached_data(pid, slug, "b3-say") or {}).get("says") or {}
    if not says:
        raise RuntimeError("대본 쓰기(b3-say)를 먼저 돌리세요")

    # ★ 거르는 기준은 대본이 뭐라고 했는가(`kind`)가 **아니라** 몸통에 표나 그림이
    #   실제로 있는가다. 대본은 의도이고 원고는 사실이다. **사실을 본다.**
    #   (자매 앱에서 목차가 `table` 이라 한 장을 건너뛰었는데 몸통이 줄글로 와서
    #   아무도 안 그린 일이 있었다. 고칠 방법이 없는 경고였다.)
    figures: Dict[str, str] = {}          # data_id → svg (원문 것 + 새로 그린 것)
    tables: Dict[str, str] = {}           # data_id → table (새로 만든 것만)
    seeded: List[str] = []
    has_table: List[str] = []
    targets: List[Dict[str, Any]] = []
    draft = {s["data_id"]: s for s in slides}

    for s in slides:
        did = s["data_id"]
        one = {**s, **(says.get(did) or {})}
        if svg := (s.get("svg") or "").strip():
            # ★ 원문에 이미 있는 그림. **다시 그리지 않는다.** 사람이 손으로 그린
            #   것이고 원고 팔레트를 이미 쓰고 있다.
            figures[did] = svg
            seeded.append(did)
            continue
        if any(b["kind"] == "table" for b in one.get("blocks") or []):
            has_table.append(did)         # 표가 이미 그 자리를 맡았다
            continue
        targets.append(one)

    if not targets:
        job.add_log(f"채울 장이 없습니다 — 표 {len(has_table)}장 · 원문 그림 {len(seeded)}개로 전부 찼습니다")
        return write_cache(pid, slug, "b4-figure",
                           input_hash=stage.input_hash(pid, slug, project),
                           data={"figures": figures, "tables": {}, "missing": [],
                                 "seeded": seeded, "has_table": has_table},
                           code_version=stage.code_version, status="ok")

    # ★ 이미 만든 것은 **다시 안 만든다.** 그림은 한 묶음이 통째로 실패하는 일이
    #   잦아서(좌표가 어긋나 검사에 걸린다), 다시 눌러 남은 것만 채우는 흐름이
    #   실제 사용법이다. 그때 멀쩡한 그림까지 새로 그리면 값도 값이지만 **이미
    #   눈으로 확인한 그림이 다른 것으로 바뀐다** — 그게 더 나쁘다.
    all_targets = targets
    if not force:
        prev = cached_data(pid, slug, "b4-figure") or {}
        for did, v in (prev.get("figures") or {}).items():
            if did in draft and did not in figures:
                figures[did] = v
        for did, v in (prev.get("tables") or {}).items():
            if did in draft:
                tables[did] = v
    kept = sum(1 for t in targets if t["data_id"] in figures or t["data_id"] in tables)
    targets = [t for t in targets
               if t["data_id"] not in figures and t["data_id"] not in tables]
    if kept:
        job.add_log(f"이미 만든 {kept}개는 그대로 둡니다")
    if not targets:
        job.add_log("새로 만들 장이 없습니다")
        return write_cache(pid, slug, "b4-figure",
                           input_hash=stage.input_hash(pid, slug, project),
                           data={"figures": figures, "tables": tables, "missing": [],
                                 "seeded": seeded, "has_table": has_table},
                           code_version=stage.code_version, status="ok")

    system = (Path(__file__).resolve().parent.parent
              / "llm" / "prompts" / "figure.md").read_text(encoding="utf-8")
    batches = [targets[i:i + BATCH] for i in range(0, len(targets), BATCH)]
    warn: List[str] = []
    cost = 0.0

    p = ClaudeProvider(
        model=(project.get("models") or {}).get("figure") or cfg["models"]["figure"],
        effort=cfg["effort"]["figure"],
        budget_usd=cfg["budget_usd"]["per_stage"],
    )
    for i, batch in enumerate(batches):
        job.progress(i, len(batches), f"{batch[0]['data_id']} … {batch[-1]['data_id']}")
        try:
            raw = p.structured(system,
                               [{"role": "user",
                                 "content": build_brief(project, batch)}],
                               schema=SCHEMA)
        except Exception as e:                        # noqa: BLE001
            warn.append(f"{batch[0]['data_id']} 묶음 실패: {type(e).__name__}: {e}")
            continue
        cost += p.last_cost_usd
        for f in raw.get("figures") or []:
            did = (f.get("data_id") or "").strip()
            if did not in draft:
                warn.append(f"모르는 이름표라 버렸습니다: {did}")
                continue
            svg, why = check_svg(f.get("svg") or "")
            if svg:
                figures[did] = svg
                continue
            tab, twhy = check_table(f.get("table") or "")
            if tab:
                tables[did] = tab
                continue
            # 둘 다 못 쓴다. **어느 쪽을 내려 했는지**를 같이 적는다 — 이유가
            # 「svg 태그로 시작하지 않습니다」 하나뿐이면 표를 내려 했던 장인지
            # 도식이 깨진 장인지 구별할 수 없다.
            got = "그림" if (f.get("svg") or "").strip() else \
                  "표" if (f.get("table") or "").strip() else "아무것도"
            warn.append(f"{did}: {got} 를 냈지만 못 씁니다 — "
                        f"{why or twhy or '둘 다 비었습니다'}")
    job.progress(len(batches), len(batches), "정리")

    missing = [t["data_id"] for t in all_targets
               if t["data_id"] not in figures and t["data_id"] not in tables]
    ws.write_json(ws.step_dir(pid, slug, "figure") / "figures.json",
                  {"figures": figures, "tables": tables, "missing": missing,
                   "seeded": seeded, "has_table": has_table})

    filled = len(draft) - len(missing)
    job.add_log(f"장 {len(draft)}개 중 시각물이 있는 장 {filled}개")
    job.add_log(f"  원문 그림 {len(seeded)} · 원문 표 {len(has_table)} · "
                f"새 그림 {len(figures) - len(seeded)} · 새 표 {len(tables)} · ${cost:.3f}")
    if missing:
        job.add_log(f"시각물 없이 남은 장 {len(missing)}개: {', '.join(missing[:10])}")
        job.add_log("이 단계를 다시 돌리면 남은 장만 새로 만듭니다")
    for w in warn[:10]:
        job.add_log(w)

    return write_cache(pid, slug, "b4-figure",
                       input_hash=stage.input_hash(pid, slug, project),
                       data={"figures": figures, "tables": tables,
                             "missing": missing, "seeded": seeded,
                             "has_table": has_table},
                       code_version=stage.code_version,
                       model=p.model, cost_usd=cost,
                       status="degraded" if missing or warn else "ok",
                       warnings=warn + ([f"시각물이 없는 장 {len(missing)}개"]
                                        if missing else []))


STAGES["b4-figure"].run = run
