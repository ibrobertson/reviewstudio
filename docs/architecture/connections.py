"""Evidence for each directed connection. No edges inferred from the order of the prose."""
import ast
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
files = {p.stem: p for d in ("frontend/src", "kit/tools", "backend")
         for p in (ROOT/d).rglob("*") if p.suffix in (".py", ".tsx", ".ts", ".service")}
links = defaultdict(list)


@lru_cache(None)
def source(mod):
    return files[mod].read_text()


@lru_cache(None)
def scope(symbol):
    mod, _, name = symbol.partition(".")
    tree = scope(mod) if name else ast.parse(source(mod))
    if not name:
        return tree
    nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
             and n.name == name]
    if len(nodes) != 1:
        raise ValueError(f"Ambiguous or missing symbol {symbol}")
    return nodes[0]


def proof(mod, line):
    return (files[mod].relative_to(ROOT).as_posix(), line, source(mod).splitlines()[line-1].strip())


def anchor(symbol, literal):
    mod = symbol.split(".")[0]
    lines = source(mod).splitlines()
    start, end = 1, len(lines)
    if "." in symbol:
        fn = scope(symbol)
        start, end = fn.lineno, fn.end_lineno
    hits = [i for i in range(start, end+1) if literal in "\n".join(lines[i-1:i+literal.count("\n")]) and literal.split("\n")[0] in lines[i-1]]
    if len(hits) != 1:
        raise ValueError(f"Expected one anchor, found {hits} for {symbol} {literal}")
    return proof(mod, hits[0])


def add(chapter, kind, start, end, label, evidence):
    assert evidence and all(x[2] for x in evidence)
    links[chapter].append((kind, start, end, label, list(dict.fromkeys(evidence))))


def trace(chapter, kind, start, end, label, *checks):
    add(chapter, kind, start, end, label, [anchor(*check) for check in checks])


def calls(chapter, caller, *specs):
    """Check each direct call inside its actual caller, including aliases and self methods."""
    mod = caller.split(".")[0]
    fn = scope(caller)
    imports = {}
    for node in ast.walk(scope(mod)):
        if isinstance(node, ast.ImportFrom):
            for imp in node.names:
                imports[imp.asname or imp.name] = (node.module or "").split(".")[-1]+"."+imp.name
        elif isinstance(node, ast.Import):
            for imp in node.names:
                imports[imp.asname or imp.name] = imp.name
    for target, label in specs:
        other, name = target.split(".")
        hits = []
        for c in ast.walk(fn):
            if not isinstance(c, ast.Call):
                continue
            actual = ast.unparse(c.func)
            if actual == "self."+name and other == mod:
                classes = [n for n in ast.walk(scope(mod)) if isinstance(n, ast.ClassDef)]
                if not any(fn in n.body and scope(target) in n.body for n in classes):
                    continue
            elif actual == name and other == mod:
                pass
            elif imports.get(actual, actual) != target:
                continue
            hits.append(c)
        if not hits:
            raise ValueError(f"Missing call in {caller} to {target}")
        add(chapter, "Call", caller, target, label,
            [proof(mod, c.lineno) for c in sorted(hits, key=lambda c:c.lineno)]+[proof(other, scope(target).lineno)])


def tool(chapter, method, name, label):
    """Link the supervisor request to the matching Python registration and HTTP dispatcher."""
    caller = "producer_session."+method
    sites = [proof("producer_session", n.lineno) for n in ast.walk(scope(caller))
             if isinstance(n, ast.Call) and ast.unparse(n.func) == "self.call" and n.args
             and isinstance(n.args[0], ast.Constant) and n.args[0].value == name]
    if not sites:
        raise ValueError(f"No {name} request from {caller}")
    if name == "get_inbox":
        target = "tickets_inbox.get_inbox"
        reg = [anchor("app", '"get_inbox": lambda')]
    elif name == "list_department_requests":
        target = "department_exchange.read"
        reg = [anchor("app","**department_exchange.HANDLERS"),anchor("department_exchange",'HANDLERS = {"list_department_requests"')]
    elif '_tool("'+name+'"' in source("production"):
        reg = [anchor("app","**production.HANDLERS"),anchor("production",'_tool("'+name+'"'),
               anchor("production._tool","HANDLERS[name]")]
        target = "production."+("snapshot_for" if name == "get_production_snapshot" else name)
        assert target.split(".")[1] in reg[1][2]
    else:
        target = "work_queue."+name
        decorators = [d for d in scope(target).decorator_list if isinstance(d,ast.Call) and ast.unparse(d.func)=="tool"]
        assert len(decorators)==1, name
        reg = [anchor("app","**work_queue.HANDLERS"),anchor("work_queue.tool","HANDLERS[fn.__name__]"),
               proof("work_queue",decorators[0].lineno)]
    add(chapter,"MCP",caller,target,label, sites+[
        anchor("producer_session.call","result = _post_remote_mcp"),anchor("reviewstudio_mcp._post_remote_mcp",'{hub}/mcp'),
        anchor("mcp_http",'@router.post("/mcp")'), anchor("app","mcp_http.register_handlers({"),
        anchor("mcp_http.register_handlers","_handlers.update(handlers)"),anchor("mcp_http.mcp_endpoint","fn = _handlers.get(name)"),anchor("mcp_http.mcp_endpoint","asyncio.to_thread(fn,"),
        *reg, proof(target.split(".")[0],scope(target).lineno)])


def sql(chapter, symbol, op, table, label):
    """Only literal operations on the named table, scoped to the referenced definition."""
    pat = re.compile(r"\b"+op.replace(" ",r"\s+")+r"\s+"+table+r"\b",re.I)
    mod = symbol.split(".")[0]
    fn = scope(symbol)
    hits = []
    lines = source(mod).splitlines()
    for call in ast.walk(fn):
        if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and call.func.attr in ("execute", "executemany") and call.args):
            continue
        for literal in ast.walk(call.args[0]):
            if not (isinstance(literal, ast.Constant) and isinstance(literal.value, str)
                    and pat.search(literal.value)):
                continue
            for line in range(literal.lineno, literal.end_lineno + 1):
                if re.search(r"\b" + table + r"\b", lines[line - 1], re.I):
                    hits.append(proof(mod, line))
                    break
    if not hits:
        raise ValueError(f"Missing SQL {symbol} {op} {table}")
    start, end = (table,symbol) if op == "FROM" else (symbol,table)
    add(chapter,"Read" if op=="FROM" else "Write",start,end,label,hits)


