"""Match repository — backend dispatcher (Phase 1 files / Phase 2 Postgres).

The rest of the app imports `store` and calls `store.load_arf(...)` etc. without
caring where the data lives. This module picks the concrete backend once, by env:

    WINCONDITION_STORAGE = file       -> store_file (out/*.arf.json)   [default]
                       = postgres   -> store_pg   (Postgres + Timescale)

Both backends expose the identical surface — valid_id, list_ids, load_arf,
load_prompt, save, summary, stats, MatchNotFound — and serve the same ARF
payload, so swapping is a single env var with no route/handler changes
(ARCHITECTURE.md: "only the repository layer behind it swaps").

Every function below now takes a `user_id` parameter (Phase A multi-tenancy,
remote_client_architecture.md §2): `store_pg` enforces it — every query is
scoped/ownership-checked, so one user can never read or mutate another's
match. `store_file` accepts and ignores it — dev/offline-only, never
multi-tenant, matching `store_file.py`'s own docstring. Hosted deployment
always runs `WINCONDITION_STORAGE=postgres`.
"""

from __future__ import annotations

import os

_BACKEND = os.environ.get("WINCONDITION_STORAGE", "file").strip().lower()

if _BACKEND in ("pg", "postgres", "postgresql"):
    from . import store_pg as _impl
elif _BACKEND in ("file", "", "files"):
    from . import store_file as _impl
else:
    raise RuntimeError(
        f"unknown WINCONDITION_STORAGE={_BACKEND!r} (use 'file' or 'postgres')"
    )

backend = _BACKEND

MatchNotFound = _impl.MatchNotFound
valid_id = _impl.valid_id
list_ids = _impl.list_ids
list_unenriched_ids = _impl.list_unenriched_ids
load_arf = _impl.load_arf
load_replay = _impl.load_replay
load_prompt = _impl.load_prompt
save = _impl.save
delete = _impl.delete
find_by_key = _impl.find_by_key
save_report = _impl.save_report
load_report = _impl.load_report
load_annotation = _impl.load_annotation
save_annotation = _impl.save_annotation
summary = _impl.summary
list_summaries = _impl.list_summaries
stats = _impl.stats
