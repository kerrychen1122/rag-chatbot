"use strict";

const state = {
  kbs: [], rooms: [], chatMode: false, maxKbs: 3, maxRooms: 4, docs: [], videos: [], managing: null,
  room: null, day: null, conversations: [], streaming: false, ready: false,
};
const $ = (id) => document.getElementById(id);

// ---------- console log for testers ----------
// Errors are always printed. Detailed logs (every API call, each step of an answer) are printed
// when debug mode is on: add ?debug=1 to the address, or run rag.debug(true) in the console.
// Every request carries a request id (also in the server log: search Render → Logs for it).
// Passwords, keys and file contents are never printed.
const devlog = {
  on: new URLSearchParams(location.search).get("debug") === "1" || localStorage.getItem("rag-debug") === "1",
  newId: () => "req_" + Array.from(crypto.getRandomValues(new Uint8Array(4)), (b) => b.toString(16).padStart(2, "0")).join(""),
  // Which layer failed, so a tester can tell what kind of problem it is.
  kind(status) {
    if (status === 0) return "網路";
    if (status === 401) return "登入";
    if (status === 403) return "權限";
    if (status === 404) return "找不到";
    if (status === 413 || (status >= 400 && status < 500)) return "輸入";
    if (status === 502 || status === 503 || status === 504) return "伺服器暫停";
    return "伺服器";
  },
  info(...args) { if (this.on) console.info(...args); },
  error(kind, what, detail, rid) {
    console.error(`%c[錯誤・${kind}]%c ${what} → ${detail}  請求編號 ${rid}`, "color:#c00;font-weight:bold", "");
  },
};
if (new URLSearchParams(location.search).get("debug") === "1") localStorage.setItem("rag-debug", "1");
window.rag = {
  debug(on = true) {
    devlog.on = Boolean(on);
    localStorage.setItem("rag-debug", devlog.on ? "1" : "0");
    return devlog.on ? "詳細紀錄已開啟（重新整理後仍保留）" : "詳細紀錄已關閉";
  },
};
if (devlog.on) console.info("%c[RAG] 詳細紀錄已開啟，輸入 rag.debug(false) 關閉", "color:#2563eb;font-weight:bold");

class ApiError extends Error {
  constructor(message, { status, kind, requestId }) {
    super(message);
    Object.assign(this, { status, kind, requestId, logged: true });
  }
}

// Unexpected JavaScript errors: print them with a clear tag so testers can tell them from server errors.
window.addEventListener("error", (e) => console.error(`%c[錯誤・前端]%c ${e.message}（${e.filename}:${e.lineno}）`,
  "color:#c00;font-weight:bold", ""));
window.addEventListener("unhandledrejection", (e) => {
  if (!(e.reason && e.reason.logged)) {
    console.error("%c[錯誤・前端]%c 未處理的錯誤：", "color:#c00;font-weight:bold", "", e.reason);
  }
});

async function api(path, options = {}) {
  const rid = devlog.newId();
  const method = (options.method || "GET").toUpperCase();
  const started = performance.now();
  let res;
  try {
    res = await fetch(path, { ...options, headers: { ...(options.headers || {}), "X-Request-ID": rid } });
  } catch (err) {
    devlog.error("網路", `${method} ${path}`, `連不到伺服器（${err.message}）。伺服器可能正在休眠喚醒中，請稍候再試`, rid);
    throw new ApiError("連不到伺服器，請稍候再試。", { status: 0, kind: "網路", requestId: rid });
  }
  const ms = Math.round(performance.now() - started);
  const id = res.headers.get("X-Request-ID") || rid;
  if (res.status === 401) {
    devlog.error("登入", `${method} ${path}`, "401 未登入或登入逾時，轉到登入頁", id);
    window.location.href = "/login";
    throw new ApiError("請先登入。", { status: 401, kind: "登入", requestId: id });
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const kind = devlog.kind(res.status);
    const message = data.error || "發生錯誤，請再試一次。";
    devlog.error(kind, `${method} ${path}`, `${res.status}「${message}」（${ms}ms）`, id);
    // Server errors show the id on screen too, so it ends up in the tester's screenshot.
    throw new ApiError(res.status >= 500 && !message.includes(id) ? `${message}（請求編號 ${id}）` : message,
      { status: res.status, kind, requestId: id });
  }
  devlog.info(`%c[API]%c ${method} ${path} → ${res.status}（${ms}ms）${id}`, "color:#16a34a", "");
  return data;
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  }
  for (const child of children) if (child) node.append(child);
  return node;
}

