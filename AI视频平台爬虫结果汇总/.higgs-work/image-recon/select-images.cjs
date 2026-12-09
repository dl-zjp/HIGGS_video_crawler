'use strict';
const fs = require('node:fs');
const path = require('node:path');
const all = JSON.parse(fs.readFileSync(path.join(__dirname, 'approved-all.json'), 'utf8'));

function excerpt(prompt) {
  let text = prompt.trim();
  let titleSource = 'prompt_excerpt';
  try {
    const parsed = JSON.parse(text);
    if (typeof parsed.Caption === 'string') { text = parsed.Caption; titleSource = 'prompt_caption_excerpt'; }
  } catch {}
  text = text.replace(/\s+/g, ' ');
  let first = text.split(/(?<=[.!?])\s/)[0];
  if (first.length < 30) first = text;
  let title = first.length > 90 ? first.slice(0, 90).replace(/\s+\S*$/, '') : first;
  if ((title.match(/"/g) || []).length % 2) title = title.slice(0, title.lastIndexOf('"')).trim();
  if ((title.match(/[\u201c\u201d]/g) || []).length % 2) title = title.replace(/[\u201c\u201d][^\u201c\u201d]*$/, '').trim();
  return { title: title || text.slice(0, 90), title_source: titleSource };
}

function references(params) {
  const result = [];
  const seen = new Set();
  function add(url, role) {
    if (typeof url !== 'string' || !/^https:\/\//.test(url) || seen.has(url)) return;
    seen.add(url);
    result.push({ url, role });
  }
  for (const media of params.medias || []) add(media.data?.url || media.url, media.role || 'image');
  for (const media of params.input_images || []) add(typeof media === 'string' ? media : media.url, 'image');
  add(typeof params.input_image === 'string' ? params.input_image : params.input_image?.url, 'input_image');
  for (const element of params.reference_elements || []) {
    for (const media of element.medias || element.images || []) add(typeof media === 'string' ? media : media.url || media.data?.url, 'reference_element');
    add(element.url, 'reference_element');
  }
  return result;
}

const candidates = all.filter(item => item.results?.raw?.type === 'image' && typeof item.params?.prompt === 'string' && item.params.prompt.trim() && item.publication?.views_count >= 10000 && item.publication?.likes_count > 0);
candidates.sort((a, b) => b.publication.likes_count - a.publication.likes_count || b.publication.views_count - a.publication.views_count);
const records = candidates.slice(0, 24).map(item => {
  const prompt = item.params.prompt;
  const named = item.params.title && typeof item.params.title === 'string' ? {title: item.params.title, title_source: 'params.title'} : excerpt(prompt);
  const refs = references(item.params);
  return {
    id: item.publication.id,
    ...named,
    kind: 'image',
    prompt,
    prompt_source: 'params.prompt',
    input_references: refs,
    input_note: refs.length ? null : '原始生成参数未列出参考图（文生图）；没有使用封面或成品代替 Input reference。',
    output_url: item.results.raw.url,
    source_url: `https://higgsfield.ai/publications/${item.publication.id}`,
    likes: item.publication.likes_count,
    views: item.publication.views_count,
    metric_scope: 'Higgsfield publication',
    model: item.job_set_type,
    collected_at: new Date().toISOString()
  };
});
if (records.length < 24) throw Error(`Only ${records.length} qualifying images`);
fs.writeFileSync(path.join(__dirname, '..', 'images-selected.json'), JSON.stringify(records, null, 2));
const summary = { scanned: all.length, images: all.filter(x => x.results?.raw?.type === 'image').length, candidates: candidates.length, selected: records.length, minViews: Math.min(...records.map(x => x.views)), maxViews: Math.max(...records.map(x => x.views)), minLikes: Math.min(...records.map(x => x.likes)), maxLikes: Math.max(...records.map(x => x.likes)), withReferences: records.filter(x => x.input_references.length).length, records: records.map(({id,title,likes,views}) => ({id,title,likes,views})) };
fs.writeFileSync(path.join(__dirname, 'selection-summary.json'), JSON.stringify(summary, null, 2));
console.log(JSON.stringify(summary, null, 2));
