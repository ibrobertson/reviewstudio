"""Build and check the two offline editions from flows.py using only the standard library."""
import ast
from html import escape
from pathlib import Path
import re
import sys
import subprocess
from visuals import stops, journeys, graph, markdown, overview, manifest, rows, by_chapter
from flows import paths

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
symbols, tables, routes = {}, {}, []
backend = ROOT / "backend"
front = ROOT / "frontend/src"
kit = ROOT / "kit/tools"
for source in sorted([*backend.rglob("*.py"), *backend.rglob("*.sql"), *front.rglob("*.ts*"),
                      *(kit / (m + ".py") for m in ["producer_connection", "producer_watch", "reviewstudio_mcp",
                                                    "review_listener", "team_git", "update_kit", "producer_session"])]):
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

assert set(by_chapter) == {"map", *(p["key"] for p in paths)}
intro = ("Each arrow names a specific operation. A call may be conditional. A database read points from the record "
         "to the reader. A prompt describes the requested action, which the harness can still decline. "
         "Sibling branches can be alternatives. Select a connection for its source evidence.")
md = ["# Inside ReviewStudio", intro,
      "Open [index.html](index.html) for the interactive edition or [connections.json](connections.json) for the source evidence. "
      "The producer loop below belongs to the paired Codex supervisor. Browser updates, the optional watcher and the review listener run separately.",
      "## System map", markdown("map"),
      "\n".join(f'{i}. [{p["title"]}](#{p["key"]})' for i, p in enumerate(paths, 1))]
body, nav = [], []
for i, p in enumerate(paths, 1):
    key, title, question = p["key"], p["title"], p["question"]
    tests = ["test_" + n for n in p["tests"]]
    nav.append(f'<a href="#{key}"><b>{i:02}</b>{title}</a>')
    md.extend([f'<a id="{key}"></a>\n\n## {i:02} · {title}', question, markdown(key)])
    body.append(f'''<section id="{key}"><div class="eyebrow">Path {i:02} / {len(paths)}</div>
        <h2>{title}</h2><p class="lead">{question}</p>
        {graph(key)}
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
           "Edit [connections.py](connections.py), [flows.py](flows.py), [visuals.py](visuals.py) and [page.html](page.html), then run `python3 docs/architecture/render.py` from the repository root. The generator checks direct call sites, SQL operations, tool registrations and source anchors. Use `--check` to detect stale outputs. Use `--verify-producer` to also check live route and tool registration in a temporary app and run the disposable producer tests with the backend dependencies. Other cited tests run separately. Static checks alone cannot prove runtime reachability."])
entries = []
for name, (file, n) in sorted(symbols.items()):
    entries.append(f'<li>{link(name)} <span>{file}</span></li>')
for name, (file, n) in sorted(tables.items()):
    entries.append(f'<li>{link(name)} <span>SQL · {file}</span></li>')
page = (HERE / "page.html").read_text()
for key, value in {"STOPS":stops(),"JOURNEYS":journeys(),"GRAPH":graph("map"),"OVERVIEW":overview(),"EDGE_COUNT":str(len(rows)), "NAV": "".join(nav), "INTRO":intro, "BODY":"".join(body), "INDEX":"".join(entries),
                   "COUNT": str(len(entries)), "ROUTES":"".join(
                       f"<li>{link(name)} <span>{verb} {escape(route)}</span></li>" for verb,route,name in sorted(routes))}.items():
    page = page.replace("{{"+key+"}}", value)
assert len(set(p["key"] for p in paths)) == len(paths)
assert "{{" not in page, "Unresolved page template field"
for target in re.findall(r'href="#([^"]+)"', page):
    assert f'id="{target}"' in page, f"Missing link target {target}"
for name, content in [("README.md", "\n\n".join(md)+"\n"), ("index.html", page), ("connections.json", manifest)]:
    assert content.strip() and not re.search(r"[ \t]+$", content, re.M)
    file = HERE / name
    if "--check" in sys.argv or "--verify-producer" in sys.argv:
        if not file.is_file() or file.read_text() != content:
            raise SystemExit(f"Rebuild {name} with python3 docs/architecture/render.py")
    else:
        file.write_text(content)
print(len(rows), "connections,", len(paths), "flows,", sum(len(p["steps"]) for p in paths), "steps,", len(symbols), "symbols,", len(tables), "SQL objects")

if "--verify-producer" in sys.argv:
    # Check the continuation from each outcome with a disposable server and scripted turns.
    for test, args in [
        (HERE / "check_routes.py", []),
        (kit / "test_producer_session.py", []),
        (backend / "test_session_recovery.py", []),
        *((backend / "test_producer_recovery.py", opts)
          for opts in (["--timeout"], ["--flow"], ["--dirty"], ["--quota"], ["--backlog"], [])),
    ]:
        print("Checking", test.name, *args, flush=True)
        subprocess.run([sys.executable, "-B", str(test), *args], cwd=ROOT, check=True)