function formatTime(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

function formatSize(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

// ---------- knowledge bases ----------

async function loadKbs() {
  state.kbs = await api("/api/kbs");
  const box = $("kb-options");
  box.replaceChildren();
  if (!state.kbs.length) box.append(el("p", { class: "doc-empty", text: "還沒有資料庫，請在下方新增。" }));
  for (const kb of state.kbs) {
    const manage = el("button", { class: "btn btn-secondary", type: "button", text: "管理",
      "aria-label": `管理資料庫 ${kb.name}` });
    manage.addEventListener("click", () => openKbManager(kb.id));
    const del = el("button", { class: "btn btn-danger", type: "button", text: "刪除",
      "aria-label": `刪除資料庫 ${kb.name}` });
    del.addEventListener("click", () => confirmDeleteKb(kb));
    box.append(
      el("div", { class: "kb-option kb-option-plain" },
        el("span", { class: "kb-title", text: `📁 ${kb.name}` }),
        el("span", { class: "kb-count", text: `📄 ${kb.doc_count}　🎬 ${kb.video_count}` }),
        el("span", { class: "kb-actions" }, manage, del),
        el("span", { class: "kb-meta",
          text: `門檻 ${kb.threshold.toFixed(2)}｜無資料時 AI 回復：${kb.ai_fallback ? "開" : "關"}` }))
    );
  }
  updateKbCreateState();
  await loadRooms();
}

// At most state.maxKbs knowledge bases per account: lock the create form when the limit is reached.
function updateKbCreateState() {
  const full = state.kbs.length >= state.maxKbs;
  $("kb-name").disabled = full;
  $("kb-create-btn").disabled = full;
  $("kb-name").placeholder = full
    ? `已達上限 ${state.maxKbs} 個資料庫`
    : `新資料庫名稱（${state.kbs.length}/${state.maxKbs}）`;
}

// The KBs searched in the current chat room: the ones ticked under that room.
function searchedKbIds() {
  const room = currentRoom();
  if (!room) return [];
  return room.kb_ids.filter((id) => state.kbs.some((kb) => kb.id === id));
}

// Question box is disabled until the room has a KB to search; searched KBs with no content are flagged.
function updateAskState() {
  const textarea = $("question");
  const button = $("ask-btn");
  const ids = searchedKbIds();
  const hasSelection = ids.length > 0 && !state.streaming;
  textarea.disabled = !ids.length;
  button.disabled = !hasSelection;
  textarea.placeholder = ids.length
    ? "輸入問題，Enter 送出，Shift+Enter 換行"
    : !state.rooms.length ? "請先在左側「💬 聊天室」新增一個聊天室"
    : !state.kbs.length ? "請先在左側新增資料庫"
    : "請先在左側聊天室底下勾選至少一個資料庫";
  $("chat-toggle").disabled = !ids.length;

  if (!ids.length && typeof voice !== "undefined" && voice.active) {
    voice.stop();
    setChatMode(false);
  }

  const empty = state.kbs.filter((kb) => ids.includes(kb.id) && kb.count === 0);
  const warning = $("empty-kb-warning");
  if (empty.length) {
    warning.textContent = `⚠ ${empty.map((kb) => `「${kb.name}」`).join("、")}資料庫還沒有文件或影片，請按「管理」加入。`;
    warning.hidden = false;
  } else {
    warning.textContent = "";
    warning.hidden = true;
  }
}
function confirmAction(title, text, onConfirm, okLabel = "刪除") {
  const dialog = $("confirm-dialog");
  $("confirm-title").textContent = title;
  $("confirm-text").textContent = text;
  const ok = $("confirm-ok");
  ok.textContent = typeof okLabel === "string" ? okLabel : "刪除";
  const cancel = $("confirm-cancel");
  const close = () => { ok.onclick = null; cancel.onclick = null; dialog.close(); };
  cancel.onclick = close;
  ok.onclick = async () => {
    close();
    await onConfirm();
    await refreshAll();
  };
  dialog.showModal();
  cancel.focus();
}

function confirmDeleteKb(kb) {
  const parts = [];
  if (kb.doc_count) parts.push(`${kb.doc_count} 份文件`);
  if (kb.video_count) parts.push(`${kb.video_count} 部影片`);
  const files = parts.length ? `，以及裡面的 ${parts.join("、")}` : "";
  confirmAction("刪除資料庫", `確定要刪除資料庫「${kb.name}」${files}嗎？刪除後無法復原。`, async () => {
    try {
      await api(`/api/kbs/${kb.id}`, { method: "DELETE" });
      setKbStatus(`已刪除資料庫「${kb.name}」。`, "msg-success");
    } catch (err) {
      setKbStatus(`刪除失敗：${err.message}`, "msg-error");
    }
  });
}

function setStatus(id, text, cls) {
  const status = $(id);
  status.className = `pane-status ${cls || ""}`.trim();
  status.textContent = text;
}

function setKbStatus(text, cls) {
  const status = $("kb-status");
  status.className = cls || "";
  status.textContent = text;
}

$("kb-create-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("kb-name");
  const name = input.value.trim();
  if (!name) {
    input.focus();
    return setKbStatus("請輸入資料庫名稱。", "msg-error");
  }
  if (state.kbs.length >= state.maxKbs) {
    return setKbStatus(`每個帳號最多只能建立 ${state.maxKbs} 個資料庫，請先刪除不需要的資料庫。`, "msg-error");
  }
  if (state.kbs.some((kb) => kb.name.toLowerCase() === name.toLowerCase())) {
    input.focus();
    return setKbStatus(`已經有名為「${name}」的資料庫了，請換一個名稱。`, "msg-error");
  }
  const btn = $("kb-create-btn");
  btn.disabled = true;
  try {
    const kb = await api("/api/kbs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    input.value = "";
    setKbStatus(`已新增資料庫「${kb.name}」，按「管理」加入文件或影片。`, "msg-success");
    await refreshAll();
  } catch (err) {
    setKbStatus(`新增失敗：${err.message}`, "msg-error");
  } finally {
    updateKbCreateState();
  }
});

async function loadContent() {
  let queue;
  [state.docs, state.videos, queue] = await Promise.all([
    api("/api/documents"), api("/api/videos"),
    api("/api/video-jobs").catch(() => ({ enabled: false, worker_online: false, jobs: [] })),
  ]);
  state.queue = queue;
}

// Queued videos are handled by the worker on the user's computer: check again every few seconds while the
// manager is open and something is still waiting, so a finished video appears by itself.
let queueTimer = null;
function watchQueue() {
  clearTimeout(queueTimer);
  const waiting = (state.queue?.jobs || []).some((j) => j.status !== "failed");
  if (state.managing === null || !waiting) return;
  queueTimer = setTimeout(async () => {
    if (state.managing === null) return;
    const before = state.videos.length;
    try {
      await loadContent();
      if (state.videos.length !== before) await loadKbs();  // the video counts changed
      renderKbManager();
    } catch { /* try again next time */ }
    watchQueue();
  }, 8000);
}

const JOB_STATUS = { queued: "排隊中", working: "你的電腦處理中…", failed: "失敗" };

function renderQueue(kb) {
  const queue = state.queue || { jobs: [] };
  const jobs = queue.jobs.filter((j) => j.kb_id === kb.id);
  $("video-queue").hidden = !jobs.length;
  const online = queue.worker_online;
  $("worker-state").textContent = online ? "● worker 在線" : "○ worker 離線：請在你的電腦啟動 worker";
  $("worker-state").className = `worker-state ${online ? "is-online" : "is-offline"}`;
  $("job-list").replaceChildren(...jobs.map((job) => {
    const failed = job.status === "failed";
    const sub = failed ? `失敗：${job.error || "原因不明"}` : `${JOB_STATUS[job.status] || job.status}・${job.created_at.slice(0, 16).replace("T", " ")}`;
    const link = el("a", { href: job.url, target: "_blank", rel: "noopener noreferrer", text: `▶ ${job.video_id}` });
    const btn = el("button", { class: "btn btn-secondary", type: "button", text: failed ? "移除" : "取消",
                               "aria-label": `${failed ? "移除" : "取消"}排隊影片 ${job.video_id}` });
    btn.addEventListener("click", async () => {
      try {
        await api(`/api/video-jobs/${job.id}`, { method: "DELETE" });
        setStatus("video-status", failed ? "已移除。" : "已取消排隊。", "msg-success");
      } catch (err) {
        setStatus("video-status", `操作失敗：${err.message}`, "msg-error");
      }
      await refreshAll();
    });
    return el("li", {}, el("span", { class: "item-main" }, link,
      el("span", { class: `item-sub job-${job.status}`, text: sub })), btn);
  }));
  watchQueue();
}

async function refreshAll() {
  await loadKbs();
  if (state.managing !== null) {
    if (!state.kbs.some((kb) => kb.id === state.managing)) return closeKbManager();
    await loadContent().catch(() => {});
    renderKbManager();
  }
}

// ---------- knowledge base manager: documents / videos / settings ----------

const TABS = ["docs", "videos", "settings"];

function selectTab(name) {
  for (const tab of TABS) {
    const button = $(`tab-${tab}`);
    const on = tab === name;
    button.setAttribute("aria-selected", String(on));
    button.tabIndex = on ? 0 : -1;
    $(`pane-${tab}`).hidden = !on;
  }
}

TABS.forEach((name, index) => {
  const button = $(`tab-${name}`);
  button.addEventListener("click", () => selectTab(name));
  button.addEventListener("keydown", (event) => {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    const next = TABS[(index + step + TABS.length) % TABS.length];
    selectTab(next);
    $(`tab-${next}`).focus();
  });
});

async function openKbManager(kbId) {
  state.managing = kbId;
  for (const id of ["upload-status", "video-status", "settings-status"]) setStatus(id, "");
  $("video-url").value = "";
  $("upload-file").value = "";
  selectTab("docs");
  $("doc-list").replaceChildren(el("li", { class: "doc-empty", text: "載入中…" }));
  $("video-list").replaceChildren();
  const kb = state.kbs.find((k) => k.id === kbId);
  $("kb-dialog-title").textContent = `資料庫：${kb.name}`;
  fillSettings(kb);
  $("kb-dialog").showModal();
  try {
    await loadContent();
    renderKbManager();
  } catch (err) {
    $("doc-list").replaceChildren(el("li", { class: "msg-error", text: `無法載入：${err.message}` }));
  }
}

function closeKbManager() {
  state.managing = null;
  if ($("kb-dialog").open) $("kb-dialog").close();
}

$("kb-dialog-close").addEventListener("click", closeKbManager);
$("kb-dialog").addEventListener("close", () => { state.managing = null; });

function managedKb() {
  return state.kbs.find((kb) => kb.id === state.managing);
}

function renderKbManager() {
  const kb = managedKb();
  if (!kb) return;
  $("kb-dialog-title").textContent = `資料庫：${kb.name}`;
  $("tab-docs").textContent = `📄 文件（${kb.doc_count}）`;
  $("tab-videos").textContent = `🎬 影片（${kb.video_count}）`;

  const docList = $("doc-list");
  docList.replaceChildren();
  const docs = state.docs.filter((d) => d.kb_id === kb.id);
  if (!docs.length) docList.append(el("li", { class: "doc-empty", text: "這個資料庫還沒有文件。" }));
  for (const doc of docs) {
    const name = doc.has_file
      ? el("a", { href: `/api/documents/${doc.id}/file`, target: "_blank", rel: "noopener", text: doc.file_name })
      : el("span", { text: doc.file_name });
    const pages = doc.page_count ? `${doc.page_count} 頁・` : "";
    const sub = `${pages}${formatSize(doc.size_bytes)}・${doc.uploaded_at.slice(0, 10)}`
      + (doc.has_file ? "" : "・舊版上傳，未保存原始檔");
    const del = el("button", { class: "btn btn-danger", type: "button", text: "刪除", "aria-label": `刪除 ${doc.file_name}` });
    del.addEventListener("click", () => confirmAction("刪除文件",
      `確定要從「${kb.name}」刪除「${doc.file_name}」嗎？刪除後無法復原。`, async () => {
        try {
          await api(`/api/documents/${doc.id}`, { method: "DELETE" });
          setStatus("upload-status", `已刪除「${doc.file_name}」。`, "msg-success");
        } catch (err) {
          setStatus("upload-status", `刪除失敗：${err.message}`, "msg-error");
        }
      }));
    docList.append(el("li", {}, el("span", { class: "item-main" }, name, el("span", { class: "item-sub", text: sub })), del));
  }

  renderQueue(kb);
  const videoList = $("video-list");
  videoList.replaceChildren();
  const videos = state.videos.filter((v) => v.kb_id === kb.id);
  if (!videos.length) videoList.append(el("li", { class: "doc-empty", text: "這個資料庫還沒有影片。" }));
  for (const video of videos) {
    const link = el("a", { href: video.url, target: "_blank", rel: "noopener noreferrer", text: `▶ ${video.title}` });
    const sub = `字幕：${video.language || "未知"}・長度約 ${formatTime(video.duration_seconds)}・${video.added_at.slice(0, 10)}`;
    const del = el("button", { class: "btn btn-danger", type: "button", text: "刪除", "aria-label": `刪除影片 ${video.title}` });
    del.addEventListener("click", () => confirmAction("刪除影片",
      `確定要從「${kb.name}」刪除影片「${video.title}」嗎？`, async () => {
        try {
          await api(`/api/videos/${video.id}`, { method: "DELETE" });
          setStatus("video-status", `已刪除影片「${video.title}」。`, "msg-success");
        } catch (err) {
          setStatus("video-status", `刪除失敗：${err.message}`, "msg-error");
        }
      }));
    const view = el("button", { class: "btn btn-secondary", type: "button", text: "逐字稿", "aria-label": `看影片 ${video.title} 的逐字稿` });
    view.addEventListener("click", () => openTranscript(video));
    videoList.append(el("li", {}, el("span", { class: "item-main" }, link, el("span", { class: "item-sub", text: sub })),
      el("span", { class: "item-actions" }, view, del)));
  }
}

function fillSettings(kb) {
  $("kb-threshold").value = kb.threshold;
  $("kb-threshold-value").textContent = kb.threshold.toFixed(2);
  $("kb-ai-fallback").checked = kb.ai_fallback;
}

$("kb-threshold").addEventListener("input", (event) => {
  $("kb-threshold-value").textContent = Number(event.target.value).toFixed(2);
});

$("settings-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const kb = managedKb();
  if (!kb) return;
  const btn = $("settings-save");
  btn.disabled = true;
  try {
    const saved = await api(`/api/kbs/${kb.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ threshold: Number($("kb-threshold").value), ai_fallback: $("kb-ai-fallback").checked }),
    });
    fillSettings(saved);
    setStatus("settings-status",
      `已儲存：門檻 ${saved.threshold.toFixed(2)}，無資料時 AI 回復${saved.ai_fallback ? "開啟" : "關閉"}。`, "msg-success");
    await refreshAll();
  } catch (err) {
    setStatus("settings-status", `儲存失敗：${err.message}`, "msg-error");
  } finally {
    btn.disabled = false;
  }
});

// Must match the server's config.ALLOWED_EXTENSIONS (a test checks they agree).
const UPLOAD_TYPES = [".pdf", ".docx", ".txt", ".md", ".jpg", ".jpeg", ".png", ".webp"];

$("upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const kb = managedKb();
  const fileInput = $("upload-file");
  const file = fileInput.files[0];
  if (!kb) return;
  if (!file) return setStatus("upload-status", "請選擇檔案。", "msg-error");
  const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
  if (!UPLOAD_TYPES.includes(ext)) {
    return setStatus("upload-status", "只支援 PDF、Word（.docx）、TXT、MD，以及 JPG／PNG／WEBP 照片。", "msg-error");
  }
  if (file.size > 20 * 1024 * 1024) return setStatus("upload-status", "檔案超過 20 MB 上限。", "msg-error");

  const form = new FormData();
  form.append("kb_id", String(kb.id));
  form.append("file", file);
  const btn = $("upload-btn");
  btn.disabled = true;
  setStatus("upload-status", `「${file.name}」上傳與索引中…`);
  try {
    const result = await api("/api/documents", { method: "POST", body: form });
    let msg = `「${result.file_name}」${result.replaced ? "已更新" : "上傳完成"}，共 ${result.chunks} 個段落。`;
    if (result.pages_without_text.length) msg += ` 第 ${result.pages_without_text.join("、")} 頁沒有可擷取的文字。`;
    setStatus("upload-status", msg, "msg-success");
    fileInput.value = "";
    await refreshAll();
  } catch (err) {
    setStatus("upload-status", `上傳失敗：${err.message}`, "msg-error");
  } finally {
    btn.disabled = false;
  }
});

$("video-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const kb = managedKb();
  const input = $("video-url");
  const url = input.value.trim();
  if (!kb) return;
  if (!url) {
    input.focus();
    return setStatus("video-status", "請貼上 YouTube 影片網址。", "msg-error");
  }
  const btn = $("video-btn");
  btn.disabled = true;
  input.disabled = true;
  setStatus("video-status", "讀取影片字幕中，可能需要幾秒鐘…");
  try {
    const result = await api("/api/videos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kb_id: kb.id, url }),
    });
    if (result.queued) {
      setStatus("video-status", result.worker_online
        ? "網站讀不到這部影片，已排進佇列，你的電腦會接手處理，完成後自動出現在清單。"
        : "網站讀不到這部影片，已排進佇列。你電腦上的 worker 目前離線，啟動後就會開始處理。", "msg-success");
    } else {
      setStatus("video-status", `已加入「${result.title}」（字幕：${result.language}），共 ${result.chunks} 個段落。`, "msg-success");
    }
    input.value = "";
    await refreshAll();
  } catch (err) {
    setStatus("video-status", `加入失敗：${err.message}`, "msg-error");
  } finally {
    btn.disabled = false;
    input.disabled = false;
  }
});

// The video's transcript as stored (subtitles or AI transcription); each time opens YouTube there.
let transcriptText = "";

async function openTranscript(video) {
  const body = $("transcript-body");
  $("transcript-title").textContent = `逐字稿：${video.title}`;
  $("transcript-meta").textContent = "";
  body.replaceChildren(el("p", { class: "doc-empty", text: "載入中…" }));
  transcriptText = "";
  $("transcript-copy").disabled = true;
  $("transcript-dialog").showModal();
  try {
    const data = await api(`/api/videos/${video.id}/transcript`);
    $("transcript-meta").textContent = `來源：${data.language || "未知"}・共 ${data.passages.length} 段・點時間可從該處播放`;
    body.replaceChildren(...data.passages.map((p) => el("p", {},
      el("a", { class: "transcript-time", href: `${data.url}&t=${p.start}s`, target: "_blank",
                rel: "noopener noreferrer", text: formatTime(p.start), "aria-label": `從 ${formatTime(p.start)} 開始播放` }),
      el("span", { text: p.text }))));
    if (!data.passages.length) body.replaceChildren(el("p", { class: "doc-empty", text: "這部影片沒有逐字稿內容。" }));
    transcriptText = data.passages.map((p) => `[${formatTime(p.start)}] ${p.text}`).join("\n\n");
    $("transcript-copy").disabled = !transcriptText;
  } catch (err) {
    body.replaceChildren(el("p", { class: "msg-error", text: `讀取逐字稿失敗：${err.message}` }));
  }
}

$("transcript-close").addEventListener("click", () => $("transcript-dialog").close());
$("transcript-copy").addEventListener("click", async () => {
  const btn = $("transcript-copy");
  try {
    await navigator.clipboard.writeText(transcriptText);
    btn.textContent = "已複製";
  } catch {
    btn.textContent = "複製失敗";
  }
  setTimeout(() => { btn.textContent = "複製全文"; }, 1500);
});

// ---------- chat rooms & daily records ----------
// The user makes their own chat rooms and ticks which knowledge bases each one searches.
// A room keeps one record per day: new questions always go into today's record.

const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

function currentRoom() {
  return state.rooms.find((r) => r.key === state.room) || null;
}

function roomLabel() {
  const room = currentRoom();
  return room ? `💬 ${room.name}` : "💬 聊天室";
}

async function loadRooms() {
  try {
    state.rooms = await api("/api/rooms");
  } catch (err) {
    setRoomStatus(`無法載入聊天室：${err.message}`, "msg-error");
  }
  resolveRoom();
  renderRoomList();
  updateRoomCreateState();
  updateAskState();
  if (state.ready && state.day) updateChatHead();
}

// At most state.maxRooms chat rooms per account: lock the create form when the limit is reached.
function updateRoomCreateState() {
  const full = state.rooms.length >= state.maxRooms;
  $("room-name").disabled = full;
  $("room-create-btn").disabled = full;
  $("room-name").placeholder = full
    ? `已達上限 ${state.maxRooms} 個聊天室`
    : `新聊天室名稱（${state.rooms.length}/${state.maxRooms}）`;
}

function setRoomStatus(text, cls = "") {
  const status = $("room-status");
  status.className = cls;
  status.textContent = text;
}

// Pick a valid room (e.g. after the current room was deleted).
function resolveRoom() {
  if (state.rooms.some((r) => r.key === state.room)) return;
  const saved = localStorage.getItem("chat-room");
  state.room = state.rooms.some((r) => r.key === saved) ? saved : (state.rooms[0]?.key || null);
  state.day = null;
  if (state.ready) loadDays();
}

function renderRoomList() {
  const list = $("room-list");
  list.replaceChildren();
  if (!state.rooms.length) {
    list.append(el("li", { class: "doc-empty", text: "還沒有聊天室，請在下方輸入名稱新增。" }));
    return;
  }
  for (const room of state.rooms) {
    const on = room.key === state.room;
    const names = room.kb_ids.map((id) => state.kbs.find((kb) => kb.id === id)?.name).filter(Boolean);
    const pick = el("button", { class: "room-pick", type: "button", "aria-current": on ? "true" : "false" },
      el("span", { class: "room-name", text: `💬 ${room.name}` }),
      el("span", { class: "room-kbs", text: names.length ? names.join("・") : "尚未勾選資料庫" }));
    pick.addEventListener("click", () => selectRoom(room.key));
    const item = el("li", { class: on ? "room-item room-item-on" : "room-item" }, pick);
    if (on) item.append(roomSettings(room));
    list.append(item);
  }
}

// The selected room's KB checkboxes plus rename / delete.
function roomSettings(room) {
  const box = el("div", { class: "room-settings" });
  if (!state.kbs.length) {
    box.append(el("p", { class: "hint", text: "還沒有資料庫可以勾選，請先在上方新增資料庫。" }));
  } else {
    const fs = el("fieldset", { class: "room-kb-boxes" }, el("legend", { text: "這個聊天室要查詢的資料庫：" }));
    for (const kb of state.kbs) {
      const id = `room-${room.id}-kb-${kb.id}`;
      const checkbox = el("input", { type: "checkbox", id, value: kb.id });
      checkbox.checked = room.kb_ids.includes(kb.id);
      checkbox.disabled = state.streaming;
      checkbox.addEventListener("change", () => saveRoomKbs(room, kb.id, checkbox.checked));
      fs.append(el("div", { class: "room-kb-box" }, checkbox, el("label", { for: id, text: kb.name })));
    }
    box.append(fs);
  }
  const rename = el("button", { class: "link-btn", type: "button", text: "✏️ 改名" });
  rename.addEventListener("click", () => renameRoom(room));
  const del = el("button", { class: "link-btn link-danger", type: "button", text: "🗑 刪除聊天室" });
  del.addEventListener("click", () => confirmDeleteRoom(room));
  box.append(el("div", { class: "room-tools" }, rename, del));
  return box;
}

async function saveRoomKbs(room, kbId, on) {
  const ids = on ? [...new Set([...room.kb_ids, kbId])] : room.kb_ids.filter((id) => id !== kbId);
  try {
    const updated = await api(`/api/rooms/${room.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kb_ids: ids }),
    });
    state.rooms = state.rooms.map((r) => (r.id === updated.id ? updated : r));
    setRoomStatus("");
  } catch (err) {
    setRoomStatus(`儲存失敗：${err.message}`, "msg-error");
  }
  renderRoomList();
  updateAskState();
  // Today's empty record shows a summary of the ticked KBs; refresh it.
  if (!state.conversations.some((c) => c.day === state.day)) showWelcome();
}

