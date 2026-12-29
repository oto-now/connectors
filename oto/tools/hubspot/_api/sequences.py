"""Sales sequences: list, read, enroll a contact, read a contact's enrollment.

HubSpot's Sequences API, date-versioned (`/automation/sequences/<version>`).
Every call goes through `HubSpotClient._request`, so the 429 retry and the typed
`UpstreamHTTPError` of the transport apply as for the CRM calls.

Three facts from HubSpot's guide (read 2026-12-17) a caller needs:

- **Token**: these endpoints only accept a token of an app with USER-LEVEL access
  (an account-level app is refused), and the user must hold a Sales Hub or Service
  Hub Professional/Enterprise seat. Scopes: `automation.sequences.read` for every
  call, `automation.sequences.enrollments.write` to enroll.
- **Two path families**. HubSpot documents a per-user family, where the user acting
  is named by `userId` in the query (the enrollment reference page marks it
  required), and a `serviceaccounts` family without it (the guide's examples).
  The client picks by `user_id`: given ⇒ per-user path, omitted ⇒ `serviceaccounts`.
  The enrollment-status read has a single path.
- **Daily cap**: 1,000 enrollments per connected inbox per day. HubSpot documents
  no per-minute enrollment limit; pacing a batch is the caller's decision.

`senderEmail` must be an inbox connected to HubSpot by the enrolling user.

Docs: https://developers.hubspot.com/docs/api-reference/latest/automation/sequences/guide
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from ...common.path_segment import path_segment as seg

#: The API version written in every path. One constant: moving to the next
#: dated version is one line.
SEQUENCES_API_VERSION = "2026-09"
_ROOT = f"/automation/sequences/{SEQUENCES_API_VERSION}"
_SERVICE = f"{_ROOT}/serviceaccounts"


def _user_params(user_id: Optional[str], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = dict(extra or {})
    if user_id:
        params["userId"] = str(user_id)
    return params


class SequencesMixin:
    """Sequences calls, composed into `HubSpotClient` (needs its `_request`)."""

    def list_sequences(
        self,
        user_id: Optional[str] = None,
        limit: int = 100,
        after: Optional[str] = None,
    ) -> Dict[str, Any]:
        """List the portal's sequences, one page at a time.

        Returns HubSpot's page as is: `results` (`id`, `name`, `folderId`,
        `userId`, `createdAt`, `updatedAt` — no steps), `total`, and
        `paging.next.after` to pass back as `after`.

        Args:
            user_id: HubSpot user id (not an owner id) the call acts as; selects the
                per-user path. Omitted ⇒ the `serviceaccounts` path.
            limit: page size, capped at 100.
            after: cursor from the previous page.
        """
        params = _user_params(user_id, {"limit": max(1, min(int(limit), 100))})
        if after:
            params["after"] = after
        path = _ROOT if user_id else f"{_SERVICE}/sequences"
        return self._request("GET", path, params=params)

    def get_sequence(self, sequence_id: str, user_id: Optional[str] = None) -> Dict[str, Any]:
        """One sequence with its `steps`, `settings` and `dependencies`."""
        sid = seg(sequence_id, "sequence_id")
        path = f"{_ROOT}/{sid}" if user_id else f"{_SERVICE}/sequences/{sid}"
        return self._request("GET", path, params=_user_params(user_id))

    def enroll_in_sequence(
        self,
        sequence_id: str,
        contact_id: str,
        sender_email: str,
        user_id: Optional[str] = None,
        sender_alias_address: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Enroll ONE contact in a sequence — the sequence starts sending.

        One request, never retried on a 5xx (the transport's rule: a 5xx does not
        say whether the enrollment was made). Returns `id`, `toEmail`,
        `enrolledAt`, `updatedAt`.

        Args:
            sequence_id: the sequence.
            contact_id: the CRM contact (it needs an email address).
            sender_email: an inbox connected to HubSpot by the enrolling user.
            user_id: the HubSpot user who enrolls; selects the per-user path.
            sender_alias_address: optional alias of that inbox to send as.
        """
        body: Dict[str, Any] = {
            "sequenceId": str(sequence_id),
            "contactId": str(contact_id),
            "senderEmail": sender_email,
        }
        if sender_alias_address:
            body["senderAliasAddress"] = sender_alias_address
        path = f"{_ROOT}/enrollments" if user_id else f"{_SERVICE}/enrollments"
        return self._request("POST", path, params=_user_params(user_id), json=body)

    def get_contact_enrollment(self, contact_id: str) -> Dict[str, Any]:
        """The sequence a contact is enrolled in right now, if any.

        Returns `id`, `toEmail`, `enrolledAt`, `updatedAt`, `sequenceId`,
        `sequenceName`, `enrolledBy`, `enrolledByEmail`. HubSpot does not document
        the answer for a contact enrolled nowhere: the caller reads what comes back.
        """
        return self._request("GET", f"{_ROOT}/enrollments/contact/{seg(contact_id, 'contact_id')}")
