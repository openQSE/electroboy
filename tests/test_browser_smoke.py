from __future__ import annotations

import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from electroboy.modules.creative_workspace import render_corkboard_html
from electroboy.modules.editable_mind_map_workspace import (
    render_editable_mind_map_html,
)
from electroboy.modules.mind_map_documents import empty_mind_map, normalize_mind_map
from electroboy.modules.mind_map_workspace import render_mind_map_html
from electroboy.service import create_server
from electroboy.service.workflow_config import WorkflowConfig, save_workflow_config

def read_service_tools():
    return (Path(__file__).resolve().parents[1] /
            "src/electroboy/assets/service/js/core/pane-tools.js").read_text() + "\n"


CHROME = shutil.which("google-chrome") or shutil.which("chromium")
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_popout_keeps_single_pane_selector_and_preserves_split_behavior() -> None:
    asset = Path(__file__).resolve().parents[1] / "src/electroboy/assets/service/js/core/runtime.js"
    script = r"""
const source = require('fs').readFileSync(process.argv[1], 'utf8');
const start = source.indexOf('    function setPanePoppedOut(');
const end = source.indexOf('    function applySidePaneVisibility()', start);
if (start < 0 || end < 0) throw Error('pop-out handler missing');
const test = new Function(`
  let leaves = [{id:'one', kind:'scratch'}];
  const replacedPoppedPaneLeafIds = new Set(), poppedPaneLeafIds = new Set();
  function workflowPanePopoutMode() { return 'detach'; }
  function paneLayoutLeaves() { return leaves; }
  function paneLayoutLeafById(id) { return leaves.find(leaf => leaf.id === id); }
  function changePaneLayoutKind(id, kind) { paneLayoutLeafById(id).kind = kind; }
  function scheduleFitTerminal() {}
  function refreshPaneLayoutVisibility() {}
  ${source.slice(start, end)}
  setPanePoppedOut('scratch', true, 'one');
  if (leaves[0].kind !== 'empty' || poppedPaneLeafIds.has('one')) throw Error('single pane selector hidden');
  setPanePoppedOut('scratch', false, 'one');
  if (leaves[0].kind !== 'scratch') throw Error('empty pane not restored');
  setPanePoppedOut('scratch', true, 'one');
  leaves[0].kind = 'agent';
  setPanePoppedOut('scratch', false, 'one');
  if (leaves[0].kind !== 'agent') throw Error('new selection was overwritten');
  leaves = [{id:'one', kind:'scratch'}, {id:'two', kind:'agent'}];
  setPanePoppedOut('scratch', true, 'one');
  if (leaves[0].kind !== 'scratch' || !poppedPaneLeafIds.has('one')) throw Error('split detach changed');
  setPanePoppedOut('scratch', false, 'one');
  if (poppedPaneLeafIds.has('one') || leaves[0].kind !== 'scratch') throw Error('split restore failed');
`);
test();
"""
    completed = subprocess.run(
        [str(NODE), "-e", script, str(asset)], capture_output=True, text=True,
        timeout=10, check=False,
    )
    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_workspace_agent_selector_changes_only_active_workspace() -> None:
    asset = Path(__file__).resolve().parents[1] / "src/electroboy/modules/assets/agent-backend.js"
    script = r"""
let module, tick, change, active = 'one';
const values = {one: 'codex-fixture-alpha', two: 'opencode'};
const select = {
  value: '', disabled: false,
  closest: () => ({hidden: true}),
  replaceChildren(...options) { this.options = options; },
  addEventListener(name, callback) { if (name === 'change') change = callback; },
};
const status = {textContent: ''};
global.document = {
  getElementById(id) { return id === 'agentBackend' ? select : status; },
  createElement() { return {}; },
};
global.window = {
  ElectroBoyFrontend: {registerModule(value) { module = value; }},
  addEventListener() {},
};
global.setInterval = (fn) => { tick = fn; return 1; };
global.fetch = async (url, options) => {
  const workspace = new URL('http://example' + url).searchParams.get('workspace_id');
  if (options.method === 'POST') values[workspace] = JSON.parse(options.body).backend;
  return {ok: true, json: async () => ({
    backend: values[workspace], backends: ['codex-fixture-alpha', 'codex-fixture-beta', 'opencode'],
    availability: {},
  })};
};
require(process.argv[1]);
const runtime = {
  getState: () => ({contextId: active}),
  http: {contextUrl: path => `${path}?workspace_id=${active}`},
  notifications: {appendOutput(text) { throw new Error(text); }},
};
(async () => {
  module.mount(runtime);
  await new Promise(resolve => setImmediate(resolve));
  if (select.value !== 'codex-fixture-alpha') throw Error('initial workspace default');
  select.value = 'codex-fixture-beta';
  await change();
  if (values.one !== 'codex-fixture-beta' || values.two !== 'opencode') throw Error('isolation');
  active = 'two';
  await tick();
  if (select.value !== 'opencode') throw Error('workspace switch');
  values.two = 'codex-fixture-alpha';
  await tick();
  if (select.value !== 'codex-fixture-alpha') throw Error('other connection change');
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
    completed = subprocess.run(
        [str(NODE), "-e", script, str(asset)], capture_output=True, text=True,
        timeout=10, check=False,
    )
    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_corkboard_activity_populates_progress_without_opening_pane() -> None:
    asset = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/modules/assets/progress.js"
    )
    script = r"""
let contribution = null;
const children = [];
const output = {
  scrollHeight: 0,
  scrollTop: 0,
  appendChild(child) {
    children.push(child);
    this.scrollHeight = children.length;
  },
  replaceChildren() {
    children.length = 0;
  },
};
let paneOpenCalls = 0;
global.document = {
  createElement() {
    return { textContent: "", className: "" };
  },
};
global.window = {
  addEventListener() {},
  ElectroBoyFrontend: {
    registerModule(value) {
      contribution = value;
    },
  },
};
require(process.argv[1]);
const runtime = {
  elements: {
    progressOutput: output,
    exportProgressOutput: { addEventListener() {} },
  },
  terminals: {
    reset() { return false; },
    formatMessage(text) { return text; },
    options() { return {}; },
    applyFontSize() {},
  },
  layout: {
    showProgressPane() { paneOpenCalls += 1; },
  },
  sharedPanes: {
    connect() { return { close() {}, publish() {} }; },
  },
  downloads: {},
  http: {},
  notifications: { appendOutput() {} },
};
contribution.mount(runtime);
contribution.actions.renderBackgroundTask(runtime, {
  job_id: "job-1",
  title: "Story scenes",
  activities: [
    { id: 1, timestamp: "2026-09-05T12:00:00Z", text: "AI is analyzing." },
  ],
});
contribution.actions.renderBackgroundTask(runtime, {
  job_id: "job-1",
  title: "Story scenes",
  activities: [
    { id: 1, timestamp: "2026-09-05T12:00:00Z", text: "AI is analyzing." },
    { id: 2, timestamp: "2026-09-05T12:00:05Z", text: "Still analyzing." },
  ],
});
if (paneOpenCalls !== 0) throw new Error("background task opened the Progress pane");
if (children.length !== 3) throw new Error(`unexpected line count: ${children.length}`);
if (!children[0].textContent.includes("Story scenes")) throw new Error("missing title");
if (!children[2].textContent.includes("Still analyzing")) {
  throw new Error("missing update");
}
"""

    completed = subprocess.run(
        [str(NODE), "-e", script, str(asset)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


def browser_dom(server: object, profile: Path) -> subprocess.CompletedProcess[str]:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        return subprocess.run(
            [
                str(CHROME),
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                f"--user-data-dir={profile}",
                "--virtual-time-budget=4000",
                "--dump-dom",
                f"http://127.0.0.1:{port}/",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=30,
            check=False,
        )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


def browser_file_dom(page: str, root: Path) -> subprocess.CompletedProcess[str]:
    page_path = root / "corkboard.html"
    page_path.write_text(page, encoding="utf-8")
    return subprocess.run(
        [
            str(CHROME),
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            f"--user-data-dir={root / 'chrome-profile'}",
            "--virtual-time-budget=1000",
            "--dump-dom",
            page_path.as_uri(),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_latex_folder_chevron_expands_and_collapses(tmp_path: Path) -> None:
    asset = (Path(__file__).resolve().parents[1] /
             "src/electroboy/modules/assets/latex.js").read_text()
    asset = (Path(__file__).resolve().parents[1] /
             "src/electroboy/modules/assets/latex-spellcheck.js").read_text() + "\n" + asset
    pane_tools = (Path(__file__).resolve().parents[1] /
                  "src/electroboy/assets/service/js/core/pane-tools.js").read_text()
    latex_css = (Path(__file__).resolve().parents[1] /
                 "src/electroboy/modules/assets/latex.css").read_text()
    page = """<!doctype html><html><head><style>* {box-sizing:border-box}
    #host {width:800px;height:700px} """ + latex_css + """</style></head>
    <body><div id="toolbar"></div><div id="host"></div><script>
window.ElectroBoyFrontend = {registerModule() {}};
window.open = () => {
  const picker = {location: {replace(url) {
    const channel = new URL(url, location.href).searchParams.get('selection_channel');
    setTimeout(() => window.dispatchEvent(Object.assign(new Event('message'), {
      origin:location.origin, source:picker,
      data:{type:'electroboy-file-browser-select', path:'/project', selection_channel:channel},
    })), 0);
  }}};
  return picker;
};
let latexDiagnostics = [];
window.fetch = async (_url, options) => {
  if (_url === "/api/project") return {ok:true, json:async () => ({active_project_root:"/project"})};
  const body = JSON.parse(options.body);
  let payload = {};
  if (body.action === 'check') payload = {tools: {}};
  if (body.action === 'open') payload = {root:'/project', candidates:['main.tex']};
  if (body.action === 'read') payload = {text:'Hello world', revision:'rev', encoding:'utf-8', line_ending:'\\n'};
  if (body.action === 'save') payload = {revision:'new-rev'};
  if (body.action === 'compile') payload = {ok:false, log:'Compiler error details', diagnostics:latexDiagnostics};
  if (body.action === 'list') payload = {entries: body.path
    ? [{name:'intro.tex', path:'chapters/intro.tex', directory:false}]
    : [{name:'chapters', path:'chapters', directory:true},
       {name:'main.tex', path:'main.tex', directory:false}]};
  return {ok:true, json:async () => payload};
};
</script><script>""" + pane_tools + """</script><script>""" + asset + """</script><script>
const pause = () => new Promise(resolve => setTimeout(resolve, 30));
(async () => {
  const outer = document.createElement('div');
  const outerShelf = document.createElement('aside');
  const outerContent = document.createElement('div');
  const outerToggle = document.createElement('button');
  const outerClose = document.createElement('button');
  const outerResize = document.createElement('div');
  outer.append(outerToggle, outerShelf);
  outerShelf.append(outerResize, outerClose, outerContent);
  document.body.append(outer);
  window.ElectroBoyPaneTools.create({host:outer, shelf:outerShelf,
    content:outerContent, toggleButton:outerToggle, closeButton:outerClose,
    resizeHandle:outerResize});
  let popped = false;
  window.ElectroBoyLatexPane.mount({host:document.querySelector('#host'), contextUrl:p=>p,
    toolbarHost:document.querySelector('#toolbar'), canPop:true, popOut:()=>{popped = true;}});
  document.querySelector('.latex-open-project').click();
  await pause(); await pause();
  let toggle = document.querySelector('.latex-tree-disclosure');
  if (!toggle || toggle.getAttribute('aria-expanded') !== 'false') throw Error('initial state');
  toggle.click(); await pause(); await pause();
  toggle = document.querySelector('.latex-tree-disclosure');
  if (toggle.getAttribute('aria-expanded') !== 'true' ||
      !document.querySelector('[aria-label="intro.tex"]')) throw Error('expand failed');
  toggle.click(); await pause(); await pause();
  toggle = document.querySelector('.latex-tree-disclosure');
  if (toggle.getAttribute('aria-expanded') !== 'false' ||
      document.querySelector('[aria-label="intro.tex"]')) throw Error('collapse failed');
  document.querySelector('[aria-label="chapters"]').click(); await pause(); await pause();
  if (!document.querySelector('[aria-label="intro.tex"]')) throw Error('folder name failed');
  const tab = document.querySelector('.latex-editor-body .pane-tools-toggle');
  const shelf = document.querySelector('.latex-editor-body .pane-tools-shelf');
  if (!tab || !shelf || !shelf.hidden) throw Error('tools initial state');
  tab.click(); await pause();
  if (shelf.hidden || tab.getAttribute('aria-expanded') !== 'true' ||
      !shelf.querySelector('[data-tool-section="find"]')) throw Error('tools open failed');
  const pdfTab = document.querySelector('.latex-pdf-body .pane-tools-toggle');
  const pdfShelf = document.querySelector('.latex-pdf-body .pane-tools-shelf');
  if (!pdfTab || !pdfShelf || !pdfShelf.hidden) throw Error('PDF tools initial state');
  if (getComputedStyle(document.querySelector('.latex-pdf-pages')).backgroundColor === 'rgb(85, 85, 85)') throw Error('PDF theme not applied');
  pdfTab.click(); await pause();
  if (pdfShelf.hidden || shelf.hidden || !pdfShelf.querySelector('.latex-pdf-download')) throw Error('PDF tools open failed');
  pdfShelf.querySelector('[aria-label="Zoom PDF in"]').click(); await pause();
  if (pdfShelf.querySelector('.pane-tool-zoom-level').textContent !== '140%') throw Error('PDF zoom failed');
  pdfShelf.querySelector('[aria-label="Close PDF tools"]').click();
  if (!pdfShelf.hidden || shelf.hidden) throw Error('PDF tools close affected editor');
  pdfTab.dispatchEvent(new KeyboardEvent('keydown', {key:'n', bubbles:true, cancelable:true}));
  if (pdfShelf.hidden || shelf.hidden) throw Error('PDF tools shortcut failed');
  pdfShelf.querySelector('[aria-label="Close PDF tools"]').click();
  shelf.querySelector('[aria-label="Close editor tools"]').click();
  if (!shelf.hidden) throw Error('tools close failed');
  window.dispatchEvent(new KeyboardEvent('keydown', {key:'n', bubbles:true}));
  if (shelf.hidden) throw Error('tools shortcut failed');
  shelf.querySelector('[aria-label="Close editor tools"]').click();
  document.querySelector('[aria-label="main.tex"]').click(); await pause(); await pause();
  const source = document.querySelector('.latex-source');
  if (document.querySelector('.latex-editor-pane > .latex-status:not([role])').textContent !== '') throw Error('redundant opened status');
  const originalText = source.value;
  source.value = 'x'.repeat(4000);
  if (source.wrap !== 'soft' || source.scrollWidth > source.clientWidth || source.scrollHeight <= source.clientHeight || source.value.includes('\\n')) throw Error('soft wrap failed');
  source.value = originalText;
  source.dispatchEvent(new KeyboardEvent('keydown', {key:'f', ctrlKey:true, bubbles:true, cancelable:true}));
  if (shelf.hidden || document.activeElement !== shelf.querySelector('input[type="search"]')) throw Error('find shortcut failed');
  const search = shelf.querySelector('input[type="search"]');
  search.value = 'Hello';
  shelf.querySelector('[aria-label="Next match"]').click(); await pause();
  if (source.value.slice(source.selectionStart, source.selectionEnd) !== 'Hello') throw Error('find failed');
  shelf.querySelector('input[placeholder="Replace with"]').value = 'Greetings';
  [...shelf.querySelectorAll('button')].find(button => button.textContent === 'Replace').click(); await pause();
  if (source.value !== 'Greetings world') throw Error('replace failed');
  shelf.querySelector('[aria-label="Increase font size"]').click(); await pause();
  if (source.style.fontSize !== '15px') throw Error('font control failed');
  const output = document.querySelector('.latex-output-panel');
  let outputToggle = document.querySelector('.latex-output-toggle');
  if (!output.hidden || outputToggle.getAttribute('aria-expanded') !== 'false') throw Error('output initial state');
  outputToggle.click();
  if (output.hidden) throw Error('output expansion failed');
  const resize = document.querySelector('.latex-output-resize');
  const beforeHeight = parseInt(output.style.height, 10);
  resize.dispatchEvent(new KeyboardEvent('keydown', {key:'ArrowUp', bubbles:true, cancelable:true}));
  if (parseInt(output.style.height, 10) <= beforeHeight) throw Error('output resize failed');
  outputToggle.click();
  if (!output.hidden) throw Error('output collapse failed');
  [...document.querySelectorAll('button')].find(button => button.textContent === 'Compile').click();
  await pause(); await pause();
  if (output.hidden || !output.textContent.includes('Compiler error details')) throw Error('failed build output hidden');
  outputToggle.click(); outputToggle.click();
  if (output.hidden || !output.textContent.includes('Compiler error details')) throw Error('output not retained');
  const longSource = '% ' + 'longword '.repeat(1200) + '\\n\\\\badcommand\\n';
  source.value = longSource;
  source.dispatchEvent(new Event('input', {bubbles:true}));
  latexDiagnostics = [{path:'main.tex', line:2, message:'Undefined control sequence'}];
  [...document.querySelectorAll('button')].find(button => button.textContent === 'Compile').click();
  await pause(); await pause();
  if (source.value !== longSource || source.value.slice(source.selectionStart, source.selectionEnd) !== '\\\\badcommand' || source.scrollTop < source.clientHeight) throw Error('wrapped diagnostic navigation failed');
  const popButton = document.querySelector('#toolbar [aria-label="Pop out LaTeX"]');
  source.value += ' unsaved';
  window.confirm = () => false;
  popButton.click(); await pause();
  if (popped || source.value !== longSource + ' unsaved') throw Error('cancelled pop-out lost edits');
  window.confirm = () => true;
  popButton.click();
  await pause(); await pause();
  const target = JSON.parse(sessionStorage.getItem('electroboy.latex.popout'));
  if (!popped || target.root !== '/project' || target.path !== 'main.tex') throw Error('pop-out handoff failed');
  const poppedHost = document.createElement('div');
  document.body.append(poppedHost);
  window.ElectroBoyLatexPane.mount({host:poppedHost, contextUrl:p=>p, restorePoppedFile:true});
  await pause(); await pause(); await pause();
  if (poppedHost.querySelector('.latex-source').value !== 'Hello world' ||
      !poppedHost.querySelector('.latex-editor-toolbar').textContent.includes('main.tex')) throw Error('pop-out file restore failed');
  document.body.dataset.result = 'passed';
})().catch(error => {document.body.dataset.result = error.message;});
</script></body></html>"""
    completed = browser_file_dom(page, tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert 'data-result="passed"' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_agent_context_tools_selection_and_info(tmp_path: Path) -> None:
    asset = (Path(__file__).resolve().parents[1] /
             "src/electroboy/modules/assets/agent-pane-tools.js").read_text()
    asset = read_service_tools() + asset
    page = """<!doctype html><html><body><div id="tools"></div><script>