async function renameRoom(room) {
  const name = window.prompt("新的聊天室名稱：", room.name);
  if (name === null || !name.trim() || name.trim() === room.name) return;
  try {
    await api(`/api/rooms/${room.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name.trim() }),
    });
    setRoomStatus(`已改名為「${name.trim()}」。`, "msg-success");
    await loadRooms();
  } catch (err) {
    setRoomStatus(`改名失敗：${err.message}`, "msg-error");
  }
}

function confirmDeleteRoom(room) {
  confirmAction("刪除聊天室", `確定要刪除「${room.name}」聊天室和它所有日期的聊天紀錄嗎？刪除後無法復原（資料庫本身不受影響）。`, async () => {
    try {
      await api(`/api/rooms/${room.id}`, { method: "DELETE" });
      setRoomStatus(`已刪除聊天室「${room.name}」。`, "msg-success");
      await loadRooms();
    } catch (err) {
      setRoomStatus(`刪除失敗：${err.message}`, "msg-error");
    }
  });
}

$("room-create-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("room-name");
  const name = input.value.trim();
  if (!name) {
    input.focus();
    return setRoomStatus("請輸入聊天室名稱。", "msg-error");
  }
  const btn = $("room-create-btn");
  btn.disabled = true;
  try {
    // A new room starts with no knowledge base ticked; tick the ones to search below it.
    const room = await api("/api/rooms", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, kb_ids: [] }),
    });
    input.value = "";
    setRoomStatus(`已新增聊天室「${room.name}」，請在底下勾選要查詢的資料庫。`, "msg-success");
    state.room = room.key;
    localStorage.setItem("chat-room", room.key);
    state.day = null;
    await loadRooms();
    await loadDays();
  } catch (err) {
    setRoomStatus(`新增失敗：${err.message}`, "msg-error");
  } finally {
    btn.disabled = false;
    updateRoomCreateState();
  }
});

async function selectRoom(room) {
  if (state.streaming || room === state.room) return;
  state.room = room;
  localStorage.setItem("chat-room", room);
  state.day = null;
  renderRoomList();
  updateAskState();
  await loadDays();
}
// Taiwan date (UTC+8), the same day boundary the server uses.
function todayTw() {
  return new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
}

function dayLabel(day, long = false) {
  const [y, m, d] = day.split("-").map(Number);
  const weekday = WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  const base = `${m}/${d}（${weekday}）`;
  const diff = Math.round((Date.parse(todayTw()) - Date.parse(day)) / 86400000);
  const prefix = diff === 0 ? "今天" : diff === 1 ? "昨天" : "";
  if (long) return `${prefix ? `${prefix}・` : ""}${y} 年 ${base}`;
  return prefix ? `${prefix} ${base}` : base;
}

function timeLabel(iso) {
  if (!iso) return new Date().toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false });
  return new Date(iso).toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Taipei" });
}

// The room's daily records. Opens today's record (empty if nothing was asked today yet).
async function loadDays(openDay = null) {
  const room = state.room;
  if (!room) {
    state.conversations = [];
    state.day = todayTw();
    renderDayList();
    updateChatHead();
    return showEmptyChat(emptyText());
  }
  let list = [];
  try {
    list = await api(`/api/conversations?room=${encodeURIComponent(room)}`);
  } catch (err) {
    showEmptyChat(`無法載入聊天紀錄：${err.message}`);
  }
  if (room !== state.room) return; // switched again meanwhile
  state.conversations = list;
  await openDay_(openDay || todayTw());
}

function renderDayList() {
  const list = $("day-list");
  list.replaceChildren();
  const today = todayTw();
  const days = state.conversations.map((c) => c.day);
  if (!days.includes(today)) days.unshift(today); // today is always there to ask in
  for (const day of [...new Set(days)]) {
    const count = state.conversations.filter((c) => c.day === day).reduce((n, c) => n + c.message_count, 0);
    const on = day === state.day;
    const btn = el("button", { class: "day-item", type: "button", "aria-current": on ? "date" : "false" },
      el("span", { class: "day-name", text: dayLabel(day) }),
      el("span", { class: "day-count", text: count ? `${Math.ceil(count / 2)} 則問答` : "尚無對話" }));
    btn.addEventListener("click", () => { if (!state.streaming) openDay_(day); });
    list.append(el("li", {}, btn));
  }
}

function showEmptyChat(text) {
  $("messages").replaceChildren(el("p", { class: "empty-chat", id: "empty-chat", text }));
}

function emptyText() {
  if (!state.rooms.length) return "先在左側「💬 聊天室」輸入名稱新增一個聊天室，再勾選要查詢的資料庫。";
  if (!state.kbs.length) return "先在左側新增資料庫並上傳文件，再回到聊天室勾選它開始提問。";
  const names = searchedKbIds().map((id) => state.kbs.find((kb) => kb.id === id).name);
  return names.length ? `今天還沒有對話。直接輸入問題，Chatbot 會從「${names.join("」「")}」資料庫找答案。`
    : "這個聊天室還沒有勾選資料庫。請在左側聊天室底下勾選要查詢的資料庫。";
}
function updateChatHead() {
  const isToday = state.day === todayTw();
  $("chat-room-name").textContent = roomLabel();
  $("chat-day-name").textContent = dayLabel(state.day, true);
  $("day-today").hidden = isToday;
  $("day-delete").hidden = !state.conversations.some((c) => c.day === state.day);
}

// Show one day's record of the current room.
async function openDay_(day, highlightId = null) {
  state.day = day;
  renderDayList();
  updateChatHead();
  const records = state.conversations.filter((c) => c.day === day).sort((a, b) => a.id - b.id);
  if (!records.length) return showWelcome();
  let items = [];
  try {
    for (const c of records) items = items.concat(await api(`/api/conversations/${c.id}/messages`));
  } catch (err) {
    return showEmptyChat(`無法載入這天的紀錄：${err.message}`);
  }
  if (state.day !== day) return;
  $("messages").replaceChildren();

  for (const m of items) {
    if (m.role === "user") {
      const row = addMessage(userRow(m.content, m.created_at));
      row.dataset.mid = m.id;
      if (m.meta.heard) row.querySelector(".msg-col").append(correctedNote(m.meta.heard));
    } else {
      const row = addMessage(botRow(m.created_at));
      row.dataset.mid = m.id;
      for (const notice of m.meta.notices || []) row.content.append(noticeCard(notice));
      const card = answerCard({ ...m.meta, content: m.content });
      row.content.append(card);
      if (m.meta.followups && day === todayTw()) card.append(followupBox(m.meta.followups));
    }
  }
  if (day !== todayTw()) {
    addMessage(el("p", { class: "chat-system", text: `以上是 ${dayLabel(day)} 的紀錄。送出新問題會記在今天的紀錄裡。` }));
  }
  const box = $("messages");
  box.scrollTop = box.scrollHeight;
  // Opened from a search result: bring that message into view and flash it.
  const target = highlightId && box.querySelector(`[data-mid="${Number(highlightId)}"]`);
  if (target) {
    target.scrollIntoView({ block: "center" });
    target.classList.add("msg-found");
    setTimeout(() => target.classList.remove("msg-found"), 2500);
  }
}

// ---------- Suggested questions: one row at the top while today's record is still empty ----------

const MAX_SUGGESTIONS = 5;

async function showWelcome() {
  const kbs = searchedKbIds().map((id) => state.kbs.find((k) => k.id === id)).filter((kb) => kb.count);
  if (!kbs.length) return showEmptyChat(emptyText());
  const room = state.room;
  const day = state.day;
  const row = el("div", { class: "suggest-row" }, el("span", { class: "suggest-loading", text: "正在準備建議問題…" }));
  const wrap = el("div", { id: "empty-chat", class: "suggest-wrap" }, row);
  $("messages").replaceChildren(wrap);

  // The AI-made questions of every ticked KB (cached on the server), taken in turn so each KB is represented.
  const lists = await Promise.all(kbs.map((kb) => api(`/api/kbs/${kb.id}/overview`)
    .then((data) => data.questions || []).catch(() => [])));
  if (state.room !== room || state.day !== day || !document.body.contains(wrap)) return;
  const picked = [];
  for (let i = 0; picked.length < MAX_SUGGESTIONS && lists.some((l) => i < l.length); i++) {
    for (const list of lists) {
      if (i < list.length && picked.length < MAX_SUGGESTIONS && !picked.includes(list[i])) picked.push(list[i]);
    }
  }
  if (!picked.length) return showEmptyChat(emptyText());

  row.replaceChildren(el("span", { class: "suggest-title", text: "💡 試著問" }));
  for (const q of picked) {
    const btn = el("button", { class: "followup-btn suggest-btn", type: "button", text: q, title: q });
    btn.addEventListener("click", () => {
      if (state.streaming || $("question").disabled) return;
      $("question").value = q;
      $("ask-form").requestSubmit();
    });
    row.append(btn);
  }
}
$("day-today").addEventListener("click", () => {
  if (!state.streaming) openDay_(todayTw());
});

$("day-delete").addEventListener("click", () => {
  const records = state.conversations.filter((c) => c.day === state.day);
  if (!records.length) return;
  confirmAction("刪除聊天紀錄", `確定要刪除「${roomLabel().replace(/^\S+\s/, "")}」聊天室 ${dayLabel(state.day)} 的全部紀錄嗎？刪除後無法復原。`, async () => {
    try {
      for (const c of records) await api(`/api/conversations/${c.id}`, { method: "DELETE" });
      await loadDays();
    } catch (err) {
      addMessage(el("div", { class: "card card-error", role: "alert", text: `✖ 刪除失敗：${err.message}` }));
    }
  }, false);
});

// ---------- chat window rows ----------

function userRow(text, time) {
  const bubble = el("div", { class: "bubble-user", text });
  const row = el("div", { class: "msg-row msg-user" },
    el("div", { class: "msg-col" }, bubble, el("span", { class: "msg-time", text: timeLabel(time) })));
  row.bubble = bubble;
  return row;
}

function botRow(time) {
  const content = el("div", { class: "msg-content" });
  const row = el("div", { class: "msg-row msg-bot" },
    el("div", { class: "bot-avatar", "aria-hidden": "true", text: "🤖" }),
    el("div", { class: "msg-col" }, content, el("span", { class: "msg-time", text: timeLabel(time) })));
  row.content = content;
  return row;
}

function correctedNote(heard) {
  return el("span", { class: "bubble-corrected", text: `語音辨識為「${heard}」，已自動校正` });
}

// ---------- answer rendering ----------

function addMessage(node) {
  $("empty-chat")?.remove();
  const box = $("messages");
  box.append(node);
  box.scrollTop = box.scrollHeight;
  return node;
}

function noticeCard(text) {
  return el("div", { class: "card card-notice", role: "note", text: `ℹ ${text}` });
}

// A centred system line in the chat window (not part of the saved record).
function systemLine(text, error = false) {
  return el("p", { class: error ? "chat-system chat-system-error" : "chat-system", role: error ? "alert" : "note", text });
}

// Answers are shown as plain text: drop Markdown emphasis/heading marks the AI may add.
function plain(text) {
  return (text || "").replace(/\*\*|__|^#+\s*/gm, "");
}

function bigrams(text) {
  const s = normalize(text);
  const set = new Set();
  for (let i = 0; i < s.length - 1; i++) set.add(s.slice(i, i + 2));
  return set;
}

// Source highlight: the sentences the answer is based on get a yellow background,
// and the question's key words inside the passage are underlined.
function highlightedPassage(text, answer, terms) {
  const sentences = text.match(/[^。！？!?；;\n]+[。！？!?；;]?/g) || [text];
  const answerGrams = bigrams(answer);
  const scores = sentences.map((s) => {
    const grams = bigrams(s);
    if (grams.size < 4) return 0;
    let hit = 0;
    for (const g of grams) if (answerGrams.has(g)) hit++;
    return hit / grams.size;
  });
  const best = Math.max(0, ...scores);
  const lowered = (terms || []).filter((t) => t.length >= 2 || /[一-鿿]/.test(t));
  const termPattern = lowered.length
    ? new RegExp(`(${lowered.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi")
    : null;
  const quote = el("blockquote", { class: "source-text" });
  sentences.forEach((sentence, i) => {
    const strong = best >= 0.3 && scores[i] >= Math.max(0.3, best * 0.75);
    const span = el("span", strong ? { class: "hl-sentence" } : {});
    if (termPattern) {
      for (const part of sentence.split(termPattern)) {
        if (!part) continue;
        termPattern.lastIndex = 0;
        span.append(termPattern.test(part) ? el("mark", { class: "hl-term", text: part }) : document.createTextNode(part));
        termPattern.lastIndex = 0;
      }
    } else {
      span.textContent = sentence;
    }
    quote.append(span);
  });
  return quote;
}

function sourceLink(s) {
  if (s.kind === "video" && s.url) {
    return el("a", { href: s.url, target: "_blank", rel: "noopener noreferrer", text: `▶ 從 ${formatTime(s.start)} 開始播放` });
  }
  if (!s.document_id) return null;
  const url = `/api/documents/${s.document_id}/file`;
  if (s.file_type === ".pdf") {
    return el("a", { href: `${url}#page=${s.page || 1}`, target: "_blank", rel: "noopener", text: `📖 開啟原檔第 ${s.page || 1} 頁` });
  }
  if (s.file_type === ".docx") return el("a", { href: url, text: "⬇ 下載原始 Word 檔" });
  return el("a", { href: url, target: "_blank", rel: "noopener", text: /\.(jpe?g|png|webp)$/.test(s.file_type) ? "🖼 開啟照片" : "📄 開啟原始檔" });
}

function renderSources(sources, answer) {
  const wrap = el("div", { class: "sources" }, el("div", { class: "sources-title", text: "出處" }));
  sources.forEach((s, i) => {
    const isVideo = s.kind === "video";
    const isImage = /\.(jpe?g|png|webp)$/.test(s.file_type || "");
    const where = isVideo ? `，影片 ${formatTime(s.start)} 處` : (s.page ? `，第 ${s.page} 頁` : "");
    const below = s.threshold !== undefined && s.score < s.threshold ? "｜低於門檻，但回答有引用此段" : "";
    const parts = (s.semantic === null || s.semantic === undefined ? ""
      : `（關鍵詞 ${s.keyword.toFixed(2)}・語意 ${s.semantic.toFixed(2)}）`)
      + (s.rerank !== undefined ? `，AI 評分 ${s.rerank}/10` : "");
    const icon = isVideo ? "🎬 " : isImage ? "🖼 " : "📄 ";
    const body = el("div", { class: "source-body" }, highlightedPassage(s.text, answer, s.terms));
    const link = sourceLink(s);
    if (link) body.append(el("div", { class: "source-link" }, link));
    wrap.append(el("details", {},
      el("summary", { text: `[${s.n || i + 1}] ${icon}${s.file_name}（${s.kb_name}${where}，相關度 ${s.score.toFixed(2)}${parts}${below}）` }),
      body));
  });
  return wrap;
}

const CARD_CLASS = { kb: "card card-kb", ai: "card card-ai", none: "card card-none", error: "card card-error" };

// A finished answer card.
function answerCard(result) {
  const text = plain(result.content);
  if (result.type === "kb") {
    return el("div", { class: CARD_CLASS.kb },
      el("div", { class: "card-label", text: "📚 資料庫回答" }),
      result.search_note ? el("div", { class: "search-note", text: result.search_note }) : null,
      el("div", { class: "card-text", text }),
      result.sources && result.sources.length ? renderSources(result.sources, text) : null);
  }
  if (result.type === "ai") {
    return el("div", { class: CARD_CLASS.ai },
      el("div", { class: "card-text", text }),
      el("div", { class: "ai-footer", text: `⚠ ${result.label || "此為 AI 回復"}（資料庫中找不到相關答案）`
        + (result.data_source ? `｜${result.data_source}` : "") }));
  }
  if (result.type === "none") {
    return el("div", { class: CARD_CLASS.none },
      el("div", { class: "card-text", text }),
      el("div", { class: "none-footer", text: `ℹ ${result.label || ""}` }));
  }
  return el("div", { class: CARD_CLASS.error, role: "alert", text: `✖ ${text}` });
}

function followupBox(questions) {
  const box = el("div", { class: "followups" }, el("div", { class: "followups-title", text: "你可能還想問：" }));
  for (const q of questions) {
    const btn = el("button", { class: "followup-btn", type: "button", text: q });
    btn.addEventListener("click", () => {
      if (state.streaming || $("question").disabled) return;
      $("question").value = q;
      $("ask-form").requestSubmit();
    });
    box.append(btn);
  }
  return box;
}

// Read newline-delimited JSON events from a streamed response.
async function* readEvents(res) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let newline;
    while ((newline = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, newline).trim();
      buffer = buffer.slice(newline + 1);
      if (line) yield JSON.parse(line);
    }
  }
  if (buffer.trim()) yield JSON.parse(buffer);
}

// Enter sends, Shift+Enter starts a new line, as the placeholder says. While an input method is still
// composing (注音 / 倉頡 candidates), Enter picks the candidate and must not send.
$("question").addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  if (!$("ask-btn").disabled) $("ask-form").requestSubmit();
});

