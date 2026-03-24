from __future__ import annotations

import json
import logging
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)

_client = None


def _get_client():
    global _client
    if _client is None:
        from google.cloud import tasks_v2
        _client = tasks_v2.CloudTasksClient()
    return _client


def _worker_url() -> str:
    """Return the worker service URL (preferred) or fall back to the main service URL."""
    return settings.CLOUD_RUN_WORKER_URL or settings.CLOUD_RUN_SERVICE_URL


def is_cloud_tasks_enabled() -> bool:
    return bool(settings.CLOUD_TASKS_QUEUE and _worker_url())


def enqueue_task(
    url_path: str,
    payload: dict,
    *,
    delay_seconds: int = 0,
    task_id: Optional[str] = None,
) -> str | None:
    """Enqueue an HTTP POST task targeting the Cloud Run service.

    Returns the task name on success, or None if Cloud Tasks is not configured
    (local dev fallback).
    """
    if not is_cloud_tasks_enabled():
        logger.debug("Cloud Tasks not configured, skipping enqueue for %s", url_path)
        return None

    from google.cloud import tasks_v2
    from google.protobuf import timestamp_pb2
    import datetime

    client = _get_client()
    service_url = _worker_url().rstrip("/")

    task: dict = {
        "http_request": {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": f"{service_url}{url_path}",
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(payload).encode(),
            "oidc_token": {
                "service_account_email": f"flick-task-invoker@{settings.GCP_PROJECT_ID}.iam.gserviceaccount.com",
                "audience": service_url,
            },
        },
    }

    if task_id:
        task["name"] = f"{settings.CLOUD_TASKS_QUEUE}/tasks/{task_id}"

    if delay_seconds > 0:
        schedule_time = timestamp_pb2.Timestamp()
        schedule_time.FromDatetime(
            datetime.datetime.now(datetime.timezone.utc)
            + datetime.timedelta(seconds=delay_seconds)
        )
        task["schedule_time"] = schedule_time

    request = tasks_v2.CreateTaskRequest(
        parent=settings.CLOUD_TASKS_QUEUE,
        task=task,
    )

    try:
        result = client.create_task(request=request)
        logger.info("Enqueued task: %s -> %s", url_path, result.name)
        return result.name
    except Exception:
        logger.exception("Failed to enqueue task: %s", url_path)
        raise


def enqueue_process_session(
    project_id: str,
    run_id: str,
    session_id: str,
    custom_event: str | None = None,
    investigation_context: str | None = None,
    forced_rule_id: str | None = None,
) -> str | None:
    payload: dict = {
        "project_id": project_id,
        "run_id": run_id,
        "session_id": session_id,
    }
    if custom_event:
        payload["custom_event"] = custom_event
    if investigation_context:
        payload["investigation_context"] = investigation_context
    if forced_rule_id:
        payload["forced_rule_id"] = forced_rule_id
    return enqueue_task("/internal/process-session", payload)


def enqueue_discover_and_process(
    project_id: str,
    run_id: str,
    session_count: int,
    force_reprocess: bool = False,
    session_ids: list[str] | None = None,
    filters: dict | None = None,
    custom_event: str | None = None,
    investigation_context: str | None = None,
    forced_rule_id: str | None = None,
) -> str | None:
    payload: dict = {
        "project_id": project_id,
        "run_id": run_id,
        "session_count": session_count,
        "force_reprocess": force_reprocess,
        "session_ids": session_ids,
        "filters": filters,
    }
    if custom_event:
        payload["custom_event"] = custom_event
    if investigation_context:
        payload["investigation_context"] = investigation_context
    if forced_rule_id:
        payload["forced_rule_id"] = forced_rule_id
    return enqueue_task("/internal/discover-and-enqueue", payload)


def enqueue_archive_and_delete(
    project_id: str,
    deleted_by: str,
) -> str | None:
    return enqueue_task(
        "/internal/archive-and-delete-project",
        {
            "project_id": project_id,
            "deleted_by": deleted_by,
        },
    )


def enqueue_reconstruct_video(
    project_id: str,
    session_id: str,
    speed: int | None = None,
) -> str | None:
    payload: dict = {
        "project_id": project_id,
        "session_id": session_id,
    }
    if speed is not None:
        payload["speed"] = speed
    return enqueue_task("/internal/reconstruct-video", payload)


def enqueue_reconstruct_clips(
    project_id: str,
    session_id: str,
    timestamps_ms: list[int],
    speed: int | None = None,
    window_ms: int = 180_000,
) -> str | None:
    payload: dict = {
        "project_id": project_id,
        "session_id": session_id,
        "timestamps_ms": timestamps_ms,
        "window_ms": window_ms,
    }
    if speed is not None:
        payload["speed"] = speed
    return enqueue_task("/internal/reconstruct-clips", payload)