# The overview follows the executable decisions in one supervisor. A request is not a promise of a response.
calls("map", "producer_session.run",
      ("producer_session.connect", "Establish the window before the loop"),
      ("producer_session.beat", "Check cancellation and remaining time"),
      ("producer_session.answers", "Choose work when the slot is free"),
      ("producer_session.dispatch", "Start the selected order or a revalidated retry"))
tool("map", "run", "get_producer_brief", "Read the current revision and ranked hints")
tool("map", "run", "wait_for_producer_change", "Wait on idle, busy, quota or retry paths")
calls("map","producer_session.dispatch",
      ("producer_session.restore","Returned order • verify the branch and restore"),
      ("producer_session.provision","Fresh order • prepare a dedicated worktree"),
      ("producer_session.turn","Existing or newly prepared worktree"))
calls("map","producer_session.turn",
      ("producer_session.launch","Run Codex with a single order and scoped instructions"),
      ("producer_session.pause_task","Failed turn and confirmed quota reset time"),
      ("producer_session.reconcile","Inspect a returned outcome outside the compute pause path"))
calls("map","producer_session.reconcile",
      ("producer_session.observe","Compare ownership, capacity, Git and Studio"),
      ("producer_session.isolate","Local edits or changed interrupted turn"),
      ("producer_session.finish_turn","Saved publication or completed turn with a result"))
trace("map","Control","producer_session.run","Next iteration","After dispatch returns normally, repeat the checks",
      ("producer_session.run","while self.deadline-time.monotonic() > 25"),
      ("producer_session.run","if wo:\n                    waiting = None\n                    self.dispatch(brief, wo, ids)\n                    continue"))
trace("map","Stop","producer_session.run","End of window","With no holds or pending task, ask Studio to end the session",
      ("producer_session.run","if not self.state[\"held\"] and not self.state.get(\"task\")"),
      ("producer_session.run",'self.call("end_production_session"'))

# Transport and access
calls("request","reviewstudio_mcp.main",
      ("reviewstudio_mcp._post_remote_mcp","Forward a remote tool"),
      ("reviewstudio_mcp.local_worktree","Handle a local Git operation"),
      ("reviewstudio_mcp._handle_local_create_review","Read local media for create_review"))
calls("request","producer_session.call",("reviewstudio_mcp._post_remote_mcp","Supervisor sends HTTP directly"))
trace("request","HTTP","reviewstudio_mcp._post_remote_mcp","mcp_http.mcp_endpoint","JSON-RPC over POST /mcp",
      ("reviewstudio_mcp._post_remote_mcp",'{hub}/mcp'),("mcp_http",'@router.post("/mcp")'),("app","include_router(mcp_http.router"))
calls("request","mcp_http.mcp_endpoint",("auth.resolve_actor","Authenticate before dispatch"),
      ("mcp_http._rpc_ok","Return structured data or a tool error"))
trace("request","Binding","app","mcp_http.mcp_endpoint","Register handlers, look up the requested name, invoke it and await async results",
      ("app","mcp_http.register_handlers({"),("mcp_http.register_handlers","_handlers.update(handlers)"),
      ("mcp_http.mcp_endpoint","fn = _handlers.get(name)"),("mcp_http.mcp_endpoint","asyncio.to_thread(fn,"),("mcp_http.mcp_endpoint","res = await res"))
calls("identity","auth_admin.auth_login",("security.check_login_rate_limit","Check the login attempt"),
      ("auth.create_session","Issue a browser session after successful authentication"))
sql("identity","game_setup.pair","INSERT OR REPLACE INTO","producer_pairings","Issue a pairing record")
calls("identity","game_setup.redeem",("auth.create_api_key","New pairing only • issue the key"))
sql("identity","game_setup.redeem","UPDATE","api_keys","Repair only • rotate credentials on the existing key")
calls("identity","auth.resolve_actor",("auth._resolve_actor","Resolve the actor for this request"),
      ("producer_recovery.check_write","Check relevant session-bound writes"))
calls("identity","production.decide_request",("production._require_director","Require signed-in game owner"))

# Startup is different from a reconnect and from a feedback poll.
sql("identity","game_setup.set_interactive","UPDATE","producer_profiles","Game owner overrides or restores the default for this producer")
calls("startup","work_queue.get_producer_brief",
      ("session_limits.interactive","Resolve the direct request default, saved delivery and owner override"),
      ("work_queue.compact_brief","Optional summary of the same visible choices"))
calls("checkout","work_queue.claim_next_work",("session_limits.interactive","Recheck direct request policy for WO selection"))
calls("listener","dispatch.poll",("session_limits.delivery_mode","Apply the producer’s actual delivery mode"))
calls("listener","session_limits.delivery_mode",("session_limits.supervised","A paired supervisor keeps automatic delivery in notification mode"),
      ("session_limits.interactive","An explicit direct request override reduces Automatic delivery to notifications"))
tool("startup","startup","get_game_setup","Check project and paired key")
tool("startup","startup","get_producer_brief","Read startup state and queue")
tool("startup","startup","get_inbox","Request personal inbox with the startup revision")
calls("startup","work_queue.get_game_setup",("producer_startup.remember_setup","Store the pairing context"),
      ("producer_startup.reconcile","Inspect outstanding handoffs"))
calls("startup","work_queue.get_producer_brief",("production.build_snapshot","Read production state"),
      ("producer_startup.reconcile","Recompute startup revision"),
      ("work_queue.producer_needs","Rank filtered hints for this producer"))
