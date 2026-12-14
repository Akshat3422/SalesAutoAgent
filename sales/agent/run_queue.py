"""
Pipeline run queue.

One run at a time, for every user together: each run opens a Chromium browser and
calls paid APIs, and the hosting plan has little memory. Further requests wait in
line and start automatically, oldest first.

The queue lives in this process's memory (gunicorn runs a single worker). A restart
or deploy clears it, and stops the run in progress. Run durations are stored on the
Campaign table, so time estimates survive restarts.
"""
import asyncio
import logging
import threading
import uuid
from collections import deque
from typing import Any, Dict, Optional

from django.db import connections
from django.utils import timezone

logger = logging.getLogger(__name__)

# Used until runs have finished: one local run took about 18 minutes for 10 companies
DEFAULT_RUN_SECONDS = 20 * 60
# Estimates average the latest finished runs, ignoring ones that ended almost at once
RUNS_TO_AVERAGE = 5
MIN_COUNTED_RUN_SECONDS = 60
# A run past its estimate is shown as "about a minute left", not zero or negative
MIN_REMAINING_SECONDS = 60

_lock = threading.Lock()
_queue: deque = deque()  # waiting runs, oldest first
_current: Optional[Dict[str, Any]] = None  # the run in progress
_last_result: Dict[int, Dict[str, Any]] = {}  # user id -> their latest finished run
_worker: Optional[threading.Thread] = None


class AlreadyQueued(Exception):
    """The user already has a run in progress or waiting."""


def submit(user_id: int, keyword: str, campaign_id: int, campaign_name: str) -> Dict[str, Any]:
    """Add a run to the queue, starting the worker if it is idle. One active run per user."""
    global _worker
    with _lock:
        if (_current and _current["user_id"] == user_id) or any(
            run["user_id"] == user_id for run in _queue
        ):
            raise AlreadyQueued()
        run = {
            "id": uuid.uuid4().hex,
            "user_id": user_id,
            "keyword": keyword,
            "campaign_id": campaign_id,
            "campaign_name": campaign_name,
            "queued_at": timezone.now(),
            "started_at": None,
        }
        _queue.append(run)
        _last_result.pop(user_id, None)
        if _worker is None:
            _worker = threading.Thread(target=_work, name="pipeline-queue", daemon=True)
            _worker.start()
    return run


def cancel(user_id: int) -> bool:
    """Remove the user's waiting run. A run that has already started can't be cancelled."""
    with _lock:
        for run in list(_queue):
            if run["user_id"] == user_id:
                _queue.remove(run)
                return True
    return False


def average_run_seconds() -> float:
    """Average length of the latest finished runs, or the default before any have finished."""
    from sales.campaigns.models import Campaign

    rows = (
        Campaign.objects.filter(
            last_run_started_at__isnull=False, last_run_finished_at__isnull=False
        )
        .order_by("-last_run_finished_at")
        .values_list("last_run_started_at", "last_run_finished_at")[: RUNS_TO_AVERAGE * 2]
    )
    durations = [
        (finished - started).total_seconds()
        for started, finished in rows
        if (finished - started).total_seconds() >= MIN_COUNTED_RUN_SECONDS
    ][:RUNS_TO_AVERAGE]
    return sum(durations) / len(durations) if durations else DEFAULT_RUN_SECONDS


def status_for(user_id: int) -> Dict[str, Any]:
    """What this user should see. Other users' keywords and campaigns are never included."""
    with _lock:
        current = dict(_current) if _current else None
        waiting = [dict(run) for run in _queue]
        last = dict(_last_result.get(user_id) or {})

    average = average_run_seconds()
    now = timezone.now()

    current_left = 0.0
    if current:
        elapsed = (now - current["started_at"]).total_seconds()
        current_left = max(average - elapsed, MIN_REMAINING_SECONDS)

    mine_running = bool(current and current["user_id"] == user_id)
    my_index = next((i for i, run in enumerate(waiting) if run["user_id"] == user_id), None)
    mine = current if mine_running else (waiting[my_index] if my_index is not None else None)

    status: Dict[str, Any] = {
        # True only for this user's own run, so their dashboard tracks their progress
        "is_running": mine_running,
        "is_mine": mine_running,
        "pipeline_busy": current is not None,
        "queued": my_index is not None,
        "queue_position": my_index + 1 if my_index is not None else None,
        "queue_length": len(waiting),
        "estimated_run_seconds": round(average),
        "estimated_start_seconds": (
            round(current_left + my_index * average) if my_index is not None else None
        ),
        "estimated_remaining_seconds": round(current_left) if mine_running else None,
        "current_keyword": mine["keyword"] if mine else None,
        "campaign_id": mine["campaign_id"] if mine else last.get("campaign_id"),
        "campaign_name": mine["campaign_name"] if mine else last.get("campaign_name"),
        "started_at": (
            mine["started_at"].isoformat() if mine and mine["started_at"] else None
        ),
        "finished_at": None if mine else last.get("finished_at"),
        "last_error": None if mine else last.get("error"),
    }
    return status


def _work() -> None:
    """Run queued requests one after another, then stop until the next request arrives."""
    global _current, _worker
    while True:
        with _lock:
            if not _queue:
                _worker = None
                return
            run = _queue.popleft()
            run["started_at"] = timezone.now()
            _current = run

        error = None
        try:
            _execute(run)
        except Exception as exc:  # keep the queue moving whatever happens
            logger.exception("Pipeline run failed")
            error = str(exc)
        finally:
            with _lock:
                _current = None
                _last_result[run["user_id"]] = {
                    "campaign_id": run["campaign_id"],
                    "campaign_name": run["campaign_name"],
                    "finished_at": timezone.now().isoformat(),
                    "error": error,
                }


def _execute(run: Dict[str, Any]) -> None:
    from sales.agent.graph import execute_pipeline
    from sales.campaigns.models import Campaign

    connections.close_all()
    Campaign.objects.filter(id=run["campaign_id"]).update(
        is_active=True, last_run_started_at=run["started_at"], last_run_finished_at=None
    )

    loop = asyncio.new_event_loop()
    try:
        asyncio.set_event_loop(loop)
        loop.run_until_complete(execute_pipeline(run["keyword"], campaign_id=run["campaign_id"]))
    finally:
        _record_finish(run["campaign_id"])
        loop.close()
        connections.close_all()


def _record_finish(campaign_id: int) -> None:
    """Save the campaign's totals and run time once the pipeline ends."""
    from sales.campaigns.models import Campaign
    from sales.companies.models import Company
    from sales.contacts.models import Contact
    from sales.outreach.models import Outreach

    try:
        campaign = Campaign.objects.get(id=campaign_id)
        company_ids = list(
            Company.objects.filter(campaign_id=campaign_id).values_list("id", flat=True)
        )
        campaign.total_companies_found = len(company_ids)
        campaign.total_companies = len(company_ids)
        campaign.email_extracted = Contact.objects.filter(company_id__in=company_ids).count()
        campaign.total_email_send = Outreach.objects.filter(
            company_id__in=company_ids, status="sent"
        ).count()
        campaign.is_active = False
        campaign.last_run_finished_at = timezone.now()
        campaign.save(
            update_fields=[
                "total_companies_found",
                "total_companies",
                "email_extracted",
                "total_email_send",
                "is_active",
                "last_run_finished_at",
                "updated_at",
            ]
        )
    except Exception:
        logger.exception("Could not update campaign %s after its run", campaign_id)
