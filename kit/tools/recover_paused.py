"""Return one confirmed stopped checkout using its paired local producer and Git remote."""
import argparse
from pathlib import Path

import producer_connection
import producer_watch
import team_git


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--harness", required=True, choices=["Agy", "Claude", "Codex"])
    parser.add_argument("--worktree", required=True, type=Path)
    parser.add_argument("--remote", required=True)
    parser.add_argument("--claim", required=True, type=int)
    parser.add_argument("--run", required=True, type=int)
    parser.add_argument("--version", required=True, type=int)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--stopped", action="store_true",
                        help="Confirm all writers have stopped. Without this flag only inspect.")
    opts = parser.parse_args()
    profile = producer_connection.profile(opts.project, opts.harness)
    if not profile:
        parser.error("No matching local pairing")
    call = producer_watch.bind(profile)
    setup = call("get_game_setup", expected_key_id=profile["key_id"])
    brief = call("get_producer_brief")
    if (setup["agent"]["key_id"] != profile["key_id"] or brief["agent"]["key_id"] != profile["key_id"]
            or not brief.get("compute_paused")):
        parser.error("Check the original producer's quota and pairing")
    row = team_git.my_claim(call, opts.project, opts.claim)
    root = opts.worktree.resolve(strict=True)
    branch = row["branch"]
    team_git.validate_branch(root, branch, "main")
    remote = team_git.validate_remote(root, opts.remote)
    if (not remote or row["state"] != "active" or row["target_type"] != "wo"
            or Path(team_git.git(root,"rev-parse","--show-toplevel")).resolve() != root
            or team_git.git(root,"branch","--show-current") != branch
            or team_git.git(root,"rev-parse","HEAD") != opts.revision):
        parser.error("Checkout, branch or commit changed")
    team_git.clean(root)
    if team_git.git(root, "ls-remote", "--heads", "--", remote, "refs/heads/"+branch) != (
            opts.revision+"\trefs/heads/"+branch):
        parser.error("Remote checkpoint does not match")
    snap = call("get_production_snapshot", include_done=True)
    order = next(r for r in snap["orders"] if r["wo"] == row["work_order"])
    run = order["handoff"]["worker_run"] or {}
    if ((run.get("id"),run.get("version"),run.get("claim_id")) != (opts.run,opts.version,opts.claim)
            or run.get("state") not in ("running","checkpointed") or not snap["idle_pool"]["enabled"]):
        parser.error("Refresh the worker record or pool policy")
    print(row["work_order"], branch, opts.revision, "verified", root, flush=True)
    if opts.stopped:
        result = team_git.report_location(call, opts.project, row, root, branch, remote, stopped=True,
                                          recovery=(opts.run,opts.version))
        if not result.get("returned"):
            raise RuntimeError("Checkout retained for inspection")
        print("Returned",row["work_order"],result["revision"])


if __name__ == "__main__":
    main()
