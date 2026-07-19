const params = new URLSearchParams(window.location.search);
const project = params.get("project");

let sentences = [];
let fixLookup = {};
let edits = {};
let selectedSents = new Set();

let isPlaying = false;
let _lastClickTime = 0;

const audio = document.getElementById("audio-player");
const scriptContent = document.getElementById("script-content");
const loadingEl = document.getElementById("loading");

if (!project) {
  loadingEl.textContent = "No project specified. Go back and select one.";
} else {
  document.getElementById("project-label").textContent = project;
  loadData();
}

async function loadData() {
  try {
    const res = await fetch(`/api/project/${encodeURIComponent(project)}/data`);
    if (!res.ok) throw new Error("Failed to load project data");
    const data = await res.json();
    sentences = data.sentences || [];
    fixLookup = data.fix_lookup || {};
    loadingEl.style.display = "none";
    renderScript();
    renderMarkers();
    setupAudio();
    updateStats();
    enableGenerateButton();
  } catch (err) {
    loadingEl.textContent = "Error: " + err.message;
  }
}

// ── Render Script ─────────────────────────────────────
function renderScript() {
  scriptContent.innerHTML = "";
  sentences.forEach((sent, sIdx) => {
    const block = document.createElement("div");
    block.className = "sentence-block";
    block.dataset.sentenceIdx = sIdx;

    const key = sent.chunk + "-" + sent.local_index;
    if (fixLookup[key]) block.classList.add("fixed");
    if (fixLookup[key] && fixLookup[key].new_text) block.classList.add("edited");

    if (selectedSents.has(sIdx)) block.classList.add("selected");

    const undoBtn = document.createElement("button");
    undoBtn.className = "undo-btn";
    undoBtn.title = "Undo fix";
    undoBtn.innerHTML =
      '<svg width="14" height="14" viewBox="0 0 14 14"><path d="M4 2L1 5L4 8" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round"/><path d="M2 5H9C10.7 5 12 6.3 12 8V12" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round"/></svg>';
    if (fixLookup[key]) undoBtn.classList.add("visible");
    undoBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      undoFix(sIdx);
    });
    block.appendChild(undoBtn);

    const textSpan = document.createElement("span");
    textSpan.className = "sentence-text";

    sent.words.forEach((word, wIdx) => {
      if (/^\s+$/.test(word.text)) {
        textSpan.appendChild(document.createTextNode(word.text));
        return;
      }

      const span = document.createElement("span");
      span.className = "word";
      span.dataset.sIdx = sIdx;
      span.dataset.wIdx = wIdx;
      span.textContent = word.text;

      if (selectedSents.has(sIdx)) span.classList.add("selected");

      span.addEventListener("mousedown", (e) => {
        if (e.button !== 0) return;
        const now = Date.now();
        const gap = now - _lastClickTime;
        _lastClickTime = now;

        if (gap < 350) {
          e.preventDefault();
          toggleLine(sIdx);
        } else {
          seekAudio(sIdx, wIdx);
        }
      });

      textSpan.appendChild(span);
      textSpan.appendChild(document.createTextNode(" "));
    });

    block.appendChild(textSpan);
    scriptContent.appendChild(block);
  });
}

// ── Selection ─────────────────────────────────────────
function toggleLine(sIdx) {
  if (selectedSents.has(sIdx)) selectedSents.delete(sIdx);
  else selectedSents.add(sIdx);
  applySelection();
  updateSelectionInfo();
  enableGenerateButton();
}

function applySelection() {
  document.querySelectorAll(".word.selected").forEach(el => el.classList.remove("selected"));
  document.querySelectorAll(".sentence-block.selected").forEach(el => el.classList.remove("selected"));
  for (const sIdx of selectedSents) {
    const block = document.querySelector(`.sentence-block[data-sentence-idx="${sIdx}"]`);
    if (block) block.classList.add("selected");
    const words = block ? block.querySelectorAll(".word") : [];
    words.forEach(el => el.classList.add("selected"));
  }
}

function updateSelectionInfo() {
  if (selectedSents.size === 0) {
    document.getElementById("sel-word").textContent = "";
    document.getElementById("sel-sentence").textContent = "";
    document.getElementById("sel-meta").textContent = "";
    return;
  }
  const chunkSet = new Set();
  for (const sIdx of selectedSents) {
    const sent = sentences[sIdx];
    if (sent) chunkSet.add(sent.chunk);
  }
  document.getElementById("sel-word").textContent =
    "selected " + chunkSet.size + " chunk" + (chunkSet.size !== 1 ? "s" : "");
  document.getElementById("sel-sentence").textContent = "";
  document.getElementById("sel-meta").textContent = "";
}

