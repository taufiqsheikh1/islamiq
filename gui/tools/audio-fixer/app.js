const params = new URLSearchParams(window.location.search);
const project = params.get("project");

let sentences = [];
let isPlaying = false;
let activeEditIdx = -1;

// Preview state — the server renders preview_audio.mp3 once per pending set.
let lastPreviewSig = null;
let playVersionStamp = 0;   // bumped when the audio file changes (preview re-render / apply)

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
    refreshAudio();
    updateStats();
    applyButtonState();
    updateReadyStatus();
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

  const hasVersions = (sent.versions || []).length > 0;
  if (hasVersions) block.classList.add("fixed");
  if (sent.editedText) block.classList.add("edited");

  if (hasVersions || sent.editedText) {
    const dot = document.createElement("span");
    dot.className = "status-dot";
    if (sent.editedText) dot.classList.add("edited");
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
  let dot = block.querySelector(".status-dot");

  if (hasVersions || isEdited) {
    if (!dot) {
      dot = document.createElement("span");
      dot.className = "status-dot";
      block.insertBefore(dot, block.firstChild);
    }
    dot.className = "status-dot";
    if (isEdited) dot.classList.add("edited");
    else dot.classList.add("fixed");
  } else if (dot) {
    dot.remove();
  }
}

// ── Regenerate ──

async function regenerateSentence(sIdx) {
  const sent = sentences[sIdx];
  if (!sent || sent.chunk === undefined || sent.local_index === undefined) {
    showToast("Invalid sentence state", "error");
    return;
  }

  const body = { chunk: sent.chunk, sentence: sent.local_index };
  if (sent.editedText) body.new_text = sent.editedText;

  const block = document.querySelector(".sentence-block[data-s-idx=\"" + sIdx + "\"]");
  const regenBtn = block ? block.querySelector(".regen-btn") : null;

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
    const res = await fetch("/api/project/" + encodeURIComponent(project) + "/select-version", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chunk: sent.chunk, sentence: sent.local_index, version: newVersion }),
    });
    const result = await res.json();
    if (result.error) throw new Error(result.error);

    playVersion(sIdx, newVersion);
    showToast("Switched to " + newVersion, "info");
    await reloadData();

  } catch (err) {
    showToast("Version switch failed: " + err.message, "error");
    setStatus("Version switch failed", "error");
  }
}

// ── Version Audio Preview (single clip audition) ──

let snippetPlayer = null;

function versionUrl(sent, version) {
  return "/api/project/" + encodeURIComponent(project) + "/version-audio/" + sent.chunk + "/" + sent.local_index + "/" + version;
}

function playSnippet(url) {
  if (snippetPlayer) { snippetPlayer.pause(); snippetPlayer = null; }
  const sp = new Audio(url);
  snippetPlayer = sp;
  sp.addEventListener("play", refreshPlayState);
  sp.addEventListener("pause", refreshPlayState);
  sp.addEventListener("ended", () => {
    if (snippetPlayer !== sp) return;
    snippetPlayer = null;
    refreshPlayState();
  });
  sp.play().catch(() => {});
  refreshPlayState();
}

function stopSnippet() {
  if (snippetPlayer) { snippetPlayer.pause(); snippetPlayer = null; }
  refreshPlayState();
}

function playVersion(sIdx, version) {
  const sent = sentences[sIdx];
  if (!sent || !version) return;
  if (!audio.paused) audio.pause();
  playSnippet(versionUrl(sent, version));
}

// ── Playback (single audio element + server-rendered preview) ──

function hasPendingChanges() {
  for (const s of sentences) {
    const active = s.active_version;
    const applied = s.applied_version || "v0";
    if (active && active !== "v0" && active !== applied) return true;
  }
  return false;
}

function pendingSignature() {
  const parts = [];
  for (const s of sentences) {
    const active = s.active_version;
    const applied = s.applied_version || "v0";
    if (active && active !== "v0" && active !== applied) {
      parts.push(s.chunk + ":" + s.local_index + ":" + active);
    }
  }
  return parts.sort().join("|");
}

async function ensurePlaybackUrl() {
  const sig = pendingSignature();
  const base = "/api/project/" + encodeURIComponent(project);
  if (!sig) return base + "/audio?v=" + playVersionStamp;

  if (sig !== lastPreviewSig) {
    setStatus("Rendering preview...", "");
    try {
      const res = await fetch(base + "/preview", { method: "POST" });
      const result = await res.json();
      if (result.error) throw new Error(result.error);
      if (result.preview) {
        lastPreviewSig = sig;
        playVersionStamp++;
        return base + "/preview-audio?v=" + playVersionStamp;
      }
    } catch (err) {
      showToast("Preview render failed: " + err.message, "error");
      setStatus("Preview render failed", "error");
      return base + "/audio?v=" + playVersionStamp;
    }
  }
  return base + "/preview-audio?v=" + playVersionStamp;
}

function loadIfNeeded(url) {
  if (audio.dataset.playUrl === url) return;
  audio.dataset.playUrl = url;
  audio.src = url;
  audio.load();
}

async function playFromCurrent() {
  try {
    const url = await ensurePlaybackUrl();
    loadIfNeeded(url);
    if (audio.paused) await audio.play();
  } catch (err) {
    showToast("Playback failed: " + err.message, "error");
  }
  refreshPlayState();
}

function togglePlay() {
  stopSnippet();
  if (audio.paused) {
    playFromCurrent();
  } else {
    audio.pause();
  }
}

