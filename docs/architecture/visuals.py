"""Offline diagrams share their directed edges, labels and provenance with the machine-readable index."""
from collections import defaultdict
from html import escape
import json
from connections import links


def inventory():
    rows = []
    for key, edges in links.items():
        for i, (kind, src, dst, action, proof) in enumerate(edges, 1):
            rows.append(dict(id=f"{key}-edge-{i}", chapter=key, kind=kind, source=src, target=dst,
                             action=action, evidence=[dict(file=f, line=n, excerpt=t) for f,n,t in proof]))
    return rows


rows = inventory()
by_chapter = defaultdict(list)
for row in rows:
    by_chapter[row["chapter"]].append(row)
assert len({r['id'] for r in rows}) == len(rows)
manifest = json.dumps(rows, indent=2, ensure_ascii=False)+"\n"


def mermaid(key):
    # Keep node identity shared within the diagram. No implicit links to the next step.
    group = by_chapter[key]
    assert group, key
    labels = dict.fromkeys(name for edge in group for name in (edge["source"],edge["target"]))
    nodes = {name:f"N{i}" for i,name in enumerate(labels)}
    lines = ["flowchart TD"]
    for label, node in nodes.items():
        lines.append(f'  {node}["{escape(label)}"]')
    for r in group:
        style = "-->" if r["kind"] in ("Call","MCP","HTTP","Process","Tool") else "-.->"
        lines.append(f'  {nodes[r["source"]]} {style}|"{r["kind"]} · {escape(r["action"])}"| {nodes[r["target"]]}')
    return "\n".join(lines)


def markdown(key):
    lines = ["```mermaid", mermaid(key), "```", "", "<details><summary>Connection evidence</summary>", ""]
    for r in by_chapter[key]:
        refs = " ".join(f'[{p["file"].split("/")[-1]} L{p["line"]}](../../{p["file"]}#L{p["line"]})'
                        for p in r["evidence"])
        lines.append(f'- **{r["kind"]}** · `{r["source"]}` → `{r["target"]}` · {r["action"]} · {refs}')
    return "\n".join([*lines, "", "</details>"])


def graph(key):
    group = by_chapter[key]
    parts = ['<div class="relations">',f'<div class="graphhead"><strong>{len(group)} connections</strong>'
             '<button type="button" class="expand-proof">Show all evidence</button></div>']
    for r in group:
        kind = r["kind"]
        tone = ("alert" if kind in ("Stop","Retry","Wait","Branch") else
                "data" if kind in ("Data","Trigger","Read","Write","Event") else
                "action" if kind in ("Instruction","Human","Test") else "direct")
        a,b = escape(r["source"]),escape(r["target"])
        parts.append(f'''<details class="edge {tone}" id="{r['id']}">
            <summary><span class="endpoint">{a}</span>
            <span class="edge-arrow"><span>{kind}</span></span>
            <span class="endpoint">{b}</span>
            <span class="why">{escape(r['action'])}</span></summary>
            <div class="evidence"><div class="proofhead"><b>Source evidence</b><a href="#{r['id']}">Link to this connection</a></div>''')
        for p in r["evidence"]:
            file, line, excerpt = p["file"],p["line"],escape(p["excerpt"])
            parts.append(f'<div class="citation"><a href="../../{file}#L{line}" target="_blank" rel="noopener">{file} · L{line}</a><code>{excerpt}</code></div>')
        parts.append('</div></details>')
    return "".join(parts) + "</div>"


def overview():
    """A selected call graph. Each rail ends at a checked target, with its own source link."""
    title = {
        "run": "Session loop", "connect":"Start or reconnect", "beat":"Check the lease",
        "answers":"Select work", "dispatch":"Dispatch one order", "restore":"Restore a return",
        "provision":"Prepare a new tree", "turn":"Run one turn", "launch":"Start Codex",
        "pause_task":"Handle quota", "reconcile":"Inspect the result", "observe":"Check state",
        "isolate":"Preserve and hold", "finish_turn":"Record completion",
        "wait_for_producer_change":"Wait for a change", "get_producer_brief":"Read work hints",
    }
    groups = [
        ("run", ["connect","beat","get_producer_brief","answers","wait_for_producer_change","dispatch"]),
        ("dispatch", ["restore","provision","turn"]),
        ("turn", ["launch","pause_task","reconcile"]),
        ("reconcile", ["observe","isolate","finish_turn"]),
    ]
    out = ['<div class="branches">']
    for origin, children in groups:
        out.append(f'<div class="fork"><div class="origin"><b>{title[origin]}</b><code>Supervisor.{origin}</code></div><div class="exits">')
        for child in children:
            edge, = [r for r in by_chapter["map"] if r["source"]=="producer_session."+origin
                     and r["target"].split(".")[-1] == child]
            tone = "wait" if child in ("isolate","pause_task","wait_for_producer_change") else ""
            out.append(f'<a class="outcome {tone}" href="#{edge["id"]}"><span>{title[child]}</span>'
                       f'<small>{escape(edge["action"])}</small><em>{edge["kind"]}</em></a>')
        out.append('</div></div>')
    return ''.join(out)+'</div>'


