import httpx


GRAPHQL_URL = "https://api.linear.app/graphql"


class LinearClientError(Exception):
    """Raised when Linear API returns a logical error."""


class LinearClient:
    def __init__(self, access_token: str):
        self.access_token = access_token
        self.headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

    async def test_connection(self) -> dict:
        """Test if the API key is valid."""
        query = """query { viewer { id name email } }"""
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                GRAPHQL_URL, headers=self.headers, json={"query": query}
            )
            resp.raise_for_status()
            data = resp.json()
            self._raise_graphql_errors(data)
            return data

    async def get_teams(self) -> list:
        """Get available teams."""
        query = """query { teams { nodes { id name key } } }"""
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                GRAPHQL_URL, headers=self.headers, json={"query": query}
            )
            resp.raise_for_status()
            data = resp.json()
            self._raise_graphql_errors(data)
            return data.get("data", {}).get("teams", {}).get("nodes", [])

    async def create_issue(
        self, team_id: str, title: str, description: str, priority: int = 3
    ) -> dict:
        """Create an issue in Linear."""
        mutation = """
        mutation CreateIssue($input: IssueCreateInput!) {
            issueCreate(input: $input) {
                success
                issue {
                    id
                    identifier
                    url
                }
            }
        }
        """
        variables = {
            "input": {
                "teamId": team_id,
                "title": title,
                "description": description,
                "priority": priority,
            }
        }

        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                GRAPHQL_URL,
                headers=self.headers,
                json={"query": mutation, "variables": variables},
            )
            resp.raise_for_status()
            data = resp.json()
            self._raise_graphql_errors(data)

            create_payload = data.get("data", {}).get("issueCreate", {})
            if not create_payload.get("success"):
                raise LinearClientError("Linear rejected issue creation request.")

            issue_data = create_payload.get("issue") or {}
            if not issue_data.get("id"):
                raise LinearClientError("Linear did not return a created issue.")
            return issue_data

    def _raise_graphql_errors(self, data: dict) -> None:
        errors = data.get("errors") or []
        if not errors:
            return

        first_error = errors[0]
        message = (
            first_error.get("message")
            if isinstance(first_error, dict)
            else str(first_error)
        ) or "Linear API error"
        raise LinearClientError(message)
