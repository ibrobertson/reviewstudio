"""Privacy, permissions and release-note sharing with disposable accounts."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_multi_creator import make_client
from test_notifications import PW, login, upload


def run():
    with TemporaryDirectory() as d:
        owner = make_client(Path(d))
        import db
        app = owner.app
        setup = owner.post("/api/auth/setup", json=dict(username="studio", password=PW)).raise_for_status()
        agent = TestClient(app, headers={"X-API-Key": setup.json()["api_key"]})
        review = upload(agent, "Green bank <new> & improved")
        skipped = upload(agent, "Unfinished note")
        path = "/api/reviews/" + review
        grant = dict(scope_type="project", scope_value="mend-river", project_slug="mend-river")
        for name, permission in [("artist", "commenter"), ("visitor", "viewer")]:
            uid = owner.post("/api/admin/users", json=dict(username=name, password=PW)).json()["user"]["id"]
            g = owner.post(f"/api/admin/users/{uid}/grants", json=dict(grant, permission=permission)).json()["grant"]
            if name == "artist":
                artist_grant = g["id"]
        artist, viewer = login(app, "artist"), login(app, "visitor")
        guest, anon = TestClient(app), TestClient(app)
        token = owner.post("/api/admin/shares", json=dict(grant, permission="commenter")).json()["share"]["token"]
        guest.post("/api/auth/share-session", json={"token": token}).raise_for_status()
        opened = path + "/opened"
        reaction = path + "/reaction"
        activity = "/api/me/activity"
        notes = "/api/projects/mend-river/release-notes"
        for client in (guest, agent, anon):
            assert client.post(opened).status_code in (401, 403)
            assert client.put(reaction, json={"emoji":"👍"}).status_code in (401, 403)
            assert client.get(activity).status_code in (401, 403)
            assert client.get(notes).status_code in (401, 403)

        def seen():
            return owner.post(opened).raise_for_status().json()["seen_by"]

        prefs = "/api/notifications/prefs"
        assert artist.get(prefs).json()["show_review_views"] is False
        assert artist.post(opened).json()["seen_by"] is None
        assert seen() == []
        artist.put(prefs, json=dict(enabled=False, show_review_views=True)).raise_for_status()
        artist.get(path).raise_for_status()
        assert not seen(), "Loading data should not create a view"
        artist.post(opened).raise_for_status()
        first, = seen()
        assert first["username"] == "artist" and first["first_seen"]
        artist.post(opened).raise_for_status()
        assert seen() == [first]
        assert viewer.post(opened).json()["seen_by"] is None
        artist.put(prefs, json=dict(show_review_views=False)).raise_for_status()
        assert not seen()
        artist.put(prefs, json=dict(show_review_views=True)).raise_for_status()
        assert not seen() and not artist.get(prefs).json()["enabled"]
        artist.post(opened).raise_for_status()
        print("PASS opt-in, first view, reads, owner access and opt-out erasure")

        assert viewer.put(reaction, json={"emoji":"👍"}).status_code == 403
        assert artist.put(reaction, json={"emoji":"fake"}).status_code == 422
        for emoji in ["👍", "👍", "🎉"]:
            mine = artist.put(reaction, json={"emoji":emoji}).raise_for_status().json()
            assert mine["reactions"] == [dict(emoji=emoji, count=1, mine=True)]
        assert owner.post(opened).json()["reactions"] == [dict(emoji="🎉", count=1, mine=False)]
        assert artist.put(reaction, json={"emoji":None}).json()["reactions"] == []
        assert owner.get(path).json()["review"]["status"] == "needs_review"
        print("PASS reactions are personal and independent of decisions")

        fb = artist.post(path+"/feedback", json=dict(general_comment="Private feedback")).json()["feedback"]
        artist.post("/api/replies", json=dict(target_type="feedback", target_id=str(fb["id"]), body="My follow-up")).raise_for_status()
        media = owner.get(path).json()["media"][0]["id"]
        artist.post(path+"/redlines", json=dict(media_id=media, kind="image_redline", annotations=[],
                                                  overall_comment="Fix the bank")).raise_for_status()
        artist.post("/api/tickets", json=dict(project_slug="mend-river", title="New idea", type="idea")).raise_for_status()
        post = artist.post("/api/community/posts", data={"metadata": json.dumps(dict(
            title="Bank", game="Mend River", link_url="https://example.org/"))}).json()["post"]
        comments = "/api/community/posts/" + post["id"] + "/comments"
        for i in range(32):
            artist.post(comments, json={"body":f"Comment {i}"}).raise_for_status()
        one = artist.get(activity).raise_for_status().json()
        two = artist.get(activity, params=dict(before=one["next"])).raise_for_status().json()
        both = one["items"] + two["items"]
        assert len(both)==37 and not two["next"]
        assert {r["kind"] for r in both}=={"feedback","redline","ticket","reply","post","comment"}
        assert len({r["comment_id"] for r in both if "comment_id" in r}) == 32
        assert not viewer.get(activity).json()["items"] and not owner.get(activity).json()["items"]
        assert artist.get(activity,params=dict(kind="ticket")).json()["items"][0]["title"]=="New idea"
        owner.delete(f"/api/admin/grants/{artist_grant}").raise_for_status()
        assert not seen() and artist.post(opened).status_code == 404
        assert artist.put(reaction, json={"emoji":"👍"}).status_code == 404
        assert {r["kind"] for r in artist.get(activity).json()["items"]} == {"post","comment"}
        print("PASS history pagination, removed grants and account isolation")

        owner.post(path+"/feedback",json=dict(decision="approved", general_comment="Owner-only text")).raise_for_status()
        assert viewer.get(notes).status_code == 403
        assert owner.get(notes,params={"start":"2026-02-01","end":"2026-01-01"}).status_code == 400
        assert owner.get(notes,params={"end":"2000-01-01"}).json()["items"] == []
        item, = owner.get(notes).raise_for_status().json()["items"]
        assert item["id"] == review and item["thumb_id"] == media
        assert viewer.post(notes,json={"items":[item]}).status_code == 403
        for bad in [dict(id=skipped),dict(title="Incorrect title"),dict(thumb_id=media+1)]:
            assert owner.post(notes,json={"items":[dict(item,**bad)]}).status_code==409
        def publish(entry):
            token = owner.post(notes,json={"items":[entry]}).raise_for_status().json()["token"]
            return token, "/release-notes/"+token
        token, public = publish(item)
        output = anon.get(public).raise_for_status()
        assert "&lt;new&gt; &amp; improved" in output.text and "Unfinished" not in output.text
        assert "Owner-only" not in output.text and "Private feedback" not in output.text
        assert "no-store" in output.headers["cache-control"]
        assert anon.get(public+f"/thumb/{media}").headers["content-type"] == "image/jpeg"
        assert anon.get(public+f"/thumb/{media+1}").status_code == 404
        assert anon.get(path).status_code in (401,403)
        assert viewer.delete(notes+"/"+token).status_code==403
        owner.delete(notes+"/"+token).raise_for_status()
        assert anon.get(public).status_code == anon.get(public+f"/thumb/{media}").status_code == 404
        token, public = publish(dict(item,thumb_id=None))
        assert anon.get(public+f"/thumb/{media}").status_code == 404
        with db.get_conn() as conn:
            conn.execute("UPDATE release_notes SET expires_at='2000-01-01' WHERE token=?", (token,))
        assert anon.get(public).status_code==404
        token, public = publish(item)
        owner.patch(path,json=dict(status="changes_requested")).raise_for_status()
        assert anon.get(public).status_code==404
        print("PASS owner release preview, selection, public image scope, expiry, revocation and approval withdrawal")


if __name__ == "__main__":
    run()