let launched = null, workspace = 'workspace-one', current = {session_id:'one', name:'Writer', status:'running',
  metadata:{provider:'codex',provider_binary:'codex-fixture-alpha',
    provider_executable:'/bin/codex-fixture-alpha',provider_session_id:'provider-one'}};
const controller = {addSection: () => {
  const section = document.createElement('section');
  document.getElementById('tools').append(section); return section;
}, setEnabled: () => {}};
</script><script>""" + asset + """</script><script>
window.ElectroBoyAgentPaneTools.mount({
 controller,
 getWorkspaceId: () => workspace,
 getTarget: () => ({projectRoot:'/project', canStart:true}),
 getSession: () => current,
 getSessions: () => [],
 loadAgentConfig: async () => ({backend:workspace === 'workspace-one' ? 'codex-fixture-alpha' : 'codex-fixture-beta',
   backends:['codex-fixture-alpha','codex-fixture-beta','opencode'], availability:{}}),
 loadAgentSessions: async () => [
   {name:'Writer',session_id:'one',status:'running',provider:'codex',provider_binary:'codex-fixture-alpha'},
   {name:'Past',session_id:'three',status:'completed',provider:'codex',provider_binary:'codex-fixture-alpha'},
   {name:'Other',session_id:'two',status:'completed',provider:'opencode',provider_binary:'opencode'}],
 actions: {start: (_session, _target, choice) => { launched = choice.agentBinary; }},
});
(async () => {
  const menu = document.querySelector('.pane-tool-agent-session-menu');
  menu.open = true; menu.dispatchEvent(new Event('toggle'));
  await new Promise(resolve => setTimeout(resolve, 10));
  const select = menu.querySelector('select');
  const defaultCorrect = select.value === 'codex-fixture-alpha';
  select.value = 'opencode'; select.dispatchEvent(new Event('change'));
  [...menu.querySelectorAll('button')].find(b => b.textContent === 'Start agent').click();
  [...menu.querySelectorAll('button')].find(b => b.textContent === 'Info').click();
  await new Promise(resolve => setTimeout(resolve, 10));
  const info = document.querySelector('dialog');
  const infoCorrect = defaultCorrect && launched === 'opencode'
    && info.textContent.includes('/bin/codex-fixture-alpha')
    && info.textContent.includes('Writer') && info.textContent.includes('Past')
    && !info.textContent.includes('Other');
  info.querySelector('button').click(); current = null;
  [...menu.querySelectorAll('button')].find(b => b.textContent === 'Info').click();
  await new Promise(resolve => setTimeout(resolve, 10));
  const emptyCorrect = document.querySelector('dialog').textContent.includes('No agent session selected');
  document.querySelector('dialog').querySelector('button').click();
  workspace = 'workspace-two'; menu.dispatchEvent(new Event('toggle'));
  await new Promise(resolve => setTimeout(resolve, 10));
  const switchedCorrect = select.value === 'codex-fixture-beta';
  const result = document.createElement('div'); result.id = 'agentToolsProbe';
  result.dataset.result = String(infoCorrect && emptyCorrect && switchedCorrect);
  document.body.append(result);
})();
</script></body></html>"""
    completed = browser_file_dom(page, tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="agentToolsProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_agent_launch_selector_uses_override_without_changing_default(tmp_path: Path) -> None:
    asset = (Path(__file__).resolve().parents[1] /
             "src/electroboy/modules/assets/agent-pane-tools.js").read_text()
    page = """<!doctype html><html><body><dialog id="launch"><form>
<fieldset><legend>Session</legend></fieldset></form></dialog><script>
let chosen = '', calls = 0;
window.fetch = async () => { calls++; return {ok:true, json:async () => ({
 backend:'codex-fixture-alpha', backends:['codex-fixture-alpha','opencode'], availability:{}
})}; };
</script><script>""" + asset + """</script><script>
(async () => {
 const dialog = document.getElementById('launch');
 const select = await window.ElectroBoyAgentPaneTools.configureAgentChoice(
   dialog, path => path, 'opencode', value => { chosen = value; });
 const initial = select.value;
 select.value = 'codex-fixture-alpha'; select.dispatchEvent(new Event('change'));
 const result = document.createElement('div'); result.id = 'agentChoiceProbe';
 result.dataset.result = String(initial === 'opencode' && chosen === 'codex-fixture-alpha' && calls === 1);
 document.body.append(result);
})();
</script></body></html>"""
    completed = browser_file_dom(page, tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="agentChoiceProbe" data-result="true"></div>' in completed.stdout


def browser_page_dom(page: str, profile: Path) -> subprocess.CompletedProcess[str]:
    body = page.encode("utf-8")

    class PageHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), PageHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        return subprocess.run(
            [
                str(CHROME),
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                f"--user-data-dir={profile}",
                "--virtual-time-budget=1000",
                "--dump-dom",
                f"http://127.0.0.1:{server.server_address[1]}/",
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_split_resize_skips_hidden_collinear_sibling() -> None:
    asset = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/assets/service/js/core/split-resize.js"
    )
    script = r"""
global.window = global;
require(process.argv[1]);

const agent = { type: "leaf", id: "agent" };
const ide = { type: "leaf", id: "ide" };
const shell = { type: "leaf", id: "shell" };
const inner = {
  type: "split",
  id: "inner",
  direction: "row",
  ratio: 0.16,
  first: agent,
  second: ide,
};
const root = {
  type: "split",
  id: "root",
  direction: "row",
  ratio: 0.1874505794558798,
  first: inner,
  second: shell,
};
const widths = new Map([
  ["root", 2026],
  ["inner", 2026],
]);
const elementForNode = (node) => ({
  id: node.id,
  getBoundingClientRect() {
    return { width: widths.get(node.id) || 0, height: 600 };
  },
});
const applied = [];
const controller = global.ElectroBoySplitResize.create({
  layout: root,
  node: inner,
  splitElement: elementForNode(inner),
  startX: 600,
  startY: 0,
  elementForNode,
  nodeVisible(node) {
    return node.id !== "shell";
  },
  applyTemplate(element, node) {
    applied.push(node.id);
  },
});

if (!controller) throw new Error("missing resize controller");
if (!controller.update({ clientX: 700, clientY: 0 })) {
  throw new Error("resize update failed");
}
if (applied.includes("root")) {
  throw new Error("hidden sibling ancestor was re-templated");
}
if (!applied.includes("inner")) {
  throw new Error("visible target split was not re-templated");
}
if (root.ratio !== 0.1874505794558798) {
  throw new Error(`root ratio changed: ${root.ratio}`);
}
if (inner.ratio <= 0.16) {
  throw new Error(`inner ratio did not change: ${inner.ratio}`);
}
"""

    completed = subprocess.run(
        [str(NODE), "-e", script, str(asset)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_custom_select_picker_is_ready_on_first_paint(tmp_path: Path) -> None:
    select_styles = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/assets/service/css/selects.css"
    ).read_text(encoding="utf-8")
    select_script = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/assets/service/js/core/select-menu.js"
    ).read_text(encoding="utf-8")
    options = "".join(
        f"<option value='agent-{index}'>Agent {index}</option>"
        for index in range(30)
    )
    page = (
        "<!doctype html><html><head><style>"
        + select_styles
        + "</style></head><body class='pane-service-page'>"
        + "<select id='picker'>"
        + options
        + "</select><script>"
        + select_script
        + "</script><script>"
        + r"""
document.addEventListener("DOMContentLoaded", () => {
  const picker = document.getElementById("picker");
  let changes = 0;
  picker.addEventListener("change", () => { changes += 1; });
  picker.dispatchEvent(new PointerEvent("pointerdown", {
    button: 0,
    bubbles: true,
    cancelable: true,
  }));
  const menu = document.querySelector(".electroboy-select-menu");
  const pickerBackground = getComputedStyle(menu).backgroundColor;
  const optionCount = menu.querySelectorAll(".electroboy-select-option").length;
  menu.scrollTop = 120;
  menu.dispatchEvent(new Event("scroll"));
  const scrollable = menu.scrollTop > 0;
  const stayedOpenWhileScrolling = !menu.hidden;
  menu.querySelector('[data-option-index="1"]').click();
  const dynamic = document.createElement("select");
  dynamic.append(new Option("Dynamically added"));
  document.body.append(dynamic);
  window.setTimeout(() => {
    const result = document.createElement("div");
    result.id = "customSelectProbe";
    result.dataset.enhanced = String(
      picker.classList.contains("electroboy-custom-select"),
    );
    result.dataset.dynamic = String(
      dynamic.classList.contains("electroboy-custom-select"),
    );
    result.dataset.pickerBackground = pickerBackground;
    result.dataset.optionCount = String(optionCount);
    result.dataset.scrollable = String(scrollable);
    result.dataset.stayedOpenWhileScrolling = String(stayedOpenWhileScrolling);
    result.dataset.value = picker.value;
    result.dataset.changes = String(changes);
    result.dataset.closed = String(menu.hidden);
    document.body.append(result);
  }, 0);
});
"""
        + "</script></body></html>"
    )

    completed = browser_page_dom(page, tmp_path / "select-chrome-profile")

    assert completed.returncode == 0, completed.stdout
    assert (
        '<div id="customSelectProbe" data-enhanced="true" data-dynamic="true" '
        'data-picker-background="rgb(21, 27, 41)" data-option-count="30" '
        'data-scrollable="true" data-stayed-open-while-scrolling="true" '
        'data-value="agent-1" data-changes="1" data-closed="true"></div>'
        in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_agent_termination_uses_in_app_confirmation(tmp_path: Path) -> None:
    agent_tools = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/modules/assets/agent-pane-tools.js"
    ).read_text(encoding="utf-8")
    page = (
        "<!doctype html><html><body><div id='tools'></div><script>"
        + read_service_tools()
        + agent_tools
        + "</script><script>"
        + r"""
let terminateCalls = 0;
const tools = document.getElementById("tools");
window.ElectroBoyAgentPaneTools.mount({
  controller: {
    addSection() {
      const section = document.createElement("div");
      tools.append(section);
      return section;
    },
    setEnabled() {},
  },
  getSession: () => ({
    session_id: "session-one",
    name: "Draft helper",
    kind: "creative",
    status: "running",
  }),
  getSessions: () => [],
  displayLabel: (session) => session.name,
  actions: {
    terminate() {
      terminateCalls += 1;
      return true;
    },
  },
});
Array.from(document.querySelectorAll("button")).find(
  (button) => button.textContent === "Terminate agent",
).click();
const dialog = document.querySelector(".agent-terminate-dialog");
const callWasDeferred = terminateCalls === 0;
const sessionName = dialog.querySelector(
  ".agent-focus-session-header p",
).textContent;
dialog.querySelector("form").requestSubmit();
window.setTimeout(() => {
  const result = document.createElement("div");
  result.id = "agentTerminateProbe";
  result.dataset.dialogOpened = String(Boolean(dialog));
  result.dataset.callWasDeferred = String(callWasDeferred);
  result.dataset.sessionName = sessionName;
  result.dataset.confirmed = String(terminateCalls === 1);
  result.dataset.dialogRemoved = String(!dialog.isConnected);
  document.body.append(result);
}, 0);
"""
        + "</script></body></html>"
    )

    completed = browser_page_dom(page, tmp_path / "agent-terminate-chrome-profile")

    assert completed.returncode == 0, completed.stdout
    assert (
        '<div id="agentTerminateProbe" data-dialog-opened="true" '
        'data-call-was-deferred="true" data-session-name="Draft helper" '
        'data-confirmed="true" data-dialog-removed="true"></div>'
        in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_stateful_dom_collapse_preserves_iframe_context(tmp_path: Path) -> None:
    asset = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/assets/service/js/core/stateful-dom.js"
    ).read_text(encoding="utf-8")
    page = f"""
<!doctype html>
<html>
<body>
  <div id="root">
    <div id="split" class="layout-root">
      <div id="closed"></div>
      <div id="divider"></div>
      <div id="survivor"><div id="leaf"></div></div>
    </div>
  </div>
  <script>{asset}</script>
  <script>
    let frameLoads = 0;
    let movePreservedState = false;
    window.frameLoaded = () => {{
      frameLoads += 1;
      if (frameLoads !== 1) return;
      const root = document.getElementById("root");
      const survivor = window.ElectroBoyStatefulDOM.collapseSplit(
        document.getElementById("split"),
        document.getElementById("closed"),
        root,
        "layout-root",
      );
      movePreservedState = survivor === document.getElementById("survivor") &&
        root.firstElementChild === survivor &&
        survivor.classList.contains("layout-root");
      window.setTimeout(() => {{
        const result = document.createElement("div");
        result.id = "statefulMoveProbe";
        result.dataset.preserved = String(movePreservedState);
        result.dataset.loads = String(frameLoads);
        result.dataset.marker = String(
          document.getElementById("frame").contentDocument
            .getElementById("marker").textContent,
        );
        document.body.append(result);
      }}, 100);
    }};
    const frame = document.createElement("iframe");
    frame.id = "frame";
    frame.srcdoc = "<script>parent.frameLoaded()<\\/script>" +
      "<div id='marker'>open-file</div>";
    document.getElementById("leaf").append(frame);
  </script>
</body>
</html>
"""

    completed = browser_page_dom(page, tmp_path / "stateful-chrome-profile")

    assert completed.returncode == 0, completed.stdout
    assert (
        '<div id="statefulMoveProbe" data-preserved="true" data-loads="1" '
        'data-marker="open-file"></div>' in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_pane_workspace_split_and_assign_preserve_file_iframe(tmp_path: Path) -> None:
    asset_root = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/assets/service/js/core"
    )
    stateful_dom = (asset_root / "stateful-dom.js").read_text(encoding="utf-8")
    pane_workspace = (asset_root / "pane-workspace.js").read_text(encoding="utf-8")
    page = (
        "<!doctype html><html><body><div id='root'></div><script>"
        + stateful_dom
        + "</script><script>"
        + pane_workspace
        + r"""
