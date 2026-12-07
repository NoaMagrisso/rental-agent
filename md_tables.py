"""Small helpers for reading the markdown tables in data/*.md.

Shared by pricing.py and (from step 1.2c-2) assumptions.py. Not a general markdown parser:
each reader decides which tables it reads and what each cell must look like.
"""


def section(text: str, number: int) -> list[str]:
    """The lines of '## <number>.' up to the next '## ' heading, stripped."""
    lines = [line.strip() for line in text.splitlines()]
    start = next((i for i, line in enumerate(lines) if line.startswith(f"## {number}.")), None)
    if start is None:
        raise ValueError(f"section {number} not found")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start + 1 : end]


def cells(line: str) -> list[str]:
    """The cells of one table row, stripped."""
    return [cell.strip() for cell in line.strip("|").split("|")]


def is_separator(row: list[str]) -> bool:
    """True for the '|---|---|' row under a table header."""
    return all(set(cell) <= {"-", ":"} and cell for cell in row)
