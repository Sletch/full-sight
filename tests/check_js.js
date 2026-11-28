// Parses every dashboard script (a syntax check - nothing runs). Usage: node tests/check_js.js
const fs = require('fs'), path = require('path'), vm = require('vm');
const dir = path.join(__dirname, '..', 'web', 'js');
let n = 0;
for (const f of fs.readdirSync(dir).filter(f => f.endsWith('.js'))) {
  try { new vm.Script(fs.readFileSync(path.join(dir, f), 'utf8'), { filename: f }); n++; } catch (e) { console.log('FAIL', f, e.message); process.exitCode = 1; }
}
console.log(`parsed ${n} dashboard scripts`);