$("ask-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.streaming) return;
  const textarea = $("question");
  const question = textarea.value.trim();
  if (!question) return;
  const kbIds = searchedKbIds();
  if (!kbIds.length) {
    addMessage(el("p", { class: "chat-system chat-system-error", role: "alert", text: "請先在左側聊天室勾選至少一個資料庫。" }));
    return;
  }
  // New questions always go into today's record.
  if (state.day !== todayTw()) await openDay_(todayTw());
  const userEl = addMessage(userRow(question));
  if (voice.active) userEl.querySelector(".msg-col").prepend(el("span", { class: "msg-badge", text: "🎤 語音提問" }));
  textarea.value = "";
  const row = addMessage(botRow());
  const loading = el("div", { class: "card card-loading", text: "思考中…" });
  row.content.append(loading);
  state.streaming = true;
  updateAskState();

  let answered = null;
  let card = null;
  let bodyEl = null;
  let text = "";
  const box = $("messages");
  const follow = () => { if (box.scrollHeight - box.scrollTop - box.clientHeight < 160) box.scrollTop = box.scrollHeight; };
  let rid = devlog.newId();
  const started = performance.now();
  const at = () => `${((performance.now() - started) / 1000).toFixed(1)}s`;
  const label = `[提問] ${question.length > 30 ? question.slice(0, 30) + "…" : question}（聊天室：${roomLabel()}）`;
  if (devlog.on) console.groupCollapsed(`%c${label}`, "color:#2563eb;font-weight:bold");
  try {
    let res;
    try {
      res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Request-ID": rid },
        body: JSON.stringify({ room: state.room, question, kb_ids: kbIds, spoken: voice.active }),
      });
    } catch (err) {
      devlog.error("網路", "POST /api/ask", `連不到伺服器（${err.message}）`, rid);
      throw Object.assign(new Error("連不到伺服器，請稍候再試。"), { logged: true });
    }
    rid = res.headers.get("X-Request-ID") || rid;
    devlog.info(`請求編號 ${rid}，搜尋的資料庫 ID：${JSON.stringify(kbIds)}`);
    if (res.status === 401) {
      devlog.error("登入", "POST /api/ask", "401 未登入或登入逾時，轉到登入頁", rid);
      window.location.href = "/login";
      return;
    }
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      const message = data.error || "發生錯誤，請再試一次。";
      devlog.error(devlog.kind(res.status), "POST /api/ask", `${res.status}「${message}」`, rid);
      throw Object.assign(new Error(res.status >= 500 && !message.includes(rid) ? `${message}（請求編號 ${rid}）` : message),
        { logged: true });
    }
    for await (const ev of readEvents(res)) {
      if (ev.event === "status") devlog.info(`${at()}  ${ev.text}`);
      else if (ev.event === "debug" && devlog.on) {
        const s = ev.search;
        console.info(`${at()}  搜尋結果：候選 ${s.candidates} 段` +
          (s.rewritten ? `，改寫為「${s.rewritten}」` : "") +
          (s.keywords ? `，關鍵字 ${JSON.stringify(s.keywords)}` : "") +
          (s.reranked ? `，AI 重新排序 ${s.reranked} 段` : "") +
          (s.empty_kbs.length ? `，空的資料庫：${s.empty_kbs.join("、")}` : ""));
        if (s.top.length) console.table(s.top.map((p) => ({ 資料庫: p.kb, 來源: p.file, 頁: p.page ?? "", 相關度: p.score,
          門檻: p.threshold, "達門檻": p.score >= p.threshold ? "✔" : "✖", "AI 評分": p.rerank ?? "" })));
      } else if (ev.event === "answer") devlog.info(`${at()}  開始回答，類型：${ev.type}`);
      else if (ev.event === "done") {
        devlog.info(`${at()}  完成：類型 ${ev.type}${ev.label ? `（${ev.label}）` : ""}，出處 ${(ev.sources || []).length} 筆，訊息編號 ${ev.message_id}`);
        if (ev.type === "error") devlog.error("AI", "POST /api/ask", `回答失敗「${ev.content}」`, rid);
      } else if (ev.event === "followups") devlog.info(`${at()}  推薦追問 ${ev.questions.length} 題`);
      if (ev.event === "start") {
        if (ev.heard) {
          // Speech recognition misheard some words and they were corrected before searching.
          userEl.bubble.textContent = ev.question;
          userEl.querySelector(".msg-col").append(correctedNote(ev.heard));
          if (voice.active) avatar.showUser(ev.question);
        }
      } else if (ev.event === "status") {
        loading.textContent = ev.text; // which retrieval step is running
      } else if (ev.event === "answer") {
        loading.remove();
        for (const notice of ev.notices || []) row.content.append(noticeCard(notice));
        bodyEl = el("div", { class: "card-text streaming" });
        card = el("div", { class: CARD_CLASS[ev.type] || CARD_CLASS.kb },
          ev.type === "kb" ? el("div", { class: "card-label", text: "📚 資料庫回答" }) : null, bodyEl);
        row.content.append(card);
        follow();
      } else if (ev.event === "delta") {
        text += ev.text;
        if (bodyEl) {
          bodyEl.textContent = plain(text);
          follow();
        }
      } else if (ev.event === "done") {
        loading.remove();
        const finished = answerCard(ev);
        if (card) card.replaceWith(finished);
        else row.content.append(finished);
        card = finished;
        answered = ev;
        voice.afterAnswer(answered); // start speaking now; follow-ups may still be coming
      } else if (ev.event === "followups" && card) {
        card.append(followupBox(ev.questions));
        follow();
      }
    }
    if (!answered) {
      devlog.error("伺服器", "POST /api/ask", "串流在完成前中斷", rid);
      throw Object.assign(new Error(`回答中斷，請再試一次。（請求編號 ${rid}）`), { logged: true });
    }
    refreshDayList();
  } catch (err) {
    if (!err.logged) devlog.error("前端", "提問", `${err.name}: ${err.message}`, rid);
    loading.remove();
    row.content.append(el("div", { class: "card card-error", role: "alert", text: `✖ ${err.message}` }));
    if (!answered) {
      answered = { type: "error", content: err.message };
      voice.afterAnswer(answered);
    }
  } finally {
    devlog.info(`總耗時 ${at()}，請求編號 ${rid}`);
    if (devlog.on) console.groupEnd();
    state.streaming = false;
    updateAskState();
    if (!voice.active) textarea.focus();
  }
});