calls("startup","tickets_inbox.get_inbox",("producer_startup.inbox_token","Issue a token on the startup path"))
calls("startup","production.request_session",("producer_startup.verify","Validate a new request before insert"))
tool("permission","connect","request_production_session","No saved request • submit once")
calls("permission","production.request_production_session",("production.request_session","Replay check precedes creation"),
      ("events.push_notification_ping","After commit, wake the owner for a new pending request"))
sql("permission","production.request_session","INSERT INTO","production_session_requests","Store a request only")
trace("permission","Human","ProductionView.decide","production.decide_request","Owner clicks Approve or Decline in Production",
      ("ProductionView","/requests/${r.id}/decide"),("production",'@router.post("/requests/{request_id}/decide")'),
      ("production.decide_request","_require_director("))
sql("permission","production.decide_request","UPDATE","production_session_requests","Close pending request on either verdict")
sql("permission","production.decide_request","INSERT INTO","production_grants","Approval only • bind holder, scope and deadline")
tool("permission","connect","acquire_producer_session","Approved grant and no saved lease")
tool("permission","connect","reconnect_producer_session","Existing lease • same identity and deadline, fresh fence")
calls("permission","production.reconnect_producer_session",("producer_recovery.verify","Check the original supervisor and generation"),
      ("session_limits.occupied","Refuse reconnect while capacity is occupied"))
sql("permission","production.reconnect_producer_session","UPDATE","production_leases","Increment the fence on a live lease")
tool("permission","beat","heartbeat_producer_session","Check cancellation without extending expiry")
tool("permission","run","end_production_session","Time threshold reached with no unfinished holds or task")

# Every group is a set of independent outgoing connections, not an implied linear script.
calls("planning","native_orders.create_work_order",("roadmap.require_target","Validate the selected roadmap target"),
      ("claims.mint_next_wo","Allocate the work order ID"),("native_orders._save","Store the first brief"))
calls("planning","native_orders.edit_work_order",("native_orders._locked","Check edit locks"),("native_orders._save","Save the revision"))
calls("planning","planning.decide",("roadmap.apply_change","Apply the requested decision"))
calls("planning","roadmap.apply_change",("roadmap._require_access","Check actor and operation"),
      ("roadmap._publish_edition","Save library content and resolve the author from the connection"),
      ("roadmap._decision","Decision case"),("roadmap._link","Order or dependency link case"))
calls("planning","roadmap._publish_edition",("roadmap._document","Append text, producer credit and links"),
      ("roadmap._decision","Accept a human director’s own edit"))
sql("planning","roadmap._link","INSERT INTO","roadmap_dependencies","Add dependency on the matching operation")
calls("checkout","work_queue.list_available_work",("work_queue.candidates","Compute available work"))
calls("checkout","work_queue.claim_next_work",("work_queue.candidates","Re-evaluate eligible candidates"),
      ("claims.insert_claim","Reserve selected work under the write lock"),("claims.publish_claim","Publish the resulting claim"))
calls("checkout","claims.insert_claim",("claims.find_path_warnings","Look for overlapping paths"),
      ("session_limits.authorize","Check applicable session restrictions"))
sql("checkout","claims.insert_claim","INSERT INTO","claims","Write the reservation")
calls("checkout","claims.heartbeat_claim",("claims.can_act_on_claim","Verify the current holder"),
      ("claims.reserve_branch","If a branch is supplied, reserve it"))
calls("status","team.dashboard",("review_flow.current_rounds","Resolve active rounds"),
      ("workflow.checkout_states","Derive status for the dashboard"),("workflow.integration_checks","Compute delivery checks"))
calls("status","workflow.checkout_states",("workflow.checkout_status","Classify individual checkouts"))
calls("status","review_flow.current_rounds",("review_flow.scope","Group related rounds"))
calls("statehistory","db.init_db",("state_tracking.install","Install tracking during initialization"))
calls("statehistory","state_tracking.install",("state_tracking.install_stream","Build per-stream tracking"))
calls("statehistory","db.get_conn",("state_tracking.attach_origin","Bind the request origin"))
calls("statehistory","diagnostics.state_history",("state_tracking.history","Load state transitions"))
calls("statehistory","state_tracking.history",("state_tracking.audit","Include integrity findings"))
calls("statehistory","production._build_snapshot",("workflow.order_card","Project an order into its card"))
calls("assignment","assignments.build",("assignments._brief","Read the order brief"),("assignments._documents","Resolve documents"),
      ("assignments._return_template","Build the expected return"))
calls("assignment","production.progress",("production._order_writer","Check order write access"),
      ("production._worker_update","Validate the worker update"))
calls("assignment","department_results._submit",("assignments.build","Reconstruct current assignment"),
      ("department_results._save","Record a non-replayed result"))
calls("assignment","department_results._save",("department_results._validate_assignment","Check assignment"),
      ("department_results._validate","Check evidence"),("production.progress","Record corresponding progress"))
sql("assignment","department_results._save","INSERT INTO","department_results","Persist the department result")
calls("delivery","work_queue.submit_for_review",("reviews.publish_review","Text-only checkout submission"))
calls("delivery","department_results.ask_creative_question",("reviews.publish_review","Question with saved evidence and a study receipt"))
trace("delivery","HTTP","reviewstudio_mcp._handle_local_create_review","reviews.create_review","Multipart media upload",
      ("reviewstudio_mcp._handle_local_create_review",'{hub}/api/reviews'),("reviews",'@router.post("/api/reviews")'))
calls("delivery","reviews.create_review",("reviews.publish_review","Pass metadata and uploaded files"))
calls("delivery","reviews.publish_review",("reviews.check_submission","Validate submission access"),
      ("workflow.before_publish","Apply relevant workflow gates"),("claims.on_review_uploaded","Update linked checkout"),
      ("workflow.pin","Bind relevant delivery evidence"),("producer_recovery.record_publication","Save a session receipt when applicable"),
      ("reviews._notify_new_review","Notify relevant viewers"))
