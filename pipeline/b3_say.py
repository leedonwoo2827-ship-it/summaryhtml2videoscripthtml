# -*- coding: utf-8 -*-
"""B3 대본 쓰기 — **이 앱이 존재하는 이유.**

입력 HTML 에는 없고 원고에는 있어야 하는 것이 둘이다: **말할 글(`data-say`)과
그림.** 이 단계가 앞의 것을 만든다.

★ **목차를 발명하지 않는다.** 자매 앱(`book2summaryhtml`)의 b2 는 단행본 원문을
  통째로 읽고 장을 나누고 제목을 짓고 순서를 정했다 — 한 번 호출에 $1 짜리 판단
  이었고, `repair()` 로 이름표 충돌까지 고쳐야 했다. 여기는 그 일이 **이미 되어
  있다.** 원문의 `h2`/`h3` 가 목차고, b2 가 여섯 줄에 맞춰 쪼개기까지 끝냈다.
  그래서 이 단계는 장 목록을 **받아서** 장마다 말할 글만 채운다. 장을 더하거나
  빼지 않는다.

★ **여덟 장씩 묶어** 부른다. 한 장씩 부르면 호출이 백 번이라 느리고 비싸고(호출당
  $0.24 바닥값이 있다), 한 번에 다 부르면 뒤쪽 장의 대본이 뭉개진다.

★ **분량 제약이 없다.** 자매 앱의 브리프에는 「목표 영상 길이」·「장 예산」·「장당
  say 분량」 세 블록이 있었고, 그것이 프롬프트에서 가장 긴 부분이었다. 여기는
  그 블록이 전부 없다 — 까닭은 `core/narration.py` 머리말에 적어 두었다.
  대신 **문항 수(`n`)를 실어 보낸다.** 어디에 힘을 줄지는 시간이 아니라 그것이 정한다.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

from core import config, narration as nr, qdoc, workspace as ws
from llm.claude_provider import ClaudeProvider
from pipeline.registry import STAGES, cached_data, outline_of, write_cache

BATCH = 8

KINDS = ["대조", "절차", "층위", "관계", "인과", "정의"]

SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "says": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "data_id": {"type": "string"},
                    "say": {"type": "string"},
                    "kind": {"type": "string", "enum": KINDS},
                    "visual_note": {"type": "string"},
                },
                "required": ["data_id", "say", "kind", "visual_note"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["says"],
    "additionalProperties": False,
}


def build_brief(project: Dict[str, Any], batch: List[Dict[str, Any]],
                groups: Dict[str, str], neighbours: Dict[str, Dict[str, str]]) -> str:
    """묶음 하나 분량의 브리프.

    ★ 실어 보내는 것은 **그 장의 화면 줄 전부**다. 자매 앱은 「근거 쪽 원문」을
      보냈는데(모델이 거기서 요약을 지어내야 했다), 여기는 요약이 이미 되어 있다.
      모델이 볼 것은 원문이 아니라 **화면에 실제로 뜰 글**이다 — 대본이 화면과
      어긋나지 않으려면 화면을 봐야 한다.
    """
    lines = ["# 교재", project.get("book") or "", "\n# 과목", project.get("title") or ""]
    if tone := (project.get("tone") or "").strip():
        lines += ["\n# 말투 주문", tone]
    lines.append("\n# 대본을 쓸 장")

    for s in batch:
        did = s["data_id"]
        nb = neighbours.get(did) or {}
        n = int(s.get("n") or 0)
        rows: List[str] = []
        for b in s.get("blocks") or []:
            mark = "  〔풀이 예시〕" if b.get("example") else ""
            rows.append(f"  - 〔표〕 {qdoc.text_of(b['html'])}"
                        if b["kind"] == "table"
                        else f"  - {qdoc.text_of(b['html'])}{mark}")
        lines += [
            f"\n## {did}   ({s.get('no') or ''} {s.get('title') or ''})",
            f"- 문항 {n}" + ("  (문번 배지가 구식이라 세어지지 않은 장입니다)"
                            if not n else ""),
            f"- 묶음: {s.get('group') or ''}. {groups.get(str(s.get('group')), '')}",
            f"- 앞 장: {nb.get('prev') or '(이 묶음의 첫 장)'}",
            f"- 뒤 장: {nb.get('next') or '(이 묶음의 마지막 장)'}",
        ]
        # ★ 한 개념이 화면 두 판에 걸친 장. **그렇다고 말해 준다** — 안 말하면
        #   같은 제목이 나란히 온 것을 보고 같은 대본을 두 번 쓴다.
        if int(s.get("parts") or 1) > 1:
            lines.append(
                f"- ★ 이 장은 한 개념을 화면 {s['parts']}판에 나눈 것 중 "
                f"**{s['part']}번째**입니다. 제목이 같은 장이 이어서 옵니다 — "
                f"대본도 이어지게 쓰고, 앞에서 한 말을 되풀이하지 마세요.")
        if s.get("svg"):
            # 원문에 그림이 이미 있다. 대본이 그 그림을 가리켜도 된다는 뜻이다.
            lines.append(f"- 이 장에는 **그림이 이미 있습니다**: {qdoc.svg_label(s['svg'])}")
        if any(b["kind"] == "table" for b in s.get("blocks") or []):
            lines.append("- 이 장에는 **표가 이미 있습니다** — visual_note 는 「표가 있음」")
        lines += ["- 화면에 뜰 줄:", *(rows or ["  (없음)"])]
    return "\n".join(lines)


def _neighbours(slides: List[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """앞뒤 장 제목. **같은 묶음 안에서만** 잇는다 — 묶음이 바뀌는 자리에서
    「다음은 …」 을 붙이면 화면에는 새 묶음 제목이 뜨는데 말은 앞 묶음을 잇는다."""
    out: Dict[str, Dict[str, str]] = {}
    for i, s in enumerate(slides):
        one: Dict[str, str] = {}
        for key, j in (("prev", i - 1), ("next", i + 1)):
            if 0 <= j < len(slides) and slides[j].get("group") == s.get("group"):
                t = slides[j]
                one[key] = f"{t.get('no') or ''} {t.get('title') or ''}".strip()
        out[s["data_id"]] = one
    return out


def bookends(title: str, book: str, groups: List[Dict[str, Any]]) -> Tuple[str, str]:
    """표지와 마무리에서 할 말. **모델을 안 부른다.**

    이미 있는 재료(과목 이름 · 묶음 제목)만 이어 붙인다. 없는 말을 지어내지
    않으려는 것이고, 이 두 장 때문에 $0.24 를 더 쓸 이유가 없기 때문이다.
    """
    names = [g.get("title", "").strip() for g in groups if g.get("title")]
    head = ", ".join(names[:4])
    intro = (f"{book + ' ' if book else ''}{title} 입니다. "
             + (f"{head} 순으로 살펴보겠습니다. " if head else "")
             + "장마다 개념을 하나씩 짚고, 시험에서 어디가 갈리는지 함께 보겠습니다.")
    outro = (f"여기까지 {title} 이었습니다. "
             + (f"{names[0]}에서 시작해 {names[-1]}까지 왔습니다. "
                if len(names) > 1 else "")
             + "헷갈렸던 장은 다시 돌려 보시기 바랍니다.")
    return intro, outro


def run(job, pid: int, slug: str, project: Dict[str, Any], *, force: bool = False):
    stage = STAGES["b3-say"]
    cfg = config.load()
    outline = outline_of(pid, slug)
    slides: List[Dict[str, Any]] = list(outline.get("slides") or [])
    groups: List[Dict[str, Any]] = list(outline.get("groups") or [])
    if not slides:
        raise RuntimeError("줄 맞추기(b2-fit)를 먼저 돌리세요")

    # ★ 이미 쓴 대본은 **다시 안 쓴다.** b4 가 그림을 보존하는 것과 같은 이유다:
    #   묶음 하나가 실패해 다시 누르는 흐름이 실제 사용법이고, 그때 멀쩡한 대본까지
    #   새로 쓰면 값도 값이지만 **눈으로 확인한 글이 다른 것으로 바뀐다.**
    by_id = {s["data_id"]: s for s in slides}
    have: Dict[str, Dict[str, Any]] = {}
    if not force:
        for did, one in ((cached_data(pid, slug, "b3-say") or {}).get("says") or {}).items():
            if did in by_id and (one.get("say") or "").strip():
                have[did] = one

    todo = [s for s in slides if s["data_id"] not in have]
    if have:
        job.add_log(f"이미 쓴 {len(have)}개는 그대로 둡니다")

    gtitle = {str(g["num"]): g.get("title") or "" for g in groups}
    nb = _neighbours(slides)
    system = (Path(__file__).resolve().parent.parent
              / "llm" / "prompts" / "say.md").read_text(encoding="utf-8")
    warn: List[str] = []
    cost = 0.0
    says: Dict[str, Dict[str, Any]] = dict(have)

    p = ClaudeProvider(
        model=(project.get("models") or {}).get("outline") or cfg["models"]["outline"],
        effort=cfg["effort"]["outline"],
        budget_usd=cfg["budget_usd"]["per_stage"],
    )
    batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
    for i, batch in enumerate(batches):
        job.progress(i, len(batches), f"{batch[0]['data_id']} … {batch[-1]['data_id']}")
        try:
            raw = p.structured(system,
                               [{"role": "user",
                                 "content": build_brief(project, batch, gtitle, nb)}],
                               schema=SCHEMA)
        except Exception as e:                        # noqa: BLE001
            warn.append(f"{batch[0]['data_id']} 묶음 실패: {type(e).__name__}: {e}")
            continue
        cost += p.last_cost_usd
        for one in raw.get("says") or []:
            did = (one.get("data_id") or "").strip()
            if did not in by_id:
                warn.append(f"모르는 이름표라 버렸습니다: {did}")
                continue
            say = (one.get("say") or "").strip()
            if not say:
                warn.append(f"{did}: 대본이 비었습니다")
                continue
            says[did] = {"say": say,
                         "kind": (one.get("kind") or "정의").strip(),
                         "visual_note": (one.get("visual_note") or "").strip()}
    job.progress(len(batches), len(batches), "정리")

    title = project.get("title") or outline.get("title") or slug
    intro, outro = bookends(title, project.get("book") or "", groups)
    missing = [s["data_id"] for s in slides if s["data_id"] not in says]
    said = nr.count_all([says.get(s["data_id"], {}).get("say") or "" for s in slides]
                        + [intro, outro])

    ws.write_json(ws.step_dir(pid, slug, "draft") / "draft.json",
                  {"says": says, "intro": intro, "outro": outro,
                   "order": [s["data_id"] for s in slides]})

    if missing:
        warn.append(f"대본이 없는 장 {len(missing)}개: {', '.join(missing[:8])}")
    kinds = {k: sum(1 for v in says.values() if v.get("kind") == k) for k in KINDS}
    job.add_log(f"장 {len(slides)}개 · 대본 있는 장 {len(says)}개 · ${cost:.3f}")
    job.add_log("꼴: " + " · ".join(f"{k} {v}" for k, v in kinds.items() if v))
    # ★ 길이는 **알려 주기만** 한다. 목표가 없으니 판정할 것이 없다.
    job.add_log(f"대본 {said:,}자 → 약 {nr.clock(said)} "
                f"({nr.CHARS_PER_MIN}자/분 = 5.5자/초 기준)")
    if missing:
        job.add_log("이 단계를 다시 돌리면 대본이 없는 장만 새로 씁니다")
    for w in warn[:10]:
        job.add_log(w)

    return write_cache(pid, slug, "b3-say",
                       input_hash=stage.input_hash(pid, slug, project),
                       data={"says": says, "intro": intro, "outro": outro,
                             "missing": missing, "say_chars": said},
                       code_version=stage.code_version,
                       model=p.model, cost_usd=cost,
                       status="degraded" if missing or warn else "ok",
                       warnings=warn)


STAGES["b3-say"].run = run
