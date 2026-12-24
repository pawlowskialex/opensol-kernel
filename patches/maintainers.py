"""Insert a MAINTAINERS entry in title order (used by the series generators).

  from maintainers import add_entry
  add_entry("ELAN MN29005 AMBIENT LIGHT SENSOR DRIVER", ["M:\\t...", "S:\\tMaintained", ...])

MAINTAINERS is sorted by title (case-insensitive) except for a few strays,
so the entry goes into the gap prev < title < next whose prev is the
largest title below the new one, and always before "THE REST".
"""
import re


def add_entry(title, lines, path="MAINTAINERS"):
    text = open(path).read().split("\n")
    start = next(i for i, l in enumerate(text) if l.startswith("Maintainers List"))
    key = title.casefold()
    titles = [i for i in range(start + 1, len(text) - 1)
              if text[i] and text[i - 1] == "" and not text[i].startswith(("\t", " "))
              and re.match(r"^[A-Z]:\t", text[i + 1])]
    best = None
    for prev, cur in zip(titles, titles[1:]):
        p, c = text[prev].casefold(), text[cur].casefold()
        if p < key and (key < c or text[cur] == "THE REST"):
            if best is None or p > text[best[0]].casefold():
                best = (prev, cur)
        if text[cur] == "THE REST":
            break
    if best is None:
        raise SystemExit(f"MAINTAINERS: no place for {title}")
    i = best[1]
    text[i:i] = [title] + lines + [""]
    open(path, "w").write("\n".join(text))
