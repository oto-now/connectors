"""Who a Slack token is: `auth.test`.

This mixin is never instantiated on its own: it is composed into `SlackClient`,
which provides the transport (`_request`) and the token routing.

Contract (Slack reference, `docs.slack.dev/reference/methods/auth.test`):

- no argument and no scope: any live token answers;
- the answer names the workspace (`team`, `team_id`, `url`) and the identity of
  the token (`user`, `user_id`; plus `bot_id`, and `app_id` on some, for an app
  token);
- the token is the author's, as for a write: `as_user=True` the person's,
  `as_user=False` the app's, omitted → the client's `default_as_user`. It never
  falls through to the other token: the answer would name another identity.
"""
from __future__ import annotations

from typing import Any, Dict, Optional


class _IdentityMixin:
    """The identity of the token the caller chooses."""

    def auth_test(self, as_user: Optional[bool] = None) -> Dict[str, Any]:
        """The workspace and the identity of a token (`auth.test`).

        Args:
            as_user: True = the user token, False = the bot token; None → `default_as_user`.

        Returns:
            Slack's answer: team, team_id, url, user, user_id (and bot_id for an app token).
        """
        return self._request("GET", "auth.test", as_user=as_user)
