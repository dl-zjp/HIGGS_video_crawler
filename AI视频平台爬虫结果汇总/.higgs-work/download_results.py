"""Download public Higgsfield records, with resumable staging and an audit log."""

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request


ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / ".higgs-work"
OUTPUT = ROOT / "higgs爬虫结果"
LOCK = threading.Lock()
HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://higgsfield.ai/"}


def safe_name(value, limit=100):
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', ' ', str(value))
    value = re.sub(r'\s+', ' ', value).strip(' .')[:limit].rstrip(' .')
    if re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])', value):
        value = '_' + value
    return value or 'Untitled'


def media_type(path):
    with path.open('rb') as stream:
        data = stream.read(32)
    if data[4:8] == b'ftyp':
        if data[8:12] in (b'avif', b'avis'):
            return 'image', '.avif'
        return 'video', '.mp4'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image', '.jpg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image', '.png'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'image', '.webp'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return 'image', '.gif'
    if data.startswith(b'\x1aE\xdf\xa3'):
        return 'video', '.webm'
    if data.startswith((b'ID3', b'\xff\xfb', b'\xff\xf3')):
        return 'audio', '.mp3'
    if data.startswith(b'RIFF') and data[8:12] == b'WAVE':
        return 'audio', '.wav'
    raise ValueError(f'Unknown media signature: {path.name}: {data[:16]!r}')


def hash_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def download(url, base, expected_kind=None):
    if urllib.parse.urlparse(url).scheme != 'https':
        raise ValueError('Expected HTTPS media URL')
    base.parent.mkdir(parents=True, exist_ok=True)
    existing = [p for p in base.parent.glob(base.name + '.*') if p.suffix != '.part']
    if existing:
        path = existing[0]
        kind, _ = media_type(path)
        if expected_kind and kind != expected_kind:
            raise ValueError(f'Expected {expected_kind}, got {kind}')
        return {'file': str(path), 'url': url, 'bytes': path.stat().st_size,
                'sha256': hash_file(path), 'kind': kind}
    partial = base.with_suffix('.part')
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=90) as response:
                size = response.headers.get('Content-Length')
                with partial.open('wb') as stream:
                    shutil.copyfileobj(response, stream, length=1024 * 1024)
                if size and partial.stat().st_size != int(size):
                    raise ValueError('Content-Length mismatch')
            kind, extension = media_type(partial)
            if expected_kind and kind != expected_kind:
                raise ValueError(f'Expected {expected_kind}, got {kind}')
            path = base.with_suffix(extension)
            partial.replace(path)
            return {'file': str(path), 'url': url, 'bytes': path.stat().st_size,
                    'sha256': hash_file(path), 'kind': kind}
        except (OSError, ValueError, urllib.error.URLError) as error:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def process(record):
    record_id = safe_name(record['id'], 80)
    title = record['title'].strip()
    folder_name = safe_name(title)
    stage = WORK / 'staging' / record_id
    destination = OUTPUT / folder_name
    receipt_path = WORK / 'receipts' / (record_id + '.json')
    if destination.exists():
        if receipt_path.exists():
            old = json.loads(receipt_path.read_text(encoding='utf-8'))
            if old.get('record', {}).get('id') == record['id']:
                return old
        folder_name += ' [' + record_id[:8] + ']'
        destination = OUTPUT / folder_name
        if destination.exists():
            raise FileExistsError(f'Refusing to overwrite {destination}')
    stage.mkdir(parents=True, exist_ok=True)
    (stage / '标题.txt').write_text(title + '\n', encoding='utf-8-sig')
    prompt = record.get('prompt')
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError(f'Missing original prompt for {record_id}')
    (stage / 'Prompt.txt').write_text(prompt.rstrip() + '\n', encoding='utf-8-sig')
    downloads = []
    references = record.get('input_references') or []
    if references:
        reference_dir = stage / 'Input reference'
        reference_dir.mkdir(exist_ok=True)
        for index, reference in enumerate(references, start=1):
            name = f'{index:02d}_' + safe_name(reference.get('role', 'reference'), 35)
            downloads.append(download(reference['url'], reference_dir / name))
    else:
        note = record.get('input_note') or '原页面未公开 Input reference；没有使用封面或成品代替参考素材。'
        (stage / 'Input reference.txt').write_text(note + '\n', encoding='utf-8-sig')
    filename = '生成视频成品' if record['kind'] == 'video' else '生成图片成品'
    downloads.append(download(record['output_url'], stage / filename, record['kind']))
    if len(list(stage.iterdir())) != 4:
        raise ValueError(f'Expected exactly four top-level items in {stage}')
    OUTPUT.mkdir(exist_ok=True)
    stage.rename(destination)
    for item in downloads:
        item['file'] = str(destination / Path(item['file']).relative_to(stage))
    receipt = {'record': record, 'folder': str(destination), 'downloads': downloads}
    receipt_path.parent.mkdir(exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    return receipt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    records = json.loads(args.manifest.read_text(encoding='utf-8'))
    results, errors = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(process, r): r for r in records}
        for future in concurrent.futures.as_completed(futures):
            record = futures[future]
            try:
                result = future.result()
                results.append(result)
                print(json.dumps({'completed': len(results), 'total': len(records),
                                  'title': record['title'], 'kind': record['kind']},
                                 ensure_ascii=True), flush=True)
            except Exception as error:
                errors.append({'id': record['id'], 'title': record['title'], 'error': str(error)})
                print(json.dumps({'error': errors[-1]}, ensure_ascii=True), flush=True)
    report = {'completed': len(results), 'requested': len(records), 'errors': errors,
              'bytes': sum(d['bytes'] for r in results for d in r['downloads']),
              'folders': [r['folder'] for r in results]}
    report_path = WORK / (args.manifest.stem + '-download-report.json')
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    raise SystemExit(bool(errors))


if __name__ == '__main__':
    main()
