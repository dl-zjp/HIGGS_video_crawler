const fs = require('node:fs');
const { collect } = require('../parse_ssr.cjs');
const output = [];
for (const [file, page] of [['seedance2', 'seedance-2-community'], ['marketing', 'marketing-studio-community']]) {
  const decoded = JSON.parse(fs.readFileSync(`${__dirname}/${file}.json`, 'utf8'));
  const publications = collect(decoded, x => x.job && x.likes !== undefined);
  for (const item of publications) {
    const job = item.job;
    const prompt = job.params?.prompt?.prompt || job.rawParams?.prompt || '';
    const refs = [];
    const seen = new Set();
    for (const m of job.rawParams?.medias || []) {
      const url = m.data?.url || m.url;
      if (url && !seen.has(url)) {
        seen.add(url);
        refs.push({ url, role: m.role || m.data?.type || 'reference' });
      }
    }
    for (const group of ['images', 'videos', 'audios']) {
      for (const m of job.params?.[group]?.[group] || []) {
        if (m.url && !seen.has(m.url)) {
          seen.add(m.url);
          refs.push({ url: m.url, role: m.type || group });
        }
      }
    }
    const rawTitle = job.rawParams?.title || item.title;
    output.push({
      id: item.id,
      title: rawTitle || prompt.split(/(?<=[.!?])\s/)[0].slice(0, 140),
      title_source: rawTitle ? 'original_title' : 'prompt_excerpt_no_original_title',
      kind: 'video',
      prompt,
      prompt_source: 'job.params.prompt.prompt',
      enhanced_prompt: job.params?.enhancedPrompt || null,
      input_references: refs,
      output_url: job.media?.rawUrl || item.media?.source,
      source_url: `https://higgsfield.ai/${page}`,
      publication_id: item.id,
      job_id: job.id,
      likes: item.likes,
      views: null,
      metric_scope: 'Higgsfield publication likes; views not published',
    });
  }
}
const byId = new Map();
for (const item of output) {
  if (!byId.has(item.id) || item.prompt.length > byId.get(item.id).prompt.length) byId.set(item.id, item);
}
const deduped = [...byId.values()].sort((a, b) => b.likes - a.likes);
fs.writeFileSync(`${__dirname}/video-candidates.json`, JSON.stringify(deduped, null, 2));
console.log(JSON.stringify({
  count: deduped.length,
  withPrompt: deduped.filter(x => x.prompt).length,
  withRefs: deduped.filter(x => x.input_references.length).length,
  likes500: deduped.filter(x => x.likes >= 500).length,
  completeLikes500: deduped.filter(x => x.likes >= 500 && x.prompt && x.input_references.length).length,
  completeLikes1000: deduped.filter(x => x.likes >= 1000 && x.prompt && x.input_references.length).length,
  high: deduped.slice(0, 15).map(x => ({id:x.id,likes:x.likes,refs:x.input_references.length,title:x.title})),
}, null, 2));
