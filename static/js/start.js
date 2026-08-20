/* 새 원고 만들기 — **끌어다 놓고, 무엇이 들어오는지 보고, 단추.**
 *
 * 자매 앱(`book2summaryhtml`)의 이 화면은 셋을 물었다:
 *
 *     PDF 를 끌어다 놓는다  →  몇 분짜리로 만들지 고른다  →  단추를 누른다
 *
 * 가운데가 없어졌다. **목표 길이를 안 걸기 때문이다**(까닭은 core/narration.py).
 * 그 자리에 들어온 것은 고를 것이 아니라 **볼 것**이다 — 이 파일에 장이 몇 개이고
 * 표와 그림이 이미 얼마나 있는지. 그것이 곧 「돈이 얼마 드는가」이기도 하다:
 * 시각물이 없는 장 수 × (1/6 호출) 이 그림 단계의 값이다.
 *
 *     해설요약 HTML 을 끌어다 놓는다  →  들어올 것을 확인한다  →  단추를 누른다
 *
 * ★ 브라우저는 **끌어다 놓은 파일의 진짜 경로를 안 알려 준다**(Electron 이 아니다).
 *   그래서 바이트를 서버로 올려 workspace 의 `_받은HTML/` 에 앉힌다. 파일이 이미
 *   이 PC 에 있는 사람을 위해 **폴더에서 고르기**는 「자세히」에 남겨 뒀다.
 *
 * ★ 숫자는 **하나도 여기서 계산하지 않는다.** 서버가 `/api/peek` 에 실어 준 것을
 *   그대로 깐다. 화면이 「장 88개」라 해 놓고 파이프라인은 딴 수를 세는 일이 없어야
 *   하는데, 그것을 보장하는 유일한 방법은 세는 자리를 한 곳에 두는 것이다
 *   (core/qdoc.py — 화면과 b1 이 같은 함수를 부른다).
 */
"use strict";

import { el, api, icon, toast, debounce } from "./util.js";
import { state, invalidate } from "./store.js";
import { navigate } from "./shell.js";

export const meta = {
  title: "새 원고 만들기",
  subtitle: "해설요약 HTML 을 끌어다 놓으면, 장마다 대본과 그림이 붙습니다",
};

let files = [];              // 고른 것 — {path, name, kb}. 경로는 전부 서버 안의 것
let picked = new Set();      // 고른 경로
let peeked = {};             // {경로: 미리 읽은 결과}

function field(label, name, value, hint) {
  const f = el("div", "sfield");
  f.appendChild(el("label", "sfield-lb", label));
  const i = el("input");
  i.name = name;
  i.value = value == null ? "" : value;
  f.appendChild(i);
  if (hint) f.appendChild(el("div", "sfield-hint", hint));
  return f;
}

