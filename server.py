# -*- coding: utf-8 -*-
"""작가 에이전트 — 로컬 콘솔 서버.

FastAPI + 무빌드 바닐라 SPA. 구조는 `260812-summary-shocase/server.py` 와 같다.
그 앱은 원고를 **받아서** 발표로 만들고, 이 앱은 그 원고를 **써서** 넘긴다.

    해설요약 HTML  →  [이 앱]  →  강의 원고 HTML(+대본)  →  [발표 쇼케이스]  →  mp4

들어오는 것은 문제집 해설을 정리한 HTML 이고(이미 h2·h3 로 목차가 매겨져 있다),
나가는 것은 장마다 **대본과 시각물이 붙은** 원고 하나다.

★ 자매 앱 `book2summaryhtml`(포트 5187)은 단행본 **PDF** 를 받는다.
  구조가 같고 입력과 길이 규칙만 다르다 — 자세한 것은 README 와
  `core/narration.py` 머리말에.

산출물은 앱 폴더 밖 형제 폴더에 쌓인다 — core/workspace.py 참고.
"""
from __future__ import annotations

import os
import sys
import threading
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import pipeline  # noqa: F401  — import 만으로 여섯 단계가 STAGES 에 붙는다
from core import activity, config, narration as nr, qdoc, workspace as ws
from core.jobs import get_registry
from pipeline.registry import (STAGES, cached_data, outline_of, read_cache,
                               stage_states, total_cost)

APP_DIR = Path(__file__).resolve().parent
STATIC = APP_DIR / "static"

