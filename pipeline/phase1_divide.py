"""pipeline/phase1_divide.py — Phase 1: Divide (recursive fractal scene tree).

Input:  projects/<name>/sentence_map.json
Output: projects/<name>/design_tree.json
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

from core import config, llm
from schemas.sentence import SentenceMap
from schemas.fractal import FractalTree, FractalNode, SentenceRange


MIN_DURATION_SEC = 20.0
MAX_DEPTH = 4
MIN_SENTENCES_TO_SPLIT = 8


def _load_prompt(name: str) -> str:
    path = Path(__file__).parent.parent / "prompts" / f"{name}.txt"
    return path.read_text(encoding="utf-8")


def _generate_director_note(script_text: str) -> str:
    prompt = _load_prompt("director_note").format(script_text=script_text)
    print("  🎬 Generating global director note...")
    note = llm.ask(prompt, temperature=0.3, max_tokens=256)
    if note is None:
        print("  ⚠ Director note failed, using fallback.")
        note = "A reflective Bengali Islamic educational narration with a calm, reverent mood and steady pacing."
    return note.strip()


def _ask_split(director_note: str, sm: SentenceMap, start_idx: int,
               end_idx: int) -> list[int]:
    """Ask the LLM where to split the inclusive sentence range."""
    segment_text = sm.text_for_range(start_idx, end_idx)
    duration = sm.sentences[end_idx].end_sec - sm.sentences[start_idx].start_sec

    prompt = _load_prompt("segment_split").format(
        director_note=director_note,
        start_idx=start_idx,
        end_idx=end_idx,
        duration_sec=duration,
        segment_text=segment_text,
    )

    result = llm.ask_json(prompt, temperature=0.3, max_tokens=512)
    if not isinstance(result, dict):
        return []

    splits = result.get("split_after_indices", [])
    if not isinstance(splits, list):
        return []

    # Sanitize: keep only valid indices strictly inside the range.
    valid = [i for i in splits
             if isinstance(i, int) and start_idx <= i < end_idx]
    return sorted(set(valid))


def _build_node(sm: SentenceMap, director_note: str, start_idx: int,
                end_idx: int, depth: int, counter: iter) -> FractalNode:
    """Recursively build a fractal node."""
    start_sec = sm.sentences[start_idx].start_sec
    end_sec = sm.sentences[end_idx].end_sec
    node_id = f"node_{next(counter)}"

    node = FractalNode(
        id=node_id,
        depth=depth,
        range=SentenceRange(
            start_idx=start_idx,
            end_idx=end_idx,
            start_sec=start_sec,
            end_sec=end_sec,
        ),
    )

    duration = end_sec - start_sec
    sentence_count = end_idx - start_idx + 1

    # Circuit breakers.
    if duration < MIN_DURATION_SEC or depth >= MAX_DEPTH or sentence_count < MIN_SENTENCES_TO_SPLIT:
        return node

    split_after = _ask_split(director_note, sm, start_idx, end_idx)
    if not split_after:
        return node

    # Convert "split after" indices into child ranges.
    boundaries = [start_idx - 1] + split_after + [end_idx]
    children: list[FractalNode] = []
    for i in range(len(boundaries) - 1):
        child_start = boundaries[i] + 1
        child_end = boundaries[i + 1]
        if child_start > child_end:
            continue
        child = _build_node(sm, director_note, child_start, child_end,
                            depth + 1, counter)
        children.append(child)

    if children:
        node.children = children

    return node


def _propagate_context(
    node: FractalNode,
    sm: SentenceMap,
    director_note: str,
    parent_context: str,
    parent_narrative_role: str,
    skip_llm: bool,
) -> str:
    """Walk the tree top-down. For non-leaf nodes, call LLM to generate
    design context. Accumulate context through the ancestor chain and
    write it into each node's inherited_context field. Returns a summary
    that children can reference."""
    segment_text = sm.text_for_range(node.range.start_idx, node.range.end_idx)
    duration = node.duration_sec

    if node.is_leaf:
        node.inherited_context = parent_context
        return parent_context

    if skip_llm:
        summary = f"Branch covering sentences {node.range.start_idx}-{node.range.end_idx}"
        role = "body"
        node.context_summary = summary
        node.narrative_role = role
        node.inherited_context = parent_context
    else:
        prompt = _load_prompt("node_context").format(
            director_note=director_note,
            parent_context=parent_context or "This is the root — the entire video.",
            depth=node.depth,
            start_idx=node.range.start_idx,
            end_idx=node.range.end_idx,
            duration_sec=duration,
            segment_text=segment_text,
        )
        result = llm.ask_json(prompt, temperature=0.3, max_tokens=256)
        if isinstance(result, dict):
            summary = result.get("context_summary", "")
            role = result.get("narrative_role", "body")
            node.context_summary = summary
            node.narrative_role = role
        else:
            summary = ""
            role = "body"
            node.context_summary = summary
            node.narrative_role = role

    accumulated = parent_context
    if node.context_summary:
        depth_label = "Root" if node.depth == 0 else f"Branch depth {node.depth}"
        accumulated = (
            f"{parent_context}\n"
            f"  [{depth_label}] {node.context_summary}"
            if parent_context
            else f"[{depth_label}] {node.context_summary}"
        )
    node.inherited_context = accumulated

    child_contexts = []
    for child in node.children:
        child_ctx = _propagate_context(
            child, sm, director_note, accumulated, node.narrative_role, skip_llm,
        )
        child_contexts.append(child_ctx)

    return accumulated


def run(project: str, *, skip_llm: bool = False) -> FractalTree:
    """Build the fractal tree for a project."""
    proj = config.project_dir(project)
    sm_path = proj / "sentence_map.json"
    if not sm_path.exists():
        raise FileNotFoundError(f"sentence_map.json not found in {proj}")

    sm = SentenceMap.model_validate_json(sm_path.read_text(encoding="utf-8"))
    script_text = "\n".join(s.text for s in sm.sentences)

    if skip_llm:
        director_note = "Fallback director note (LLM disabled)."
    else:
        director_note = _generate_director_note(script_text)

    print(f"  📐 Building fractal tree over {len(sm.sentences)} sentences...")
    counter = iter(range(1, 10000))
    root = _build_node(sm, director_note, 0, len(sm.sentences) - 1, 0, counter)

    print(f"  🌳 Propagating design context through tree...")
    _propagate_context(root, sm, director_note, "", "", skip_llm)

    tree = FractalTree(root=root, director_note=director_note)

    # Write debug artifact.
    tree_path = proj / "design_tree.json"
    tree_path.write_text(
        json.dumps(tree.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    leaves = tree.leaves()
    print(f"  ✓ design_tree.json written ({len(leaves)} leaf scene(s))")
    return tree


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m pipeline.phase1_divide <project_name>")
        sys.exit(1)
    run(sys.argv[1])
