# SPDX-License-Identifier: GPL-2.0-or-later
"""Read coordinates the way people write them down.

Decimal degrees, degrees and decimal minutes (most handheld GPS units), or degrees,
minutes and seconds. South and West are negative.
"""

from __future__ import annotations

import re

LATITUDE = "latitude"
LONGITUDE = "longitude"
LIMITS = {LATITUDE: 90, LONGITUDE: 180}
_LETTERS = {LATITUDE: "NS", LONGITUDE: "EW"}
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_WORDS = (("south", "S"), ("north", "N"), ("east", "E"), ("west", "W"))


def parse(text: str, axis: str) -> float:
    """Decimal degrees. Raises ValueError with a sentence that says what to fix."""
    clean = str(text or "").strip()
    for word, letter in _WORDS:
        clean = re.sub(word, letter, clean, flags=re.IGNORECASE)
    clean = clean.upper().replace("\u2212", "-")
    letters = re.findall(r"[A-Z]", clean)
    if any(c not in "NSEW" for c in letters) or len(letters) > 1:
        raise ValueError("Use numbers, with N, S, E or W if you have it.")
    if letters and letters[0] not in _LETTERS[axis]:
        raise ValueError(
            "This is a longitude. Latitude uses N or S." if axis == LATITUDE
            else "This is a latitude. Longitude uses E or W.")
    numbers = [n.replace(",", ".") for n in _NUMBER.findall(clean)]
    rest = _NUMBER.sub("", clean)
    if not numbers:
        raise ValueError("Type the number from the form.")
    if len(numbers) > 3 or rest.count("-") > 1 or re.search(r"[^\sNSEW°º'\"′″’”\-:;.,*]", rest):
        raise ValueError("Use numbers, with N, S, E or W if you have it.")
    if any("." in n for n in numbers[:-1]):
        raise ValueError("Only the last number can have a decimal point.")
    parts = [float(n) for n in numbers]
    if any(p >= 60 for p in parts[1:]):
        raise ValueError("Minutes and seconds must be less than 60.")
    value = sum(p / 60 ** i for i, p in enumerate(parts))
    minus = "-" in rest
    if minus and not clean.lstrip("NSEW ").startswith("-"):
        raise ValueError("Put the minus sign first.")
    if (letters and letters[0] in "SW") or minus:
        value = -value
    if letters and letters[0] in "NE" and minus:
        raise ValueError("Use a minus sign or a letter, not both.")
    if abs(value) > LIMITS[axis]:
        raise ValueError(
            "Latitude is between -90 and 90." if axis == LATITUDE
            else "Longitude is between -180 and 180.")
    return value


def split_pair(text: str) -> tuple | None:
    """(latitude text, longitude text) from one line such as "S 18 30.0 E 31 15.0"."""
    clean = str(text or "").strip()
    before = re.fullmatch(r"([NS][^NSEW]+)[\s,;]*([EW][^NSEW]+)", clean, re.IGNORECASE)
    after = re.fullmatch(r"([^NSEW]+[NS])[\s,;]*([^NSEW]+[EW])", clean, re.IGNORECASE)
    if match := before or after:
        return match.group(1).strip(" ,;"), match.group(2).strip(" ,;")
    match = re.fullmatch(r"(-?\d+\.\d+)[\s,;]+(-?\d+\.\d+)", clean)
    return (match.group(1), match.group(2)) if match else None


def number(value) -> float | None:
    """A plain decimal number from a file, or None."""
    try:
        found = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return found if found == found and abs(found) != float("inf") else None


def usable(lat: float | None, lon: float | None) -> bool:
    """A place on Earth. 0, 0 is what a phone writes when it has no fix."""
    if lat is None or lon is None or (lat == 0 and lon == 0):
        return False
    return abs(lat) <= 90 and abs(lon) <= 180
