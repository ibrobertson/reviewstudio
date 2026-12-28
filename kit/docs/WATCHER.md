# One watcher per computer

`tools/reviewstudio_watcher.py` watches every CLI paired on this computer, for every game. It replaces the separate notify-only listener, inbox and quota services. Pairing another CLI or game in Game Setup needs no new service. The watcher finds added, repaired and removed pairings within 15 seconds.

It never starts a model turn, claims work or sends a session heartbeat. To wake a CLI automatically, use a [dedicated supervisor](PRODUCER-WATCH.md) or [session recovery](SESSION-RECOVERY.md).

| Check | What it does | CLIs |
| --- | --- | --- |
| Deliveries | Shows review deliveries and connection tests | All |
| Inbox | Shows new answers, redlines, decisions, tickets, replies, questions, merges and orders to resume | All |
| Quota | Reports a confirmed usage limit and its reset. See [quota pauses](PRODUCER-QUOTA.md) | Agy and Codex |

Each pairing keeps its own key, inbox and assignments. Desktop notifications name the game and CLI with a count, never review content. Work an agent could pick up is only logged. An item is announced once, including across restarts.

Without `notify-send` or a desktop session, messages go to the log. ReviewStudio then shows that delivery as notified with a note that no desktop notification was shown. This note needs a server with the matching update. Older servers ignore it.

## Set up on Linux

Stop the separate services first. Otherwise both sets run and the log-only listener can take a delivery before the watcher shows it. List them, then disable each one:

```sh
systemctl --user list-units 'reviewstudio-*'
systemctl --user disable --now NAME.service
```

Leave any supervisor or listener that executes work running. The watcher skips the checks it handles. A listener from kit 1.52.0 or earlier doesn't announce itself this way, so update and restart it first.

```sh
install -Dm644 ~/reviewstudio/kit/tools/reviewstudio-watcher.service ~/.config/systemd/user/reviewstudio-watcher.service
systemctl --user daemon-reload
systemctl --user enable --now reviewstudio-watcher.service
```

The service runs the kit at `~/reviewstudio/kit`. Its path has no version, so later updates need no edits. After updating with `git pull`, run `systemctl --user restart reviewstudio-watcher`.

If you use Agy, name the model group to check in `~/.config/reviewstudio/watcher.env`:

```sh
REVIEW_STUDIO_AGY_GROUP=Gemini Models
```

If a game has its own listener that doesn't use `review_listener.py`, leave that game out before starting the watcher. Otherwise the watcher can take its deliveries. Separate several games with commas:

```sh
REVIEW_STUDIO_WATCHER_SKIP=my-game
```

Restart the watcher after changing this file.

## Check it

```sh
python3 ~/reviewstudio/kit/tools/reviewstudio_watcher.py --status
```

This lists each pairing, its last contact and any error. It exits with 1 if the watcher is stopped or a check is failing. Then use **Test** in the game's Agent setup to see a notification.

| State | Meaning |
| --- | --- |
| ok | The last check worked |
| retrying | The check failed. It waits longer after each failure, up to five minutes. Other pairings continue |
| skipped | A supervisor or another listener already handles this check, or the game is left out in `watcher.env` |
| unavailable | This CLI has no standalone quota check. Its usage is unknown |
| error | The pairing file can't be read. Repair it in Game Setup |

State is kept in `~/.local/state/reviewstudio/watcher`. It holds item IDs and check times, never keys or review content.
