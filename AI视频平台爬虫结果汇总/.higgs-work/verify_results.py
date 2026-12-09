"""Read-only audit of completed Higgsfield downloads; writes only under qa/."""

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat
import imageio_ffmpeg


WORK = Path(__file__).resolve().parent
ROOT = WORK.parent
OUTPUT = ROOT / "higgs爬虫结果"
QA = WORK / "qa"


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def is_within(path, parent):
    return path.resolve().is_relative_to(parent.resolve())


def inspect_image(path):
    with Image.open(path) as image:
        result = {"format": image.format, "width": image.width,
                  "height": image.height, "mode": image.mode}
        image.verify()
    with Image.open(path) as image:
        image.load()
        if image.width < 1 or image.height < 1:
            raise ValueError("Image has invalid dimensions")
    return result


def ffmpeg_run(arguments, timeout):
    return subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner",
                           "-loglevel", "error", "-threads", "2", *arguments],
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def decode_video(path, timeout):
    run = ffmpeg_run(["-xerror", "-err_detect", "explode", "-i", str(path),
                      "-map", "0:v:0", "-map", "0:a?", "-progress", "pipe:1",
                      "-nostats", "-f", "null", "-"], timeout)
    progress = run.stdout.decode("utf-8", errors="replace")
    fields = dict(line.split("=", 1) for line in progress.splitlines() if "=" in line)
    result = {"returncode": run.returncode,
              "frames": int(fields.get("frame", "0").strip() or 0),
              "decoded_time": fields.get("out_time"),
              "progress": fields.get("progress"),
              "stderr": run.stderr.decode("utf-8", errors="replace")[-6000:]}
    if run.returncode or result["frames"] < 1 or result["progress"] != "end":
        raise ValueError("Full video decode failed: " + json.dumps(result))
    return result


def video_first_frame(path, target, timeout):
    run = ffmpeg_run(["-i", str(path), "-map", "0:v:0", "-frames:v", "1",
                      "-vf", "scale=480:480:force_original_aspect_ratio=decrease",
                      "-f", "image2pipe", "-vcodec", "png", "pipe:1"], timeout)
    if run.returncode or not run.stdout:
        raise ValueError("First-frame extraction failed: " + run.stderr.decode("utf-8", "replace"))
    with Image.open(io.BytesIO(run.stdout)) as frame:
        frame = frame.convert("RGB")
        frame.save(target)
        gray = frame.convert("L")
        return {"file": str(target), "width": frame.width, "height": frame.height,
                "grayscale_stddev": ImageStat.Stat(gray).stddev[0],
                "grayscale_extrema": gray.getextrema()}


