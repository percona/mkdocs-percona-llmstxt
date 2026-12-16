"""Tests for split.py: moving the largest llms.txt sections to files of their own."""

from __future__ import annotations

from percona_llmstxt.split import file_names, parse, slug, split

BASE = "https://docs.example.com/pmm/3/"
HEAD = "# PMM 3\n\n> PMM monitors databases.\n\nEach page below is also available as markdown.\n\n"


def entries(prefix: str, n: int, width: int = 60) -> str:
    return "".join(f"- [{prefix} {i}]({BASE}{prefix.lower()}/{i}.md): {'x' * width}\n" for i in range(n))


def llms(*sections: tuple[str, int]) -> str:
    return HEAD + "".join(f"## {title}\n\n{entries(title, n)}\n" for title, n in sections)


def test_parse() -> None:
    head, sections = parse(llms(("Install", 2), ("Use", 3)))
    assert head == HEAD
    assert [s.title for s in sections] == ["Install", "Use"]
    assert sections[1].text.startswith("## Use\n\n- [Use 0]")
    assert head + "".join(s.text for s in sections) == llms(("Install", 2), ("Use", 3))


def test_parse_without_sections() -> None:
    assert parse("# Title\n\n> Summary\n") == ("# Title\n\n> Summary\n", [])


def test_slug() -> None:
    assert slug("Install PMM Client") == "install-pmm-client"
    assert slug("Use: QAN & dashboards") == "use-qan-dashboards"
    assert slug("Обзор") == "section"


def test_file_names_are_unique_and_avoid_taken_names() -> None:
    names = file_names(["Use", "use", "Full"], frozenset({"llms-full.txt"}))
    assert names == ["llms-use.txt", "llms-use-2.txt", "llms-full-2.txt"]


def test_small_file_is_left_alone() -> None:
    text = llms(("Install", 2))
    assert split(text, BASE, 50_000).files == {}
    assert split(text, BASE, 50_000).index == text


def test_zero_max_size_never_splits() -> None:
    text = llms(("Use", 500))
    assert split(text, BASE, 0).files == {}


def test_largest_sections_move_until_it_fits() -> None:
    text = llms(("Install", 20), ("Use", 100), ("Reference", 60), ("Optional", 5))
    result = split(text, BASE, 6_000)
    assert list(result.files) == ["llms-use.txt", "llms-reference.txt"]
    assert len(result.index) <= 6_000
    # order and headings are kept; moved sections keep one entry that links to their file
    assert [s.title for s in parse(result.index)[1]] == ["Install", "Use", "Reference", "Optional"]
    assert f"## Use\n\n- [Use: all 100 pages]({BASE}llms-use.txt): the full list of Use pages" in result.index
    assert "- [Install 0]" in result.index
    assert "- [Use 0]" not in result.index


def test_only_as_many_sections_move_as_needed() -> None:
    text = llms(("Install", 20), ("Use", 100), ("Reference", 60))
    result = split(text, BASE, len(text) - 10)
    assert list(result.files) == ["llms-use.txt"]


def test_section_file_is_an_llms_txt_of_its_own() -> None:
    text = llms(("Install", 2), ("Use", 100))
    use = split(text, BASE, 2_000).files["llms-use.txt"]
    assert use.startswith("# PMM 3 - Use\n\n> PMM monitors databases.\n\n")
    assert f"For every section, see [llms.txt]({BASE}llms.txt)." in use
    assert use.count("- [Use ") == 100
    assert use.endswith(".md): " + "x" * 60 + "\n")


def test_section_file_without_a_summary() -> None:
    text = "# T\n\n## Use\n\n" + entries("Use", 100)
    use = split(text, BASE, 1_000).files["llms-use.txt"]
    assert use.startswith("# T - Use\n\nThis file lists the Use pages.")


def test_brackets_in_a_title_do_not_break_the_link() -> None:
    text = HEAD + "## Use ]\n\n" + entries("Use", 100)
    index = split(text, BASE, 1_000).index
    assert "## Use ]\n\n- [Use \\]: all 100 pages](" in index


def test_no_sections_cannot_be_split() -> None:
    text = HEAD + "x" * 5_000
    assert split(text, BASE, 1_000).files == {}


def test_one_page_section() -> None:
    text = HEAD + "## Big\n\n- [Big](" + BASE + "big.md): " + "y" * 3_000 + "\n"
    assert "[Big: all 1 page](" in split(text, BASE, 1_000).index


def test_a_section_smaller_than_its_stub_stays() -> None:
    text = HEAD + "## A\n\n- [a](u)\n\n## Use\n\n" + entries("Use", 100)
    result = split(text, BASE, 100)  # cannot fit; everything worth moving moves
    assert list(result.files) == ["llms-use.txt"]
    assert "## A\n\n- [a](u)\n" in result.index


def test_moved_text_is_kept_whole() -> None:
    text = llms(("Install", 20), ("Use", 100), ("Reference", 60))
    result = split(text, BASE, 3_000)
    _, sections = parse(text)
    for section in sections:
        name = f"llms-{section.title.lower()}.txt"
        if name in result.files:
            assert result.files[name].endswith(section.text.rstrip("\n") + "\n")
