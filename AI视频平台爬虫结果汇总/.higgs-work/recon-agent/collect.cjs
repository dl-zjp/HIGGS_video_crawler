const fs = require('fs');
const path = require('path');
const {execFileSync} = require('child_process');
const base=__dirname;
const mode=process.argv[2];
if(mode==='genjutsu-select') {
  const items=JSON.parse(fs.readFileSync(path.join(base,'genjutsu-all.json'),'utf8'));
  const selected=items.filter(p=>p.views_count>=1000&&p.likes_count>=100).flatMap(p=>{
    const v=p.variants?.filter(v=>v.type==='generation'&&v.prompt&&v.media?.url).sort((a,b)=>(b.publication?.likes_count||0)-(a.publication?.likes_count||0))[0];
    if(!v)return[];
    const references=[{url:p.original_video.main_url||p.original_video.url,role:'reference_video'},...(v.input_assets||[]).filter(x=>x.url).map(x=>({url:x.url,role:x.role||'reference_image'}))];
    return[{id:v.publication?.id||p.id,catalog_id:p.id,title:p.title,kind:'video',prompt:v.prompt,input_references:references,output_url:v.media.main_url||v.media.compressed_video?.source_url||v.media.url,source_url:'https://higgsfield.ai/higgsfield-genjutsu-presets',detail_api_url:'https://cms.higgsfield.ai/higgsfield-multiplier/video-explore/v2/'+p.id,likes:v.publication?.likes_count??p.likes_count,views:v.publication?.views_count??p.views_count,metric_scope:'higgsfield_publication',title_source:'original',selection_note:'Top 3.2% of 500 trending catalog items meeting views>=1000 and likes>=100.'}];
  }).sort((a,b)=>b.likes-a.likes);
  fs.writeFileSync(path.join(base,'..','genjutsu-candidates.json'),JSON.stringify(selected,null,2));
  console.log('genjutsu candidates',selected.length, selected.map(p=>[p.title,p.likes,p.views]));
}
if(mode==='shorts') {
  const items=fs.readdirSync(path.join(base,'shorts-details')).filter(n=>n.endsWith('.json')).map(n=>JSON.parse(fs.readFileSync(path.join(base,'shorts-details',n),'utf8')));
  const selected=items.filter(p=>p.prompt&&p.generated_video_media?.url&&p.views>=100000&&p.likes>=1000).map(p=>({id:p.id,title:p.title,kind:'video',prompt:p.prompt,input_references:[{url:p.video_media.url,role:'reference_video'},...(p.character_media?.url?[{url:p.character_media.url,role:'character_image'}]:[])],output_url:p.generated_video_media.url,source_url:'https://higgsfield.ai/shorts-studio',likes:p.likes,views:p.views,metric_scope:'reference_social_video',title_source:'original',reference_source_url:p.source_url,detail_api_url:'https://fnf-api-gw.higgsfield.ai/fnf-cms-api/ai-reels-presets/'+p.slug,script:p.script})).sort((a,b)=>b.likes-a.likes);
  fs.writeFileSync(path.join(base,'..','shorts-selected.json'),JSON.stringify(selected,null,2));
  console.log('selected',selected.length);
}
if(mode==='genjutsu') {
  let cursor=1;
  const seen=new Set(), items=[];
  for(let page=1;page<=25&&cursor;page++) {
    const url=new URL('https://cms.higgsfield.ai/higgsfield-multiplier/video-explore/v2');
    for(const [k,v] of Object.entries({lang:'en',source:'community',size:20,cursor,sort:'trending',view:'v2'}))url.searchParams.set(k,v);
    const out=path.join(base,`genjutsu-page-${page}.json`);
    execFileSync('curl.exe',['-L','-s','--retry','2',url.toString(),'-o',out]);
    const doc=JSON.parse(fs.readFileSync(out,'utf8'));
    let added=0;
    for(const item of doc.items||[])if(!seen.has(item.id)){seen.add(item.id);items.push(item);added++;}
    cursor=doc.cursor;
    console.log(JSON.stringify({page,added,total:items.length,more:!!cursor,top:items.map(x=>({title:x.title,views:x.views_count,likes:x.likes_count})).sort((a,b)=>(b.likes||0)-(a.likes||0)).slice(0,3)}));
    fs.writeFileSync(path.join(base,'genjutsu-all.json'),JSON.stringify(items,null,2));
    if(!added) break;
  }
}
