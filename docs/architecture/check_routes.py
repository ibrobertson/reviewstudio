"""Exercise the real app registrations against the diagram using an isolated Studio data directory."""
import inspect
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))
from test_multi_creator import make_client

PROJECT = "/api/projects/{game}"
ROUTES = {
    "mcp_http.mcp_endpoint": ("POST", "/mcp"),
    "reviews.create_review": ("POST", "/api/reviews"),
    "reviews.submit_feedback": ("POST", "/api/reviews/{review_id}/feedback"),
    "events.sse_events": ("GET", "/api/events"),
    "notifications.list_notifications": ("GET", "/api/notifications"),
    "production.decide_request": ("POST", PROJECT + "/production/requests/{request_id}/decide"),
    "dispatch.poll": ("POST", PROJECT + "/dispatch/{key}/poll"),
    "dispatch.receipt": ("POST", PROJECT + "/dispatch/{key}/receipt/{delivery}"),
    "planning.get_plan": ("GET", PROJECT + "/roadmap"),
}


def check():
    rows = json.loads((HERE / "connections.json").read_text())
    endpoints = {r["target"] for r in rows if r["kind"] in {"HTTP", "Human"} and "." in r["target"]}
    assert endpoints <= ROUTES.keys(), endpoints - ROUTES.keys()
    with tempfile.TemporaryDirectory() as directory:
        client = make_client(Path(directory))
        import mcp_http
        for target, (method, path) in ROUTES.items():
            matches = [r.endpoint for r in client.app.routes
                       if r.path == path and method in getattr(r, "methods", ())]
            handler, = matches
            assert inspect.getmodule(handler).__name__.split(".")[-1]+"."+handler.__name__ == target, target
        targets = {r["target"] for r in rows if r["kind"] in {"MCP", "Tool"}}
        targets.add("work_queue.wait_for_producer_change")
        for target in targets:
            module, name = target.split(".")
            key = {"production.snapshot_for": "get_production_snapshot",
                   "department_exchange.read": "list_department_requests"}.get(target, name)
            assert sum(t["name"] == key for t in mcp_http.TOOLS) == 1, target
            wrapper = mcp_http._handlers[key]
            bound = inspect.getclosurevars(wrapper).nonlocals.get("fn", wrapper)
            if bound.__name__ == "<lambda>":
                assert name in bound.__code__.co_names, target
                bound = (getattr(bound.__globals__[module], name) if module in bound.__globals__
                         else bound.__globals__[name])
            assert (bound.__module__.split(".")[-1], bound.__name__) == (module, name), target
        client.close()
        print(f"PASS {len(ROUTES)} HTTP routes and {len(targets)} MCP tool bindings")


if __name__ == "__main__":
    check()
