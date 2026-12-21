// Exercise the embedded filter handlers with a minimal, in-memory test fixture.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const src = fs.readFileSync('agent_file_check/html_report.py', 'utf8');
const script = src.match(/_JS = r"""([\s\S]*?)"""/)[1];
function control(filter) {
  return {dataset:{filter}, value:'', setAttribute(k, v) { this[k] = v; },
    addEventListener(k, cb) { this[k] = cb; }, focus(){this.focused = true;}};
}
const buttons = ['all','error','warning','info'].map(control);
const rows = [
  {dataset:{level:'error'},textContent:'AC201 Missing path AGENTS.md'},
  {dataset:{level:'warning'},textContent:'AC102 Python CLAUDE.md'},
];
const ids = {tools:{querySelectorAll:()=>buttons}, count:{}, search:control(), reset:control(), empty:{}};
const document = {getElementById:id=>ids[id], querySelectorAll:()=>rows};
vm.runInNewContext(script, {document}, {timeout:1000});
assert.equal(ids.count.textContent, '2 of 2 results');
buttons[2].click();
assert.deepEqual(rows.map(x=>x.hidden), [true,false]);
ids.search.value='AC201';
ids.search.input();
assert.equal(ids.empty.hidden, false);
buttons[0].click();
assert.deepEqual(rows.map(x=>x.hidden), [false,true]);
ids.search.value='  CLAUDE  python ';
ids.search.input();
assert.deepEqual(rows.map(x=>x.hidden), [true,false]);
ids.reset.click();
assert.equal(buttons[0]['aria-pressed'], 'true');
assert.equal(ids.search.focused, true);
assert.equal(ids.count.textContent, '2 of 2 results');
console.log('Search, severity, empty and reset checks passed.');
