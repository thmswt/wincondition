"""In-process ingestion job tracking (Phase 1).

Parsing is slow, so uploads return immediately with a job id and the work runs in
a FastAPI BackgroundTask. An uploaded log may contain **multiple** arena matches,
so a job ingests all of them (via the shared segmenter) and reports the resulting
match ids. State lives in a process-local dict — fine for a single-worker
dev/demo deployment; Phase 2 swaps this for a real task queue, same route
contract (`202` + job id, poll for status).
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from enum import Enum

from . import ingest, segmenter


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass
class Job:
    id: str
    user_id: str | None = None
    status: JobStatus = JobStatus.PENDING
    error: str | None = None
    match_ids: list[str] = field(default_factory=list)
    skipped_ids: list[str] = field(default_factory=list)  # already-imported dupes
    enriched_ids: list[str] = field(default_factory=list)  # got ArenaAnalytics data
    created_at: float = field(default_factory=time.time)

    def as_dict(self) -> dict:
        return {
            "jobId": self.id,
            "status": self.status.value,
            "error": self.error,
            "matchIds": self.match_ids,
            "matchCount": len(self.match_ids),
            "skippedIds": self.skipped_ids,
            "skippedCount": len(self.skipped_ids),
            "enrichedCount": len(self.enriched_ids),
        }


_JOBS: dict[str, Job] = {}
_LOCK = threading.Lock()


def create(job_id: str, user_id: str | None = None) -> Job:
    job = Job(id=job_id, user_id=user_id)
    with _LOCK:
        _JOBS[job_id] = job
    return job


def get(job_id: str) -> Job | None:
    with _LOCK:
        return _JOBS.get(job_id)


def run(job_id: str, log_path: str) -> None:
    """Background entrypoint: split the log into matches and ingest each.

    Reads ``user_id`` off the already-created ``Job`` (recorded at upload
    time by ``create()``) rather than taking it as a parameter here, so a
    background task's user attribution can never drift from what was
    recorded when the upload was accepted.
    """
    job = get(job_id)
    if job is None:
        return
    with _LOCK:
        job.status = JobStatus.RUNNING
    try:
        ids: list[str] = []
        skipped: list[str] = []
        enriched: list[str] = []
        for seg in segmenter.segment_file(log_path):
            if not segmenter.plausible(seg):
                continue
            match_id, _, is_duplicate, was_enriched = ingest.ingest_segment(
                seg["lines"], seg["start_dt"], job.user_id)
            (skipped if is_duplicate else ids).append(match_id)
            if was_enriched:
                enriched.append(match_id)
        with _LOCK:
            job.match_ids = ids
            job.skipped_ids = skipped
            job.enriched_ids = enriched
            job.status = JobStatus.DONE
    except Exception as exc:  # surfaced to the client via the status endpoint
        with _LOCK:
            job.status = JobStatus.FAILED
            job.error = f"{type(exc).__name__}: {exc}"