function clearSelection() {
  selectedSents.clear();
  applySelection();
  updateSelectionInfo();
  enableGenerateButton();
}

// ── Context Menu ─────────────────────────────────────
document.addEventListener("contextmenu", (e) => {
  const el = document.elementFromPoint(e.clientX, e.clientY);
  if (!el) return;
  const wordEl = el.closest ? el.closest(".word") : null;
  if (!wordEl) return;
  const sIdx = parseInt(wordEl.dataset.sIdx);

  if (!selectedSents.has(sIdx)) {
    selectedSents.clear();
    selectedSents.add(sIdx);
    applySelection();
    updateSelectionInfo();
  }

  e.preventDefault();
  showContextMenu(e.clientX, e.clientY);
  _ctxSentenceIdx = sIdx;
});

let _ctxSentenceIdx = -1;

function showContextMenu(x, y) {
  const menu = document.getElementById("ctx-menu");
  const winW = window.innerWidth;
  const winH = window.innerHeight;
  const menuW = 80;
  const menuH = 40;

  let posX = x - menuW / 2;
  let posY = y - menuH - 8;
  if (posX < 8) posX = 8;
  if (posX + menuW > winW - 8) posX = winW - menuW - 8;
  if (posY < 8) posY = y + 8;

  menu.style.left = posX + "px";
  menu.style.top = posY + "px";
  menu.classList.remove("hidden");
}

function hideContextMenu() {
  document.getElementById("ctx-menu").classList.add("hidden");
}

document.getElementById("ctx-edit").addEventListener("click", () => {
  hideContextMenu();
  if (_ctxSentenceIdx < 0) return;
  startInlineEdit(_ctxSentenceIdx);
});

document.getElementById("ctx-regen").addEventListener("click", () => {
  hideContextMenu();
  if (_ctxSentenceIdx < 0) return;
  toggleLine(_ctxSentenceIdx);
});

// ── Inline Editing ────────────────────────────────────
function startInlineEdit(sIdx) {
  const sent = sentences[sIdx];
  if (!sent) return;

  const block = document.querySelector(`.sentence-block[data-sentence-idx="${sIdx}"]`);
  if (!block) return;

  const existing = block.querySelector(".sentence-edit-area");
  if (existing) existing.remove();

  block.classList.add("editing");

  const textarea = document.createElement("textarea");
  textarea.className = "sentence-edit-area";
  const key = sent.chunk + "-" + sent.local_index;
  textarea.value = edits[key] ? edits[key].editedText : sent.text;
  textarea.rows = 1;

  const autoResize = () => {
    textarea.style.height = "auto";
    textarea.style.height = textarea.scrollHeight + "px";
  };
  textarea.addEventListener("input", autoResize);
  textarea.addEventListener("focus", autoResize);

  textarea.addEventListener("blur", () => {
    finishInlineEdit(sIdx, textarea.value, block);
  });

  textarea.addEventListener("keydown", (e) => {
    const key = sent.chunk + "-" + sent.local_index;
    if (e.key === "Escape") {
      textarea.value = edits[key] ? edits[key].editedText : sent.text;
      finishInlineEdit(sIdx, textarea.value, block);
    } else if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      textarea.blur();
    }
  });

  const textSpan = block.querySelector(".sentence-text");
  textSpan.after(textarea);
  textarea.focus();
  autoResize();
}

function finishInlineEdit(sIdx, newText, block) {
  block.classList.remove("editing");
  const textarea = block.querySelector(".sentence-edit-area");
  if (textarea) textarea.remove();

  const sent = sentences[sIdx];
  const key = sent.chunk + "-" + sent.local_index;
  if (newText === sent.text) {
    delete edits[key];
  } else {
    edits[key] = {
      originalText: sent.text,
      editedText: newText,
    };
  }
  updateBlockClass(sIdx);
  updateStats();
  enableGenerateButton();
}

function updateBlockClass(sIdx) {
  const block = document.querySelector(`.sentence-block[data-sentence-idx="${sIdx}"]`);
  if (!block) return;
  const sent = sentences[sIdx];
  const key = sent.chunk + "-" + sent.local_index;
  block.classList.remove("fixed", "edited", "pending");
  if (fixLookup[key] && fixLookup[key].new_text) block.classList.add("edited");
  else if (fixLookup[key]) block.classList.add("fixed");
  const undo = block.querySelector(".undo-btn");
  if (undo) {
    if (fixLookup[key]) undo.classList.add("visible");
    else undo.classList.remove("visible");
  }
}

