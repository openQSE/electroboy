"""Behavioral tests for the LaTeX PDF rendering adapter."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is required")
def test_pdf_text_layer_and_navigation():
    module = Path(__file__).resolve().parents[1] / "src/electroboy/modules/assets/latex-pdf.mjs"
    script = r'''
const assert = require("assert");
const {pathToFileURL} = require("url");
(async () => {
  const renderer = await import(pathToFileURL(process.argv[1]));
  function element(tag) {
    return {tag, children:[], dataset:{}, style:{setProperty(k,v){this[k]=v}},
      append(...items){this.children.push(...items)},
      addEventListener(type, fn){this[type]=fn},
      getBoundingClientRect(){return {left:0,right:200,top:0,width:200,height:400}},
      getContext(){return {}}, scrollIntoView(){throw Error("must not scroll the workspace")}, remove(){}};
  }
  global.document={createElement:element};
  const container=element("container");
  container.scrollTop=200; container.scrollLeft=0;
  container.replaceChildren=function(){this.children=[]};
  container.querySelector=function(){return this.children[0]};
  const viewport={width:200,height:400,scale:2,
    convertToPdfPoint:(x,y)=>[x/2,200-y/2],
    convertToViewportPoint:(x,y)=>[x*2,(200-y)*2]};
  const page={view:[0,0,100,200],getViewport:()=>viewport,
    streamTextContent:()=>({}),render:()=>({promise:Promise.resolve()})};
  let textRendered=false, click;
  class TextLayer { constructor(options){assert.equal(options.viewport,viewport); this.options=options}
    async render(){textRendered=true;this.options.container.append(element("span"))} }
  await renderer.renderPages({pdf:{numPages:1,getPage:async()=>page},pdfjs:{TextLayer},
    container,scale:2,isCurrent:()=>true,onDoubleClick:(...args)=>click=args});
  assert.ok(textRendered); const wrapper=container.children[0];
  assert.equal(wrapper.children[1].className,"latex-pdf-text-layer");
  wrapper.dblclick({clientX:40,clientY:60});
  assert.deepEqual(click,[1,20,30]);
  renderer.revealLocation(container,{page:1,x:20,y:30});
  const marker=wrapper.children[2]; assert.equal(marker.style.left,"40px");
  assert.equal(marker.style.top,"60px"); assert.equal(container.scrollTop,0);
})().catch(error=>{console.error(error);process.exitCode=1});
'''
    result = subprocess.run([shutil.which("node"), "-e", script, str(module)],
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
