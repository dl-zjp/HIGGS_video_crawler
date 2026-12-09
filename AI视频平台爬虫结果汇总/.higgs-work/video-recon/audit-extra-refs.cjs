'use strict';
const fs = require('node:fs');
const path = require('node:path');
const root = path.join(__dirname, '..');
const raw = JSON.parse(fs.readFileSync(path.join(root, 'image-recon/approved-all.json'), 'utf8'));
const selected = JSON.parse(fs.readFileSync(path.join(root, 'videos-selected.json'), 'utf8'));
const rawById = new Map(raw.map(x => [x.id, x]));
const additions = [];
for (const item of selected) {
  const p = rawById.get(item.id)?.params || {};
  const seen = new Set(item.input_references.map(x => x.url));
  const input_references = [];
  function add(url, role, evidence_field) {
    if (typeof url !== 'string' || !url.startsWith('https://') || seen.has(url)) return;
    seen.add(url);
    input_references.push({ url, role, evidence_field });
  }
  for (const [i, avatar] of (p.avatars || []).entries()) {
    add(avatar.url, `avatar:${avatar.id}`, `params.avatars[${i}].url`);
  }
  for (const [i, product] of (p.products || []).entries()) {
    for (const [j, url] of (product.images || []).entries()) {
      add(url, `product:${product.id}`, `params.products[${i}].images[${j}]`);
    }
  }
  for (const [i, product] of (p.web_products || []).entries()) {
    for (const [j, media] of (product.medias || []).entries()) {
      add(media.url, `web_product:${product.id}`, `params.web_products[${i}].medias[${j}].url`);
    }
  }
  for (const key of ['input_image', 'draw_input_image', 'input_video', 'input_audio', 'start_frame', 'end_frame']) {
    add(p[key]?.url, key, `params.${key}.url`);
  }
  if (input_references.length) additions.push({ id: item.id, publication_id: item.publication_id, input_references });
}
fs.writeFileSync(path.join(root, 'video-extra-refs.json'), JSON.stringify(additions, null, 2));
console.log(JSON.stringify({
  records: additions.length,
  additionalUrls: additions.reduce((n,x)=>n+x.input_references.length,0),
  newlyWithReferences: additions.filter(x=>!selected.find(y=>y.id===x.id).input_references.length).length,
  paths: [...new Set(additions.flatMap(x=>x.input_references.map(r=>r.evidence_field.replace(/\[\d+\]/g, '[]'))))],
}, null, 2));