// After a question today's record exists / grows: refresh the day list quietly.
async function refreshDayList() {
  try {
    state.conversations = await api(`/api/conversations?room=${encodeURIComponent(state.room)}`);
    renderDayList();
    updateChatHead();
  } catch {
    /* the list keeps its previous content */
  }
}

// ---------- chatbot mode ----------

// Voice conversation: speak into the microphone (browser speech recognition),
// the answer is read aloud (browser speech synthesis), then it listens again.
const SpeechRecognitionImpl = window.SpeechRecognition || window.webkitSpeechRecognition;
const voice = {
  supported: Boolean(SpeechRecognitionImpl && window.speechSynthesis),
  active: false,      // voice conversation switched on
  phase: "idle",      // idle | listening | thinking | speaking
  recognition: null,

  setPhase(phase) {
    this.phase = phase;
    if (phase !== "speaking") avatar.stopSpeaking();
    avatar.setPhase(phase);
    updateChatModeBar();
  },

  start() {
    if (!searchedKbIds().length) {
      addMessage(el("div", { class: "card card-error", role: "alert", text: "請先在左側聊天室勾選至少一個資料庫，再開始語音對話。" }));
      return false;
    }
    this.active = true;
    this.listen();
    return true;
  },

  stop() {
    this.active = false;
    this.speechId++;
    if (this.recognition) this.recognition.abort();
    this.stopAudio();
    this.setPhase("idle");
  },

  audio: null,

  stopAudio() {
    window.speechSynthesis.cancel();
    if (this.audio) {
      this.audio.pause();
      this.audio = null;
    }
  },

  // The microphone stays on for the whole conversation, also while the bot is talking,
  // so the user can interrupt it at any moment (barge-in).
  listen() {
    if (!this.active || this.recognition) return;
    const rec = new SpeechRecognitionImpl();
    rec.lang = "zh-TW";
    rec.interimResults = true;
    rec.continuous = true;
    rec.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        const text = result[0].transcript.trim();
        if (!text || this.isEcho(text)) continue; // the bot hearing its own voice
        if (this.phase === "speaking" && normalize(text).length >= 2) this.interrupt();
        if (this.phase === "thinking") continue; // still waiting for the previous answer
        $("question").value = text; // show what is being heard
        avatar.showUser(text);
        if (result.isFinal) this.submit(text);
      }
    };
    rec.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "service-not-allowed") {
        addMessage(el("div", { class: "card card-error", role: "alert",
          text: "✖ 無法使用麥克風：請在瀏覽器網址列旁允許此網站使用麥克風，然後再按一次 Chatbot。" }));
        this.stop();
        setChatMode(false, true);
      } else if (event.error === "audio-capture") {
        addMessage(el("div", { class: "card card-error", role: "alert", text: "✖ 找不到麥克風，請確認麥克風已連接。" }));
        this.stop();
        setChatMode(false, true);
      }
      // "no-speech" / "aborted": handled by onend
    };
    rec.onend = () => {
      // The browser ends recognition after a while; restart it while the conversation is on.
      this.recognition = null;
      if (this.active) setTimeout(() => this.listen(), 150);
    };
    this.recognition = rec;
    if (this.phase === "idle") this.setPhase("listening");
    try {
      rec.start();
    } catch {
      this.recognition = null;
      setTimeout(() => this.listen(), 300);
    }
  },

  submit(text) {
    this.setPhase("thinking");
    $("question").value = text;
    $("ask-form").requestSubmit();
  },

  // Stop talking immediately because the user started speaking.
  interrupt() {
    this.speechId++;
    this.stopAudio();
    this.speakingText = "";
    this.lastSpokenAt = Date.now();
    this.setPhase("listening");
  },

  // While talking, the microphone may pick up the bot's own voice: ignore text that matches it.
  isEcho(text) {
    // Check while talking and for 2 seconds afterwards (late recognition results).
    const recent = this.phase === "speaking" || Date.now() - this.lastSpokenAt < 2000;
    if (!recent || !this.lastSpoken) return false;
    const heard = normalize(text);
    if (heard.length < 2) return this.phase === "speaking";
    const spoken = normalize(this.lastSpoken);
    if (spoken.includes(heard)) return true;
    const pairs = [];
    for (let i = 0; i < heard.length - 1; i++) pairs.push(heard.slice(i, i + 2));
    const overlap = pairs.filter((p) => spoken.includes(p)).length / pairs.length;
    return overlap >= 0.6;
  },

  afterAnswer(result) {
    if (!this.active) return;
    if (!result) return this.setPhase("listening");
    this.speak(spokenText(result), () => this.setPhase("listening"));
  },

  speechId: 0,
  speakingText: "",
  lastSpoken: "",
  lastSpokenAt: 0,

  // Natural voice from OpenAI TTS; if that is unavailable, use the browser's built-in voice.
  async speak(text, onDone) {
    this.stopAudio();
    const id = ++this.speechId;
    this.speakingText = text;
    this.lastSpoken = text;
    this.setPhase("speaking");
    let done = false;
    const finish = () => {
      if (done || id !== this.speechId) return; // interrupted: the user is already talking
      done = true;
      this.audio = null;
      this.speakingText = "";
      this.lastSpokenAt = Date.now();
      if (this.active) onDone();
    };
    try {
      const res = await fetch("/api/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) throw new Error("tts unavailable");
      const url = URL.createObjectURL(await res.blob());
      if (!this.active || id !== this.speechId) return URL.revokeObjectURL(url);
      const audio = new Audio(url);
      this.audio = audio;
      audio.onended = () => { URL.revokeObjectURL(url); finish(); };
      audio.onerror = () => { URL.revokeObjectURL(url); finish(); };
      avatar.playAudio(audio, text);
      await audio.play();
    } catch {
      if (done || !this.active || id !== this.speechId) return;
      if (this.audio) {
        this.audio.pause();
        this.audio = null;
      }
      this.speakWithBrowser(text, finish);
    }
  },

  speakWithBrowser(text, onDone) {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = "zh-TW";
    // Prefer the more natural "Natural"/"Online" voices (e.g. Edge's Microsoft HsiaoChen) when present.
    const voices = window.speechSynthesis.getVoices();
    const zhVoice = voices.find((v) => /zh[-_]TW/i.test(v.lang) && /natural|online/i.test(v.name))
      || voices.find((v) => /zh[-_]TW/i.test(v.lang))
      || voices.find((v) => /^zh/i.test(v.lang));
    if (zhVoice) utter.voice = zhVoice;
    utter.rate = 1.0;
    utter.onend = onDone;
    utter.onerror = onDone;
    avatar.browserSpeech(utter, text);
    window.speechSynthesis.speak(utter);
  },
};

