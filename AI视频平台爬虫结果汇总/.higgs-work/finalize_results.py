"""Apply readable, explicitly derived titles and write the acquisition audit."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import time

from download_results import OUTPUT, ROOT, WORK, safe_name


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--audit-only', action='store_true')
    args = parser.parse_args()
    titles = {}
    for kind in ('image', 'video'):
        for item in json.loads((WORK / f'{kind}-title-suggestions.json').read_text(encoding='utf-8')):
            titles[item['id']] = item
    manifests = [WORK / f'{kind}-selected.json' for kind in ('shorts', 'videos', 'images')]
    records = []
    for manifest in manifests:
        group = json.loads(manifest.read_text(encoding='utf-8'))
        for record in group:
            receipt_path = WORK / 'receipts' / (record['id'] + '.json')
            receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
            if args.audit_only:
                if receipt['record'] != record:
                    raise ValueError('Manifest disagrees with receipt: ' + record['id'])
                records.append(receipt)
                continue
            previous_folder = Path(receipt['folder'])
            if not previous_folder.resolve().is_relative_to(OUTPUT.resolve()):
                raise ValueError('Unexpected source folder')
            suggestion = titles.get(record['id'])
            if suggestion:
                record.setdefault('original_prompt_excerpt', record['title'])
                record['title'] = suggestion['title']
                record['title_source'] = suggestion['title_source']
            if record.get('publication_id'):
                record['source_url'] = 'https://higgsfield.ai/publications/' + record['publication_id']
            destination = OUTPUT / safe_name(record['title'])
            if destination.exists() and destination != previous_folder:
                destination = OUTPUT / (safe_name(record['title'], 88) + ' [' + record['id'][:8] + ']')
            if not destination.resolve().is_relative_to(OUTPUT.resolve()):
                raise ValueError('Unexpected destination folder')
            if previous_folder != destination:
                if destination.exists():
                    raise FileExistsError(destination)
                for attempt in range(3):
                    try:
                        previous_folder.rename(destination)
                        break
                    except PermissionError:
                        if attempt == 2:
                            record['title'] = receipt['record']['title']
                            record['title_source'] = receipt['record']['title_source']
                            destination = previous_folder
                            break
                        time.sleep(0.5 * (attempt + 1))
                for media in receipt['downloads']:
                    media['file'] = str(destination / Path(media['file']).relative_to(previous_folder))
            (destination / '标题.txt').write_text(record['title'] + '\n', encoding='utf-8-sig')
            receipt['record'] = record
            receipt['folder'] = str(destination)
            write_json(receipt_path, receipt)
            records.append(receipt)
        if not args.audit_only:
            write_json(manifest, group)

    groups = {
        'Shorts 高热度参考案例': [r for r in records if r['record']['metric_scope'] == 'reference_social_video'],
        '社区生成视频': [r for r in records if r['record']['kind'] == 'video' and r['record']['metric_scope'] != 'reference_social_video'],
        '社区生成图片': [r for r in records if r['record']['kind'] == 'image'],
    }
    all_records = [r['record'] for r in records]
    video_count = sum(r['kind'] == 'video' for r in all_records)
    image_count = sum(r['kind'] == 'image' for r in all_records)
    shorts_count = len(groups['Shorts 高热度参考案例'])
    total_bytes = sum(d['bytes'] for r in records for d in r['downloads'])
    missing_refs = sum(not r.get('input_references') for r in all_records)
    lines = [
        '# Higgsfield 采集说明与热度清单', '',
        '采集日期：2026-11-22（Asia/Shanghai）。结果目录：`higgs爬虫结果`。', '',
        f'共 {len(records)} 条：{video_count} 条生成视频、{image_count} 张生成图片。媒体文件合计 {total_bytes / 1024**3:.2f} GiB。', '',
        '每条文件夹仅保留：标题.txt、Input reference（文件夹或缺失说明）、Prompt.txt、生成成品。', '',
        '## 筛选方法', '',
        f'- Shorts：从40个官方案例中选择 views > 50,000 的{shorts_count}条，不额外限制点赞数。这里的热度属于来源社媒视频，不是生成成品播放量。下载的成品来自 generated_video_media。',
        '- 社区：扫描84页、6,694条公开精选内容，其中1,084条视频、5,422张图片。',
        '- 视频：要求有原始 Prompt，views >= 10,000 且 likes >= 100，按 views × likes 排序取89条，成品 URL 去重。该89条位于视频池热度排名第1至111位之内。',
        '- 图片：要求有原始 Prompt 且 views >= 10,000，再按 likes 降序取24张。',
        '- 社区热度是接口的 publication.views_count / likes_count；没有证据表明它是独立观众数或某个固定时间窗口的数据。', '',
        '## 字段说明', '',
        f'- {shorts_count}条 Shorts 保留站点原标题；其余{len(records) - shorts_count}条没有独立原标题，使用根据原始 Prompt 整理的描述标题或原文片段，详细记录以 title_source 区分。',
        '- Prompt 全部直接保存公开原始字段；未使用 script、自动续写或根据视频反推的文本代替。',
        f'- {len(records) - missing_refs} 条已下载真实输入素材；{missing_refs} 条公开数据没有可下载的 Input reference，文件夹内明确注明。未用风格封面或成品截图冒充参考素材。',
        '- 站点后台风格预设、隐藏增强提示词与用户原始 Prompt 不是同一概念；保留的 Prompt 为公开原始生成参数。', '',
        '## 热度范围', '',
        '| 类别 | 数量 | Views 范围 | Likes 范围 |',
        '| --- | ---: | ---: | ---: |',
    ]
    for name, group in groups.items():
        views = [r['record']['views'] for r in group]
        likes = [r['record']['likes'] for r in group]
        lines.append(f'| {name} | {len(group)} | {min(views):,} - {max(views):,} | {min(likes):,} - {max(likes):,} |')
    for name, group in groups.items():
        lines.extend(['', f'## {name}', '', '| 标题 | Views | Likes | Input reference | 来源 |', '| --- | ---: | ---: | --- | --- |'])
        for receipt in group:
            record = receipt['record']
            title = record['title'].replace('|', '\\|')
            count = len(record.get('input_references') or [])
            reference = f'{count} 个已下载素材' if count else '未公开'
            source = record.get('reference_source_url') or record['source_url']
            lines.append(f'| {title} | {record["views"]:,} | {record["likes"]:,} | {reference} | [原页面]({source}) |')
    (WORK / '采集说明.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    summary = {'records': len(records), 'video': sum(r['kind'] == 'video' for r in all_records),
               'image': sum(r['kind'] == 'image' for r in all_records), 'media_bytes': total_bytes,
               'with_input_references': len(records) - missing_refs, 'without_input_references': missing_refs,
               'result_directory': str(OUTPUT), 'audit': str(WORK / '采集说明.md')}
    write_json(WORK / 'final-summary.json', summary)
    print(json.dumps(summary, ensure_ascii=True), flush=True)


if __name__ == '__main__':
    main()
