# SPDX-License-Identifier: GPL-2.0-or-later
"""Rough cost estimate shown before sending, in own-key mode."""

from __future__ import annotations

CHARS_PER_TOKEN = 4  # a rule of thumb; real counts vary, especially outside English
OUTPUT_SHARE = 0.5  # most drafts use well under their output limit


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


def estimate_usd(input_text: str, max_output_tokens: int, model: str, prices: dict) -> float | None:
    """Estimated cost in US dollars, or None if the model has no known price."""
    if model not in prices:
        return None
    price_in, price_out = prices[model]
    tokens_in = estimate_tokens(input_text)
    tokens_out = max_output_tokens * OUTPUT_SHARE
    return (tokens_in * price_in + tokens_out * price_out) / 1_000_000
