const params = new URLSearchParams(window.location.search);
const project = params.get("project");

let sentences = [];
let isPlaying = false;
let activeEditIdx = -1;

let pendingVersions = {}; // {chunkNum: {sentIdx: versionName}}
let pendingChunksCache = null;

function loadPendingState() {
  try {
    const s = sessionStorage.getItem("af_pending");
    if (s) pendingVersions = JSON.parse(s);
  } catch (e) { pendingVersions = {}; }
}
function savePendingState() {
  sessionStorage.setItem("af_pending", JSON.stringify(pendingVersions));
  pendingChunksCache = null;
}
function isPending(sent) {
  return pendingVersions[sent.chunk] && pendingVersions[sent.chunk][sent.local_index] !== undefined;
}
function pendingChunkCount() {
  if (pendingChunksCache === null) pendingChunksCache = Object.keys(pendingVersions).length;
  return pendingChunksCache;
}
loadPendingState();

const audio = document.getElementById("audio-player");
const scriptContent = document.getElementById("script-content");
const loadingEl = document.getElementById("loading");
const projectSelect = document.getElementById("project-select");

// ── SVG Icons ──

const ICONS = {
  play: '<svg viewBox="0 0 16 16"><path d="M4 2L13 8L4 14V2Z" fill="currentColor"/></svg>',
  pause: '<svg viewBox="0 0 16 16"><rect x="3" y="2" width="4" height="12" rx="1" fill="currentColor"/><rect x="9" y="2" width="4" height="12" rx="1" fill="currentColor"/></svg>',
  chevronLeft: '<svg viewBox="0 0 16 16"><path d="M10 3L5 8L10 13" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  chevronRight: '<svg viewBox="0 0 16 16"><path d="M6 3L11 8L6 13" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  edit: '<svg viewBox="0 0 16 16"><path d="M2 13.5V11.5L9.5 4L11.5 6L4 13.5H2Z" fill="currentColor"/><path d="M10.5 3L12.5 5L14 3.5C14.2 3.3 14.2 3 14 2.8L13.2 2C13 1.8 12.7 1.8 12.5 2L10.5 3Z" fill="currentColor"/></svg>',
  regen: '<svg viewBox="0 0 16 16"><path d="M13 8C13 10.8 10.8 13 8 13C5.2 13 3 10.8 3 8C3 5.2 5.2 3 8 3C9.4 3 10.7 3.6 11.5 4.5" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round"/><path d="M9 4.5H11.5V2" stroke="currentColor" stroke-width="1.5" fill="none" stroke-linecap="round"/></svg>',
};

// ── Toast System ──

function showToast(msg, type) {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = "toast toast-" + (type || "info");
  el.textContent = msg;
  container.appendChild(el);
  setTimeout(() => {
    el.classList.add("toast-removing");
    setTimeout(() => el.remove(), 200);
  }, 4000);
}

// ── Init ──

async function loadProjects() {
  try {
    const res = await fetch("/api/projects");
    if (!res.ok) throw new Error("Server returned " + res.status);
    const projects = await res.json();
    projectSelect.innerHTML = '<option value="" disabled selected>Select a project...</option>';
    if (!projects.length) {
      projectSelect.innerHTML = '<option value="" disabled>No projects found</option>';
      return;
    }
    projects.forEach(p => {
      const opt = document.createElement("option");
      opt.value = p;
      opt.textContent = p;
      projectSelect.appendChild(opt);
    });
    if (project && projects.includes(project)) {
      projectSelect.value = project;
      loadData();
    }
  } catch (err) {
    projectSelect.innerHTML = '<option value="" disabled>Failed: ' + err.message + '</option>';
    showToast("Failed to load projects: " + err.message, "error");
  }
}

projectSelect.addEventListener("change", () => {
  const proj = projectSelect.value;
  if (proj) window.location.href = "?project=" + encodeURIComponent(proj);
});

async function loadData() {
  try {
    const res = await fetch("/api/project/" + encodeURIComponent(project) + "/data");
    if (!res.ok) throw new Error("Server returned " + res.status);
    const data = await res.json();
    sentences = data.sentences || [];
    loadingEl.style.display = "none";
    renderScript();
    setupAudio();
    updateStats();
  } catch (err) {
    loadingEl.textContent = "Error: " + err.message;
    showToast("Failed to load script: " + err.message, "error");
  }
}

