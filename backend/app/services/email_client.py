import json
import re

import anthropic
import resend

from app.config import settings

FOOTER_HTML = """
<div style="margin-top:32px;padding-top:16px;border-top:1px solid #e5e5e5;text-align:center;">
  <p style="font-size:11px;color:#999;margin:0;">
    Powered by <a href="https://flickbybugster.com?ref=email" style="color:#058BFF;text-decoration:none;">Flick</a> — Automated UX bug detection
  </p>
</div>
"""


def _wrap_body_html(body_text: str) -> str:
    paragraphs = body_text.strip().split("\n\n")
    html_parts = [f"<p style='font-size:14px;line-height:1.6;color:#333;margin:0 0 12px;'>{p.replace(chr(10), '<br>')}</p>" for p in paragraphs]
    return f"""
    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:560px;margin:0 auto;padding:24px;">
        {''.join(html_parts)}
        {FOOTER_HTML}
    </div>
    """


async def send_issue_email(
    to: str,
    subject: str,
    body: str,
    from_name: str,
) -> dict:
    if not settings.RESEND_API_KEY:
        raise RuntimeError("RESEND_API_KEY is not configured")

    resend.api_key = settings.RESEND_API_KEY

    local_part = re.sub(r"[^a-z0-9]", "", from_name.lower()) or "notifications"
    sender = f"{from_name} via Flick <{local_part}@{settings.RESEND_FROM_DOMAIN}>"
    html = _wrap_body_html(body)

    result = resend.Emails.send({
        "from": sender,
        "to": [to],
        "subject": subject,
        "html": html,
    })

    return {"ok": True, "email_id": result.get("id", "")}


DRAFT_PROMPT = """You are writing a friendly, professional email from a product team to an end-user who experienced a UX issue in their app. The email should:

- Be empathetic and concise (3-5 short paragraphs max)
- Acknowledge the specific issue without being overly technical
- Reassure them the team is aware and working on it
- Invite them to reply if they have questions
- Sign off as "[project_name] Team"
- Do NOT include a subject line, just the body
- Do NOT use markdown formatting, write plain text

Here is the issue context:

Project name: {project_name}
Issue title: {title}
Issue type: {type}
Severity: {severity}
Description: {description}
Affected element: {affected_element}
Number of times this happened: {occurrence_count}
"""


def generate_email_draft(
    project_name: str,
    title: str,
    issue_type: str,
    severity: str,
    description: str | None,
    affected_element: str | None,
    occurrence_count: int,
) -> dict:
    client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)

    prompt = DRAFT_PROMPT.format(
        project_name=project_name,
        title=title,
        type=issue_type,
        severity=severity,
        description=description or "No description available",
        affected_element=affected_element or "Unknown",
        occurrence_count=occurrence_count,
    )

    response = client.messages.create(
        model="claude-3-haiku-20240307",
        max_tokens=512,
        messages=[{"role": "user", "content": prompt}],
    )

    body = response.content[0].text.strip()

    subject_prompt = f"Write a short, friendly email subject line (under 60 chars, no quotes) for an email about this UX issue: {title}"
    subject_resp = client.messages.create(
        model="claude-3-haiku-20240307",
        max_tokens=60,
        messages=[{"role": "user", "content": subject_prompt}],
    )
    subject = subject_resp.content[0].text.strip().strip('"').strip("'")

    return {"subject": subject, "body": body}
