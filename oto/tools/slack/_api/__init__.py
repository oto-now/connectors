"""Slack call families, composed into `SlackClient`.

One module per API domain. Transport and token routing: `../client.py`.
"""

from .channels import _ChannelsMixin
from .identity import _IdentityMixin
from .usergroups import _UsergroupsMixin

__all__ = ["_ChannelsMixin", "_IdentityMixin", "_UsergroupsMixin"]