// ── Render Script ──

function renderScript() {
  scriptContent.innerHTML = "";
  sentences.forEach((sent, sIdx) => {
    scriptContent.appendChild(createSentenceBlock(sent, sIdx));
  });
}

function createSentenceBlock(sent, sIdx) {
  const block = document.createElement("div");
  block.className = "sentence-block";
  block.dataset.sIdx = sIdx;

  // Apply state classes
  const hasVersions = (sent.versions || []).length > 0;
  const pending = hasVersions && isPending(sent);
  const applied = hasVersions && !pending;
  if (applied) block.classList.add("fixed");
  if (pending) block.classList.add("pending");
  if (sent.editedText) block.classList.add("edited");

  // Status dot
  if (hasVersions || sent.editedText) {
    const dot = document.createElement("span");
    dot.className = "status-dot";
    if (sent.editedText) dot.classList.add("edited");
    else if (pending) dot.classList.add("pending");
    else dot.classList.add("fixed");
    block.appendChild(dot);
  }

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
    span.addEventListener("click", () => seekAudio(sIdx, wIdx));
    textSpan.appendChild(span);
    textSpan.appendChild(document.createTextNode(" "));
  });

  block.appendChild(textSpan);

  // Hover actions
  const actions = document.createElement("div");
  actions.className = "sentence-actions";

  const btnEdit = document.createElement("button");
  btnEdit.className = "action-btn edit-btn";
  btnEdit.title = "Edit text";
  btnEdit.innerHTML = ICONS.edit;
  btnEdit.addEventListener("click", (e) => {
    e.stopPropagation();
    startInlineEdit(sIdx);
  });

  const btnRegen = document.createElement("button");
  btnRegen.className = "action-btn regen-btn";
  btnRegen.title = "Regenerate audio";
  btnRegen.innerHTML = ICONS.regen;
  btnRegen.addEventListener("click", (e) => {
    e.stopPropagation();
    regenerateSentence(sIdx);
  });

  actions.appendChild(btnEdit);
  actions.appendChild(btnRegen);

  // Version nav
  const versions = sent.versions || [];
  if (versions.length > 1) {
    actions.appendChild(createVersionNav(sIdx, versions, sent.active_version));
  }

  block.appendChild(actions);
  return block;
}

function createVersionNav(sIdx, versions, activeVersion) {
  const verNav = document.createElement("div");
  verNav.className = "version-nav";

  const btnPrev = document.createElement("button");
  btnPrev.className = "ver-btn";
  btnPrev.title = "Previous version";
  btnPrev.innerHTML = ICONS.chevronLeft;
  btnPrev.addEventListener("click", (e) => {
    e.stopPropagation();
    cycleVersion(sIdx, -1);
  });

  const verLabel = document.createElement("span");
  verLabel.className = "ver-label";
  const activeIdx = versions.indexOf(activeVersion);
  verLabel.textContent = (activeIdx >= 0 ? activeIdx + 1 : "?") + "/" + versions.length;

  const btnNext = document.createElement("button");
  btnNext.className = "ver-btn";
  btnNext.title = "Next version";
  btnNext.innerHTML = ICONS.chevronRight;
  btnNext.addEventListener("click", (e) => {
    e.stopPropagation();
    cycleVersion(sIdx, 1);
  });

  verNav.appendChild(btnPrev);
  verNav.appendChild(verLabel);
  verNav.appendChild(btnNext);
  return verNav;
}

// ── Inline Edit ──

function startInlineEdit(sIdx) {
  if (activeEditIdx >= 0 && activeEditIdx !== sIdx) finishInlineEdit(activeEditIdx);
  const sent = sentences[sIdx];
  if (!sent) return;
  const block = document.querySelector(".sentence-block[data-s-idx=\"" + sIdx + "\"]");
  if (!block) return;

  block.classList.add("editing");

  const textarea = document.createElement("textarea");
  textarea.className = "sentence-edit-area";
  textarea.value = sent.editedText || sent.text;
  textarea.rows = 1;

  const autoResize = () => {
    textarea.style.height = "auto";
    textarea.style.height = textarea.scrollHeight + "px";
  };
  textarea.addEventListener("input", autoResize);
  textarea.addEventListener("blur", () => finishInlineEdit(sIdx, textarea.value));

  textarea.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      textarea.value = sent.editedText || sent.text;
      finishInlineEdit(sIdx, textarea.value);
    } else if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      textarea.blur();
    }
  });

  const textSpan = block.querySelector(".sentence-text");
  textSpan.after(textarea);
  textarea.focus();
  autoResize();
  activeEditIdx = sIdx;
}

