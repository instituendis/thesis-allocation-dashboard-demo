from __future__ import annotations

from thesis_allocation.io.allocation_exports import EXPLANATIONS_HEADER, explanation_csv_bytes

HEADER_LINE = "student_id,student,topic,title,rank,forced,blocked,explanation"


def _row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "student_id": "s1",
        "student": "Ann, B",
        "topic": "T01",
        "title": 'Quote "x"',
        "rank": 1,
        "forced": False,
        "blocked": 0,
        "explanation": "first choice",
    }
    row.update(overrides)
    return row


def test_header_is_the_documented_column_order() -> None:
    assert ",".join(EXPLANATIONS_HEADER) == HEADER_LINE


def test_lf_rendering_quotes_and_renders_values_like_the_page_did() -> None:
    body = explanation_csv_bytes([_row(), _row(student_id="s2", rank="", forced=True)])
    assert (
        body
        == (
            f"{HEADER_LINE}\n"
            's1,"Ann, B",T01,"Quote ""x""",1,False,0,first choice\n'
            's2,"Ann, B",T01,"Quote ""x""",,True,0,first choice\n'
        ).encode()
    )


def test_crlf_rendering_is_the_csv_default_the_cli_wrote() -> None:
    body = explanation_csv_bytes([_row()], lineterminator="\r\n")
    assert (
        body
        == f'{HEADER_LINE}\r\ns1,"Ann, B",T01,"Quote ""x""",1,False,0,first choice\r\n'.encode()
    )


def test_empty_table_keeps_each_downloads_historical_bytes() -> None:
    assert explanation_csv_bytes([]) == b"\n"
    assert explanation_csv_bytes([], lineterminator="\r\n") == f"{HEADER_LINE}\r\n".encode()
