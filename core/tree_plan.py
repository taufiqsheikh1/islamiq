"""
core/tree_plan.py — generate production_plan.json from a narrative tree structure.

Usage: python -m core.tree_plan <project>

The tree describes branches (sentence ranges + image backdrops) and
leaves (overlay blocks with content-matched animation presets).
All timings are resolved from sentence_map.json afterward via plan_tools.sync.
"""
import json, math
from pathlib import Path
from core import config

FPS = 30
FR = lambda s: round(s * FPS)

# ── Animation Presets (based on content type) ─────────────────────────────────

PRESETS = {
    "sacred_arabic": {
        "type": "scaleIn", "dur_f": 35, "delay_f": 0, "from_y": None,
    },
    "sacred_translation": {
        "type": "fadeIn", "dur_f": 30, "delay_f": 30, "from_y": None,
    },
    "section_header": {
        "type": "scaleIn", "dur_f": 30, "delay_f": 0, "from_y": None,
    },
    "body_fade": {
        "type": "fadeIn", "dur_f": 30, "delay_f": 0, "from_y": None,
    },
    "list_title": {
        "type": "fadeIn", "dur_f": 25, "delay_f": 0, "from_y": None,
    },
    "list_item": {
        "type": "fadeIn", "dur_f": 25, "delay_f": 0, "from_y": None,
    },
    "critique_item": {
        "type": "slideUp", "dur_f": 20, "delay_f": 0, "from_y": 30,
    },
    "branching_item": {
        "type": "slideUp", "dur_f": 25, "delay_f": 0, "from_y": 20,
    },
    "warning_header": {
        "type": "scaleIn", "dur_f": 30, "delay_f": 0, "from_y": None,
    },
    "dua_body": {
        "type": "fadeIn", "dur_f": 35, "delay_f": 0, "from_y": None,
    },
}

def anim(preset_name, target_idx=0, delay_f=0):
    p = PRESETS[preset_name].copy()
    return {
        "target_index": target_idx,
        "type": p["type"],
        "start_frame_from_scene_start": delay_f,
        "duration_frames": p["dur_f"],
        "from_y": p["from_y"],
        "to_y": None,
    }

def text(t, style="body", delay_f=0):
    return {"text": t, "style": style, "delay_frames": delay_f}

def default_transition():
    return {"type": "fade", "frames": 15}

# ── Image Concepts ────────────────────────────────────────────────────────────

IMAGES = {
    "warm_masjid": "A serene, softly lit masjid interior with intricate Islamic geometric patterns on walls, gentle morning light streaming through an ornate arched window casting golden patterns on polished marble, warm amber and cream tones with gold accents, cinematic volumetric lighting, reverent atmosphere, 8K quality.",
    "desert_twilight": "A vast majestic desert landscape at twilight, deep indigo sky fading to golden horizon, a single brilliant star visible, soft rolling sand dunes stretching to infinity, serene and timeless, warm desert tones meeting cool blues, cinematic ultra-wide shot, 8K.",
    "white_marble": "A pristine white marble prayer hall with symmetrical arched columns, soft diffused daylight through geometric lattice windows creating ethereal light patterns, pure devotion, white and cream palette with silver highlights, cinematic stillness, 8K.",
    "golden_prayer": "A warm golden-lit prayer hall interior, single illuminated mihrab niche centered, soft amber light like divine radiance, dust motes in light beams, reverent and focused, warm gold and bronze, intimate composition, 8K.",
    "fractured_stone": "A stark high-contrast close-up of fractured stone with deep jagged cracks, harsh directional side-lighting creating dramatic shadows in fissures, cold desaturated blue-grey, gritty tense atmosphere, symbolic of fragmentation, cinematic macro, 8K.",
    "shattered_glass": "Shattered obsidian glass fragments with razor-sharp edges catching harsh white light against absolute blackness, high-contrast monochrome, cold violent atmosphere, extreme macro detail on fractured surfaces, symbolic of community shattering, 8K.",
    "storm_clouds": "Vast turbulent sky filled with dense brooding storm clouds in deep charcoal and slate grey, occasional distant lightning illuminating cloud edges with harsh white, oppressive and ominous, cinematic ultra-wide, high dynamic range, 8K.",
    "divine_light": "Single powerful shaft of golden sunlight piercing through dense storm clouds onto a dark landscape below, divine judgment and hope, high contrast between warm gold and deep charcoal, cinematic volumetric lighting, awe-inspiring, 8K.",
    "desert_campfire": "Serene desert twilight with soft rolling dunes under calm indigo sky, a single warm campfire glowing like a beacon of hope, peaceful and contemplative, warm amber against cool desert blues, minimalist, 8K.",
    "radiant_sunrise": "Radiant golden sunrise breaking over a peaceful horizon, soft rays spreading across the sky, pure divine light, warm gold amber and soft rose, ethereal transcendent, cinematic golden hour with lens flare, hopeful uplifting, 8K.",
}

