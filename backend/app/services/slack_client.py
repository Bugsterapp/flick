import httpx


SEVERITY_COLORS = {
    "critical": "#DC2626",
    "high": "#EA580C",
    "medium": "#CA8A04",
    "low": "#2563EB",
}

SEVERITY_EMOJI = {
    "critical": ":red_circle:",
    "high": ":large_orange_circle:",
    "medium": ":large_yellow_circle:",
    "low": ":large_blue_circle:",
}


class SlackClient:
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    async def send_issue(self, issue) -> None:
        """Send an issue notification to Slack via webhook."""
        color = SEVERITY_COLORS.get(issue.severity, "#6B7280")
        emoji = SEVERITY_EMOJI.get(issue.severity, ":white_circle:")

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"{emoji} UX Issue Detected",
                }
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Type:*\n{issue.type.replace('_', ' ').title()}"},
                    {"type": "mrkdwn", "text": f"*Severity:*\n{issue.severity.upper()}"},
                ],
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*{issue.title}*\n{issue.description or 'No description'}",
                },
            },
        ]

        if issue.affected_element:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Affected Element:*\n`{issue.affected_element}`",
                },
            })

        if issue.replay_url:
            blocks.append({
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "View Session Replay"},
                        "url": issue.replay_url,
                        "style": "primary",
                    }
                ],
            })

        payload = {
            "blocks": blocks,
            "attachments": [{"color": color, "blocks": []}],
        }

        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(self.webhook_url, json=payload)
            resp.raise_for_status()

    async def send_analysis_summary(
        self, sessions_processed: int, issues: list, dashboard_url: str = ""
    ) -> None:
        """Send a Block Kit summary after analysis completes."""
        severity_counts: dict[str, int] = {}
        for issue in issues:
            sev = getattr(issue, "severity", "unknown")
            severity_counts[sev] = severity_counts.get(sev, 0) + 1

        breakdown = "  ".join(
            f"{SEVERITY_EMOJI.get(s, ':white_circle:')} {s.capitalize()}: *{c}*"
            for s, c in sorted(
                severity_counts.items(),
                key=lambda x: ["critical", "high", "medium", "low"].index(x[0])
                if x[0] in ["critical", "high", "medium", "low"]
                else 99,
            )
        )

        blocks: list[dict] = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": ":bar_chart: Analysis Complete",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        f"*{sessions_processed}* sessions processed — "
                        f"*{len(issues)}* issues found\n{breakdown}"
                    ),
                },
            },
        ]

        # Top 3 critical/high issues preview
        top_issues = [
            i for i in issues if getattr(i, "severity", "") in ("critical", "high")
        ][:3]
        if top_issues:
            preview_lines = []
            for issue in top_issues:
                emoji = SEVERITY_EMOJI.get(issue.severity, ":white_circle:")
                preview_lines.append(f"{emoji} *{issue.title}*")
            blocks.append(
                {
                    "type": "section",
                    "text": {
                        "type": "mrkdwn",
                        "text": "*Top issues:*\n" + "\n".join(preview_lines),
                    },
                }
            )

        if dashboard_url:
            blocks.append(
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": "Open Dashboard"},
                            "url": dashboard_url,
                            "style": "primary",
                        }
                    ],
                }
            )

        payload = {"blocks": blocks}
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(self.webhook_url, json=payload)
            resp.raise_for_status()

    async def send_critical_alert(self, issue) -> None:
        """Send an urgent-style alert for a single critical/high issue."""
        emoji = SEVERITY_EMOJI.get(issue.severity, ":white_circle:")
        color = SEVERITY_COLORS.get(issue.severity, "#6B7280")

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f":rotating_light: {issue.severity.upper()} Issue Detected",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        f"{emoji} *{issue.title}*\n"
                        f"{issue.description or 'No description'}"
                    ),
                },
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Type:*\n{issue.type.replace('_', ' ').title()}"},
                    {"type": "mrkdwn", "text": f"*Severity:*\n{issue.severity.upper()}"},
                ],
            },
        ]

        if issue.replay_url:
            blocks.append(
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": "View Session Replay"},
                            "url": issue.replay_url,
                            "style": "primary",
                        }
                    ],
                }
            )

        payload = {
            "blocks": blocks,
            "attachments": [{"color": color, "blocks": []}],
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(self.webhook_url, json=payload)
            resp.raise_for_status()
