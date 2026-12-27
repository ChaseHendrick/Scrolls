"""Cut rule by brute force: four patches in a ring with both diagonals, true sheet numbers 0 1 2 3."""
from itertools import product

TRUE = (0, 1, 2, 3)
JOINS = [(0, 1), (1, 2), (2, 3), (0, 2), (1, 3), (0, 3)]


def best(errors):
    """All best whole numbers for patches 1 to 3 (patch 0 stays 0), least total disagreement."""
    count = {j: TRUE[j[1]] - TRUE[j[0]] + errors.get(j, 0) for j in JOINS}
    cost = {}
    for w in product(range(-9, 13), repeat=3):
        w = (0, *w)
        cost.setdefault(sum(abs(count[a, b] - (w[b] - w[a])) for a, b in JOINS), []).append(w)
    return cost[min(cost)]


print("one join wrong by 50:           ", best({(0, 1): 50}))
print("two of patch 3's joins wrong +4:", best({(2, 3): 4, (1, 3): 4}))
