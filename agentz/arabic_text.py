"""Minimal Arabic shaping and right-to-left ordering for Kivy labels.

Kivy draws characters left to right without joining them. This module joins
Arabic letters (Unicode presentation forms) and reorders one line at a time.
It covers ordinary chat text, not the full Unicode bidirectional algorithm.
"""

from __future__ import annotations

import re
from typing import Callable
import unicodedata


def _build_tables() -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    letters: dict[str, dict[str, str]] = {}
    ligatures: dict[str, dict[str, str]] = {}
    for code in range(0xFE70, 0xFEFD):
        parts = unicodedata.decomposition(chr(code)).split()
        if not parts or parts[0] not in {"<isolated>", "<final>", "<initial>", "<medial>"}:
            continue
        base = "".join(chr(int(item, 16)) for item in parts[1:])
        table = letters if len(base) == 1 else ligatures
        table.setdefault(base, {})[parts[0][1:-1]] = chr(code)
    return letters, ligatures


_LETTERS, _LIGATURES = _build_tables()
_TATWEEL = "\u0640"
_MIRROR = str.maketrans("()[]{}<>«»", ")(][}{><»«")
_RTL = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
_LTR_RUN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 ._/:\\@#%+=&?,'-]*[A-Za-z0-9%/])?")


def _is_mark(char: str) -> bool:
    return unicodedata.category(char) == "Mn"


def _joins_next(char: str) -> bool:
    return char == _TATWEEL or "initial" in _LETTERS.get(char, {})


def _joins_previous(char: str) -> bool:
    return char == _TATWEEL or "final" in _LETTERS.get(char, {})


def _clusters(text: str) -> list[list[str]]:
    clusters: list[list[str]] = []
    for char in text:
        if clusters and _is_mark(char):
            clusters[-1][1] += char
        else:
            clusters.append([char, ""])
    return clusters


def _shape(text: str) -> list[str]:
    """Return joined glyph clusters in logical order."""

    clusters = _clusters(text)
    result: list[str] = []
    previous_joins = False
    index = 0
    while index < len(clusters):
        char, marks = clusters[index]
        following = clusters[index + 1][0] if index + 1 < len(clusters) else ""
        if char + following in _LIGATURES:
            forms = _LIGATURES[char + following]
            glyph = forms["final" if previous_joins else "isolated"]
            result.append(glyph + marks + clusters[index + 1][1])
            previous_joins = False
            index += 2
            continue
        joined_before = previous_joins and _joins_previous(char)
        joined_after = _joins_next(char) and _joins_previous(following)
        if joined_before and joined_after:
            form = "medial"
        elif joined_before:
            form = "final"
        elif joined_after:
            form = "initial"
        else:
            form = "isolated"
        result.append(_LETTERS.get(char, {}).get(form, char) + marks)
        previous_joins = joined_after
        index += 1
    return result


def display_line(line: str) -> str:
    """Convert one logical line into the visual order Kivy can draw."""

    if not _RTL.search(line):
        return line
    units: list[str] = []
    position = 0
    for match in _LTR_RUN.finditer(line):
        units.extend(item.translate(_MIRROR) for item in _shape(line[position : match.start()]))
        units.append(match.group())
        position = match.end()
    units.extend(item.translate(_MIRROR) for item in _shape(line[position:]))
    return "".join(reversed(units))


def display_text(text: str, fits: Callable[[str], bool] | None = None) -> str:
    """Wrap in logical order first, then reorder each line."""

    output: list[str] = []
    for paragraph in text.split("\n"):
        if fits is None:
            output.append(display_line(paragraph))
            continue
        current = ""
        for word in paragraph.split(" "):
            candidate = f"{current} {word}" if current else word
            if fits(display_line(candidate)):
                current = candidate
                continue
            if current:
                output.append(display_line(current))
            current = word
            while len(current) > 1 and not fits(display_line(current)):
                cut = len(current) - 1
                while cut > 1 and not fits(display_line(current[:cut])):
                    cut -= 1
                output.append(display_line(current[:cut]))
                current = current[cut:]
        output.append(display_line(current))
    return "\n".join(output)


__all__ = ["display_line", "display_text"]
