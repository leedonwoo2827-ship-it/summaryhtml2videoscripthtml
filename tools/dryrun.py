# -*- coding: utf-8 -*-
"""마른 실행 — **돈 안 드는 단계만 끝까지 돌려 본다.**

    python tools/dryrun.py _context/*.html

    b1 글 읽기 → b2 줄 맞추기 → (b3 대본: 자리표시) → b6 조립 → b7 실측

Claude 를 부르는 두 단계를 **대신 채운다.** b3 은 화면 줄을 이어 붙인 자리표시
대본을 넣고, b4(그림)는 아예 안 돌린다. 그래서 확인되는 것이 이만큼이다:

    - 원문 파싱이 맞나            묶음·장·표·그림·문번 개수가 원문과 같은가
    - 줄 예산이 맞나              한 판이 944 × 507px 안에 드는가 (진짜로 잰다)
    - 조립이 규약을 지키나         금지 문법 · h3 개수 · 평평한 body
    - data-say 가 다 붙나          쪼갠 장까지 빠짐없이
    - 시각물 규약이 잡히나         b4 를 안 돌렸으니 빈 장이 그대로 잡혀야 한다

★ **이것이 이 앱을 고친 뒤 가장 먼저 돌려야 하는 것이다.** 파이프라인 전체를
  $0 에 검증한다. 유료 단계를 건드렸을 때만 진짜로 돌려 확인하면 된다.

★ 산출물이 섞이지 않게 **워크스페이스를 따로 준다.**

      SUMMARY2VS_WORKSPACE=<빈 폴더> python tools/dryrun.py _context/*.html
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pipeline  # noqa: F401  — import 만으로 여섯 단계가 붙는다
from core import qdoc, workspace as ws
from pipeline.registry import STAGES, cached_data, outline_of, write_cache


class FakeJob:
    """스테이지가 기대하는 `job` 자리. 화면에만 적는다."""

    def add_log(self, line: str) -> None:
        print(f"   {line}")

    def progress(self, done: int, total: int, step: str = "") -> None:
        pass

    @property
    def canceled(self) -> bool:
        return False


def fake_b3(pid: int, slug: str, project: Dict[str, Any]) -> None:
    """b3-say 자리에 **자리표시 대본**을 넣는다.

    ★ 진짜 대본이 아니다. 확인하려는 것은 「대본이 있으면 뒤 단계가 도는가」와
      「data-say · data-read 가 원고에 제대로 박히는가」다. 그래서 화면 줄을
      그대로 이어 붙여 꼬리만 붙인다 — **실제 b3 은 이렇게 쓰지 않는다**
      (화면 문구를 그대로 읽는 것을 프롬프트가 금지한다).
    """
    stage = STAGES["b3-say"]
    outline = outline_of(pid, slug)
    slides: List[Dict[str, Any]] = list(outline["slides"])
    says: Dict[str, Dict[str, Any]] = {}
    for s in slides:
        body = " ".join(qdoc.text_of(b["html"]) for b in s["blocks"])
        has_table = any(b["kind"] == "table" for b in s["blocks"])
        says[s["data_id"]] = {
            "say": f"{s['title']} 입니다. {body}" if body else f"{s['title']} 입니다.",
            "kind": "대조" if has_table else "정의",
            "visual_note": "표가 있음" if has_table else f"{s['title']} 도식",
        }
    from pipeline.b3_say import bookends
    intro, outro = bookends(project["title"], project.get("book") or "",
                            outline["groups"])
    write_cache(pid, slug, "b3-say",
                input_hash=stage.input_hash(pid, slug, project),
                data={"says": says, "intro": intro, "outro": outro, "missing": [],
                      "say_chars": sum(len(v["say"]) for v in says.values())},
                code_version=stage.code_version, model="(자리표시)", cost_usd=0.0)
    print(f"   [자리표시] 대본 {len(says)}장 채웠습니다")


def main(files: List[Path]) -> int:
    bad = 0
    for f in files:
        pk = qdoc.peek(f)
        title = pk["title"] or f.stem
        pid = ws.next_pid()
        slug = ws.slug(title)
        project = {"id": pid, "slug": slug, "title": title,
                   "book": "(마른 실행)", "htmls": [str(f)],
                   "id_prefix": pk["id_prefix"], "tone": "", "outline_rev": 0}
        ws.save_project(pid, slug, project)
        print(f"\n{'=' * 74}\n{pid:02d} {title}   ({f.name})\n{'=' * 74}")

        for key in ("b1-html", "b2-fit"):
            print(f"\n-- {key}")
            STAGES[key].run(FakeJob(), pid, slug, project)
        print("\n-- b3-say (건너뜀 · 자리표시)")
        fake_b3(pid, slug, project)
        print("\n-- b4-figure (건너뜀 — 빈 장이 그대로 잡혀야 한다)")
        for key in ("b6-assemble", "b7-check"):
            print(f"\n-- {key}")
            try:
                STAGES[key].run(FakeJob(), pid, slug, project)
            except Exception as e:                            # noqa: BLE001
                bad = 1
                print(f"   !! {type(e).__name__}: {e}")

        b6 = cached_data(pid, slug, "b6-assemble") or {}
        b7 = cached_data(pid, slug, "b7-check") or {}
        # ★ 여기서 **꼭 0 이어야 하는 것들.** b4 를 안 돌렸으니 시각물이 없는 장은
        #   0 이 아닌 것이 맞다 — 그것은 세지 않는다.
        must = {"대본 없는 장": len(b6.get("nosay") or []),
                "한 화면을 넘친 장": len([v for v in (b7.get("violations") or [])
                                    if "over" in (v.get("flags") or [])]),
                "금지 문법": len(b7.get("forbidden") or []),
                "h3 어긋남": 0 if b7.get("h3") in (None, b7.get("slides")) else 1}
        line = " · ".join(f"{k} {v}" for k, v in must.items())
        ok = not any(must.values())
        print(f"\n   {'통과' if ok else '실패'} — {line}")
        if not ok:
            bad = 1
        print(f"   원고 → {b6.get('file')}")

    print(f"\n{'=' * 74}\n{'마른 실행 통과' if not bad else '마른 실행 실패 — 위를 보세요'}")
    return bad


if __name__ == "__main__":
    args = [Path(a) for a in sys.argv[1:]]
    raise SystemExit(main(args or sorted(Path("_context").glob("*.html"))))