function finishInlineEdit(sIdx, newText) {
  const block = document.querySelector(".sentence-block[data-s-idx=\"" + sIdx + "\"]");
  if (!block) return;
  block.classList.remove("editing");
  const textarea = block.querySelector(".sentence-edit-area");
  if (textarea) textarea.remove();

  const sent = sentences[sIdx];
  if (!sent) return;

  if (newText.trim() !== sent.text.trim()) {
    sent.editedText = newText;
    block.classList.add("edited");
  } else {
    delete sent.editedText;
    block.classList.remove("edited");
  }

  // Update status dot
  updateDot(sIdx, block);

  if (activeEditIdx === sIdx) activeEditIdx = -1;
  updateStats();
}

function updateDot(sIdx, block) {
  if (!block) block = document.querySelector(".sentence-block[data-s-idx=\"" + sIdx + "\"]");
  if (!block) return;
  const sent = sentences[sIdx];
  const hasVersions = (sent.versions || []).length > 0;
  const isEdited = !!sent.editedText;
  const pending = hasVersions && isPending(sent);
  let dot = block.querySelector(".status-dot");

  if (hasVersions || isEdited) {
    if (!dot) {
      dot = document.createElement("span");
      dot.className = "status-dot";
      block.insertBefore(dot, block.firstChild);
    }
    dot.className = "status-dot";
    if (isEdited) dot.classList.add("edited");
    else if (pending) dot.classList.add("pending");
    else dot.classList.add("fixed");
  } else if (dot) {
    dot.remove();
  }
}

// ── Regenerate ──

async function regenerateSentence(sIdx) {
  const sent = sentences[sIdx];
  if (!sent || !sent.chunk === undefined || sent.local_index === undefined) {
    showToast("Invalid sentence state", "error");
    return;
  }

  const body = { chunk: sent.chunk, sentence: sent.local_index, save_only: true };
  if (sent.editedText) body.new_text = sent.editedText;

  const block = document.querySelector(".sentence-block[data-s-idx=\"" + sIdx + "\"]");
  const regenBtn = block ? block.querySelector(".regen-btn") : null;

  // Show spinner
  if (block) block.classList.add("generating");
  if (regenBtn) regenBtn.classList.add("spinning");
  setStatus("Generating chunk " + sent.chunk + " sentence " + sent.local_index + "...", "");

  try {
    const res = await fetch("/api/project/" + encodeURIComponent(project) + "/fix", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const result = await res.json();
    if (result.error) throw new Error(result.error);

    showToast("Generated " + (result.active_version || "") + " for chunk " + sent.chunk, "success");
    setStatus("Generated " + (result.active_version || ""), "success");
    playVersion(sIdx, result.active_version);

    const ch = sent.chunk;
    const si = sent.local_index;
    if (!pendingVersions[ch]) pendingVersions[ch] = {};
    pendingVersions[ch][si] = result.active_version;
    savePendingState();
    updateBulkButton();

    await reloadData();

  } catch (err) {
    showToast("Generation failed: " + err.message, "error");
    setStatus("Generation failed", "error");
    if (block) {
      block.classList.add("error-flash");
      setTimeout(() => block.classList.remove("error-flash"), 800);
    }
  } finally {
    if (block) block.classList.remove("generating");
    if (regenBtn) regenBtn.classList.remove("spinning");
    updateStats();
    updateBulkButton();
  }
}

// ── Version Cycling ──

async function cycleVersion(sIdx, direction) {
  const sent = sentences[sIdx];
  if (!sent) return;
  const versions = sent.versions || [];
  if (versions.length < 2) return;

  const activeIdx = versions.indexOf(sent.active_version);
  const newIdx = Math.max(0, Math.min(versions.length - 1, activeIdx + direction));
  if (newIdx === activeIdx) return;

  const newVersion = versions[newIdx];
  setStatus("Applying " + newVersion + "...", "");

  try {
    const res = await fetch("/api/project/" + encodeURIComponent(project) + "/apply-version", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chunk: sent.chunk, sentence: sent.local_index, version: newVersion }),
    });
    const result = await res.json();
    if (result.error) throw new Error(result.error);

    playVersion(sIdx, newVersion);
    showToast("Switched to " + newVersion, "info");

    if (pendingVersions[sent.chunk]) {
      pendingVersions[sent.chunk][sent.local_index] = newVersion;
      savePendingState();
    }

    await reloadData();

  } catch (err) {
    showToast("Version switch failed: " + err.message, "error");
    setStatus("Version switch failed", "error");
  }
}

