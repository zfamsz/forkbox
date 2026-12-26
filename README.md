# Forkbox — disposable dev sandboxes on Virtax

Forkbox gives every task its own throwaway machine. You keep one clean
**template** machine, **fork** it per task in seconds, **hibernate** it
when idle so it stops using a worker, **wake** it when you come back,
**roll back** to the template state when an experiment breaks the box,
and **discard** the fork when you are done — instead of rebuilding an
environment from scratch.

Built on [Virtax](https://docs.virtax.dev) running on a single
self-hosted server. Forkbox is a thin, honest wrapper around the
official Virtax CLI (`vx`): every operation is a real `vx` call against
your own cluster, timed and printed. The only local state is a small
JSON file mapping names to the IDs Virtax returned.

```
template (clean base machine, captured as a Virtax point)
   │  fork  (copy the point's frozen disk, carry on from the point)
   ▼
task sandbox ──► work ──► hibernate (idle) ──► wake (resume in place)
   │
   ├──► broken? ──► rollback to the template point ──► work again
   └──► done?   ──► discard the fork and its disks
```

## Measured on our server

Single-node Virtax 0.1.21 on one small server (2 vCPU / 8 GiB host,
busybox template, 512 MiB machines). Full demo below: **~35 seconds**
end to end, most of it waiting for machines to settle.

| Operation  | Measured |
|------------|----------|
| template (network + disk from image + machine + capture point) | ~0.6 s of API calls |
| fork (disk copy + create from point, until running) | 0.54 s |
| hibernate | 0.3–2.0 s |
| wake (until running again) | 0.13 s |
| rollback (recreate from template point, until running) | 0.55 s |
| discard | 0.02 s |

State really survives: a file written before hibernate is still there
after wake, and after deliberately breaking the fork, rollback brings
back the exact template marker. See `demo.sh` — it asserts this flow
by printing the marker at each step.

## Requirements

- A Virtax cluster you control, installed from the official docs:
  https://docs.virtax.dev/setup/install/one-server
  (single-server install; we tested with `virtax-install` 0.1.21).
- The `vx` CLI on your PATH, signed in to that cluster:
  `vx login --api <your-api>` or `VIRTAX_API` / `VIRTAX_API_KEY` set.
  Check with `vx whoami` and `vx machine list`.
- Python 3.9+ — standard library only, nothing to pip install.
- A Linux host with KVM (`/dev/kvm`) for Virtax itself. Honest note
  from our setup: our cloud host's custom kernel could not build
  Virtax's DKMS module natively, so Virtax runs inside a nested
  Ubuntu VM (QEMU/KVM) on that host. On a normal Ubuntu server with
  distribution kernel headers, install natively per the docs.

## Quickstart

```bash
git clone https://github.com/zfamsz/forkbox.git && cd forkbox

# 1. Build the clean template (any OCI image works)
python3 forkbox.py template --image docker.io/library/busybox:latest

# 2. Fork it for a task — running in about half a second
python3 forkbox.py fork task-1

# 3. Work inside the fork
python3 forkbox.py exec task-1 cat /forkbox-marker.txt
python3 forkbox.py exec task-1 sh -c 'echo work-in-progress > /work.txt'

# 4. Hibernate when idle, wake when you return (state intact)
python3 forkbox.py hibernate task-1
python3 forkbox.py wake task-1
python3 forkbox.py exec task-1 cat /work.txt

# 5. Broke it? Roll back to the exact template state
python3 forkbox.py rollback task-1

# 6. Done? Discard the fork and its disks
python3 forkbox.py list
python3 forkbox.py discard task-1
```

Or run the whole story at once:

```bash
bash demo.sh
```

## How it maps to Virtax

| Forkbox    | Virtax calls underneath |
|------------|-------------------------|
| `template` | `vx network create`, `vx disk from-image`, `vx machine create`, `vx machine capture` (a point: memory + disks at one instant) |
| `fork`     | `vx disk copy` of the point's frozen boot disk, then `vx machine create --point <point> <copy>` |
| `exec`     | `vx machine exec` |
| `hibernate`| `vx machine hibernate --wait` |
| `wake`     | `vx machine wake --wait` |
| `rollback` | stop + `vx machine remove --disks all`, then fork again from the same template point |
| `discard`  | stop + `vx machine remove --disks all` |
| `list`     | local state + `vx machine get` per fork |

Two details worth knowing, learned the hard way:

- A point's boot disk is **frozen** — no machine can take it as a
  block device. Forking means copying that disk first, then creating
  the machine `--point` with the copy.
- The fork's devices must line up with the point's: if the template
  machine had `eth0` on a network, the fork must be created with the
  same `--net eth0=<network>`.

## Limitations (honest list)

- Single-server Virtax only; no clustering, no multi-worker moves.
- Template machines run `sleep 3600` as their init command — after an
  hour the template machine stops (its captured point, which is what
  forks are made from, is unaffected). Forks inherit that command.
- Rollback recreates the fork from the template point; the fork's
  machine ID changes. Anything only in the old fork is gone — that is
  the point of rollback, but it is not an in-place restore.
- Forkbox keeps name→ID mapping in `~/.forkbox/state.json`
  (`FORKBOX_STATE` overrides). It does not discover forks made by
  other tools.

## License

MIT — see [LICENSE](LICENSE).
