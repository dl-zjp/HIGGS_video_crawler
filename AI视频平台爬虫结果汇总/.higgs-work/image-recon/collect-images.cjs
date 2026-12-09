'use strict';
const fs = require('node:fs');
const cp = require('node:child_process');
const path = require('node:path');

const base = 'https://fnf-api-gw.higgsfield.ai/fnf/publications/community/approved';
const directory = __dirname;
const maxPages = Number(process.argv[2] || 90);
const all = new Map();
let cursor = null;
for (let page = 0; page < maxPages; page++) {
  const url = new URL(base);
  url.searchParams.set('type', 'image');
  url.searchParams.set('approved', 'true');
  url.searchParams.set('size', '80');
  if (cursor !== null) url.searchParams.set('cursor', String(cursor));
  const file = path.join(directory, `approved-${page}.json`);
  if (!fs.existsSync(file)) {
    const result = cp.spawnSync('curl.exe', ['-sS', '-L', '--max-time', '45', '--retry', '2', url.href, '-o', file], { encoding: 'utf8', windowsHide: true });
    if (result.status !== 0) throw Error(result.stderr || `curl status ${result.status}`);
  }
  const payload = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (!Array.isArray(payload.items)) throw Error(`Bad payload ${file}`);
  let added = 0;
  for (const item of payload.items) {
    const id = item.publication?.id;
    if (id && !all.has(id)) { all.set(id, item); added++; }
  }
  const top = [...all.values()].sort((a, b) => b.publication.likes_count - a.publication.likes_count);
  console.log(JSON.stringify({ page, count: all.size, total: payload.total, added, topLikes: top[0]?.publication.likes_count, cutoff24Likes: top[23]?.publication.likes_count, cursor: payload.cursor }));
  fs.writeFileSync(path.join(directory, 'approved-all.json'), JSON.stringify([...all.values()]));
  if (!payload.has_more || !payload.items.length || payload.cursor === cursor || added === 0) break;
  cursor = payload.cursor;
}
