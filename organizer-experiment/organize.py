#!/usr/bin/env python3
"""organize.py \u2013 Tidies a messy folder using a local Ollama AI model.

Usage:
    uv run organize.py <folder>           # dry-run (default)
    uv run organize.py <folder> --apply   # move files
    uv run organize.py <folder> --undo    # restore from undo log

Dependencies (auto-installed by `uv run` via pyproject.toml):
    pypdf>=4.0  python-docx>=1.1
"""

import sys, os, json, time, shutil, argparse, re
from datetime import datetime
from zipfile import ZipFile
import urllib.request, urllib.error

# Ensure unbuffered output so we see progress as it runs
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass


# ── Configuration ─────────────────────────────────────────────────────────

OLLAMA_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")
MODEL      = os.environ.get("OLLAMA_MODEL",    "qwen3.6:35b")

FIXED_FOLDERS = [
    "Documents/Bills & Receipts",
    "Documents/Work",
    "Documents/Personal",
    "Images/Screenshots",
    "Images/Photos",
    "Installers",
    "Archives",
    "Code",
    "Media",
    "Other",
]

INSTANT_MAP = {}
for e in [".dmg", ".pkg", ".deb", ".exe", ".msi", ".rpm"]:
    INSTANT_MAP[e] = "Installers"
for e in [".zip", ".tar", ".gz", ".7z", ".rar", ".bz2", ".xz"]:
    INSTANT_MAP[e] = "Archives"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".heic", ".webp"}


# ── Ollama helpers ────────────────────────────────────────────────────────

def ollama_chat(messages, timeout=120):
    payload = {"model": MODEL, "messages": messages, "stream": False}
    data    = json.dumps(payload).encode()
    req     = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat", data=data,
        headers={"Content-Type": "application/json"},
    )
    try:
        resp  = urllib.request.urlopen(req, timeout=timeout)
        return json.loads(resp.read()).get("message", {}).get("content", "")
    except (urllib.error.URLError, OSError, ConnectionRefusedError) as e:
        msg_text = (
            f"\n  \u26a0\ufe0f  Ollama is not running at {OLLAMA_URL} "
            f"(error: {e})."
            f"\n     Start it with `ollama serve` and try again.\n"
        )
        print(msg_text)
        sys.exit(1)


def classify_with_model(file_path, name, ext, size, mod_date,
                        text_clues="", image_b64=None):
    """Ask the model for folder + new filename.  Returns dict or fallback."""

    prompt = f"You are a helpful file organizer.\n\n"
    prompt += f"**File:** `{name}`\n"
    prompt += f"**Extension:** {ext or '(none)'}  "
    if mod_date:
        prompt += f"**Size:** {size:,} bytes  (modified {mod_date.strftime('%Y-%m-%d')})\n\n"
    else:
        prompt += f"**Size:** {size:,} bytes\n\n"

    hint = INSTANT_MAP.get(ext)
    if hint:
        prompt += f"Note: {ext} files are typically {hint.lower()}.\n\n"

    if text_clues:
        prompt += f"**Content sample:**\n```\n{text_clues[:5000]}\n```\n\n"

    options = json.dumps(FIXED_FOLDERS, indent=2)
    prompt += (
        f"Choose **ONE** folder from this list:\n{options}\n\n"
        f"Also create a clean new filename: `YYYY-MM short-description.ext`\n"
        f"- YYYY-MM from the file's modified date.\n"
        f"- Description in English (even for Hebrew content).\n"
        f"- Lowercase with hyphens. Keep original extension.\n\n"
        "**Return ONLY valid JSON \u2014 no markdown, no explanation:**\n"
        '{{"folder": "<chosen folder>", '
        '"short_title": "clean-title-no-date-prefix", '
        '"reason": "brief reason"}}\n'
    )

    msg = {"role": "user", "content": prompt}
    if image_b64:
        msg["images"] = [image_b64]

    raw = ollama_chat([msg], timeout=300)
    answer = _parse_json(raw)

    if not answer:
        return {
            "folder": "Other", "new_name": name,
            "reason": "Model output could not be parsed",
        }

    if answer.get("folder") not in FIXED_FOLDERS:
        answer["folder"] = "Other"
        answer["reason"] = (f'Unrecognized folder `{answer.get("folder")}` '
                            '\u2192 defaulted to Other')

    return answer