calls("delivery","workflow.review",("workflow.creative_question","Check the selected visual results independently of delivery"))
calls("delivery","reviews.publish_review",("department_results.cleared_study","Recheck the editor, media result and evidence IDs before committing a study"))
trace("delivery","Branch","claims.on_review_uploaded","Preserve checkout","A cleared study leaves the assignment active and preserves the delivery field",
      ("claims.on_review_uploaded",'if review_row["study_json"]'), ("claims.on_review_uploaded",'return serialize_claim(cand)'))
calls("delivery","db.init_db",("review_parents.install","Check legacy reviews and install same-game parent constraints"))
calls("delivery","reviews.publish_review",("review_parents.discussion_parent","Check for an unambiguous discussion parent"),
      ("review_parents.ensure_order","Resolve the order inside the upload transaction"))
calls("delivery","review_parents.ensure_order",("review_parents.create","Create a parent only when missing"))
calls("delivery","review_parents.create",("claims.mint_next_wo","Allocate a project number for an unnamed order"))
calls("delivery","reviews.update_review",("review_parents.require","Validate an explicit reassignment"))
sql("delivery","review_parents.create","INSERT INTO","production_orders","Store the parent before inserting its review")
sql("delivery","reviews.publish_review","INSERT INTO","reviews","Create the review record")
sql("answer","reviews.submit_feedback","INSERT INTO","feedback_entries","Record the answer")
sql("answer","reviews.submit_feedback","UPDATE","reviews","Update review state when applicable")
sql("answer","reviews.submit_feedback","UPDATE","claims","Update the checkout on applicable decisions")
calls("answer","tickets_inbox.build_inbox",("production.FeedbackPlan","Build per-game routing"),("replies.inbox_replies","Include eligible replies"))
calls("answer","production.FeedbackPlan",("review_flow.next_action","Determine the action"),("claims.review_assignment","Resolve the recipient"))
trace("answer","Data","work_queue.get_producer_brief","producer_session.answers","Select one live review from the personal brief, including replies on ordinary holds",
      ("work_queue.get_producer_brief",'"pending_feedback": feedback'),("producer_session.run",'brief = self.call("get_producer_brief", **self.brief_options)'),
      ("producer_session.run",'self.check_departments()\n                wo, ids = self.answers(brief)'),
      ("producer_session.answers",'brief.get("pending_feedback"'),("producer_session.answers",'f["wo"] not in unsafe'),
      ("producer_session.answers",'not in attempts'),("producer_session.answers",'f["review_id"] == first["review_id"]'))
trace("answer","Branch","production.advance","Route without moving","Require current linked feedback, keep the order fields and advance the version",
      ("production.advance","route_only = body.to_stage is None"),("production.advance","if not row or not body.feedback_ids:"),
      ("production.advance","if route_only and (not exact_live"),("production.advance","UPDATE production_orders SET version=?"))
calls("answer","production.advance_work_order",("production.advance","Apply the requested disposition"))
sql("answer","production.advance","UPDATE","feedback_entries","Acknowledge the handled entries in the write")
calls("integration","team.list_merge_queue",("production.merge_queue","Read the eligible queue"))
calls("integration","team.begin_merge",("production.merge_queue","Check eligibility again before locking"))
calls("integration","production.merge_queue",("workflow.queue","Get integration candidates"))
calls("integration","workflow.queue",("workflow.integration_checks","Filter through integration checks"))
sql("integration","team.begin_merge","INSERT INTO","merge_locks","Reserve the next attempt")
calls("integration","team.finish_merge",("team._attempt","Verify lock ownership"),("github_main.verify","Check remote ancestry when merged"),
      ("team._record_merge","Record confirmed success"))
sql("integration","team._record_merge","UPDATE","claims","Complete the verified checkout")

# Delivery polling, browser events and revision waiting use separate transports.
trace("listener","HTTP","review_listener.tick","dispatch.poll","Poll the configured game and key",
      ("review_listener.tick",'/dispatch/{args.key_id}'),("review_listener.tick",'    result = post("/poll", **params)\n    if (getattr'),
      ("dispatch",'@router.post("/{key}/poll")'))
calls("listener","dispatch.poll",("dispatch.discover","Find relevant review replies"),
      ("dispatch.executable","Check execution eligibility"),("dispatch.execution_window","Check execution capacity"))
calls("listener","review_listener.tick",("review_listener.execute","Run only on an execution path"))
calls("listener","review_listener.execute",("review_listener.run_agent","Invoke the selected harness under supervision"))
trace("listener","HTTP","review_listener.tick","dispatch.receipt","Return delivery receipts",
      ("review_listener.tick",'post("/receipt/"'),("dispatch",'@router.post("/{key}/receipt/{delivery}")'))
calls("listener","producer_watch.watch",("producer_watch.changes","Separate watcher • compare brief and inbox signals"))
trace("listener","Branch","producer_watch.main","review_listener.run_agent","Resume path only • recheck work and guard the lease",
      ("producer_watch.main","if not opts.resume:"),("producer_watch.main","if not changes(current"),("producer_watch.main","review_listener.run_agent("))
trace("listener","Wait","producer_watch.watch","work_queue.wait_for_producer_change","Watch the revision and refresh on change or timed conditions",
      ("producer_watch.watch",'call("wait_for_producer_change"'),("producer_watch.watch",'if result["changed"]'),
      ("work_queue.wait_for_producer_change","return producer_pool.revision("))

sql("collaboration","reviews.create_redline","INSERT INTO","redlines","Store the media annotation")
sql("collaboration","tickets_inbox.create_ticket","INSERT INTO","tickets","Record the idea or ticket")
calls("collaboration","tickets_inbox.assign_ticket",("claims.insert_claim","Create the assigned reservation"))
sql("collaboration","replies.create_reply","INSERT INTO","replies","Write the thread response")
calls("collaboration","replies.create_reply",("replies._notify_reply","Notify eligible recipients"))
sql("collaboration","community.create_post","INSERT INTO","community_posts","Write a separate community post")
calls("departments","department_exchange.change",("department_exchange._open","New request branch"),
      ("department_exchange._update","Existing request action"))
