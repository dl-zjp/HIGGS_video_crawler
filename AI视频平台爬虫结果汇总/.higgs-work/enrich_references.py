"""Add verified input assets discovered in nested public generation parameters."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path

from download_results import WORK, download, safe_name


def enrich(change):
    receipt_path = WORK / 'receipts' / (change['id'] + '.json')
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    folder = Path(receipt['folder'])
    record = receipt['record']
    references = list(record.get('input_references') or [])
    known = {r['url'] for r in references}
    extra = [r for r in change['input_references'] if r['url'] not in known]
    if not extra:
        return record
    stage = WORK / 'ref-supplement' / record['id']
    downloads = []
    for index, reference in enumerate(extra, start=len(references) + 1):
        role = reference.get('role', 'reference').split(':')[0]
        base = stage / (f'{index:02d}_' + safe_name(role, 35))
        downloads.append(download(reference['url'], base))
    note = folder / 'Input reference.txt'
    if note.exists():
        backup = WORK / 'reference-note-backups' / (record['id'] + '.txt')
        backup.parent.mkdir(exist_ok=True)
        note.rename(backup)
    reference_dir = folder / 'Input reference'
    reference_dir.mkdir(exist_ok=True)
    for item in downloads:
        source = Path(item['file'])
        destination = reference_dir / source.name
        if destination.exists():
            raise FileExistsError(destination)
        source.rename(destination)
        item['file'] = str(destination)
    record['input_references'] = references + extra
    record['input_reference_status'] = 'public_input_assets_downloaded'
    record.pop('input_note', None)
    receipt['downloads'].extend(downloads)
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf-8')
    return record


def main():
    changes = json.loads((WORK / 'video-extra-refs.json').read_text(encoding='utf-8'))
    updates = {}
    errors = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(enrich, change): change for change in changes}
        for future in as_completed(futures):
            try:
                record = future.result()
                updates[record['id']] = record
                print(json.dumps({'enriched': len(updates), 'total': len(changes),
                                  'id': record['id']}, ensure_ascii=True), flush=True)
            except Exception as error:
                errors.append({'id': futures[future]['id'], 'error': str(error)})
    manifest = WORK / 'videos-selected.json'
    records = json.loads(manifest.read_text(encoding='utf-8'))
    records = [updates.get(record['id'], record) for record in records]
    manifest.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    report = {'enriched': len(updates), 'errors': errors}
    (WORK / 'enrichment-report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True), flush=True)
    raise SystemExit(bool(errors))


if __name__ == '__main__':
    main()