export function mount(root) {
  const page = el("div", "spage");
  files = []; picked = new Set(); peeked = {};

  // ── 1. 끌어다 놓기 ───────────────────────────────────────────────────
  const drop = el("label", "drop");
  const pick = el("input");
  pick.type = "file";
  pick.accept = ".html,.htm,text/html";
  pick.multiple = true;
  pick.hidden = true;
  // ★ **무엇을 넣는 앱인지**를 여기 적는다. 자매 앱은 단행본 PDF 를 받는다 —
  //   그것을 여기 끌어다 놓으면 「HTML 이 아닙니다」로 막히지만, 막히기 전에
  //   알려 주는 것이 낫다.
  drop.append(
    icon("upload", 30),
    el("div", "drop-big", "문제집 해설요약 HTML 을 여기에 끌어다 놓으세요"),
    el("div", "drop-sub",
      "AI 아바타가 강의할 슬라이드 원고가 나옵니다 · 장마다 대본과 시각물이 붙습니다 · "
      + "눌러서 골라도 됩니다 · 여러 과목을 놓으면 원고가 여러 편 생깁니다"),
    pick);
  page.appendChild(drop);

  const listBox = el("div", "droplist");
  page.appendChild(listBox);

  // ── 2. 무엇이 들어오는가 ─────────────────────────────────────────────
  const peekBox = el("div", "lentab");
  page.appendChild(peekBox);

  // ── 자세히 — **매번 답이 같은 것들.** 접어 둔다 ──────────────────────
  const more = el("details", "more");
  more.appendChild(el("summary", null, "자세히 — 이름 · 말투 · 폴더에서 고르기"));

  const form3 = el("form", "sform");
  form3.appendChild(field("교재 이름", "book", "",
    "원고의 h1 밑에 한 줄로 적힙니다. 예: 빅데이터분석기사 필기"));
  form3.appendChild(field("이 과목의 이름", "title", "",
    "원고의 h1 이 되고, 발표 표지가 됩니다. 비우면 파일의 <title> 을 씁니다"));
  form3.appendChild(field("이름표 앞머리", "id_prefix", "",
    "q1 → q1-01-03 (1묶음 3장). 한 번 정하면 안 바꾸는 값입니다 — "
    + "그림 파일이 여기 매달립니다"));
  form3.appendChild(field("말투 주문", "tone", "", "선택 — 비워도 됩니다"));
  more.appendChild(form3);

  // 파일이 이미 이 PC 에 있는 사람 — 넷을 하나씩 끌어다 놓을 이유가 없다
  const scanForm = el("form", "sform");
  scanForm.appendChild(field("폴더에서 고르기", "dir", "",
    "이 PC 에 이미 있는 HTML 폴더 경로. 올리지 않고 그 자리에서 읽습니다"));
  more.appendChild(scanForm);
  const scanBox = el("div", "pdflist");
  more.appendChild(scanBox);
  page.appendChild(more);

  // ── 실행 ─────────────────────────────────────────────────────────────
  const foot = el("div", "sfoot");
  foot.appendChild(el("div", "sfoot-note", "만들기만 합니다. 돈은 안 듭니다."));
  const go = el("button", "btn primary lg");
  go.type = "button";
  go.disabled = true;
  go.append(icon("arrowRight", 15), el("span", null, "원고 만들기"));
  foot.appendChild(go);
  page.appendChild(foot);
  root.appendChild(page);

  const sync = () => { go.disabled = picked.size === 0; };

  /* ── 미리 보기 ─────────────────────────────────────────────────────
   *
   * 자매 앱의 「목표 길이 표」가 있던 자리다. 고르는 표가 아니라 **확인하는 표**다.
   * 확인할 것은 둘이다:
   *
   *   1. 장이 제대로 잡혔는가 — 묶음마다 몇 장인지가 원문과 맞는가
   *   2. 시각물을 얼마나 만들어야 하는가 — 이 앱에서 돈이 드는 자리가 그것이다
   */
  function drawPeek() {
    peekBox.innerHTML = "";
    const first = [...picked][0];
    const pk = first && peeked[first];
    if (!pk) return;

    const head = el("div", "sfield-hint");
    head.append(el("b", null, pk.title || "(제목 없음)"),
      document.createTextNode(
        ` — 묶음 ${pk.groups}개 · 장 ${pk.slides}개 · 본문 `
        + `${(pk.chars || 0).toLocaleString()}자 · 문번 ${pk.qn}개`));
    peekBox.appendChild(head);

    const row = el("div", "lenrow hd");
    ["이미 있는 것", "표", "그림", "풀이 예시", "만들 그림"]
      .forEach((t) => row.appendChild(el("span", null, t)));
    peekBox.appendChild(row);

    const val = el("div", "lenrow ro");
    const first2 = el("span", "len-min");
    first2.append(el("b", null, `${pk.tables + pk.svgs}장`));
    val.appendChild(first2);
    val.append(
      el("span", null, `${pk.tables}장`),
      el("span", null, `${pk.svgs}개`),
      el("span", null, `${pk.examples}개`),
      el("span", null, `${pk.need_figure}장`));
    peekBox.appendChild(val);

    peekBox.appendChild(el("div", "sfield-hint",
      `장마다 표 아니면 그림이 하나씩 있어야 합니다. 지금 ${pk.tables + pk.svgs}장이 `
      + `채워져 있고, **${pk.need_figure}장**을 그림 단계에서 만듭니다 — `
      + `여섯 장씩 묶어 부르니 호출 ${Math.ceil(pk.need_figure / 6)}번쯤입니다. `
      + `여기까지는 돈이 안 듭니다.`));

    // 묶음 목록 — 어느 묶음이 큰지가 여기서 보인다. 스물 넘는 묶음은 한 편으로
    // 묶기에 크다는 신호이지만, **자동으로 쪼개지 않는다**(원문 구조를 따른다).
    const big = (pk.outline || []).filter((g) => g.slides >= 15);
    for (const g of pk.outline || []) {
      const r = el("div", "lenrow sm");
      r.append(el("span", null, `${g.num}. ${g.title}`),
               el("span", null, `${g.slides}장`),
               el("span", null, g.n ? `문항 ${g.n}` : ""));
      peekBox.appendChild(r);
    }
    if (big.length) {
      peekBox.appendChild(el("div", "sfield-hint",
        `묶음 ${big.map((g) => `「${g.title}」(${g.slides}장)`).join(" · ")} 이 큽니다 — `
        + `원문 구조를 그대로 따르므로 그대로 한 편에 들어갑니다.`));
    }
    for (const w of pk.warnings || []) {
      peekBox.appendChild(el("div", "step-warn", w));
    }
  }

  /* 고른 파일이 바뀌면 「자세히」 칸들을 **덮어쓴다.** 손대 놓은 칸은 안 건드린다 */
  const touched = new Set();
  for (const f of [form3.book, form3.title, form3.id_prefix])
    f.addEventListener("input", () => touched.add(f.name));

  function fill(path) {
    const pk = peeked[path];
    if (!pk) return;
    for (const [k, v] of Object.entries({title: pk.title,
                                         id_prefix: pk.id_prefix})) {
      if (!touched.has(k) && v) form3[k].value = v;
    }
    drawPeek();
  }

  // ── 고른 파일 목록 ───────────────────────────────────────────────────
  function drawList() {
    listBox.innerHTML = "";
    for (const f of files) {
      const on = picked.has(f.path);
      const row = el("button", "pdfrow" + (on ? " on" : ""));
      row.type = "button";
      row.append(el("span", "pdf-name", f.name), el("span", "pdf-mb", `${f.kb}KB`));
      row.onclick = () => {
        if (on) picked.delete(f.path);
        else picked.add(f.path);
        drawList(); sync(); loadPeek();
      };
      listBox.appendChild(row);
    }
    if (picked.size > 1) {
      listBox.appendChild(el("div", "sfield-hint",
        `${picked.size}개를 골랐습니다 — 원고 ${picked.size}편이 따로 만들어집니다. `
        + "이름과 장 수는 파일마다 따로 잡힙니다."));
    }
  }

  // ── 올리기 ───────────────────────────────────────────────────────────
  async function take(list) {
    const htmls = Array.from(list).filter((f) => /\.html?$/i.test(f.name));
    if (!htmls.length) {
      toast("HTML 만 됩니다", "err");
      return;
    }
    drop.classList.add("busy");
    for (const f of htmls) {
      const row = el("div", "droprow");
      row.append(el("span", "pdf-name", f.name),
                 el("span", "pdf-mb", `${Math.round(f.size / 1024)}KB 올리는 중…`));
      listBox.appendChild(row);
      try {
        // ★ api() 를 안 쓴다 — 그것은 본문을 JSON 으로 만든다. 여기는 바이트다.
        const res = await fetch(`/api/upload?name=${encodeURIComponent(f.name)}`,
                                {method: "POST", body: f});
        if (!res.ok) throw new Error(((await res.json()).detail) || res.statusText);
        const up = await res.json();
        if (!files.some((x) => x.path === up.path)) files.push(up);
        picked.add(up.path);
      } catch (e) {
        row.className = "srun-line err";
        row.textContent = `${f.name}: ${e.message || e}`;
        continue;
      }
      row.remove();
    }
    drop.classList.remove("busy");
    drawList(); sync(); loadPeek();
  }

  drop.addEventListener("click", () => pick.click());
  pick.addEventListener("change", () => { take(pick.files); pick.value = ""; });
  for (const ev of ["dragenter", "dragover"]) {
    drop.addEventListener(ev, (e) => {
      e.preventDefault();
      drop.classList.add("over");
    });
  }
  for (const ev of ["dragleave", "drop"]) {
    drop.addEventListener(ev, () => drop.classList.remove("over"));
  }
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    take(e.dataTransfer.files);
  });
  // 화면 아무 데나 놓아도 받는다. 브라우저가 HTML 을 **열어 버리는 것**을 막는 뜻도 있다.
  page.addEventListener("dragover", (e) => e.preventDefault());
  page.addEventListener("drop", (e) => {
    e.preventDefault();
    if (!drop.contains(e.target)) take(e.dataTransfer.files);
  });

  // ── 미리 읽기 ────────────────────────────────────────────────────────
  const loadPeek = debounce(async () => {
    const first = [...picked][0];
    if (!first) {
      peekBox.innerHTML = "";
      return;
    }
    peekBox.innerHTML = "";
    peekBox.appendChild(el("div", "sfield-hint", "읽는 중…"));
    try {
      const r = await api(`/api/peek?path=${encodeURIComponent(first)}`);
      peeked[first] = r;
      fill(first);
    } catch (e) {
      peekBox.innerHTML = "";
      peekBox.appendChild(el("div", "srun-line err", String(e.message || e)));
    }
  }, 250);

  // ── 폴더에서 고르기 (자세히 안) ──────────────────────────────────────
  const scan = async (dir) => {
    scanBox.innerHTML = "";
    if (!dir) return;
    scanBox.appendChild(el("div", "side-empty", "훑는 중…"));
    try {
      const r = await api(`/api/scan?dir=${encodeURIComponent(dir)}`);
      scanBox.innerHTML = "";
      for (const f of r.files || []) {
        const row = el("button", "pdfrow");
        row.type = "button";
        row.append(el("span", "pdf-name", f.name), el("span", "pdf-mb", `${f.kb}KB`));
        row.onclick = () => {
          if (!files.some((x) => x.path === f.path)) files.push(f);
          picked.add(f.path);
          drawList(); sync(); loadPeek();
        };
        scanBox.appendChild(row);
      }
      if (!(r.files || []).length) {
        scanBox.appendChild(el("div", "side-empty", "이 폴더에 HTML 이 없습니다."));
      }
    } catch (e) {
      scanBox.innerHTML = "";
      scanBox.appendChild(el("div", "srun-line err", String(e.message || e)));
    }
  };
  scanForm.dir.addEventListener("input",
    debounce(() => scan((scanForm.dir.value || "").trim()), 500));

  // ── 만들기 ───────────────────────────────────────────────────────────
  go.onclick = async () => {
    go.disabled = true;
    const list = files.filter((f) => picked.has(f.path));
    let first = null;
    try {
      for (const [i, f] of list.entries()) {
        // 첫 번째만 「자세히」에 적은 값을 쓴다. 나머지는 파일에서 딴다 —
        // 여러 개를 고른 사람은 "과목마다 한 편" 을 원하는 것이지, 같은 제목이
        // 붙은 여러 편을 원하는 게 아니다. 교재 이름과 말투는 넷이 같으므로 물린다.
        const pk = peeked[f.path] || {};
        const body = i === 0 ? {
          title: (form3.title.value || "").trim() || pk.title || "",
          id_prefix: (form3.id_prefix.value || "").trim() || pk.id_prefix || "",
        } : {title: "", id_prefix: ""};
        const p = await api("/api/projects", {
          method: "POST",
          body: {...body, htmls: [f.path],
                 book: (form3.book.value || "").trim(),
                 tone: (form3.tone.value || "").trim()},
        });
        if (first === null) first = p.id;
      }
      invalidate();
      state.projectId = first;
      toast(list.length > 1 ? `원고 ${list.length}편을 만들었습니다`
                            : "만들었습니다. 현황판에서 1번부터 누르세요");
      navigate("/board");
    } catch (e) {
      toast(String(e.message || e), "err");
      go.disabled = false;
    }
  };
}
