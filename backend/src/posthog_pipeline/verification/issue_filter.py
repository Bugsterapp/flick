import asyncio
import json
import logging
from typing import Any

import sentry_sdk

from app.config import settings
from app.services.llm_client import traced, current_span

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are an expert QA Engineer analyzing bugs found in a single user session replay.
You will be provided with a list of potential issues detected during the session.

Your task is to review all the issues and select MAXIMUM ONE (1) issue that is the most impactful and has the highest confidence of being a real, actionable bug.
EXCEPTION: In extremely rare cases where there are TWO distinctly different, hyper-critical issues that absolutely must both be reported, you may select TWO (2). 
Never select more than 2 issues under any circumstances. If no issues are truly worth reporting or have high confidence, you may select zero (0) issues.

Prioritization rules (by category priority):
1. BROKEN_FLOW issues (user blocked by a technical failure) are top priority, especially with severity=critical.
2. SILENT_FAILURE issues (action appeared to succeed but outcome is wrong) are high priority due to their hidden nature.
3. PERFORMANCE_BLOCK issues (user materially blocked by slowness) are high priority when severity=critical.
4. ABANDONED_JOURNEY issues in key flows (onboarding, checkout, activation) are important if the user clearly gave up.
5. UX_CONFUSION and REPEATED_FRICTION are lower priority unless severity=critical.
6. Ignore info-severity issues if a more impactful issue is available.
7. If multiple issues represent the same root cause (e.g., a failing network request causing a UI error), pick the one that best describes the user impact.

Return your response strictly as a JSON object with a single key "selected_indices" containing an array of integers representing the zero-based indices of the issues you have selected from the input list.

Example Output:
```json
{
  "selected_indices": [2]
}
```
"""

@traced
async def filter_top_session_issues(issues: list[dict], llm_client: Any) -> list[dict]:
    """
    Review a list of issues found in a session and filter down to the most critical 1-2 issues.
    """
    if not issues:
        return []
    
    if len(issues) == 1:
        return issues
        
    current_span().log(
        metadata={
            "input_issue_count": len(issues)
        },
        tags=["issue-filter"]
    )

    # Format the issues for the prompt, stripping heavy payloads to save context window
    prompt_issues = []
    for i, issue in enumerate(issues):
        tech_details = issue.get("technical_details", {})
        # Create a simplified version of the issue for the LLM
        simplified_issue = {
            "index": i,
            "type": issue.get("type", "unknown"),
            "severity": issue.get("severity", "unknown"),
            "title": issue.get("title", ""),
            "description": issue.get("description", ""),
            "affected_element": issue.get("affected_element", ""),
            "source": issue.get("source", "")
        }
        
        # Include evidence but strip full dom snapshots if present
        if "evidence" in tech_details:
            evidence = dict(tech_details["evidence"])
            if "dom_snapshot" in evidence:
                evidence["dom_snapshot"] = "[OMITTED FOR BREVITY]"
            simplified_issue["evidence_summary"] = evidence
            
        prompt_issues.append(simplified_issue)
        
    prompt = f"""
Please review the following {len(issues)} issues detected in this session replay.
Select the indices of the most critical issue(s) according to the system prompt instructions.

Issues:
{json.dumps(prompt_issues, indent=2)}

Remember to return ONLY valid JSON with the format: {{"selected_indices": [idx1, ...]}}
"""

    try:
        response_text = await asyncio.wait_for(
            llm_client.generate(prompt=prompt, system=SYSTEM_PROMPT),
            timeout=settings.LLM_TIMEOUT_SECONDS,
        )
        
        # Clean up response (handle markdown code block markers if present)
        clean_text = response_text.strip()
        if clean_text.startswith("```json"):
            clean_text = clean_text[7:]
        if clean_text.startswith("```"):
            clean_text = clean_text[3:]
        if clean_text.endswith("```"):
            clean_text = clean_text[:-3]
            
        parsed_response = json.loads(clean_text)
        selected_indices = parsed_response.get("selected_indices", [])
        
        if not isinstance(selected_indices, list):
            logger.warning("LLM returned non-list for selected_indices: %s", selected_indices)
            # Fallback: just return the highest severity issue
            return _fallback_filter(issues)
            
        # Ensure indices are integers and within bounds
        valid_indices = [
            int(idx) for idx in selected_indices 
            if isinstance(idx, (int, str)) and str(idx).isdigit() and 0 <= int(idx) < len(issues)
        ]
        
        # Enforce max 2 limit just in case
        valid_indices = valid_indices[:2]
        
        logger.info("Issue filter reduced %d issues to %d. Selected indices: %s", 
                   len(issues), len(valid_indices), valid_indices)
                   
        if not valid_indices:
            return []
            
        return [issues[i] for i in valid_indices]
        
    except Exception as e:
        sentry_sdk.capture_exception(e)
        logger.exception("Failed to filter top session issues via LLM, falling back to basic heuristic filter")
        return _fallback_filter(issues)

def _fallback_filter(issues: list[dict]) -> list[dict]:
    """Fallback filter that simply picks the highest severity issue if LLM fails."""
    if not issues:
        return []
        
    severity_rank = {"critical": 3, "warning": 2, "info": 1}
    
    # Sort descending by severity
    sorted_issues = sorted(
        issues, 
        key=lambda i: severity_rank.get(i.get("severity", "info").lower(), 0), 
        reverse=True
    )
    
    # Return just the top 1
    return [sorted_issues[0]]