const root = document.getElementById("root");
window.ElectroBoyPaneWorkspace.create({
  root,
  initialKind: "artifact",
  kinds: [
    { id: "artifact", label: "File" },
    { id: "agent", label: "AI Agent" },
  ],
  paneUrl(kind) {
    return `about:blank?${kind}`;
  },
});
window.setTimeout(() => {
  const fileLeaf = root.querySelector('[data-pane-kind="artifact"]');
  const originalFrame = fileLeaf.querySelector("iframe");
  originalFrame.contentDocument.body.dataset.openFile = "chapter-one";
  let reloads = 0;
  originalFrame.addEventListener("load", () => { reloads += 1; });
  fileLeaf.querySelector(".split-right").click();
  const emptySelect = root.querySelector('[data-pane-kind="empty"] select');
  emptySelect.value = "agent";
  emptySelect.dispatchEvent(new Event("change"));
  window.setTimeout(() => {
    const agentLeaf = root.querySelector('[data-pane-kind="agent"]');
    const agentAssigned = Boolean(agentLeaf.querySelector("iframe"));
    agentLeaf.querySelector(".close-pane").click();
    window.setTimeout(() => {
      const survivingFrame = root.querySelector(
        '[data-pane-kind="artifact"] iframe',
      );
      const result = document.createElement("div");
      result.id = "paneWorkspaceProbe";
      result.dataset.sameFrame = String(survivingFrame === originalFrame);
      result.dataset.reloads = String(reloads);
      result.dataset.openFile = String(
        survivingFrame.contentDocument.body.dataset.openFile,
      );
      result.dataset.agentAssigned = String(agentAssigned);
      result.dataset.paneCount = String(
        root.querySelectorAll(".workspace-pane-leaf").length,
      );
      document.body.append(result);
    }, 100);
  }, 100);
}, 100);
"""
        + "</script></body></html>"
    )

    completed = browser_page_dom(page, tmp_path / "workspace-chrome-profile")

    assert completed.returncode == 0, completed.stdout
    assert (
        '<div id="paneWorkspaceProbe" data-same-frame="true" data-reloads="0" '
        'data-open-file="chapter-one" data-agent-assigned="true" '
        'data-pane-count="1"></div>'
        in completed.stdout
    )


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_document_navigation_controller_exposes_link_helpers() -> None:
    asset = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/modules/assets/document-navigation.js"
    )
    script = """
global.window = {
  location: {
    href: "http://127.0.0.1/artifacts/document?path=guide.md",
    origin: "http://127.0.0.1",
  },
};
require(process.argv[1]);
const navigation = window.ElectroBoyDocumentNavigation.create();
for (const name of [
  "destination",
  "entry",
  "frameEntry",
  "location",
  "restoreFrame",
  "target",
]) {
  if (typeof navigation[name] !== "function") {
    throw new Error(`missing navigation helper: ${name}`);
  }
}
const destination = navigation.destination({
  target: { path: "guide.md", label: "Guide" },
  location: { fragment: "install" },
});
if (destination.target.path !== "guide.md") {
  throw new Error("document link destination was not normalized");
}
const external = navigation.destination({
  target: { url: "https://example.com/reference?x=1#intro", label: "Example" },
});
if (
  !external.target.external ||
  external.target.url !== "https://example.com/reference?x=1#intro"
) {
  throw new Error("external link destination was not normalized");
}
if (navigation.target({ url: "mailto:team@example.com" }) !== null) {
  throw new Error("non-http URL target was accepted");
}
navigation.record(destination);
const back = navigation.goBack(external);
if (!back || back.target.path !== "guide.md") {
  throw new Error("document back history entry was not restored");
}
const forward = navigation.goForward(back);
if (!forward || forward.target.url !== "https://example.com/reference?x=1#intro") {
  throw new Error("external forward history entry was not restored");
}
"""

    completed = subprocess.run(
        [str(NODE), "-e", script, str(asset)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_file_preview_position_survives_edit_mode() -> None:
    root = Path(__file__).resolve().parents[1]
    navigation = root / "src/electroboy/modules/assets/document-navigation.js"
    documents = root / "src/electroboy/modules/assets/documents.js"
    pane = root / "src/electroboy/assets/service/pane-window.html"
    script = r'''
const assert = require("assert");
const fs = require("fs");
global.window = {location: {origin: "http://localhost"}};
require(process.argv[1]);
const navigation = window.ElectroBoyDocumentNavigation.create();
const frame = {contentWindow: {
  location: {hash: "#section"}, scrollX: 12, scrollY: 840,
  postMessage(message) { this.restored = message; },
}};
const item = {kind: "document", target: {path: "first.md"}, editing: false};
let saved = true, renders = 0;
const documentNavigation = navigation;
const artifactFrameForItem = () => frame;
const documentNavigationTargetIsExternal = () => false;
const requestArtifactEditorSave = async () => saved;
const appendOutput = () => {};
const renderArtifactPreviewItems = () => { renders += 1; };
const documents = fs.readFileSync(process.argv[2], "utf8");
const docked = documents.slice(documents.indexOf("    async function setArtifactPreviewEditing("),
  documents.indexOf("    function popOutArtifactPreview("));
const pane = fs.readFileSync(process.argv[3], "utf8");
const popped = pane.slice(pane.indexOf("    function setArtifactEditMode("),
  pane.indexOf("    function artifactEventUrl("));
(async () => {
  await eval(docked + `(async () => {
    await setArtifactPreviewEditing(item, true);
    assert.equal(item.previewLocation.scrollY, 840);
    saved = false;
    await setArtifactPreviewEditing(item, false);
    assert.equal(item.editing, true);
    assert.equal(item.previewLocation.scrollY, 840);
    saved = true;
    await setArtifactPreviewEditing(item, false);
    assert.deepEqual(item.navigationLocation,
      {fragment: "section", scrollX: 12, scrollY: 840});
    assert.equal(renders, 2);
  })()`);
  let artifactEditing = false, artifactKind = "document", artifactDocumentPath = "first.md";
  let artifactNavigationTarget = null, artifactPreviewLocation = null, artifactDocumentLocation = null;
  const paneDocumentNavigationTargetIsExternal = () => false;
  const currentPaneDocumentNavigationEntry = () => navigation.frameEntry(frame, {path: artifactDocumentPath});
  const previewArtifactButton = {classList: {toggle() {}}};
  const editArtifactButton = {classList: {toggle() {}}};
  const refreshArtifact = () => {};
  eval(popped + `
    setArtifactEditMode(true);
    assert.equal(artifactPreviewLocation.scrollY, 840);
    frame.contentWindow.scrollY = 20;
    setArtifactEditMode(false);
    assert.deepEqual(artifactDocumentLocation,
      {fragment: "section", scrollX: 12, scrollY: 840});
    navigation.restoreFrame(frame, artifactDocumentPath, artifactDocumentLocation);
    assert.equal(frame.contentWindow.restored.path, "first.md");
    assert.equal(frame.contentWindow.restored.location.scrollY, 840);
  `);
  (() => {
    let artifactVersion = 0, artifactEditing = false, artifactKind = "document";
    let artifactDocumentPath = "first.md", artifactNavigationTarget = null;
    let artifactDocumentLocation = null, loading = false;
    const artifactFrame = {classList: {
      add() { loading = true; }, contains() { return loading; },
    }, removeAttribute() {}};
    const paneDocumentNavigationTargetIsExternal = () => false;
    const currentPaneDocumentNavigationEntry = () => navigation.frameEntry(frame, {path: artifactDocumentPath});
    const artifactUrl = () => "/preview";
    const artifactEditUrl = () => "/edit";
    const refresh = pane.slice(pane.indexOf("    function refreshArtifact("),
      pane.indexOf("    function setArtifactEditMode("));
    eval(refresh + `
      frame.contentWindow.scrollY = 840;
      refreshArtifact(true);
      assert.equal(artifactDocumentLocation.scrollY, 840);
      frame.contentWindow.scrollY = 0;
      refreshArtifact(true);
      assert.equal(artifactDocumentLocation.scrollY, 840);
    `);
  })();
})().catch(error => {console.error(error); process.exitCode = 1;});
'''
    completed = subprocess.run(
        [str(NODE), "-e", script, str(navigation), str(documents), str(pane)],
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_codex_scroll_during_write_and_after_stop() -> None:
    asset = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/assets/service/js/core/terminal-behavior.js"
    )
    script = r"""
const assert = require("node:assert/strict");
class Element extends EventTarget {
  setAttribute() {}
  classList = {add() {}};
  style = {setProperty(name, value) { this[name] = value; }};
  append(bar, notice) { this.bar = bar; this.notice = notice; }
  querySelector() { return new Element(); }
  getBoundingClientRect() { return {height: 200}; }
}
global.document = {createElement: () => new Element()};
global.window = {};
require(process.argv[1]);
const api = window.ElectroBoyTerminalBehavior;
const buffer = {baseY: 10000, viewportY: 10000, cursorY: 19, getLine() {}};
const markers = new Set();
let commit;
const terminal = {
  element: new Element(), buffer: {active: buffer}, rows: 20, cols: 80,
  registerMarker(offset) {
    const point = {line: buffer.baseY + buffer.cursorY + offset,
                   dispose() { markers.delete(this); }};
    markers.add(point);
    return point;
  },
  onSelectionChange() {},
  getSelectionPosition() {},
  scrollToLine(row) { buffer.viewportY = row; },
  write(text, done) {
    commit = () => {
      // Fill the buffer and evict rows before xterm's write callback.
      for (const point of markers) point.line -= Number(text);
      buffer.viewportY = buffer.baseY;
      done();
    };
  },
};
api.install(terminal, {continuous: true});
const root = terminal.element;
assert.equal(root.bar.style["--visible-rows"], 100 * (20 / 10020) + "%");
function wheel(deltaY) {
  const event = Object.assign(new Event("wheel", {cancelable:true}), {deltaY, deltaMode:1});
  root.dispatchEvent(event);
  assert(event.defaultPrevented);
}
function check(row) {
  assert.equal(buffer.viewportY, row);
  assert.equal(Number(root.bar.value), row);
  assert.equal(markers.size, api.viewportLocked(terminal) ? 1 : 0);
}
api.write(terminal, "25");
wheel(-0.5);
wheel(-0.5);
check(9999);
commit();
check(9974);
api.write(terminal, "25");
wheel(-3);
wheel(1);
commit();
check(9947);
wheel(1);
check(9948);
api.fit(terminal, {fit() { buffer.viewportY = 10000; }});
wheel(1);
check(9949);
root.bar.valueAsNumber = 5;
root.bar.dispatchEvent(new Event("input"));
api.write(terminal, "10");
commit();
check(0);
assert.equal(root.notice.hidden, false);
api.followOutput(terminal);
check(10000);
assert(!api.viewportLocked(terminal));
wheel(-10);
api.write(terminal, "1", () => assert.fail("stale callback"));
api.clearWrites(terminal);
commit();
assert.equal(markers.size, 0);
"""
    subprocess.run([str(NODE), "-e", script, str(asset)], check=True)


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_terminal_behavior_locks_user_viewport_during_async_write() -> None:
    asset = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/assets/service/js/core/terminal-behavior.js"
    )
    script = """
global.window = {
  clearTimeout,
  setTimeout,
};
require(process.argv[1]);

function fakeTerminal() {
  const listeners = {};
  const viewportListeners = {};
  const scrollHandlers = [];
  let pendingWrite = null;
  const viewport = {
    addEventListener(name, handler) {
      viewportListeners[name] = handler;
    },
  };
  const terminal = {
    rows: 20,
    buffer: {
      active: {
        baseY: 100,
        cursorY: 0,
        viewportY: 100,
      },
    },
    element: {
      addEventListener(name, handler) {
        listeners[name] = handler;
      },
      querySelector(selector) {
        return selector === ".xterm-viewport" ? viewport : null;
      },
    },
    scrollCalls: [],
    registerMarker(offset) {
      return {
        disposed: false,
        line: terminal.buffer.active.baseY +
          terminal.buffer.active.cursorY +
          offset,
        dispose() {
          this.disposed = true;
        },
      };
    },
    onScroll(handler) {
      scrollHandlers.push(handler);
      return { dispose() {} };
    },
    write(text, callback) {
      pendingWrite = callback;
    },
    scrollToBottom() {
      this.scrollCalls.push(["bottom"]);
      this.buffer.active.viewportY = this.buffer.active.baseY;
    },
    scrollToLine(line) {
      this.scrollCalls.push(["line", line]);
      this.buffer.active.viewportY = line;
    },
    emit(name, event = {}) {
      listeners[name]?.({
        key: "",
        ...event,
      });
    },
    emitScroll(viewportY) {
      this.buffer.active.viewportY = viewportY;
      for (const handler of scrollHandlers) {
        handler(viewportY);
      }
    },
    emitViewportScroll(viewportY) {
      this.buffer.active.viewportY = viewportY;
      viewportListeners.scroll?.({});
    },
    completeWrite() {
      const callback = pendingWrite;
      pendingWrite = null;
      callback();
    },
  };
  return terminal;
}

const behavior = window.ElectroBoyTerminalBehavior;
const terminal = fakeTerminal();
behavior.install(terminal);
let committed = false;
behavior.write(terminal, "streamed output", () => {
  committed = true;
});
terminal.emit("wheel");
terminal.emitScroll(42);
terminal.buffer.active.baseY = 108;
terminal.buffer.active.viewportY = 108;
terminal.completeWrite();

if (!committed) {
  throw new Error("write callback was not committed");
}
if (!terminal.scrollCalls.some((call) => call[0] === "line" && call[1] === 42)) {
  throw new Error("user-selected historical viewport was not restored");
}

const bottomTerminal = fakeTerminal();
bottomTerminal.buffer.active.viewportY = 40;
behavior.install(bottomTerminal);
bottomTerminal.emitScroll(40);
behavior.write(bottomTerminal, "streamed output", () => {});
bottomTerminal.emit("keydown", { key: "End" });
bottomTerminal.buffer.active.baseY = 108;
bottomTerminal.emitScroll(108);
bottomTerminal.completeWrite();
if (
  bottomTerminal.scrollCalls.some((call) => call[0] === "line" && call[1] === 40)
) {
  throw new Error("stale historical viewport was restored after returning bottom");
}

const draggingTerminal = fakeTerminal();
draggingTerminal.buffer.active.cursorY = 19;
behavior.install(draggingTerminal);
behavior.write(draggingTerminal, "streamed output", () => {});
draggingTerminal.emit("pointerdown");
draggingTerminal.emitScroll(42);
draggingTerminal.emit("pointermove", { buttons: 1 });
draggingTerminal.emitScroll(70);
draggingTerminal.emit("pointerup");
draggingTerminal.buffer.active.baseY = 108;
draggingTerminal.buffer.active.viewportY = 108;
draggingTerminal.completeWrite();
const draggingScroll = draggingTerminal.scrollCalls.at(-1);
if (!draggingScroll || draggingScroll[0] !== "line" || draggingScroll[1] !== 70) {
  throw new Error("active scrollbar drag did not preserve its latest viewport");
}

const nearTailScrollTerminal = fakeTerminal();
nearTailScrollTerminal.buffer.active.cursorY = 10;
behavior.install(nearTailScrollTerminal);
behavior.write(nearTailScrollTerminal, "streamed output", () => {});
nearTailScrollTerminal.emit("wheel");
nearTailScrollTerminal.emitScroll(92);
nearTailScrollTerminal.buffer.active.baseY = 108;
nearTailScrollTerminal.buffer.active.viewportY = 108;
nearTailScrollTerminal.completeWrite();
const nearTailScroll = nearTailScrollTerminal.scrollCalls.at(-1);
if (
  !nearTailScroll ||
  nearTailScroll[0] !== "line" ||
  nearTailScroll[1] !== 92
) {
  throw new Error("user scroll near the live tail did not preserve its viewport");
}

const scrollbarTerminal = fakeTerminal();
behavior.install(scrollbarTerminal);
behavior.write(scrollbarTerminal, "streamed output", () => {});
scrollbarTerminal.emitScroll(55);
scrollbarTerminal.buffer.active.baseY = 108;
scrollbarTerminal.buffer.active.viewportY = 108;
scrollbarTerminal.completeWrite();
const scrollbarScroll = scrollbarTerminal.scrollCalls.at(-1);
if (
  !scrollbarScroll ||
  scrollbarScroll[0] !== "line" ||
  scrollbarScroll[1] !== 55
) {
  throw new Error("scrollbar-only user scroll was reset during active output");
}
if (!behavior.viewportLocked(scrollbarTerminal)) {
  throw new Error("scrollbar-only user scroll did not lock the viewport");
}

const lockedScrollbarTerminal = fakeTerminal();
behavior.install(lockedScrollbarTerminal);
behavior.write(lockedScrollbarTerminal, "streamed output", () => {});
lockedScrollbarTerminal.emitScroll(55);
lockedScrollbarTerminal.buffer.active.baseY = 108;
lockedScrollbarTerminal.buffer.active.viewportY = 108;
lockedScrollbarTerminal.emitScroll(108);
lockedScrollbarTerminal.completeWrite();
const lockedScrollbarScroll = lockedScrollbarTerminal.scrollCalls.at(-1);
if (
  !lockedScrollbarScroll ||
  lockedScrollbarScroll[0] !== "line" ||
  lockedScrollbarScroll[1] !== 55
) {
  throw new Error("automatic output scroll replaced a locked user viewport");
}

const viewportScrollTerminal = fakeTerminal();
behavior.install(viewportScrollTerminal);
behavior.write(viewportScrollTerminal, "streamed output", () => {});
viewportScrollTerminal.emitViewportScroll(63);
viewportScrollTerminal.buffer.active.baseY = 108;
viewportScrollTerminal.buffer.active.viewportY = 108;
viewportScrollTerminal.completeWrite();
const viewportScroll = viewportScrollTerminal.scrollCalls.at(-1);
if (
  !viewportScroll ||
  viewportScroll[0] !== "line" ||
  viewportScroll[1] !== 63
) {
  throw new Error("xterm viewport scroll was reset during active output");
}

