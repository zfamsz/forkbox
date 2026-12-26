#!/usr/bin/env python3
"""Forkbox — disposable dev sandboxes on Virtax.

Keep one clean template machine, fork it per task in seconds, hibernate
it when idle, wake it when you come back, roll back to the template
state when an experiment breaks the box, and discard the fork when done.

Forkbox is a thin, honest wrapper around the official Virtax CLI (`vx`):
every operation below is a real `vx` call against your own Virtax
cluster, timed and printed. No state is faked; the only local state is
a small JSON file mapping names to the IDs Virtax returned.

Requires: Python 3.9+ (standard library only) and `vx` on PATH,
signed in to your cluster (VIRTAX_API / VIRTAX_API_KEY, or `vx login`).
"""
import argparse
import json
import os
import subprocess
import sys
import time

STATE_PATH = os.environ.get(
    "FORKBOX_STATE", os.path.expanduser("~/.forkbox/state.json"))
DEFAULT_IMAGE = "docker.io/library/busybox:latest"
MARKER = "/forkbox-marker.txt"


def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"forks": {}}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, indent=2)


def vx(args, json_out=True, check=True):
    """Run one vx command; return parsed JSON (or raw text)."""
    cmd = ["vx"] + (["--json"] if json_out else []) + args
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        sys.exit(f"error: {' '.join(cmd)}\n{proc.stderr.strip() or proc.stdout.strip()}")
    if json_out and proc.stdout.strip():
        try:
            return json.loads(proc.stdout)
        except ValueError:
            return proc.stdout.strip()
    return proc.stdout.strip()


def timed(label, fn):
    start = time.time()
    result = fn()
    print(f"  {label}: {time.time() - start:.2f}s")
    return result


