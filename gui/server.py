#!/usr/bin/env python3
"""gui/server.py — HTTP server for islamiq Audio Fixer."""

import json, os, re, subprocess, sys, webbrowser
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).parent.parent
GUI_DIR = Path(__file__).parent

sys.path.insert(0, str(ROOT))
from core import config, audio_fix


def find_projects():
    pp = config.load()["projects_path"]
    proj_dir = (ROOT / pp).resolve()
    return sorted(
        p.name for p in proj_dir.iterdir()
        if p.is_dir() and (p / "_tts_chunks").exists()
    )


def build_sentence_data(project):
    """Build sentence data with word timings and version info per sentence."""
    proj_path = config.project_dir(project)
    chunk_dir = proj_path / "_tts_chunks"
    chunk_files = sorted(chunk_dir.glob("chunk_*.json"))

    sentences = []
    for cf in chunk_files:
        chunk_num = int(re.search(r"chunk_(\d+)", cf.stem).group(1))
        alignment = json.loads(cf.read_text(encoding="utf-8"))
        chunk_sentences = audio_fix.alignment_to_sentences(alignment)
        words = audio_fix.characters_to_words(alignment)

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
                        "start_sec": round(overlap_start, 3),
                        "end_sec": round(overlap_end, 3),
                    })

            versions = audio_fix.list_versions(project, chunk_num, local_idx)

            sentences.append({
                "index": len(sentences),
                "text": s["text"],
                "words": sent_words,
                "start_sec": round(s["start_sec"], 3),
                "end_sec": round(s["end_sec"], 3),
                "chunk": chunk_num,
                "local_index": local_idx,
                "versions": versions.get("versions", []),
                "active_version": versions.get("active"),
                "applied_version": versions.get("applied"),
                "version_durations": audio_fix.version_durations(project, chunk_num, local_idx),
                "version_words": audio_fix.version_words(project, chunk_num, local_idx),
            })

    offsets = audio_fix._chunk_global_offsets(project)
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
                return self._json({"sentences": build_sentence_data(m.group(1))})
            m = re.match(r"/api/project/([^/]+)/audio", self.path)
            if m:
                return self._serve_audio(m.group(1))
            m = re.match(r"/api/project/([^/]+)/version-audio/(\d+)/(\d+)/(v\d+)", self.path)
            if m:
                return self._serve_version_audio(m.group(1), int(m.group(2)), int(m.group(3)), m.group(4))
            m = re.match(r"/api/project/([^/]+)/preview-audio", self.path)
            if m:
                return self._serve_preview_audio(m.group(1))
            if self.path.startswith("/api/"):
                return self._json({"error": "not found"}, 404)
            if self.path == "/" or self.path == "":
                self.send_response(302)
                self.send_header("Location", "/tools/audio-fixer/")
                self.end_headers()
                return
            return super().do_GET()
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}

            m = re.match(r"/api/project/([^/]+)/fix", self.path)
            if m:
                return self._handle_fix(m.group(1), body)
            m = re.match(r"/api/project/([^/]+)/select-version", self.path)
            if m:
                return self._handle_select_version(m.group(1), body)
            m = re.match(r"/api/project/([^/]+)/apply-version", self.path)
            if m:
                return self._handle_apply_version(m.group(1), body)
            m = re.match(r"/api/project/([^/]+)/apply", self.path)
            if m:
                return self._handle_apply(m.group(1), body)
            m = re.match(r"/api/project/([^/]+)/rejoin", self.path)
            if m:
                return self._do_rejoin(m.group(1))
            m = re.match(r"/api/project/([^/]+)/preview", self.path)
            if m:
                return self._handle_preview(m.group(1))
            m = re.match(r"/api/project/([^/]+)/remap", self.path)
            if m:
                return self._do_remap(m.group(1))

            return self._json({"error": "not found"}, 404)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _serve_file_range(self, path, content_type="audio/mpeg"):
        if not path.exists():
            self.send_error(404)
            return

        file_size = path.stat().st_size
        range_header = self.headers.get("Range")

        if range_header:
            m = re.match(r"bytes=(\d*)-(\d*)", range_header)
            if m:
                start_str = m.group(1)
                end_str = m.group(2)

                if start_str and end_str:
                    start = int(start_str)
                    end = int(end_str)
                elif start_str:
                    start = int(start_str)
                    end = file_size - 1
                elif end_str:
                    end = file_size - 1
                    start = max(0, file_size - int(end_str))
                else:
                    start = 0
                    end = file_size - 1

                if start > end or start >= file_size:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.end_headers()
                    return

                end = min(end, file_size - 1)
                length = end - start + 1

                self.send_response(206)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Content-Length", str(length))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                with open(path, "rb") as f:
                    f.seek(start)
                    self.wfile.write(f.read(length))
                return

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(file_size))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        with open(path, "rb") as f:
            self.wfile.write(f.read())

    def _serve_audio(self, project):
        proj_path = config.project_dir(project)
        self._serve_file_range(proj_path / "audio.mp3")

    def _serve_version_audio(self, project, chunk, sent, version):
        proj_path = config.project_dir(project)
        vpath = proj_path / "_tts_chunks" / "_versions" / f"chunk_{chunk:03d}" / f"sent_{sent:03d}" / f"{version}.mp3"
        self._serve_file_range(vpath)

    def _handle_fix(self, project, body):
        try:
            result = audio_fix.save_fix(project, body["chunk"], body["sentence"], body.get("new_text"))
            versions = audio_fix.list_versions(project, body["chunk"], body["sentence"])
            result["versions"] = versions.get("versions", [])
            result["active_version"] = versions.get("active")
            return self._json(result)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _handle_select_version(self, project, body):
        try:
            result = audio_fix.select_version(project, body["chunk"], body["sentence"], body["version"])
            return self._json(result)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _handle_apply_version(self, project, body):
        try:
            result = audio_fix.apply_version(project, body["chunk"], body["sentence"], body["version"])
            return self._json(result)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _handle_apply(self, project, body):
        try:
            chunk = body["chunk"]
            result = audio_fix.apply_all_pending(project, chunk)
            return self._json(result)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _do_rejoin(self, project):
        try:
            from pipeline import tts
            tts.rejoin(project)
            return self._json({"status": "ok"})
        except Exception as e:
            return self._json({"status": "error", "message": str(e)}, 500)

    def _handle_preview(self, project):
        try:
            result = audio_fix.build_preview(project)
            if result.get("preview"):
                result["url"] = f"/api/project/{project}/preview-audio"
            return self._json(result)
        except Exception as e:
            return self._json({"error": str(e)}, 500)

    def _serve_preview_audio(self, project):
        proj_path = config.project_dir(project)
        self._serve_file_range(proj_path / "preview_audio.mp3")

    def _do_remap(self, project):
        try:
            from core import sentence_map
            proj = config.project_dir(project)
            sentence_map.build_and_save(proj / "script.srt", proj / "sentence_map.json")
            return self._json({"status": "ok"})
        except Exception as e:
            return self._json({"status": "error", "message": str(e)}, 500)

    def _json(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def end_headers(self):
        # Never let the browser cache static files (app.js etc.) — stale JS
        # has caused phantom "bug still persists" reports.
        if self.command == "GET" and not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store")
        super().end_headers()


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
