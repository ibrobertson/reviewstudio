"""Cross-account regression checks for review requests, reactions, votes and the activity log."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_notifications import PW, login, kinds


def run():
    with TemporaryDirectory() as tmp:
        owner = make_client(Path(tmp))
        import db
        app = owner.app
        setup = owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
        agent = TestClient(app, headers={"X-API-Key": setup.json()["api_key"]})
        owner.post("/api/projects", json=dict(name="Grove", slug="grove")).raise_for_status()
        rid = owner.post("/api/reviews", data={"metadata":json.dumps(dict(
            project="Grove", project_slug="grove", title="Compare trees", dept="art"))}).raise_for_status().json()["review"]["id"]
        review = "/api/reviews/" + rid
        scope = dict(scope_type="project", project_slug="grove", scope_value="grove")
        users, ids, grants = {}, {}, {}
        for name, role in [("artist","commenter"), ("writer","commenter"), ("watcher","viewer"), ("leadperson","lead")]:
            uid = owner.post("/api/admin/users", json=dict(username=name, password=PW,
                can_create_projects=name=="writer")).raise_for_status().json()["user"]["id"]
            g = owner.post(f"/api/admin/users/{uid}/grants", json=dict(scope, permission=role)).raise_for_status()
            users[name], ids[name], grants[name] = login(app,name), uid, g.json()["grant"]["id"]
        artist, writer, watcher, lead = (users[n] for n in ("artist","writer","watcher","leadperson"))
        share = owner.post("/api/admin/shares", json=dict(scope,permission="commenter")).raise_for_status().json()["share"]
        guest = TestClient(app)
        guest.post("/api/auth/share-session", json=dict(token=share["token"])).raise_for_status()
        assignment = review + "/reviewer"
        audit = "/api/activity-log"
        for denied in (guest, agent, TestClient(app)):
            for url in (assignment, audit, "/api/ideas"):
                assert denied.get(url).status_code in (401,403)
        assert artist.get(audit).status_code == 403
        assert watcher.get(assignment).json()["candidates"] is None
        options = owner.get(assignment).raise_for_status().json()["candidates"]
        assert "watcher" not in {u["username"] for u in options}
        assign = dict(user_id=ids["artist"])
        assert artist.put(assignment,json=assign).status_code == 403
        assert owner.put(assignment,json=dict(user_id=ids["watcher"])).status_code == 422
        for _ in range(2):
            assert lead.put(assignment,json=assign).raise_for_status().json()["waiting_on"] == "artist"
        assert kinds(artist).count("review_request")==1
        assert owner.get("/api/reviews").json()["reviews"][0]["waiting_on"] == "artist"
        assert guest.get("/api/reviews").json()["reviews"][0]["waiting_on"] is None
        fb = artist.post(review+"/feedback",json=dict(general_comment="private feedback")).raise_for_status().json()["feedback"]
        assert owner.get(assignment).json()["waiting_on"] is None
        assert artist.get("/api/me/activity").json()["items"][0]["feedback_id"] == str(fb["id"])
        reply = writer.post("/api/replies",json=dict(target_type="feedback",target_id=str(fb["id"]),
                            body="private reply")).raise_for_status().json()["reply"]
        for kind, item in [("feedback",fb),("reply",reply)]:
            url = f"/api/discussion/{kind}/{item['id']}/reaction"
            for denied in (guest,agent,watcher):
                assert denied.put(url,json=dict(emoji="👍")).status_code in (401,403)
            assert artist.put(url,json=dict(emoji="bad")).status_code==422
            for emoji in ("👍","🎉"):
                assert writer.put(url,json=dict(emoji=emoji)).raise_for_status().json()["reactions"] == [
                    dict(emoji=emoji,count=1,mine=True)]
            assert owner.put(url,json=dict(emoji="🎉")).json()["reactions"][0]["count"]==2
            writer.put(url,json={"emoji":None}).raise_for_status()
        history = artist.get(review).json()["feedback_history"][0]
        assert history["reactions"] == history["replies"][0]["reactions"] == [dict(emoji="🎉",count=1,mine=False)]
        owner.post(f"{review}/feedback/{fb['id']}/forward").raise_for_status()
        owner.post(f"/api/replies/{reply['id']}/forward").raise_for_status()
        owner.delete(f"/api/replies/{reply['id']}").raise_for_status()
        with db.get_conn() as conn:
            assert conn.execute("SELECT count(*) FROM reply_reactions").fetchone()[0] == 0

        def board(client):
            return client.get("/api/ideas?project=grove").raise_for_status().json()["ideas"]

        private = dict(project_slug="grove",type="idea",title="Wind in trees",details="private details")
        ticket = artist.post("/api/tickets",json=private).raise_for_status().json()["ticket"]
        tid = ticket["id"]
        post = "/api/ideas/" + tid + "/publication"
        vote = "/api/ideas/" + tid + "/vote"
        publish = dict(shared=True,title=private["title"])
        assert not board(writer) and not board(watcher)
        assert writer.put(vote,json=dict(voted=True)).status_code==404
        assert owner.put(post,json=publish).status_code==403
        assert artist.put(post,json=dict(shared=True,title="Outdated")).status_code==409
        artist.put(post,json=publish).raise_for_status()
        assert not board(watcher)
        assert not writer.get("/api/tickets?project=grove").json()["tickets"]
        assert "private details" not in str(board(writer))
        assert writer.put(post,json=dict(shared=False)).status_code==403
        for denied in (watcher,guest,agent):
            assert denied.put(vote,json=dict(voted=True)).status_code in (401,403,404)
        for _ in range(2):
            assert writer.put(vote,json=dict(voted=True)).json()["votes"]==1
        assert not board(owner)[0]["mine"] and board(writer)[0]["mine"]
        assert writer.put(vote,json=dict(voted=False)).json()["votes"]==0
        artist.put(post,json=dict(shared=False)).raise_for_status()
        assert not board(writer)
        artist.put(post,json=publish).raise_for_status()
        writer.put(vote,json=dict(voted=True)).raise_for_status()
        artist.patch("/api/tickets/"+tid,json=dict(title="New private title")).raise_for_status()
        assert not board(writer) and board(artist)[0]["votes"]==0
        owner.put(assignment,json=assign).raise_for_status()
        owner.delete(f"/api/admin/grants/{grants['artist']}").raise_for_status()
        assert owner.get(assignment).json()["waiting_on"] is None
        assert not board(artist)
        assert artist.put(f"/api/discussion/feedback/{fb['id']}/reaction",json=dict(emoji="👍")).status_code==404
        owner.post(f"/api/admin/users/{ids['artist']}/grants", json=dict(scope,permission="commenter")).raise_for_status()
        assert owner.get(assignment).json()["waiting_on"] is None
        assert not artist.get(review).json()["can_decide"]
        round_one = dict(project="Grove", project_slug="grove", title="Meadow", dept="art",thread_key="meadow")
        old = owner.post("/api/reviews", data={"metadata":json.dumps(round_one)}).raise_for_status().json()["review"]["id"]
        previous = "/api/reviews/"+old+"/reviewer"
        owner.put(previous,json=assign).raise_for_status()
        owner.post("/api/reviews",data={"metadata":json.dumps(dict(round_one,title="Meadow II",
                                                                   supersede_previous=True))}).raise_for_status()
        assert owner.get(previous).json()["waiting_on"] is None
        owner.put(previous,json=assign).raise_for_status()
        owner.patch("/api/reviews/"+old,json=dict(status="answered")).raise_for_status()
        assert owner.get(previous).json()["waiting_on"] is None
        owner.delete(f"/api/admin/shares/{share['id']}").raise_for_status()
        owner.put(assignment,json=dict(user_id=ids["writer"])).raise_for_status()
        owner.post(review+"/feedback",json=dict(decision="approved",general_comment="owner private")).raise_for_status()
        assert owner.get(assignment).json()["waiting_on"] is None
        records = owner.get(audit).raise_for_status().json()["items"]
        assert {e["category"] for e in records} == {"access","agents","sharing","reviews"}
        assert all(text not in str(records) for text in (share["token"], "private details", "owner private",
                                                        "private reply", "private feedback",setup.json()["api_key"]))
        assert any(e["action"]=="Review approved" for e in records)
        assert any("Revoked link" in e["action"] for e in records)
        assert all(e["category"]=="agents" for e in owner.get(audit+"?category=agents").json()["items"])
        writer.post("/api/projects",json=dict(name="Garden",slug="garden")).raise_for_status()
        garden = dict(scope_type="project",scope_value="garden",project_slug="garden",permission="viewer")
        writer.post("/api/admin/shares",json=garden).raise_for_status()
        assert writer.get(audit+"?project=grove").status_code==403
        assert {r["project_slug"] for r in writer.get(audit).json()["items"]}=={"garden"}
        with db.get_conn() as conn:
            conn.executemany("""INSERT INTO activity_log(project_slug,created_at,actor,category,action,subject)
                VALUES ('grove',?,'test','access','test',?)""",[(db.utc_now(),str(i)) for i in range(55)])
        first = owner.get(audit).json()
        second = owner.get(audit,params={"before":first["next"]}).json()
        assert len(first["items"])==50 and second["items"] and second["items"][0]["id"]<first["next"]
        print("PASS reviewer permissions, notification deduplication, thread reactions, private ideas, votes and audit isolation")


if __name__ == "__main__":
    run()
