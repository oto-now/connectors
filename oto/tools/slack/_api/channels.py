"""Slack channel management (`conversations.*` writes): create, invite, remove,
archive, unarchive, rename, topic, purpose.

This mixin is never instantiated on its own: it is composed into `SlackClient`,
which provides the transport (`_request`) and the token routing.

Contract (Slack reference, `docs.slack.dev/reference/methods/conversations.*`):

- every method is an act of an AUTHOR, as `post_message`: `as_user=True` acts as
  the person of the user token (their own memberships, no app to invite),
  `as_user=False` as the app; omitted → the client's `default_as_user`. A write
  never falls through to the other token;
- scopes, the same for the eight methods: on a bot token `channels:manage`
  (public channels) and `groups:write` (private channels); on a user token
  `channels:write` and `groups:write` (`im:write` / `mpim:write` for a group DM).
  The acting identity must be a member of the channel, except to create one;
- ⚠️ `conversations.unarchive` refuses a bot token ("Bot tokens (xoxb-) cannot
  currently be used to unarchive conversations"): `unarchive_channel` acts as
  the person only, and refuses `as_user=False` before sending anything. An
  app can archive a channel it cannot bring back;
- ⚠️ a **private** channel the acting identity is not in answers
  `channel_not_found`, as for a wrong id;
- ⚠️ the workspace's general channel can be neither archived nor left
  (`cant_archive_general`, `cant_kick_from_general`); one cannot invite or
  remove oneself (`cant_invite_self`, `cant_kick_self`);
- channel names: lowercase, no space nor period, at most 80 characters
  (`invalid_name*` otherwise); a taken name answers `name_taken`;
- the body is JSON; `users` of `conversations.invite` is a comma-separated
  string of user ids (at most 100).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, Optional, Union

from .usergroups import _csv


class _ChannelsMixin:
    """Channel management, under the author the caller chooses."""

    def create_channel(
        self,
        name: str,
        is_private: Optional[bool] = None,
        as_user: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """`conversations.create` — a new channel; its creator is its first member.

        Args:
            name: Channel name (lowercase, no space nor period, ≤ 80 characters).
            is_private: True = a private channel. None = not sent (Slack: public).
            as_user: Author; None → the client's default.

        Returns:
            Response data with `channel` (`id`, `name`, `is_private`, …).
        """
        body: Dict[str, Any] = {"name": name}
        if is_private is not None:
            body["is_private"] = is_private
        return self._request("POST", "conversations.create", as_user=as_user, json=body)

    def invite_to_channel(
        self,
        channel: str,
        users: Union[str, Iterable[str]],
        as_user: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """`conversations.invite` — add members to a channel the author is in.

        Args:
            channel: Channel id (`C…`/`G…`).
            users: User ids (`U…`), a list or a comma-separated string (≤ 100).
            as_user: Author; None → the client's default.
        """
        return self._request("POST", "conversations.invite", as_user=as_user,
                             json={"channel": channel, "users": _csv(users)})

    def remove_from_channel(
        self,
        channel: str,
        user: str,
        as_user: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """`conversations.kick` — remove one member from a channel.

        Args:
            channel: Channel id (`C…`/`G…`).
            user: User id (`U…`) to remove.
            as_user: Author; None → the client's default.
        """
        return self._request("POST", "conversations.kick", as_user=as_user,
                             json={"channel": channel, "user": user})

    def archive_channel(self, channel: str, as_user: Optional[bool] = None) -> Dict[str, Any]:
        """`conversations.archive` — archive a channel (read-only, restorable).

        Args:
            channel: Channel id (`C…`/`G…`).
            as_user: Author; None → the client's default.
        """
        return self._request("POST", "conversations.archive", as_user=as_user,
                             json={"channel": channel})

    def unarchive_channel(self, channel: str, as_user: Optional[bool] = None) -> Dict[str, Any]:
        """`conversations.unarchive` — bring an archived channel back, as the person.

        Slack refuses a bot token on this method: the user token only, whatever
        the client's default.

        Args:
            channel: Channel id (`C…`/`G…`).
            as_user: None or True (the person); False is refused.

        Raises:
            ValueError: as_user=False, or no user token.
        """
        if as_user is False:
            raise ValueError("unarchive_channel acts as the person only: Slack refuses a bot token "
                             "on conversations.unarchive")
        return self._request("POST", "conversations.unarchive", as_user=True,
                             json={"channel": channel})

    def rename_channel(
        self,
        channel: str,
        name: str,
        as_user: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """`conversations.rename` — give a channel a new name.

        Args:
            channel: Channel id (`C…`/`G…`).
            name: New name (lowercase, no space nor period, ≤ 80 characters).
            as_user: Author; None → the client's default.
        """
        return self._request("POST", "conversations.rename", as_user=as_user,
                             json={"channel": channel, "name": name})

    def set_channel_topic(
        self,
        channel: str,
        topic: str,
        as_user: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """`conversations.setTopic` — the line shown under the channel's name.

        Args:
            channel: Channel id (`C…`/`G…`).
            topic: New topic (≤ 250 characters; empty clears it).
            as_user: Author; None → the client's default.
        """
        return self._request("POST", "conversations.setTopic", as_user=as_user,
                             json={"channel": channel, "topic": topic})

    def set_channel_purpose(
        self,
        channel: str,
        purpose: str,
        as_user: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """`conversations.setPurpose` — what the channel is for (its description).

        Args:
            channel: Channel id (`C…`/`G…`).
            purpose: New purpose (≤ 250 characters; empty clears it).
            as_user: Author; None → the client's default.
        """
        return self._request("POST", "conversations.setPurpose", as_user=as_user,
                             json={"channel": channel, "purpose": purpose})
