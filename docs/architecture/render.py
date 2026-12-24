"""Build and check the two offline editions from flows.py using only the standard library."""
import ast
from html import escape
from pathlib import Path
import re
import sys
import textwrap
from flows import paths

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
symbols, tables, routes = {}, {}, []
backend = ROOT / "backend"
front = ROOT / "frontend/src"
kit = ROOT / "kit/tools"
for source in sorted([*backend.rglob("*.py"), *backend.rglob("*.sql"), *front.rglob("*.ts*"),
                      *(kit / (m + ".py") for m in ["producer_connection", "reviewstudio_mcp",
                                                    "review_listener", "team_git", "update_kit"])]):
    if source.name.startswith("test_"):
        continue
    module = source.stem
    body = source.read_text()
    file = source.relative_to(ROOT).as_posix()
    if source.suffix == ".py":
        tree = ast.parse(body)
        for f in ast.walk(tree):
            if not isinstance(f, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            key = module + "." + f.name
            symbols.setdefault(key, (file, f.lineno))
            for dec in f.decorator_list:
                if not isinstance(dec, ast.Call):
                    continue
                name = ast.unparse(dec.func)
                if name == "tool":
                    routes.append(("MCP", f.name, key))
                elif name.startswith(("router.", "app.", "kit_router.")) and dec.args:
                    routes.append((name.split(".")[1].upper(), ast.unparse(dec.args[0]), key))
    elif source.suffix in (".tsx", ".ts"):
        for n, line in enumerate(body.splitlines(), 1):
            match = re.match(r"^(?:export )?(?:default )?(?:async )?(?:function|class|const) (\w+)", line)
            if match:
                symbols[module + "." + match[1]] = (file, n)
    for m in re.finditer(r"CREATE (?:VIEW|TABLE) (?:IF NOT EXISTS )?([a-z_]+)\s*", body):
        tables[m[1]] = (file, 1 + body.count("\n", 0, m.start()))

def link(name, md=False):
    if name.startswith("test_"):
        file, line = "backend/" + name + ".py", 1
    else:
        file, line = symbols.get(name) or tables[name]
    assert (ROOT / file).is_file()
    url = f"../../{file}#L{line}"
    if md:
        return f"[`{name}`]({url})"
    return f'<a class="src" target="_blank" rel="noopener" href="{url}" title="{file} line {line}">{name}<small> L{line}</small></a>'

def group(items, md=False):
    return (" " if md else "").join(link(n, md) for n in items)

def mermaid(p):
    lines = ["flowchart TD"]
    for i, (what, _, branch, refs) in enumerate(p["steps"], 1):
        extra = refs.split()[0]
        if i > 1:
            lines.append(f"  S{i-1} --> S{i}")
        lines.append(f'  S{i}["{what}<br/>{extra}"]')
        note = "<br/>".join(textwrap.wrap(branch, 42))
        lines.append(f'  S{i} -.-> C{i}["{note}"]')
    return "\n".join(lines)


def diagram(p):
    """One compact SVG per chapter with accessible text and jump links."""
    key = p["key"]
    n = len(p["steps"])
    out = [f'<svg class="flow" viewBox="0 0 900 {118*n+12}" role="group" aria-label="{escape(p["title"])} flow">']
    for i, (what, _, check, refs) in enumerate(p["steps"]):
        y = 6 + 118*i
        lines = textwrap.wrap(check, 45)
        assert len(lines) <= 4, check
        out.append(f'<g transform="translate(0 {y})">')
        if i+1 < n:
            out.append('<path d="M30 92v24m-5-6 5 6 5-6" stroke="#0a746d" stroke-width="2" fill="none"/>')
        out.append(f'''<a href="#{key}-{i+1}"><rect x="1" width="396" height="94" rx="10" class="node"/>
            <circle cx="30" cy="46" r="17" fill="#165d58"/>
            <text x="30" y="51" text-anchor="middle" fill="#ffffff" font-size="14">{i+1}</text>
            <text x="60" y="39" font-weight="700" font-size="19" fill="#143b38">{escape(what)}</text>
            <text x="60" y="64" font-size="14" font-family="monospace" fill="#11635e">{refs.split()[0]}</text></a>
            <path d="M398 47h47" stroke="#b07b48" stroke-dasharray="5 4" stroke-width="2"/>
            <path d="M444 47l6-6 6 6-6 6z" fill="#b07b48"/>
            <rect x="460" width="439" height="94" rx="10" fill="#fff4e5"/>''')
        for j, line in enumerate(lines):
            out.append(f'<text x="476" y="{52 + (j - (len(lines)-1)/2)*20}" font-size="16" fill="#6a4018">{escape(line)}</text>')
        out.append("</g>")
    return "".join(out) + "</svg>"


overview = """flowchart TD
  Browser["React browser"] --> API["FastAPI routes"]
  Agent["Producer or listener"] --> MCP["MCP and HTTP tools"]
  API --> Scope["Actor and permissions"]
  MCP --> Scope
  Scope --> Plan["Plan and approval records"]
  Scope --> Ops["Checkout and worker state"]
  Scope --> Review["Reviews and feedback"]
  Plan --> Ops
  Ops --> Evidence["Results and editorial check"]
  Ops --> Ask["Department requests"]
  Ask -.->|Specialist input| Evidence
  Ask -.->|Pow Wow| Director["Director decision"]
  Director -.-> Ask
  Ask -.->|Required responses| Lock
  Evidence --> Review
  Review -->|Changes or discussion| Ops
  Review -->|Approved commit| Lock["Merge queue and lock"]
  Lock --> Git["Local Git integration"]
  Git --> Verify["Check GitHub main ancestry"]
  Verify -->|Verified| Done["Completed checkout"]
  Verify -->|Unconfirmed| Lock
  Done -.-> Owner["Owner reviews feature acceptance"]
  API -.-> Log["Diagnostic log"]
  MCP -.-> Log"""

intro = "Follow a work order from a human decision through the database, local Git and verified delivery. Each path links the implementation, the checks that can change the outcome and the tests that exercise it."
md = ["# Inside ReviewStudio", intro,
      "Open [index.html](index.html) locally for the searchable offline edition. A WO is a work order. MCP is the tool protocol used by producers. Solid arrows follow the main flow. Dotted arrows show checks, branches or boundaries.",
      "## System map", "```mermaid\n" + overview + "\n```",
      "\n".join(f'{i}. [{p["title"]}](#{p["key"]})' for i, p in enumerate(paths, 1))]
body, nav = [], []
for i, p in enumerate(paths, 1):
    key, title, question = p["key"], p["title"], p["question"]
    tests = ["test_" + n for n in p["tests"]]
    nav.append(f'<a href="#{key}"><b>{i:02}</b>{title}</a>')
    md.extend([f'<a id="{key}"></a>\n\n## {i:02} · {title}', question, "```mermaid\n"+mermaid(p)+"\n```"])
    body.append(f'''<section id="{key}"><div class="eyebrow">Path {i:02} / {len(paths)}</div>
        <h2>{title}</h2><p class="lead">{question}</p>
        <div class="legend"><span>Operation</span><span>Verification &amp; branches</span></div>{diagram(p)}
        <aside>{escape(p["trace"])}</aside><h3>Inside the code</h3>''')
    for j, (what, desc, note, refs) in enumerate(p["steps"], 1):
        md.append(f'**{j}. {what}**<br>\n{desc} {note}<br>\n{group(refs.split(), True)}')
        body.append(f'''<article id="{key}-{j}"><h4><b>{j}</b> {what}</h4><p>{escape(desc)}</p>
          <p class="check">{escape(note)}</p><div>{group(refs.split())}</div></article>''')
    md.extend([f'> {p["trace"]}', '**Records**<br>\n'+group(p["records"], True), '**Tests**<br>\n'+group(tests, True)])
    body.append('<h3>Data and tests</h3><div>'+group(p["records"])+'</div><div class="tests">'+group(tests)+'</div>')
    if i < len(paths):
        body.append(f'<a class="next" href="#{paths[i]["key"]}">Next · {paths[i]["title"]} →</a>')
    body.append('</section>')

md.extend(["## Maintaining this guide",
           "Edit [flows.py](flows.py) and [page.html](page.html), then run `python3 docs/architecture/render.py` from the repository root. The generator checks referenced symbols, SQL objects and test files. Use `--check` to detect stale generated pages. The cited tests run separately. The diagrams describe code paths using source files and test fixtures."])
entries = []
for name, (file, n) in sorted(symbols.items()):
    entries.append(f'<li>{link(name)} <span>{file}</span></li>')
for name, (file, n) in sorted(tables.items()):
    entries.append(f'<li>{link(name)} <span>SQL · {file}</span></li>')
page = (HERE / "page.html").read_text()
for key, value in {"NAV": "".join(nav), "INTRO":intro, "BODY":"".join(body), "INDEX":"".join(entries),
                   "COUNT": str(len(entries)), "ROUTES":"".join(
                       f"<li>{link(name)} <span>{verb} {escape(route)}</span></li>" for verb,route,name in sorted(routes))}.items():
    page = page.replace("{{"+key+"}}", value)
assert len(set(p["key"] for p in paths)) == len(paths)
assert "{{" not in page, "Unresolved page template field"
for target in re.findall(r'href="#([^"]+)"', page):
    assert f'id="{target}"' in page, f"Missing link target {target}"
for name, content in [("README.md", "\n\n".join(md)+"\n"), ("index.html", page)]:
    assert content.strip() and not re.search(r"[ \t]+$", content, re.M)
    file = HERE / name
    if "--check" in sys.argv:
        if not file.is_file() or file.read_text() != content:
            raise SystemExit(f"Rebuild {name} with python3 docs/architecture/render.py")
    else:
        file.write_text(content)
print(len(paths), "flows,", sum(len(p["steps"]) for p in paths), "steps,", len(symbols), "symbols,", len(tables), "SQL objects")