SRC_EXT = {".html", ".htm"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """서버가 실제로 듣기 시작한 뒤에 브라우저를 연다.

    run.bat 에서 `start ""` 로 먼저 열면 부팅(1~3초)을 앞질러
    ERR_CONNECTION_REFUSED 페이지가 뜬다.
    """
    if os.environ.get("SUMMARY2VS_OPEN_BROWSER") == "1":
        port = config.load()["port"]
        threading.Timer(0.8, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    yield


app = FastAPI(title="작가 에이전트", docs_url=None, redoc_url=None, lifespan=lifespan)


# ── 정적 ───────────────────────────────────────────────────────────────────
@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(STATIC / "index.html"))


class FreshStatic(StaticFiles):
    """★ 브라우저 캐시를 끈다.

    이 앱은 무빌드다 — 파일명에 해시가 안 붙으니 브라우저가 예전 .js 를 계속
    쓴다. 고쳐 놓고 "안 고쳐졌는데요" 를 겪지 않으려면 이게 맞다. 로컬에서 도는
    앱이라 캐시로 아낄 게 없다.
    """

    def is_not_modified(self, *a, **kw) -> bool:
        return False                      # 304 도 주지 않는다

    async def get_response(self, path: str, scope):
        r = await super().get_response(path, scope)
        r.headers["cache-control"] = "no-store, must-revalidate"
        return r


app.mount("/static", FreshStatic(directory=str(STATIC)), name="static")


# ── 건강 확인 ──────────────────────────────────────────────────────────────
@app.get("/api/health")
def health() -> Dict[str, Any]:
    import shutil

    from llm.claude_provider import find_cli

    exe = find_cli()
    return {
        "ok": True,
        "app_dir": str(APP_DIR),
        "workspace": ws.describe(),
        "claude_cli": str(exe) if exe else None,
        # 실측(b7)은 node + playwright 가 있어야 돈다. 없으면 그 단계만 건너뛴다.
        "node": shutil.which("node"),
        "python": sys.version.split()[0],
    }


@app.get("/api/settings")
def get_settings() -> Dict[str, Any]:
    cfg = dict(config.load())
    cfg["workspace"] = ws.describe()
    # 새 원고 화면이 「HTML 폴더」 칸을 이 값으로 **채워** 둔다(placeholder 아님)
    cfg["suggest_src_dir"] = config.suggest_src_dir()
    return cfg


@app.post("/api/settings")
def post_settings(patch: Dict[str, Any]) -> Dict[str, Any]:
    cfg = dict(config.save(patch))
    cfg["workspace"] = ws.describe()
    return cfg


# ── 재료 고르기 ────────────────────────────────────────────────────────────
@app.get("/api/scan")
def scan_src(dir: str) -> Dict[str, Any]:
    """폴더 안의 해설요약 HTML 목록. **새 원고 화면이 파일을 고르는 자리다.**

    업로드가 아니라 **서버 폴더 경로**로도 받는다. 파일이 이미 이 PC 에 있으면
    옮길 이유가 없다 — 발표 쇼케이스가 화면녹화 폴더를 받는 방식과 같다.
    """
    p = Path((dir or "").strip().strip('"'))
    if not p.is_dir():
        raise HTTPException(status_code=400, detail=f"폴더가 아닙니다: {p}")
    files = sorted((f for f in p.iterdir()
                    if f.is_file() and f.suffix.lower() in SRC_EXT),
                   key=lambda f: ws.nfc(f.name))
    return {"dir": str(p), "files": [{"path": str(f), "name": f.name,
                                      "kb": round(f.stat().st_size / 1024)}
                                     for f in files]}


@app.post("/api/upload")
async def upload_src(request: Request, name: str) -> Dict[str, Any]:
    """끌어다 놓은 HTML 한 개를 받는다. **본문은 파일 바이트 그대로다.**

    ★ multipart 가 아니라 raw 로 받는다. FastAPI 의 `UploadFile` 은
      `python-multipart` 를 요구하는데, 이 앱은 그 의존성이 없고 얻는 것도 없다 —
      한 요청에 파일 하나면 경계를 파싱할 이유가 없다. 브라우저는 `fetch(body: File)`
      로 그냥 보내면 된다.
    """
    d = ws.inbox_dir()
    p = d / ws.safe_name(name)
    # 같은 이름이 이미 있으면 옆에 앉힌다. 덮어쓰면 이미 그 파일로 만든 원고가
    # 다음에 다시 돌 때 다른 글을 읽게 된다.
    if p.exists():
        stem, ext, i = p.stem, p.suffix, 2
        while p.exists():
            p = d / f"{stem} ({i}){ext}"
            i += 1

    tmp = p.with_suffix(p.suffix + ".part")
    size = 0
    with tmp.open("wb") as f:
        async for chunk in request.stream():
            size += len(chunk)
            f.write(chunk)
    # ★ 매직 바이트로 볼 것이 없다(HTML 은 아무 글자로도 시작할 수 있다). 앞
    #   1KB 에 `<html` 이나 `<!doctype` 가 있는지로 본다 — 엑셀에서 저장한 것이나
    #   PDF 를 잘못 끌어다 놓은 것을 여기서 막는다.
    head = tmp.read_bytes()[:1024].decode("utf-8", "replace").lower()
    if size < 200 or not ("<html" in head or "<!doctype" in head or "<body" in head):
        tmp.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=f"HTML 이 아닙니다: {name}")
    tmp.replace(p)
    return {"path": str(p), "name": p.name, "kb": round(size / 1024)}


@app.get("/api/peek")
def peek_src(path: str) -> Dict[str, Any]:
    """HTML 한 개를 미리 본다 — **넣기 전에 무엇이 들어오는지 보는 자리.**

    ★ 자매 앱의 이 자리는 「앞·뒤로 몇 쪽을 버릴지」 정하는 칸이었다. PDF 에는
      속표지와 판권이 있고 그것이 책마다 달라서 사람이 보고 정해야 했다.
      **여기는 버릴 것이 없다.** 파일이 곧 본문이라, 미리 보기는 정할 것이 아니라
      **확인할 것**이다: 장이 몇 개인가, 표와 그림이 이미 얼마나 있는가.

    ★ 파싱 전체를 돌린다. 밀리초 단위라 미리 보기와 본 실행에서 셈법이 갈릴
      이유가 없다(PDF 의 앞 몇 쪽만 읽었던 것은 PDF 가 느려서였다).
    """
    p = Path((path or "").strip().strip('"'))
    if not (p.is_file() and p.suffix.lower() in SRC_EXT):
        raise HTTPException(status_code=400, detail=f"HTML 이 아닙니다: {p}")
    try:
        out = qdoc.peek(p)
    except Exception as e:                                    # noqa: BLE001
        raise HTTPException(status_code=400,
                            detail=f"읽지 못했습니다: {type(e).__name__}: {e}") from None
    if not out["slides"]:
        raise HTTPException(
            status_code=400,
            detail="장(h3)을 하나도 못 찾았습니다 — 평평한 <body> 에 h2/h3 로 "
                   "적힌 해설요약 HTML 인지 확인하세요")
    out["file"] = str(p)
    out["kb"] = round(p.stat().st_size / 1024)
    return out


