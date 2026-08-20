# -*- coding: utf-8 -*-
"""여러 과목을 한꺼번에 원고화한다 — **밤에 걸어 두고 아침에 받는 자리.**

    python tools/batch.py _context/*.html

한 과목에 40~70분 · 약 $9~14 이 든다(장 수에 비례한다). 네 과목이면 세 시간 반 ·
약 $44 이다. 그래서 이 스크립트는 **세 가지를 지킨다.**

★ `--min` 플래그가 **없다.** 자매 앱에는 목표 영상 길이를 넘기는 칸이 있었는데,
  이 앱은 목표를 걸지 않는다(까닭은 `core/narration.py` 머리말).

1. **이어서 돌린다.** 이미 끝난 단계는 건너뛴다(캐시가 fresh 면 그대로 쓴다).
   중간에 끊겨도 다시 실행하면 끊긴 자리에서 이어진다 — 여섯 시간짜리 작업에서
   처음부터 다시 하는 것은 못 할 짓이다.
2. **한 장이 실패해도 멈추지 않는다.** 그 장만 기록에 남기고 다음 장으로 간다.
   열 장 중 하나가 API 오류로 죽었다고 나머지 아홉을 못 만들 이유가 없다.
3. **다 끝나면 표로 말한다.** 장마다 몇 장·몇 분·어긋난 장 몇 개·얼마 썼는지.
   사람이 확인할 자리가 사라지는 것이 일괄 실행의 값이라, 그 대가를 목록으로 돌려준다.

★ **서버를 끄고 돌려라.** 서버는 한 번에 한 잡만 돌리는데(core/jobs.py), 이 스크립트는
  그 registry 를 안 거치고 스테이지를 직접 부른다. 같은 프로젝트를 양쪽에서 만지면
  캐시가 어긋난다. 새 프로젝트만 만드므로 사고가 날 자리는 좁지만, 껴 두는 편이 맞다.
"""
from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pipeline  # noqa: F401  — import 만으로 여섯 단계가 붙는다
from core import qdoc, workspace as ws
from pipeline.registry import ORDER, STAGES, cached_data, read_cache


class Log:
    """스테이지가 기대하는 `job` 자리. 화면과 파일에 같이 적는다."""

    def __init__(self, path: Path) -> None:
        self.f = path.open("a", encoding="utf-8")
        self.last = ""

    def say(self, line: str) -> None:
        print(line, flush=True)
        self.f.write(line + "\n")
        self.f.flush()

    # ── 스테이지가 부르는 것 둘 ──
    def add_log(self, line: str) -> None:
        self.say("      " + line)

    def progress(self, completed: int, total: int, step: str = "") -> None:
        # 같은 말을 반복해서 찍지 않는다 — 여섯 시간짜리 로그가 읽을 수 없게 된다.
        if step and step != self.last:
            self.last = step
            self.say(f"      … {step}")


def find_project(src: Path) -> Dict[str, Any] | None:
    """같은 파일로 이미 만든 프로젝트가 있으면 그것을 쓴다(이어서 돌리기)."""
    for p in ws.list_projects():
        doc = ws.load_project(p["id"], p["slug"])
        if any(Path(x).name == src.name for x in doc.get("htmls") or []):
            doc.setdefault("slug", p["slug"])
            return doc
    return None


def make_project(src: Path, book: str = "") -> Dict[str, Any]:
    """★ 제목과 이름표를 **파일에서 딴다** — 화면과 같은 함수를 부른다
    (`core/qdoc.py`). 이름 규칙이 두 군데 있으면 어느 쪽으로 만들었는지에 따라
    이름표가 달라지고, 그 이름표에 그림이 매달리므로 나중에 못 고친다."""
    pk = qdoc.peek(src)
    title = pk["title"] or src.stem
    pid = ws.next_pid()
    slug = ws.slug(title)
    doc = {
        "id": pid, "slug": slug, "title": title, "book": book,
        "htmls": [str(src)], "id_prefix": pk["id_prefix"],
        "tone": "", "outline_rev": 0, "created_at": ws._now(),
    }
    ws.save_project(pid, slug, doc)
    return doc


