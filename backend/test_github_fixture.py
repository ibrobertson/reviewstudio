"""Run GitHub verification against a disposable bare remote, with real Git over a local SSH stand-in."""
import os
from pathlib import Path
import shlex


def transport(folder, remote, env=None):
    env = os.environ if env is None else env
    bindir = Path(folder) / "test-github"
    bindir.mkdir(exist_ok=True)
    fake = bindir / "ssh"
    fake.write_text("""#!/bin/sh
case "$*" in
  *"git@github.com git-upload-pack 'example/game.git'") ;;
  *) exit 1 ;;
esac
exec git -c uploadpack.allowFilter=true upload-pack """ + shlex.quote(str(remote)) + "\n")
    fake.chmod(0o700)
    env["PATH"] = str(bindir) + os.pathsep + env["PATH"]


def connect(owner, project):
    url = f"/api/projects/{project}/game-setup"
    key = owner.post(url + "/key").raise_for_status().json()
    assert key["public_key"].startswith("ssh-ed25519 ") and "key_id" not in key
    assert owner.post(url + "/key").json() == key
    data = owner.put(url, json={"repository": "example/game"}).raise_for_status().json()
    assert len(data["main_head"]) == 40 and owner.get(url).json() == data
    return data
