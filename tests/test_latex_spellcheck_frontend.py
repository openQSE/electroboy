"""Behavioral tests for the LaTeX spell-check overlay."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_overlay_checks_current_text_and_ignores_stale_results():
    source = Path(__file__).resolve().parents[1] / "src/electroboy/modules/assets/latex-spellcheck.js"
    script = r'''
const assert = require("assert"), fs = require("fs"), vm = require("vm");
const timers = new Map(); let next = 0;
function element() { return {style:{},children:[],append(...items){this.children.push(...items)},
  replaceChildren(){this.children=[]},setAttribute(){},
  getClientRects(){return [{left:20,right:90,top:10,bottom:25}]}}; }
const events = {}, source = {value:"a mispelled word",disabled:false,clientWidth:300,clientHeight:200,
  scrollLeft:0,scrollTop:0,addEventListener:(name,fn)=>events[name]=fn,removeEventListener:()=>{}};
const document = {createElement:element,createTextNode:text=>({textContent:text})};
let pending = [], notices = [];
const context = {document,window:{},getComputedStyle:()=>({}),
  setTimeout:fn=>{timers.set(++next,fn);return next},clearTimeout:id=>timers.delete(id)};
vm.runInNewContext(fs.readFileSync(process.argv[1],"utf8"),context);
const checker=context.window.ElectroBoyLatexSpellcheck.create({source,
  request:text=>new Promise(resolve=>pending.push({text,resolve})),report:value=>notices.push(value)});
const content=checker.host.children[0].children[0];
async function start(){const [id,fn]=[...timers][0];timers.delete(id);return fn()}
(async()=>{
  checker.schedule(); const old=start();
  source.value="a corrected word"; events.input();
  pending[0].resolve({misspellings:[{start:2,end:11}]}); await old;
  assert.ok(!content.children.some(item=>item.className==="latex-spelling-error"));
  source.value="a mispelled word"; events.input(); const current=start();
  pending[1].resolve({misspellings:[{start:2,end:11,suggestions:["misspelled"]}]}); await current;
  assert.equal(content.children[1].className,"latex-spelling-error");
  assert.equal(content.children[1].textContent,"mispelled");
  assert.equal(checker.atPoint(30,15).suggestions[0],"misspelled");
  assert.equal(checker.atPoint(100,15),null);
  assert.equal(source.value,"a mispelled word");
  source.scrollTop=40; events.scroll(); assert.equal(content.style.transform,"translate(0px, -40px)");
  checker.dispose(); assert.equal(timers.size,0);
})().catch(error=>{console.error(error);process.exitCode=1});
'''
    result = subprocess.run([shutil.which("node"), "-e", script, str(source)],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