# ── 프로젝트 ───────────────────────────────────────────────────────────────
class ProjectIn(BaseModel):
    """★ 자매 앱에 있던 `target_min`·`slide_budget`·`drop_head`·`drop_tail` 넷이
    **없다.** 앞의 둘은 목표 영상 길이와 그것에서 뽑은 장 예산이고(이 앱은 목표를
    걸지 않는다 — `core/narration.py` 머리말), 뒤의 둘은 PDF 앞뒤의 속표지·판권을
    버리는 칸이다(HTML 에는 버릴 것이 없다).
    """
    title: Optional[str] = None        # 이 과목의 이름 — 원고의 h1 이 된다
    book: Optional[str] = None         # 교재·시험 이름 — h1 밑의 한 줄이 된다
    htmls: List[str] = []              # 서버 안의 절대 경로
    id_prefix: Optional[str] = None    # 이름표 앞머리 — `bda1` → `bda1-01-03`
    tone: Optional[str] = None


@app.get("/api/projects")
def list_projects() -> List[Dict[str, Any]]:
    return ws.list_projects()


def _find(pid: int) -> Dict[str, Any]:
    for p in ws.list_projects():
        if p["id"] == pid:
            doc = ws.load_project(pid, p["slug"])
            doc.setdefault("slug", p["slug"])
            return doc
    raise HTTPException(status_code=404, detail="없는 원고입니다")


@app.get("/api/projects/{pid}")
def get_project(pid: int) -> Dict[str, Any]:
    return _find(pid)


@app.post("/api/projects")
def create_project(body: ProjectIn) -> Dict[str, Any]:
    paths = [Path(x.strip().strip('"')) for x in body.htmls if (x or "").strip()]
    good = [p for p in paths if p.is_file() and p.suffix.lower() in SRC_EXT]
    if not good:
        raise HTTPException(status_code=400, detail="읽을 HTML 을 하나는 넣어야 합니다")

    # 제목이 없으면 **파일의 <title> 에서 딴다.** 이 교재는 「1과목 · 빅데이터 분석
    # 기획」처럼 이미 이름이 잘 붙어 있다 — 사람에게 빈 칸을 강요할 이유가 없다.
    title = (body.title or "").strip()
    if not title:
        try:
            title = qdoc.peek(good[0])["title"]
        except Exception:                                     # noqa: BLE001
            title = ""
    title = title or good[0].stem

    # ★ 규칙은 `core/qdoc.py` 에 하나만 있다 — 화면도 거기서 받아 간다.
    prefix = (body.id_prefix or "").strip().lower() or qdoc.id_prefix_of(title)

    pid = ws.next_pid()
    slug = ws.slug(title)
    doc = {
        "id": pid, "slug": slug, "title": title,
        "book": (body.book or "").strip(),
        "htmls": [str(p) for p in good],
        "id_prefix": prefix,
        "tone": (body.tone or "").strip(),
        "outline_rev": 0,
        "created_at": ws._now(),
    }
    ws.save_project(pid, slug, doc)
    return doc


@app.delete("/api/projects/{pid}")
def hide_project(pid: int) -> Dict[str, Any]:
    doc = _find(pid)
    return {"ok": True, "dir": ws.hide_project(pid, doc["slug"]),
            "note": "목록에서 감췄습니다. 폴더는 그대로 있으니 직접 지우세요."}


@app.get("/api/projects/{pid}/stages")
def get_stages(pid: int) -> Dict[str, Any]:
    doc = _find(pid)
    return {"stages": stage_states(pid, doc["slug"], doc),
            "cost_usd": total_cost(pid, doc["slug"])}