function normalize(text) {
  return text.toLowerCase().replace(/[\s\p{P}\p{S}]/gu, "");
}

// Text to read aloud: only the answer itself, without citation marks or markdown symbols.
function spokenText(result) {
  let text = (result.content || "")
    .replace(/[[【]\s*\d+\s*[\]】]/g, "")
    .replace(/[≧≥]/g, "大於等於").replace(/[≦≤]/g, "小於等於")
    .replace(/(\S)\s*>\s*(?=\d)/g, "$1大於").replace(/(\S)\s*<\s*(?=\d)/g, "$1小於")
    .replace(/[*#`_>|]/g, "")
    .replace(/\s*\n\s*/g, "。")
    .replace(/[ \t]+/g, " ")
    .replace(/([。：:，,])(\s*。)+/g, "$1")
    .replace(/。{2,}/g, "。")
    .trim();
  if (text.length > 600) text = text.slice(0, 600) + "。以下內容請看畫面";
  // The AI-reply label and the sources stay on screen only; they are not read aloud.
  text = text.replace(/[。\s]+$/, "");
  return text || "抱歉，沒有可以朗讀的內容。";
}

function updateChatModeBar() {
  const toggle = $("chat-toggle");
  toggle.setAttribute("aria-pressed", String(state.chatMode));
  toggle.textContent = state.chatMode ? "⏹ 結束對話" : "🎤 Chatbot";
}


function setChatMode(on, quiet = false) {
  state.chatMode = on;
  updateChatModeBar();
  // The virtual presenter appears for the voice conversation.
  if (on && voice.active) avatar.show();
  else avatar.hide();
  if (quiet) return;
  addMessage(systemLine(on
    ? (voice.active
      ? "已開始語音對話：直接對麥克風說話，系統會用語音回答；它說話時你可以直接開口打斷。問答會存在目前的對話紀錄裡，可以接著追問。按「結束對話」或 Esc 停止。"
      : "這個瀏覽器不支援語音辨識，請改用 Chrome 或 Edge 才能用麥克風對話。")
    : "已結束語音對話。"));
  if (on && !voice.active) setChatMode(false, true);
}

$("chat-toggle").addEventListener("click", () => {
  if (state.chatMode) {
    voice.stop();
    setChatMode(false);
    return;
  }
  if (voice.supported) {
    avatar.unlock(); // must happen inside the click so the voice can be analysed for lip sync
    if (!voice.start()) return;
  }
  setChatMode(true);
});

// Leave the full-screen voice conversation (button or Esc).
function endVoiceChat() {
  if (!state.chatMode) return;
  voice.stop();
  setChatMode(false);
  $("chat-toggle").focus();
}
$("avatar-exit").addEventListener("click", endVoiceChat);
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && avatar.isOpen()) endVoiceChat();
});

