"""core/prompt_tools.py — inspect and edit image prompts isolated from design.yaml.

Usage:
  python -m core.prompt_tools <project> list
  python -m core.prompt_tools <project> get <n>
  python -m core.prompt_tools <project> set <n> "<new prompt text>"

`list` prints every branch's prompt in one pass for batch QA.
`get` prints one prompt in full.
`set` rewrites one branch's image_prompt via line surgery — the rest of the YAML
(bytes, comments, formatting) is untouched. Warnings are printed but never block.
"""
from __future__ import annotations

import json
import re
import sys
import textwrap
from pathlib import Path

HABITAT_WORDS = [
    "corridor", "hallway", "bench", "desk", "chair", "table", "doorway",
    "door", "gate", "stairs", "stairway", "steps", "staircase", "courtyard",
    "garden", "alley", "street", "shelf", "shelves", "aisle", "hall", "room",
    "lobby", "porch", "balcony", "path", "trail", "walkway", "interior",
    "kitchen", "window seat", "pavilion", "alcove",
]
SHOT_TYPES = [
    "extreme close-up", "macro of", "macro view", "high aerial view",
    "wide panorama", "viewed from directly beneath", "extreme macro",
]
MAX_WORDS = 60
ID_RE = re.compile(r"^  - id: (.+)$")
RANGE_RE = re.compile(r"^    sentence_range: \[(\d+), (\d+)\]")
PROMPT_RE = re.compile(r"^    image_prompt: >\s*$")