const visibleTailTerminal = fakeTerminal();
visibleTailTerminal.buffer.active.cursorY = 10;
visibleTailTerminal.buffer.active.viewportY = 92;
behavior.install(visibleTailTerminal);
behavior.write(visibleTailTerminal, "streamed output", () => {});
visibleTailTerminal.buffer.active.baseY = 108;
visibleTailTerminal.buffer.active.viewportY = 100;
visibleTailTerminal.completeWrite();
const visibleTailScroll = visibleTailTerminal.scrollCalls.at(-1);
if (
  !visibleTailScroll ||
  visibleTailScroll[0] !== "line" ||
  visibleTailScroll[1] !== 100
) {
  throw new Error("visible live output did not advance naturally");
}

const followTerminal = fakeTerminal();
followTerminal.buffer.active.cursorY = 19;
followTerminal.buffer.active.viewportY = 42;
behavior.install(followTerminal);
followTerminal.emitScroll(42);
behavior.write(followTerminal, "historical output", () => {});
followTerminal.buffer.active.baseY = 108;
followTerminal.buffer.active.viewportY = 108;
followTerminal.completeWrite();
if (!followTerminal.scrollCalls.some((call) => call[0] === "line" && call[1] === 42)) {
  throw new Error("hidden live output did not preserve the historical viewport");
}
const followCallCount = followTerminal.scrollCalls.length;
behavior.followOutput(followTerminal);
behavior.write(followTerminal, "new prompt output", () => {});
followTerminal.buffer.active.baseY = 116;
followTerminal.buffer.active.viewportY = 116;
followTerminal.completeWrite();
if (
  followTerminal.scrollCalls
    .slice(followCallCount)
    .some((call) => call[0] === "line" && call[1] === 42)
) {
  throw new Error("submitting input did not release the historical viewport");
}
"""

    completed = subprocess.run(
        [str(NODE), "-e", script, str(asset)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_input_history_keeps_the_latest_two_thousand_entries() -> None:
    asset = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/modules/assets/input-history.js"
    )
    script = """
const values = new Map();
global.window = {
  localStorage: {
    getItem: (key) => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, value),
  },
};
require(process.argv[1]);
const history = window.ElectroBoyInputHistory;
for (let index = 0; index < 2005; index += 1) {
  history.appendEntry(`entry-${index}`);
}
history.appendEntry("   ");
const entries = history.loadEntries();
if (history.MAX_ENTRIES !== 2000 || entries.length !== 2000) {
  throw new Error(`unexpected history size: ${entries.length}`);
}
if (entries[0] !== "entry-5" || entries.at(-1) !== "entry-2004") {
  throw new Error("history did not retain the latest entries");
}
"""

    completed = subprocess.run(
        [str(NODE), "-e", script, str(asset)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_input_history_scopes_entries_by_project_and_agent_session() -> None:
    asset = (
        Path(__file__).resolve().parents[1]
        / "src/electroboy/modules/assets/input-history.js"
    )
    script = """
const values = new Map();
global.window = {
  localStorage: {
    getItem: (key) => values.has(key) ? values.get(key) : null,
    removeItem: (key) => values.delete(key),
    setItem: (key, value) => values.set(key, value),
  },
};
require(process.argv[1]);
const history = window.ElectroBoyInputHistory;
history.appendEntry("project-a/session-1", {
  projectRoot: "/project-a",
  sessionId: "session-1",
});
history.appendEntry("project-a/session-2", {
  projectRoot: "/project-a",
  sessionId: "session-2",
});
history.appendEntry("project-b/session-1", {
  projectRoot: "/project-b",
  sessionId: "session-1",
});
const first = history.loadEntries({
  projectRoot: "/project-a",
  sessionId: "session-1",
});
const second = history.loadEntries({
  projectRoot: "/project-a",
  sessionId: "session-2",
});
const otherProject = history.loadEntries({
  projectRoot: "/project-b",
  sessionId: "session-1",
});
if (first.join("|") !== "project-a/session-1") {
  throw new Error(`unexpected first session history: ${first.join("|")}`);
}
if (second.join("|") !== "project-a/session-2") {
  throw new Error(`unexpected second session history: ${second.join("|")}`);
}
if (otherProject.join("|") !== "project-b/session-1") {
  throw new Error(`unexpected other project history: ${otherProject.join("|")}`);
}
history.appendEntry("local draft", {
  projectRoot: "/project-a",
  sessionId: "local-session",
});
history.appendEntry("provider continuation", {
  projectRoot: "/project-a",
  sessionId: "provider-session",
  localSessionId: "local-session",
});
const continued = history.loadEntries({
  projectRoot: "/project-a",
  sessionId: "provider-session",
  localSessionId: "local-session",
});
if (continued.join("|") !== "local draft|provider continuation") {
  throw new Error(`unexpected continued session history: ${continued.join("|")}`);
}
"""

    completed = subprocess.run(
        [str(NODE), "-e", script, str(asset)],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_shell_loads_and_connects(tmp_path: Path) -> None:
    server = create_server(tmp_path / "service", port=0)
    completed = browser_dom(server, tmp_path / "chrome-profile")

    assert completed.returncode == 0, completed.stdout
    assert 'id="connection" class="connection"' in completed.stdout
    assert 'title="connected">connected</div>' in completed.stdout
    assert 'data-stage="requirements"' in completed.stdout
    assert 'id="sessionSwitcher"' in completed.stdout
    assert 'data-provider="electroboy' in completed.stdout
    assert 'data-pane-drag-handle="true"' in completed.stdout
    assert 'id="agentSendShortcut"' in completed.stdout
    assert 'id="showInputHistory"' in completed.stdout
    assert 'id="toggleInputActions"' in completed.stdout
    assert 'class="input-history-overlay"' in completed.stdout
    assert 'class="pane-drag-detach-target"' in completed.stdout
    assert ">Software Engineering</option>" in completed.stdout
    assert ">Creative Writing</option>" in completed.stdout
    assert "Software Engineering (electroboy" not in completed.stdout
    assert "Creative Writing (electroboy" not in completed.stdout
    assert completed.stdout.count('data-pane-kind="agent"') == 1
    assert completed.stdout.count('data-pane-kind="scratch"') == 1
    assert completed.stdout.count('data-pane-kind="status"') == 1


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_shell_loads_creative_workflow_navigation(tmp_path: Path) -> None:
    root = tmp_path / "creative-service"
    save_workflow_config(
        root,
        WorkflowConfig(enabled_builtins=("creative-writing",)),
    )
    completed = browser_dom(
        create_server(root, port=0),
        tmp_path / "creative-chrome-profile",
    )

    assert completed.returncode == 0, completed.stdout
    assert 'class="creative-binder"' in completed.stdout
    assert 'data-creative-control="project-menu"' in completed.stdout
    assert 'data-creative-control="recent-projects-menu"' in completed.stdout
    assert ">Recent projects</span>" in completed.stdout
    assert 'data-stage="requirements"' not in completed.stdout
    assert completed.stdout.count('data-pane-kind="empty"') == 1
    assert 'class="pane-layout-leaf active pane-layout-root"' in completed.stdout
    assert '<option value="empty">Choose pane</option>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_corkboard_uses_provider_default_grid_layout(tmp_path: Path) -> None:
    completed = browser_file_dom(
        render_corkboard_html(
            {
                "provider": "example",
                "board_id": "family",
                "board_type": "freeform",
                "layout_modes": ["grid", "freeform"],
                "default_layout_mode": "grid",
                "title": "Family board",
                "capabilities": ["move-card"],
                "cards": [
                    {
                        "id": "card-1",
                        "title": "Existing card",
                        "note": "Keeps its current data",
                        "x": 320,
                        "y": 180,
                    }
                ],
            }
        )[0],
        tmp_path,
    )

    assert completed.returncode == 0, completed.stderr
    assert 'class="board grid"' in completed.stdout
    assert '<option value="grid">Grid</option>' in completed.stdout
    assert '<option value="freeform">Freeform</option>' in completed.stdout
    assert 'id="autoOrganize"' in completed.stdout
    assert 'id="layoutControl" class="layout-control"' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_corkboard_layout_and_resize_prevent_overlaps(
    tmp_path: Path,
) -> None:
    page = render_corkboard_html(
        {
            "provider": "layout-test",
            "board_id": "overlap-test",
            "board_type": "freeform",
            "title": "Overlap test",
            "capabilities": ["move-card"],
            "cards": [
                {"id": "a", "title": "A", "x": 20, "y": 20},
                {"id": "b", "title": "B", "x": 80, "y": 20},
                {"id": "c", "title": "C", "x": 140, "y": 20},
            ],
            "connectors": [],
        }
    )[0]
    driver = """
      <script>
        window.addEventListener("load", () => {
          const send = (action, value = null) => window.dispatchEvent(
            new MessageEvent("message", {
              source: window,
              origin: window.location.origin,
              data: { type: "electroboy-corkboard-tool", action, value },
            }),
          );
          window.setTimeout(() => {
            send("organize-layout");
            window.setTimeout(() => {
              document.body.dataset.layoutPositions = Array.from(
                document.querySelectorAll(".index-card"),
              ).map((element) =>
                `${element.dataset.key}:${element.style.left},${element.style.top}`,
              ).join("|");
              send("set-auto-layout", true);
              send("set-card-size", 200);
              window.setTimeout(() => {
                document.body.dataset.resizePositions = Array.from(
                  document.querySelectorAll(".index-card"),
                ).map((element) =>
                  `${element.dataset.key}:${element.style.left},${element.style.top},`
                  + `${element.offsetWidth}x${element.offsetHeight}`,
                ).join("|");
              }, 100);
            }, 100);
          }, 0);
        });
      </script>
    """
    completed = browser_file_dom(
        page.replace("</body>", f"{driver}</body>"),
        tmp_path,
    )

    assert completed.returncode == 0, completed.stderr
    assert (
        'data-layout-positions="a:20px,20px|b:368px,20px|c:716px,20px"'
        in completed.stdout
    )
    assert (
        'data-resize-positions="a:20px,20px,640x400|b:716px,20px,640x400|'
        'c:1412px,20px,640x400"'
        in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_mind_map_expands_children_without_reserving_subtree_space(
    tmp_path: Path,
) -> None:
    page, _status = render_mind_map_html(
        {
            "provider": "layout-test",
            "title": "Layout test",
            "sources": [
                {"id": "source", "kind": "source", "title": "Source"}
            ],
            "observations": [
                {"id": "observation-a", "kind": "observation", "title": "A"},
                {"id": "observation-b", "kind": "observation", "title": "B"},
                {"id": "observation-c", "kind": "observation", "title": "C"},
            ],
            "provider_events": [],
            "facts": [
                {"id": "fact-a", "kind": "fact", "title": "Fact A"},
                {"id": "fact-b", "kind": "fact", "title": "Fact B"},
                {"id": "fact-c", "kind": "fact", "title": "Fact C"},
                {"id": "fact-d", "kind": "fact", "title": "Fact D"},
                {"id": "fact-e", "kind": "fact", "title": "Fact E"},
            ],
            "edges": [
                {"from": "source", "to": "observation-a"},
                {"from": "source", "to": "observation-b"},
                {"from": "source", "to": "observation-c"},
                {"from": "observation-a", "to": "fact-a"},
                {"from": "observation-a", "to": "fact-b"},
                {"from": "observation-a", "to": "fact-c"},
                {"from": "observation-b", "to": "fact-b"},
                {"from": "observation-b", "to": "fact-c"},
                {"from": "observation-b", "to": "fact-d"},
                {"from": "fact-d", "to": "fact-e"},
            ],
        }
    )
    probe = """
<script>
  const mindMapNode = (nodeId) =>
    document.querySelector(`[data-node-id="${nodeId}"]`);
  const nodeTop = (nodeId) => Number.parseFloat(mindMapNode(nodeId).style.top);
  const verticalGaps = (nodeIds) => nodeIds.slice(1).map((nodeId, index) => {
    const previous = mindMapNode(nodeIds[index]);
    return Math.round(
      nodeTop(nodeId) - Number.parseFloat(previous.style.top) - previous.offsetHeight
    );
  });
  mindMapNode("source").click();
  render();
  const observationIds = ["observation-a", "observation-b", "observation-c"];
  const observationGaps = verticalGaps(observationIds);
  const collapsedTop = nodeTop("observation-b");
  mindMapNode("observation-a").click();
  render();
  const factGaps = verticalGaps(["fact-a", "fact-b", "fact-c"]);
  mindMapNode("observation-b").click();
  render();
  const dagFactIds = ["fact-a", "fact-b", "fact-c", "fact-d"]
    .sort((leftId, rightId) => nodeTop(leftId) - nodeTop(rightId));
  const dagGaps = verticalGaps(dagFactIds);
  mindMapNode("fact-d").click();
  render();
  const verticalSeparation = (leftId, rightId) => {
    const left = mindMapNode(leftId);
    const right = mindMapNode(rightId);
    if (nodeTop(leftId) <= nodeTop(rightId)) {
      return nodeTop(rightId) - nodeTop(leftId) - left.offsetHeight;
    }
    return nodeTop(leftId) - nodeTop(rightId) - right.offsetHeight;
  };
  const collisionGap = Math.round(Math.min(
    ...["fact-a", "fact-b", "fact-c"].map((nodeId) =>
      verticalSeparation("fact-d", nodeId)
    )
  ));
  const nodeCenter = (nodeId) => {
    const node = mindMapNode(nodeId);
    return nodeTop(nodeId) + node.offsetHeight / 2;
  };
  const result = document.createElement("div");
  result.id = "mindMapLayoutProbe";
  result.dataset.collapsedStable = String(
    Math.abs(nodeTop("observation-b") - collapsedTop) < 0.5
  );
  result.dataset.observationGaps = observationGaps.join(",");
  result.dataset.factGaps = factGaps.join(",");
  result.dataset.dagGaps = dagGaps.join(",");
  result.dataset.collisionGap = String(collisionGap);
  result.dataset.subtreeCentered = String(
    Math.abs(nodeCenter("fact-d") - nodeCenter("fact-e")) < 0.5
  );
  document.body.append(result);
</script>
"""
    page = page.replace("</body>", f"{probe}</body>")

    completed = browser_file_dom(page, tmp_path)

    assert completed.returncode == 0, completed.stderr
    assert (
        '<div id="mindMapLayoutProbe" data-collapsed-stable="true" '
        'data-observation-gaps="24,24" data-fact-gaps="24,24" '
        'data-dag-gaps="24,24,24" '
        'data-collision-gap="24" data-subtree-centered="true"></div>'
        in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_mind_map_expands_nested_observation_to_assignment(
    tmp_path: Path,
) -> None:
    page, _status = render_mind_map_html(
        {
            "provider": "nested-observation-test",
            "title": "Nested observation test",
            "sources": [
                {"id": "source", "kind": "source", "title": "Source"}
            ],
            "observations": [
                {"id": "event", "kind": "observation", "title": "Event"},
                {
                    "id": "presentation",
                    "kind": "observation",
                    "title": "Presentation",
                },
            ],
            "provider_events": [],
            "facts": [
                {"id": "task", "kind": "fact", "title": "Attend"},
                {
                    "id": "assignment",
                    "kind": "fact",
                    "title": "Assign attendance",
                },
            ],
            "edges": [
                {
                    "id": "source-event",
                    "from": "source",
                    "to": "event",
                    "primary": True,
                },
                {
                    "id": "presentation-part-of-event",
                    "from": "presentation",
                    "to": "event",
                    "tree_from": "event",
                    "tree_to": "presentation",
                    "relationship": "part_of",
                    "primary": True,
                },
                {
                    "id": "presentation-task",
                    "from": "presentation",
                    "to": "task",
                    "primary": True,
                },
                {
                    "id": "task-assignment",
                    "from": "task",
                    "to": "assignment",
                    "relationship": "proposes_assignment",
                    "primary": True,
                },
            ],
        }
    )
    probe = """
<script>
  const nestedNode = (nodeId) =>
    document.querySelector(`[data-node-id="${nodeId}"]`);
  nestedNode("source").click();
  nestedNode("event").click();
  nestedNode("presentation").click();
  nestedNode("task").click();
  const result = document.createElement("div");
  result.id = "nestedObservationProbe";
  result.dataset.rendered = [
    "source",
    "event",
    "presentation",
    "task",
    "assignment",
  ].filter((nodeId) => nestedNode(nodeId)).join(",");
  document.body.append(result);
</script>
"""

    completed = browser_file_dom(
        page.replace("</body>", f"{probe}</body>"),
        tmp_path,
    )

    assert completed.returncode == 0, completed.stderr
    assert (
        '<div id="nestedObservationProbe" '
        'data-rendered="source,event,presentation,task,assignment"></div>'
        in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_mind_map_telemetry_describes_expansion_results(
    tmp_path: Path,
) -> None:
    page, _status = render_mind_map_html(
        {
            "provider": "telemetry-test",
            "title": "Telemetry test",
            "sources": [
                {"id": "source", "kind": "source", "title": "Source"}
            ],
            "observations": [
                {"id": "observation-a", "kind": "observation", "title": "A"},
                {"id": "observation-b", "kind": "observation", "title": "B"},
            ],
            "provider_events": [],
            "facts": [],
            "edges": [
                {
                    "id": "source-a",
                    "from": "source",
                    "to": "observation-a",
                    "relationship": "produced_observation",
                    "primary": True,
                },
                {
                    "id": "source-b",
                    "from": "source",
                    "to": "observation-b",
                    "relationship": "produced_observation",
                    "primary": True,
                },
            ],
        }
    )
    probe = """
