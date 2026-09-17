const params = new URLSearchParams(window.location.search);
const project = params.get("project");

let sentences = [];
let isPlaying = false;
let activeEditIdx = -1;

// Playback state
let timeline = null;        // splice layout (needsSwap/dur/adjStart/adjEnd/adjTotal)
let snippetPlayer = null;   // version preview element

// ── Web Audio timeline engine ──
// Decodes the track + selected versions once, stitches them into ONE in-memory
// buffer, and plays it with a single source node. Nothing is re-rendered to disk.
const webAudioAvailable = !!(window.AudioContext || window.webkitAudioContext);
let actx = null;            // shared AudioContext (created lazily)
let mainBuf = null;         // decoded audio.mp3
let verBufs = {};           // version buffer cache: "chunk:sent:ver" -> AudioBuffer
let schedule = [];          // [{sIdx, buf, start, dur, tStart, tEnd}] on virtual timeline
let scheduleTotal = 0;      // total virtual duration (seconds)
let playBuf = null;         // combined virtual AudioBuffer (built from schedule)
let playSignature = null;   // active/applied signature the current playBuf was built from
let playSrc = null;         // the single playing AudioBufferSourceNode
let srcStartCtxTime = 0;    // context time when playSrc began
let srcStartOffset = 0;     // virtual position where playSrc began
let virtualPos = 0;         // current virtual position (seconds)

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
    resetWebAudio();
    renderScript();
    setupAudio();
    recomputeTimeline();
    preloadVersionBuffers();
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

  // Apply state classes
  const hasVersions = (sent.versions || []).length > 0;
  if (hasVersions) block.classList.add("fixed");
  if (sent.editedText) block.classList.add("edited");

  // Status dot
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
  if (!sent || !sent.chunk === undefined || sent.local_index === undefined) {
    showToast("Invalid sentence state", "error");
    return;
  }

  const body = { chunk: sent.chunk, sentence: sent.local_index };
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

// ── Version Audio Preview ──

function versionUrl(sent, version) {
  return "/api/project/" + encodeURIComponent(project) + "/version-audio/" + sent.chunk + "/" + sent.local_index + "/" + version;
}

