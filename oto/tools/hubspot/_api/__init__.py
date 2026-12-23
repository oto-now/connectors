"""HubSpot call families, composed into `HubSpotClient`.

One module per API domain. Transport, retry and error contract: `../client.py`.
"""

from .sequences import SEQUENCES_API_VERSION, SequencesMixin

__all__ = ["SEQUENCES_API_VERSION", "SequencesMixin"]