calls("departments","department_exchange._update",("department_exchange._result","Attach an eligible result"))
sql("departments","department_exchange._open","INSERT INTO","department_requests","Register the request")
calls("departments","workflow.review",("department_exchange.holds","Check the review gate"))
calls("departments","workflow.integration_checks",("department_exchange.holds","Check the integration gate independently"))
tool("departments","check_departments","list_department_requests","Re-read tracked requirements, including closed requests")
trace("departments","Branch","producer_session.check_departments","Remove department hold","Only when all recorded IDs are resolved and no required requests remain open or escalated",
      ("producer_session.check_departments","if not pending:"),("producer_session.check_departments","if set(pending) <= resolved"),
      ("producer_session.check_departments","self.save(held="))

calls("readmodel","production.build_snapshot",("production._build_snapshot","Build the production projection"))
calls("readmodel","planning.game_summary",("production.build_snapshot","Read the production snapshot"))
trace("readmodel","HTTP","PlanningWorkspace","planning.get_plan","Fetch a plan including production, on dependencies and each 30 seconds",
      ("PlanningWorkspace","?include_production=true"),("PlanningWorkspace","window.setInterval(load, 30000)"),
      ("planning",'prefix="/api/projects/{game}/roadmap"'),("planning",'@router.get("")'),
      ("planning.get_plan",'if include_production:'))
trace("readmodel","Event","events.push_notification_ping","App","Deliver only a notification signal to eligible user streams",
      ("events.push_notification_ping",'sub.user_id not in user_ids'),("events.push_notification_ping","_enqueue_safe("),
      ("events.sse_events","q.get()"),("App","new EventSource('/api/events')"),("App","msg.type === 'notification'"))
trace("readmodel","HTTP","NotificationBell","notifications.list_notifications","Refresh the signed-in user’s notifications",
      ("App","refreshKey={notifRefreshKey}"),("NotificationBell",".listNotifications(view, before)"),
      ("api","/api/notifications?view="),("notifications",'@router.get("/api/notifications")'))
sql("readmodel","notifications.list_notifications","FROM","production_session_requests","Read pending requests owned by the signed-in game owner")
trace("readmodel","Data","NotificationBell","App","Update the persistent owner banner",
      ("NotificationBell","onRequests(r.producer_requests"),("App","onRequests={setProducerRequests}"),("App","producerRequests.filter("))
trace("readmodel","Human","App","ProductionView","Review opens the session view. The decision still needs a separate click",
      ("App","navigateView('production', false, 'session')"),("PlanningWorkspace","<ProductionView"),
      ("ProductionView","auth.pending_requests.map"),("ProductionView","decide(r, true)"))
calls("storage","db.init_db",("production.init_schema","Create production objects"),("producer_pool.install","Install pool and wake triggers"))
calls("storage","backup.run_backup",("backup._copy_media","Copy media"),("backup._prune","Apply retention"))
calls("storage","storage.enforce_project_quota",("db.project_storage_bytes","Read project usage"))
trace("storage","Task","app._lifespan","producer_pool.maintenance","Start the server-side reservation sweep task",
      ("app._lifespan","producer_pool.maintenance()"),("producer_pool.maintenance","asyncio.to_thread(sweep_all)"))
calls("storage","producer_pool.sweep_all",("producer_pool.sweep","Sweep each enabled project"))
calls("storage","producer_pool.sweep",("producer_pool.inspect_pool","Evaluate reservation age and protective conditions"))
sql("storage","producer_pool.sweep","UPDATE","claims","Expire only active managed reservations classified return_due")
trace("diagnostics","Task","diagnostics.TraceRequests","diagnostics.record_request","Pass request result to a thread after handling",
      ("diagnostics.TraceRequests","asyncio.to_thread(record_request,"))
calls("diagnostics","diagnostics.record_request",("diagnostics.project_for","Attribute the project"),("diagnostics.write","Write the diagnostic event"))
calls("diagnostics","diagnostics.write",("handoff_log.transitions","Compare observed handoffs when a scan is present"))
calls("diagnostics","work_queue._scan_issues",("workflow.order_scan","Add order findings for eligible callers"))
trace("diagnostics","Write","diagnostics.write","logs","Persist the request log entry",
      ("diagnostics.write","INSERT INTO logs("),("diagnostics.write","conn.execute(sql, entry)"),("diagnostics.write","append(row)"))
trace("example","Test","test_producer_startup.run","Missing receipt","HTTP request must fail with 409",("test_producer_startup.run",'json=missing).status_code == 409'))
trace("example","Test","test_producer_startup.run","Personal view","A scoped response can have no personal feedback",("test_producer_startup.run",'assert not personal["checkouts"]'))
trace("example","Test","test_producer_startup.run","Approved checkout","One queue can clear as the merge queue gains the checkout",
      ("test_producer_startup.run",'assert not startup["director_queue"]'),("test_producer_startup.run",'assert startup["merge_queue"]'))
trace("example","Test","test_producer_startup.run","Repeated request","Response is replayed without authorizing a producer",("test_producer_startup.run","assert not first["))

# Failure scope and handoffs
tool("continuity","snapshot","get_production_snapshot","Read all orders, including completed ones")
calls("continuity","producer_session.observe",("producer_session.local","Inspect local state and remote tip"),
      ("producer_session.current","Verify holder, generation and deadline"))
trace("continuity","Stop","producer_session.observe","Hold exception","No dispatch on missing order, occupied slot or conflicted ownership",
      ("producer_session.observe","not session[\"occupied_workers\"]"),("producer_session.observe","claimed_by_key_id"))
trace("continuity","Stop","producer_session.stopped","Hold exception","Unconfirmed process group blocks recovery",
      ("producer_session.stopped","pid != -1"))
trace("continuity","Stop","producer_session.reconcile","Hold exception","Stop if a dirty turn also reports an access or repair failure",
      ("producer_session.reconcile","Check runner access and local edits"))
