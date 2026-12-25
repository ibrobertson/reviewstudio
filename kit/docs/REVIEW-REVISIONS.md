# Automatic revision of Git work orders

Use this optional mode for a small set of Git-managed work orders with existing reviews. A director selects **Request changes** and writes a comment or answers a question. Studio routes it to the paired key. The listener checks out the review if necessary, starts one worker in an isolated Git worktree, runs the configured check and submits the next round on the same thread. Approval with notes remains approved. The listener leaves approvals for the integration owner and never merges.

## Setup

Use a dedicated producer key and a trusted clone with a working Git remote. Pair the client through Game Setup. Set the key as the game's default agent for unclaimed reviews. Use a single supervisor per key. Use [Producer watch](PRODUCER-WATCH.md) for a managed production session, native work orders and department or editorial clearance.

Keep the configuration and check programs outside all game worktrees. The following example uses placeholder order IDs, files and local executables. Each entry permits only those reserved files or directories. The order needs a Git brief and a resolved department role.

```json
{
  "project": "river",
  "orders": {
    "WO-101": {"kind": "code", "paths": ["player.gd"], "check": ["/opt/river/check-movement"]},
    "WO-102": {"kind": "image", "paths": ["art/tree.svg"], "check": ["/opt/river/render-tree"]},
    "WO-103": {"kind": "video", "paths": ["camera.gd"], "check": ["/opt/river/capture-camera"]}
  }
}
```

Start in Manual. Confirm the key and clone, then select Automatic in Review delivery when ready. Enabling Automatic includes outstanding eligible requests. Each worker launch can consume compute.

```sh
python3 kit/tools/review_listener.py --project river --key-id 2 --client codex \
  --repo "$REVIEW_STUDIO_REPO" --remote origin --recipe "$HOME/.config/river-revisions.json"
```

Changing the file requires a listener restart. Use `--once` for one poll and up to one delivery. It can execute work in Automatic. Notify only can mark an existing delivery as notified. Use Retry to run a notified delivery later.

## Check contract

The check runs in the staged game worktree. It gets a new private output directory as the final argument and a JSON object containing `wo` and `kind` on standard input. Commands come from the local configuration. Feedback goes only to the worker as input data. Use trusted check programs and isolated credentials. The listener strips the Studio key environment variables from children. Local programs still have their normal operating system permissions.

Run game tests, validate the rendering and apply any project-specific review requirements before exiting successfully. Write a short, specific UTF-8 review note in `note.md` (up to 8192 bytes). All rounds include the tested commit and diff. Image checks also write `preview.png` and video checks write `preview.webm` (up to 64 MiB, subject to server limits). The listener checks filenames, signatures and sizes. The check program is responsible for decoding and inspecting the result. Leave the staged tree unchanged. Exit nonzero to stop delivery.

## Operation and recovery

The authenticated Studio event stream wakes the listener on feedback. A 15-second poll reconciles missed events. The listener rereads the personal MCP inbox and assignment and requires an executable dispatch grant. It processes consecutive deliveries without an extra sleep. An authorization denial stops the listener. Repair a retired pairing in Game Setup.

Only current, official owner requests with matching scope qualify. Redlines, discussions, advisory comments, required dispositions and orders with holds need producer attention. A competing worker or a managed session prevents automatic checkout. A failed check leaves the worktree for inspection. Find it beside the game clone as `<clone>-claim-<id>`. Check the branch, worktree and latest Studio round before retrying. A push can succeed even if publication is refused. Completed revisions acknowledge only their original feedback after Studio confirms submission.

Use matching kit and server versions for the final transactional delivery check. Earlier servers can ignore the delivery header. They lack the last check for a changed answer during upload.

## Repeat the rehearsal

Run `python3 -B backend/test_general_listener.py` from the repository root with the backend test dependencies, Git and GStreamer with PNG, VP8 and WebM support. The script pairs a temporary profile, uses a scripted worker with a loopback server and bare Git remote, and decodes the downloaded previews. It requires no model account or game credentials.