<script>
  const telemetryEvents = [];
  let telemetryRequestsInFlight = 0;
  let maxTelemetryRequestsInFlight = 0;
  telemetryEnabled = () => true;
  window.fetch = (_url, options) => {
    telemetryRequestsInFlight += 1;
    maxTelemetryRequestsInFlight = Math.max(
      maxTelemetryRequestsInFlight,
      telemetryRequestsInFlight
    );
    telemetryEvents.push(JSON.parse(options.body));
    return new Promise((resolve) => window.setTimeout(() => {
      telemetryRequestsInFlight -= 1;
      resolve({ ok: true });
    }, 2));
  };
  emitGraphTelemetry(displayedLayout());
  document.querySelector('[data-node-id="source"]').click();
  window.setTimeout(() => {
    const requested = telemetryEvents.find(
      (event) => event.event === "mind_map.node.toggle.requested"
    );
    const completed = telemetryEvents.find(
      (event) => event.event === "mind_map.node.toggle.completed"
    );
    const graphReceived = telemetryEvents.find(
      (event) => event.event === "mind_map.graph.received"
    );
    const graphNodes = telemetryEvents.find(
      (event) => event.event === "mind_map.graph.nodes"
    );
    const graphEdges = telemetryEvents.find(
      (event) => event.event === "mind_map.graph.edges"
    );
    const result = document.createElement("div");
    result.id = "mindMapTelemetryProbe";
    result.dataset.requestedNode = requested.node.id;
    result.dataset.expectedChildren = String(
      requested.expected_children.total_count
    );
    result.dataset.completedNode = completed.node.id;
    result.dataset.clickedLabel = requested.node.label;
    result.dataset.addedNodes = String(completed.added_nodes.total_count);
    result.dataset.graphNodes = String(graphNodes.total_count);
    result.dataset.graphEdges = String(graphEdges.total_count);
    result.dataset.sameGraph = String(
      graphReceived.graph_instance_id === graphNodes.graph_instance_id &&
      graphNodes.graph_instance_id === graphEdges.graph_instance_id
    );
    result.dataset.maxRequestsInFlight = String(maxTelemetryRequestsInFlight);
    result.dataset.rendered = String(
      completed.added_nodes.items.every((node) => node.rendered)
    );
    result.dataset.hasTitles = String(
      telemetryEvents.some((event) => Object.hasOwn(event.node || {}, "title"))
    );
    document.body.append(result);
  }, 100);
</script>
"""

    completed = browser_file_dom(
        page.replace("</body>", f"{probe}</body>"),
        tmp_path,
    )

    assert completed.returncode == 0, completed.stderr
    assert (
        '<div id="mindMapTelemetryProbe" data-requested-node="source" '
        'data-expected-children="2" data-completed-node="source" '
        'data-clicked-label="Source" data-added-nodes="2" '
        'data-graph-nodes="3" data-graph-edges="2" '
        'data-same-graph="true" data-max-requests-in-flight="1" '
        'data-rendered="true" '
        'data-has-titles="false"></div>'
        in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_mind_map_full_mode_overlays_secondary_relationships(
    tmp_path: Path,
) -> None:
    page, _status = render_mind_map_html(
        {
            "provider": "relationship-test",
            "title": "Relationship test",
            "sources": [{"id": "source", "kind": "source", "title": "Source"}],
            "observations": [
                {"id": "observation-a", "kind": "observation", "title": "A"},
                {"id": "observation-b", "kind": "observation", "title": "B"},
            ],
            "provider_events": [],
            "facts": [{"id": "fact", "kind": "fact", "title": "Fact"}],
            "edges": [
                {
                    "id": "source-a",
                    "from": "source",
                    "to": "observation-a",
                    "family": "provenance",
                    "primary": True,
                },
                {
                    "id": "source-b",
                    "from": "source",
                    "to": "observation-b",
                    "family": "provenance",
                    "primary": True,
                },
                {
                    "id": "a-fact",
                    "from": "observation-a",
                    "to": "fact",
                    "family": "provenance",
                    "primary": True,
                },
                {
                    "id": "b-fact",
                    "from": "observation-b",
                    "to": "fact",
                    "relationship": "supports",
                    "family": "provenance",
                    "primary": False,
                },
            ],
        }
    )
    probe = """
<script>
  document.querySelector('[data-node-id="source"]').click();
  document.querySelector('[data-node-id="observation-a"]').click();
  document.querySelector('[data-node-id="observation-b"]').click();
  render();
  const cleanPosition = document.querySelector('[data-node-id="fact"]').style.cssText;
  const cleanEdges = document.querySelectorAll('.mind-map-edge').length;
  document.getElementById('mindMapFullMode').click();
  const fullPosition = document.querySelector('[data-node-id="fact"]').style.cssText;
  const result = document.createElement('div');
  result.id = 'mindMapModeProbe';
  result.dataset.cleanEdges = String(cleanEdges);
  result.dataset.fullEdges = String(document.querySelectorAll('.mind-map-edge').length);
  result.dataset.stable = String(cleanPosition === fullPosition);
  result.dataset.legend = document.getElementById('mindMapLegendCount').textContent;
  document.body.append(result);
</script>
"""
    completed = browser_file_dom(page.replace("</body>", f"{probe}</body>"), tmp_path)

    assert completed.returncode == 0, completed.stderr
    assert (
        '<div id="mindMapModeProbe" data-clean-edges="3" data-full-edges="4" '
        'data-stable="true" data-legend="Displaying 4 of 4 relationships"></div>'
        in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_editable_mind_map_adds_child_and_zooms(tmp_path: Path) -> None:
    document = empty_mind_map()
    document["nodes"] = [
        {
            "id": "root",
            "text": "A long planning node " * 12,
            "parent_id": None,
            "order": 0,
            "x": 80,
            "y": 80,
            "links": [],
        }
    ]
    page, _status = render_editable_mind_map_html(
        {
            "path": "/tmp/planning.mindmap.json",
            "revision": "one",
            "document": document,
        },
        context_id="workspace-one",
        connection_id="connection-one",
    )
    probe = """
<script>
let autosaveUrl = '';
window.fetch = async (url, options) => {
  autosaveUrl = String(url);
  const request = JSON.parse(options.body);
  return {
    ok: true,
    json: async () => ({ revision: 'two', document: request.document }),
  };
};
const first = document.querySelector('.node');
const rootFontSize = getComputedStyle(first.querySelector('.node-text')).fontSize;
first.click();
const canvas = document.getElementById('canvas');
canvas.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }));
const editor = document.querySelector('.node textarea');
const childGenerationFontSize = getComputedStyle(editor).fontSize;
const randomBranchColor = document.querySelector('.node.focused').dataset.ownColor;
editor.value = 'Committed child';
editor.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
const doubleClickNode = document.querySelector('.node.focused');
doubleClickNode.click();
const firstClickPreservedNode = doubleClickNode.isConnected;
doubleClickNode.dispatchEvent(
  new MouseEvent('dblclick', { bubbles: true }),
);
const clickAwayEditor = document.querySelector('.node textarea');
clickAwayEditor.value = 'Single-click commit';
canvas.dispatchEvent(new PointerEvent('pointerdown', { button: 0, bubbles: true }));
canvas.click();
Array.from(document.querySelectorAll('.node')).find(
  (node) => node.querySelector('.node-text')?.textContent === 'Single-click commit',
).click();
document.querySelector('[data-action="color-blue"]').click();
canvas.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }));
const grandchildEditor = document.querySelector('.node textarea');
const grandchildGenerationFontSize = getComputedStyle(grandchildEditor).fontSize;
grandchildEditor.value = 'Inherited grandchild';
grandchildEditor.dispatchEvent(new KeyboardEvent('keydown', {
  key: 'Enter', bubbles: true,
}));
const grandchild = document.querySelector('.node.focused');
const grandchildInherits = grandchild.dataset.ownColor === 'default'
  && grandchild.dataset.color === 'blue';
Array.from(document.querySelectorAll('.node')).find(
  (node) => node.querySelector('.node-text')?.textContent === 'Single-click commit',
).click();
window.dispatchEvent(new MessageEvent('message', {
  origin: window.location.origin,
  data: {
    type: 'electroboy-mind-map-command',
    action: 'font-size-set',
    fontSize: 23.5,
  },
}));
for (const action of ['font-size-increase', 'font-size-decrease']) {
  window.dispatchEvent(new MessageEvent('message', {
    origin: window.location.origin,
    data: { type: 'electroboy-mind-map-command', action },
  }));
}
document.querySelector('[data-action="focus"]').click();
canvas.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, bubbles: true }));
window.setTimeout(() => {
  let focused = document.querySelector('.node.focused');
  const resizeHandle = focused.querySelector('.node-resize-handle');
  resizeHandle.dispatchEvent(new PointerEvent('pointerdown', {
    button: 0, pointerId: 71, clientX: 100, clientY: 100, bubbles: true,
  }));
  canvas.dispatchEvent(new PointerEvent('pointermove', {
    button: 0, pointerId: 71, clientX: 160, clientY: 125, bubbles: true,
  }));
  canvas.dispatchEvent(new PointerEvent('pointerup', {
    button: 0, pointerId: 71, clientX: 160, clientY: 125, bubbles: true,
  }));
  focused = document.querySelector('.node.focused');
  document.querySelector('[data-action="link-web"]').click();
  const result = document.createElement('div');
  result.id = 'editableMindMapProbe';
  result.dataset.nodes = String(document.querySelectorAll('.node').length);
  result.dataset.editing = String(Boolean(document.querySelector('.node textarea')));
  result.dataset.committed = focused.querySelector('.node-text').textContent;
  result.dataset.color = focused.dataset.color;
  result.dataset.ownColor = focused.dataset.ownColor;
  result.dataset.fontSize = getComputedStyle(focused.querySelector('.node-text')).fontSize;
  result.dataset.rootFontSize = rootFontSize;
  result.dataset.childGenerationFontSize = childGenerationFontSize;
  result.dataset.grandchildGenerationFontSize = grandchildGenerationFontSize;
  result.dataset.randomBranchColor = String(randomBranchColor !== 'default');
  result.dataset.grandchildInherits = String(grandchildInherits);
  result.dataset.firstClickPreservedNode = String(firstClickPreservedNode);
  result.dataset.focusPressed = document.querySelector('[data-action="focus"]')
    .getAttribute('aria-pressed');
  result.dataset.rootDimmed = String(document.querySelector('.node.root').classList.contains('dimmed'));
  result.dataset.resizeHandle = String(Boolean(focused.querySelector('.node-resize-handle')));
  result.dataset.resized = String(Number.parseFloat(focused.style.width) > 300);
  result.dataset.styledDialog = String(document.getElementById('mindMapDialog').open);
  document.getElementById('mindMapDialogCancel').click();
  result.dataset.emptyDisplay = getComputedStyle(document.getElementById('empty')).display;
  result.dataset.zoomed = String(Number(document.getElementById('zoomValue').value) > 100);
  result.dataset.compact = String(Boolean(document.querySelector('.node-more')));
  result.dataset.autosaved = String(autosaveUrl.includes('/api/mind-map/document?'));
  document.body.append(result);
}, 900);
</script>
"""
    completed = browser_file_dom(page.replace("</body>", f"{probe}</body>"), tmp_path)

    assert completed.returncode == 0, completed.stderr
    assert (
        '<div id="editableMindMapProbe" data-nodes="3" data-editing="false" '
        'data-committed="Single-click commit" data-color="blue" data-own-color="blue" '
        'data-font-size="23.5px" data-root-font-size="24px" '
        'data-child-generation-font-size="21px" data-grandchild-generation-font-size="18px" '
        'data-random-branch-color="true" data-grandchild-inherits="true" '
        'data-first-click-preserved-node="true" '
        'data-focus-pressed="true" '
        'data-root-dimmed="true" data-resize-handle="true" data-resized="true" '
        'data-styled-dialog="true" '
        'data-empty-display="none" '
        'data-zoomed="true" data-compact="true" data-autosaved="true"></div>'
        in completed.stdout
    )


@pytest.mark.parametrize("layout_action", ["layout-local", "layout-repack"])
@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_editable_mind_map_reflows_after_text_size_change(
    tmp_path: Path, layout_action: str
) -> None:
    document = empty_mind_map()
    document["nodes"] = [
        {
            "id": "root",
            "text": "Root",
            "parent_id": None,
            "order": 0,
            "x": 80,
            "y": 100,
            "links": [],
        },
        {
            "id": "first",
            "text": "First child with enough text to wrap across multiple lines",
            "parent_id": "root",
            "order": 0,
            "x": 420,
            "y": 70,
            "links": [],
        },
        {
            "id": "second",
            "text": "Second child",
            "parent_id": "root",
            "order": 1,
            "x": 420,
            "y": 150,
            "links": [],
        },
    ]
    page, _status = render_editable_mind_map_html(
        {"path": "/tmp/text-layout.mindmap.json", "revision": "one", "document": document},
        context_id="workspace-one",
        connection_id="connection-one",
    )
    probe = f"""
<script>
const command = (action, details = {{}}) => window.dispatchEvent(new MessageEvent(
  'message', {{ origin: window.location.origin, data: {{
    type: 'electroboy-mind-map-command', action, ...details,
  }} }},
));
document.querySelector('[data-id="first"]').click();
command('{layout_action}');
const beforeTop = Number.parseFloat(
  document.querySelector('[data-id="second"]').style.top,
);
command('font-size-set', {{ fontSize: 60 }});
window.setTimeout(() => {{
  const first = document.querySelector('[data-id="first"]');
  const second = document.querySelector('[data-id="second"]');
  const secondTop = Number.parseFloat(second.style.top);
  const result = document.createElement('div');
  result.id = 'textReflowProbe';
  result.dataset.moved = String(secondTop !== beforeTop);
  result.dataset.separated = String(
    Number.parseFloat(first.style.top) + first.offsetHeight + 20 <= secondTop,
  );
  document.body.append(result);
}}, 100);
</script>
"""
    completed = browser_file_dom(page.replace("</body>", f"{probe}</body>"), tmp_path)

    assert completed.returncode == 0, completed.stderr
    assert (
        '<div id="textReflowProbe" data-moved="true" '
        'data-separated="true"></div>' in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_editable_mind_map_confirms_branch_delete(tmp_path: Path) -> None:
    document = empty_mind_map()
    document["nodes"] = [
        {
            "id": "root",
            "text": "Root",
            "parent_id": None,
            "order": 0,
            "x": 80,
            "y": 80,
            "links": [],
        },
        {
            "id": "child",
            "text": "Child",
            "parent_id": "root",
            "order": 0,
            "x": 410,
            "y": 80,
            "links": [],
        },
    ]
    page, _status = render_editable_mind_map_html(
        {
            "path": "/tmp/planning.mindmap.json",
            "revision": "one",
            "document": document,
        },
        context_id="workspace-one",
        connection_id="connection-one",
    )
    probe = """
