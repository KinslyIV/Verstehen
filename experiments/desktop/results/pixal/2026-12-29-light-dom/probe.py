"""Use the corrected desktop harness to measure only opening, scrolling and leaving a lesson."""

import json
import os
import sys
from pathlib import Path

from bench import environment, launcher, run
from bench import seed as seed_module
from bench.launcher import become_subreaper
from bench.scenarios import THREAD, Scenarios

profile = r"""(() => {
    const thread = THREAD;
    const ownership = [
        ['Mermaid SVG', '[data-testid="md-mermaid"] svg'],
        ['Plan SVG', '[data-testid="plan-block"] svg'],
        ['KaTeX HTML', '.katex-html'],
        ['KaTeX MathML', '.katex-mathml'],
        ['KaTeX wrappers', '.katex, .katex-display'],
        ['Shiki token and line markup', '.code-block pre'],
        ['Message and block chrome', '[data-testid="message-footer"], [data-testid="user-message-footer"], .code-block, div:has(> button[aria-label="Copy TeX"]), button, [role="tooltip"]'],
        ['Markdown prose and wrappers', '.markdown'],
        ['Thread and other lesson UI', '[data-slot="message-scroller-viewport"]'],
    ];
    const owners = new Map(ownership.toReversed().flatMap(([label, selector], i) =>
        Array.from(thread.querySelectorAll(selector), el => [el, [ownership.length - 1 - i, label]])
    ));
    const counts = Object.fromEntries(ownership.map(([label]) =>
        [label, {elements:0, text:0, comments:0, emptyText:0, other:0}]));
    const rowCounts = [];
    const viewport = thread.getBoundingClientRect();
    function walk(node, owner, row) {
        const match = owners.get(node);
        if (match && match[0] < owner[0]) owner = match;
        const kind = node.nodeType === 1 ? 'elements' : node.nodeType === 8 ? 'comments' :
            node.nodeType === 3 ? (node.data.length ? 'text' : 'emptyText') : 'other';
        if (node.nodeType === 1 && node.matches('[data-slot="message-scroller-item"]')) {
            const rect = node.getBoundingClientRect();
            row = {
                nodes: 0,
                visible: rect.top < viewport.bottom && rect.bottom > viewport.top,
                near: rect.top < viewport.bottom + viewport.height && rect.bottom > viewport.top - viewport.height
            };
            rowCounts.push(row);
        }
        counts[owner[1]][kind]++;
        if (row) row.nodes++;
        for (const child of node.childNodes) walk(child, owner, row);
    }
    walk(thread, [ownership.length - 1, ownership.at(-1)[0]], null);
    return {
        counts,
        rows: rowCounts.length,
        visibleRows: rowCounts.filter(row => row.visible).length,
        totalRowNodes: rowCounts.reduce((n, row) => n + row.nodes, 0),
        visibleRowNodes: rowCounts.filter(row => row.visible).reduce((n, row) => n + row.nodes, 0),
        nearRowNodes: rowCounts.filter(row => row.near).reduce((n, row) => n + row.nodes, 0),
        math: thread.querySelectorAll('.katex').length,
        code: thread.querySelectorAll('.code-block').length,
        highlightedCode: thread.querySelectorAll('.code-block:has(.code-line span[style])').length,
        cspViolations: window.__lightDomCsp ?? [],
        mermaid: thread.querySelectorAll('[data-testid="md-mermaid"] svg').length,
        plan: thread.querySelectorAll('[data-testid="plan-block"] svg').length
    };
})()""".replace("const thread = THREAD;", f"const thread = {THREAD};")

find_probe = r"""(() => {
    const selection = getSelection();
    const needles = ['f(x)', '∫', '\\frac', 'slope_150', 'LONG-LESSON-END'];
    const results = {};
    for (const needle of needles) {
        selection.collapse(document.body, 0);
        const counts = {html:0, mathml:0, other:0};
        for (let index = 0; index < 24 && window.find(needle, true, false, false); index++) {
            const parent = selection.anchorNode?.parentElement;
            const key = parent?.closest('.katex-mathml') ? 'mathml' : parent?.closest('.katex-html') ? 'html' : 'other';
            counts[key]++;
        }
        results[needle] = counts;
    }
    selection.removeAllRanges();
    return results;
})()"""

repository = Path.cwd()
launcher.REPOSITORY = repository
environment.REPOSITORY = repository
seed_module.REPOSITORY = repository


def spa_hash():
    spa = Path(os.environ["LIGHT_DOM_SPA"])
    return environment.file_hash(
        *sorted(path for path in spa.rglob("*") if path.is_file())
    )


environment.app_build_hash = spa_hash

app_environment = run.app_environment


def with_spa_override(*args):
    env = app_environment(*args)
    env["VERSTEHEN_SPA_DIR"] = os.environ["LIGHT_DOM_SPA"]
    return env


run.app_environment = with_spa_override


def scenarios(page, record, manifest, server, options, output):
    script = Scenarios(page, record, manifest, server)
    with record.phase("idle", 0):
        page.sleep(options.idle)

    def wait_for_all_content():
        page.wait_for(
            f"{THREAD}.querySelectorAll('.katex').length >= 300 && "
            f"{THREAD}.querySelectorAll('.code-block').length >= 30",
            "all 150 seeded lesson exchanges mounted",
            60,
        )

    if os.environ.get("LIGHT_DOM_PROFILE"):
        page.evaluate("""(() => {
            window.__lightDomCsp = [];
            document.addEventListener('securitypolicyviolation', event => {
                window.__lightDomCsp.push({
                    directive: event.effectiveDirective,
                    blocked: event.blockedURI,
                });
            });
        })()""")
    with record.phase("lesson-open", 0):
        started = record.now()
        script.lesson_open(0)
        wait_for_all_content()
        record.timing("full_lesson_mount_ms", (record.now() - started) * 1000)
    if os.environ.get("LIGHT_DOM_PROFILE"):
        (output / "nodes.json").write_text(json.dumps(page.evaluate(profile), indent=2))
    with record.phase("lesson-scroll", 0):
        script.lesson_scroll(0)
    script.close_heavy(0, options.settle)
    with record.phase("switch", 0):
        script.switch(0)
    if os.environ.get("LIGHT_DOM_FIND"):
        with record.phase("find-probe", 0):
            script.lesson_open(0)
            wait_for_all_content()
            (output / "find.json").write_text(
                json.dumps(page.evaluate(find_probe), indent=2)
            )
            if os.environ.get("LIGHT_DOM_STRIP_MATHML"):
                removed = page.evaluate(f"""(() => {{
                    const nodes = [...{THREAD}.querySelectorAll('.katex-mathml')];
                    let count = 0;
                    for (const node of nodes) {{
                        const walker = document.createTreeWalker(node, NodeFilter.SHOW_ALL);
                        do count++; while (walker.nextNode());
                        node.remove();
                    }}
                    return count;
                }})()""")
                result = {"removed": removed, "matches": page.evaluate(find_probe)}
                (output / "find-without-mathml.json").write_text(
                    json.dumps(result, indent=2)
                )


run.scenarios = scenarios

become_subreaper()
result = run.run_once(
    "qt-softgl", run.Options(cycles=1, idle=5, settle=[10]), Path(sys.argv[1])
)
if result["failed"]:
    sys.exit(result["failed"])
