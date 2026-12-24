"""Decide which records are read together. Claude decides which belong to the same problem.

Similarity is not used to exclude anything: differently worded reports of one problem often score
no higher than unrelated ones, and a record left out here could never be found.
"""

import numpy as np
from scipy.cluster.hierarchy import linkage, to_tree

# What one judging call reads.
MAX_SIZE = 120


def candidates(vectors: np.ndarray, size: int | None = None) -> list[list[int]]:
    """Every index exactly once, in batches of at most `size`, neighbours together."""
    size = size or MAX_SIZE
    if len(vectors) <= size:
        return [list(range(len(vectors)))] if len(vectors) else []
    tree = to_tree(linkage(vectors, method="average", metric="cosine"))

    # Cut the tree into its largest branches that fit, then pack neighbouring branches.
    branches: list[list[int]] = []
    stack = [tree]
    while stack:
        node = stack.pop()
        if node.get_count() <= size:
            branches.append(node.pre_order())
        else:
            stack += [node.get_right(), node.get_left()]
    batches: list[list[int]] = []
    for branch in branches:
        if batches and len(batches[-1]) + len(branch) <= size:
            batches[-1] += branch
        else:
            batches.append(list(branch))
    return batches
