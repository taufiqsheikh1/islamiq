---
name: image-prompt-qa
description: Audit and fix image prompts for islamiq videos — flags scenes where the weak image model would add humans (especially women) and gives the workflow to regenerate only the offending scene. Use after drafting design.yaml and after generation when a scene needs replacement.
---

# Skill: image-prompt-qa

Use this skill whenever image prompts are being written or reviewed for an islamiq video:
after drafting design.yaml (before picture generation), and again after generation if
any scene needs regeneration. The image model (Pollinations/flux) is weak: it adds
humans — especially women — to any scene that offers them a place, and it can misread
objects (a rolled scroll, a vessel) as human silhouettes. Prompts are the only defense.

## The One Rule

A scene is safe ONLY if a human could not naturally exist in it. If a person walked
into the composition and it would still "make sense", the prompt is wrong — rewrite
until the answer is no.

## Approved Scene Families (only these five)

1. **Vast landscape** — dunes, lakes, ridges, ocean, desert. No shoreline, no walkable
   path, no foreground detail near the camera.
2. **Sky phenomenon** — stars, aurora, meteor, dawn seam, light beam through mist,
   luminous partition, cloud rings.
3. **Edge-to-edge macro texture** — carved wood grain, gold filigree, leather binding,
   dew on a web, water-surface mirror, stone strata cracks, drifting embers. The texture
   fills the entire frame.
4. **Single object in pure void** — one flame, a stack of books, glowing pages. Nothing
   else exists: no walls, no floors, no tables, no shelves.
5. **Architecture, three forms only** — (a) tiny and far away in an aerial shot,
   (b) viewed from directly beneath so only the arch/ceiling frames the sky, with no
   ground level visible, (c) pure texture macro of a carved detail (never a full door,
   gate, window, or room).

## Structurally Forbidden (these are PLACES, not words)

Corridors, hallways, rooms with visible floor+walls, benches, desks, chairs, tables,
doorways and gates at ground level, paths, trails, courtyards, eye-level gardens,
hall shelves, staircases, lamp posts, porches, balconies, any horizon where a small
figure could stand, any handheld / carried / floating scroll-book-vessel (silhouette
risk against light), busts, statues, mannequins.

## Prompt Template (max 60 words)

```
[SHOT-TYPE] of [SUBJECT + LIGHT], [COMPOSITION RULE], [PALETTE], [MOOD]
```

- **SHOT-TYPE must be the first two words** — the weak model weighs early tokens:
  `Extreme close-up` / `Macro of` / `High aerial view` / `Wide panorama` / `Viewed
  from directly beneath`
- **COMPOSITION RULE is mandatory**: `fills the entire frame` / `nothing else in the
  frame` / `seen from high above` / `no ground level visible`
- Palette only from brand colors (midnight, navy, charcoal, gold, amber, crimson, cream).
- Long prompts get ignored — stay under 60 words.

## Self-Check Before Saving Any Prompt

1. *Would the composition still make sense with a person in it?* → rewrite.
2. *Could any described object read as a human silhouette against the light?*
   (scrolls, cloaks, vessels, tall thin shapes) → remove the object.
3. *Is there any floor, path, doorway, or horizon near the camera?* → remove it.
4. *Does it start with a SHOT-TYPE and stay under 60 words?* → fix if not.

## QA Workflow

1. Run `python -m core.prompt_tools <project> list` — read ALL prompts in one pass.
2. Flag every prompt that violates The One Rule, a forbidden place, the template,
   or repeats a composition used by a neighboring node.
3. Fix flagged ones one by one: `python -m core.prompt_tools <project> set <id> "..."`
   (or edit design.yaml directly) — re-check each fix against the Self-Check.
4. Run `python -m core.review_plan <project>` — the IMAGE RATE check must pass
   (3 ±0.5 pictures per minute, no gap >45s, no node <6s).
5. Only then generate pictures. If any generated picture still shows a human, rewrite
   that scene's prompt structurally (not a seed retry) and regenerate only that scene
   with `run.py images --only <id>`.
