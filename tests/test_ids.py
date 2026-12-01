from __future__ import annotations

import pytest

from thesis_allocation.io.ids import IdMatcher, canonical_id


class TestCanonicalId:
    def test_strips_whitespace(self) -> None:
        assert canonical_id("  s7  ") == "s7"

    @pytest.mark.parametrize(
        "raw,expected", [("7.0", "7"), ("7.000", "7"), ("007", "7"), ("0", "0")]
    )
    def test_numeric_normalisation(self, raw: str, expected: str) -> None:
        assert canonical_id(raw) == expected

    def test_non_numeric_verbatim(self) -> None:
        assert canonical_id("s007a") == "s007a"

    def test_leading_zeros_only_on_digits(self) -> None:
        assert canonical_id("0012") == "12"
        assert canonical_id("0x12") == "0x12"


class TestIdMatcher:
    def test_exact_match_wins(self) -> None:
        matcher = IdMatcher(["007", "S1", "s2"])
        assert matcher.resolve("S1") == "S1"

    def test_canonical_fallback(self) -> None:
        matcher = IdMatcher(["007", "S1"])
        assert matcher.resolve("7.0") == "007"
        assert matcher.resolve(" 7 ") == "007"

    def test_unknown_returns_none(self) -> None:
        matcher = IdMatcher(["007"])
        assert matcher.resolve("99") is None

    def test_ambiguous_canonical_returns_none(self) -> None:
        matcher = IdMatcher(["007", "7"])
        assert matcher.resolve("7.0") is None
        assert matcher.resolve("007") == "007"

    def test_collisions(self) -> None:
        matcher = IdMatcher(["007", "7", "s1"])
        assert matcher.collisions() == {"7": ["007", "7"]}

    def test_no_collisions(self) -> None:
        matcher = IdMatcher(["s1", "s2"])
        assert matcher.collisions() == {}

    def test_contains_and_len(self) -> None:
        matcher = IdMatcher(["007"])
        assert "7.0" in matcher
        assert "8" not in matcher
        assert len(matcher) == 1