// ── Audio ──────────────────────────────────────────────
function setupAudio() {
  audio.src = `/api/project/${encodeURIComponent(project)}/audio`;
  audio.addEventListener("timeupdate", updateProgress);
  audio.addEventListener("play", () => { isPlaying = true; updatePlayButton(); });
  audio.addEventListener("pause", () => { isPlaying = false; updatePlayButton(); });
  audio.addEventListener("loadedmetadata", () => {
    document.getElementById("time-display").textContent =
      "0:00 / " + formatTime(audio.duration);
    renderMarkers();
  });

  document.getElementById("progress-track").addEventListener("click", (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const pct = (e.clientX - rect.left) / rect.width;
    audio.currentTime = pct * audio.duration;
  });
}

function seekAudio(sIdx, wIdx) {
  const word = sentences[sIdx].words[wIdx];
  if (word && audio.src) {
    audio.currentTime = word.start_sec;
  }
}

document.getElementById("play-btn").addEventListener("click", () => {
  if (!audio.src) return;
  if (audio.paused) audio.play().catch(() => {});
  else audio.pause();
});

function updatePlayButton() {
  document.getElementById("play-btn").innerHTML = isPlaying ? "\u2759\u2759" : "\u25B6";
}

function updateProgress() {
  const pct = audio.duration ? (audio.currentTime / audio.duration * 100) : 0;
  document.getElementById("progress-fill").style.width = pct + "%";
  document.getElementById("time-display").textContent =
    formatTime(audio.currentTime) + " / " + formatTime(audio.duration);
}

function renderMarkers() {
  const container = document.getElementById("progress-markers");
  container.innerHTML = "";
  if (!audio.duration || !sentences.length) return;

  sentences.forEach((sent) => {
    const pct = (sent.start_sec / audio.duration) * 100;
    const marker = document.createElement("div");
    marker.className = "marker";
    marker.style.left = pct + "%";

    const key = sent.chunk + "-" + sent.local_index;
    if (fixLookup[key]) marker.style.background = "var(--fixed-marker)";

    marker.addEventListener("click", (e) => {
      e.stopPropagation();
      audio.currentTime = sent.start_sec;
    });
    container.appendChild(marker);
  });
}

