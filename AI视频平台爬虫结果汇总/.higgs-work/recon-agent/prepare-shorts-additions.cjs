const fs = require('fs');
const path = require('path');
const assert = require('node:assert/strict');
const {execFileSync} = require('child_process');

const base = __dirname;
const work = path.resolve(base, '..');
const requested = ['Garden Storytime', 'One Hour of Focus', 'Faceless Content Page'];
const presets = JSON.parse(fs.readFileSync(path.join(base, 'shorts-presets.json'), 'utf8'));
const template = JSON.parse(fs.readFileSync(path.join(work, 'shorts-selected.json'), 'utf8'))[0];
const detailsDir = path.join(base, 'shorts-details');
fs.mkdirSync(detailsDir, {recursive: true});

const selected = requested.map(title => {
  const matches = presets.filter(p => p.title === title);
  assert.equal(matches.length, 1, `Expected exactly one preset for ${title}`);
  const source = matches[0];
  const detailUrl = 'https://fnf-api-gw.higgsfield.ai/fnf-cms-api/ai-reels-presets/' + encodeURIComponent(source.slug);
  const detailPath = path.join(detailsDir, source.id + '.json');
  execFileSync('curl.exe', ['--fail-with-body', '-L', '-sS', '--retry', '2', '--connect-timeout', '20', '--max-time', '90', detailUrl, '-o', detailPath]);
  const p = JSON.parse(fs.readFileSync(detailPath, 'utf8'));
  assert.equal(p.id, source.id);
  assert.equal(p.title, title);
  assert.equal(typeof p.prompt, 'string');
  assert.ok(p.prompt.trim(), `Missing prompt for ${title}`);
  assert.ok(p.video_media?.url && p.character_media?.url && p.generated_video_media?.url, `Incomplete media for ${title}`);
  assert.ok(Number.isFinite(p.views) && p.views > 50000, `Views threshold not met for ${title}`);
  assert.ok(Number.isFinite(p.likes), `Missing likes for ${title}`);
  const record = {
    id: p.id,
    title: p.title,
    kind: 'video',
    prompt: p.prompt,
    input_references: [
      {url: p.video_media.url, role: 'reference_video'},
      {url: p.character_media.url, role: 'character_image'},
    ],
    output_url: p.generated_video_media.url,
    source_url: 'https://higgsfield.ai/shorts-studio',
    likes: p.likes,
    views: p.views,
    metric_scope: 'reference_social_video',
    title_source: 'original',
    reference_source_url: p.source_url,
    detail_api_url: detailUrl,
    script: p.script ?? null,
  };
  assert.deepEqual(Object.keys(record).sort(), Object.keys(template).sort(), 'Manifest schema differs');
  return record;
});

const output = path.join(work, 'shorts-additions.json');
fs.writeFileSync(output, JSON.stringify(selected, null, 2));
console.log(JSON.stringify({file: output, count: selected.length, records: selected.map(p => ({id: p.id, title: p.title, views: p.views, likes: p.likes, prompt: p.prompt, references: p.input_references.length}))}, null, 2));