// ---------- chat history search ----------

let searchTimer = 0;
let searchSeq = 0;

function roomName(room) {
  const r = state.rooms.find((x) => x.key === room);
  return r ? `💬 ${r.name}` : "（已刪除的聊天室）";
}
function markText(text, query) {
  const frag = document.createDocumentFragment();
  const lower = text.toLowerCase();
  const q = query.toLowerCase();
  let at = 0;
  for (let i = lower.indexOf(q); q && i >= 0; i = lower.indexOf(q, at)) {
    frag.append(document.createTextNode(text.slice(at, i)), el("mark", { text: text.slice(i, i + q.length) }));
    at = i + q.length;
  }
  frag.append(document.createTextNode(text.slice(at)));
  return frag;
}

async function runChatSearch() {
  const query = $("chat-search").value.trim();
  const results = $("search-results");
  const status = $("search-status");
  const seq = ++searchSeq;
  if (!query) {
    results.hidden = true;
    results.replaceChildren();
    status.textContent = "";
    $("day-list").hidden = false;
    return;
  }
  status.textContent = "搜尋中…";
  let items;
  try {
    items = await api(`/api/chat-search?q=${encodeURIComponent(query)}`);
  } catch (err) {
    if (seq === searchSeq) status.textContent = `搜尋失敗：${err.message}`;
    return;
  }
  if (seq !== searchSeq) return; // a newer search started
  $("day-list").hidden = true;
  results.hidden = false;
  results.replaceChildren();
  status.textContent = items.length ? `找到 ${items.length} 則${items.length >= 40 ? "（只列最近 40 則）" : ""}` : "沒有符合的紀錄";
  for (const item of items) {
    const btn = el("button", { class: "search-item", type: "button" },
      el("span", { class: "search-where", text: `${roomName(item.room)}・${dayLabel(item.day)}・${item.role === "user" ? "你" : "Chatbot"}` }),
      el("span", { class: "search-snippet" }, markText(item.snippet, query)));
    btn.addEventListener("click", () => openSearchResult(item));
    results.append(el("li", {}, btn));
  }
}

async function openSearchResult(item) {
  if (state.streaming) return;
  if (!state.rooms.some((r) => r.key === item.room)) return;
  if (item.room !== state.room) {
    state.room = item.room;
    localStorage.setItem("chat-room", item.room);
    renderRoomList();
    updateAskState();
    state.conversations = await api(`/api/conversations?room=${encodeURIComponent(item.room)}`);
  }
  await openDay_(item.day, item.message_id);
}

$("chat-search").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(runChatSearch, 300);
});
$("chat-search").addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    $("chat-search").value = "";
    runChatSearch();
  }
});

// ---------- admin: accounts ----------

function dateTimeLabel(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("zh-TW", { timeZone: "Asia/Taipei", year: "numeric", month: "numeric",
    day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
}

function setAdminStatus(text, cls = "") {
  const s = $("admin-status");
  s.textContent = text;
  s.className = cls;
}

async function adminPatch(acct, body, done) {
  try {
    await api(`/api/admin/accounts/${encodeURIComponent(acct.id)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    setAdminStatus(done, "msg-success");
  } catch (err) {
    setAdminStatus(err.message, "msg-error");
  }
  await loadAdmin();
}

async function loadAdmin() {
  const body = $("admin-body");
  let data;
  try {
    data = await api(`/api/admin/accounts?days=${$("admin-days").value}`);
  } catch (err) {
    body.replaceChildren(el("p", { class: "msg-error", text: `無法載入帳號：${err.message}` }));
    return;
  }
  const list = data.accounts;
  const totalQ = list.reduce((n, a) => n + a.questions, 0);
  const totalCost = list.reduce((n, a) => n + a.cost_usd, 0);
  const tiles = el("div", { class: "stat-row" },
    statTile("帳號數", String(list.length), `啟用中 ${list.filter((a) => !a.disabled).length}・管理員 ${list.filter((a) => a.is_admin).length}`),
    statTile("全部提問數", String(totalQ), `最近 ${data.days} 天`),
    statTile("全部預估費用", formatUsd(totalCost), `最近 ${data.days} 天`),
    statTile("資料庫／文件", `${list.reduce((n, a) => n + a.kbs, 0)} 個`,
      `📄 ${list.reduce((n, a) => n + a.documents, 0)} 份・🎬 ${list.reduce((n, a) => n + a.videos, 0)} 部`));

  const table = el("table", { class: "usage-table admin-table" },
    el("thead", {}, el("tr", {}, ...["帳號", "角色", "狀態", "資料庫", "提問", "預估費用", "最後登入", "操作"]
      .map((h) => el("th", { scope: "col", text: h })))));
  const tbody = el("tbody");
  for (const a of list) {
    const reset = el("button", { class: "btn btn-secondary btn-small", type: "button", text: "重設密碼" });
    reset.disabled = a.is_owner && !a.is_me;
    reset.addEventListener("click", () => openPasswordDialog(a));
    const toggle = el("button", { class: a.disabled ? "btn btn-secondary btn-small" : "btn btn-danger btn-small",
      type: "button", text: a.disabled ? "啟用" : "停用" });
    toggle.disabled = a.is_me || a.is_owner;
    toggle.addEventListener("click", () => {
      if (a.disabled) return adminPatch(a, { disabled: false }, `已啟用帳號「${a.username}」。`);
      confirmAction("停用帳號", `確定要停用帳號「${a.username}」嗎？停用後這個帳號會立即被登出、無法再登入；資料會保留，之後可以再啟用。`,
        () => adminPatch(a, { disabled: true }, `已停用帳號「${a.username}」。`), "停用");
    });
    const role = el("button", { class: "btn btn-secondary btn-small", type: "button",
      text: a.is_admin ? "取消管理員" : "設為管理員" });
    role.disabled = a.is_me || a.is_owner;
    role.addEventListener("click", () => adminPatch(a, { is_admin: !a.is_admin },
      `已${a.is_admin ? "取消" : "設定"}「${a.username}」的管理員權限。`));
    const remove = el("button", { class: "btn btn-danger btn-small", type: "button", text: "刪除" });
    remove.disabled = a.is_me || a.is_owner;
    if (a.is_owner) remove.title = "主帳號不能刪除";
    remove.addEventListener("click", () => confirmAction("刪除帳號",
      `確定要刪除帳號「${a.username}」（ID：${a.id}）嗎？這個帳號的資料庫、文件、聊天室與聊天紀錄會全部刪除，無法復原。`,
      async () => {
        try {
          await api(`/api/admin/accounts/${encodeURIComponent(a.id)}`, { method: "DELETE" });
          setAdminStatus(`已刪除帳號「${a.username}」。`, "msg-success");
        } catch (err) {
          setAdminStatus(err.message, "msg-error");
        }
        await loadAdmin();
      }, "刪除"));
    tbody.append(el("tr", { class: a.disabled ? "row-disabled" : "" },
      el("td", {}, el("strong", { text: a.username }), a.is_me ? el("span", { class: "me-tag", text: "（你）" }) : null,
        a.is_owner ? el("span", { class: "me-tag", text: "🔒 主帳號" }) : null,
        el("div", { class: "cell-sub", text: `ID：${a.id}` })),
      el("td", { text: a.is_admin ? "🛠 管理員" : "一般" }),
      el("td", { text: a.disabled ? "⛔ 已停用" : "✅ 啟用中" }),
      el("td", { text: `${a.kbs} 個（📄${a.documents}・🎬${a.videos}）` }),
      el("td", { class: "num", text: String(a.questions) }),
      el("td", { class: "num", text: formatUsd(a.cost_usd) }),
      el("td", { text: dateTimeLabel(a.last_login_at) }),
      el("td", {}, el("div", { class: "admin-actions" }, reset, toggle, role, remove))));
  }
  table.append(tbody);
  body.replaceChildren(tiles, el("div", { class: "table-scroll" }, table), el("p", { class: "hint", text: data.prices_note }));
}

let passwordTarget = null;

function openPasswordDialog(acct) {
  passwordTarget = acct;
  $("password-for").textContent = `帳號「${acct.username}」（ID：${acct.id}）`;
  $("password-new").value = "";
  $("password-error").textContent = "";
  $("password-dialog").showModal();
  $("password-new").focus();
}

$("password-cancel").addEventListener("click", () => $("password-dialog").close());
$("password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const password = $("password-new").value;
  if (password.length < 8) {
    $("password-error").textContent = "密碼至少要 8 個字元。";
    return;
  }
  try {
    await api(`/api/admin/accounts/${encodeURIComponent(passwordTarget.id)}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password }) });
  } catch (err) {
    $("password-error").textContent = err.message;
    return;
  }
  $("password-dialog").close();
  setAdminStatus(`已重設「${passwordTarget.username}」的密碼。`, "msg-success");
  await loadAdmin();
});

