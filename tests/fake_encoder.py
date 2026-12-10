"""A fake embedding model for unit tests. No torch, no download, fully predictable.

One dimension per known word: a text becomes the count of each known word in it, normalized to
length 1, like the real model's output. So a text that is only about one word is close to a query
with that word, and a long text about many words is further from it: the effect the sentence
index is built for. It also records every text it was asked to encode, prefix included.

common is a part every text shares. With the real model all listing texts are close to each other;
a large common part imitates that, so a short text about nothing can outrank a long relevant one.
"""

import numpy as np


class FakeEncoder:
    def __init__(self, words: list[str], common: float = 0.1):
        self.words = words
        self.common = common
        self.seen: list[str] = []

    def __call__(self, texts: list[str]) -> np.ndarray:
        self.seen.extend(texts)
        vectors = np.zeros((len(texts), len(self.words) + 1), dtype=np.float32)
        for row, text in enumerate(texts):
            body = text.split(": ", 1)[1]  # every text must come with its "query: " or "passage: " prefix
            for column, word in enumerate(self.words):
                vectors[row, column] = body.count(word)
            vectors[row, -1] = self.common  # also keeps a text with no known word from being a zero vector
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