def check_receipt(receipt_path, manifests, args):
    result = {"receipt": str(receipt_path), "issues": [], "media": []}
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8-sig"))
        record = receipt["record"]
        folder = Path(receipt["folder"])
        result.update(id=record["id"], title=record["title"], kind=record["kind"], folder=str(folder))
        if not is_within(folder, OUTPUT):
            raise ValueError("Receipt folder lies outside result directory")
        if not folder.is_dir():
            raise ValueError("Result folder missing")
        manifest_record = manifests.get(record["id"])
        result["manifest_found"] = manifest_record is not None
        expected = manifest_record or record
        if manifest_record is None:
            result["issues"].append("No matching manifest record")
        for field in ("title", "kind", "prompt", "output_url", "input_references"):
            if record.get(field) != expected.get(field):
                result["issues"].append("Receipt disagrees with manifest: " + field)
        title_file = folder / "标题.txt"
        prompt_file = folder / "Prompt.txt"
        if title_file.read_text(encoding="utf-8-sig") != expected["title"].strip() + "\n":
            result["issues"].append("Title text differs from manifest")
        if prompt_file.read_text(encoding="utf-8-sig") != expected["prompt"].rstrip() + "\n":
            result["issues"].append("Prompt text differs from manifest")
        references = expected.get("input_references") or []
        reference_path = folder / ("Input reference" if references else "Input reference.txt")
        if not reference_path.exists() or reference_path.is_dir() != bool(references):
            result["issues"].append("Input reference item missing or wrong type")
        elif not references:
            note = expected.get("input_note") or "原页面未公开 Input reference；没有使用封面或成品代替参考素材。"
            if reference_path.read_text(encoding="utf-8-sig") != note + "\n":
                result["issues"].append("Input reference note differs from manifest")
        output_prefix = "生成视频成品" if record["kind"] == "video" else "生成图片成品"
        output_files = [p for p in folder.iterdir() if p.is_file() and p.stem == output_prefix]
        expected_top = {title_file.name, prompt_file.name, reference_path.name}
        if len(output_files) == 1:
            expected_top.add(output_files[0].name)
        actual_top = {p.name for p in folder.iterdir()}
        result["top_level_items"] = sorted(actual_top)
        if len(output_files) != 1 or len(actual_top) != 4 or actual_top != expected_top:
            result["issues"].append("Result folder does not have exactly the four required items")
        listed = {Path(d["file"]).resolve() for d in receipt["downloads"]}
        actual_media = {p.resolve() for p in folder.rglob("*")
                        if p.is_file() and p not in (title_file, prompt_file, folder / "Input reference.txt")}
        if actual_media != listed:
            result["issues"].append("Receipt media list differs from files in result folder")
        reference_downloads = [d for d in receipt["downloads"] if Path(d["file"]).parent == folder / "Input reference"]
        if sorted(d["url"] for d in reference_downloads) != sorted(r["url"] for r in references):
            result["issues"].append("Reference downloads differ from manifest URLs")
        for item in receipt["downloads"]:
            path = Path(item["file"])
            media = {"file": str(path), "kind": item.get("kind"), "url": item["url"],
                     "is_output": path in output_files, "issues": []}
            result["media"].append(media)
            try:
                if not is_within(path, folder):
                    raise ValueError("Media path lies outside result folder")
                media["bytes"] = path.stat().st_size
                media["sha256"] = sha256_file(path)
                if media["bytes"] != item["bytes"]:
                    media["issues"].append("File size differs from receipt")
                if media["sha256"] != item["sha256"]:
                    media["issues"].append("SHA256 differs from receipt")
                if media["is_output"] and item["url"] != expected["output_url"]:
                    media["issues"].append("Output URL differs from manifest")
                if media["is_output"] and item["kind"] != expected["kind"]:
                    media["issues"].append("Output media kind differs from manifest")
                if item["kind"] == "image":
                    media["image_validation"] = inspect_image(path)
                    if media["is_output"]:
                        media["preview_file"] = str(path)
                if media["is_output"] and item["kind"] == "video":
                    media["full_decode"] = decode_video(path, args.timeout)
                    frame_path = QA / "frames" / (receipt_path.stem + ".png")
                    media["first_frame"] = video_first_frame(path, frame_path, args.timeout)
                    media["preview_file"] = str(frame_path)
            except Exception as error:
                media["issues"].append(str(error))
        if any(m["issues"] for m in result["media"]):
            result["issues"].append("One or more media files failed validation")
    except Exception as error:
        result["issues"].append(str(error))
    result["ok"] = not result["issues"]
    return result


def fit_lines(text, draw, font, width, maximum=3):
    lines, current = [], ""
    for char in text:
        if draw.textlength(current + char, font=font) > width and current:
            space = current.rfind(" ")
            if space > len(current) // 2:
                lines.append(current[:space])
                current = current[space + 1:] + char
            else:
                lines.append(current)
                current = char
        else:
            current += char
    if current:
        lines.append(current)
    if len(lines) > maximum:
        lines = lines[:maximum]
        lines[-1] = lines[-1][:-3] + "..."
    return lines