function seekTo(t) {
  if (!audio.duration) return;
  audio.currentTime = Math.max(0, Math.min(audio.duration, t));
}

async function seekAudio(sIdx, wIdx) {
  const sent = sentences[sIdx];
  if (!sent) return;
  const word = sent.words[wIdx];
  stopSnippet();
  try {
    const url = await ensurePlaybackUrl();
    loadIfNeeded(url);
    seekTo(word ? word.start_sec : sent.start_sec);
    if (audio.paused) await audio.play();
  } catch (err) {
    showToast("Playback failed: " + err.message, "error");
  }
}

document.getElementById("play-btn").addEventListener("click", togglePlay);

function refreshPlayState() {
  const playing = !audio.paused || (!!snippetPlayer && !snippetPlayer.paused);
  if (playing !== isPlaying) {
    isPlaying = playing;
    updatePlayButton();
  }
}

function updatePlayButton() {
  document.getElementById("play-btn").innerHTML = isPlaying ? ICONS.pause : ICONS.play;
}

// ── Progress + Word Highlighter ──

let lastHighlight = null;

function highlightAt(t) {
  let target = null;
  for (const s of sentences) {
    if (t >= s.start_sec && t < s.end_sec) { target = s; break; }
  }
  let found = null;
  if (target) {
    for (let wIdx = 0; wIdx < target.words.length; wIdx++) {
      const w = target.words[wIdx];
      if (t >= w.start_sec && t < w.end_sec) {
        found = ".word[data-s-idx=\"" + target.index + "\"][data-w-idx=\"" + wIdx + "\"]";
        break;
      }
    }
  }
  if (found !== lastHighlight) {
    if (lastHighlight) {
      const prev = document.querySelector(lastHighlight);
      if (prev) prev.classList.remove("active");
    }
    if (found) {
      const el = document.querySelector(found);
      if (el) el.classList.add("active");
    }
    lastHighlight = found;
  }
}

function setupAudio() {
  audio.addEventListener("play", refreshPlayState);
  audio.addEventListener("pause", refreshPlayState);
  audio.addEventListener("ended", () => {
    stopSnippet();
    refreshPlayState();
  });

  document.getElementById("progress-track").addEventListener("click", (e) => {
    if (!audio.duration) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    seekTo(frac * audio.duration);
  });

  (function monitor() {
    if (audio.duration) {
      const t = audio.currentTime;
      const pct = (t / audio.duration) * 100;
      document.getElementById("progress-fill").style.width = Math.max(0, Math.min(100, pct)) + "%";
      document.getElementById("time-display").textContent =
        formatTime(t) + " / " + formatTime(audio.duration);
      if (!audio.paused) highlightAt(t);
    }
    requestAnimationFrame(monitor);
  })();
}

function refreshAudio() {
  stopSnippet();
  lastPreviewSig = null;
  playVersionStamp++;
  audio.dataset.playUrl = "/api/project/" + encodeURIComponent(project) + "/audio?v=" + playVersionStamp;
  audio.src = audio.dataset.playUrl;
  audio.load();
}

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
    applyButtonState();
    updateReadyStatus();
    if (pane) pane.scrollTop = scrollTop;
  } catch (err) {
    showToast("Reload failed: " + err.message, "error");
  }
}

// ── Apply ──

function applyButtonState() {
  const btn = document.getElementById("btn-apply");
  btn.disabled = !hasPendingChanges();
}

function updateReadyStatus() {
  let pendingCount = 0;
  for (const s of sentences) {
    const active = s.active_version;
    const applied = s.applied_version || "v0";
    if (active && active !== "v0" && active !== applied) pendingCount++;
  }
  if (pendingCount > 0) {
    setStatus(pendingCount + " change" + (pendingCount > 1 ? "s" : "") + " pending — Apply to commit", "");
  } else {
    setStatus("Ready", "success");
  }
}

async function handleApply() {
  const chunks = new Set();
  for (const s of sentences) {
    const active = s.active_version;
    const applied = s.applied_version || "v0";
    if (active && active !== "v0" && active !== applied) chunks.add(s.chunk);
  }
  if (chunks.size === 0) return;

  setStatus("Applying versions...", "");
  const btn = document.getElementById("btn-apply");
  btn.disabled = true;
  btn.classList.add("busy");

  try {
    for (const chunk of chunks) {
      const res = await fetch("/api/project/" + encodeURIComponent(project) + "/apply", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ chunk }),
      });
      const result = await res.json();
      if (result.error) throw new Error(result.error);
    }
    const rj = await fetch("/api/project/" + encodeURIComponent(project) + "/rejoin", { method: "POST" });
    const rjResult = await rj.json();
    if (rjResult.status === "error") throw new Error(rjResult.message);
    refreshAudio();
    showToast("Apply complete — audio, subtitles and map rebuilt", "success");
    setStatus("Apply complete", "success");
    await reloadData();
  } catch (err) {
    showToast("Apply failed: " + err.message, "error");
    setStatus("Apply failed", "error");
  } finally {
    btn.disabled = false;
    btn.classList.remove("busy");
    applyButtonState();
  }
}

document.getElementById("btn-apply").addEventListener("click", handleApply);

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
  let fixedCount = 0;
  for (const s of sentences) {
    if ((s.versions || []).length > 0) fixedCount++;
  }
  const editedCount = sentences.filter(s => s.editedText).length;
  const label = fixedCount + " / " + sentences.length + " fixed";
  document.getElementById("stats-label").textContent = editedCount > 0 ? label + " + " + editedCount + " edited" : label;
}

loadProjects();
setupAudio();