trace("continuity","Retry","producer_session.reconcile","Retry deadline","Unchanged unsuccessful launch • bounded retries while time remains",
      ("producer_session.reconcile","attempt < len(RETRIES)"),("producer_session.reconcile","retry < epoch("),("producer_session","RETRIES = "))
trace("continuity","Write","producer_session.isolate","session.json","Save the interrupted turn and exclude it from further selection",
      ("producer_session.isolate","self.save(isolated="),("producer_session.save","write_state("),
      ("producer_session.__init__",'self.file = folder / "session.json"'),("producer_session.answers",'unsafe.update(self.state.get("isolated"'))
tool("continuity","isolate","record_checkout_location","Matching managed active checkout only • stopped is false")
tool("continuity","report","report_producer_status","Send locations and phase for this lease")
tool("continuity","pause_task","report_compute_pause","Report a confirmed limit for this key")
calls("continuity","producer_session.pause_task",("team_git.report_location","On eligible backlog work, ask to return a stopped checkout"))
calls("continuity","work_queue.record_checkout_location",("producer_pool.save","Validate claim, version, branch and authority"))
sql("continuity","producer_pool.save","INSERT OR REPLACE INTO","checkout_locations","Save the location with any return time")
sql("continuity","producer_pool.save","UPDATE","claims","Release only on a verified eligible return")
calls("continuity","producer_session.restore",("team_git.prepare","Restore the verified revision after reservation"))
tool("continuity","restore","claim_next_work","Reserve the returned order after checking its remote")
trace("continuity","Stop","producer_session.main","Service exit","A Hold exits 78. Transient network failures exit 75",
      ("producer_session","except (Hold, subprocess.SubprocessError, HTTPError"),("producer_session","transient = (isinstance"),("producer_session","sys.exit(75 if transient else 78)"),("producer_session.main","except (Hold, subprocess.SubprocessError)"))
trace("continuity","Trigger","feedback_entries","producer_signals","An inserted answer increments the game revision in the same transaction",
      ("producer_pool.install",'"feedback_entries": ["INSERT"]'),("producer_pool.install","AFTER {op} ON"),("producer_pool.install","revision=revision+1"))
calls("continuity","work_queue.wait_for_producer_change",("producer_pool.revision","Poll for change and recheck access before returning"))
sql("continuity","producer_pool.revision","FROM","producer_signals","Read the revision for one game")

calls("readmodel","planning.get_plan",("production.build_snapshot","Build a snapshot in the same read transaction"))
trace("answer","Human","ReviewDetail","reviews.submit_feedback","Send the review decision and any notes",
      ("ReviewDetail","await api.submitFeedback("),("api",'/${encodeURIComponent(reviewId)}/feedback`'),
      ("reviews",'@router.post("/api/reviews/{review_id}/feedback")'))
calls("permission","production.decide_request",("events.push_notification_ping","Wake owner tabs after approval or decline"))
calls("permission","production.acquire_producer_session",("production.acquire","Recheck identity and consume the approved grant"))
sql("permission","production.acquire","INSERT INTO","production_leases","Create a bounded producer lease")
sql("permission","production.revoke_grant","UPDATE","production_grants","Owner revokes a grant")
calls("startup","work_queue.get_producer_brief",("work_queue.candidates","Collect available orders"),
      ("producer_pool.revision","Read the game revision in the same snapshot"))
trace("startup","Branch","work_queue.producer_needs","Ready or restore hints","Exclude protected orders and enforce scope before offering new work",
      ("work_queue.producer_needs","protected.update("),("work_queue.producer_needs",'if wo not in protected'),
      ("work_queue.producer_needs",'dict(kind="restore"'),("work_queue.producer_needs",'dict(kind="ready"'))
trace("startup","Branch","work_queue.producer_needs","Owned checkout","Offer an active checkout in scope when worker, department, handoff and edit checks permit",
      ("work_queue.producer_needs","if ((own or interactive) and wo"),("work_queue.producer_needs",'not item["resume"]["edit_holds"]'),
      ("work_queue.producer_needs",'dict(kind="resume"'))
trace("startup","Branch","producer_session.answers","Resume changed work","Match the last checkout and assignment, then require a resolution, newer version or additional result",
      ("producer_session.answers",'if item["kind"] == "resume"'),("producer_session.answers","claims[0][:3]"),
      ("producer_session.answers",'wo in self.state.get("resolved"'),("producer_session.answers",'item["results"] > last["results"]'))
calls("continuity","producer_session.finish_turn",("producer_session.turn_record","Save observed inputs and pending attempts"))
calls("continuity","producer_session.reconcile",("producer_session.turn_record","Remember a clean hold without repeating it"))
trace("startup","Branch","producer_session.answers","Cleared question","A new editor clearance can wake a known order unless it is unsafe or isolated",
      ("producer_session.answers",'unsafe.update(self.state.get("isolated"'),("producer_session.answers",'item["kind"] == "creative_question"'),
      ("producer_session.answers",'editor_attempted'))
trace("startup","Branch","producer_session.answers","Named order or backlog","Try available named orders before authorized ready or restore hints",
      ("producer_session.answers","unavailable = unsafe"),("producer_session.answers",'for wo in self.plan.get("orders"'),
      ("producer_session.answers",'if self.backlog:'),("producer_session.answers",'if item["kind"] in ("ready", "restore")'))
trace("checkout","Process","producer_session.provision","git worktree add","Create a new local branch off the configured base. The producer must separately claim the order",
      ("producer_session.provision",'"worktree", "add"'),("producer_session.provision","Use claim_next_work"))
trace("checkout","Process","producer_session.launch","codex exec","Child runs in the order worktree with a pinned MCP adapter",
      ("producer_session.launch",'cmd = ["codex", "exec"'),("producer_session.launch",'proc = subprocess.Popen(cmd+'),
      ("producer_session.launch",'mcp_servers.reviewstudio.args='))
