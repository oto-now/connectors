"""Unipile call families, composed into `UnipileClient`.

One module per API domain. Contract details: `../client.py`.
"""

from .accounts import _AccountsMixin
from .content import _ContentMixin
from .messaging import _MessagingMixin
from .network import _NetworkMixin
from .premium import _PremiumMixin
from .profiles import _ProfilesMixin
from .recruiter import _RecruiterMixin
from .recruiter_jobs import _RecruiterJobsMixin
from .search import _SearchMixin

__all__ = [
    "_AccountsMixin",
    "_ContentMixin",
    "_MessagingMixin",
    "_NetworkMixin",
    "_PremiumMixin",
    "_ProfilesMixin",
    "_RecruiterJobsMixin",
    "_RecruiterMixin",
    "_SearchMixin",
]
