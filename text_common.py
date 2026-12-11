"""Small pieces of Hebrew listing text shared by the text stage and the explanation step.

The number reader and the Hebrew names of features and cities. Plain code, no model calls,
and no import of the generator, so the agent side (explain.py) does not depend on the code that
makes the data.
"""

import re
from fractions import Fraction
from typing import Optional

FEATURE_NAMES = {
    "elevator": "מעלית",
    "storage": "מחסן",
    "mamad": 'ממ"ד',
    "mamak": 'ממ"ק',
    "building_shelter": "מקלט בבניין",
    "air_conditioning": "מיזוג אוויר",
    "bars": "סורגים",
    "accessible": "נגישה",
    "sun_boiler": "דוד שמש",
    "kosher_kitchen": "מטבח כשר",
    "master_suite": "יחידת הורים",
}
CITY_NAMES = {"tel_aviv": "תל אביב", "ramat_gan": "רמת גן", "givatayim": "גבעתיים"}

# Everything a renter can require or prefer as yes/no (schemas.FeatureName): the eleven features,
# and five facts read from other fields. A separate table, so FEATURE_NAMES stays what the writer
# of the listing texts was given.
REQUIREMENT_NAMES = {
    **FEATURE_NAMES,
    "parking": "חניה",
    "balcony": "מרפסת",
    "pets_allowed": "חיות מחמד מותרות",
    "roommates_allowed": "שותפים מותרים",
    "long_term": "שכירות לטווח ארוך",
}

# A number: digits, possibly with commas or points inside. A comma followed by exactly three
# digits separates thousands; any other comma or a point is a decimal mark.
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_THOUSANDS = re.compile(r",(?=\d{3}(?!\d))")


def numbers_in(text: str) -> list[tuple[str, Optional[Fraction]]]:
    """Every number in the text, as written and as a value. A value that cannot be read (a date
    such as 1.3.2027) is None, so it is never an allowed number."""
    found = []
    for match in _NUMBER.finditer(text):
        raw = match.group()
        plain = _THOUSANDS.sub("", raw).replace(",", ".")
        found.append((raw, None if plain.count(".") > 1 else Fraction(plain)))
    return found
