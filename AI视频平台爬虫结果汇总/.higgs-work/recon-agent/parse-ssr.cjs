const fs = require('fs');
const vm = require('vm');
const path = require('path');
const base = __dirname;
for (const name of process.argv.slice(2)) {
  const html = fs.readFileSync(path.join(base, name + '.html'), 'utf8');
  const script = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]).find(s => s.startsWith('$_TSR.router='));
  if (!script) throw new Error('SSR not found: ' + name);
  const context = { $_TSR: {}, $R: { tsr: [] }, ReadableStream };
  vm.runInNewContext(script, context, { timeout: 2000, contextCodeGeneration: { strings: false, wasm: false } });
  fs.writeFileSync(path.join(base, name + '.json'), JSON.stringify(context.$_TSR.router, null, 2));
  const router = context.$_TSR.router;
  console.log(name, router.matches.map(m=>({id:m.i,loaderKeys:m.l && Object.keys(m.l)})));
  const presets = router.matches.find(m => m.l?.presets)?.l.presets;
  if (presets) {
    fs.writeFileSync(path.join(base, name + '-presets.json'), JSON.stringify(presets, null, 2));
    console.log(JSON.stringify({count:presets.length,withScript:presets.filter(p=>p.script).length,withGenerated:presets.filter(p=>p.generated_video_media?.url).length,complete:presets.filter(p=>p.script&&p.generated_video_media?.url&&p.video_media?.url).length,keys:Object.keys(presets[0]),top:presets.map(p=>({title:p.title,views:p.views,likes:p.likes,script:!!p.script})).sort((a,b)=>b.views-a.views).slice(0,15)},null,2));
  }
}