# ── Build a Plan from a Tree ──────────────────────────────────────────────────

def build_plan(project: str, tree: dict, images_map: list[dict],
               director_note: str) -> dict:
    """
    tree = {
        "branches": [
            {
                "id": "foundation",
                "image": "warm_masjid",   # key from IMAGES
                "sentence_range": [0, 18],
                "overlays": [
                    {"sent": [0,7], "layout": "centered_title", "preset": "section_header",
                     "texts": [("ইসলামে প্রবেশের প্রথম ধাপ", "title", "section_header"),
                               ("আন্তরিক বিশ্বাস ও কালিমা", "body", "body_fade")]},
                    ...
                ]
            },
            ...
        ]
    }
    """
    proj = config.project_dir(project)
    sm = json.loads((proj / "sentence_map.json").read_text(encoding="utf-8"))
    sentences = sm["sentences"]
    total_dur = sentences[-1]["end_sec"]
    fps = FPS

    image_layers = []
    overlay_blocks = []
    overlay_id = 0

    for branch in tree["branches"]:
        si_branch, ei_branch = branch["sentence_range"]
        s_img = sentences[si_branch]["start_sec"]
        e_img = sentences[ei_branch]["end_sec"]
        sf_img = FR(s_img)
        ef_img = FR(e_img)

        image_layers.append({
            "id": branch.get("image_id", len(image_layers)),
            "start_frame": sf_img,
            "duration_frames": ef_img - sf_img,
            "start_sec": round(s_img, 3),
            "end_sec": round(e_img, 3),
            "concept": IMAGES[branch["image"]],
            "path": f"assets/scene_{branch.get('image_id', len(image_layers))}_base.png",
            "transition_in": default_transition(),
            "transition_out": default_transition(),
        })

        for ov in branch.get("overlays", []):
            si, ei = ov["sent"]
            ss = sentences[si]["start_sec"]
            ee = sentences[ei]["end_sec"]
            s_f = FR(ss)
            e_f = FR(ee)

            texts = []
            anims = []
            for i, tdata in enumerate(ov["texts"]):
                text_str, style, preset = tdata[0], tdata[1], tdata[2]
                base_delay = ov.get("stagger", 0)
                d_f = base_delay + (i * ov.get("stagger_per_item", 25))
                texts.append(text(text_str, style, d_f))
                anims.append(anim(preset, target_idx=i, delay_f=d_f))

            overlay_blocks.append({
                "id": overlay_id,
                "start_frame": s_f,
                "duration_frames": e_f - s_f,
                "start_sec": round(ss, 3),
                "end_sec": round(ee, 3),
                "layout": ov["layout"],
                "texts": texts,
                "animations": anims,
                "background_css": None,
                "transition_in": default_transition(),
                "transition_out": default_transition(),
                "style_summary": ov.get("summary", ""),
                "sentence_start_idx": si,
                "sentence_end_idx": ei,
                "start_offset_sec": 0.0,
                "end_offset_sec": 0.0,
            })
            overlay_id += 1

    return {
        "meta": {
            "fps": fps,
            "resolution": {"width": 1920, "height": 1080},
            "audio_path": "audio.mp3",
            "total_duration_sec": total_dur,
        },
        "image_layers": image_layers,
        "overlay_blocks": overlay_blocks,
        "director_note": director_note,
    }


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m core.tree_plan <project>")
        sys.exit(1)

    project = sys.argv[1]
    proj = config.project_dir(project)

    from core.plan_tools import load_sentence_map, sync_overlay_timings, normalise_paths

    sm = load_sentence_map(project)

    # ── Tree Definition ──────────────────────────────────────────────────────

    tree = {
        "branches": [
            # BRANCH A: Foundation + Kalimas (0-60s)
            {"image_id": 0, "image": "warm_masjid", "sentence_range": [0, 18],
             "overlays": [
                 # Intro
                 {"sent": [0, 3], "layout": "centered_title",
                  "texts": [("ইসলামে প্রবেশের প্রথম ধাপ", "title", "section_header"),
                            ("আন্তরিক বিশ্বাস ও কালিমা", "body", "body_fade")],
                  "summary": "Warm reverent introduction on masjid backdrop, establishing the theme."},
                 # Kalima heading
                 {"sent": [4, 7], "layout": "centered_title",
                  "texts": [("কালিমা তাইয়্যিবা ও শাহাদাহ", "title", "section_header")],
                  "summary": "Bold header announcing the sacred recitations to follow."},
                 # Kalima Tayyibah Arabic (no Bengali — appears later in A4)
                 {"sent": [8, 9], "layout": "verse_card",
                  "texts": [("لا إله إلا الله\nمحمد رسول الله", "arabic", "sacred_arabic")],
                  "summary": "Kalima Tayyibah — majestic golden Arabic calligraphy scales in. Bengali translation follows in the next block."},
                 # Kalima Tayyibah Bengali
                 {"sent": [10, 10], "layout": "cinematic_body",
                  "texts": [("\u201cআল্লাহ ছাড়া কোনো সত্য উপাস্য নেই;\nমুহাম্মাদ (সা.) আল্লাহর রাসূল।\u201d", "body", "body_fade")],
                  "summary": "Kalima Tayyibah Bengali rendering — the meaning anchors just as the narrator speaks it."},
                 # Kalima Shahadah Arabic (no Bengali — appears later in A6)
                 {"sent": [11, 13], "layout": "verse_card",
                  "texts": [("أشهد أن لا إله إلا الله وحده لا شريك له\nوأشهد أن محمدا رسول الله", "arabic", "sacred_arabic")],
                  "summary": "Kalima Shahadah — sacred Arabic scale-in. The longer testimony of faith."},
                 # Shahadah Bengali
                 {"sent": [14, 16], "layout": "cinematic_body",
                  "texts": [("\u201cআমি সাক্ষ্য দিচ্ছি যে আল্লাহ ছাড়া কোনো সত্য উপাস্য নেই।\nতিনি একক, তাঁর কোনো শরীক নেই।\nমুহাম্মাদ (সা.) আল্লাহর রাসূল।\u201d", "body", "body_fade")],
                  "summary": "Shahadah Bengali text, anchoring the meaning before transitioning to iman."},
                 # Iman transition
                 {"sent": [17, 18], "layout": "centered_title",
                  "texts": [("ইসলামে প্রবেশের দ্বিতীয় ধাপ", "title", "section_header"),
                            ("ঈমান", "title", "section_header")],
                  "summary": "Transition marker — from kalima recitation to the articles of faith."},
             ]},

            # BRANCH B: Iman — Articles of Faith (50-150s)
            {"image_id": 1, "image": "desert_twilight", "sentence_range": [19, 24],
             "overlays": [
                 {"sent": [19, 19], "layout": "centered_title",
                  "texts": [("সূরা আল-বাকারাহ, ২:১৭৭", "title", "section_header")],
                  "summary": "Verse reference as title card before the Arabic recitation."},
                 {"sent": [20, 24], "layout": "verse_card",
                  "texts": [("لَيْسَ الْبِرَّ أَنْ تُوَلُّوا وُجُوهَكُمْ قِبَلَ الْمَشْرِقِ وَالْمَغْرِبِ وَلَٰكِنَّ الْبِرَّ مَنْ آمَنَ بِاللَّهِ وَالْيَوْمِ الْآخِرِ وَالْمَلَائِكَةِ وَالْكِتَابِ وَالنَّبِيِّينَ", "arabic", "sacred_arabic"),
                            ("বরং প্রকৃত সৎকর্মশীল সে ব্যক্তি, যে ঈমান আনে\nআল্লাহর উপর, আখিরাতের দিনের উপর,\nফেরেশতাদের উপর, কিতাবসমূহের উপর, নবীগণের উপর।", "translation", "sacred_translation")],
                  "summary": "Quranic definition of righteousness against the majestic desert twilight."},
             ]},
            {"image_id": 2, "image": "white_marble", "sentence_range": [25, 46],
             "overlays": [
                 # Iman heading — use verse_card to break the centered_title monotony
                 {"sent": [25, 25], "layout": "verse_card",
                  "texts": [("ঈমানের মূল বিষয়সমূহ", "title", "section_header"),
                            ("ছয়টি মূল ভিত্তি", "body", "body_fade")],
                  "summary": "Iman heading as verse_card — breaks the centered_title sequence before the pillars."},
                 # Pillar 1 — Allah
                 {"sent": [26, 29], "layout": "centered_title",
                  "texts": [("১. এক আল্লাহর উপর বিশ্বাস", "title", "list_item")],
                  "summary": "Pillar 1: Tawheed. Clean title on marble, synced to speech."},
                 # Pillar 2 — Angels
                 {"sent": [30, 32], "layout": "centered_title",
                  "texts": [("২. ফেরেশতাদের উপর বিশ্বাস", "title", "list_item")],
                  "summary": "Pillar 2: Angels — same layout as all pillars for visual consistency."},
                 # Pillar 3 — Qiyamah
                 {"sent": [33, 36], "layout": "centered_title",
                  "texts": [("৩. কিয়ামত ও বিচার দিবসের উপর বিশ্বাস", "title", "list_item")],
                  "summary": "Pillar 3: Day of Judgment. Consistent treatment."},
                 # Pillar 4 — Prophets
                 {"sent": [37, 40], "layout": "centered_title",
                  "texts": [("৪. সকল নবী ও রাসূলের উপর বিশ্বাস", "title", "list_item")],
                  "summary": "Pillar 4: All prophets from Adam to Muhammad (AS)."},
                 # Pillar 5 — Books
                 {"sent": [41, 43], "layout": "centered_title",
                  "texts": [("৫. সকল আসমানি কিতাবের উপর বিশ্বাস", "title", "list_item")],
                  "summary": "Pillar 5: Divine books — Tawrat, Zabur, Injil, Quran."},
                 # Pillar 6 — Qadr
                 {"sent": [44, 46], "layout": "centered_title",
                  "texts": [("৬. তাকদীরের উপর বিশ্বাস", "title", "list_item"),
                            ("ভালো-মন্দ সবকিছু আল্লাহর জ্ঞান ও ইচ্ছাধীন", "body", "body_fade")],
                  "summary": "Pillar 6: Divine decree — includes subtext since the spoken content emphasizes Allah's encompassing will."},
             ]},

            # BRANCH C: Ibadat + Dark Reality (150-235s)
            {"image_id": 3, "image": "golden_prayer", "sentence_range": [47, 52],
             "overlays": [
                 {"sent": [47, 47], "layout": "centered_title",
                  "texts": [("ইসলামের তৃতীয় ধাপ", "title", "section_header"),
                            ("ইবাদত", "title", "section_header")],
                  "summary": "Transition marker — warm golden light, shift from belief to practice."},
                 {"sent": [48, 52], "layout": "cinematic_body",
                  "texts": [("মুসলিম সমাজের বাস্তবতা", "title", "section_header"),
                            ("দলাদলি, গ্রুপবাজি,\nকাফির-বিদআতি বলার বিষাক্ত কারখানা", "body", "critique_item")],
                  "summary": "Sharp tonal shift — the visual fractures as the script confronts sectarian reality."},
             ]},

            # BRANCH D: Division Breakdown — Shia, Sunni, Madhhabs (177-235s)
            {"image_id": 4, "image": "fractured_stone", "sentence_range": [53, 71],
             "overlays": [
                 # Shia-Sunni division
                 {"sent": [53, 58], "layout": "bullet_list",
                  "texts": [("প্রথমেই শিয়া ও সুন্নি — দুই দলে বিভক্ত", "title", "list_title"),
                            ("শিয়াদের মধ্যে অনেক উপদল ও শাখা", "body", "critique_item"),
                            ("সুন্নিরা আবার চার মাজহাবে বিভক্ত", "body", "critique_item")],
                  "stagger": 60, "stagger_per_item": 20,
                  "summary": "Shia-Sunni split as the first fracture — harsh slideUp against fractured stone."},
                 # Four Madhhabs — branching split_panel
                 {"sent": [59, 66], "layout": "split_panel",
                  "texts": [("চার মাজহাব\nহানাফি • মালেকি\nশাফেয়ী • হাম্বলি", "bullet", "branching_item"),
                            ("চার খলিফা, সাহাবা, তাবেঈন\nকেউ মাজহাব মানেননি!", "body", "critique_item"),
                            ("মাজহাব কারা বানালো?\nরাসূল (সা.)-এর ৬৯-২০৪ বছর পর!", "body", "critique_item"),
                            ("এটা কি সুন্নাহ থেকে সরে যাওয়া?\nএটা কি বিদআত নয়?", "body", "critique_item")],
                  "stagger": 60, "stagger_per_item": 25,
                  "summary": "The 4 madhhabs visualized as branching paths in split_panel — the central theological question."},
                 # Critical question → Bangladesh
                 {"sent": [67, 71], "layout": "cinematic_body",
                  "texts": [("সাহাবাদের যুগে যা ছিল না\nতা পরে বানিয়ে নেওয়া কেন?", "body", "critique_item"),
                            ("বাংলাদেশের নোংরা বাস্তবতা", "title", "section_header"),
                            ("একদম সোজা ও কঠোর কথায়", "body", "critique_item")],
                  "summary": "Provocative questioning transitioning into Bangladesh reality."},
             ]},

            # BRANCH E: Bangladesh Sectarian Breakdown (235-296s)
            {"image_id": 5, "image": "shattered_glass", "sentence_range": [72, 93],
             "overlays": [
                 # Ahle Hadith claims
                 {"sent": [72, 77], "layout": "bullet_list",
                  "texts": [("আহলে হাদিস ও সালাফিদের দাবি", "title", "list_title"),
                            ("'মাজহাব মানি না, বুখারীর সহীহ হাদিস মানি'", "body", "critique_item"),
                            ("'হানাফিদের নামাজ হয় না' — তাই মসজিদ আলাদা!", "body", "critique_item"),
                            ("আল্লাহ বলেছেন: কুরআনের অনুসরণ করো\nঅথচ তারা হলো হাদিসের অনুসারী", "body", "critique_item")],
                  "stagger": 45, "stagger_per_item": 20,
                  "summary": "Ahle Hadith claims and the Quran's response — first fracture point in Bangladesh. Sharp slideUp."},
                 # Hanafi accusations — cinematic_body to break bullet_list monotony
                 {"sent": [78, 85], "layout": "cinematic_body",
                  "texts": [("হানাফিদের বিরুদ্ধে অভিযোগ", "title", "list_title"),
                            ("পা ফাঁক করে দাঁড়ায় না • বুকে হাত বাঁধে না\nরফউল ইয়াদাইন করে না • সূরা ফাতিহা পড়ে না\nজোরে আমিন বলে না • খুতবা লাঠি দিয়ে পড়ে না\n\nএরকম নানা অভিযোগ —\nযেন হানাফিরা নামাজই শেখেনি!", "body", "critique_item")],
                  "summary": "Laundry list of accusations — cinematic_body for variety among the bullet_lists, rapid slideUp matching the absurd accumulation."},
                 # Tabligh + Kawmi/Alia
                 {"sent": [86, 93], "layout": "bullet_list",
                  "texts": [("হানাফিদের ভিতরকার অবস্থা", "title", "list_title"),
                            ("তাবলিগ জামাত — সাদ বনাম জোবায়ের\nরক্তাক্ত মারামারি", "body", "critique_item"),
                            ("আলিয়া ও কওমি — দুই জগত\nকওমিতে পাঁচ-ছয়টা বোর্ড!", "body", "critique_item"),
                            ("সবাই নিজেকে সঠিক বলে\nঅন্যদের অস্বীকার করে", "body", "critique_item")],
                  "stagger": 45, "stagger_per_item": 20,
                  "summary": "Internal Hanafi fractures — Tabligh bloodshed, institutional division. Shattered glass backdrop."},
             ]},
            {"image_id": 6, "image": "storm_clouds", "sentence_range": [94, 111],
             "overlays": [
                 # Hizbut + Qadiyani
                 {"sent": [94, 98], "layout": "bullet_list",
                  "texts": [("আরও বিভ্রান্তির জগত", "title", "list_title"),
                            ("হিজবুত তাওহীদ — মিলিটারির মতো\nলেফট-রাইট করে নামাজ, ইমামকে বলে 'এমাম'!", "body", "critique_item"),
                            ("কাদিয়ানি — স্পষ্ট কুফরি বিভ্রান্তি", "body", "critique_item")],
                  "stagger": 45, "stagger_per_item": 20,
                  "summary": "Hizbut Tawhid bizarre practices plus Qadiyani — storm clouds gather."},
                 # Pirs and tariqas
                 {"sent": [99, 106], "layout": "bullet_list",
                  "texts": [("পীর, তরিকা ও ভণ্ডামির বাজার", "title", "list_title"),
                            ("১২৬ রকমের তরিকা — চিশতিয়া,\nমুজাদ্দেদিয়া, নকশবন্দিয়া...", "body", "critique_item"),
                            ("বাংলাদেশে ষাট-সত্তর হাজার পীর!\nহাক্কানি-ভণ্ড — সবাই এক", "body", "critique_item")],
                  "stagger": 45, "stagger_per_item": 20,
                  "summary": "The sprawling world of pirs and tariqas — 60k+ frauds exposed. Storm clouds intensifying."},
                 # Final cry + transition
                 {"sent": [107, 111], "layout": "cinematic_body",
                  "texts": [("\u201cআমরাই হক! আমরাই সঠিক!\nবাকি সবাই গোমরাহ!\u201d", "title", "critique_item"),
                            ("অথচ আল্লাহ বারবার ধমক দিয়েছেন —\nবিভক্ত হয়ো না", "body", "warning_header")],
                  "summary": "The universal cry of every sect — the crescendo before Allah's words descend."},
             ]},

            # BRANCH F: Quran's Warning (342-415s)
            {"image_id": 7, "image": "divine_light", "sentence_range": [112, 133],
             "overlays": [
                 {"sent": [112, 112], "layout": "centered_title",
                  "texts": [("কুরআনের কঠোর সতর্কবাণী", "title", "warning_header")],
                  "summary": "Dramatic scale-in header — golden light piercing storm clouds, divine authority."},

                 # 3:105
                 {"sent": [113, 115], "layout": "verse_card",
                  "texts": [("وَلَا تَكُونُوا كَالَّذِينَ تَفَرَّقُوا وَاخْتَلَفُوا مِنْ بَعْدِ مَا جَاءَهُمُ الْبَيِّنَاتُ", "arabic", "sacred_arabic"),
                            ("তোমরা তাদের মতো হয়ো না, যারা স্পষ্ট প্রমাণ আসার পর\nবিভক্ত হয়ে গেছে ও মতভেদ করেছে।\n(সূরা আলে ইমরান, ৩:১০৫)", "translation", "sacred_translation")],
                  "summary": "3:105 — Don't divide after clear proofs have come."},

                 # 23:53
                 {"sent": [116, 117], "layout": "verse_card",
                  "texts": [("فَتَقَطَّعُوا أَمْرَهُمْ بَيْنَهُمْ زُبُرًا ۖ كُلُّ حِزْبٍ بِمَا لَدَيْهِمْ فَرِحُونَ", "arabic", "sacred_arabic"),
                            ("প্রত্যেক দল নিজেদের মত নিয়েই আনন্দিত।\n(সূরা আল-মুমিনূন, ২৩:৫৩)", "translation", "sacred_translation")],
                  "summary": "23:53 — Every group rejoices in what they have."},

                 # 30:31-32
                 {"sent": [118, 119], "layout": "verse_card",
                  "texts": [("مِنَ الَّذِينَ فَرَّقُوا دِينَهُمْ وَكَانُوا شِيَعًا ۖ كُلُّ حِزْبٍ بِمَا لَدَيْهِمْ فَرِحُونَ", "arabic", "sacred_arabic"),
                            ("তারা নিজেদের দ্বীনকে বিভক্ত করেছে\nএবং দলে দলে বিভক্ত হয়েছে।\n(সূরা আর-রূম, ৩০:৩১-৩২)", "translation", "sacred_translation")],
                  "summary": "30:31-32 — They divided their religion into factions."},

                 # 6:159
                 {"sent": [120, 122], "layout": "verse_card",
                  "texts": [("إِنَّ الَّذِينَ فَرَّقُوا دِينَهُمْ وَكَانُوا شِيَعًا لَسْتَ مِنْهُمْ فِي شَيْءٍ", "arabic", "sacred_arabic"),
                            ("যারা দ্বীনকে খণ্ড-বিখণ্ড করেছে ও বিভিন্ন দলে\nবিভক্ত হয়েছে — তাদের সাথে তোমার\nকোনো সম্পর্ক নেই।\n(সূরা আল-আনআম, ৬:১৫৯)", "translation", "sacred_translation")],
                  "summary": "6:159 — You have nothing to do with those who split their religion."},

                 # 21:92-93
                 {"sent": [123, 125], "layout": "verse_card",
                  "texts": [("إِنَّ هَٰذِهِ أُمَّتُكُمْ أُمَّةً وَاحِدَةً وَأَنَا رَبُّكُمْ فَاعْبُدُونِ", "arabic", "sacred_arabic"),
                            ("তোমাদের উম্মাহ এক উম্মাহ;\nকিন্তু মানুষ নিজেদের মধ্যে বিভক্ত হয়ে গেছে।\n(সূরা আল-আম্বিয়া, ২১:৯২-৯৩)", "translation", "sacred_translation")],
                  "summary": "21:92-93 — Your Ummah is one, but they divided."},

                 # 42:13
                 {"sent": [126, 127], "layout": "verse_card",
                  "texts": [("أَنْ أَقِيمُوا الدِّينَ وَلَا تَتَفَرَّقُوا فِيهِ", "arabic", "sacred_arabic"),
                            ("দ্বীনকে প্রতিষ্ঠিত করো\nএবং এতে বিভক্ত হয়ো না।\n(সূরা আশ-শূরা, ৪২:১৩)", "translation", "sacred_translation")],
                  "summary": "42:13 — Establish the religion and do not divide in it."},

                 # 57:16
                 {"sent": [128, 130], "layout": "verse_card",
                  "texts": [("أَلَمْ يَأْنِ لِلَّذِينَ آمَنُوا أَنْ تَخْشَعَ قُلُوبُهُمْ لِذِكْرِ اللَّهِ", "arabic", "sacred_arabic"),
                            ("মুমিনদের জন্য কি সময় আসেনি\nযে তাদের অন্তর আল্লাহর স্মরণে নম্র হবে?\n(সূরা আল-হাদীদ, ৫৭:১৬)", "translation", "sacred_translation")],
                  "summary": "57:16 — Has the time not come for believers' hearts to humble at Allah's remembrance?"},

                 # Summary
                 {"sent": [131, 131], "layout": "cinematic_body",
                  "texts": [("সব জায়গায় দলাদলিকে\nআল্লাহ তীব্রভাবে নিন্দা করেছেন", "title", "warning_header")],
                  "summary": "Summary — Allah has severely condemned division everywhere."},
             ]},

            # BRANCH G: Call to Action + Hope (415-462s)
            {"image_id": 8, "image": "desert_campfire", "sentence_range": [134, 145],
             "overlays": [
                 # Practical steps — part 1
                 {"sent": [134, 137], "layout": "bullet_list",
                  "texts": [("একজন সাধারণ মানুষের করণীয়", "title", "list_title"),
                            ("শুধু এক আল্লাহর ইবাদত করো", "bullet", "list_item"),
                            ("রাসূল (সা.)-এর সুন্নাহ আঁকড়ে ধরো", "bullet", "list_item"),
                            ("কুরআন ও সহীহ হাদিস ছাড়া অন্ধ আনুগত্য নয়", "bullet", "list_item")],
                  "stagger": 45, "stagger_per_item": 25,
                  "summary": "First set of practical guidance — warm amber on the desert campfire beacon."},
                 # Practical steps — part 2
                 {"sent": [138, 141], "layout": "bullet_list",
                  "texts": [("একজন সাধারণ মানুষের করণীয়", "title", "list_title"),
                            ("দলীয় অহংকার, বিদ্বেষ ও ঘৃণা পুরোপুরি ত্যাগ", "bullet", "list_item"),
                            ("নিজের আমল ও চরিত্র ঠিক করা", "bullet", "list_item")],
                  "stagger": 30, "stagger_per_item": 25,
                  "summary": "Second set — broken from the long block to maintain viewer engagement."},
                 {"sent": [142, 145], "layout": "cinematic_body",
                  "texts": [("শুধু দলীয় পরিচয়\nকাউকে জান্নাতে নেবে না", "title", "warning_header"),
                            ("আল্লাহ কিয়ামতে প্রথমে দেখবেন:", "body", "body_fade"),
                            ("ঈমান • নিয়ত • ইবাদত\nন্যায়নীতি • আমল", "body", "body_fade")],
                  "summary": "Sobering final reality check — warm typography delivering the ultimate truth."},
             ]},

            # BRANCH H: Dua (462-466.5s)
            {"image_id": 9, "image": "radiant_sunrise", "sentence_range": [146, 147],
             "overlays": [
                 {"sent": [146, 147], "layout": "minimal_body",
                  "texts": [("হে আল্লাহ,\nআমাদেরকে সরল সঠিক পথে\nপরিচালিত করুন।", "title", "dua_body"),
                            ("আমিন", "title", "dua_body")],
                  "summary": "Pure transcendent — warm golden typography against radiant sunrise, closing the entire journey in humble prayer beyond all divisions."},
             ]},
        ]
    }

    director_note = (
        "Tree-based narrative structure: Foundation→Kalimas→Iman→Ibadat→Division→Quranic Warnings→Solution→Dua. "
        "Visuals begin warm and reverent (masjid, marble, gold) then fracture into cold harsh imagery "
        "(fractured stone, shattered glass, storm clouds) as the script critiques sectarianism. "
        "Sacred texts (kalimas, hadith, Quranic verses) receive prominent verse_card treatment with scale-in animations. "
        "Critique sections use fast slideUp with sharp from_y values. Section headers use bold scaleIn. "
        "The resolution returns to warmth — a desert campfire of hope → radiant sunrise for the final dua. "
        "10 images aligned to narrative branch boundaries, not timers. "
        "All Quranic Arabic from api.alquran.cloud. "
        "Overlay timings derived from sentence_map for frame-perfect sync."
    )

    plan = build_plan(project, tree, IMAGES, director_note)

    # Sync and save
    plan = sync_overlay_timings(plan, sm)
    plan = normalise_paths(plan)

    out = proj / "production_plan.json"
    out.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Tree-based plan: {len(plan['image_layers'])} images, {len(plan['overlay_blocks'])} overlays → {out}")
    for ov in plan["overlay_blocks"]:
        print(f"  [{ov['id']:2d}] {ov['layout']:20s} sents {ov['sentence_start_idx']:3d}-{ov['sentence_end_idx']:3d} | {ov['start_sec']:.1f}s-{ov['end_sec']:.1f}s | {ov['style_summary'][:60]}")
