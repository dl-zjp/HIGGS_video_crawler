'use strict';

function cleanExcerpt(prompt, params = {}, maxLength = 100) {
  const names = new Map([...(params.products || []), ...(params.web_products || [])].map(x => [x.id, x.title || 'product']));
  let text = String(prompt || '').normalize('NFKC');
  text = text.replace(/<<<(?:avatar|product|web_product):([0-9a-f-]+)>>>/gi, (token, id) => names.get(id) || '');
  text = text.replace(/<<<(?:image|video|audio)_\d+>>>/gi, 'reference');
  text = text.replace(/\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b/gi, '');
  text = text.replace(/^\s*\[[^\]\n]{0,60}\][^\n]{0,80}?Prompt:\s*/i, '');
  text = text.replace(/^\s*Style:[\s\S]{0,200}?\bPrompt:\s*/i, '');
  text = text.replace(/^\s*(?:SCENE CONTEXT\s*|(?:Prompt|Промт)\s*:\s*)/i, '');
  text = text.replace(/\s+/g, ' ').trim();
  const sentence = [...new Intl.Segmenter('en', { granularity: 'sentence' }).segment(text)][0]?.segment.trim() || text;
  if ([...sentence].length <= maxLength) return sentence.replace(/[\s,;:.-]+$/g, '');
  const chars = [...sentence];
  let cut = chars.slice(0, maxLength).join('');
  const phraseBoundary = Math.max(cut.lastIndexOf(','), cut.lastIndexOf(';'));
  if (phraseBoundary >= maxLength * 0.55) {
    cut = cut.slice(0, phraseBoundary);
  } else if (/[\p{L}\p{N}]$/u.test(cut) && /^[\p{L}\p{N}]/u.test(chars[maxLength] || '')) {
    const lastSpace = cut.lastIndexOf(' ');
    if (lastSpace >= maxLength * 0.5) cut = cut.slice(0, lastSpace);
  }
  return cut.replace(/(?:\s+(?:a|an|the|in|on|at|of|with|to|for|and|or|his|her|its|their|my|your)){1,3}$/i, '').replace(/[\s,;:.-]+$/g, '');
}

module.exports = { cleanExcerpt };
