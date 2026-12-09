'use strict';
const fs = require('node:fs');
const path = require('node:path');
const sourceFile = path.join(__dirname, '../image-recon/approved-all.json');
const source = JSON.parse(fs.readFileSync(sourceFile, 'utf8'));
const videoItems = source.filter(x => x.results?.raw?.type === 'video');
const rows = videoItems.map(item => {
  const p = item.params || {};
  const prompt = typeof p.prompt === 'string' ? p.prompt : '';
  const refs = [];
  const seen = new Set();
  function add(url, role) {
    if (typeof url !== 'string' || !url.startsWith('https://') || seen.has(url)) return;
    seen.add(url);
    refs.push({url, role});
  }
  for (const media of p.medias || []) add(media.data?.url || media.url, media.role || 'reference');
  for (const reference of p.reference_elements || []) {
    for (const media of reference.images || reference.medias || []) add(media.url || media.data?.url, 'reference_element');
  }
  const actualTitle = p.title || item.title;
  let title = actualTitle || prompt.replace(/\s+/g, ' ').trim().split(/(?<=[.!?])\s/)[0].slice(0, 100);
  if (!title) title = p.preset?.name || p.chain_preset?.name || item.id;
  return {
    id: item.id,
    publication_id: item.publication?.id,
    title,
    title_source: actualTitle ? 'params.title' : prompt ? 'prompt_excerpt' : 'preset_name_no_original_title',
    kind: 'video',
    prompt,
    prompt_source: 'params.prompt',
    enhanced_prompt: p.enhanced_prompt || null,
    input_references: refs,
    input_reference_status: refs.length ? 'published' : 'No input reference URLs published in params.medias/reference_elements',
    input_note: refs.length ? null : '公开数据未提供可下载的 Input reference；未使用封面或成品帧替代。',
    output_url: item.results.raw.url,
    source_url: 'https://higgsfield.ai/community',
    source_api: 'https://fnf-api-gw.higgsfield.ai/fnf/publications/community/approved',
    job_set_type: item.job_set_type,
    likes: item.publication?.likes_count ?? null,
    views: item.publication?.views_count ?? null,
    metric_scope: 'Higgsfield generated video publication',
  };
});
const unique = [...new Map(rows.map(x => [x.output_url, x])).values()];
unique.sort((a, b) => (b.views * b.likes) - (a.views * a.likes) || b.input_references.length - a.input_references.length);
const eligible = unique.filter(x => x.prompt && x.output_url && x.views >= 10000 && x.likes >= 100);
for (const [index, item] of unique.entries()) item.popularity_rank_in_video_pool = index + 1;
fs.writeFileSync(path.join(__dirname, 'approved-video-candidates.json'), JSON.stringify(unique, null, 2));
fs.writeFileSync(path.join(__dirname, 'approved-video-high.json'), JSON.stringify(eligible, null, 2));
fs.writeFileSync(path.join(__dirname, '../videos-selected.json'), JSON.stringify(eligible.slice(0, 89), null, 2));
const summarize = arr => ({ count: arr.length, minViews: Math.min(...arr.map(x=>x.views)), maxViews: Math.max(...arr.map(x=>x.views)), minLikes: Math.min(...arr.map(x=>x.likes)), maxLikes: Math.max(...arr.map(x=>x.likes)), references: arr.filter(x=>x.input_references.length).length });
console.log(JSON.stringify({scanned: source.length, videos: unique.length, high: summarize(eligible), top89: summarize(eligible.slice(0,89)), complete: summarize(eligible.filter(x=>x.input_references.length)), top: eligible.slice(0,10).map(x=>({id:x.id,title:x.title,views:x.views,likes:x.likes,refs:x.input_references.length}))}, null, 2));