trace("checkout","Instruction","producer_session.turn","Codex instructions","The prompt delegates work. Actual tool calls depend on the harness",
      ("producer_session.turn","context = dict("),("producer_session.turn","outcome = self.launch("),
      ("producer_session","Record real worker progress and results."))
trace("continuity","Branch","producer_session.run","Wait for capacity","An occupied slot seen by the loop waits. Occupancy discovered inside observe stops reconciliation",
      ("producer_session.run",'elif session.get("occupied_workers")'),("producer_session.run",'waiting = "busy"'),
      ("producer_session.observe",'not session["occupied_workers"]'))
trace("continuity","Branch","producer_session.run","Hold without a waiting worker","If nothing else qualifies, report held orders and keep watching",
      ("producer_session.run",'if self.state["held"]:'),("producer_session.run",'No other eligible work.'),
      ("producer_session.run",'self.call("wait_for_producer_change"'))
trace("continuity","Branch","producer_session.reconcile","Keep a clean hold","With no local edits, a hold or empty completion records any required department IDs",
      ("producer_session.reconcile",'or no_result:'),("producer_session.reconcile",'pending = [r["id"]'),
      ("producer_session.reconcile",'self.save(held='))
trace("continuity","Branch","producer_session.reconcile","Recognize saved publication","A new receipt and a clean checkout finish the turn before retry logic",
      ("producer_session.reconcile",'if published:'),("producer_session.reconcile",'self.finish_turn(f"{wo} · Review saved'))
trace("continuity","Branch","producer_session.run","Local loop exit","At 25 seconds remaining the loop stops. Pending tasks or holds skip the explicit end call",
      ("producer_session.run","while self.deadline-time.monotonic() > 25"),("producer_session.run",'if not self.state["held"] and not self.state.get("task")'))
trace("continuity","Trigger","production_events","producer_signals","Recorded production events also advance the project revision",
      ("producer_pool.install",'"production_events": ["INSERT"]'),("producer_pool.install","revision=revision+1"))
trace("integration","Tool","team_git.merge_next","team.begin_merge","A separate integration command requests the lock",
      ("team_git.merge_next",'call("begin_merge"'),("team","@tool(Project)\ndef begin_merge(args, req)"),("team","from work_queue import Available, Project, candidates, context, tool"),("work_queue.tool","HANDLERS[fn.__name__]"),("app","**work_queue.HANDLERS"))
trace("integration","Tool","team_git.merge_next","team.finish_merge","Report the attempt and its merge outcome",
      ("team_git.merge_next",'call("finish_merge"'),("team","@tool(MergeResult)\ndef finish_merge(args, req)"),("team","from work_queue import Available, Project, candidates, context, tool"),("work_queue.tool","HANDLERS[fn.__name__]"),("app","**work_queue.HANDLERS"))

# Transitions that can interrupt a seemingly straightforward handoff.
calls("permission","producer_session.connect",
      ("producer_session.startup","Recheck startup before a request, acquisition or reconnect"),
      ("producer_session.snapshot","While waiting, check the request and the associated grant"))
tool("permission","connect","wait_for_producer_change","Still pending • wait up to 20 seconds before checking again")
trace("permission","Stop","producer_session.connect","Unusable grant","A request disappearing from pending does not establish approval",
      ("producer_session.connect",'if not any(r["id"] == state["request"]'),("producer_session.connect",'grant = next('),
      ("producer_session.connect","self.match(grant)"),("producer_session.match",'require(row and row["holder_key_id"]'))
trace("identity","Stop","auth._resolve_actor","HTTP 401","Reject a revoked or expired API key or disabled account",
      ("auth._resolve_actor","Invalid or revoked API key"),("auth._resolve_actor","This API key expired on"),
      ("auth._resolve_actor","if created_by is None:"),("auth._resolve_actor","if not creator or not creator"))
calls("answer","tickets_inbox.get_inbox",("tickets_inbox.build_inbox","Build the requested inbox under the resolved identity"))
for decision, description in [
    ("discuss","Discussion request or applicable discussion state"),
    ("wait","Dependencies block action"),
    ("checkout_revision","Changes requested without a checkout"),
    ("revise","Changes requested on checked-out work"),
    ("record_approval","Approved review has no commit to merge"),
    ("reconcile","Approved commit without an active checkout"),
    ("resolve_hold","Integration has outstanding reasons"),
    ("merge_queue","Eligible and queued • still needs separate integration"),
]:
    trace("answer","Branch","review_flow.next_action",decision,description,
          ("review_flow.next_action","Advice only."),("review_flow.next_action",f'return "{decision}",'))
calls("continuity","producer_session.run",("producer_session.check_departments","Recheck held orders before new selection"),
      ("producer_session.reconcile","Reconcile an unfinished saved task before entering the loop"))
calls("continuity","producer_session.turn",("producer_session.observe","Check state before launch"),
      ("producer_session.isolate","Dirty tree or changed retry • preserve without launching"))
trace("continuity","Branch","producer_session.dispatch","Worktree setup hold","Caught setup errors hold the order before a worker starts",
      ("producer_session.dispatch","except (RuntimeError"),("producer_session.dispatch",'self.save(held={**self.state["held"]'),
      ("producer_session.dispatch","Inspect worktree setup."))
trace("continuity","Branch","producer_session.run","Discard stale retry","Choose again when the order or feedback IDs changed",
      ("producer_session.run",'if wo != task["wo"]'),("producer_session.run","self.save(task=None, attempt=0, retry=None)"))
trace("continuity","Wait","producer_session.run","Quota wait","A reported compute pause takes precedence over dispatch",
      ("producer_session.run",'elif session.get("compute_paused")'),("producer_session.run",'self.call("wait_for_producer_change"'))
trace("continuity","Stop","producer_session.run","Session replaced","Stop if the brief reports another holder or generation",
      ("producer_session.run",'require(session["state"] == "mine"'),("producer_session.run","Session was stopped or replaced"))
trace("continuity","Retry","Service exit","Restart on failure","The supplied service restarts on failure after 15 seconds, except exit 78",
      ("producer-session","ExecStart="),("producer-session","Restart=on-failure"),
      ("producer-session","RestartSec=15"),("producer-session","RestartPreventExitStatus=78"))
