"""LinkedIn Ads client (Advertising API, read-only, the person's LinkedIn OAuth), and
Matched Audiences writes (`audiences`, a separate consent: `auth.AUDIENCE_SCOPES`)."""
from .audiences import LinkedInAudiencesClient, hash_email
from .client import LinkedInAdsClient

__all__ = ["LinkedInAdsClient", "LinkedInAudiencesClient", "hash_email"]
