"""Posts, engagement, home feed and a member's activity.

Extracted from `client.py` (split by domain, frozen public surface):
the bodies are unchanged. This mixin is never instantiated on its own — it is
composed into `UnipileClient`, which provides the transport (`_request`,
`_acct`, `_norm`, `_by_shape`, `session`).
"""

from __future__ import annotations

import re
from typing import Any, Optional, Sequence

from ..const import FEED_QUERY_ID, _slug_from_company_url
from ..errors import UnipileError
from ..feed import _unpack_cursor, parse_feed
from ..open_addresses import without_open_addresses
from ..post_refs import comment_image, native_post_id, reaction_type
from ...common.path_segment import path_segment as seg

# `{{0}}`, `{{1}}`… in a post or comment text: the place of `mentions[i]`.
_PLACEHOLDER = re.compile(r"\{\{\s*(\d+)\s*\}\}")
# A member provider id, bare or inside a URN (`urn:li:fsd_profile:ACoA…`).
_PROVIDER_ID = re.compile(r"(?:^|:)(ACo[A-Za-z0-9_-]+)$")
_COMPANY_URL = re.compile(r"linkedin\.com/(?:company|showcase)/", re.IGNORECASE)


def _bad_mention(msg: str) -> UnipileError:
    return UnipileError(f"Unipile mention: {msg}", status_code=400)


def render_mentions(text: str, refs: Sequence[str]) -> str:
    """Replace each `{{i}}` of `text` by the mention token `refs[i]` (`@<id>`).

    Every placeholder must point to an existing ref and every ref must be used
    at least once: a mention that does not land in the text is refused, since
    the text would otherwise publish without it."""
    used: set[int] = set()

    def _sub(m: re.Match) -> str:
        i = int(m.group(1))
        if i >= len(refs):
            raise _bad_mention(
                f"placeholder {{{{{i}}}}} has no entry in mentions "
                f"({len(refs)} given, indexes start at 0)")
        used.add(i)
        return refs[i]

    out = _PLACEHOLDER.sub(_sub, text)
    unused = [i for i in range(len(refs)) if i not in used]
    if unused:
        raise _bad_mention(
            "mentions " + ", ".join(str(i) for i in unused) + " are not placed in "
            "the text: put {{i}} where each one goes")
    return out