def _parse_json(text):
    """Extract a valid JSON object from model response text."""
    for candidate in [text]:
        try:
            p = json.loads(candidate)
            if isinstance(p, dict) and "folder" in p:
                return p
        except (json.JSONDecodeError, ValueError):
            pass

    # Try fenced code blocks
    for m in re.findall(r"```\w*\s*\n(.*?)\n```", text, re.DOTALL):
        try:
            p = json.loads(m)
            if isinstance(p, dict) and "folder" in p:
                return p
        except (json.JSONDecodeError, ValueError):
            continue

    # Try brace-enclosed substring
    b_start = text.find("{")
    b_end   = text.rfind("}") + 1
    if b_start >= 0 and b_end > b_start:
        try:
            p = json.loads(text[b_start:b_end])
            if isinstance(p, dict) and "folder" in p:
                return p
        except (json.JSONDecodeError, ValueError):
            pass

    return None


# ── File scanning & content extraction ────────────────────────────────────

def enumerate_files(folder):
    """List non-hidden regular files directly inside *folder* (no recurse)."""
    result = []
    try:
        for entry in sorted(os.listdir(folder)):
            full = os.path.join(folder, entry)
            if os.path.isfile(full) and not entry.startswith("."):
                result.append(entry)
    except OSError as e:
        print(f"Error reading folder: {e}")
    return result


def get_ext(name):
    _, ext = os.path.splitext(name)
    return ext.lower() if ext else ""


def read_text_file(path, limit=2000):
    for enc in ("utf-8", "latin-1"):
        try:
            with open(path, "r", encoding=enc, errors="replace") as f:
                return f.read(limit)
        except Exception:
            continue
    return "(could not read file)"


def read_pdf_text(path, pages=2):
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(path)
        parts = []
        for i in range(min(pages, len(reader.pages))):
            t = reader.pages[i].extract_text() or ""
            parts.append(t[:2000])
        return "\n\n--- PAGE BREAK ---\n\n".join(parts).strip()
    except Exception:
        return "(PDF text extraction failed)"


def read_docx_text(path, limit=2000):
    try:
        import docx  # type: ignore
        doc = docx.Document(path)
        full = "\n".join(p.text for p in doc.paragraphs if p.text)
        return full[:limit]
    except Exception:
        pass
    try:
        with ZipFile(path) as zf:
            if "word/document.xml" in zf.namelist():
                xml_data = zf.read("word/document.xml")
                txt = re.sub(r"<[^>]+>", " ", xml_data.decode(
                    "utf-8", errors="replace"))
                return " ".join(txt.split())[:limit]
    except Exception:
        pass
    return "(docx text extraction failed)"


def image_to_base64(path):
    try:
        with open(path, "rb") as f:
            import base64
            return base64.b64encode(f.read()).decode("utf-8")
    except Exception:
        return None


def collect_clues(folder_path, filename):
    """Gather every available clue about a single file."""
    full   = os.path.join(folder_path, filename)
    ext    = get_ext(filename)
    size   = os.path.getsize(full)
    mod_dt = datetime.fromtimestamp(os.stat(full).st_mtime)

    text_clues = ""
    image_b64  = None

    if ext == ".pdf":
        text_clues = read_pdf_text(full)
    elif ext in (".txt", ".md"):
        text_clues = read_text_file(full, 2000)
    elif ext == ".csv":
        text_clues = read_text_file(full, 2000)
    elif ext == ".docx":
        text_clues = read_docx_text(full, 2000)
    elif ext in IMAGE_EXTS:
        image_b64 = image_to_base64(full)

    return dict(filename=filename, ext=ext, size=size, mod_date=mod_dt,
                text_clues=text_clues[:5000] or "", image_b64=image_b64)


# ── Filename helpers ──────────────────────────────────────────────────────

def slugify(text, max_len=64, ext=""):
    """Create a safe hyphen-separated slug from arbitrary text.

    Truncates at word boundaries so words are never cut in the middle.
    Strips trailing file-type keywords that match the extension.
    Strips any YYYY-MM / YYYY-MM-DD date tokens to avoid duplication.
    """
    # Remove all YYYY-MM and YYYY-MM-DD date tokens from the text
    # so no date patterns survive into the slug (avoids double-dating).
    text = re.sub(r"\b\d{4}-\d{2}(?:-\d{2})?\b", "", text)

    text = re.sub(r"[^\w\s\-]", " ", text)
    words = [w.strip("-").strip() for w in text.split() if w.strip()]
    if not words:
        return ""
    cleaned = [re.sub(r"[\s_]+", "-", w.lower()) for w in words]
    result = "-".join(cleaned)

    # Truncate at word boundary (last hyphen before max_len, or last char)
    if len(result) > max_len:
        cut = result.rfind("-", 0, max_len)
        if cut < 0:
            cut = result.rfind(" ", 0, max_len)
        if cut < 0:
            cut = max_len
        else:
            result = result[:cut]
        result = result.rstrip("-")

    # Strip trailing file-type keywords that match the extension.
    # e.g. "ollama-installer-dmg" + ext ".dmg" → "ollama-installer"
    if ext:
        ext_clean = ext.lstrip(".").lower()
        parts = result.rsplit("-", 1)
        if len(parts) == 2 and parts[1] == ext_clean:
            return parts[0].rstrip("-")

    return result or text[:max_len]  # fallback to a slice of original text


