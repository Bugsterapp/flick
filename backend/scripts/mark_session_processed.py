"""Write a bugster_processed event back to PostHog for a given session.

Usage:
    python scripts/mark_session_processed.py <session_id> \
        --api-key <bearer_token> \
        --project-api-key <phc_...> \
        --host https://us.posthog.com \
        --project-id <project_id>

Requires environment variables (or CLI args):
    POSTHOG_API_KEY          Bearer token for reading session data
    POSTHOG_PROJECT_API_KEY  Project API key (phc_...) for the capture endpoint
    POSTHOG_HOST
    POSTHOG_PROJECT_ID
"""
import argparse
import asyncio
import json
import logging
import os
import sys

script_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.dirname(script_dir)
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s [%(name)s] %(message)s",
)

import httpx

from src.posthog_pipeline.client.posthog_client import PipelinePostHogClient


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Write a bugster_processed event to PostHog for a session."
    )
    parser.add_argument("session_id", help="The PostHog session ID to mark as processed")
    parser.add_argument("--api-key", help="PostHog bearer token (defaults to POSTHOG_API_KEY env var)")
    parser.add_argument("--project-api-key", help="PostHog project API key phc_... (defaults to POSTHOG_PROJECT_API_KEY env var)")
    parser.add_argument("--host", help="PostHog host (defaults to POSTHOG_HOST env var)")
    parser.add_argument("--project-id", help="PostHog project ID (defaults to POSTHOG_PROJECT_ID env var)")

    args = parser.parse_args()

    api_key = args.api_key or os.environ.get("POSTHOG_API_KEY")
    project_api_key = args.project_api_key or os.environ.get("POSTHOG_PROJECT_API_KEY")
    host = args.host or os.environ.get("POSTHOG_HOST")
    project_id = args.project_id or os.environ.get("POSTHOG_PROJECT_ID")

    if not api_key or not project_api_key or not host or not project_id:
        print("Error: Missing required credentials.", file=sys.stderr)
        print("Provide via CLI args or set env vars:", file=sys.stderr)
        print("  POSTHOG_API_KEY, POSTHOG_PROJECT_API_KEY, POSTHOG_HOST, POSTHOG_PROJECT_ID", file=sys.stderr)
        sys.exit(1)

    session_id = args.session_id

    # Step 1: Fetch session metadata
    print(f"Fetching session metadata for: {session_id}")
    client = PipelinePostHogClient(api_key=api_key, host=host, project_id=project_id)
    recording = await client.get_recording(session_id)

    print(f"  distinct_id: {recording.distinct_id}")
    print(f"  start_time:  {recording.start_time}")
    print(f"  end_time:    {recording.end_time}")
    print(f"  duration:    {recording.recording_duration}s")
    print(f"  ongoing:     {recording.ongoing}")

    if not recording.distinct_id:
        print("Error: Session has no distinct_id. Cannot send event.", file=sys.stderr)
        sys.exit(1)

    if not recording.end_time:
        print("Error: Session has no end_time. Cannot backdate event.", file=sys.stderr)
        sys.exit(1)

    if recording.ongoing:
        print("Warning: Session is still ongoing. end_time may not be final.")

    # Step 2: Send bugster_processed event via capture API
    capture_url = f"{host.rstrip('/')}/capture/"
    payload = {
        "api_key": project_api_key,
        "event": "bugster_processed",
        "distinct_id": recording.distinct_id,
        "timestamp": recording.end_time,
        "properties": {
            "$session_id": session_id,
            "$insert_id": f"bugster_processed_{session_id}",
        },
    }

    print(f"\nSending event to {capture_url}")
    print(f"Payload: {json.dumps(payload, indent=2)}")

    async with httpx.AsyncClient(timeout=15.0) as http:
        resp = await http.post(
            capture_url,
            json=payload,
            headers={"Content-Type": "application/json"},
        )

    print(f"\nResponse: {resp.status_code}")
    print(f"Body: {resp.text}")

    if resp.status_code == 200:
        print("\nEvent sent successfully.")
    else:
        print("\nFailed to send event.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