# Only horizontal arrows are operations. Lane membership identifies where they happen.
lanes = ("Browser", "Studio API", "SQLite", "Supervisor", "Local tools")
actors = {
    "Browser": "App NotificationBell ProductionView ReviewDetail",
    "Studio API": "production work_queue claims reviews notifications events dispatch producer_pool team tickets_inbox",
    "SQLite": "production_session_requests production_grants production_leases "
              "feedback_entries producer_signals merge_locks checkout_locations",
    "Supervisor": "producer_session",
    "Local tools": "reviewstudio_mcp team_git codex git review_listener",
}
lane_by_module = {mod: lanes.index(actor) for actor, names in actors.items() for mod in names.split()}


def lane(endpoint):
    if endpoint in ("reviews", "claims"):
        return lanes.index("SQLite")
    return lane_by_module[endpoint.split(".")[0].split(" ")[0]]


# Each entry selects exactly one record, including its direction. Labels are short for narrow screens.
panels = [
    ("Permission", "The owner decides. The supervisor checks the saved request and grant before it can acquire a lease.", [
        ("permission", "producer_session.connect", "production.request_production_session", "Request a production window"),
        ("permission", "production.request_session", "production_session_requests", "Save the pending request"),
        ("readmodel", "events.push_notification_ping", "App", "Signal connected owner tabs"),
        ("readmodel", "NotificationBell", "notifications.list_notifications", "Refresh notifications"),
        ("readmodel", "production_session_requests", "notifications.list_notifications", "Read pending owner requests"),
        ("permission", "ProductionView.decide", "production.decide_request", "Owner approves or declines"),
        ("permission", "production.decide_request", "production_grants", "On approval, store the grant"),
        ("continuity", "producer_session.snapshot", "production.snapshot_for", "Read authorization again"),
        ("permission", "producer_session.connect", "production.acquire_producer_session", "Acquire against a matching grant"),
        ("permission", "production.acquire", "production_leases", "Create the bounded lease"),
    ]),
    ("Work", "Returned orders and fresh orders take different paths. On fresh work, the claim depends on the child following its instructions.", [
        ("permission", "producer_session.beat", "production.heartbeat_producer_session", "Check the lease"),
        ("map", "producer_session.run", "work_queue.get_producer_brief", "Read the brief and revision"),
        ("answer", "work_queue.get_producer_brief", "producer_session.answers", "Check assigned feedback"),
        ("continuity", "producer_session.restore", "work_queue.claim_next_work", "Return only · claim a saved order"),
        ("continuity", "producer_session.restore", "team_git.prepare", "Return only · restore its revision"),
        ("checkout", "producer_session.provision", "git worktree add", "Fresh only · create a worktree"),
        ("checkout", "producer_session.launch", "codex exec", "Launch the selected turn"),
        ("checkout", "claims.insert_claim", "claims", "If a claim succeeds, reserve work"),
    ]),
    ("Review", "Media upload is one publication path. Feedback changes the game revision. The supervisor checks routing and eligibility before dispatch.", [
        ("delivery", "reviewstudio_mcp._handle_local_create_review", "reviews.create_review", "Upload media if the tool is called"),
        ("delivery", "reviews.publish_review", "reviews", "Save a valid review"),
        ("answer", "ReviewDetail", "reviews.submit_feedback", "Reviewer sends decision and notes"),
        ("answer", "reviews.submit_feedback", "feedback_entries", "Record the feedback"),
        ("map", "producer_session.run", "work_queue.wait_for_producer_change", "When waiting, check for a change"),
        ("continuity", "producer_signals", "producer_pool.revision", "Read the game revision"),
        ("map", "producer_session.run", "work_queue.get_producer_brief", "Next iteration · refresh the brief"),
        ("answer", "work_queue.get_producer_brief", "producer_session.answers", "When free, check personal routing"),
    ]),
    ("Recovery", "These are alternatives. Isolating edits preserves the checkout. A quota return has separate checks. Reconnect requires a valid original session.", [
        ("continuity", "producer_session.snapshot", "production.snapshot_for", "Read ownership and capacity"),
        ("continuity", "producer_session.isolate", "work_queue.record_checkout_location", "Isolation · eligible managed work"),
        ("continuity", "producer_pool.save", "checkout_locations", "Save the validated location"),
        ("continuity", "producer_session.report", "production.report_producer_status", "Report phase and saved locations"),
        ("continuity", "producer_session.pause_task", "work_queue.report_compute_pause", "Quota · report the reset time"),
        ("continuity", "producer_session.pause_task", "team_git.report_location", "Quota · request an eligible return"),
        ("continuity", "producer_pool.save", "claims", "Release only if verified"),
        ("permission", "producer_session.connect", "production.reconnect_producer_session", "Restart · reconnect a saved lease"),
        ("permission", "production.reconnect_producer_session", "production_leases", "On success, replace the generation"),
    ]),
    ("Integration", "An integrating producer runs a separate command. Approval alone does not run Git or establish that the commit reached main.", [
        ("integration", "team_git.merge_next", "team.begin_merge", "Request the next eligible merge"),
        ("integration", "team.begin_merge", "merge_locks", "Lock the attempt"),
        ("integration", "team_git.merge_next", "team.finish_merge", "Report the integration result"),
        ("integration", "team._record_merge", "claims", "Complete after verification"),
    ]),
    ("Listener", "The optional delivery listener polls separately. Receipts report delivery state. A browser notification does not launch a harness.", [
        ("listener", "review_listener.tick", "dispatch.poll", "Poll the configured delivery key"),
        ("listener", "review_listener.tick", "dispatch.receipt", "Send delivery receipts"),
    ]),
]