$("admin-new-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const username = $("new-username").value.trim();
  try {
    await api("/api/admin/accounts", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password: $("new-password").value, is_admin: $("new-is-admin").checked }) });
  } catch (err) {
    setAdminStatus(err.message, "msg-error");
    return;
  }
  $("admin-new-form").reset();
  setAdminStatus(`已新增帳號「${username}」。`, "msg-success");
  await loadAdmin();
});

$("admin-btn").addEventListener("click", () => {
  setAdminStatus("");
  $("admin-dialog").showModal();
  loadAdmin();
});
$("admin-days").addEventListener("change", loadAdmin);
$("admin-close").addEventListener("click", () => $("admin-dialog").close());

// ---------- usage dashboard ----------

const ANSWER_TYPE_LABELS = { kb: "資料庫回答", ai: "AI 回復", none: "找不到答案（AI 已關閉）", error: "錯誤" };

function formatUsd(value) {
  if (!value) return "US$0";
  return value < 0.01 ? `US$${value.toFixed(4)}` : `US$${value.toFixed(2)}`;
}

function statTile(label, value, sub) {
  return el("div", { class: "stat-tile" },
    el("div", { class: "stat-label", text: label }),
    el("div", { class: "stat-value", text: value }),
    sub ? el("div", { class: "stat-sub", text: sub }) : null);
}

// Single-series bar chart (one hue, no legend) with a hover tooltip per bar.
function barChart(points, valueOf, format, title) {
  const NS = "http://www.w3.org/2000/svg";
  const W = 640, H = 200, left = 44, right = 8, top = 12, bottom = 28;
  const max = Math.max(...points.map(valueOf), 0);
  const niceMax = max <= 0 ? 1 : (() => {
    const p = 10 ** Math.floor(Math.log10(max));
    return [1, 2, 2.5, 5, 10].map((m) => m * p).find((v) => v >= max);
  })();
  const plotW = W - left - right, plotH = H - top - bottom;
  const slot = plotW / points.length;
  const barW = Math.max(4, Math.min(28, slot - 4));
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "bar-chart");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", title);
  const add = (tag, attrs, text) => {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    svg.append(node);
    return node;
  };
  for (const frac of [0, 0.5, 1]) { // recessive grid + y labels
    const y = top + plotH - frac * plotH;
    add("line", { x1: left, x2: W - right, y1: y, y2: y, class: frac === 0 ? "axis-line" : "grid-line" });
    add("text", { x: left - 6, y: y + 4, "text-anchor": "end", class: "axis-text" }, format(niceMax * frac));
  }
  const tip = el("div", { class: "chart-tip", role: "status", hidden: "" });
  points.forEach((p, i) => {
    const v = valueOf(p);
    const h = (v / niceMax) * plotH;
    const x = left + i * slot + (slot - barW) / 2;
    if (v > 0) {
      const r = Math.min(4, barW / 2, h); // rounded data-end, square at the baseline
      const y = top + plotH - h;
      add("path", { class: "bar", d: `M${x},${top + plotH} V${y + r} Q${x},${y} ${x + r},${y} H${x + barW - r} Q${x + barW},${y} ${x + barW},${y + r} V${top + plotH} Z` });
    }
    if (points.length <= 14 || i % Math.ceil(points.length / 10) === 0) {
      add("text", { x: x + barW / 2, y: H - 8, "text-anchor": "middle", class: "axis-text" }, p.date.slice(5).replace("-", "/"));
    }
    // Hit target: the whole column, larger than the bar.
    const hit = add("rect", { x: left + i * slot, y: top, width: slot, height: plotH, class: "bar-hit", tabindex: "0" });
    const show = () => {
      tip.textContent = `${p.date}：${format(v)}`;
      tip.hidden = false;
      tip.style.left = `${((left + i * slot + slot / 2) / W) * 100}%`;
      svg.querySelectorAll(".bar-hit").forEach((n) => n.classList.remove("on"));
      hit.classList.add("on");
    };
    hit.addEventListener("mouseenter", show);
    hit.addEventListener("focus", show);
    hit.addEventListener("mouseleave", () => { tip.hidden = true; hit.classList.remove("on"); });
    hit.addEventListener("blur", () => { tip.hidden = true; hit.classList.remove("on"); });
  });
  return el("figure", { class: "chart" }, el("figcaption", { text: title }), el("div", { class: "chart-area" }, svg, tip));
}

function breakdown(rows) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  const list = el("ul", { class: "breakdown" });
  for (const r of rows) {
    const fill = el("span", { class: "breakdown-fill" });
    fill.style.width = `${(r.value / max) * 100}%`; // set through .style: a style="" attribute is blocked by the CSP
    list.append(el("li", {},
      el("span", { class: "breakdown-label", text: r.label }),
      el("span", { class: "breakdown-track" }, fill),
      el("span", { class: "breakdown-value", text: r.text })));
  }
  return list;
}

async function loadUsage() {
  const body = $("usage-body");
  body.replaceChildren(el("p", { class: "doc-empty", text: "載入中…" }));
  let u;
  try {
    u = await api(`/api/usage?days=${$("usage-days").value}`);
  } catch (err) {
    body.replaceChildren(el("p", { class: "msg-error", text: `無法載入使用量：${err.message}` }));
    return;
  }
  const kbRate = u.questions ? Math.round((u.answer_types.kb / u.questions) * 100) : 0;
  const tiles = el("div", { class: "stat-row" },
    statTile("提問數", String(u.questions), `其中語音 ${u.spoken} 次`),
    statTile("資料庫回答率", `${kbRate}%`, `${u.answer_types.kb} / ${u.questions} 題由資料庫回答`),
    statTile("AI 用量", `${u.tokens.toLocaleString()} tokens`, "含回答、校正、向量、照片辨識、影片轉錄"),
    statTile("預估費用", formatUsd(u.cost_usd), `最近 ${u.days} 天`),
    statTile("知識庫", `${u.knowledge.kbs} 個`, `📄 ${u.knowledge.documents} 份文件・🎬 ${u.knowledge.videos} 部影片`));

  const types = breakdown(Object.entries(u.answer_types).map(([k, v]) => ({
    label: ANSWER_TYPE_LABELS[k], value: v, text: `${v} 題`,
  })));
  const kinds = u.by_kind.length
    ? breakdown(u.by_kind.map((k) => ({ label: k.label, value: k.cost,
      text: `${formatUsd(k.cost)}・${k.calls} 次` })))
    : el("p", { class: "doc-empty", text: "這段期間還沒有使用 AI。" });

  // Table view of the daily numbers (accessible alternative to the charts).
  const table = el("table", { class: "usage-table" },
    el("thead", {}, el("tr", {}, el("th", { text: "日期" }), el("th", { text: "提問數" }), el("th", { text: "預估費用" }))));
  const tbody = el("tbody");
  for (const d of u.daily) tbody.append(el("tr", {}, el("td", { text: d.date }), el("td", { text: String(d.questions) }), el("td", { text: formatUsd(d.cost) })));
  table.append(tbody);

  body.replaceChildren(
    tiles,
    el("div", { class: "chart-grid" },
      barChart(u.daily, (d) => d.questions, (v) => String(Math.round(v * 10) / 10), "每日提問數"),
      barChart(u.daily, (d) => d.cost, (v) => formatUsd(v), "每日預估費用")),
    el("div", { class: "chart-grid" },
      el("section", {}, el("h3", { text: "回答來源" }), types),
      el("section", {}, el("h3", { text: "費用來自哪些 AI 功能" }), kinds)),
    el("details", { class: "usage-details" }, el("summary", { text: "以表格檢視每日數字" }), table),
    el("p", { class: "hint", text: u.prices_note }));
}

$("usage-btn").addEventListener("click", () => {
  $("usage-dialog").showModal();
  loadUsage();
});
$("usage-days").addEventListener("change", loadUsage);
$("usage-close").addEventListener("click", () => $("usage-dialog").close());

// ---------- misc ----------

$("logout-btn").addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" }).catch(() => {});
  window.location.href = "/login";
});

(async function init() {
  try {
    const me = await api("/api/me");
    $("user-name").textContent = me.user ? `👤 ${me.user}` : "";
    $("ai-status").textContent = me.ai_available ? "AI：已連線設定" : "AI：未設定金鑰";
    state.maxKbs = me.max_kbs || 3;
    state.maxRooms = me.max_rooms || 4;
    $("admin-btn").hidden = !me.is_admin;
    await refreshAll();
    state.ready = true;
    await loadDays();
    $("question").focus();
  } catch (err) {
    setKbStatus(err.message, "msg-error");
  }
})();