function playSnippet(url, onEnd) {
  if (snippetPlayer) { snippetPlayer.pause(); snippetPlayer = null; }
  const sp = new Audio(url);
  snippetPlayer = sp;
  sp.addEventListener("play", refreshPlayState);
  sp.addEventListener("pause", refreshPlayState);
  sp.addEventListener("ended", () => {
    if (snippetPlayer !== sp) return;
    snippetPlayer = null;
    if (onEnd) onEnd();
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
  if (actx && actx.state === "running") pausePlayback();
  else if (!audio.paused) audio.pause();
  playSnippet(versionUrl(sent, version), null);
}

// ── Web Audio Engine ──

function usingWebAudio() {
  return !!(actx && mainBuf);
}

function getTotal() {
  if (schedule.length) return scheduleTotal;
  return audio.duration || 0;
}

function currentVirtualPos() {
  if (usingWebAudio() && actx.state === "running" && playSrc) {
    return actx.currentTime - srcStartCtxTime + srcStartOffset;
  }
  if (usingWebAudio()) return virtualPos;
  return audio.currentTime;
}

async function ensureActx() {
  if (actx) return actx;
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return null;
  actx = new AC();
  return actx;
}

async function ensureMainBuffer() {
  if (mainBuf) return mainBuf;
  await ensureActx();
  if (!actx) return null;
  const res = await fetch("/api/project/" + encodeURIComponent(project) + "/audio?ts=" + Date.now());
  if (!res.ok) throw new Error("audio fetch failed: " + res.status);
  const arr = await res.arrayBuffer();
  mainBuf = await actx.decodeAudioData(arr);
  return mainBuf;
}

function verKey(sent, version) {
  return sent.chunk + ":" + sent.local_index + ":" + version;
}

async function getVersionBuffer(sent, version) {
  const k = verKey(sent, version);
  if (verBufs[k]) return verBufs[k];
  await ensureActx();
  if (!actx) return null;
  const res = await fetch(versionUrl(sent, version));
  if (!res.ok) throw new Error("version fetch failed: " + res.status);
  const arr = await res.arrayBuffer();
  const buf = await actx.decodeAudioData(arr);
  verBufs[k] = buf;
  return buf;
}

// Decode selected-but-not-applied versions in the background so first play is instant.
function preloadVersionBuffers() {
  if (!webAudioAvailable || !timeline) return;
  ensureActx().then(() => {
    const todo = [];
    for (let i = 0; i < sentences.length; i++) {
      const s = sentences[i];
      if (timeline.needsSwap[i] && s.active_version) todo.push(s);
    }
    return Promise.all(todo.map(s => getVersionBuffer(s, s.active_version)));
  }).catch(() => {});
}

function resetWebAudio() {
  stopSources();
  if (actx && actx.state !== "closed") actx.suspend();
  mainBuf = null;
  verBufs = {};
  schedule = [];
  scheduleTotal = 0;
  playBuf = null;
  playSignature = null;
  virtualPos = 0;
}

function stopSources() {
  if (playSrc) {
    try { playSrc.stop(); } catch (e) {}
    try { playSrc.disconnect(); } catch (e) {}
    playSrc = null;
  }
}

function buildSchedule() {
  schedule = [];
  let shift = 0;
  for (let i = 0; i < sentences.length; i++) {
    const s = sentences[i];
    const D = Math.max(0.001, s.end_sec - s.start_sec);
    const seg = { sIdx: i };
    if (timeline.needsSwap[i] && s.active_version && verBufs[verKey(s, s.active_version)]) {
      const V = timeline.dur[i] || D;
      seg.buf = verBufs[verKey(s, s.active_version)];
      seg.start = 0;
      seg.dur = V;
    } else {
      seg.buf = mainBuf;
      seg.start = s.start_sec;
      seg.dur = D;
    }
    // Segments live on the FILE timeline (gaps preserved), shifted only by swaps.
    seg.tStart = s.start_sec + shift;
    seg.tEnd = seg.tStart + seg.dur;
    schedule.push(seg);
    if (timeline.needsSwap[i]) {
      const nextStart = (i + 1 < sentences.length) ? sentences[i + 1].start_sec : s.end_sec;
      const slot = Math.max(D, nextStart - s.start_sec);
      shift += seg.dur - slot;
    }
  }
  scheduleTotal = (mainBuf.duration || audio.duration || 0) + shift;
}

// Signature describing what the current combined buffer should contain.
function playSignatureString() {
  let sig = "";
  for (let i = 0; i < sentences.length; i++) {
    const s = sentences[i];
    if (timeline.needsSwap[i] && s.active_version) {
      sig += s.chunk + ":" + s.local_index + ":" + s.active_version + ";";
    }
  }
  return sig + "|" + Object.keys(verBufs).sort().join(",");
}

// Decode everything once and stitch it into a single in-memory AudioBuffer.
async function ensurePlayBuf() {
  await ensureMainBuffer();
  if (!actx || !mainBuf) throw new Error("audio decode failed");
  await preloadVersionBuffers();
  buildSchedule();
  const sig = playSignatureString();
  if (playBuf && playSignature === sig && playBuf.length === Math.max(1, Math.ceil(scheduleTotal * mainBuf.sampleRate))) {
    return playBuf;
  }
  const sr = mainBuf.sampleRate;
  const totalFrames = Math.max(1, Math.ceil(scheduleTotal * sr));
  const combined = actx.createBuffer(mainBuf.numberOfChannels, totalFrames, sr);
  const fileEnd = Math.round(mainBuf.duration * sr);
  for (let ch = 0; ch < combined.numberOfChannels; ch++) {
    const target = combined.getChannelData(ch);
    const fileData = mainBuf.getChannelData(ch);
    let fileFrame = 0;   // next unconsumed frame of the original file
    let outFrame = 0;    // next frame in the combined buffer
    for (const seg of schedule) {
      const s = sentences[seg.sIdx];
      // Preserve the original audio between the previous sentence and this one.
      const gapStart = fileFrame;
      const gapEnd = Math.min(Math.round(s.start_sec * sr), fileEnd);
      if (gapEnd > gapStart) {
        let n = Math.min(gapEnd - gapStart, totalFrames - outFrame);
        if (n > 0) target.set(fileData.subarray(gapStart, gapStart + n), outFrame);
        outFrame += n;
      }
      // Place this sentence at its (shifted) file position.
      outFrame = Math.round(seg.tStart * sr);
      const src = seg.buf.getChannelData(Math.min(ch, seg.buf.numberOfChannels - 1));
      const offsetFrame = Math.round(seg.start * sr);
      let n = Math.max(0, Math.min(Math.round(seg.dur * sr), src.length - offsetFrame));
      n = Math.min(n, totalFrames - outFrame);
      if (n > 0) target.set(src.subarray(offsetFrame, offsetFrame + n), outFrame);
      outFrame += Math.round(seg.dur * sr);
      // A version clip replaces the WHOLE slot (start -> next sentence's start),
      // so skip the rest of the slot in the original file — its tail/pause is
      // already covered by the clip. Otherwise resume right after this sentence.
      if (seg.buf !== mainBuf) {
        const nextStart = (seg.sIdx + 1 < sentences.length)
          ? sentences[seg.sIdx + 1].start_sec
          : mainBuf.duration;
        fileFrame = Math.round(nextStart * sr);
      } else {
        fileFrame = Math.round(s.end_sec * sr);
      }
    }
    // Preserve whatever comes after the last sentence.
    const tailStart = Math.min(fileFrame, fileEnd);
    if (fileEnd > tailStart && outFrame < totalFrames) {
      const n = Math.min(fileEnd - tailStart, totalFrames - outFrame);
      target.set(fileData.subarray(tailStart, tailStart + n), outFrame);
    }
  }
  playBuf = combined;
  playSignature = sig;
  return playBuf;
}

function startPlayback() {
  const head = 0.03;
  const base = actx.currentTime + head;
  const src = actx.createBufferSource();
  src.buffer = playBuf;
  src.connect(actx.destination);
  src.start(base, Math.max(0, virtualPos));
  playSrc = src;
  srcStartCtxTime = base;
  srcStartOffset = virtualPos;
}

function pausePlayback() {
  if (!actx) return;
  if (actx.state === "running" && playSrc) virtualPos = currentVirtualPos();
  stopSources();
  actx.suspend();
  refreshPlayState();
}

async function playFromCurrent() {
  try {
    await ensurePlayBuf();
  } catch (e) {
    playBuf = null;
  }
  if (!usingWebAudio()) {
    // Web Audio unavailable/failed -> fall back to the plain audio element.
    if (audio.src) {
      audio.currentTime = virtualPos;
      audio.play().catch(() => {});
    }
    refreshPlayState();
    return;
  }
  stopSources();
  startPlayback();
  if (actx.state === "suspended") await actx.resume();
  refreshPlayState();
}

async function togglePlay() {
  const pos = currentVirtualPos();
  const total = getTotal();
  if (usingWebAudio() && actx.state === "running" && pos < total - 0.01) {
    pausePlayback();
    return;
  }
  if (pos >= total - 0.01) virtualPos = 0;
  await playFromCurrent();
}

function seekTo(vt) {
  if (usingWebAudio()) {
    virtualPos = Math.max(0, Math.min(getTotal(), vt));
    if (actx.state === "running") {
      stopSources();
      startPlayback();
    }
  } else if (audio.duration) {
    audio.currentTime = vt;
  }
}

// ── Splice Timeline ──

function recomputeTimeline() {
  timeline = { needsSwap: [], dur: [], baseShift: [], adjStart: [], adjEnd: [], adjTotal: 0 };
  let shift = 0;
  for (let i = 0; i < sentences.length; i++) {
    const s = sentences[i];
    const D = Math.max(0.001, s.end_sec - s.start_sec);
    const active = s.active_version;
    const applied = s.applied_version || "v0";
    const hasActive = active && (s.versions || []).indexOf(active) !== -1;
    const needsSwap = hasActive && active !== applied;
    timeline.needsSwap[i] = needsSwap;
    const V = needsSwap && s.version_durations && s.version_durations[active]
      ? Math.max(0.001, s.version_durations[active])
      : D;
    timeline.dur[i] = needsSwap ? V : D;
    timeline.baseShift[i] = shift;
    timeline.adjStart[i] = s.start_sec + shift;
    timeline.adjEnd[i] = timeline.adjStart[i] + timeline.dur[i];
    if (needsSwap) {
      const nextStart = (i + 1 < sentences.length) ? sentences[i + 1].start_sec : s.end_sec;
      const slot = Math.max(D, nextStart - s.start_sec);
      shift += V - slot;
    }
  }
  timeline.baseShift[sentences.length] = shift;
  timeline.adjTotal = (audio.duration || 0) + shift;
}

// Virtual (playback) time -> { sentence index, file-equivalent time } for word highlight
function getFilePosition(vt) {
  if (!timeline || !sentences.length) return null;
  let i = 0;
  for (; i < sentences.length; i++) {
    if (vt < timeline.adjEnd[i]) break;
  }
  if (i >= sentences.length) i = sentences.length - 1;
  const s = sentences[i];
  const D = Math.max(0.001, s.end_sec - s.start_sec);
  const V = timeline.dur[i] || D;
  const within = Math.max(0, Math.min(V, vt - timeline.adjStart[i]));
  if (timeline.needsSwap[i]) {
    // Audio here is the version clip itself; position is inside the version clip.
    return { sIdx: i, fileT: s.start_sec, versionLocal: within };
  }
  const fileT = s.start_sec + within;
  return { sIdx: i, fileT };
}

// File time inside a sentence -> virtual (playback) time
function getVirtualForFile(sIdx, fileT) {
  const s = sentences[sIdx];
  if (!timeline) return fileT;
  if (timeline.needsSwap[sIdx]) {
    const D = Math.max(0.001, s.end_sec - s.start_sec);
    const V = timeline.dur[sIdx] || D;
    const frac = Math.max(0, Math.min(1, (fileT - s.start_sec) / D));
    return timeline.adjStart[sIdx] + frac * V;
  }
  return timeline.adjStart[sIdx] + (fileT - s.start_sec);
}

// ── Audio Player ──

function refreshPlayState() {
  let playing;
  if (usingWebAudio()) {
    const total = getTotal();
    const pos = currentVirtualPos();
    playing = actx.state === "running" && pos < total - 0.01;
  } else {
    playing = !audio.paused || (!!snippetPlayer && !snippetPlayer.paused);
  }
  if (playing !== isPlaying) {
    isPlaying = playing;
    updatePlayButton();
  }
}

function setupAudio() {
  audio.src = "/api/project/" + encodeURIComponent(project) + "/audio?ts=" + Date.now();
  audio.addEventListener("play", refreshPlayState);
  audio.addEventListener("pause", refreshPlayState);
  audio.addEventListener("ended", () => {
    stopSnippet();
    refreshPlayState();
  });
  audio.addEventListener("loadedmetadata", () => {
    recomputeTimeline();
  });
  audio.addEventListener("timeupdate", refreshPlayState);

  document.getElementById("progress-track").addEventListener("click", (e) => {
    const total = getTotal();
    if (!total) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const frac = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    seekTo(frac * total);
  });
  audio.load();
}

async function seekAudio(sIdx, wIdx) {
  const sent = sentences[sIdx];
  if (!sent) return;
  const word = sent.words[wIdx];
  const fileT = word ? word.start_sec : sent.start_sec;
  const vt = getVirtualForFile(sIdx, fileT);
  stopSnippet();
  seekTo(vt);
  if (webAudioAvailable) {
    if (!(actx && actx.state === "running")) await playFromCurrent();
  } else if (audio.paused) {
    audio.play().catch(() => {});
  }
}

document.getElementById("play-btn").addEventListener("click", async () => {
  if (!audio.src) return;
  stopSnippet();
  if (webAudioAvailable) {
    await togglePlay();
  } else if (audio.paused) {
    audio.play().catch(() => {});
  } else {
    audio.pause();
  }
});

function updatePlayButton() {
  document.getElementById("play-btn").innerHTML = isPlaying ? ICONS.pause : ICONS.play;
}

// ── Word Highlighter + Progress ──

(function startPlaybackMonitor() {
  let lastActive = null;

  function tick() {
    const total = getTotal();
    if (total) {
      const vt = currentVirtualPos();

      const pct = (vt / total) * 100;
      document.getElementById("progress-fill").style.width = Math.max(0, Math.min(100, pct)) + "%";
      document.getElementById("time-display").textContent =
        formatTime(vt) + " / " + formatTime(total);

      const playing = usingWebAudio()
        ? (actx.state === "running" && vt < total - 0.01)
        : (!audio.paused || (!!snippetPlayer && !snippetPlayer.paused));
      let found = null;
      if (playing) {
        const pos = getFilePosition(vt);
        if (pos) {
          const sent = sentences[pos.sIdx];
          const active = sent.active_version;
          const vw = (active && sent.version_words && sent.version_words[active]) || null;
          let t, list;
          if (timeline.needsSwap[pos.sIdx] && vw) {
            // Previewing a swap: the audio is the version clip; match its own words.
            t = pos.versionLocal;
            list = vw;
          } else if (vw && active !== "v0") {
            // Version already baked into the file; its words are clip-time (0-based).
            t = pos.fileT - sent.start_sec;
            list = vw;
          } else {
            t = pos.fileT;
            list = sent.words;
          }
          for (let wIdx = 0; wIdx < list.length; wIdx++) {
            const w = list[wIdx];
            if (t >= w.start_sec && t < w.end_sec) {
              const domIdx = (list === sent.words || list.length === sent.words.length)
                ? wIdx
                : sent.words.findIndex(ow => ow.text === w.text);
              if (domIdx >= 0) {
                found = ".word[data-s-idx=\"" + pos.sIdx + "\"][data-w-idx=\"" + domIdx + "\"]";
              }
              break;
            }
          }
        }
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
    recomputeTimeline();
    preloadVersionBuffers();
    renderScript();
    updateStats();
    applyButtonState();
    updateReadyStatus();
    if (pane) pane.scrollTop = scrollTop;
  } catch (err) {
    showToast("Reload failed: " + err.message, "error");
  }
}

// ── Apply (bulk-apply all saved versions) ──

function hasPendingChanges() {
  for (const s of sentences) {
    const active = s.active_version;
    const applied = s.applied_version || "v0";
    if (active && active !== "v0" && active !== applied) return true;
  }
  return false;
}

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
    const rm = await fetch("/api/project/" + encodeURIComponent(project) + "/remap", { method: "POST" });
    const rmResult = await rm.json();
    if (rmResult.status === "error") throw new Error(rmResult.message);
    refreshAudio();
    showToast("Apply complete", "success");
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

// Refresh the fallback audio element + drop stale decoded buffers.
function refreshAudio() {
  audio.src = "/api/project/" + encodeURIComponent(project) + "/audio?ts=" + Date.now();
  audio.load();
  mainBuf = null;
  verBufs = {};
  schedule = [];
  scheduleTotal = 0;
  playBuf = null;
  playSignature = null;
  virtualPos = 0;
  stopSources();
  if (actx && actx.state === "running") actx.suspend();
  recomputeTimeline();
}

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
