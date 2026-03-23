import httpx


SLACK_API_BASE = "https://slack.com/api"

SEVERITY_COLORS = {
    "critical": "#DC2626",
    "warning": "#CA8A04",
    "info": "#2563EB",
}

SEVERITY_EMOJI = {
    "critical": ":red_circle:",
    "warning": ":large_yellow_circle:",
    "info": ":large_blue_circle:",
}


class SlackApiError(Exception):
    def __init__(self, method: str, error: str):
        self.method = method
        self.error = error
        super().__init__(f"Slack API {method} failed: {error}")


class SlackClient:
    def __init__(self, bot_token: str, channel: str):
        self.bot_token = bot_token
        self.channel = channel
        self._headers = {
            "Authorization": f"Bearer {bot_token}",
            "Content-Type": "application/json; charset=utf-8",
        }

    async def _post(self, method: str, payload: dict, *, _retried: bool = False) -> dict:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                f"{SLACK_API_BASE}/{method}",
                json=payload,
                headers=self._headers,
            )
            resp.raise_for_status()
            data = resp.json()
            if not data.get("ok"):
                error = data.get("error", "unknown_error")
                if error == "not_in_channel" and not _retried:
                    await self._try_join_channel(client)
                    return await self._post(method, payload, _retried=True)
                raise SlackApiError(method, error)
            return data

    async def _try_join_channel(self, client: httpx.AsyncClient) -> None:
        """Attempt to join the configured channel (works for public channels only)."""
        resp = await client.post(
            f"{SLACK_API_BASE}/conversations.join",
            json={"channel": self.channel},
            headers=self._headers,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            error = data.get("error", "unknown_error")
            hint = (
                "Please invite the bot to the channel with /invite @BotName in Slack. "
                "Private channels require a manual invite; auto-join only works for public channels "
                "with the channels:join scope."
            )
            raise SlackApiError(
                "conversations.join",
                f"not_in_channel — {hint} (Slack error: {error})",
            )

    async def send_blocks(self, blocks: list[dict]) -> dict:
        """Post an arbitrary Block Kit message to the configured channel."""
        return await self._post("chat.postMessage", {
            "channel": self.channel,
            "blocks": blocks,
        })

    async def send_issue(self, issue) -> None:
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

        await self._post("chat.postMessage", {
            "channel": self.channel,
            "blocks": blocks,
            "attachments": [{"color": color, "blocks": []}],
        })

    async def send_issue_group(self, group) -> None:
        color = SEVERITY_COLORS.get(group.severity, "#6B7280")
        emoji = SEVERITY_EMOJI.get(group.severity, ":white_circle:")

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
                    {"type": "mrkdwn", "text": f"*Type:*\n{group.type.replace('_', ' ').title()}"},
                    {"type": "mrkdwn", "text": f"*Severity:*\n{group.severity.upper()}"},
                    {"type": "mrkdwn", "text": f"*Occurrences:*\n{group.occurrence_count}"},
                    {"type": "mrkdwn", "text": f"*Sessions:*\n{group.session_count}"},
                ],
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*{group.title}*\n{group.description or 'No description'}",
                },
            },
        ]

        if group.affected_element:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Affected Element:*\n`{group.affected_element}`",
                },
            })

        affected = group.affected_users or []
        if affected:
            blocks.append({
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Affected Users:* {len(affected)}",
                },
            })

        if group.sample_replay_url:
            blocks.append({
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "View Session Replay"},
                        "url": group.sample_replay_url,
                        "style": "primary",
                    }
                ],
            })

        await self._post("chat.postMessage", {
            "channel": self.channel,
            "blocks": blocks,
            "attachments": [{"color": color, "blocks": []}],
        })

    async def send_analysis_summary(
        self, sessions_processed: int, issues: list, dashboard_url: str = ""
    ) -> None:
        severity_counts: dict[str, int] = {}
        for issue in issues:
            sev = getattr(issue, "severity", "unknown")
            severity_counts[sev] = severity_counts.get(sev, 0) + 1

        breakdown = "  ".join(
            f"{SEVERITY_EMOJI.get(s, ':white_circle:')} {s.capitalize()}: *{c}*"
            for s, c in sorted(
                severity_counts.items(),
                key=lambda x: ["critical", "warning", "info"].index(x[0])
                if x[0] in ["critical", "warning", "info"]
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

        top_issues = [
            i for i in issues if getattr(i, "severity", "") in ("critical", "warning")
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

        await self._post("chat.postMessage", {
            "channel": self.channel,
            "blocks": blocks,
        })

    async def send_critical_alert(self, issue) -> None:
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

        await self._post("chat.postMessage", {
            "channel": self.channel,
            "blocks": blocks,
            "attachments": [{"color": color, "blocks": []}],
        })

    @staticmethod
    async def list_channels(bot_token: str) -> list[dict]:
        """Fetch channels the bot can post to (public + private it's been added to)."""
        headers = {
            "Authorization": f"Bearer {bot_token}",
            "Content-Type": "application/json; charset=utf-8",
        }
        channels: list[dict] = []
        cursor = None

        async with httpx.AsyncClient(timeout=15) as client:
            while True:
                params: dict = {
                    "types": "public_channel,private_channel",
                    "exclude_archived": "true",
                    "limit": "200",
                }
                if cursor:
                    params["cursor"] = cursor

                resp = await client.get(
                    f"{SLACK_API_BASE}/conversations.list",
                    params=params,
                    headers=headers,
                )
                resp.raise_for_status()
                data = resp.json()
                if not data.get("ok"):
                    raise SlackApiError("conversations.list", data.get("error", "unknown_error"))

                for ch in data.get("channels", []):
                    channels.append({
                        "id": ch["id"],
                        "name": ch["name"],
                        "is_private": ch.get("is_private", False),
                    })

                cursor = data.get("response_metadata", {}).get("next_cursor")
                if not cursor:
                    break

        return channels

    @staticmethod
    async def revoke_token(bot_token: str) -> None:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                f"{SLACK_API_BASE}/auth.revoke",
                headers={
                    "Authorization": f"Bearer {bot_token}",
                    "Content-Type": "application/json; charset=utf-8",
                },
                json={},
            )
            resp.raise_for_status()