def make_new_name(mod_date, description, ext=""):
    date_str = mod_date.strftime("%Y-%m") if mod_date else "2025-01"
    slug = slugify(description, ext=ext)
    return f"{date_str}-{slug}" if slug else date_str


def unique_filename(base, target_dir):
    ext  = os.path.splitext(base)[1]
    stem = os.path.splitext(base)[0]
    cand = base
    n    = 2
    while os.path.exists(os.path.join(target_dir, cand)):
        cand = f"{stem}-{n}{ext}"
        n   += 1
    return cand


# ── Main processing loop ──────────────────────────────────────────────────

def process_files(folder_path, apply=False):
    """Scan files -> ask AI -> print plan (dry-run) or move (--apply)."""
    folder_path = os.path.abspath(folder_path)
    plan_json   = os.path.join(folder_path, "plan.json")

    if apply:
        # Read plan from file — no Ollama calls at all.
        if not os.path.exists(plan_json):
            print(f"Plan file not found: `{plan_json}`")
            print("  Run a dry-run first to generate plan.json, then --apply.")
            sys.exit(0)

        with open(plan_json, "r", encoding="utf-8") as f:
            plan_data = json.load(f)

        sep_char = "=" * 120
        print()
        print(f"Loaded {len(plan_data)} file(s) from `{plan_json}`")
        print(f"Folder:  {folder_path}")
        print(sep_char)

        undo_log = os.path.join(folder_path, ".organize_undo.log")
        _apply_plan(folder_path, plan_data, undo_log)
    else:
        files = enumerate_files(folder_path)
        total = len(files)
        if not files:
            print(f"No non-hidden files found in `{folder_path}`.")
            sys.exit(0)

        plan_data  = []
        results    = []

        print()
        print(f"{'\U0001F4C1'} {total} file(s) in `{folder_path}`")
        print(f"   AI model: {MODEL} at {OLLAMA_URL}")
        print(sep_char)
        sys.stdout.flush()
        time.sleep(0.3)

        for i, fname in enumerate(files, 1):
            clues = collect_clues(folder_path, fname)
            mb = clues["size"] / (1024 * 1024)

            print(f"  [{i}/{total}] {fname} ({mb:.1f} MB)", flush=True)

            try:
                answer = classify_with_model(
                    os.path.join(folder_path, fname),
                    fname, clues["ext"], clues["size"], clues["mod_date"],
                    text_clues=clues["text_clues"], image_b64=clues["image_b64"],
                )
            except SystemExit:
                answer = None

            if not answer:
                answer = {
                    "folder": "Other", "new_name": fname,
                    "reason": "Ollama unavailable or error",
                }

            # Use short_title for filename, reason only for display column
            title = answer.get("short_title", "").strip() or answer.get(
                "reason", "").strip()
            # Strip any leading YYYY-MM- patterns the model may have added.
            while re.match(r"^\d{4}-\d{2}-", title):
                title = re.sub(r"^\d{4}-\d{2}-", "", title)
            base_new = make_new_name(clues["mod_date"], title,
                                     ext=clues["ext"])
            orig_ext = os.path.splitext(fname)[1]
            full_new = (f"{base_new}{orig_ext}" if base_new and orig_ext
                        else base_new or fname)

            results.append(dict(
                original_name=fname, folder=answer["folder"],
                new_name=full_new, reason=answer.get("reason", ""),
                mod_date=clues["mod_date"].strftime("%Y-%m-%d"),
                size=clues["size"]))

            rsn = (answer.get("reason", "")[:40] + "..."
                   if len(answer.get("reason","")) > 42
                   else answer.get("reason", ""))
            print(f"       {'\U0001F835'} {answer['folder']:<25s} "
                  f"{full_new[:35]:<35s} ({rsn})", flush=True)

        # Resolve collisions within each target folder
        by_folder = {}
        for r in results:
            by_folder.setdefault(r["folder"], []).append(r)

        collision_count = 0
        for fld, items in by_folder.items():
            stems = {}
            for r in items:
                stem = os.path.splitext(r["new_name"])[0]
                ext  = os.path.splitext(r["new_name"])[1]
                if stem in stems:
                    stems[stem] += 1
                    r["new_name"] = f"{stem}-{stems[stem]}{ext}"
                    collision_count += 1
                else:
                    stems[stem] = 0

        if collision_count:
            print(f"\n   Resolved {collision_count} name collision(s).")
            sys.stdout.flush()

        # Build plan with full paths for --apply
        for r in results:
            dest_dir = os.path.join(folder_path, r["folder"])
            plan_data.append(dict(
                original_path=os.path.join(folder_path, r["original_name"]),
                original_name=r["original_name"],
                destination_dir=dest_dir,
                new_name=r["new_name"],
                destination_path=os.path.join(dest_dir, r["new_name"]),
                folder=r["folder"], reason=r["reason"]))

        # Write plan.json
        with open(plan_json, "w", encoding="utf-8") as f:
            json.dump(plan_data, f, indent=2, ensure_ascii=False)
        print(f"\nPlan saved to `{plan_json}`")
        sys.stdout.flush()

        # Print summary table
        _print_table(plan_data)

        print("\n  DRY RUN \u2014 no files were moved.")
        print("  Run again with `--apply` to actually move the files.")
        sys.stdout.flush()


