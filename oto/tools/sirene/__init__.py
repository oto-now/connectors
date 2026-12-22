"""INSEE Sirene API client for French company data."""

from pathlib import Path
from typing import Dict, Optional

from .client import SireneClient, EMPLOYEE_RANGES
from .entreprises import EntreprisesClient
from .stock import SireneStock


#: The two French activity nomenclatures, named as the Sirene register names them in `nomenclatureActivitePrincipale…`,
#: and the file of each: 732 codes of NAF rev. 2, 747 of NAF 2025, in force on 1 January 2027 and in the register from
#: 5-6 January. No code belongs to both (62.01Z became 62.10Y), so a code alone says which one it comes from.
_NAF_FILES = {"NAFRev2": "naf_codes.txt", "NAF25": "naf_2025_codes.txt"}


def load_naf_codes(nomenclature: Optional[str] = None) -> Dict[str, str]:
    """
    Load the labels of the French activity codes.

    Args:
        nomenclature: "NAF25" (NAF 2025) or "NAFRev2" (NAF rev. 2) for the codes of one of them; both by default, since
            closed companies and past periods keep their NAF rev. 2 code. A code older than NAF rev. 2 has no label.

    Returns:
        Dict mapping code to label (e.g., {'62.10Y': 'Activités de programmation informatique'})
    """
    if nomenclature is not None and nomenclature not in _NAF_FILES:
        raise ValueError(f"Unknown nomenclature {nomenclature!r}: {' or '.join(_NAF_FILES)}.")
    data = Path(__file__).parent / "data"
    codes = {}
    for name in [nomenclature] if nomenclature else _NAF_FILES:
        for line in (data / _NAF_FILES[name]).read_text(encoding="utf-8").splitlines():
            code, label = line.split(": ", 1)
            codes[code] = label
    return codes


__all__ = [
    "SireneClient",
    "EntreprisesClient",
    "SireneStock",
    "EMPLOYEE_RANGES",
    "load_naf_codes",
]