def run_one(doc: Dict[str, Any], log: Log, *, retries: int = 1) -> Dict[str, Any]:
    """한 장을 끝까지. 이미 fresh 인 단계는 건너뛴다."""
    pid, slug = doc["id"], doc["slug"]
    spent = 0.0
    for key in ORDER:
        spec = STAGES[key]
        env = read_cache(pid, slug, key)
        want = spec.input_hash(pid, slug, doc)
        if env and env.get("input_hash") == want and env.get("status") != "skipped":
            log.say(f"   {key:<12} 그대로 씀 (${env.get('cost_usd', 0):.2f})")
            spent += env.get("cost_usd") or 0.0
            continue

        for attempt in range(retries + 1):
            t0 = time.time()
            log.say(f"   {key:<12} 시작" + (f" (다시 {attempt})" if attempt else ""))
            try:
                out = spec.run(log, pid, slug, doc, force=False)
                cost = (out or {}).get("cost_usd") or 0.0
                spent += cost
                log.say(f"   {key:<12} 끝 · {time.time() - t0:.0f}초 · ${cost:.2f}")
                break
            except Exception as e:                      # noqa: BLE001
                log.say(f"   {key:<12} 실패: {type(e).__name__}: {e}")
                if attempt >= retries:
                    raise
                time.sleep(20)
        # 프로젝트 문서를 다시 읽는다 — 스테이지가 되써 넣는 값(outline_rev)이 있다
        doc = {**ws.load_project(pid, slug), "slug": slug}

    b6 = cached_data(pid, slug, "b6-assemble") or {}
    b7 = cached_data(pid, slug, "b7-check") or {}
    return {
        "id": pid, "title": doc.get("title"), "file": b6.get("file"),
        "slides": b6.get("slides"), "clock": b6.get("clock"),
        # ★ 「목표의 몇 %」가 있던 자리다. 목표가 없으니 그 대신 **이 앱의 규약**을
        #   적는다: 시각물이 없는 장이 몇 개인가. 0 이 아니면 3번을 다시 눌러야 한다.
        "bare": len(b6.get("bare") or []),
        "bad": len(b7.get("violations") or []), "cost": round(spent, 2),
    }


def main(argv: List[str]) -> int:
    book = ""
    if "--book" in argv:
        i = argv.index("--book")
        book = argv[i + 1]
        del argv[i:i + 2]
    srcs = [Path(x.strip().strip(chr(34))) for x in argv]
    bad = [p for p in srcs if not p.is_file()]
    if not srcs or bad:
        print(f"읽을 HTML 을 못 찾았습니다: {bad or '(없음)'}")
        print("사용법: python tools/batch.py _context/*.html [--book \"교재 이름\"]")
        return 2

    stamp = time.strftime("%m%d-%H%M")
    log = Log(ws.ROOT / f"_일괄-{stamp}.log")
    n_fig = sum(qdoc.peek(p)["need_figure"] for p in srcs)
    log.say(f"■ {len(srcs)}과목 · 그림을 그려야 할 장 {n_fig}개 "
            f"(호출 {-(-n_fig // 6)}번쯤) · 한 과목에 40~70분")
    log.say(f"  기록: {log.f.name}\n")

    done: List[Dict[str, Any]] = []
    failed: List[str] = []
    t0 = time.time()
    for i, src in enumerate(srcs, start=1):
        doc = find_project(src) or make_project(src, book)
        log.say(f"[{i}/{len(srcs)}] {doc['title']} — {src.name}")
        try:
            r = run_one(doc, log)
            done.append(r)
            log.say(f"   ▶ {r['slides']}장 · 약 {r['clock']} · "
                    f"시각물 없는 장 {r['bare']}개 · 어긋난 장 {r['bad']}개 · "
                    f"${r['cost']:.2f}")
            log.say(f"   ▶ {r['file']}\n")
        except Exception:                               # noqa: BLE001
            failed.append(doc["title"])
            log.say("   ▶ 이 장은 실패했습니다. 다음 장으로 갑니다.")
            log.say(traceback.format_exc(limit=3) + "\n")

    log.say("■ 끝났습니다 — " + f"{(time.time() - t0) / 60:.0f}분 · "
            f"${sum(r['cost'] for r in done):.2f}")
    log.say(f"{'과목':<22}{'장':>6}{'길이':>12}{'빈 장':>7}{'어긋남':>7}{'값':>8}")
    for r in done:
        log.say(f"{(r['title'] or '')[:20]:<22}{r['slides'] or 0:>6}"
                f"{r['clock'] or '':>12}{r['bare']:>7}{r['bad']:>7}"
                f"{'$' + format(r['cost'], '.2f'):>8}")
    for t in failed:
        log.say(f"{t:<22}  실패 — 다시 돌리면 끊긴 자리에서 이어집니다")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