# ★ **`/api/projects/{pid}/length` 가 없다.** 자매 앱에는 목표 길이를 읽고 쓰는
#   엔드포인트 둘과 `_length_state()` 헬퍼가 있었다. 이 앱은 목표를 걸지 않는다.
#
#   길이는 여전히 볼 수 있다 — `/stages` 의 b6·b7 캐시에 `say_chars` 와 `clock` 이
#   들어 있고, 현황판이 그것을 읽는다. **재는 것과 판정하는 것은 다르다.**


@app.get("/api/projects/{pid}/activity")
def get_activity(pid: int) -> Dict[str, Any]:
    doc = _find(pid)
    return activity.build(pid, doc["slug"], doc)


# ── 목차 ───────────────────────────────────────────────────────────────────
@app.get("/api/projects/{pid}/outline")
def get_outline(pid: int) -> Dict[str, Any]:
    """**손편집을 얹은** 목차. 화면과 원고가 같은 것을 보게 하는 유일한 출처다."""
    doc = _find(pid)
    o = outline_of(pid, doc["slug"])
    says = (cached_data(pid, doc["slug"], "b3-say") or {}).get("says") or {}
    fig = cached_data(pid, doc["slug"], "b4-figure") or {}
    figs = fig.get("figures") or {}
    tabs = fig.get("tables") or {}
    check = {v["id"]: v for v in
             ((cached_data(pid, doc["slug"], "b7-check") or {}).get("violations") or [])}

    slides = []
    for s in o.get("slides") or []:
        did = s["data_id"]
        blocks = s.get("blocks") or []
        one = says.get(did) or {}
        # 손편집한 `say` 가 있으면 그것, 없으면 b3 가 쓴 것.
        say = (s.get("say") or "").strip() or (one.get("say") or "")
        slides.append({
            **s, "say": say,
            "kind": s.get("kind") or one.get("kind") or "",
            "visual_note": s.get("visual_note") or one.get("visual_note") or "",
            "lines": sum(qdoc.block_lines(b) for b in blocks) + 1,
            "has_svg": bool(figs.get(did) or s.get("svg")),
            # ★ 이 앱에서 사람이 목차 화면에서 가장 자주 확인하는 것: **이 장에
            #   시각물이 있는가.** 표는 몸통 안에 있고 그림은 밖에 있어서 한 곳에서
            #   합쳐 보여 주지 않으면 장마다 두 군데를 봐야 한다.
            "has_table": bool(tabs.get(did)
                              or any(b["kind"] == "table" for b in blocks)),
            "say_chars": nr.count(say),
            "flags": (check.get(did) or {}).get("flags") or [],
            "height": (check.get(did) or {}).get("height"),
        })
    return {"ready": bool(slides), "title": o.get("title") or doc.get("title"),
            "groups": o.get("groups") or [], "slides": slides,
            "dropped": o.get("dropped") or [], "rev": doc.get("outline_rev") or 0}


class OverrideIn(BaseModel):
    patch: Dict[str, Any]


