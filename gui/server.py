#!/usr/bin/env python3
"""gui/server.py — HTTP server for islamiq GUI tools."""

import json
import os
import re
import subprocess
import sys
import webbrowser
from datetime import datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).parent.parent
GUI_DIR = Path(__file__).parent
FIX_LOG = "_audio_fix_log.json"

sys.path.insert(0, str(ROOT))
from core import config, audio_fix, sentence_map
from pipeline import tts


def find_projects():
    pp = config.load()["projects_path"]
    proj_dir = (ROOT / pp).resolve()
    return sorted(
        p.name for p in proj_dir.iterdir()
        if p.is_dir()
        and (p / "_tts_chunks").exists()
        and (p / "audio.mp3").exists()
    )




def read_fix_log(project):
    proj_path = config.project_dir(project)
    log_path = proj_path / FIX_LOG
    if log_path.exists():
        return json.loads(log_path.read_text(encoding="utf-8"))
    return []


def write_fix_log(project, entries):
    proj_path = config.project_dir(project)
    log_path = proj_path / FIX_LOG
    log_path.write_text(
        json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def build_project_data(project):
    """Build sentence data from chunk alignment files directly.

    Each entry maps 1:1 to a fixable unit (chunk + local sentence).
    Word-level timestamps come from the chunk alignment character data.
    """
    proj_path = config.project_dir(project)
    chunk_dir = proj_path / "_tts_chunks"
    chunk_files = sorted(chunk_dir.glob("chunk_*.json"))

    sentences = []
    for cf in chunk_files:
        chunk_num = int(re.search(r"chunk_(\d+)", cf.stem).group(1))
        alignment = json.loads(cf.read_text(encoding="utf-8"))
        chunk_sentences = audio_fix.alignment_to_sentences(alignment)
        words = audio_fix.characters_to_words(alignment)

        # Build word-level data per sentence using character index ranges
        for local_idx, s in enumerate(chunk_sentences):
            sent_words = []
            for w in words:
                word_start = w["start"]
                word_end = w["end"]
                overlap_start = max(word_start, s["start_sec"])
                overlap_end = min(word_end, s["end_sec"])
                if overlap_end > overlap_start + 0.001:
                    sent_words.append({
                        "text": w["text"],
                        "start_sec": round(max(word_start, s["start_sec"]), 3),
                        "end_sec": round(min(word_end, s["end_sec"]), 3),
                    })

            sentences.append({
                "index": len(sentences),
                "text": s["text"],
                "words": sent_words,
                "start_sec": round(s["start_sec"], 3),
                "end_sec": round(s["end_sec"], 3),
                "chunk": chunk_num,
                "local_index": local_idx,
            })

    # Compute global timing offsets for chunks
    offsets = audio_fix._chunk_global_offsets(project)
    # Recompute global start/end using offsets
    for s in sentences:
        offset = offsets.get(s["chunk"], 0)
        s["start_sec"] = round(offset + s["start_sec"], 3)
        s["end_sec"] = round(offset + s["end_sec"], 3)
        for w in s["words"]:
            w["start_sec"] = round(offset + w["start_sec"], 3)
            w["end_sec"] = round(offset + w["end_sec"], 3)

    return sentences


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        try:
            if self.path == "/api/projects":
                return self._json(find_projects())
            m = re.match(r"/api/project/([^/]+)/data", self.path)
            if m:
                return self._serve_project_data(m.group(1))
            m = re.match(r"/api/project/([^/]+)/audio", self.path)
            if m:
                return self._serve_audio(m.group(1))
            m = re.match(r"/api/project/([^/]+)/fix-log$", self.path)
            if m:
                return self._json(read_fix_log(m.group(1)))
            if self.path == "/" or self.path == "":
                self.send_response(302)
                self.send_header("Location", "/launcher/")
                self.end_headers()
                return
            return super().do_GET()
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}

            m = re.match(r"/api/project/([^/]+)/find", self.path)
            if m:
                return self._json(
                    audio_fix.find(
                        m.group(1), body["word"], body.get("chunk"), body.get("time")
                    )
                )
            m = re.match(r"/api/project/([^/]+)/show", self.path)
            if m:
                return self._json(
                    audio_fix.show(m.group(1), body["chunk"], body["sentence"])
                )
            m = re.match(r"/api/project/([^/]+)/fix$", self.path)
            if m:
                return self._handle_fix(m.group(1), body)
            m = re.match(r"/api/project/([^/]+)/fix-words$", self.path)
            if m:
                return self._handle_fix_words(m.group(1), body)
            m = re.match(r"/api/project/([^/]+)/undo$", self.path)
            if m:
                return self._handle_undo(m.group(1), body)
            m = re.match(r"/api/project/([^/]+)/cleanup$", self.path)
            if m:
                return self._handle_cleanup(m.group(1))
            m = re.match(r"/api/project/([^/]+)/rejoin", self.path)
            if m:
                try:
                    tts.rejoin(m.group(1))
                    return self._json({"status": "ok"})
                except Exception as e:
                    return self._json({"status": "error", "message": str(e)}, 500)
            m = re.match(r"/api/project/([^/]+)/remap", self.path)
            if m:
                try:
                    proj = config.project_dir(m.group(1))
                    sentence_map.build_and_save(
                        proj / "script.srt", proj / "sentence_map.json"
                    )
                    return self._json({"status": "ok"})
                except Exception as e:
                    return self._json({"status": "error", "message": str(e)}, 500)

            self._json({"error": "not found"}, 404)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _serve_project_data(self, project):
        sentences = build_project_data(project)
        fix_log = read_fix_log(project)
        fix_lookup = {}
        for entry in fix_log:
            fix_lookup[f"{entry['chunk']}-{entry['sentence']}"] = entry

        self._json({
            "sentences": sentences,
            "fix_log": fix_log,
            "fix_lookup": fix_lookup,
        })

    def _serve_audio(self, project):
        proj_path = config.project_dir(project)
        audio_path = proj_path / "audio.mp3"
        if not audio_path.exists():
            self.send_error(404)
            return
        file_size = audio_path.stat().st_size
        range_header = self.headers.get("Range")
        if range_header:
            m = re.findall(r"(\d+)-(\d*)", range_header)
            if m:
                start = int(m[0][0])
                end = int(m[0][1]) if m[0][1] else file_size - 1
                length = end - start + 1
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Content-Length", str(length))
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                with open(audio_path, "rb") as f:
                    f.seek(start)
                    self.wfile.write(f.read(length))
                return
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(file_size))
        self.end_headers()
        with open(audio_path, "rb") as f:
            self.wfile.write(f.read())

    def _handle_fix(self, project, body):
        try:
            result = audio_fix.fix(
                project, body["chunk"], body["sentence"], body.get("new_text")
            )
            log = read_fix_log(project)
            log_entry = {
                "chunk": body["chunk"],
                "sentence": body["sentence"],
                "text": body.get("text", ""),
                "new_text": body.get("new_text", ""),
                "delta": result["delta"],
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            log.append(log_entry)
            write_fix_log(project, log)
            result["text"] = body.get("text", "")
            return self._json(result)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _handle_fix_words(self, project, body):
        try:
            result = audio_fix.fix_words(
                project,
                body["chunk"],
                body["sentence"],
                body["first_word"],
                body["last_word"],
                body.get("new_text"),
            )
            log = read_fix_log(project)
            log_entry = {
                "chunk": body["chunk"],
                "sentence": body["sentence"],
                "first_word": body["first_word"],
                "last_word": body["last_word"],
                "text": body.get("text", ""),
                "new_text": body.get("new_text", ""),
                "delta": result["delta"],
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            log.append(log_entry)
            write_fix_log(project, log)
            result["text"] = body.get("text", "")
            return self._json(result)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _handle_undo(self, project, body):
        try:
            chunk = body["chunk"]
            audio_fix._restore_chunk(project, chunk)
            log = read_fix_log(project)
            log = [e for e in log if not (e["chunk"] == chunk and e["sentence"] == body.get("sentence", -1))]
            write_fix_log(project, log)
            return self._json({"status": "ok", "chunk": chunk})
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _handle_cleanup(self, project):
        try:
            audio_fix._cleanup_backups(project)
            return self._json({"status": "ok"})
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    port = 8765
    open_browser = "--no-browser" not in sys.argv
    os.chdir(str(GUI_DIR))
    server = HTTPServer(("0.0.0.0", port), Handler)
    print(f"  islamiq GUI server starting on http://localhost:{port}")
    if open_browser:
        webbrowser.open(f"http://localhost:{port}")
    print(f"  Ready. Close this window (Ctrl+C) to stop the server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  Server stopped.")