def journeys():
    controls, views = [], []
    for i, (name, note, selections) in enumerate(panels):
        controls.append(f'<button type="button" aria-pressed="{str(i == 0).lower()}" aria-controls="lane-{i}">{name}</button>')
        hidden = " hidden" if i else ""
        views.append(f'<div class="panel" id="lane-{i}"{hidden}><p>{escape(note)}</p>'
                     '<div class="swim"><div class="rail head"><b>Operation</b>'
                     + ''.join(f'<span>{name}</span>' for name in lanes) + '</div>')
        for chapter, source, target, label in selections:
            edge, = [r for r in by_chapter[chapter] if (r["source"],r["target"]) == (source,target)]
            a,b = lane(source),lane(target)
            assert a != b, (source,target,a,b)
            lo,hi = sorted((a,b))
            views.append(f'<a href="#{edge["id"]}" class="rail" title="{escape(edge["action"])}" '
                         f'aria-label="{escape(label)} · {lanes[a]} to {lanes[b]}">'
                         f'<b>{escape(label)}<small>{lanes[a]} → {lanes[b]}</small></b>'
                         f'<span class="tracks"><i class="{"back" if a>b else "out"}" '
                         f'style="left:{10+20*lo}%;width:{20*(hi-lo)}%"></i></span></a>')
        views.append('</div></div>')
    return '<div class="scenarios">'+''.join(controls)+'</div>'+''.join(views)


def stops():
    """Link symptoms to the specific predicate that permits or prevents another attempt."""
    cases = [
        ("Turn times out", "Check and continue", "After at most one hour, stop the child and check the session and checkout. Recognize a clean publication or isolate this order. Continue only with time and capacity left. Uncertain shutdown still stops the supervisor.",
         "Hard turn timeout", "Timeout outcome", "Unsafe timeout"),
        ("No eligible work", "Wait", "The supervisor waits up to 18 seconds, then checks again while the window allows.",
         "Idle polling", "Hold without a waiting worker"),
        ("Busy worker", "Wait or stop", "The outer loop waits. Occupancy discovered during ownership checks stops reconciliation.",
         "Wait for capacity", "Service exit"),
        ("Department hold", "One order", "Other work stays eligible. Clearing recorded requests requires all tracked IDs resolved and no open required requests.",
         "Remove department hold", "Keep a clean hold"),
        ("Local edits", "One order", "After safety checks, preserve the worktree and skip the isolated order. Even explicit repair skips it. Access failures with edits can halt the session.",
         "session.json", "Repair check", "Hold exception"),
        ("Confirmed quota", "Pause", "A stopped, verified checkout may return. An unchanged task may retry after reset. Otherwise the order is held.",
         "Quota disposition", "Return or keep checkout", "Quota wait"),
        ("Connection lost", "Conditional", "The supplied service retries transient failures after 15 seconds. Exit 78 prevents restart. Only eligible unused reservations can time out automatically.",
         "Service exit", "Restart on failure", "Unused reservation timeout"),
        ("Approval with notes", "Decision", "Notes can accompany approval. A Pow Wow selection changes the official outcome. A merge needs a separate command.",
         "Official decision and notes", "team.begin_merge"),
        ("Session ending", "Stop", "The loop ends with 25 seconds or less left. Outstanding holds or a task skip the explicit end call. Heartbeats also guard running turns.",
         "Local loop exit", "Cancelled or expiring"),
    ]
    out = ['<div class="stops">']
    for symptom, outcome, reason, *targets in cases:
        out.append(f'<div><b>{symptom}<small>{outcome}</small></b><div>{reason}<div class="checks">')
        for target in targets:
            match, = [r for r in rows if r["target"] == target and
                      (target != "Hold exception" or r["source"] == "producer_session.reconcile")]
            out.append(f'<a href="#{match["id"]}">{escape(target)}</a>')
        out.append('</div></div></div>')
    return ''.join(out)+'</div>'
