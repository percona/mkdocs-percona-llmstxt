"""Keep llms.txt under a size agents read whole, by moving big sections to their own files.

Agents and checkers truncate llms.txt past about 50,000 characters (AFDocs warns
over 50,000 and fails over 100,000). A big site, such as PMM, lists more pages
than fit. When llms.txt is over ``max_size``, the largest ``## `` sections move,
one at a time, to files of their own next to it (``llms-<section>.txt``) until
llms.txt fits. Each moved section keeps its heading in llms.txt, with one entry
that links to its file and says how many pages it lists. Agents follow such
links, and checkers such as AFDocs walk them when they look for pages.

Each section file is an llms.txt of its own: the same title with the section
name added, the same summary line, a line pointing back to llms.txt, then the
section as it was.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SECTION = re.compile(r"^## (?P<title>.+?)\s*$", re.MULTILINE)
ENTRY = re.compile(r"^- \[", re.MULTILINE)
SUMMARY = re.compile(r"^> .*$", re.MULTILINE)


@dataclass(frozen=True)
class Section:
    title: str
    text: str  # from its "## " heading to the next one, both included and excluded


@dataclass(frozen=True)
class Split:
    index: str  # the new llms.txt
    files: dict[str, str]  # file name -> content of each section file, in llms.txt order


def parse(llms_txt: str) -> tuple[str, list[Section]]:
    """The text before the first ``## `` heading, and each section after it."""
    headings = list(SECTION.finditer(llms_txt))
    if not headings:
        return llms_txt, []
    ends = [m.start() for m in headings[1:]] + [len(llms_txt)]
    sections = [Section(m["title"], llms_txt[m.start() : end]) for m, end in zip(headings, ends, strict=True)]
    return llms_txt[: headings[0].start()], sections


def slug(title: str) -> str:
    """``Install PMM Client`` -> ``install-pmm-client``; ``section`` when nothing is left."""
    return re.sub(r"[^a-z0-9]+", "-", title.casefold()).strip("-") or "section"


def file_names(titles: list[str], taken: frozenset[str] = frozenset()) -> list[str]:
    """``llms-<slug>.txt`` per title, numbered when the name is used already or ``taken``."""
    names: list[str] = []
    for title in titles:
        base = f"llms-{slug(title)}"
        name, n = f"{base}.txt", 2
        while name in names or name in taken:
            name, n = f"{base}-{n}.txt", n + 1
        names.append(name)
    return names


def stub(section: Section, url: str) -> str:
    """What stays in llms.txt for a moved section: its heading and one entry linking to its file."""
    pages = len(ENTRY.findall(section.text))
    what = "page" if pages == 1 else "pages"
    trailing = section.text[len(section.text.rstrip("\n")) :] or "\n"
    label = section.title.replace("[", "\\[").replace("]", "\\]")  # keep the link text intact
    entry = f"- [{label}: all {pages} {what}]({url}): the full list of {section.title} pages."
    return f"## {section.title}\n\n{entry}{trailing}"


def section_file(head: str, section: Section, index_url: str) -> str:
    """A section file: the llms.txt title plus the section name, the summary, a pointer back, the section."""
    title, _, _ = head.partition("\n")
    summary = SUMMARY.search(head)
    lines = [f"{title} - {section.title}", ""]
    if summary:
        lines += [summary.group(0), ""]
    lines += [f"This file lists the {section.title} pages. For every section, see [llms.txt]({index_url}).", ""]
    return "\n".join(lines) + "\n" + section.text.rstrip("\n") + "\n"


def split(llms_txt: str, base_url: str, max_size: int, taken: frozenset[str] = frozenset()) -> Split:
    """Move the largest sections out of ``llms_txt`` until it is at most ``max_size`` characters.

    ``base_url`` ends in ``/``; the section files sit next to llms.txt and never use a
    name in ``taken`` (such as ``llms-full.txt``). A file that
    already fits, or a ``max_size`` of 0, is returned unchanged. Sections move
    largest first; if llms.txt is still too big when every section has moved, it
    is left at that.
    """
    if max_size <= 0 or len(llms_txt) <= max_size:
        return Split(llms_txt, {})
    head, sections = parse(llms_txt)
    names = file_names([s.title for s in sections], taken | {"llms.txt"})
    urls = [base_url + name for name in names]
    current = [s.text for s in sections]
    moved: set[int] = set()
    by_size = sorted(range(len(sections)), key=lambda i: -len(sections[i].text))
    for i in by_size:
        if len(head) + sum(len(t) for t in current) <= max_size:
            break
        replacement = stub(sections[i], urls[i])
        if len(replacement) >= len(sections[i].text):
            continue  # moving it would not make llms.txt smaller
        current[i] = replacement
        moved.add(i)
    index_url = base_url + "llms.txt"
    files = {names[i]: section_file(head, sections[i], index_url) for i in sorted(moved)}
    return Split(head + "".join(current), files)