trace("continuity","Stop","producer_session.beat","Cancelled or expiring","The heartbeat guard also checks the 12-second cutoff during an active turn",
      ("producer_session.beat","self.deadline-12"),("producer_session.beat",'not beat["cancel"]'),("producer_session.launch","self.beat()"))
trace("continuity","Branch","producer_session.run","Repair check","Explicit repair skips isolated work and can clear eligible ordinary holds",
      ("producer_session.run",'if repair and self.state["held"]'),("producer_session.run",'if wo in self.state.get("isolated"'),
      ("producer_session.run",'order["stage"] != "blocked"'),("producer_session.run",'del held[wo]'))
trace("continuity","Wait","producer_session.run","Idle polling","Wait up to 18 seconds per loop, bounded by the next retry and the session deadline",
      ("producer_session.run","delay = 18 if"),("producer_session.run","delay = min(delay"),
      ("producer_session.run","after=brief[\"wake_revision\"]"))
trace("continuity","Tool","team_git.report_location","work_queue.record_checkout_location","Send the location and stopped flag using the provided tool caller",
      ("team_git.report_location",'call("record_checkout_location"'),("team_git.report_location","stopped=stopped"),("work_queue","def record_checkout_location("),
      ("work_queue.tool","HANDLERS[fn.__name__]"),("app","**work_queue.HANDLERS"))
trace("continuity","Branch","producer_pool.save","Return or keep checkout","Require a stopped writer, enabled pool, verified clean revision and passing protection checks",
      ("producer_pool.save","if body.stopped:"),("producer_pool.save",'latest and latest[0]'),
      ("producer_pool.save",'elif not policy'),("producer_pool.save","elif body.dirty or not body.remote_verified"),
      ("producer_pool.save","Verify worker shutdown and resolve the current review"),("producer_pool.save","returned = body.stopped and not reason"))
trace("continuity","Branch","producer_session.pause_task","Quota disposition","A verified return completes this order locally. Retry an unchanged turn after reset or hold uncertain work",
      ("producer_session.pause_task","if returned:"),("producer_session.pause_task",'self.observe(wo) == task["before"]'),
      ("producer_session.pause_task",'self.save(failure="quota"'),("producer_session.pause_task","held={**"))
trace("storage","Task","producer_pool.maintenance","producer_pool.sweep_all","Run the sweep off the event loop and sleep 15 seconds between attempts",
      ("producer_pool.maintenance","asyncio.to_thread(sweep_all)"),("producer_pool.maintenance","asyncio.sleep(15)"))
trace("storage","Branch","producer_pool.inspect_pool","Unused reservation timeout","Return due applies only to eligible unstarted work after the idle deadline. Disconnection alone is insufficient",
      ("producer_pool.inspect_pool",'reason = "Verify workspace and checkpoint"'),("producer_pool.inspect_pool","if alert and not reason"),
      ("producer_pool.inspect_pool",'reason = "Automatic return disabled"'),("producer_pool.inspect_pool",'else "return_due"'))
trace("answer","Branch","reviews.submit_feedback","Official decision and notes","A Pow Wow answer overrides the submitted decision. Otherwise an approval can retain comments",
      ("reviews.submit_feedback",'decision = "pow_wow" if any'),("reviews.submit_feedback","submitted = body.decision"),
      ("reviews.submit_feedback","body.general_comment.strip(), decision, submitted"),("reviews.submit_feedback","new_status = decision"))
trace("answer","Branch","reviews.submit_feedback","Advisory response","A commenter without decision permission goes down the advisory path",
      ("reviews.submit_feedback","is_advisory = not can_decide(perm)"),("reviews.submit_feedback",'decision = "advisory"'))
trace("continuity","Branch","producer_session.launch","Hard turn timeout","Journal timeout before signalling the group. Confirm shutdown before returning to the turn",
      ("producer_session","TURN_TIMEOUT_SECONDS = 3600"),("producer_session.launch","150 if check else TURN_TIMEOUT_SECONDS"),
      ("producer_session.launch","if time.monotonic() >= limit:"),("producer_session.launch",'self.save(failure="timeout")'),
      ("producer_session.launch","os.killpg(proc.pid, signal.SIGTERM)"),("producer_session.launch","os.killpg(proc.pid, signal.SIGKILL)"),
      ("producer_session.launch","if not live_group(proc.pid)"),("producer_session.launch","self.stopped()"),
      ("producer_session.launch",'return "timeout"'),
      ("producer_session.turn","outcome = self.launch("),("producer_session.turn","self.reconcile()"))
trace("continuity","Branch","producer_session.launch","Worker outcome","A normal exit can report completion, an access issue, a requested hold or failure. Apply the checks in code order",
      ("producer_session.launch",'response.endswith("TURN_COMPLETE")'),("producer_session.launch",'return "interactive"'),
      ("producer_session.launch",'return "repair"'),("producer_session.launch",'return "hold"'),("producer_session.launch",'return "failed"'))

trace("continuity","Branch","producer_session.reconcile","Timeout outcome","After ownership checks, isolate unless a new publication is saved on a clean worktree",
      ("producer_session.reconcile","self.observe(wo)"),("producer_session.reconcile",'self.state.get("failure") == "timeout"'),
      ("producer_session.reconcile",'self.isolate(wo, after, "Turn timed out.'),("producer_session.reconcile",'if published:'),
      ("producer_session.run",'if repair and self.state.get("failure") != "timeout"'),
      ("test_producer_recovery.run",'assert state()["isolated"][wo]["failure"] == "timeout"'))
trace("continuity","Stop","producer_session.launch","Unsafe timeout","A startup timeout, access error or unconfirmed shutdown still stops dispatch",
      ("producer_session.launch","Unattended startup check timed out"),("producer_session.launch","timed out with an access error"),
      ("producer_session.launch","self.stopped()"),("producer_session.stopped","Verify previous process group stopped"))