def wait_phase(machine_id, phases, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        info = vx(["machine", "get", machine_id])
        if info.get("phase") in phases:
            return info
        if info.get("phase") == "stopped" and info.get("ended"):
            sys.exit(f"error: machine {machine_id} stopped unexpectedly "
                     f"(ended={info.get('ended')})")
        time.sleep(0.5)
    sys.exit(f"error: machine {machine_id} did not reach {phases}")


def wait_point(point_id, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        info = vx(["point", "get", point_id])
        if info.get("ready"):
            return info
        time.sleep(0.5)
    sys.exit(f"error: point {point_id} not ready")


def cmd_template(args):
    state = load_state()
    print(f"Building template from {args.image} ...")
    if not state.get("network"):
        net = timed("network create",
                    lambda: vx(["network", "create", "--name", "forkbox-net"]))
        state["network"] = net["id"]
    disk = timed("disk from-image", lambda: vx(
        ["disk", "from-image", args.image, "--name", "forkbox-template-disk"]))
    timed("disk wait", lambda: vx(["disk", "wait", disk["id"]]))
    machine = timed("machine create", lambda: vx([
        "machine", "create", disk["id"], "--name", "forkbox-template",
        "--net", f"eth0={state['network']}", "--memory", args.memory,
        "--command", "sleep", "--", "3600"]))
    wait_phase(machine["id"], {"running"})
    vx(["machine", "exec", machine["id"], "--", "sh", "-c",
        f"echo clean-template > {MARKER}"], json_out=False)
    point = timed("capture point", lambda: vx(
        ["machine", "capture", machine["id"],
         "--name", "forkbox-template-point"]))
    point = wait_point(point["id"])
    state.update(template_machine=machine["id"], template_disk=disk["id"],
                 template_point=point["id"],
                 template_point_disk=point["disks"][0]["disk"],
                 image=args.image)
    save_state(state)
    print(f"Template ready: machine={machine['id']} point={point['id']}")


def fork_machine(state, name):
    # A point's disk is frozen: copy it first, then carry on from the
    # point with the copy as boot disk (memory + disk state restored).
    disk = vx(["disk", "copy", state["template_point_disk"],
               "--name", f"forkbox-{name}-boot"])
    vx(["disk", "wait", disk["id"]])
    return vx(["machine", "create", "--point", state["template_point"],
               disk["id"], "--name", f"forkbox-{name}",
               "--net", f"eth0={state['network']}"])


def cmd_fork(args):
    state = load_state()
    if not state.get("template_point"):
        sys.exit("error: no template yet — run `forkbox template` first")
    def do_fork():
        m = fork_machine(state, args.name)
        wait_phase(m["id"], {"running"})
        return m
    machine = timed(f"fork {args.name}", do_fork)
    state["forks"][args.name] = machine["id"]
    save_state(state)
    print(f"Fork '{args.name}' running: {machine['id']}")


def fork_id(state, name):
    if name not in state.get("forks", {}):
        sys.exit(f"error: no fork named '{name}'")
    return state["forks"][name]


def cmd_exec(args):
    state = load_state()
    out = vx(["machine", "exec", fork_id(state, args.name), "--"] + args.command,
             json_out=False)
    if out:
        print(out)


def cmd_hibernate(args):
    state = load_state()
    timed("hibernate", lambda: vx(
        ["machine", "hibernate", "--wait", fork_id(state, args.name)]))
    print(f"Fork '{args.name}' hibernated — state kept, worker freed.")


def cmd_wake(args):
    state = load_state()
    def do_wake():
        vx(["machine", "wake", "--wait", fork_id(state, args.name)])
        wait_phase(fork_id(state, args.name), {"running"})
    timed("wake", do_wake)
    print(f"Fork '{args.name}' awake, exactly where it left off.")


def cmd_rollback(args):
    state = load_state()
    old = fork_id(state, args.name)
    info = vx(["machine", "get", old])
    if info.get("phase") == "running":
        vx(["machine", "stop", "--wait", old])
    vx(["machine", "remove", "--disks", "all", old])
    def do_rollback():
        m = fork_machine(state, args.name)
        wait_phase(m["id"], {"running"})
        return m
    machine = timed("rollback (recreate from template point)", do_rollback)
    state["forks"][args.name] = machine["id"]
    save_state(state)
    print(f"Fork '{args.name}' rolled back to template state: {machine['id']}")


def cmd_discard(args):
    state = load_state()
    machine_id = fork_id(state, args.name)
    info = vx(["machine", "get", machine_id])
    if info.get("phase") == "running":
        vx(["machine", "stop", "--wait", machine_id])
    timed("discard", lambda: vx(
        ["machine", "remove", "--disks", "all", machine_id]))
    del state["forks"][args.name]
    save_state(state)
    print(f"Fork '{args.name}' discarded.")


def cmd_list(args):
    state = load_state()
    if state.get("template_point"):
        print(f"template  point={state['template_point']} image={state.get('image')}")
    for name, machine_id in sorted(state.get("forks", {}).items()):
        info = vx(["machine", "get", machine_id])
        print(f"fork {name:<16} {machine_id}  phase={info.get('phase')}")


def main():
    parser = argparse.ArgumentParser(prog="forkbox", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("template", help="build/refresh the clean template")
    p.add_argument("--image", default=DEFAULT_IMAGE)
    p.add_argument("--memory", default="512M")
    p.set_defaults(fn=cmd_template)

    p = sub.add_parser("fork", help="fork the template into a task sandbox")
    p.add_argument("name")
    p.set_defaults(fn=cmd_fork)

    p = sub.add_parser("exec", help="run a command inside a fork")
    p.add_argument("name")
    p.add_argument("command", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_exec)

    for name, fn, help_text in [
            ("hibernate", cmd_hibernate, "hibernate a fork (state kept)"),
            ("wake", cmd_wake, "wake a hibernated fork"),
            ("rollback", cmd_rollback, "reset a fork to template state"),
            ("discard", cmd_discard, "delete a fork for good")]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("name")
        p.set_defaults(fn=fn)

    p = sub.add_parser("list", help="show template and forks")
    p.set_defaults(fn=cmd_list)

    args = parser.parse_args()
    if getattr(args, "command", None) and args.command[:1] == ["--"]:
        args.command = args.command[1:]
    args.fn(args)


if __name__ == "__main__":
    main()
