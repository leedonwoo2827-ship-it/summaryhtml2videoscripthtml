# -*- coding: utf-8 -*-
"""B1 글 읽기 — **결정론. 돈이 안 든다.**

해설요약 HTML 은 안 바뀐다. 그래서 이 단계는 몇 번을 돌려도 같은 것을 내고, 다시
돌리는 데 값을 치르지 않는다.

★ 자매 앱(`book2summaryhtml`)의 b1 은 PDF 에서 글을 **뽑아냈다** — 머리글과 쪽번호를
  y좌표로 자르고, 폰트 크기로 제목을 짐작했다. 그래서 「뒤 단계가 비싸니 여기서
  최대한 걸러 둔다」가 그 파일의 존재 이유였다.

  여기는 다르다. 원문이 **이미 `h2`/`h3` 로 목차를 매겨 두었고**, 문번 배지에 그
  개념을 물은 문항 수까지 세어 붙여 두었다. 그러니 이 단계가 할 일은 걸러 내는
  것이 아니라 **있는 것을 잃지 않고 옮기는 것**이다. 짐작이 한 군데도 없다.

내는 것 두 가지:

    01_원문/sections.json   묶음과 장 — b2·b3 이 실제로 읽는 것
    01_원문/본문.md         사람이 눈으로 훑는 자리

★ 읽는 규칙 자체는 `core/qdoc.py` 에 있다(함정 세 개가 거기 적혀 있다). 여기는
  **그것을 프로젝트에 앉히는** 일만 한다 — 여러 파일을 이어 붙이고, 숫자를 세고,
  캐시 봉투에 담는다.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from core import qdoc, workspace as ws
from pipeline.registry import STAGES, write_cache


def run(job, pid: int, slug: str, project: Dict[str, Any], *, force: bool = False):
    stage = STAGES["b1-html"]
    paths = [Path(p) for p in (project.get("htmls") or [])]
    if not paths:
        raise RuntimeError("읽을 HTML 이 없습니다. 새 원고 화면에서 폴더나 파일을 넣으세요")

    prefix = (project.get("id_prefix") or "s").strip() or "s"
    d = ws.step_dir(pid, slug, "source")
    groups: List[Dict[str, Any]] = []
    slides: List[Dict[str, Any]] = []
    files: List[Dict[str, Any]] = []
    warn: List[str] = []
    title = ""

    for i, p in enumerate(paths):
        job.progress(i, len(paths), p.name)
        if not p.is_file():
            warn.append(f"파일이 없습니다: {p}")
            continue
        # ★ 파일이 여러 개면 **이름표에 파일 순번을 넣는다.** 안 넣으면 두 파일의
        #   「1.1.」 이 같은 `bda1-01-01` 이 되어 뒤의 것이 앞의 것을 밀어낸다.
        #   한 파일이면 순번을 안 붙인다 — 흔한 쪽을 짧게 둔다.
        pre = prefix if len(paths) == 1 else f"{prefix}{i + 1}"
        doc = qdoc.parse(p, id_prefix=pre)
        title = title or doc["title"]
        groups += doc["groups"]
        slides += doc["slides"]
        warn += [f"{p.name}: {w}" for w in doc["warnings"]]
        files.append({
            "file": doc["file"], "title": doc["title"],
            "groups": len(doc["groups"]), "slides": len(doc["slides"]),
            "tables": doc["tables"], "svgs": doc["svgs"],
            "qn": doc["qn"], "n_total": doc["n_total"],
            "examples": doc["examples"], "chars": doc["chars"],
        })

    if not slides:
        raise RuntimeError(
            "장(h3)을 하나도 못 찾았습니다. 평평한 <body> 에 h2/h3 로 적힌 "
            "해설요약 HTML 인지 확인하세요")

    doc_all = {"title": title, "groups": groups, "slides": slides}
    ws.write_json(d / "sections.json", doc_all)
    ws.write_text(d / "본문.md", qdoc.to_markdown(doc_all))

    tables = sum(1 for s in slides if any(b["kind"] == "table" for b in s["blocks"]))
    svgs = sum(1 for s in slides if s["svg"])
    chars = sum(f["chars"] for f in files)
    # 몸통이 빈 장은 **경고다.** 제목만 있는 장은 조립하면 화면이 텅 빈다.
    empty = [s["data_id"] for s in slides if not s["blocks"]]
    if empty:
        warn.append(f"몸통이 빈 장 {len(empty)}개: {', '.join(empty[:6])}")

    job.add_log(f"{len(files)}개 파일 · 묶음 {len(groups)}개 · 장 {len(slides)}개 · "
                f"본문 {chars:,}자")
    job.add_log(f"이미 있는 것: 표 {tables}장 · 그림 {svgs}개 · "
                f"풀이 예시 {sum(f['examples'] for f in files)}개")
    # ★ 시각물 규약(장마다 표 또는 그림 하나)에서 **얼마가 남았는지**를 여기서 미리
    #   말한다. 이 수가 b4 의 일감이고 이 앱에서 돈이 가장 많이 드는 자리다.
    job.add_log(f"그림을 그려야 할 장 {len(slides) - tables - svgs}개 "
                f"(표·그림이 이미 있는 장 {tables + svgs}개는 건너뜁니다)")
    job.add_log(f"문번 {sum(f['qn'] for f in files)}개 · "
                f"문항 가중치 합 {sum(f['n_total'] for f in files)}")
    job.add_log(f"본문: {d / '본문.md'}")

    return write_cache(
        pid, slug, "b1-html",
        input_hash=stage.input_hash(pid, slug, project),
        data={"dir": str(d), "files": files, "title": title,
              "groups": groups, "slides": slides,
              "counts": {"groups": len(groups), "slides": len(slides),
                         "tables": tables, "svgs": svgs, "chars": chars,
                         "need_figure": len(slides) - tables - svgs},
              "md_file": str(d / "본문.md")},
        code_version=stage.code_version,
        status="degraded" if warn else "ok", warnings=warn)


STAGES["b1-html"].run = run
