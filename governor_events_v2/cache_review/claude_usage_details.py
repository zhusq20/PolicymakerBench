"""Read the existing Claude login's usage meter; no inference or auth export."""

import json
from pathlib import Path
import urllib.error
import urllib.request

from . import layout_claude_recovery_transport as transport


def main():
    target = "https://api.anthropic.com/api/oauth/usage"
    credentials = json.loads((Path.home() / ".claude/.credentials.json").read_text())
    token = credentials["claudeAiOauth"]["accessToken"]
    headers = {"Authorization": "Bearer " + token, "anthropic-beta": "oauth-2025-04-20"}
    request = urllib.request.Request(target, headers=headers, method="GET")
    opener = urllib.request.build_opener(transport.NoRedirect())
    destination = transport.p.HERE / "layout_claude_recovery_results/usage_details.json"
    assert not destination.exists(), "Do not overwrite the recorded usage check"
    try:
        with opener.open(request, timeout=30) as response:
            body = json.load(response)
            allowed = {"utilization", "resets_at", "is_enabled", "is_exhausted", "status"}
            meters = {key: {k: v for k, v in value.items() if k in allowed}
                      for key, value in body.items() if isinstance(value, dict)}
            result = dict(checked=transport.p.now(), http_status=response.status,
                          endpoint=target, top_level_fields=list(body), meters=meters,
                          quota_details={k: body.get(k) for k in ("five_hour", "seven_day", "seven_day_sonnet", "seven_day_opus", "seven_day_oauth_apps", "meter", "limits", "message_limit", "usage_scopes", "pace", "indicator", "seven_day_breakdown", "weekly_scoped_shares")},
                          headers=transport.safe_headers(response.headers), inference_calls=0)
    except urllib.error.HTTPError as exc:
        result = transport.capture_error(exc, headers)
        result.update(endpoint=target, inference_calls=0)
    transport.p.write(destination, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
