---
name: httpbin-original-cwd-pitfall
description: "Start `httpbin-original` (the reference gunicorn server on :8899) from /tmp, never from /workspace/repo, or it imports the migrated repo instead of the original"
metadata:
  node_type: memory
  type: reference
  originSessionId: e5a526b3-e0a2-42f3-b48f-3238b1e23f33
  modified: 2026-11-23T10:36:43.846Z
---

`httpbin-original` runs gunicorn with `--chdir /tmp`, but gunicorn still puts the
launch cwd on `sys.path` first. Started from `/workspace/repo` it imports the repo's
own `httpbin` package, so it serves whatever code is in the working tree (or crashes
with a missing import once the tree is migrated).

**Why:** hit this while diffing the Starlette port against the original; the first
original server I started from the repo was running the repo's old Flask code only
because that was still the tree's content at the time.

**How to apply:** `cd /tmp && (setsid nohup httpbin-original &)`. Also avoid
`pkill -f httpbin`-style patterns in Bash calls: the command line itself matches
and the shell kills itself (exit 144).
