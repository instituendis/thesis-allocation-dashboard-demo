from __future__ import annotations

import re
from collections.abc import Iterable

_EXCEL_FLOAT_RE = re.compile(r"^(\d+)\.0+$")


def canonical_id(raw: str) -> str:
    text = str(raw).strip()
    match = _EXCEL_FLOAT_RE.match(text)
    if match:
        text = match.group(1)
    if text.isascii() and text.isdigit():
        return str(int(text))
    return text


class IdMatcher:
    def __init__(self, valid_ids: Iterable[str]) -> None:
        self.ids: list[str] = []
        self._exact: dict[str, str] = {}
        self._canonical: dict[str, str | None] = {}
        for valid_id in valid_ids:
            text = str(valid_id).strip()
            if text in self._exact:
                continue
            self.ids.append(text)
            self._exact[text] = text
            key = canonical_id(text)
            self._canonical[key] = None if key in self._canonical else text

    def resolve(self, raw: str) -> str | None:
        text = str(raw).strip()
        hit = self._exact.get(text)
        if hit is not None:
            return hit
        return self._canonical.get(canonical_id(text))

    def __contains__(self, raw: object) -> bool:
        return self.resolve(raw) is not None  # type: ignore[arg-type]

    def __len__(self) -> int:
        return len(self.ids)

    def collisions(self) -> dict[str, list[str]]:
        groups: dict[str, list[str]] = {}
        for valid_id in self.ids:
            text = str(valid_id).strip()
            members = groups.setdefault(canonical_id(text), [])
            if text not in members:
                members.append(text)
        return {key: members for key, members in groups.items() if len(members) > 1}