def _print_table(plan_data):
    if not plan_data:
        return

    w_orig = min(max((len(d["original_name"]) for d in plan_data), default=0), 45)
    w_dest = 32
    w_reason = 55

    print()
    hdr = f"{'Original name':<{w_orig}}  Destination         Reason"
    print(hdr)
    print("-" * len(hdr))

    for d in plan_data:
        dest = f"{d.get('folder','Other')}/{d['new_name']}"[:w_dest]
        rsn  = (d.get("reason","") + "...") if len(d.get("reason","")) > w_reason \
               else d.get("reason", "")
        print(f"{'':<{w_orig - 3}}{d['original_name']:<{w_orig}} "
              f"{dest} ({rsn})")

    print("-" * len(hdr))


def _apply_plan(folder_path, plan_data, undo_log):
    """Move files according to plan and write the undo log."""
    print(f"\nMoving {len(plan_data)} file(s)...", flush=True)
    sys.stdout.flush()

    undo_entries = []
    moved = 0

    for item in plan_data:
        src   = item["original_path"]
        dest  = item["destination_path"]
        orig  = item["original_name"]
        fld   = item.get("folder", "Other")

        os.makedirs(os.path.join(folder_path, fld), exist_ok=True)

        try:
            undo_entries.append(dict(source=dest, restore_to=os.path.join(
                folder_path, orig)))
            shutil.move(src, dest)
            print(f"   OK  {orig[:45]:<45s} -> {fld}/{item['new_name']}",
                  flush=True)
            moved += 1
        except Exception as e:
            print(f"   FAIL  `{orig}`: {e}", flush=True)

    with open(undo_log, "w", encoding="utf-8") as f:
        json.dump(undo_entries, f, indent=2, ensure_ascii=False)

    print(f"\nOK  {moved}/{len(undo_entries)} file(s) moved.", flush=True)
    print(f"   Undo log -> `{undo_log}`")
    print("   Run with `--undo` to restore everything.")
    sys.stdout.flush()


def _undo_plan(folder_path, undo_log):
    """Restore every file listed in the undo log."""
    if not os.path.exists(undo_log):
        print(f"Undo log not found: `{undo_log}`")
        print("  Run --apply first before --undo.")
        sys.exit(0)

    with open(undo_log, "r", encoding="utf-8") as f:
        entries = json.load(f)

    if not entries:
        print("Undo log is empty \u2014 nothing to restore.")
        sys.exit(0)

    print(f"\nRestoring {len(entries)} file(s)...", flush=True)
    sys.stdout.flush()

    restored = 0
    for e in entries:
        src    = e["source"]
        target = e["restore_to"]
        parent = os.path.dirname(target)
        try:
            os.makedirs(parent, exist_ok=True)
            shutil.move(src, target)
            print(f"   OK  {os.path.basename(src)[:45]:<45s} "
                  f"-> back to `{os.path.basename(target)}`", flush=True)
            restored += 1
        except Exception as ex:
            print(f"   FAIL  `{os.path.basename(src)}`: {ex}", flush=True)

    try:
        os.remove(undo_log)
        print("\nUndo log removed.")
    except OSError:
        pass

    print(f"\nRestored {restored}/{len(entries)} file(s).")
    sys.stdout.flush()


# ── CLI entry point ───────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Organize a folder using local AI (Ollama).")
    parser.add_argument("folder", help="Path to the folder to organize")
    grp = parser.add_mutually_exclusive_group()
    grp.add_argument("--apply", action="store_true",
                     help="Actually move files according to plan.json")
    grp.add_argument("--undo",  action="store_true",
                     help="Restore files using .organize_undo.log")

    args = parser.parse_args()
    folder = os.path.abspath(args.folder)

    if not os.path.isdir(folder):
        print(f"Error: `{folder}` is not a valid directory.")
        sys.exit(1)

    if args.undo:
        _undo_plan(folder, os.path.join(folder, ".organize_undo.log"))
    else:
        process_files(folder, apply=args.apply)


if __name__ == "__main__":
    main()
