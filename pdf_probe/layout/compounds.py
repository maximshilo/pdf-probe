"""Common halves of hyphenated English compounds, for dehyphenation.

A line-end hyphen is usually the typesetter's ("infor-" / "mation") and
goes, but in a compound ("long-" / "term") it belongs to the word.
`paragraphs._keep_hyphen` keeps it when both halves are words the
document uses on its own, and otherwise when the second half is in
`COMPOUND_TAILS` and the first is a word of the document or in
`COMPOUND_HEADS`: documents often use a compound once and never its
halves alone.

The tails decide, so they are chosen not to end closed compounds
("way" in "highway", "off" in "payoff", "stand" in "understand" are left
out): a missing entry only costs a hyphen, a wrong one corrupts words.
"""

from __future__ import annotations

COMPOUND_HEADS = frozenset("""
    best client cost cross cutting data decision evidence fast first full
    general high large long low medium mid multi near non open part policy
    real risk second self short slow small state third time top user value
    well world worst
    """.split())
"""First halves, used only with a tail: "long-term", "third-party"."""

COMPOUND_TAILS = frozenset("""
    aware based centric class critical dependent driven effective efficient
    ended focused friendly independent intensive known level making minded
    oriented party quality range ready related scale sensitive sized
    specific term
    """.split())
"""Second halves: "data-driven", "high-quality", "large-scale", "well-known"."""
