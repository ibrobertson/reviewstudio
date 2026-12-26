"""Two departments, a scoped contributor and a producer, using disposable HTTP and MCP clients."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_team_collaboration import login, mcp_call, PW


def run(study=False, clips=None, interactive=False, questions=False):
    with TemporaryDirectory() as td:
        owner = make_client(Path(td), quota_mb=300, max_file_mb=90)
        owner.post("/api/auth/setup", json=dict(username="director", password=PW)).raise_for_status()
        game = "canyon"
        owner.post("/api/projects", json=dict(slug=game, name="Canyon")).raise_for_status()
        owner.post("/api/projects", json=dict(slug="other", name="Other")).raise_for_status()
        base = "/api/projects/canyon/production"
        url = base + "/requests-to-departments"
        key = owner.post("/api/admin/api-keys", json=dict(name="Producer", project_slug=game)).json()["key"]
        agent = TestClient(owner.app, headers={"X-API-Key": key})

        def member(name, dept):
            uid = owner.post("/api/admin/users", json=dict(username=name, display_name=name, password=PW)).json()["user"]["id"]
            owner.post(f"/api/admin/users/{uid}/grants", json=dict(scope_type="dept", project_slug=game,
                        scope_value=dept, permission="contributor")).raise_for_status()
            return login(owner.app, name)

        art = member("artist", "art")
        sound = member("sound", "audio")

        def call(name, error=None, caller=agent, **args):
            resp = mcp_call(caller, "tools/call", dict(name=name, arguments=dict(project=game, **args))).json()
            assert "result" in resp, resp
            result = resp["result"]
            if error:
                assert result["isError"] and f"HTTP {error}" in result["content"][0]["text"], result
                return
            assert not result["isError"], result
            return result["structuredContent"]

        def post(client, action, status=200, **kw):
            data = dict(project=game, action=action, message="Check the riverbank", idempotency_key=uuid4().hex)
            data.update(kw)
            r = client.post(url, json=data)
            assert r.status_code == status, (r.status_code, r.text)
            return r.json()

        def item(kind, ident, **extra):
            return dict(idempotency_key=uuid4().hex, expected_version=0, kind=kind, item_id=ident, title=ident,
                        outcome_md="Reach the river", criteria=["Observe the current"], state="confirmed", **extra)

        call("update_roadmap", changes=[item("milestone", "M1"), item("feature", "F-001", milestone_id="M1")])

        def order(title, dept):
            return call("create_work_order", title=title, dept=dept, brief_md="Test the route",
                        milestone_id="M1", feature_id="F-001", idempotency_key=uuid4().hex)["wo"]

        wo = order("Walk to the riverbank", "engineering")
        follow = order("Record the water", "audio")
        ask = dict(wo=wo, kind="consultation", target_dept="art")
        post(art, "open", 403, **ask)
        post(owner, "open", 422, **ask, role="designer")
        post(owner, "open", 422, **dict(ask, target_dept="engineering"))
        post(owner, "open", 422, **dict(ask, target_dept="unknown"))
        post(owner, "open", 404, **ask, related_wo="WO-999")
        assert TestClient(owner.app).get(url).status_code in (401, 403)
        assert agent.get(url.replace("canyon", "other")).status_code == 403
        assert owner.get(url, params={"request_id": 0}).status_code == 422
        assert not owner.get(url).json()["requests"]
        question = post(owner, "open", **ask, idempotency_key="first-question")
        assert post(owner, "open", **ask, idempotency_key="first-question")["replayed"]
        post(owner, "open", 409, **ask, idempotency_key="first-question", message="Something else")
        qid = question["request_id"]
        assert not sound.get(url).json()["requests"]
        assert sound.get(url, params=dict(request_id=qid)).status_code == 404
        assert not owner.get(url.replace("canyon", "other")).json()["requests"]
        assert art.get(url).json()["requests"][0]["id"] == qid
        assert any(n["target_type"] == "department_request" for n in art.get("/api/notifications").json()["notifications"])
        post(sound, "reply", 404, request_id=qid, expected_version=1)
        post(owner, "resolve", 403, request_id=qid, expected_version=1)

        def reply(i):
            return art.post(url, json=dict(action="reply", project=game, message=f"Reply {i}",
                            request_id=qid, expected_version=1, idempotency_key=uuid4().hex)).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(reply, [1, 2])) == [200, 409]
        post(art, "resolve", request_id=qid, expected_version=2, message="Keep the shoreline clear.")
        history = call("list_department_requests", request_id=qid)["requests"][0]
        assert [m["action"] for m in history["messages"]] == ["open", "reply", "resolve"]
        collab = post(owner, "open", wo=wo, kind="collaboration", target_dept="audio", related_wo=follow)
        assert sound.get(url, params=dict(request_id=collab["request_id"])).json()["requests"][0]["messages"][0]["related_wo"] == follow
        print("PASS private routing, history, linked orders, retries and concurrent replies")

        if interactive:
            import json
            from unittest.mock import patch
            import production
            def enable(client, machine):
                profile = dict(harness="Claude", computer=machine)
                kid = call("get_game_setup", caller=client)["agent"]["key_id"]
                url = f"/api/projects/{game}/game-setup/producers/{kid}"
                owner.put(url, json=profile).raise_for_status()
                assert call("get_game_setup", caller=client)["interactive"]
            owner.put(base+"/idle-pool", json=dict(enabled=True)).raise_for_status()
            enable(agent, "One")
            peer_key = owner.post("/api/admin/api-keys", json=dict(name="Second", project_slug=game)).json()["key"]
            peer = TestClient(owner.app, headers={"X-API-Key": peer_key})
            enable(peer, "Two")
            full = call("get_producer_brief")
            compact = call("get_producer_brief", compact=True)
            assert compact["interactive"] and compact["needs"] == full["needs"]
            assert len(json.dumps(compact)) < len(json.dumps(full)) and "revision" not in compact["startup"]
            first_page = call("get_producer_brief", compact=True, limit=1)
            second_page = call("get_producer_brief", compact=True, limit=1, offset=1)
            assert first_page["needs"] + second_page["needs"] == full["needs"]
            assert first_page["ready_revision"] == second_page["ready_revision"] == full["ready_revision"]
            print("PASS interactive brief bytes", len(json.dumps(full)), "to", len(json.dumps(compact)))
        else:
            call("get_game_setup")
            startup = call("get_producer_brief")["startup"]
            token = call("get_inbox", mine=True, startup_revision=startup["revision"])["startup_token"]
            req = call("request_production_session", client="codex", scope=[wo], max_workers=1, startup_token=token,
                       idempotency_key="request-producer")
            granted = owner.post(base + f"/requests/{req['request_id']}/decide", json=dict(approve=True)).json()
            call("acquire_producer_session", client="codex", grant_id=granted["grant_id"], idempotency_key="grant-producer")
            post(agent, "open", 403, **dict(ask, wo=follow))
        def take():
            return call("claim_next_work", target_type="wo", wo=wo, paths=["src/walk"],
                        interactive=interactive, branch="" if study else "walk")["claim"]["id"]

        if interactive:
            with patch.object(production, "_build_snapshot", wraps=production._build_snapshot) as builds:
                cid = take()
                assert builds.call_count == 1
            def reserve(target, path, error=None):
                return call("claim_next_work", error, caller=peer, target_type="wo", wo=target, interactive=True, paths=[path])
            assert reserve(wo, "sound")["claim"] is None
            reserve(follow, "src/walk/nested", 409)
            call("get_assignment", 403, caller=peer, claim_id=cid)
        else:
            cid = take()

        def package():
            return call("get_assignment", claim_id=cid)

        def start(role, code=None, **extra):
            return call("record_worker_progress", code, wo=wo, claim_id=cid, role=role,
                        next_step="Check movement", idempotency_key=uuid4().hex, **extra)

        def report(role, worker, template, paths, code=None, **fields):
            result = dict(template, role=role, status="done", revision="a"*40, summary="Check complete",
                          next_step="Review", changed_paths=paths,
                          checks_and_results=[dict(c, outcome="pass", evidence_ids=["test"]) for c in
                                              template.get("checks_and_results") or [dict(name="Verify")]],
                          evidence=[dict(id="test", kind="text", description="Checked on the bank")])
            result.update(fields)
            ids = dict(worker_run_id=worker["worker_run_id"], worker_run_version=worker["version"]) if worker else {}
            return call("submit_department_result", code, result=result, claim_id=cid,
                        idempotency_key=uuid4().hex, **ids)

        if questions:
            # The normal --ask payload can collect independent choices on the same native WO.
            ids = []
            for prompt in ("Which route?", "Which sound?"):
                meta = dict(project_slug=game, work_order=wo, dept="engineering", title="Walk to the riverbank",
                            questions=[dict(q=prompt, options=["A","B"], proposal=1)])
                saved = agent.post("/api/reviews", data=dict(metadata=json.dumps(meta))).raise_for_status().json()
                ids.append(saved["review"]["id"])
            # Revise one discussion without explicitly superseding the older round.
            meta["thread_key"] = saved["review"]["thread_key"]
            revised = agent.post("/api/reviews", data=dict(metadata=json.dumps(meta))).raise_for_status().json()
            assert revised["review"]["thread_key"] == meta["thread_key"]
            assert not owner.get("/api/reviews/"+ids[-1]).json()["round_live"]
            ids[-1] = revised["review"]["id"]
            for rid in ids:
                path = f"/api/reviews/{rid}"
                view = owner.get(path).json()
                assert view["round_live"] and view["review"]["is_study"] and not view["active_claim"]["can_complete"]
                owner.post(path+"/feedback", json=dict(decision="answered", general_comment="Choose A")).raise_for_status()
                reply = next(f for f in package()["pending_feedback"] if f["review_id"] == rid)
                call("advance_work_order", wo=wo, claim_id=cid, expected_version=package()["order"]["version"],
                     review_id=rid, feedback_ids=[reply["id"]], disposition="noted",
                     next_step="Use A", idempotency_key=uuid4().hex)
            after = package()
            assert {r["review_id"] for r in after["direction"]} == set(ids)
            assert after["checkout"]["state"] == "active" and not after["edit_holds"]
            assert not call("list_merge_queue")["queue"]
            assert any(n["kind"] == "resume" and n["wo"] == wo for n in call("get_producer_brief")["needs"])
            import db
            with db.get_conn() as conn:
                assert not conn.execute("SELECT 1 FROM open_direction_reviews WHERE work_order=?", (wo,)).fetchone()
            print("PASS two independent questions on one native order, no delivery")
            return

        start("art-director", 422)
        first = package()
        resume, = [n for n in call("get_producer_brief")["needs"] if n["kind"] == "resume"]
        assert resume["claim_id"] == cid and resume["results"] == 0 and resume["wo"] == wo, resume
        t = first["result_template"]
        if study:
            import io
            import json
            from PIL import Image
            image = io.BytesIO()
            Image.new("RGB", (32, 24)).save(image, format="PNG")
            kind, ext, mime = ("video", ".mp4", "video/mp4") if clips else ("screenshot", ".png", "image/png")
            primary = dict(t, revision="a"*40, status="partial", summary="Two presentation frames",
                           next_step="Outstanding playthrough", changed_paths=[], remaining_risks=["Playthrough pending"],
                           evidence=[dict(id=k, kind=kind, filename=k+ext, description=k)
                                     for k in ("current", "patch")])
            meta = dict(project=game, claim_id=cid, result=primary, idempotency_key=uuid4().hex)
            res = agent.post(base+"/results", data=dict(metadata=json.dumps(meta)),
                             files=[("files", (k+ext, (clips/(k+ext)).read_bytes() if clips else image.getvalue(), mime))
                                    for k in ("current", "patch")])
            assert res.status_code == 200, res.text
            media = res.json()["result_id"]
            if not interactive:
                call("advance_work_order", wo=wo, claim_id=cid, expected_version=first["order"]["version"],
                     to_stage="blocked", next_step="Playthrough still required", idempotency_key=uuid4().hex)
                assert package()["assignment_revision"] != first["assignment_revision"]
                assert package()["evidence_revision"] == first["evidence_revision"]
            first = package()
            t = first["result_template"]
        else:
            report(t["role"], start(t["role"]), t, ["src/walk/step.gd"])
        review = call("update_department_request", action="open", wo=wo, target_dept="art", role="art-director",
                      message="Check the composition", kind="review", required=True, idempotency_key="request-art")
        rid = review["request_id"]
        pending = call("get_producer_brief")
        assert any(x["id"] == rid for x in pending["department_requests"])
        assert not any(n["kind"] == "resume" for n in pending["needs"])
        assigned = package()
        assert assigned["assignment_revision"] == first["assignment_revision"]
        assert assigned["specialist_roles"] == ["art-director"]
        assert len(assigned["department_requests"]) == 2
        assert assigned["checkout"]["paths"] == ["src/walk"]
        start("art-director", 422, paths=["src/walk"])
        start("art-director", 422)
        start("art-director", 409, department_request_id=qid)
        specialist = start("art-director", department_request_id=rid)
        if not interactive:
            start("code-reviewer", 409)
        report("art-director", specialist, t, ["src/walk/step.gd"], 422)
        report("art-director", None, t, [], 422)
        result = report("art-director", specialist, dict(t, checks_and_results=[]), [])
        assert not result["gaps"]
        editor = package()["editor_template"]
        assert result["result_id"] in editor["reviewed_result_ids"]
        if study:
            assert media in editor["reviewed_result_ids"]
        clearance = report("review-editor", start("review-editor"), editor, [], editor_decision="READY",
                           remaining_risks=["Implementation playthrough pending"] if study else [])
        if study:
            args = dict(claim_id=cid, editor_result_id=clearance["result_id"], media_result_id=media,
                        question="Which reads better?", options=["Current","Trial"], note="Choose a direction",
                        captions={"current":"Current","patch":"Trial"}, idempotency_key=uuid4().hex)
            call("ask_creative_question", 409, **args)  # Department request still open.
        delivery = dict(claim_id=cid, title="Walk to the riverbank", note="Try the route", commit_sha="a"*40)
        call("submit_for_review", 409, **delivery)
        response = dict(request_id=rid, expected_version=1, revision="a"*40)
        post(agent, "resolve", 403, **response)
        post(agent, "resolve", 409, **dict(response, revision="b"*40), result_id=result["result_id"])
        post(agent, "resolve", **response, result_id=result["result_id"])
        if study:
            checks = package()["workflow"]
            assert checks["review"]["state"] == "blocked"
            assert checks["creative_question"]["state"] == "ready", checks
            needs = call("get_producer_brief")["needs"]
            assert any(i["kind"] == "creative_question" and i["wo"] == wo for i in needs)
            if not interactive:
                assert all(i["wo"] == wo for i in needs)
            assert checks["creative_question"]["media"] == [dict(result_id=media, evidence_ids=["current", "patch"])]
            call("ask_creative_question", 409, **dict(args,media_result_id=result["result_id"]))
            call("ask_creative_question", 409, **dict(args,editor_result_id=1))
            call("ask_creative_question", 422, **dict(args,captions={"other":"Missing"}))
            saved = call("ask_creative_question", **args)
            assert call("ask_creative_question", **args)["replayed"]
            call("ask_creative_question", 409, **dict(args,idempotency_key=uuid4().hex))
            review_id = saved["review"]["id"]
            waiting = call("get_producer_brief", compact=True)
            assert any(c.get("waiting_study") == review_id for c in waiting["checkouts"])
            assert not any(n["wo"] == wo and n["kind"] in ("resume", "creative_question") for n in waiting["needs"])
            if interactive:
                assert any(n["wo"] == follow and n["kind"] == "ready" for n in waiting["needs"])
                assert reserve(follow, "sound")["claim"]
            assert saved["review"]["is_study"] and saved["review"]["thread_key"] != wo
            assert package()["checkout"]["state"] == "active"
            import db
            with db.get_conn() as conn:
                assert not conn.execute("SELECT submitted_review FROM claims WHERE id=?", (cid,)).fetchone()[0]
            if interactive:
                from datetime import timedelta
                import producer_pool
                inspect = producer_pool.inspect_pool
                def delayed(minutes):
                    return patch.object(producer_pool, "inspect_pool", lambda c, g, t: inspect(c, g, t + timedelta(minutes=minutes)))
                with delayed(24 * 60):
                    assert not any(i["claim_id"] == cid for i in call("get_producer_brief")["idle_pool"]["items"])
                # Age the reservation while the director decides.
                with db.get_conn(immediate=True) as conn:
                    conn.execute("UPDATE claims SET heartbeat_at=? WHERE id=?", (db.utc_offset(hours=-26), cid))
                kid = call("get_game_setup")["agent"]["key_id"]
                endpoint = f"/api/projects/{game}/dispatch/{kid}"
                # A deliberate owner override still takes priority over Automatic.
                owner.put(f"/api/projects/{game}/game-setup/producers/{kid}/interactive",
                          json=dict(harness="Claude", computer="One", enabled=True)).raise_for_status()
                mode = owner.put(endpoint, json=dict(action="automatic")).raise_for_status().json()
                assert mode["effective_mode"] == "notify"
            view = owner.get(f"/api/reviews/{review_id}").raise_for_status().json()
            assert owner.patch(f"/api/reviews/{review_id}", json={"thread_key":wo}).status_code == 409
            assert not saved["review"].get("commit_sha") and len(view["media"]) == 2, view.keys()
            owner.post(f"/api/reviews/{review_id}/feedback", json={"decision":"approved",
                       "general_comment":"Keep the smaller cue"}).raise_for_status()
            assert not call("list_merge_queue")["queue"]
            assert any(i["kind"] == "feedback" and i["wo"] == wo for i in call("get_producer_brief")["needs"])
            fid = call("get_inbox", mine=True)["feedback"][0]["id"]
            if interactive:
                def poll():
                    return agent.post(endpoint+"/poll", json=dict(client="claude", key_id=kid)).raise_for_status().json()["job"]
                job = poll()
                assert job["feedback_id"] == fid and job["claim_id"] == cid and not job["execute"]
                agent.post(endpoint+f"/receipt/{job['id']}", json=dict(token=job["token"], state="notified")).raise_for_status()
                assert not poll()
                agent.post(f"/api/claims/{cid}/heartbeat", json={}).raise_for_status()
            version = package()["order"]["version"]
            route = dict(wo=wo, claim_id=cid, expected_version=version, review_id=review_id,
                         feedback_ids=[fid], disposition="noted", next_step="Use the smaller cue in the playthrough",
                         idempotency_key=uuid4().hex)
            for error, changes in [(409, dict(to_stage="awaiting_producer")), (409, dict(claim_id=cid+1)),
                                   (409, dict(expected_version=version-1)), (409, dict(feedback_ids=[fid, fid+1])),
                                   (422, dict(feedback_ids=[])), (422, dict(disposition="")),
                                   (422, dict(integration_commit="b"*40))]:
                call("advance_work_order", error, **dict(route, **changes))
            assert call("get_inbox", mine=True)["feedback"][0]["id"] == fid
            assert package()["pending_feedback"][0]["comment"] == "Keep the smaller cue"
            if interactive:
                with delayed(31):
                    assert any(i["state"] == "held" and i["claim_id"] == cid
                               for i in call("get_producer_brief")["idle_pool"]["items"])
                    assert call("advance_work_order", **route)["acked"] == [fid]
            routed = call("advance_work_order", **route)
            assert routed["acked"] == routed["dispositions"] == [fid]
            assert routed["version"] == version+1, routed
            assert call("advance_work_order", **route)["replayed"]
            call("advance_work_order", 409, **dict(route, expected_version=version+1, idempotency_key=uuid4().hex))
            after = package()
            assert not after["pending_feedback"] and not call("get_producer_brief")["pending_feedback"]
            direction = after["direction"][0]
            assert direction["next_step"] == route["next_step"] and direction["comment"] == "Keep the smaller cue"
            assert call("get_producer_brief", compact=True)["checkouts"][0]["direction"] == [direction]
            assert not call("get_inbox", mine=True)["feedback"]
            assert after["checkout"]["state"] == "active" and "in_review" not in after["edit_holds"]
            if interactive:
                import db
                assert after["order"]["stage"] == "claimed" and not after["edit_holds"]
                with delayed(16):
                    choices = call("get_producer_brief", compact=True)["needs"]
                assert any(n["kind"] == "resume" and n["claim_id"] == cid for n in choices), choices
                with db.get_conn() as conn:
                    for table in ("production_session_requests", "production_grants", "production_leases"):
                        assert not conn.execute("SELECT 1 FROM "+table).fetchone()
            else:
                assert after["order"]["stage"] == "blocked" and after["order"]["next_step"] == "Playthrough still required"
            assert after["workflow"]["integration"]["state"] == "blocked"
            assert not call("list_merge_queue")["queue"]
            print("PASS study notes routed once, checkout active, no integration", "interactive" if interactive else "blocked")
            return
        assert package()["workflow"]["review"]["state"] == "ready"
        assert package()["workflow"]["creative_question"]["state"] == "blocked"
        assert not any(n["kind"] == "creative_question" for n in call("get_producer_brief")["needs"])
        start("art-director", 422)
        advice = post(agent, "open", **ask, role="art-director")["request_id"]
        post(agent, "resolve", 409, request_id=advice, expected_version=1, result_id=result["result_id"])
        def advise(**extra):
            return report("art-director", start("art-director", department_request_id=advice),
                          dict(t, checks_and_results=[]), [], revision="", **extra)
        old = advise()
        newer = advise(remaining_risks=["Lighting could change later"])
        post(agent, "resolve", 409, request_id=advice, expected_version=1, result_id=old["result_id"])
        post(agent, "resolve", 409, request_id=advice, expected_version=1, result_id=newer["result_id"])
        assert package()["workflow"]["review"]["state"] == "ready"
        post(agent, "resolve", request_id=advice, expected_version=1, result_id=advise()["result_id"])
        assert package()["workflow"]["review"]["state"] == "ready"
        print("PASS optional advice cannot supersede a review or block delivery")

        post(owner, "reopen", request_id=rid, expected_version=2)
        post(agent, "resolve", 409, request_id=rid, expected_version=3, revision="a"*40, result_id=result["result_id"])
        post(art, "resolve", request_id=rid, expected_version=3, revision="b"*40)
        assert "current commit" in " ".join(package()["workflow"]["review"]["reasons"])
        call("submit_for_review", 409, **delivery)
        post(owner, "reopen", request_id=rid, expected_version=4)
        post(art, "resolve", request_id=rid, expected_version=5, revision="a"*40)
        print("PASS bounded specialist assignment, exact revision, evidence and publication hold")

        published = call("submit_for_review", **delivery)
        review_id = published["review"]["id"]
        owner.post(f"/api/reviews/{review_id}/feedback", json={"decision":"approved"}).raise_for_status()
        assert len(call("list_merge_queue")["queue"]) == 1
        issue = post(owner, "open", **ask, required=True)["request_id"]
        assert not call("list_merge_queue")["queue"]
        post(art, "escalate", request_id=issue, expected_version=1)
        post(agent, "decide", 403, request_id=issue, expected_version=2)
        post(art, "resolve", 403, request_id=issue, expected_version=2)
        post(owner, "decide", request_id=issue, expected_version=2, message="Keep the earlier composition.")
        assert len(call("list_merge_queue")["queue"]) == 1
        assert len(call("list_department_requests")["requests"]) == 1
        assert package()["checkout"]["claimed_by_key_id"] == first["checkout"]["claimed_by_key_id"]
        print("PASS owner-only escalation and merge holds preserve the original checkout and approval")

        direct = post(owner, "open", wo=wo, kind="escalation", message="Choose a direction")["request_id"]
        assert not call("list_merge_queue")["queue"]
        post(agent, "cancel", 403, request_id=direct, expected_version=1)
        post(owner, "decide", request_id=direct, expected_version=1)
        extra = post(owner, "open", wo=wo, kind="review", target_dept="art", required=True)["request_id"]
        post(art, "escalate", request_id=extra, expected_version=1)
        post(owner, "decide", 403, request_id=extra, expected_version=2)
        post(owner, "return", request_id=extra, expected_version=2)
        post(art, "resolve", 422, request_id=extra, expected_version=3, revision="abc")
        post(agent, "cancel", 403, request_id=extra, expected_version=3)
        post(owner, "cancel", request_id=extra, expected_version=3, message="The earlier assessment covers this.")
        assert len(call("list_merge_queue")["queue"]) == 1
        assert [m["action"] for m in call("list_department_requests", request_id=extra)["requests"][0]["messages"]] == [
            "open", "escalate", "return", "cancel"]
        import db
        with db.get_conn(immediate=True) as conn:
            conn.execute("""INSERT INTO merge_locks(project_slug,claim_id,review_id,commit_sha,started_at,user_id,attempt)
                VALUES(?,?,?,?,?,?,?)""", (game, cid, review_id, "a"*40, db.utc_now(), first["checkout"]["claimed_by_user_id"], "test"))
        post(owner, "open", 409, **ask, required=True)
        post(owner, "reopen", 409, request_id=extra, expected_version=4)
        post(owner, "escalate", 409, request_id=collab["request_id"], expected_version=1)
        print("PASS direct decisions, returned reviews, cancellation history and merge lock")

        def producer(name):
            k = owner.post("/api/admin/api-keys", json=dict(name=name, project_slug=game)).json()
            return k["api_key"]["id"], TestClient(owner.app, headers={"X-API-Key": k["key"]})

        _, former = producer("Audio")
        next_id, successor = producer("Next shift")
        claim = call("claim_next_work", caller=former, target_type="wo", wo=follow,
                     paths=["src/water"], branch="water")["claim"]
        open_id = post(former, "open", wo=follow, kind="consultation", target_dept="art",
                       role="art-director", required=True)["request_id"]
        owner.post(f"/api/claims/{claim['id']}/reassign",
                   json=dict(user_id=claim["claimed_by_user_id"], key_id=next_id)).raise_for_status()
        call("get_assignment", 403, caller=former, claim_id=claim["id"])
        db.init_db()
        after = call("get_assignment", caller=successor, claim_id=claim["id"])
        assert [r["id"] for r in after["department_requests"]] == [open_id]
        assert after["specialist_roles"] == ["art-director"]
        assert after["checkout"]["paths"] == ["src/water"]
        post(art, "resolve", request_id=open_id, expected_version=1)
        assert not call("get_assignment", caller=successor, claim_id=claim["id"])["department_requests"]
        with db.get_conn() as conn:
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
        print("PASS handoff preserves the discussion without sharing checkout access")


if __name__ == "__main__":
    run()
    run(study=True)
    run(study=True, interactive=True)
    run(interactive=True, questions=True)