<script>
document.querySelector('.node.root').click();
window.dispatchEvent(new MessageEvent('message', {
  origin: window.location.origin,
  data: { type: 'electroboy-mind-map-command', action: 'delete' },
}));
const dialog = document.getElementById('mindMapDialog');
const warningOpen = dialog.open;
const dangerStyle = dialog.classList.contains('danger');
document.getElementById('mindMapDialogSubmit').click();
window.setTimeout(() => {
  const result = document.createElement('div');
  result.id = 'mindMapDeleteProbe';
  result.dataset.warningOpen = String(warningOpen);
  result.dataset.dangerStyle = String(dangerStyle);
  result.dataset.deleted = String(document.querySelectorAll('.node').length === 0);
  result.dataset.dialogClosed = String(!dialog.open);
  document.body.append(result);
}, 0);
</script>
"""
    completed = browser_file_dom(page.replace("</body>", f"{probe}</body>"), tmp_path)

    assert completed.returncode == 0, completed.stderr
    assert (
        '<div id="mindMapDeleteProbe" data-warning-open="true" '
        'data-danger-style="true" data-deleted="true" '
        'data-dialog-closed="true"></div>' in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_mind_map_picker_loads_missing_project_root(tmp_path: Path) -> None:
    asset = (Path(__file__).resolve().parents[1] / "src/electroboy/modules/assets/mind-map-pane-tools.js").read_text()
    asset = read_service_tools() + asset
    page = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<div id="tools"></div><script>
let openedUrl = null, navigatedUrl = '', errors = [];
const popup = {closed:false, location:{replace: url => navigatedUrl = url}, close: () => {popup.closed = true;}};
window.open = url => {openedUrl = url; return popup;};
window.fetch = async () => ({ok:true, json:async () => ({fonts:[]})});
</script><script>""" + asset + """</script><script>
const controller = {addSection: () => {
  const section = document.createElement('section'); document.getElementById('tools').append(section); return section;
}, setEnabled: () => {}};
window.ElectroBoyMindMapPaneTools.mount({controller, frame:{contentWindow:window},
  getProjectRoot: () => '', resolveProjectRoot: async () => '/actual/project',
  onPickerError: error => errors.push(error)});
document.querySelector('[data-mind-map-action="open"]').click();
setTimeout(() => {
  const params = new URLSearchParams(navigatedUrl.split('?')[1]);
  const result = document.createElement('div'); result.id = 'projectPickerProbe';
  result.dataset.result = String(openedUrl === '' && params.get('path') === '/actual/project'
    && params.get('mode') === 'file-open' && errors.length === 0);
  document.body.append(result);
}, 0);
</script></body></html>"""
    completed = browser_file_dom(page, tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="projectPickerProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
@pytest.mark.parametrize("layout_mode", ["local", "repack"])
def test_browser_mind_map_sibling_drop_changes_order(tmp_path: Path, layout_mode: str) -> None:
    document = empty_mind_map()
    document["layout_mode"] = layout_mode
    document["nodes"] = [
        {"id":"root", "text":"Root", "parent_id":None, "order":0, "x":80, "y":100},
        *[{"id":f"c{i}", "text":f"Child {i}", "parent_id":"root", "order":i-1,
           "side":"right", "x":410, "y":(i-1)*100} for i in range(1, 4)],
    ]
    page, _ = render_editable_mind_map_html(
        {"path":"/tmp/reorder.mindmap.json", "revision":"one", "document":normalize_mind_map(document)},
        context_id="workspace", connection_id="connection",
    )
    probe = """<script>
const canvas = document.getElementById('canvas');
const get = id => document.querySelector(`[data-id="${id}"]`);
const order = () => ['c1','c2','c3'].sort((a,b) => Number(get(a).dataset.order) - Number(get(b).dataset.order)).join(',');
const node = get('c3'), start = node.getBoundingClientRect(), target = get('c1').getBoundingClientRect();
const x = start.left + start.width/2, y = start.top + start.height/2;
const tx = target.left + target.width/2, ty = target.top + 4;
node.dispatchEvent(new PointerEvent('pointerdown', {button:0, pointerId:31, clientX:x, clientY:y, bubbles:true}));
canvas.dispatchEvent(new PointerEvent('pointermove', {button:0, pointerId:31, clientX:tx, clientY:ty, bubbles:true}));
canvas.dispatchEvent(new PointerEvent('pointerup', {button:0, pointerId:31, clientX:tx, clientY:ty, bubbles:true}));
let valid = order() === 'c3,c1,c2';
canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'z', ctrlKey:true, bubbles:true}));
valid = valid && order() === 'c1,c2,c3';
const result = document.createElement('div'); result.id = 'reorderProbe';
result.dataset.result = String(valid); document.body.append(result);
</script>"""
    completed = browser_file_dom(page.replace("</body>", probe + "</body>"), tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="reorderProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
@pytest.mark.parametrize("layout_mode", ["local", "repack"])
def test_browser_mind_map_resize_avoids_other_tree(tmp_path: Path, layout_mode: str) -> None:
    document = empty_mind_map()
    document["layout_mode"] = layout_mode
    document["nodes"] = [
        {"id":"first", "text":"First", "parent_id":None, "order":0, "x":80, "y":100},
        {"id":"second", "text":"Second", "parent_id":None, "order":1, "x":400, "y":100},
    ]
    page, _ = render_editable_mind_map_html(
        {"path":"/tmp/resize.mindmap.json", "revision":"one", "document":normalize_mind_map(document)},
        context_id="workspace", connection_id="connection",
    )
    probe = """<script>
const canvas = document.getElementById('canvas');
const get = id => document.querySelector(`[data-id="${id}"]`);
const handle = get('first').querySelector('.node-resize-handle');
const rect = handle.getBoundingClientRect(), x = rect.left + 1, y = rect.top + 1;
handle.dispatchEvent(new PointerEvent('pointerdown', {button:0, pointerId:21, clientX:x, clientY:y, bubbles:true}));
canvas.dispatchEvent(new PointerEvent('pointermove', {button:0, pointerId:21, clientX:x+180, clientY:y, bubbles:true}));
canvas.dispatchEvent(new PointerEvent('pointerup', {button:0, pointerId:21, clientX:x+180, clientY:y, bubbles:true}));
const a = get('first').getBoundingClientRect(), b = get('second').getBoundingClientRect();
const result = document.createElement('div'); result.id = 'resizeProbe';
result.dataset.result = String((a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top)
  && parseFloat(get('first').style.width) > 260);
document.body.append(result);
</script>"""
    completed = browser_file_dom(page.replace("</body>", probe + "</body>"), tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="resizeProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
@pytest.mark.parametrize("layout_mode", ["local", "repack"])
def test_browser_mind_map_structural_drop_is_undoable(tmp_path: Path, layout_mode: str) -> None:
    document = empty_mind_map()
    document["layout_mode"] = layout_mode
    document["nodes"] = [
        {"id":"root", "text":"Root", "parent_id":None, "order":0, "x":80, "y":100},
        {"id":"a", "text":"A", "parent_id":"root", "order":0, "side":"right", "x":410, "y":60},
        {"id":"leaf", "text":"Leaf", "parent_id":"a", "order":0, "side":"right", "x":740, "y":60},
        {"id":"b", "text":"B", "parent_id":"root", "order":1, "side":"right", "x":410, "y":260},
    ]
    page, _ = render_editable_mind_map_html(
        {"path":"/tmp/drop.mindmap.json", "revision":"one", "document":normalize_mind_map(document)},
        context_id="workspace", connection_id="connection",
    )
    setup = """<script>let saved = null;
window.fetch = async (_url, options) => { saved = JSON.parse(options.body).document;
  return {ok:true, json:async () => ({revision:'two', document:saved})}; };
</script>"""
    probe = """<script>
const canvas = document.getElementById('canvas');
const get = id => document.querySelector(`[data-id="${id}"]`);
const node = get('a'), start = node.getBoundingClientRect(), target = get('b').getBoundingClientRect();
const x = start.left + start.width / 2, y = start.top + start.height / 2;
const tx = target.left + target.width / 2 + 2, ty = target.top + target.height / 2;
node.dispatchEvent(new PointerEvent('pointerdown', {button:0, pointerId:19, clientX:x, clientY:y, bubbles:true}));
canvas.dispatchEvent(new PointerEvent('pointermove', {button:0, pointerId:19, clientX:tx, clientY:ty, bubbles:true}));
canvas.dispatchEvent(new PointerEvent('pointerup', {button:0, pointerId:19, clientX:tx, clientY:ty, bubbles:true}));
let valid = get('a').dataset.parentId === 'b' && get('leaf').dataset.parentId === 'a';
const boxes = [...document.querySelectorAll('.node')].map(n => n.getBoundingClientRect());
valid = valid && boxes.every((a,i) => boxes.slice(i+1).every(b =>
  a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top));
canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'z', ctrlKey:true, bubbles:true}));
valid = valid && get('a').dataset.parentId === 'root';
canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'y', ctrlKey:true, bubbles:true}));
valid = valid && get('a').dataset.parentId === 'b';
setTimeout(() => {
  const result = document.createElement('div'); result.id = 'dropProbe';
  result.dataset.result = String(valid && saved?.nodes.find(n => n.id === 'a')?.parent_id === 'b');
  document.body.append(result);
}, 900);
</script>"""
    completed = browser_file_dom(page.replace("<head>", "<head>" + setup).replace("</body>", probe + "</body>"), tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="dropProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
@pytest.mark.parametrize("layout_mode", ["local", "repack"])
def test_browser_mind_map_drag_layout_and_undo(tmp_path: Path, layout_mode: str) -> None:
    document = empty_mind_map()
    document["layout_mode"] = layout_mode
    document["nodes"] = [
        {"id": "root", "text": "Root", "parent_id": None, "order": 0, "x": 80, "y": 100},
        {"id": "child", "text": "Child", "parent_id": "root", "order": 0, "side": "right", "x": 410, "y": 100},
        {"id": "leaf", "text": "Leaf", "parent_id": "child", "order": 0, "side": "right", "x": 740, "y": 100},
        {"id": "other", "text": "Other", "parent_id": None, "order": 1, "x": 1180, "y": 100},
    ]
    page, _ = render_editable_mind_map_html(
        {"path": "/tmp/drag.mindmap.json", "revision": "one", "document": normalize_mind_map(document)},
        context_id="workspace", connection_id="connection",
    )
    setup = """<script>
let saved = null;
window.fetch = async (_url, options) => {
  saved = JSON.parse(options.body).document;
  return {ok:true, json:async () => ({revision:'two', document:saved})};
};
</script>"""
    probe = """<script>
const mode = MODE;
const canvas = document.getElementById('canvas');
const get = id => document.querySelector(`[data-id="${id}"]`);
const pos = id => ({x:parseFloat(get(id).style.left), y:parseFloat(get(id).style.top)});
function drag(id, dx, dy) {
  const node = get(id), rect = node.getBoundingClientRect();
  const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
  node.dispatchEvent(new PointerEvent('pointerdown', {button:0, pointerId:11, clientX:x, clientY:y, bubbles:true}));
  canvas.dispatchEvent(new PointerEvent('pointermove', {button:0, pointerId:11, clientX:x+dx, clientY:y+dy, bubbles:true}));
  canvas.dispatchEvent(new PointerEvent('pointerup', {button:0, pointerId:11, clientX:x+dx, clientY:y+dy, bubbles:true}));
}
const beforeChild = pos('child'), beforeLeaf = pos('leaf'), beforeOther = pos('other');
let valid;
if (mode === 'repack') {
  drag('leaf', 200, 220);
  valid = pos('leaf').x === beforeLeaf.x && pos('leaf').y === beforeLeaf.y;
  const rootBefore = pos('root');
  drag('root', 300, 0);
  const movedLeaf = get('leaf').getBoundingClientRect(), other = get('other').getBoundingClientRect();
  const overlap = movedLeaf.left < other.right && other.left < movedLeaf.right
    && movedLeaf.top < other.bottom && other.top < movedLeaf.bottom;
  valid = valid && !overlap && pos('root').x !== rootBefore.x
    && pos('leaf').x - pos('root').x === beforeLeaf.x - rootBefore.x
    && pos('other').x === beforeOther.x && pos('other').y === beforeOther.y;
  canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'z', ctrlKey:true, bubbles:true}));
  valid = valid && pos('root').x === rootBefore.x && pos('leaf').x === beforeLeaf.x;
} else {
  drag('child', 300, 0);
  const child = get('child').getBoundingClientRect(), leaf = get('leaf').getBoundingClientRect();
  const other = get('other').getBoundingClientRect();
  const overlap = (a,b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  valid = !overlap(child, other) && !overlap(leaf, other)
    && pos('other').x === beforeOther.x && pos('other').y === beforeOther.y
    && pos('leaf').x - pos('child').x === beforeLeaf.x - beforeChild.x
    && pos('leaf').y - pos('child').y === beforeLeaf.y - beforeChild.y;
  canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'z', ctrlKey:true, bubbles:true}));
  valid = valid && pos('child').x === beforeChild.x && pos('leaf').x === beforeLeaf.x;
}
setTimeout(() => {
  const result = document.createElement('div'); result.id = 'dragModeProbe';
  result.dataset.result = String(valid && saved?.layout_mode === mode);
  document.body.append(result);
}, 900);
</script>""".replace("MODE", json.dumps(layout_mode))
    completed = browser_file_dom(page.replace("<head>", "<head>" + setup).replace("</body>", probe + "</body>"), tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="dragModeProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
@pytest.mark.parametrize("layout_mode", ["local", "repack"])
def test_browser_mind_map_new_sibling_follows_selected_node(tmp_path: Path, layout_mode: str) -> None:
    document = empty_mind_map()
    document["layout_mode"] = layout_mode
    document["nodes"] = [
        {"id": "root", "text": "Root", "parent_id": None, "order": 0, "x": 80, "y": 100},
        *[{"id": f"child-{i}", "text": f"Child {i}", "parent_id": "root", "order": i - 1,
           "side": "right", "x": 410, "y": 100 + (i - 1) * 100} for i in range(1, 4)],
    ]
    page, _ = render_editable_mind_map_html(
        {"path": "/tmp/siblings.mindmap.json", "revision": "one", "document": normalize_mind_map(document)},
        context_id="workspace", connection_id="connection",
    )
    setup = """<script>
let saved = null;
window.fetch = async (_url, options) => {
  saved = JSON.parse(options.body).document;
  return {ok:true, json:async () => ({revision:'two', document:saved})};
};
</script>"""
    probe = """<script>
document.querySelector('[data-id="child-2"]').click();
const canvas = document.getElementById('canvas');
canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
const editor = document.querySelector('.node textarea');
editor.value = 'Inserted';
editor.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
setTimeout(() => {
  const children = saved?.nodes.filter(n => n.parent_id === 'root').sort((a,b) => a.order - b.order) || [];
  const labels = children.map(n => n.text).join(',');
  const inserted = [...document.querySelectorAll('.node')].find(n => n.querySelector('.node-text')?.textContent === 'Inserted');
  const oldThird = document.querySelector('[data-id="child-3"]');
  const result = document.createElement('div'); result.id = 'siblingProbe';
  result.dataset.result = String(labels === 'Child 1,Child 2,Inserted,Child 3'
    && parseFloat(inserted.style.top) + inserted.offsetHeight <= parseFloat(oldThird.style.top));
  document.body.append(result);
}, 900);
</script>"""
    completed = browser_file_dom(page.replace("<head>", "<head>" + setup).replace("</body>", probe + "</body>"), tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="siblingProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_mind_map_open_picker_from_closed_pane(tmp_path: Path) -> None:
    asset = (Path(__file__).resolve().parents[1] / "src/electroboy/modules/assets/mind-map-pane-tools.js").read_text()
    asset = read_service_tools() + asset
    page = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<div id="tools"></div><script>
let pickerUrl = '', opened = '', sent = null;
window.open = (url) => { pickerUrl = url; return window; };
window.postMessage = (message) => { sent = message; };
window.fetch = async () => ({ok:true, json:async () => ({fonts:[]})});
</script><script>""" + asset + """</script><script>
const controller = {addSection: () => {
  const section = document.createElement('section'); document.getElementById('tools').append(section); return section;
}, setEnabled: () => {}};
const tools = window.ElectroBoyMindMapPaneTools.mount({controller, frame:{contentWindow:window},
  getProjectRoot: () => '/project', actions:{open: path => opened = path}});
tools.setEditable(false);
document.querySelector('[data-mind-map-action="open"]').click();
const params = new URLSearchParams(pickerUrl.split('?')[1]);
window.dispatchEvent(new MessageEvent('message', {origin:window.location.origin, source:window,
  data:{type:'electroboy-file-browser-select', selection_channel:params.get('selection_channel'),
    path:'/project/plan.mindmap.json'}}));
const result = document.createElement('div'); result.id = 'pickerProbe';
const initialOpen = params.get('mode') === 'file-open'
  && params.get('path') === '/project' && opened === '/project/plan.mindmap.json';
tools.setEditable(false);
window.dispatchEvent(new MessageEvent('message', {origin:window.location.origin, source:window,
  data:{type:'electroboy-mind-map-state', selected:false, mapPath:''}}));
document.querySelector('[data-mind-map-action="open"]').click();
const second = new URLSearchParams(pickerUrl.split('?')[1]);
window.dispatchEvent(new MessageEvent('message', {origin:window.location.origin, source:window,
  data:{type:'electroboy-file-browser-select', selection_channel:second.get('selection_channel'),
    path:'/project/other.mindmap.json'}}));
const blankOpened = sent?.action === 'open' && sent?.target === '/project/other.mindmap.json';
tools.setEditable(true, '/elsewhere/subdir/old.mindmap.json');
document.querySelector('[data-mind-map-action="open"]').click();
const third = new URLSearchParams(pickerUrl.split('?')[1]);
result.dataset.result = String(initialOpen && blankOpened && third.get('path') === '/project');
document.body.append(result);
</script></body></html>"""
    completed = browser_file_dom(page, tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="pickerProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_blank_mind_map_creates_file_only_after_edit(tmp_path: Path) -> None:
    page, _ = render_editable_mind_map_html(
        {"path": "", "revision": "", "document": empty_mind_map()},
        context_id="workspace", connection_id="connection",
    )
    setup = """<script>
let requests = [];
window.fetch = async (url, options) => {
  const body = JSON.parse(options.body);
  requests.push({url, body});
  return {ok:true, json:async () => ({path:'/tmp/untitled-mind-map-123.mindmap.json',
    revision:'one', document:body.document})};
};
</script>"""
    probe = """<script>
const wasBlank = document.getElementById('empty').hidden === false && requests.length === 0;
const canvas = document.getElementById('canvas');
canvas.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', shiftKey:true, bubbles:true}));
const editor = document.querySelector('.node textarea');
editor.value = 'First idea';
editor.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
setTimeout(() => {
  const result = document.createElement('div'); result.id = 'blankMapProbe';
  result.dataset.result = String(wasBlank && requests.length === 1
    && requests[0].url.includes('/api/mind-map/documents?')
    && requests[0].body.automatic === true
    && requests[0].body.document.nodes[0].text === 'First idea'
    && !('title' in requests[0].body.document)
    && document.title === 'untitled-mind-map-123 — Mind Map');
  document.body.append(result);
}, 900);
</script>"""
    completed = browser_file_dom(page.replace("<head>", "<head>" + setup).replace("</body>", probe + "</body>"), tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="blankMapProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_mind_map_restores_and_saves_layout_mode(tmp_path: Path) -> None:
    document = empty_mind_map()
    document["layout_mode"] = "repack"
    document["nodes"] = [
        {"id": "root", "text": "Root", "parent_id": None, "order": 0, "x": 80, "y": 80},
        {"id": "first", "text": "First", "parent_id": "root", "order": 0, "x": 80, "y": 80},
        {"id": "second", "text": "Second", "parent_id": "root", "order": 1, "x": 80, "y": 80},
    ]
    page, _ = render_editable_mind_map_html(
        {"path": "/tmp/layout.mindmap.json", "revision": "one", "document": normalize_mind_map(document)},
        context_id="workspace", connection_id="connection",
    )
    setup = """<script>
localStorage.setItem('electroboy:editable-mind-map:/tmp/layout.mindmap.json:view',
  JSON.stringify({layoutMode:'local'}));
let savedMode = '';
window.fetch = async (_url, options) => {
  const document = JSON.parse(options.body).document;
  savedMode = document.layout_mode;
  return {ok:true, json:async () => ({revision:'two', document})};
};
</script>"""
    probe = """<script>
const opened = window.layoutTest.mode() === 'repack';
const first = document.querySelector('[data-id="first"]');
const second = document.querySelector('[data-id="second"]');
const arranged = first.style.top !== second.style.top;
window.layoutTest.set('local');
const changed = window.layoutTest.mode() === 'local';
window.layoutTest.undo();
const undone = window.layoutTest.mode() === 'repack';
window.layoutTest.redo();
const redone = window.layoutTest.mode() === 'local';
setTimeout(() => {
  const result = document.createElement('div'); result.id = 'layoutProbe';
  result.dataset.result = String(opened && arranged && changed && undone && redone && savedMode === 'local');
  document.body.append(result);
}, 900);
</script>"""
    page = page.replace("    restoreView(); render();", "    window.layoutTest = {set: setLayoutMode, undo, redo, mode: () => layoutMode};\n    restoreView(); render();")
    completed = browser_file_dom(page.replace("<head>", "<head>" + setup).replace("</body>", probe + "</body>"), tmp_path)
    assert completed.returncode == 0, completed.stderr
    assert '<div id="layoutProbe" data-result="true"></div>' in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_editable_mind_map_drag_preserves_and_reparents(tmp_path: Path) -> None:
    document = empty_mind_map()
    document["nodes"] = [
        {"id": "root", "text": "Root", "parent_id": None, "order": 0,
         "x": 180, "y": 100, "links": []},
        {"id": "child-a", "text": "Child A", "parent_id": "root", "order": 0,
         "side": "right", "x": 470, "y": 100, "links": []},
        {"id": "grandchild", "text": "Grandchild", "parent_id": "child-a",
         "order": 0, "side": "right", "x": 760, "y": 100, "links": []},
        {"id": "child-b", "text": "Child B", "parent_id": "root", "order": 1,
         "side": "right", "x": 470, "y": 260, "links": []},
        {"id": "far-branch", "text": "Far branch", "parent_id": "root",
         "order": 2, "side": "left", "x": -250, "y": 760, "links": []},
        {"id": "free-root", "text": "Free root", "parent_id": None, "order": 1,
         "x": 180, "y": 390, "links": []},
        {"id": "free-root-right", "text": "Free root right", "parent_id": None,
         "order": 2, "x": 20, "y": 390, "links": []},
    ]
    page, _status = render_editable_mind_map_html(
        {"path": "/tmp/planning.mindmap.json", "revision": "one", "document": document},
        context_id="workspace-one",
        connection_id="connection-one",
    )
    probe = """
<script>
window.fetch = async (_url, options) => ({
  ok: true,
  json: async () => ({ revision: 'two', document: JSON.parse(options.body).document }),
});
const canvas = document.getElementById('canvas');
let pointerId = 100;
function node(id) {
  return document.querySelector(`[data-id="${CSS.escape(id)}"]`);
}
function startDrag(id, xRatio = .5) {
  const element = node(id);
  const rect = element.getBoundingClientRect();
  const x = rect.left + rect.width * xRatio;
  const y = rect.top + rect.height / 2;
  pointerId += 1;
  element.dispatchEvent(new PointerEvent('pointerdown', {
    button: 0, pointerId, clientX: x, clientY: y, bubbles: true,
  }));
  return { x, y };
}
function moveDrag(x, y) {
  canvas.dispatchEvent(new PointerEvent('pointermove', {
    button: 0, pointerId, clientX: x, clientY: y, bubbles: true,
  }));
}
function finishDrag(x, y) {
  canvas.dispatchEvent(new PointerEvent('pointerup', {
    button: 0, pointerId, clientX: x, clientY: y, bubbles: true,
  }));
}
function mapHasNoNodeOverlap() {
  const boxes = Array.from(document.querySelectorAll('.node')).map((element) => ({
    left: Number.parseFloat(element.style.left),
    top: Number.parseFloat(element.style.top),
    right: Number.parseFloat(element.style.left) + element.offsetWidth,
    bottom: Number.parseFloat(element.style.top) + element.offsetHeight,
  }));
  return boxes.every((box, index) => boxes.slice(index + 1).every((other) =>
    box.right <= other.left || other.right <= box.left
      || box.bottom <= other.top || other.bottom <= box.top));
}

const freeformLayoutInitiallyPressed = document.querySelector(
  '[data-action="layout-local"]').getAttribute('aria-pressed') === 'true';
document.querySelector('[data-action="layout-repack"]').click();
const repackLayoutPressed = document.querySelector(
  '[data-action="layout-repack"]').getAttribute('aria-pressed') === 'true';
document.querySelector('[data-action="layout-local"]').click();
const storedLayoutView = JSON.parse(localStorage.getItem(
  'electroboy:editable-mind-map:/tmp/planning.mindmap.json:view'));
const localLayoutPersisted = storedLayoutView.layoutMode === 'local';
const farBranchPosition = {
  x: node('far-branch').style.left,
  y: node('far-branch').style.top,
};

const childStart = startDrag('child-a');
moveDrag(childStart.x + 35, childStart.y - 80);
finishDrag(childStart.x + 35, childStart.y - 80);
const emptyMoveKeptParent = node('child-a').dataset.parentId === 'root';
const rightBranchReflowed = node('grandchild').dataset.side === 'right'
  && Number.parseFloat(node('grandchild').style.left)
    > Number.parseFloat(node('child-a').style.left);

const childPosition = {
  x: node('child-a').style.left,
  y: node('child-a').style.top,
};
startDrag('child-a');
let targetRect = node('root').getBoundingClientRect();
moveDrag(targetRect.right - 2, targetRect.top + targetRect.height / 2);
const existingChildIntent = node('root').classList.contains('drop-child-right');
finishDrag(targetRect.right - 2, targetRect.top + targetRect.height / 2);
const existingChildNoop = node('child-a').style.left === childPosition.x
  && node('child-a').style.top === childPosition.y
  && node('child-a').dataset.parentId === 'root';

startDrag('child-a');
targetRect = node('root').getBoundingClientRect();
const emptyLeftPosition = targetRect.left - 150;
moveDrag(emptyLeftPosition, targetRect.top + targetRect.height / 2);
const emptyFlipHadNoDropTarget = !node('root').classList.contains('drop-target');
finishDrag(emptyLeftPosition, targetRect.top + targetRect.height / 2);
const rootBranchFlipped = node('child-a').dataset.side === 'left'
  && node('grandchild').dataset.side === 'left'
  && Number.parseFloat(node('root').style.left)
    > Number.parseFloat(node('child-a').style.left)
  && Number.parseFloat(node('child-a').style.left)
    > Number.parseFloat(node('grandchild').style.left);

startDrag('free-root');
targetRect = node('root').getBoundingClientRect();
moveDrag(targetRect.left + 2, targetRect.top + targetRect.height / 2);
const leftChildIntent = node('root').classList.contains('drop-child-left');
finishDrag(targetRect.left + 2, targetRect.top + targetRect.height / 2);
const leftChildAttached = node('free-root').dataset.parentId === 'root'
  && node('free-root').dataset.side === 'left'
  && Number.parseFloat(node('free-root').style.left)
    < Number.parseFloat(node('root').style.left);

startDrag('free-root-right', .95);
targetRect = node('root').getBoundingClientRect();
const pointerOutsideTarget = targetRect.right + 40;
moveDrag(pointerOutsideTarget, targetRect.top + targetRect.height / 2);
const rightChildIntent = node('root').classList.contains('drop-child-right');
finishDrag(pointerOutsideTarget, targetRect.top + targetRect.height / 2);
const rightChildAttached = node('free-root-right').dataset.parentId === 'root'
  && node('free-root-right').dataset.side === 'right'
  && Number.parseFloat(node('free-root-right').style.left)
    > Number.parseFloat(node('root').style.left);

startDrag('child-b');
targetRect = node('child-a').getBoundingClientRect();
moveDrag(targetRect.left + targetRect.width / 2, targetRect.top + 2);
const siblingIntent = node('child-a').classList.contains('drop-sibling-before');
finishDrag(targetRect.left + targetRect.width / 2, targetRect.top + 2);
const siblingInsertedBefore = node('child-b').dataset.parentId === 'root'
  && Number(node('child-b').dataset.order) < Number(node('child-a').dataset.order)
  && Number.parseFloat(node('child-b').style.top)
    < Number.parseFloat(node('child-a').style.top);
const siblingReflowHasNoOverlap = mapHasNoNodeOverlap();
const localLayoutPreservedFarBranch = node('far-branch').style.left
  === farBranchPosition.x && node('far-branch').style.top === farBranchPosition.y;

startDrag('child-b');
targetRect = node('child-a').getBoundingClientRect();
moveDrag(targetRect.left + targetRect.width / 2, targetRect.bottom - 2);
const siblingAfterIntent = node('child-a').classList.contains('drop-sibling-after');
finishDrag(targetRect.left + targetRect.width / 2, targetRect.bottom - 2);
const siblingInsertedAfter = Number(node('child-b').dataset.order)
  > Number(node('child-a').dataset.order)
  && Number.parseFloat(node('child-b').style.top)
    > Number.parseFloat(node('child-a').style.top);
const leftEdgeCoordinates = document.querySelector('[data-target-id="free-root"]')
  .getAttribute('d').match(/-?\\d+(?:\\.\\d+)?/g).map(Number);
const leftConnectorFacesOutward = leftEdgeCoordinates[0] > leftEdgeCoordinates[6];

node('root').click();
canvas.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }));
const automaticRootChildSide = document.querySelector('.node.focused').dataset.side;
document.querySelector('.node textarea').dispatchEvent(new KeyboardEvent('keydown', {
  key: 'Enter', bubbles: true,
}));

const result = document.createElement('div');
result.id = 'mindMapDragProbe';
result.dataset.freeformLayoutInitiallyPressed = String(freeformLayoutInitiallyPressed);
result.dataset.repackLayoutPressed = String(repackLayoutPressed);
result.dataset.localLayoutPersisted = String(localLayoutPersisted);
result.dataset.localLayoutPreservedFarBranch = String(localLayoutPreservedFarBranch);
result.dataset.emptyMoveKeptParent = String(emptyMoveKeptParent);
result.dataset.rightBranchReflowed = String(rightBranchReflowed);
result.dataset.existingChildIntent = String(existingChildIntent);
result.dataset.existingChildNoop = String(existingChildNoop);
result.dataset.emptyFlipHadNoDropTarget = String(emptyFlipHadNoDropTarget);
result.dataset.rootBranchFlipped = String(rootBranchFlipped);
result.dataset.leftChildIntent = String(leftChildIntent);
result.dataset.leftChildAttached = String(leftChildAttached);
result.dataset.rightChildIntent = String(rightChildIntent);
result.dataset.rightChildAttached = String(rightChildAttached);
result.dataset.nodeBasedDrop = String(pointerOutsideTarget > targetRect.right
  && rightChildIntent);
result.dataset.siblingIntent = String(siblingIntent);
result.dataset.siblingInsertedBefore = String(siblingInsertedBefore);
result.dataset.siblingReflowHasNoOverlap = String(siblingReflowHasNoOverlap);
result.dataset.siblingAfterIntent = String(siblingAfterIntent);
result.dataset.siblingInsertedAfter = String(siblingInsertedAfter);
result.dataset.leftConnectorFacesOutward = String(leftConnectorFacesOutward);
result.dataset.automaticRootChildSide = automaticRootChildSide;
result.dataset.edges = String(document.querySelectorAll('.edge').length);
document.body.append(result);
</script>
"""
    completed = browser_file_dom(page.replace("</body>", f"{probe}</body>"), tmp_path)

    assert completed.returncode == 0, completed.stderr
    assert (
        '<div id="mindMapDragProbe" data-freeform-layout-initially-pressed="true" '
        'data-repack-layout-pressed="true" '
        'data-local-layout-persisted="true" '
        'data-local-layout-preserved-far-branch="true" '
        'data-empty-move-kept-parent="true" '
        'data-right-branch-reflowed="true" data-existing-child-intent="true" '
        'data-existing-child-noop="true" data-empty-flip-had-no-drop-target="true" '
        'data-root-branch-flipped="true" '
        'data-left-child-intent="true" '
        'data-left-child-attached="true" data-right-child-intent="true" '
        'data-right-child-attached="true" data-node-based-drop="true" '
        'data-sibling-intent="true" '
        'data-sibling-inserted-before="true" data-sibling-reflow-has-no-overlap="true" '
        'data-sibling-after-intent="true" '
        'data-sibling-inserted-after="true" '
        'data-left-connector-faces-outward="true" '
        'data-automatic-root-child-side="right" data-edges="7"></div>'
        in completed.stdout
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_browser_shell_has_clean_empty_workflow_state(tmp_path: Path) -> None:
    root = tmp_path / "core-service"
    save_workflow_config(root, WorkflowConfig(enabled_builtins=()))
    completed = browser_dom(
        create_server(root, port=0),
        tmp_path / "core-chrome-profile",
    )

    assert completed.returncode == 0, completed.stdout
    assert "No workflows are installed or enabled." in completed.stdout
    assert 'data-stage="requirements"' not in completed.stdout
    assert 'class="creative-binder"' not in completed.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_launch_choosers_share_layout_and_clear_history(tmp_path: Path) -> None:
    source = Path(__file__).resolve().parents[1] / "src/electroboy"
    service = source / "assets/service"
    shared = (source / "modules/assets/agent-pane-tools.js").read_text()
    styles = (service / "css/shell.css").read_text()
    styles += (service / "css/pane-tools.css").read_text()
    wrappers = []
    for path, name in (
        (source / "workflows/software/assets/frontend.js", "chooseAdHocSession"),
        (source / "workflows/creative_writing/assets/frontend.js", "chooseCreativeAgentSession"),
        (service / "pane-window.html", "choosePaneCreativeAgentSession"),
    ):
        script = path.read_text()
        start = script.index(f"    function {name}(")
        end = script.index("\n    }", start) + len("\n    }")
        wrappers.append(script[start:end])

    probe = """
const contextId = "workspace";
const runtimeApi = {getState: () => ({contextId})};
const contextUrl = path => path;
const requests = [];
const original = ["ses_one", "ses_two", "ses_three"].map(provider_session_id => ({provider_session_id}));
let sessions;
window.fetch = async (path, options = {}) => {
  if (path === "/api/workspaces/agent-config") {
    return {ok: true, json: async () => ({backend: "opencode", backends: ["opencode", "ai-opencode"]})};
  }
  if (options.method === "POST") {
    const body = JSON.parse(options.body);
    requests.push({path, ...body});
    sessions = sessions.filter(session => !body.session_ids.includes(session.provider_session_id));
    return {ok: true, json: async () => ({cleared: body.session_ids, failed: []})};
  }
  return {ok: true, json: async () => ({sessions})};
};
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
(async () => {
  let layout;
  for (const [open, endpoint, binary, scope] of [
    [() => chooseAdHocSession({agentBinary: "ai-opencode"}), "/api/agents/ad-hoc/sessions/clear",
      "ai-opencode", undefined],
    [() => chooseCreativeAgentSession({agentBinary: "ai-opencode"}), "/api/creative/agent/sessions/clear",
      "ai-opencode", "general"],
    [() => choosePaneCreativeAgentSession({type: "document", path: "chapter.md"}),
      "/api/creative/agent/sessions/clear", "opencode", "document"],
  ]) {
    sessions = [...original];
    const choice = open();
    let launchError;
    choice.catch(error => { launchError = error; });
    await tick();
    if (launchError) throw launchError;
    const dialog = document.querySelector(".agent-session-chooser:modal");
    if (!dialog) throw Error("The session chooser did not open");
    if (dialog.querySelector("select, .agent-launch-selection")) {
      throw Error("The session chooser contains a duplicate Agent control");
    }
    const legend = dialog.querySelector("legend").getBoundingClientRect();
    const list = dialog.querySelector(".ad-hoc-session-list").getBoundingClientRect();
    const fieldset = dialog.querySelector("fieldset").getBoundingClientRect();
    const footer = dialog.querySelector(".ad-hoc-session-footer").getBoundingClientRect();
    if (legend.bottom > list.top || fieldset.bottom > footer.top || list.top >= fieldset.bottom) {
      throw Error(`Session layout overlaps: ${[legend.bottom, list.top, fieldset.bottom, footer.top]}`);
    }
    const markup = dialog.innerHTML;
    if (layout && layout !== markup) throw Error("The launch dialogs render different controls");
    layout = markup;

    const clear = dialog.querySelector(".ad-hoc-clear-open");
    clear.click();
    const history = dialog.querySelector(".ad-hoc-clear-dialog:modal");
    const confirm = history.querySelector(".ad-hoc-clear-confirm");
    const deleteBox = history.querySelector(".ad-hoc-delete-history");
    if (!confirm.disabled || deleteBox.checked) throw Error("Unsafe clearing defaults");
    history.querySelectorAll(".ad-hoc-clear-list input")[1].click();
    await confirm.onclick();
    const request = requests.at(-1);
    if (request.path !== endpoint || request.agent_binary !== binary || request.scope !== scope
        || request.session_ids.join() !== "ses_two" || request.delete_history
        || (scope === "document" && request.active_target.path !== "chapter.md")) {
      throw Error("Wrong history request");
    }
    clear.click();
    history.querySelector(".ad-hoc-clear-select-all").click();
    deleteBox.click();
    if (history.querySelector(".ad-hoc-delete-warning").hidden) throw Error("Missing deletion warning");
    await confirm.onclick();
    if (requests.at(-1).session_ids.join() !== "ses_one,ses_three" || !requests.at(-1).delete_history) {
      throw Error("Delete history request did not include the remaining sessions");
    }
    dialog.querySelector(".ad-hoc-session-name").value = "New launch";
    dialog.querySelector(".ad-hoc-session-submit").click();
    const launch = await choice;
    if (launch.agentBinary !== binary || !launch.startNew || launch.name !== "New launch") {
      throw Error("The launch did not use the selected agent and session name");
    }
    sessions = [...original];
    const resume = open();
    await tick();
    const resumedDialog = document.querySelector(".agent-session-chooser:modal");
    resumedDialog.querySelector('input[value="ses_one"]').click();
    resumedDialog.querySelector(".ad-hoc-session-submit").click();
    const resumed = await resume;
    if (resumed.agentBinary !== binary || resumed.startNew || resumed.providerSessionId !== "ses_one") {
      throw Error("The selected provider session was not resumed");
    }
  }
  document.body.dataset.result = "passed";
})().catch(error => { document.body.dataset.result = error.message; });
"""
    completed = browser_file_dom(
        "<!doctype html><style>" + styles + "</style><body><script>"
        + shared + "\n".join(wrappers) + probe + "</script>",
        tmp_path,
    )
    assert completed.returncode == 0, completed.stderr
    assert '<body data-result="passed">' in completed.stdout, (
        completed.stdout.rsplit("<body", 1)[-1].split(">", 1)[0]
    )


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_markdown_html_preview_runs_in_an_opaque_frame(tmp_path: Path) -> None:
    from electroboy.modules.document_service import document_target_html

    package = Path(__file__).resolve().parents[1] / "src/electroboy"
    (tmp_path / "README.md").write_text("![Layers](layers.html)", encoding="utf-8")
    (tmp_path / "layers.html").write_text(
        """<aside>Controls</aside><main><svg width="100%" viewBox="0 0 800 400"></svg></main>
        <script>
          addEventListener("load", () => {
            let isolated = false;
            try { parent.document.title } catch { isolated = true }
            parent.postMessage({
              isolated,
              hidden: getComputedStyle(document.querySelector("aside")).display === "none",
              selected: document.querySelector("svg").hasAttribute("data-preview-content"),
              theme: document.documentElement.dataset.electroboyMode
            }, "*");
          });
        </script>""",
        encoding="utf-8",
    )
    page, _ = document_target_html(tmp_path, "README.md", embedded=True)
    viewer = (package / "modules/assets/html-preview.js").as_uri()
    theme = (package / "assets/service/js/core/theme.js").as_uri()
    page = page.replace("/assets/service/js/modules/html-preview.js", viewer)
    page = page.replace("<head>", f'<head><script src="{theme}"></script>')
    page = page.replace("</body>", """
      <script>
        addEventListener("message", ({data, origin}) => {
          if (origin === "null" && data.isolated && data.hidden &&
              data.selected && data.theme === "dark") {
            document.title = "sandboxed preview ready";
          }
        });
      </script></body>""")
    result = browser_file_dom(page, tmp_path)
    assert result.returncode == 0, result.stderr
    assert "<title>sandboxed preview ready</title>" in result.stdout


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_sidebar_menu_captures_selection_and_opens_independent_window(tmp_path):
    asset = Path(__file__).resolve().parents[1] / "src/electroboy/modules/assets/agent-sidebar.js"
    page = """<!doctype html><div id="host">highlight me</div><script>""" + asset.read_text() + """
    const host = document.getElementById("host");
    let session = { session_id: "root", interactive: true, status: "running", metadata: {provider:"codex"} };
    const requests = [], targets = [], errors = [];
    window.open = () => ({ sessionStorage, location: {replace: url => targets.push(new URL(url))} });
    window.ElectroBoyInputHistory = {loadEntries: scope =>
      scope.localSessionId === "child1" ? ["older", "Recent discussion"] : []};
    window.fetch = async (_, options) => {
      requests.push(JSON.parse(options.body));
      return {ok: true, json: async () => ({session_id: "child" + requests.length})};
    };
    ElectroBoyAgentSidebar.install(host, {getSelection: () => window.getSelection().toString()}, {
      current: () => session, paneUrl: () => "/pane/agent?workspace_id=w&pane_instance_id=old",
      historyScope: () => ({projectRoot: "/project", localSessionId: session.session_id}),
      contextUrl: url => url, refresh: () => {}, error: text => errors.push(text),
    });
    async function choose(label) {
      host.dispatchEvent(new MouseEvent("mousedown", {button:2}));
      window.getSelection().removeAllRanges();
      host.dispatchEvent(new MouseEvent("contextmenu", {button:2}));
      const click = name => [...document.querySelectorAll("button")].find(b => b.textContent === name).click();
      click("Open Sidebar");
      click(label);
      await new Promise(resolve => setTimeout(resolve, 10));
    }
    (async () => {
      window.getSelection().selectAllChildren(host);
      await choose("Inherit entire context");
      session.session_id = "child1";
      await choose("Summary");
      function title(id) {
        const header = document.createElement("span");
        header.textContent = "AI Agent";
        document.body.append(header);
        ElectroBoyAgentSidebar.installTitle(header, id);
        return header;
      }
      const first = title("child1");
      if (first.textContent !== "AI Agent: highlight me" ||
          title("child2").querySelector("span").textContent !== "Recent discussion") return;
      first.dispatchEvent(new MouseEvent("dblclick"));
      const editor = first.querySelector("input");
      editor.value = "New topic";
      editor.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter"}));
      if (title("child1").querySelector("span").textContent !== "New topic") return;
      first.dispatchEvent(new MouseEvent("dblclick"));
      first.querySelector("input").value = "Cancelled";
      first.querySelector("input").dispatchEvent(new KeyboardEvent("keydown", {key: "Escape"}));
      if (first.querySelector("span").textContent !== "New topic") return;
      if (requests.some(request => "title" in request || "topic" in request) ||
          targets.some(url => url.searchParams.has("title") || url.searchParams.has("topic"))) return;
      window.open = () => null;
      await choose("Summary");
      if (requests.length === 2 && requests[0].focus === "highlight me" && requests[0].mode === "inherit"
          && requests[1].focus === "" && requests[1].mode === "summary" && requests[1].parent_session_id === "child1"
          && targets.every((url,i) => url.pathname === "/pane/agent" && url.searchParams.get("sidebar") === "1"
              && !url.searchParams.has("pane_instance_id") && url.searchParams.get("session_id") === "child" + (i+1))
          && errors.length === 1 && errors[0].includes("popups")) document.body.dataset.result = "passed";
    })();
    </script>"""
    result = browser_page_dom(page, tmp_path / "sidebar-chrome")
    assert 'data-result="passed"' in result.stdout, result.stderr


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_shared_picker_routes_concurrent_requests() -> None:
    asset = Path(__file__).resolve().parents[1] / "src/electroboy/modules/assets/file-picker.js"
    script = r"""
const assert = require('node:assert/strict');
const popups = [], listeners = new Set();
global.location = new URL('http://localhost/');
global.window = {
  open() {
    const popup = {location:{replace(url){popup.url = new URL(url, location)}},
                   close(){this.closed = true}};
    popups.push(popup);
    return popup;
  },
  addEventListener(type, fn) {if (type === 'message') listeners.add(fn)},
  removeEventListener(type, fn) {listeners.delete(fn)}
};
require(process.argv[1]);
const picker = window.ElectroBoyFilePicker;
(async () => {
  const file = picker.pickFile({path:Promise.resolve('/a'), projectRoot:'/project'});
  const folder = picker.pickFolder({projectRoot:async () => '/b', contextUrl:url => url + '&context_id=test'});
  await new Promise(resolve => setImmediate(resolve));
  const [a,b] = popups;
  assert.equal(a.url.searchParams.get('path'), '/a');
  assert.equal(a.url.searchParams.get('history_project'), '/project');
  assert.equal(b.url.searchParams.get('path'), '/b');
  assert.equal(b.url.searchParams.get('history_project'), '/b');
  assert.equal(b.url.searchParams.get('context_id'), 'test');
  const send = (popup, source=popup, origin=location.origin, changes={}) => {
    const data = {...Object.fromEntries(popup.url.searchParams),
                  type:'electroboy-file-browser-select', ...changes};
    for (const fn of listeners) fn({data, source, origin});
  };
  send(a,b);
  send(a,a,'http://wrong');
  send(a,a,location.origin,{selection_channel:'wrong'});
  send(a,a,location.origin,{mode:'folder-open'});
  assert.equal(listeners.size,2);
  send(b);
  send(a);
  assert.deepEqual(await Promise.all([file,folder]),['/a','/b']);
  const cancelled = picker.pickFolder();
  popups.at(-1).close();
  assert.equal(await cancelled,null);
  await assert.rejects(picker.pickFile({contextUrl(){throw Error('failed')}}), /failed/);
  window.open = () => null;
  await assert.rejects(picker.pickFile(), /blocked/);
  assert.equal(listeners.size,0);
})();
"""
    subprocess.run([NODE, "-e", script, str(asset)], check=True, timeout=5)


@pytest.mark.skipif(CHROME is None, reason="headless Chrome is not installed")
def test_media_collection_grid_and_popout(tmp_path: Path) -> None:
    assets = Path(__file__).resolve().parents[1] / "src/electroboy/modules/assets"
    pane = (assets / "media-pane.js").read_text()
    page = """<!doctype html><body><header></header><main style="width:750px;height:450px">
    </main><aside></aside><script>""" + read_service_tools() + pane + r"""
(async () => {
  const check = (value, message) => { if (!value) throw Error(message); };
  const wait = () => new Promise(resolve => setTimeout(resolve, 10));
  const host = document.querySelector('main');
  const title = document.querySelector('header');
  const tools = document.querySelector('aside');
  const click = name => tools.querySelector('button[title="' + name + '"]').click();
  const errors = [];
  window.alert = message => errors.push(message);
  async function pickWithHistory(options, path) {
    check(await options.projectRoot() === '/project', 'missing picker history project');
    return path;
  }
  window.ElectroBoyFilePicker = {
    pickFile: options => pickWithHistory(options, '/two/a.svg'),
    pickFolder: options => pickWithHistory(options, '/two')
  };
  let fail = true, popped = false;
  window.fetch = async url => {
    const offset = new URL(url, location).searchParams.get('offset');
    const first = {entries:[
      {path:'/two/a.svg',type:'file'}, {path:'/two/b.JPG',type:'file'},
      {path:'/two/readme.txt',type:'file'}, {path:'/two/sub.png',type:'directory'}
    ],next_offset:4};
    if (offset === '4' && fail) throw Error('failed page');
    return {ok:true,json:async () => offset === '0' ? first :
      {entries:[{path:'/two/movie.webm',type:'file'}],next_offset:null}};
  };
  function mount(initialPath) {
    tools.replaceChildren();
    window.ElectroBoyMediaPane.mount({
      host, title, initialPath, pop:()=>{popped=true}, project:async()=>({active_project_root:'/project'}),
      contextUrl:url=>url, controller:{addSection(){
        const section=document.createElement('div'); tools.append(section); return section;
      }}
    });
    return title.querySelector('select');
  }
  history.replaceState(null,'','/?pane_instance_id=sample');
  const select=mount('/one/a.svg');
  const previous=host.querySelector('[aria-keyshortcuts="ArrowLeft"]');
  const next=host.querySelector('[aria-keyshortcuts="ArrowRight"]');
  const arrow=(key, target=document.body, options={}) => target.dispatchEvent(
    new KeyboardEvent('keydown', {key, bubbles:true, cancelable:true, ...options})
  );
  check(previous.hidden && next.hidden && arrow('ArrowRight'), 'single file navigation');
  click('Open'); await wait(); click('Open'); await wait();
  check(select.length===2 && select.options[0].text==='/one/a.svg', 'duplicates');
  check(!previous.hidden && !next.hidden, 'missing chevrons');
  check(!arrow('ArrowRight') && select.value==='/one/a.svg','next wraps');
  check(!arrow('ArrowLeft') && select.value==='/two/a.svg','previous wraps');
  previous.click();
  check(select.value==='/one/a.svg','previous click');
  next.click();
  check(select.value==='/two/a.svg','next click');
  check(arrow('ArrowLeft', select) && arrow('ArrowLeft', document.body, {altKey:true}),
        'dropdown or browser shortcut intercepted');
  click('Open Folder'); await wait();
  check(errors[0]==='failed page' && select.length===2, 'partial import');
  fail=false;
  click('Open Folder'); await wait(); click('Open Folder'); await wait();
  check(select.length===4 && select.options[3].value==='/two/movie.webm','folder order');
  const grid=()=>host.querySelector('.media-grid');
  check(previous.hidden && next.hidden && arrow('ArrowLeft'), 'grid navigation');
  check(grid().children.length===4 && grid().querySelector('video').controls,'grid');
  grid().querySelector('video').click();
  check(grid(), 'player activation');
  const before=grid().style.transform;
  grid().dispatchEvent(new WheelEvent('wheel',{bubbles:true,deltaY:-180,clientX:50,clientY:80}));
  const zoom=grid().style.transform;
  check(zoom!==before,'zoom');
  grid().querySelector('button').click();
  check(!grid() && select.value==='/one/a.svg','image activation');
  title.querySelector('[title="Grid"]').click();
  check(grid().style.transform===zoom,'restore zoom');
  grid().lastChild.querySelector('button').click();
  check(!grid() && select.value==='/two/movie.webm','video activation');
  const video=document.createElement('video');
  host.append(video);
  check(arrow('ArrowLeft', video) && select.value==='/two/movie.webm','native video seeking');
  video.remove();
  arrow('ArrowLeft');
  check(select.value==='/two/b.JPG','previous in mixed collection');
  arrow('ArrowRight');
  title.querySelector('[title="Grid"]').click();
  click('Pop');
  history.replaceState(null,'','/?popped=1&media_source=sample');
  const restored=mount('');
  check(popped && restored.length===4 && restored.value===select.value,'pop');
  check(grid().style.transform===zoom,'popup zoom');
  click('Close');
  check(restored.value==='/two/b.JPG','neighbor');
  click('Close'); click('Close'); click('Close');
  check(restored.disabled && !grid() && !host.querySelector('video'),'close all');
  document.body.dataset.result='passed';
})().catch(e=>document.body.dataset.result=e.message);
</script></body>"""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(page.encode())

    result = browser_dom(ThreadingHTTPServer(("127.0.0.1", 0), Handler), tmp_path / "profile")
    assert 'data-result="passed"' in result.stdout, result.stdout[:2000]
