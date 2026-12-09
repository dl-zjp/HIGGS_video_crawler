const fs = require('fs');
for (const f of process.argv.slice(2)) {
  const s = fs.readFileSync(f, 'utf8');
  console.log(f, s.length);
  for (const word of ['Input reference', 'views', 'likes', 'prompt', '$_TSR.router', 'motion-']) {
    let n = s.indexOf(word);
    console.log(word, n, s.slice(Math.max(0, n - 100), n + 500));
  }
  console.log([...s.matchAll(/(?:src|href)="([^"]+\.js)"/g)].map(m => m[1]).slice(-20));
}