def _read(path: Path) -> tuple[str, str]:
    text = path.read_text(encoding="utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    return text, nl


def _branches(text: str) -> list[dict]:
    """Locate every branch block: id, sentence_range, prompt line span."""
    lines = text.split("\n")
    out: list[dict] = []
    cur: dict | None = None
    for i, line in enumerate(lines):
        m = ID_RE.match(line)
        if m:
            cur = {"id": m.group(1).strip(), "id_line": i, "range": None,
                   "prompt_line": None, "prompt_end": None}
            out.append(cur)
            continue
        if cur is None:
            continue
        m = RANGE_RE.match(line)
        if m and cur["range"] is None:
            cur["range"] = (int(m.group(1)), int(m.group(2)))
        if PROMPT_RE.match(line) and cur["prompt_line"] is None:
            cur["prompt_line"] = i
            j = i + 1
            while j < len(lines):
                s = lines[j]
                if s.strip() and not s.startswith("      "):
                    break
                j += 1
            cur["prompt_end"] = j  # first line after the folded block
    return out


def _prompt_text(lines: list[str], br: dict) -> str:
    body = lines[br["prompt_line"] + 1: br["prompt_end"]]
    return " ".join(s.strip() for s in body if s.strip())


def _load_durations(proj: Path, br: dict) -> tuple[float, float]:
    sm_path = proj / "sentence_map.json"
    if not sm_path.exists():
        return 0.0, 0.0
    sm = json.loads(sm_path.read_text(encoding="utf-8"))["sentences"]
    a, b = br["range"] if br["range"] else (0, 0)
    if b >= len(sm):
        return 0.0, 0.0
    return sm[a]["start_sec"], sm[b]["end_sec"]


def _stats(brs: list[dict], durs: list[tuple[float, float]]) -> list[str]:
    notes = []
    if not brs:
        return ["  (no branches found)"]
    total = durs[-1][1] - durs[0][0] if durs and durs[-1][1] else 0.0
    rate = len(brs) * 60.0 / total if total else 0.0
    notes.append(f"  branches: {len(brs)} | span: {total/60:.2f} min "
                 f"| rate: {rate:.2f} pics/min (target 3.0 ±0.5)")
    starts = [d[0] for d in durs]
    for k in range(1, len(starts)):
        if starts[k] - starts[k - 1] > 45:
            notes.append(f"  GAP >45s before #{k} ({brs[k]['id']})")
    for k, d in enumerate(durs):
        if d[1] - d[0] < 6:
            notes.append(f"  SHORT <6s #{k} ({brs[k]['id']})")
    return notes


def _warn(prompt: str) -> list[str]:
    warns = []
    words = len(prompt.split())
    if words > MAX_WORDS:
        warns.append(f"long: {words} words (max {MAX_WORDS})")
    low = prompt.lower()
    hits = [w for w in HABITAT_WORDS if re.search(r"\b" + re.escape(w) + r"\b", low)]
    if hits:
        warns.append("habitat words: " + ", ".join(hits))
    if not any(low.startswith(s) for s in SHOT_TYPES):
        warns.append("does not start with a SHOT-TYPE")
    if re.search(r"\b(person|people|figure|silhouette|woman|man|child)\b", low):
        warns.append("human noun present")
    return warns


def cmd_list(proj: Path) -> None:
    text, _ = _read(proj / "design.yaml")
    brs = _branches(text)
    lines = text.split("\n")
    durs = [_load_durations(proj, b) for b in brs]
    flagged = []
    for k, br in enumerate(brs):
        p = _prompt_text(lines, br)
        d = durs[k]
        rng = f"[{br['range'][0]},{br['range'][1]}]" if br["range"] else "[?]"
        span = f"{d[1]-d[0]:.0f}s" if d[1] else "?"
        print(f"\n#{k:<3} {br['id']}  sents {rng} ({span})")
        print(textwrap.fill(p, width=96, initial_indent="    ",
                            subsequent_indent="    "))
        warns = _warn(p)
        for w in warns:
            print(f"    [warn] {w}")
        if warns:
            flagged.append((k, br["id"], warns))
    print("\n" + "=" * 96)
    if flagged:
        print(f"FLAGGED PROMPTS ({len(flagged)}): use `set <n>` to rewrite")
        for k, bid, warns in flagged:
            print(f"  #{k} [{bid}] — {'; '.join(warns)}")
    else:
        print("No flagged prompts.")
    print("=" * 96)
    for n in _stats(brs, durs):
        print(n)


def cmd_get(proj: Path, n: int) -> None:
    text, _ = _read(proj / "design.yaml")
    brs = _branches(text)
    if n < 0 or n >= len(brs):
        sys.exit(f"index {n} out of range (0..{len(brs)-1})")
    lines = text.split("\n")
    print(_prompt_text(lines, brs[n]))


def cmd_set(proj: Path, n: int, new_prompt: str) -> None:
    text, nl = _read(proj / "design.yaml")
    brs = _branches(text)
    if n < 0 or n >= len(brs):
        sys.exit(f"index {n} out of range (0..{len(brs)-1})")
    br = brs[n]
    lines = text.split("\n")
    old = _prompt_text(lines, br)
    wrapped = textwrap.fill(new_prompt.strip(), width=74,
                            initial_indent="      ", subsequent_indent="      ")
    new_lines = wrapped.split("\n")
    lines[br["prompt_line"] + 1: br["prompt_end"]] = new_lines
    (proj / "design.yaml").write_text(nl.join(lines), encoding="utf-8", newline="")
    print(f"#{n} [{br['id']}] prompt replaced.")
    print(f"  old: {old[:90]}{'...' if len(old) > 90 else ''}")
    print(f"  new: {new_prompt.strip()[:90]}"
          f"{'...' if len(new_prompt.strip()) > 90 else ''}")
    for w in _warn(new_prompt):
        print(f"  WARNING: {w}")


def main() -> None:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    proj = Path("projects") / sys.argv[1]
    if not (proj / "design.yaml").exists():
        sys.exit(f"design.yaml not found in {proj}")
    cmd = sys.argv[2]
    if cmd == "list":
        cmd_list(proj)
    elif cmd == "get" and len(sys.argv) >= 4:
        cmd_get(proj, int(sys.argv[3]))
    elif cmd == "set" and len(sys.argv) >= 5:
        cmd_set(proj, int(sys.argv[3]), " ".join(sys.argv[4:]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
