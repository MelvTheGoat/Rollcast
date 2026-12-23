from tools.write_docs import BLOCKS, fill


def test_old_tables_are_replaced_and_other_text_is_kept() -> None:
    page = "Before\n<!-- table: statuses -->\nold\n<!-- end -->\nAfter\n"
    fresh = fill(page)
    assert "old" not in fresh
    assert "30 to 59 days late" in fresh
    assert fresh.startswith("Before\n")
    assert fresh.endswith("\nAfter\n")
    assert fill(fresh) == fresh


def test_no_cell_breaks_a_table() -> None:
    for make in BLOCKS.values():
        for block in make().split("\n\n"):
            widths = {line.count(" | ") for line in block.splitlines() if line.startswith("|")}
            assert len(widths) <= 1
