"""Small dependency-free lexical normalization shared by retrieval and niche analysis."""

import re


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())