def contact_sheets(results):
    font_path = next((p for p in [Path("C:/Windows/Fonts/msyh.ttc"),
                                 Path("C:/Windows/Fonts/arial.ttf")] if p.exists()), None)
    font = ImageFont.truetype(str(font_path), 14) if font_path else ImageFont.load_default()
    files = []
    for kind in ("video", "image"):
        tiles = [(r, m) for r in results for m in r["media"]
                 if r.get("kind") == kind and m.get("is_output") and m.get("preview_file")]
        for offset in range(0, len(tiles), 24):
            group = tiles[offset:offset + 24]
            columns, tile_w, tile_h = 6, 244, 248
            rows = (len(group) + columns - 1) // columns
            sheet = Image.new("RGB", (columns * tile_w, rows * tile_h), "#eeeeee")
            draw = ImageDraw.Draw(sheet)
            for index, (record, media) in enumerate(group):
                x, y = (index % columns) * tile_w, (index // columns) * tile_h
                with Image.open(media["preview_file"]) as preview:
                    preview = ImageOps.exif_transpose(preview).convert("RGB")
                    preview = ImageOps.contain(preview, (tile_w - 12, 174))
                    sheet.paste(preview, (x + (tile_w - preview.width) // 2, y + (174 - preview.height) // 2 + 6))
                label = f"{offset + index + 1:03d} {record['title']}"
                for line_index, line in enumerate(fit_lines(label, draw, font, tile_w - 12)):
                    draw.text((x + 6, y + 186 + line_index * 18), line, fill="#202020", font=font)
            target = QA / f"{kind}-contact-{offset // 24 + 1:02d}.jpg"
            sheet.save(target, quality=92)
            files.append(str(target))
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, action="append",
                        help="Repeat for multiple manifests; default: .higgs-work/*-selected.json")
    parser.add_argument("--limit", type=int, default=0, help="Audit a snapshot subset for a trial run")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--timeout", type=int, default=600, help="Per ffmpeg process timeout in seconds")
    parser.add_argument("--report-name", default="report.json")
    args = parser.parse_args()
    if Path(args.report_name).name != args.report_name:
        parser.error("--report-name must be a plain filename")
    (QA / "frames").mkdir(parents=True, exist_ok=True)
    manifest_files = args.manifest or sorted(WORK.glob("*-selected.json"))
    manifests, conflicts = {}, []
    for manifest in manifest_files:
        for record in json.loads(manifest.read_text(encoding="utf-8-sig")):
            if record["id"] in manifests and manifests[record["id"]] != record:
                conflicts.append(record["id"])
            manifests[record["id"]] = record
    receipt_files = sorted((WORK / "receipts").glob("*.json"))
    snapshot_count = len(receipt_files)
    if args.limit:
        receipt_files = receipt_files[:args.limit]
    results = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        tasks = [pool.submit(check_receipt, receipt, manifests, args) for receipt in receipt_files]
        for task in as_completed(tasks):
            result = task.result()
            results.append(result)
            print(json.dumps({"completed": len(results), "total": len(tasks),
                              "title": result.get("title"), "ok": result["ok"],
                              "issues": result["issues"]}, ensure_ascii=True), flush=True)
    results.sort(key=lambda r: (r.get("kind", ""), r.get("title", "")))
    by_hash = defaultdict(list)
    for record in results:
        for media in record["media"]:
            if media.get("sha256"):
                by_hash[media["sha256"]].append({"id": record.get("id"), "title": record.get("title"),
                                                "file": media["file"], "is_output": media["is_output"]})
    duplicate_groups = [{"sha256": digest, "files": entries} for digest, entries in by_hash.items() if len(entries) > 1]
    duplicate_outputs = [g for g in duplicate_groups if sum(f["is_output"] for f in g["files"]) > 1]
    audited_folders = {str(Path(r["folder"]).resolve()) for r in results if r.get("folder")}
    audited_ids = {r["id"] for r in results if r.get("id")}
    missing_manifest_ids = [] if args.limit else sorted(set(manifests) - audited_ids)
    unreceipted = [] if args.limit else [str(p) for p in OUTPUT.iterdir()
                                       if p.is_dir() and str(p.resolve()) not in audited_folders]
    report = {"created_at_utc": datetime.now(timezone.utc).isoformat(),
              "receipt_snapshot_count": snapshot_count, "audited_count": len(results),
              "manifest_files": [str(p) for p in manifest_files], "manifest_conflicts": conflicts,
              "expected_manifest_count": len(manifests), "missing_manifest_ids": missing_manifest_ids,
              "failed_count": sum(not r["ok"] for r in results),
              "video_count": sum(r.get("kind") == "video" for r in results),
              "image_count": sum(r.get("kind") == "image" for r in results),
              "media_count": sum(len(r["media"]) for r in results),
              "duplicate_groups": duplicate_groups, "duplicate_generated_outputs": duplicate_outputs,
              "unreceipted_folders": unreceipted,
              "contact_sheets": contact_sheets(results), "results": results}
    report["ok"] = bool(results) and not (report["failed_count"] or conflicts or duplicate_outputs
                                         or unreceipted or missing_manifest_ids)
    report_path = QA / args.report_name
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {k: report[k] for k in ("ok", "audited_count", "failed_count", "video_count", "image_count", "media_count")}
    summary.update(report=str(report_path), duplicate_groups=len(duplicate_groups),
                   duplicate_generated_outputs=len(duplicate_outputs), contact_sheets=report["contact_sheets"])
    print(json.dumps(summary, ensure_ascii=True), flush=True)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