class _ContentMixin:
    """Posts, engagement, home feed and a member's activity."""

    def _member_id(self, identifier: str) -> str:
        """Resolve a member identifier to the **provider_id (URN, `ACoAA…`)**
        expected by the v2 posts/comments/reactions endpoints: the public slug
        returns 400 "Invalid User ID" there (v2 delta seen live 2026-07-06). Already
        opaque URN → as is; numeric id of a company page → as is (the v2 reference
        lists a page's posts under its numeric id); slug → resolved via the
        profile (1 call)."""
        ident = str(identifier).strip()
        if ident.startswith(("ACoA", "urn:")) or ident.isdigit():
            return ident
        prof = self.get_profile(ident)
        return str((prof or {}).get("provider_id") or (prof or {}).get("id") or ident)

    def list_member_posts(self, identifier: str, cursor: Optional[str] = None,
                          limit: Optional[int] = None) -> dict:
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit:
            params["limit"] = limit
        return without_open_addresses("list_member_posts", self._norm(self._request(
            "GET", self._acct(f"/users/{seg(self._member_id(identifier), 'identifier', slashes='refused')}/posts"),
            params=params,
        )), listed=True)

    def get_post(self, post_id: str) -> dict:
        return without_open_addresses("get_post", self._request(
            "GET", self._acct(f"/posts/{seg(post_id, 'post_id', slashes='refused')}")
        ))

    def list_comments(self, post_id: str, offset: Optional[int] = None,
                      limit: Optional[int] = None,
                      comment_id: Optional[str] = None) -> dict:
        """ONE page of a post's comments — or of the replies to a comment
        (`comment_id` → `/posts/{id}/comments/{comment_id}/comments`).

        ⚠️ Paginated by `offset` ALONE (Unipile v2 doc: "Pagination on the following
        endpoints uses exclusively the `offset` parameter"): a `cursor` never
        had any effect here, hence the cap at the first page (oto#177). Empty page = end.
        The page loop is up to the caller, who bounds volume and duration."""
        return self._engagement_page("comments", post_id, offset, limit, comment_id)

    def list_reactions(self, post_id: str, offset: Optional[int] = None,
                       limit: Optional[int] = None,
                       comment_id: Optional[str] = None) -> dict:
        """ONE page of a post's reactions — or of a comment's (`comment_id` →
        `/posts/{id}/comments/{comment_id}/reactions`). Same `offset`-only
        pagination as `list_comments`."""
        return self._engagement_page("reactions", post_id, offset, limit, comment_id)

    def _engagement_page(self, what: str, post_id: str, offset: Optional[int],
                         limit: Optional[int], comment_id: Optional[str]) -> dict:
        path = f"/posts/{seg(post_id, 'post_id', slashes='refused')}"
        if comment_id:
            path += f"/comments/{seg(comment_id, 'comment_id', slashes='refused')}"
        params: dict[str, Any] = {}
        if offset:
            params["offset"] = offset
        if limit:
            params["limit"] = limit
        return self._norm(self._request(
            "GET", self._acct(f"{path}/{what}"), params=params,
        ))

    def _mention_ref(self, target: Any) -> str:
        """The v2 mention token (`@<id>`) of one member or company page.

        v2 has no `mentions` body field: a mention is `@` followed by the
        member's id or public identifier, or the company's NUMERIC id, inside
        `text`. The token is always built from an id that resolved, so a
        mention that would publish as plain text is refused before posting:
        - member: provider id (`ACoA…`, bare or in a URN) as is; public slug or
          `linkedin.com/in/…` address → its provider id (1 call);
        - company page: numeric id as is; `linkedin.com/company/…` address →
          its numeric id (1 call). A bare company slug is not accepted."""
        ident = str(target or "").strip()
        if not ident:
            raise _bad_mention("empty mention")
        m = _PROVIDER_ID.search(ident)
        if m:
            return "@" + m.group(1)
        if ident.isdigit():
            return "@" + ident
        if _COMPANY_URL.search(ident):
            slug = _slug_from_company_url(ident.replace("/showcase/", "/company/"))
            comp = self.get_company(slug or ident, resolve=False)
            cid = str((comp or {}).get("id") or "")
            if not cid.isdigit():
                raise _bad_mention(f"no numeric id for the company page {ident!r}")
            return "@" + cid
        prof = self.get_profile(ident)
        pid = str((prof or {}).get("provider_id") or (prof or {}).get("id") or "")
        m = _PROVIDER_ID.search(pid)
        if not m:
            raise _bad_mention(
                f"{ident!r} did not resolve to a member: give a profile address, "
                "a public identifier or a provider id (ACoA…), or for a company "
                "page its linkedin.com/company/ address or numeric id")
        return "@" + m.group(1)

    def _with_mentions(self, text: str, mentions: Optional[Sequence[Any]]) -> str:
        if not mentions:
            return text
        if isinstance(mentions, (str, bytes)):
            raise _bad_mention("mentions is a list")
        return render_mentions(text, [self._mention_ref(t) for t in mentions])

    def _post_ref(self, post_id: Any) -> str:
        """The post id the v2 write endpoints take. A LinkedIn-native reference
        (URN `urn:li:activity:<n>`, post address, bare activity number) is read
        once (`GET /posts/activity:<n>`) for the `id` Unipile serves; any other
        value is that id already and passes unchanged."""
        native = native_post_id(post_id)
        if native is None:
            ref = str(post_id or "").strip()
            if not ref:
                raise UnipileError("Unipile post: empty post id", status_code=400)
            return ref
        post = self._request("GET", self._acct(f"/posts/{seg(native, 'post_id', slashes='refused')}"))
        ref = str((post or {}).get("id") or "")
        if not ref:
            raise UnipileError(f"Unipile post: no post id for {post_id!r}", status_code=404)
        return ref

    def create_post(self, text: str, mentions: Optional[Sequence[Any]] = None,
                    quoted_post_id: Optional[str] = None) -> dict:
        """Publish a post. `mentions`: members / company pages to tag, each
        placed in `text` by `{{i}}` (see `_mention_ref`); resolved before
        anything is sent. `quoted_post_id`: reshare that post — with `text`
        empty, a plain repost; with text, a post quoting it."""
        body: dict[str, Any] = {"text": self._with_mentions(text or "", mentions)}
        if quoted_post_id:
            body["quoted_post_id"] = self._post_ref(quoted_post_id)
        elif not body["text"]:
            raise UnipileError("Unipile post: empty text", status_code=400)
        return without_open_addresses("create_post", self._request("POST", self._acct("/posts"), json=body))

    def comment_post(self, post_id: str, text: str,
                     mentions: Optional[Sequence[Any]] = None,
                     comment_id: Optional[str] = None,
                     image: Optional[bytes] = None) -> dict:
        """Comment on a post — or reply to one of its comments (`comment_id` →
        `POST /posts/{id}/comments/{comment_id}`). `mentions` as in
        `create_post`; `image`: the bytes of ONE image (JPEG, PNG or GIF,
        see `post_refs.comment_image`)."""
        body: dict[str, Any] = {"text": self._with_mentions(text, mentions)}
        if image is not None:
            body["attachments"] = [comment_image(image)]
        path = f"/posts/{seg(self._post_ref(post_id), 'post_id', slashes='refused')}/comments"
        if comment_id is not None:
            path += f"/{seg(comment_id, 'comment_id', slashes='refused')}"
        return without_open_addresses("comment_post", self._request("POST", self._acct(path), json=body))

    def react_post(self, post_id: str, value: str = "LIKE") -> dict:
        """React to a post. v2: body `{reaction}`, a `linkedin_*` type
        (`post_refs.LINKEDIN_REACTIONS`); LinkedIn's names (LIKE, PRAISE…)
        are mapped to it."""
        reaction = reaction_type(value)
        return self._request(
            "POST", self._acct(f"/posts/{seg(self._post_ref(post_id), 'post_id', slashes='refused')}/reactions"),
            json={"reaction": reaction},
        )

    # ---- feed (Voyager passthrough via proxyRequest v2) -----------------

    def linkedin_raw(
        self,
        request_url: str,
        method: str = "GET",
        body: Optional[dict] = None,
        headers: Optional[dict] = None,
        encoding: bool = False,
        force_api: bool = False,
        query_params: Optional[dict] = None,
    ) -> dict:
        """Relay a raw Voyager request — v2: `POST /v2/{account}/linkedin/`
        (proxyRequest), body `{url, method, bypass_url_encoding, …}`;
        `query_params` go in the body's own field, never folded into the url."""
        payload: dict[str, Any] = {
            "url": request_url,
            "method": method,
            "bypass_url_encoding": not encoding,
        }
        if body is not None:
            payload["body"] = body
        if headers:
            payload["headers"] = headers
        if query_params:
            payload["query_params"] = query_params
        return self._request("POST", self._acct("/linkedin/"), json=payload)

    def get_feed(
        self,
        count: int = 20,
        cursor: Optional[str] = None,
        raw: bool = False,
        sort_order: str = "MEMBER_SETTING",
    ) -> dict:
        """LinkedIn home feed via the Voyager Magic Route."""
        start, token = _unpack_cursor(cursor)
        if token:
            variables = (
                f"(start:{start},count:{count},"
                f"paginationToken:{token},sortOrder:{sort_order})"
            )
            request_url = (
                "https://www.linkedin.com/voyager/api/graphql"
                f"?variables={variables}&queryId={FEED_QUERY_ID}"
            )
        else:
            request_url = (
                "https://www.linkedin.com/voyager/api/graphql"
                f"?queryId={FEED_QUERY_ID}"
            )
        resp = self.linkedin_raw(request_url, method="GET", encoding=False)
        if raw:
            return resp
        return parse_feed(resp, count=count, start=start)

    # ---- me / followers / a member's activity ---------------------------

    def get_own_profile(self) -> dict:
        """Profile of the connected account. v2: `GET /users/me` (no #153 guard:
        the returned id ≠ the literal "me")."""
        return without_open_addresses("get_me", self._request("GET", self._acct("/users/me")))

    def list_followers(self, user_id: Optional[str] = None,
                      cursor: Optional[str] = None,
                      limit: Optional[int] = None) -> dict:
        uid = user_id or "me"
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit:
            params["limit"] = limit
        return self._norm(self._request(
            "GET", self._acct(f"/users/{seg(uid, 'user_id', slashes='refused')}/followers"),
            params=params,
        ))

    def list_following(self, user_id: Optional[str] = None,
                      cursor: Optional[str] = None,
                      limit: Optional[int] = None) -> dict:
        uid = user_id or "me"
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit:
            params["limit"] = limit
        return self._norm(self._request(
            "GET", self._acct(f"/users/{seg(uid, 'user_id', slashes='refused')}/following"),
            params=params,
        ))

    def list_member_comments(self, identifier: str,
                            cursor: Optional[str] = None,
                            limit: Optional[int] = None) -> dict:
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit:
            params["limit"] = limit
        return self._norm(self._request(
            "GET", self._acct(f"/users/{seg(self._member_id(identifier), 'identifier', slashes='refused')}/comments"),
            params=params,
        ))

    def list_member_reactions(self, identifier: str,
                             cursor: Optional[str] = None,
                             limit: Optional[int] = None) -> dict:
        params: dict[str, Any] = {}
        if cursor:
            params["cursor"] = cursor
        if limit:
            params["limit"] = limit
        return self._norm(self._request(
            "GET", self._acct(f"/users/{seg(self._member_id(identifier), 'identifier', slashes='refused')}/reactions"),
            params=params,
        ))

