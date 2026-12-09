"""Validate only the three additions, then register them in the Shorts manifest."""

import json
from types import SimpleNamespace

from download_results import WORK
from verify_results import check_receipt


def main():
    additions = json.loads((WORK / 'shorts-additions.json').read_text(encoding='utf-8'))
    manifests = {r['id']: r for r in additions}
    args = SimpleNamespace(timeout=600)
    results = []
    for record in additions:
        result = check_receipt(WORK / 'receipts' / (record['id'] + '.json'), manifests, args)
        results.append(result)
        print(json.dumps({'title': record['title'], 'ok': result['ok'], 'issues': result['issues']}), flush=True)
    output_hashes = {}
    duplicates = []
    for path in (WORK / 'receipts').glob('*.json'):
        receipt = json.loads(path.read_text(encoding='utf-8'))
        for media in receipt['downloads']:
            if media['url'] != receipt['record']['output_url']:
                continue
            previous = output_hashes.get(media['sha256'])
            if previous:
                duplicates.append([previous, receipt['record']['id']])
            output_hashes[media['sha256']] = receipt['record']['id']
    report = {'audited_count': len(results), 'results': results, 'duplicate_outputs': duplicates,
              'ok': all(r['ok'] for r in results) and not duplicates}
    (WORK / 'qa' / 'shorts-additions-report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if not report['ok']:
        raise SystemExit(1)
    manifest = WORK / 'shorts-selected.json'
    existing = json.loads(manifest.read_text(encoding='utf-8'))
    combined = {r['id']: r for r in existing}
    combined.update(manifests)
    records = sorted(combined.values(), key=lambda r: (r['likes'], r['views']), reverse=True)
    manifest.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'verified_additions': len(results), 'shorts_total': len(records)}), flush=True)


if __name__ == '__main__':
    main()