// ── Generate ──────────────────────────────────────────
document.getElementById("btn-generate").addEventListener("click", async () => {
  const ops = buildFixOps();
  if (ops.length === 0) return;

  const btn = document.getElementById("btn-generate");
  btn.disabled = true;
  let completed = 0;
  let errors = 0;

  for (const op of ops) {
    setStatus("Generating " + (completed + 1) + "/" + ops.length + "...", "");
    try {
      const res = await fetch(`/api/project/${encodeURIComponent(project)}/${op.endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(op.body),
      });
      const result = await res.json();
      if (result.error) { errors++; continue; }
      completed++;
      const key = op.chunk + "-" + op.sentence;
      fixLookup[key] = { chunk: op.chunk, sentence: op.sentence, new_text: op.body.new_text || "" };
      if (edits[key] && edits[key].editedText === edits[key].originalText) delete edits[key];
      const sent = sentences.find(s => s.chunk === op.chunk && s.local_index === op.sentence);
      if (sent) updateBlockClass(sentences.indexOf(sent));
    } catch (err) { errors++; }
  }

  if (errors > 0) {
    setStatus("Generated " + completed + "/" + ops.length + " (" + errors + " failed)", "error");
  } else {
    setStatus("Generated " + completed + " sentence" + (completed !== 1 ? "s" : ""), "success");
  }
  updateStats();
  enableGenerateButton();
});

function buildFixOps() {
  const ops = [];

  for (const sIdx of selectedSents) {
    const sent = sentences[sIdx];
    if (!sent) continue;
    const key = sent.chunk + "-" + sent.local_index;
    const body = {
      chunk: sent.chunk,
      sentence: sent.local_index,
      text: sent.text,
    };
    if (edits[key]) {
      body.new_text = edits[key].editedText;
    }
    ops.push({ endpoint: "fix", chunk: sent.chunk, sentence: sent.local_index, body });
  }

  for (const key of Object.keys(edits)) {
    const [chunkStr, localStr] = key.split("-");
    const chunk = parseInt(chunkStr);
    const local = parseInt(localStr);
    const already = ops.some(o => o.chunk === chunk && o.sentence === local);
    if (already) continue;
    const sent = sentences.find(s => s.chunk === chunk && s.local_index === local);
    if (!sent) continue;
    const sIdx = sentences.indexOf(sent);
    if (selectedSents.has(sIdx)) continue;
    ops.push({
      endpoint: "fix",
      chunk, sentence: local,
      body: { chunk, sentence: local, text: edits[key].originalText, new_text: edits[key].editedText },
    });
  }

  return ops;
}

// ── Undo ──────────────────────────────────────────────
async function undoFix(sIdx) {
  const sent = sentences[sIdx];
  if (!sent) return;
  if (!fixLookup[sent.chunk + "-" + sent.local_index]) return;

  setStatus("Undoing fix for chunk " + sent.chunk + ", sentence " + sent.local_index, "");

  try {
    const res = await fetch(`/api/project/${encodeURIComponent(project)}/undo`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chunk: sent.chunk, sentence: sent.local_index }),
    });
    const result = await res.json();
    if (result.error) { setStatus("Undo failed: " + result.error, "error"); return; }

    delete fixLookup[sent.chunk + "-" + sent.local_index];
    delete edits[sent.chunk + "-" + sent.local_index];
    updateBlockClass(sIdx);
    updateStats();
    enableGenerateButton();
    setStatus("Undo complete for chunk " + sent.chunk + ". Rejoin+remap recommended.", "");
  } catch (err) {
    setStatus("Undo failed: " + err.message, "error");
  }
}

// ── Rejoin + Remap ────────────────────────────────────
document.getElementById("btn-rejoin").addEventListener("click", async () => {
  setStatus("Rejoining chunks...", "");
  document.getElementById("btn-rejoin").disabled = true;

  try {
    const rejoined = await fetch(`/api/project/${encodeURIComponent(project)}/rejoin`, { method: "POST" });
    const rejResult = await rejoined.json();
    if (rejResult.error) { setStatus("Rejoin failed: " + rejResult.message, "error"); return; }

    setStatus("Rebuilding sentence map...", "");
    const remapped = await fetch(`/api/project/${encodeURIComponent(project)}/remap`, { method: "POST" });
    const remapResult = await remapped.json();
    if (remapResult.error) { setStatus("Remap failed: " + remapResult.message, "error"); return; }

    setStatus("Reloading data...", "");
    await loadData();
    audio.src = `/api/project/${encodeURIComponent(project)}/audio?ts=${Date.now()}`;
    audio.load();
    renderMarkers();
    setStatus("Rejoin + remap complete. Timings updated.", "success");
  } catch (err) {
    setStatus("Rejoin failed: " + err.message, "error");
  } finally {
    document.getElementById("btn-rejoin").disabled = false;
  }
});

// ── Exit & Clean Up ──────────────────────────────────
document.getElementById("btn-exit").addEventListener("click", async () => {
  setStatus("Cleaning up...", "");
  document.getElementById("btn-exit").disabled = true;

  try {
    await fetch(`/api/project/${encodeURIComponent(project)}/cleanup`, { method: "POST" });
    setStatus("Cleanup complete. Redirecting...", "success");
    setTimeout(() => { window.location.href = "/launcher/"; }, 800);
  } catch (err) {
    setStatus("Cleanup failed: " + err.message, "error");
    document.getElementById("btn-exit").disabled = false;
  }
});

// ── Helpers ──────────────────────────────────────────
function formatTime(secs) {
  if (!secs || isNaN(secs)) return "0:00";
  const m = Math.floor(secs / 60);
  const s = Math.floor(secs % 60);
  return m + ":" + (s < 10 ? "0" : "") + s;
}

function setStatus(msg, type) {
  const bar = document.getElementById("status-bar");
  bar.textContent = msg;
  bar.className = type || "";
}

function updateStats() {
  const totalMapped = sentences.length;
  const fixedCount = Object.keys(fixLookup).length;
  const pendingCount = Object.keys(edits).length;
  const selCount = selectedSents.size;
  let label = fixedCount + " / " + totalMapped + " fixed";
  if (selCount > 0) label += "  \u00B7  " + selCount + " selected";
  if (pendingCount > 0) label += "  \u00B7  " + pendingCount + " edited";
  document.getElementById("stats-label").textContent = label;
}

function enableGenerateButton() {
  const hasWork = selectedSents.size > 0 || Object.keys(edits).length > 0;
  document.getElementById("btn-generate").disabled = !hasWork;
}
