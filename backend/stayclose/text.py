"""Tidying what people type."""

from __future__ import annotations

import re

NAME_MAX = 80
# Control characters, apart from those `str.split` already treats as spaces (tabs, line breaks).
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1b\x7f-\x84\x86-\x9f]")


def one_line(text: str) -> str:
    """Text on one line, with no control characters. A line break in someone's name can't go into
    an email subject, so a digest naming them would never arrive; and PostgreSQL can't store NUL."""
    return " ".join(_CONTROL.sub("", text).split())


def clean_name(text: str) -> str:
    return one_line(text)[:NAME_MAX].rstrip()
