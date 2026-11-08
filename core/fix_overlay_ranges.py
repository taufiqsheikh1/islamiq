"""core/fix_overlay_ranges.py — auto-correct overlay sentence ranges in design.yaml.

Reusable tool: for every *dynamic* overlay with 2+ text items, recompute its
`sent: [a, b]` range so it covers exactly the sentences each text item is spoken
during. The compiler (`core/tree_plan.py`) derives word-level item timing from the
overlay's range; if an item's true sentence is outside the range the sync breaks
(silent starts, multi-second gaps). verse_card ranges are left untouched.

Usage:
  python -m core.fix_overlay_ranges <project> [--dry-run]

The tool is expand-only: it widens a `dynamic` overlay's range when a text
item's best-matching sentence falls outside it. It never narrows ranges and
never touches `verse_card` overlays. `--dry-run` prints the proposed changes
and the coverage/order notes without writing design.yaml.

Workflow:
  python -m core.fix_overlay_ranges <project> --dry-run   # inspect
  python -m core.fix_overlay_ranges <project>             # apply
  python -m core.tree_plan <project>                      # recompile
  python -m core.review_plan <project>                    # re-verify

Default writes the corrected ranges back to design.yaml.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

BRANCH_RE = re.compile(r"^  - id:")
RANGE_RE = re.compile(r"^    sentence_range: \[(\d+), (\d+)\]")
SENT_RE = re.compile(r"^      - sent: \[(\d+), (\d+)\]")
LAYOUT_RE = re.compile(r"^        layout: (\S+)")
TEXT_ITEM_RE = re.compile(r'^          - text: "(.*)"\s*$')


def norm(t: str) -> set:
    return set("".join(ch for ch in t if ch.isalpha() or ch.isspace()).split())


def load_sentences(proj: Path) -> list[dict]:
    sm_path = proj / "sentence_map.json"
    if not sm_path.exists():
        sys.exit(f"sentence_map.json not found in {proj}")
    return json.loads(sm_path.read_text(encoding="utf-8"))["sentences"]


def best_match(text: str, sents, lo: int, hi: int) -> tuple[int, int]:
    q = norm(text)
    best_idx, best_score = lo, -1
    hi = min(hi, len(sents) - 1)
    for idx in range(lo, hi + 1):
        s_words = norm(sents[idx]["text"])
        overlap = len(q & s_words)
        prefix = text[:6].strip()
        if prefix and prefix in sents[idx]["text"]:
            overlap += 3
        if overlap > best_score:
            best_score, best_idx = overlap, idx
    return best_idx, best_score


def main() -> None:
    # Windows consoles default to cp1252; design.yaml contains Bengali/Arabic.
    # Reconfigure stdout so coverage notes never crash on unmappable characters.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    proj = Path("projects") / sys.argv[1]
    design = proj / "design.yaml"
    if not design.exists():
        sys.exit(f"design.yaml not found in {proj}")
    dry = "--dry-run" in sys.argv
    sents = load_sentences(proj)
    lines = design.read_text(encoding="utf-8").split("\n")

    # ── Tokenise ──
    branches: list[dict] = []
    cur_b: dict | None = None
    cur_ov: dict | None = None
    for i, ln in enumerate(lines):
        if BRANCH_RE.match(ln):
            cur_b = {"line": i, "srange": None, "overlays": []}
            branches.append(cur_b)
            cur_ov = None
            continue
        if cur_b is None:
            continue
        m = RANGE_RE.match(ln)
        if m and cur_b["srange"] is None:
            cur_b["srange"] = (int(m.group(1)), int(m.group(2)))
            continue
        m = SENT_RE.match(ln)
        if m:
            cur_ov = {"sent": [int(m.group(1)), int(m.group(2))], "line": i,
                      "layout": None, "texts": []}
            cur_b["overlays"].append(cur_ov)
            continue
        if cur_ov is None:
            continue
        m = LAYOUT_RE.match(ln)
        if m and cur_ov["layout"] is None:
            cur_ov["layout"] = m.group(1)
            continue
        m = TEXT_ITEM_RE.match(ln)
        if m:
            cur_ov["texts"].append(m.group(1).strip())

    changes: list[str] = []
    edits: dict[int, str] = {}  # line -> new `- sent:` text
    gaps: list[str] = []

    for b in branches:
        blo, bhi = b["srange"]
        ovs = b["overlays"]

        # EXPAND-ONLY fix for dynamic multi-item overlays: if any text item's
        # true sentence falls OUTSIDE the current range, widen the range to
        # include it. Never narrow — a range covering extra narrative sentences
        # is harmless for item timing and keeps those sentences covered.
        for ov in ovs:
            if ov["layout"] != "dynamic" or len(ov["texts"]) < 2:
                continue
            bests = [best_match(t, sents, blo, bhi)[0] for t in ov["texts"]]
            lo, hi = tuple(ov["sent"])
            new_lo = min([lo] + bests)
            new_hi = max([hi] + bests)
            if (new_lo, new_hi) != (lo, hi):
                changes.append(f'{b["line"]}: {ov["line"]} sent {ov["sent"]} -> [{new_lo},{new_hi}]')
                ov["sent"] = [new_lo, new_hi]
                edits[ov["line"]] = f"      - sent: [{new_lo}, {new_hi}]"

        # coverage / order report
        spans = []
        for ov in ovs:
            label = ov["layout"] or "?"
            if ov["texts"]:
                label += f"({ov['texts'][0][:14]})"
            spans.append((ov["sent"][0], ov["sent"][1], label))
        spans.sort()
        for k in range(1, len(spans)):
            prev_end = spans[k - 1][1]
            cur_start = spans[k][0]
            if cur_start <= prev_end:
                gaps.append(f'{b["line"]}: OVERLAP {spans[k-1]} vs {spans[k]}')
            elif cur_start > prev_end + 1:
                gaps.append(f'{b["line"]}: GAP sents {prev_end+1}..{cur_start-1} :: {spans[k-1][2]} -> {spans[k][2]}')
        # leading/trailing coverage within branch
        if spans:
            if spans[0][0] > blo:
                gaps.append(f'{b["line"]}: LEADING UNCOVERED sents {blo}..{spans[0][0]-1}')
            if spans[-1][1] < bhi:
                gaps.append(f'{b["line"]}: TRAILING UNCOVERED sents {spans[-1][1]+1}..{bhi}')

    if gaps:
        print("=== COVERAGE / ORDER NOTES (manual attention needed) ===")
        print("\n".join(gaps))
        print()

    if not changes:
        print("No dynamic ranges need adjustment.")
        return

    print(f"=== {len(changes)} range change(s) ===")
    for c in changes:
        print("  " + c)

    if dry:
        print("\n[dry-run] nothing written.")
        return

    for ln_idx, new_txt in edits.items():
        lines[ln_idx] = new_txt
    design.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nWrote {len(edits)} update(s) -> {design}")
    print("Re-run review_plan to confirm.")


if __name__ == "__main__":
    main()