import pytest

from rollcast.reader import ROW, ReadError, read_table


def test_titles_above_the_table_are_skipped() -> None:
    table = read_table(b"Loan report\n\nid,balance\nA,1\nB,2\n", "x.csv")
    assert table.headers == ["id", "balance"]
    assert table.frame[ROW].to_list() == [4, 5]


@pytest.mark.parametrize("separator", [",", ";", "\t", "|"])
def test_separators(separator: str) -> None:
    text = "\n".join(separator.join(row) for row in (["id", "balance"], ["A", "1"], ["B", "2"]))
    table = read_table(text.encode(), "x.csv")
    assert table.separator == separator
    assert table.frame["balance"].to_list() == ["1", "2"]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_encodings(encoding: str) -> None:
    table = read_table("id,región\nA,Málaga\n".encode(encoding), "x.csv")
    assert table.frame["región"].to_list() == ["Málaga"]


@pytest.mark.parametrize("line_end", ["\n", "\r\n", "\r"])
def test_line_ends(line_end: str) -> None:
    table = read_table(line_end.join(["Title", "id,balance", "A,1", "B,2"]).encode(), "x.csv")
    assert table.frame["id"].to_list() == ["A", "B"]


def test_repeated_and_empty_names_get_their_own_name() -> None:
    table = read_table(b"id,balance,balance,\nA,1,2,3\n", "x.csv")
    assert table.headers == ["id", "balance", "balance (2)", "Column 4"]


def test_rows_that_are_too_short_or_too_long() -> None:
    table = read_table(b"id,balance\nA\nB,2,3\n", "x.csv")
    assert table.frame["balance"].to_list() == [None, "2"]


@pytest.mark.parametrize(
    ("data", "name"),
    [(b"", "x.csv"), (b"1,2\n3,4\n", "x.csv"), (b"not excel", "x.xlsx"), (b"a\x00b\x00", "x.bin")],
)
def test_unusable_files_give_a_plain_message(data: bytes, name: str) -> None:
    with pytest.raises(ReadError):
        read_table(data, name)