// ── Version Audio Preview ──

let snippetPlayer = null;

function playVersion(sIdx, version) {
  const sent = sentences[sIdx];
  if (!sent || !version) return;
  if (snippetPlayer) { snippetPlayer.pause(); snippetPlayer = null; }

  const url = "/api/project/" + encodeURIComponent(project) + "/version-audio/" + sent.chunk + "/" + sent.local_index + "/" + version;
  snippetPlayer = new Audio(url);
  snippetPlayer.play().catch(() => {});
}

// ── Audio Player ──

function setupAudio() {
  audio.src = "/api/project/" + encodeURIComponent(project) + "/audio?ts=" + Date.now();
  audio.addEventListener("play", () => { isPlaying = true; updatePlayButton(); });
  audio.addEventListener("pause", () => { isPlaying = false; updatePlayButton(); });
  audio.addEventListener("loadedmetadata", () => {
    document.getElementById("time-display").textContent = "0:00 / " + formatTime(audio.duration);
  });
  audio.addEventListener("timeupdate", () => {
    const pct = audio.duration ? (audio.currentTime / audio.duration * 100) : 0;
    document.getElementById("progress-fill").style.width = pct + "%";
    document.getElementById("time-display").textContent =
      formatTime(audio.currentTime) + " / " + formatTime(audio.duration);
  });

  document.getElementById("progress-track").addEventListener("click", (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    audio.currentTime = ((e.clientX - rect.left) / rect.width) * audio.duration;
  });
  audio.load();
}

function seekAudio(sIdx, wIdx) {
  const word = sentences[sIdx]?.words?.[wIdx];
  if (word && audio.src) {
    audio.currentTime = word.start_sec;
    audio.play().catch(() => {});
  }
}

document.getElementById("play-btn").addEventListener("click", () => {
  if (!audio.src) return;
  if (audio.paused) audio.play().catch(() => {});
  else audio.pause();
});

function updatePlayButton() {
  document.getElementById("play-btn").innerHTML = isPlaying ? ICONS.pause : ICONS.play;
}

// ── Word Highlighter ──

