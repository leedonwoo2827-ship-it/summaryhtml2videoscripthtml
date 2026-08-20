# -*- coding: utf-8 -*-
"""B6 원고 조립 — **결정론. 돈이 안 든다.**

앞 단계들이 낸 조각(장 · 대본 · 몸통 · 시각물)을 파일 하나로 묶는다. Claude 를
부르지 않으므로 마음껏 다시 돌려도 된다 — 목차를 손으로 고칠 때마다 여기만 다시
누르면 된다.

★ 장의 **순서는 목차가 정한다.** b3 이 장을 쪼갰으면(`bda1-01-03` → `…-03b`) 원래
  장 바로 뒤에 꽂는다. 몸통 dict 의 키 순서를 믿으면 안 된다.

★ **길이를 판정하지 않는다.** 자매 앱의 이 파일에는 목표 대비 몇 퍼센트인지 세고
  「짧습니다」를 경고하는 코드가 있었다. 여기는 목표가 없다(까닭은
  `core/narration.py` 머리말). 대본 글자 수와 그것을 분으로 환산한 값을 **적어서
  보여 주기만** 한다 — 사람이 영상을 몇 편으로 끊을지 정할 때 쓰는 숫자다.

★ 그 대신 **시각물이 비었는지는 판정한다.** 그것이 이 앱의 규약이다(장마다 표
  아니면 그림 하나). 비면 경고로 남기고, b7 이 실측과 함께 다시 잡는다.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

from core import narration as nr, qdoc, speech, workspace as ws
from pipeline.registry import STAGES, cached_data, outline_of, write_cache
from render import manuscript as ms


def script_text(*, title: str, book: str, slides: List[Dict[str, Any]],
                intro: str = "", outro: str = "") -> str:
    """읽는 대본. **원고 안의 `data-say` 를 사람이 읽는 모양으로 편 것.**

    원고 HTML 에 이미 다 들어 있는데 왜 따로 내는가 — `data-say` 는 속성이라 파일을
    열어도 안 보인다. 영상 길이를 정하는 것이 바로 그 글인데, 정작 눈으로 훑을
    방법이 없으면 어느 장이 얇은지도 나중에야 안다. 여기서 장마다 몇 자·몇 초인지
    같이 적어 두면 그것이 목록에서 그대로 보인다.
    """
    said = nr.count_all([s.get("say") or "" for s in slides] + [intro, outro])
    head = [f"{title}", f"{book}" if book else "",
            f"{len(slides)}장 · {said:,}자 · 약 {nr.clock(said)} "
            f"({nr.CHARS_PER_MIN}자/분 = 5.5자/초 기준)",
            "목표 길이는 없습니다 — 개념 수가 분량을 정합니다.",
            "AI 아바타가 이 글을 그대로 읽습니다. 고치면 원고(4번)를 다시 조립하세요.",
            "「자막」은 화면에 뜨는 글, 「발음」은 TTS 에 넣을 글입니다 — 뜻은 같고",
            "숫자와 약어의 표기만 다릅니다. 발음 줄이 없으면 바꿀 것이 없었던 것입니다.",
            "─" * 60, ""]

    def one(tag: str, sub: str, text: str) -> List[str]:
        n = nr.count(text)
        out = [tag, f"     {sub} · {n}자 · {n / nr.CHARS_PER_MIN * 60:.0f}초",
               f"자막  {text}" if text else "(비었습니다)"]
        if text and (read := speech.to_read(text)) != text:
            out.append(f"발음  {read}")
        return out + [""]

    # 표지 → 본문 → 마무리. **읽는 순서 그대로** 적는다.
    body: List[str] = one("[표지]", "쇼케이스가 앞에 붙이는 장", intro) if intro else []
    for i, s in enumerate(slides, start=1):
        label = ms.slide_label(s.get("no"), s.get("title"))
        vis = s.get("_visual") or "없음"
        # ★ 앞머리는 `[01]` 로 둔다. 제목에 이미 「1.3.」 이 붙어 있어서 번호를 또
        #   적으면 「1.3. 1.3. 정보와 지식을…」 이 된다.
        body += one(f"[{i:02d}] {label}",
                    f"{s['data_id']} · 시각물 {vis}"
                    + (f" · 문항 {s['n']}" if s.get("n") else ""),
                    (s.get("say") or "").strip())
    if outro:
        body += one("[마무리]", "쇼케이스가 뒤에 붙이는 장", outro)
    return "\n".join([x for x in head if x] + [""] + body) + "\n"


# ★ 자매 앱에 있던 `order_slides()` 가 **없다.** 저쪽은 몸통을 쓰는 단계(b3-write)가
#   장을 쪼갰기 때문에, 쪼갠 장을 원래 장 뒤에 꽂아 순서를 되살려야 했다. 여기는
#   쪼개기가 목차 단계(b2-fit)에서 끝나 있어서 **목차 순서가 곧 원고 순서**다.
#   되살릴 것이 없으면 되살리는 코드도 없는 것이 맞다.


def run(job, pid: int, slug: str, project: Dict[str, Any], *, force: bool = False):
    stage = STAGES["b6-assemble"]
    outline = outline_of(pid, slug)
    slides: List[Dict[str, Any]] = [{**s, "blocks": list(s.get("blocks") or [])}
                                    for s in (outline.get("slides") or [])]
    if not slides:
        raise RuntimeError("줄 맞추기(b2-fit)를 먼저 돌리세요")

    drafted = cached_data(pid, slug, "b3-say") or {}
    says: Dict[str, Any] = drafted.get("says") or {}
    fig = cached_data(pid, slug, "b4-figure") or {}
    figures: Dict[str, str] = dict(fig.get("figures") or {})
    new_tables: Dict[str, str] = dict(fig.get("tables") or {})

    # b4 를 아직 안 돌렸으면 원문 그림만이라도 싣는다 — 목차에 들어 있다.
    for s in slides:
        if (svg := (s.get("svg") or "").strip()) and s["data_id"] not in figures:
            figures[s["data_id"]] = svg

    # 대본을 얹는다. 손편집(`overrides`)으로 목차에 직접 적어 둔 `say` 가 있으면
    # **그것이 이긴다** — 사람이 고친 것이 모델이 쓴 것보다 뒤에 온다.
    for s in slides:
        if not (s.get("say") or "").strip():
            s["say"] = (says.get(s["data_id"]) or {}).get("say") or ""

    title = project.get("title") or outline.get("title") or slug
    book = project.get("book") or ""
    intro = (outline.get("intro") or drafted.get("intro") or "").strip()
    outro = (outline.get("outro") or drafted.get("outro") or "").strip()

    # ── 시각물을 몸통에 앉힌다 ────────────────────────────────────────────
    #   b4 가 새로 만든 표는 **`blocks` 뒤에 붙인다.** 표는 몸통의 일부라 그림처럼
    #   따로 다룰 것이 없고, 그래야 조립기의 `_body()` 가 손댈 것 없이 그대로 쓴다.
    n_svg = n_tab = 0
    bare: List[str] = []
    for s in slides:
        did = s["data_id"]
        if did in new_tables:
            s["blocks"].append({"kind": "table", "html": new_tables[did]})
        if figures.get(did):
            s["_visual"] = "그림"
            n_svg += 1
        elif any(b["kind"] == "table" for b in s["blocks"]):
            s["_visual"] = "표"
            n_tab += 1
        else:
            s["_visual"] = ""
            bare.append(did)

    said = nr.count_all([s.get("say") or "" for s in slides] + [intro, outro])
    # ★ 원고 맨 위에 박을 한 줄. **사실만** 적는다 — 목표가 없으니 목표를 못 적는다.
    chap = (re.search(r"\d+\s*과목", title) or [None])[0] or title
    lecture = f"{chap} · {len(slides)}장 · data-say {said}자"

    html = ms.build(title=title, book=book,
                    groups=outline.get("groups") or [], slides=slides,
                    figures=figures, intro=intro, outro=outro, lecture=lecture)

    d = ws.step_dir(pid, slug, "export")
    # ★ 파일 이름은 **입력 파일 이름에서 딴다.** 제목(「1과목 · 빅데이터 분석 기획」)
    #   에서 ascii 만 남기면 「1」 하나뿐이라 `1_원고.html` 이 된다 — 넷을 한 폴더에
    #   모아 놓으면 어느 것이 무엇인지 알 수 없다. 입력 이름은 사람이 이미 잘
    #   지어 두었다(`1summary_planning`). 한글을 파생 파일명에 쓰지 않는 규칙
    #   (`ws.ascii_slug`)은 그대로 지킨다.
    src = [Path(x) for x in (project.get("htmls") or [])]
    stem = (ws.ascii_slug(src[0].stem, 40) if src else "") \
        or ws.ascii_slug(slug) or "manuscript"
    path = d / f"{stem}_원고.html"
    ws.write_text(path, html)

    # ★ 넘기는 파일은 **원고 하나뿐**이다. 나머지는 `bak/` 으로 내린다. 대본은
    #   버리지 않는다 — 아바타가 읽을 글을 사람이 한 번에 통독하는 유일한 자리다.
    #   다만 넘길 것과 같은 칸에 두면 무엇을 주는지가 흐려진다.
    bak = d / "bak"
    script = bak / f"{stem}_대본.txt"
    ws.write_text(script, script_text(title=title, book=book, slides=slides,
                                      intro=intro, outro=outro))

    lines = {s["data_id"]: sum(qdoc.block_lines(b) for b in s["blocks"])
                            + (1 if figures.get(s["data_id"]) else 0)
             for s in slides}
    over = [k for k, v in lines.items() if v > 6]
    nosay = [s["data_id"] for s in slides if not (s.get("say") or "").strip()]

    warn: List[str] = []
    # ★ **시각물이 없는 것은 경고다.** 이 앱의 규약이 「장마다 표 아니면 그림」이고,
    #   원고는 멀쩡해 보이는데 화면만 줄글로 나가는 종류의 잘못이라 여기서 말하지
    #   않으면 영상을 만든 뒤에나 안다.
    if bare:
        warn.append(f"시각물이 없는 장 {len(bare)}개: {', '.join(bare[:8])}")
    if nosay:
        warn.append(f"대본이 없는 장 {len(nosay)}개: {', '.join(nosay[:8])}")

    job.add_log(f"{len(slides)}장 · 줄 {sum(lines.values())}개 · "
                f"그림 {n_svg}개 · 표 {n_tab}장 · 시각물 없는 장 {len(bare)}개")
    job.add_log(f"대본 {said:,}자 → 약 {nr.clock(said)} (목표 없음)")
    job.add_log(f"원고: {path}  ({path.stat().st_size / 1024:.0f}KB)")
    job.add_log(f"대본: {script}")
    if over:
        job.add_log(f"여섯 줄을 넘은 장 {len(over)}개 — 4번의 실측이 픽셀로 다시 잽니다")
    if bare:
        job.add_log("시각물이 없는 장은 3번의 그림 단계를 다시 돌리면 채워집니다")

    return write_cache(pid, slug, "b6-assemble",
                       input_hash=stage.input_hash(pid, slug, project),
                       data={"file": str(path), "script": str(script),
                             "slides": len(slides), "lines": sum(lines.values()),
                             "figures": n_svg, "tables": n_tab, "bare": bare,
                             "nosay": nosay, "over": over,
                             "say_chars": said, "clock": nr.clock(said),
                             "order": [s["data_id"] for s in slides]},
                       code_version=stage.code_version,
                       status="degraded" if warn else "ok", warnings=warn)


STAGES["b6-assemble"].run = run
