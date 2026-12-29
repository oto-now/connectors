"""An Outlook draft whose writing stopped midway: what is there, and how to finish it.

A draft is written by several requests: itself, the text of a reply, then each attachment."""
from __future__ import annotations

from ..common.partial_write import PartialWriteError, outcome_unknown


def not_read_again(draft_id: str) -> PartialWriteError:
    """The draft is created; the read that comes before completing it failed."""
    return PartialWriteError(
        "Outlook: draft {draft_id} is created, not sent, but it could not be read again to be "
        "completed: its attachments are missing, and your text too if it is a reply. Do not "
        "create it again: complete this draft, or delete it before starting over.",
        done={"draft_id": draft_id}, unconfirmed=False)


def without_text(draft_id: str, attachments: int, error: Exception) -> PartialWriteError:
    """The reply draft is created; writing its text failed."""
    unconfirmed = outcome_unknown(error)
    return PartialWriteError(
        "Outlook: reply draft {draft_id} is created, not sent, but your text "
        + ("may be missing, no answer came back: read the draft first. " if unconfirmed
           else "was refused: it only holds the quoted message. ")
        + ("None of the {total} attachments is added. " if attachments else "")
        + "Do not create it again: complete this draft, or delete it before starting over.",
        done={"draft_id": draft_id}, unconfirmed=unconfirmed, also={"total": attachments})


def without_all_attachments(draft_id: str, added: int, total: int, error: Exception, *,
                            created: bool) -> PartialWriteError:
    """Adding attachment number `added + 1` failed; `created`: the draft is new too."""
    unconfirmed = outcome_unknown(error)
    return PartialWriteError(
        ("Outlook: draft {draft_id} is created with its text, not sent: do not create it again. "
         if created else "Outlook: ")
        + "{attachments_added} of {total} attachments are added to draft {draft_id}."
        + (" Number {next} may be there too, no answer came back: read the attachments of the "
           "draft first." if unconfirmed else " Number {next} was refused.")
        + " Add only the missing ones to this draft, from number {next} on.",
        done={"draft_id": draft_id, "attachments_added": added}, unconfirmed=unconfirmed,
        also={"total": total, "next": added + 1})