(function startHighlighter() {
  let lastActive = null;

  function tick() {
    if (isPlaying && audio.duration) {
      const ct = audio.currentTime;
      let found = null;

      for (let sIdx = 0; sIdx < sentences.length; sIdx++) {
        const sent = sentences[sIdx];
        for (let wIdx = 0; wIdx < sent.words.length; wIdx++) {
          const w = sent.words[wIdx];
          if (ct >= w.start_sec && ct < w.end_sec) {
            found = ".word[data-s-idx=\"" + sIdx + "\"][data-w-idx=\"" + wIdx + "\"]";
            break;
          }
        }
        if (found) break;
      }

      if (found !== lastActive) {
        if (lastActive) {
          const prev = document.querySelector(lastActive);
          if (prev) prev.classList.remove("active");
        }
        if (found) {
          const el = document.querySelector(found);
          if (el) el.classList.add("active");
        }
        lastActive = found;
      }
    } else if (lastActive) {
      const prev = document.querySelector(lastActive);
      if (prev) prev.classList.remove("active");
      lastActive = null;
    }
    requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
})();

// ── Reload ──

async function reloadData() {
  const pane = document.getElementById("script-pane");
  const scrollTop = pane ? pane.scrollTop : 0;

  try {
    const res = await fetch("/api/project/" + encodeURIComponent(project) + "/data");
    if (!res.ok) throw new Error("Server returned " + res.status);
    const data = await res.json();
    sentences = data.sentences || [];
    renderScript();
    updateStats();
    updateBulkButton();
    if (pane) pane.scrollTop = scrollTop;
  } catch (err) {
    showToast("Reload failed: " + err.message, "error");
  }
}

// ── Bulk Apply ──

function updateBulkButton() {
  const btn = document.getElementById("btn-bulk-apply");
  const cnt = pendingChunkCount();
  if (cnt > 0) {
    btn.disabled = false;
    btn.textContent = "Bulk Apply (" + cnt + " chunk" + (cnt > 1 ? "s" : "") + ")";
  } else {
    btn.disabled = true;
    btn.textContent = "Bulk Apply";
  }
}

async function bulkApply() {
  const chunks = Object.keys(pendingVersions);
  if (chunks.length === 0) return;

  setStatus("Bulk applying...", "");
  const btn = document.getElementById("btn-bulk-apply");
  btn.disabled = true;
  btn.classList.add("busy");

  try {
    for (const chunkStr of chunks) {
      const chunk = parseInt(chunkStr);
      const targetSents = pendingVersions[chunk];
      if (!targetSents || Object.keys(targetSents).length === 0) continue;

      const versionMap = {};
      for (const sent of sentences) {
        if (sent.chunk === chunk && targetSents[sent.local_index] !== undefined && sent.active_version && sent.active_version !== "v0") {
          versionMap[sent.local_index] = sent.active_version;
        }
      }
      if (Object.keys(versionMap).length === 0) continue;

      const res = await fetch("/api/project/" + encodeURIComponent(project) + "/fix-bulk", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ chunk, versions: versionMap }),
      });
      const result = await res.json();
      if (result.error) throw new Error(result.error);
    }

    pendingVersions = {};
    savePendingState();
    updateBulkButton();
    showToast("Bulk apply complete", "success");
    setStatus("Bulk apply complete", "success");
    await reloadData();
  } catch (err) {
    showToast("Bulk apply failed: " + err.message, "error");
    setStatus("Bulk apply failed", "error");
  } finally {
    btn.disabled = false;
    btn.classList.remove("busy");
    updateBulkButton();
  }
}

document.getElementById("btn-bulk-apply").addEventListener("click", bulkApply);

// ── Rejoin / Remap ──

document.getElementById("btn-rejoin").addEventListener("click", async () => {
  setStatus("Rejoining chunks...", "");
  const btn = document.getElementById("btn-rejoin");
  btn.disabled = true;
  try {
    const res = await fetch("/api/project/" + encodeURIComponent(project) + "/rejoin", { method: "POST" });
    const result = await res.json();
    if (result.error) throw new Error(result.message);
    showToast("Rejoin complete", "success");
    setStatus("Rejoin complete", "success");
  } catch (err) {
    showToast("Rejoin failed: " + err.message, "error");
    setStatus("Rejoin failed", "error");
  } finally {
    btn.disabled = false;
  }
});

document.getElementById("btn-remap").addEventListener("click", async () => {
  setStatus("Remapping...", "");
  const btn = document.getElementById("btn-remap");
  btn.disabled = true;
  try {
    const res = await fetch("/api/project/" + encodeURIComponent(project) + "/remap", { method: "POST" });
    const result = await res.json();
    if (result.error) throw new Error(result.message);
    showToast("Remap complete", "success");
    setStatus("Remap complete", "success");
    audio.src = "/api/project/" + encodeURIComponent(project) + "/audio?ts=" + Date.now();
    audio.load();
  } catch (err) {
    showToast("Remap failed: " + err.message, "error");
    setStatus("Remap failed", "error");
  } finally {
    btn.disabled = false;
  }
});

// ── Helpers ──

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
  let fixedCount = 0, pendingCount = 0;
  for (const s of sentences) {
    if ((s.versions || []).length > 0) {
      if (isPending(s)) pendingCount++;
      else fixedCount++;
    }
  }
  const editedCount = sentences.filter(s => s.editedText).length;
  let label = fixedCount + " / " + sentences.length + " applied";
  if (pendingCount > 0) label = pendingCount + " pending, " + label;
  if (editedCount > 0) label += " + " + editedCount + " edited";
  document.getElementById("stats-label").textContent = label;
}

loadProjects();