@app.post("/api/projects/{pid}/overrides")
def post_overrides(pid: int, body: OverrideIn) -> Dict[str, Any]:
    """손편집 저장(sparse deep-merge). 스테이지를 다시 돌려도 이건 살아남는다."""
    doc = _find(pid)
    cur = ws.load_overrides(pid, doc["slug"])

    def merge(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(a)
        for k, v in (b or {}).items():
            out[k] = (merge(out.get(k, {}), v)
                      if isinstance(v, dict) and isinstance(out.get(k), dict) else v)
        return out

    ws.save_overrides(pid, doc["slug"], merge(cur, body.patch))

    # ★ 손편집도 **뒤 단계를 낡게 만든다.** 오버라이드 파일은 스테이지 해시에 안
    #   들어가서, 세는 값 하나를 프로젝트에 두고 b3·b6 이 그걸 읽게 한다. 안 그러면
    #   제목을 고쳐 놓고도 "할 일 없음" 이 떠서, 고친 채로 내보내게 된다.
    doc["outline_rev"] = int(doc.get("outline_rev") or 0) + 1
    ws.save_project(pid, doc["slug"], doc)
    return {"ok": True, "outline_rev": doc["outline_rev"]}


# ── 이미지 프롬프트 — **이 앱에서 뺐다** ───────────────────────────────────
#
# 2026-08-14 결정: 그림 지시는 다른 에이전트가 만든다. 여기 있던 두 엔드포인트
# (`GET /api/projects/{pid}/prompts` · `POST …/prompts/{data_id}`)와 그것을 쓰던
# 화면(`static/js/image.js`)이 같이 빠졌다. 원장을 다루던 코드는 `core/ledger.py`
# 에 그대로 있다 — 되살릴 때 이 자리에 다시 붙이면 된다(git 이력에 통째로 있다).


# ── 원고 미리보기 · 내려받기 ───────────────────────────────────────────────
@app.get("/preview/{pid}")
def preview(pid: int):
    """조립된 원고를 그대로 띄운다. 화면의 미리보기 틀이 이걸 iframe 으로 문다."""
    doc = _find(pid)
    f = Path((cached_data(pid, doc["slug"], "b6-assemble") or {}).get("file") or "")
    if not f.is_file():
        return PlainTextResponse("아직 원고가 없습니다. 조립(5번)을 먼저 돌리세요",
                                 status_code=404)
    return FileResponse(str(f), media_type="text/html; charset=utf-8",
                        headers={"cache-control": "no-store"})


@app.get("/api/projects/{pid}/files")
def list_files(pid: int) -> Dict[str, Any]:
    doc = _find(pid)
    d = ws.step_dir(pid, doc["slug"], "export", create=False)
    if not d.is_dir():
        return {"dir": str(d), "files": [], "bak": []}

    def rows(folder: Path) -> List[Dict[str, Any]]:
        return [{"name": f.name, "kb": round(f.stat().st_size / 1024)}
                for f in sorted(folder.iterdir()) if f.is_file()] if folder.is_dir() else []

    # 넘기는 것과 안 넘기는 것을 **폴더로 가른다.** 위 칸에 있는 것이 곧 넘길 것이다.
    return {"dir": str(d), "files": rows(d), "bak": rows(d / "bak")}


@app.get("/api/projects/{pid}/files/{name}")
def get_file(pid: int, name: str, bak: bool = False):
    doc = _find(pid)
    d = ws.step_dir(pid, doc["slug"], "export", create=False)
    f = ws.safe_child(d / "bak" if bak else d, name)
    if not f:
        raise HTTPException(status_code=404, detail="없는 파일입니다")
    return FileResponse(str(f), filename=f.name)


# ── 실행 ───────────────────────────────────────────────────────────────────
@app.post("/api/projects/{pid}/stages/{stage}/run")
def run_stage(pid: int, stage: str, force: bool = False) -> Dict[str, Any]:
    doc = _find(pid)
    spec = STAGES.get(stage)
    if spec is None:
        raise HTTPException(status_code=404, detail=f"모르는 단계: {stage}")
    if spec.run is None:
        raise HTTPException(status_code=501, detail=f"{spec.label} 은 아직 구현 전입니다")

    reg = get_registry()
    try:
        job = reg.start(
            project_id=pid, stage=stage, label=spec.label,
            work=lambda j: spec.run(j, pid, doc["slug"], doc, force=force),
        )
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    return job.to_dict()


@app.get("/api/jobs/running")
def job_running() -> Dict[str, Any]:
    j = get_registry().any_running()
    return j.to_dict() if j else {"running": False}


@app.get("/api/jobs/{job_id}")
def job_get(job_id: str) -> Dict[str, Any]:
    j = get_registry().get(job_id)
    if j is None:
        raise HTTPException(status_code=404, detail="없는 잡입니다")
    return j.to_dict()


@app.post("/api/jobs/{job_id}/cancel")
def job_cancel(job_id: str) -> Dict[str, Any]:
    j = get_registry().get(job_id)
    if j is None:
        raise HTTPException(status_code=404, detail="없는 잡입니다")
    j.cancel()
    return j.to_dict()


# ── 오류 봉투 ──────────────────────────────────────────────────────────────
@app.exception_handler(Exception)
def on_error(_req, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=500,
                        content={"detail": f"{type(exc).__name__}: {exc}"})
