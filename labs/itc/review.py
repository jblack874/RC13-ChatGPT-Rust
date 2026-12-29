"""Independent finite census audit. All counts and orbit sizes use integers."""
from collections import Counter
from functools import lru_cache
from itertools import combinations, permutations, product
from math import comb, factorial
import json
from pathlib import Path
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def schedules(parts):
    """Count labeled simple realizations given the exact degrees in each part."""
    key = tuple(sorted(tuple(sorted(a for a in part if a)) for part in parts))
    return fill(key)


@lru_cache(None)
def fill(key):
    if not key[-1]:
        return 1
    # Fix one labeled vertex. Its neighbors must be outside the last part.
    need = key[-1][-1]
    others = [(i, j) for i, group in enumerate(key[:-1]) for j in range(len(group))]
    result = 0
    for take in combinations(others, need):
        residual = [list(part) for part in key]
        residual[-1].pop()
        for i, j in take:
            residual[i][j] -= 1
        # Permuting the part labels or labels within a part does not affect
        # the number of completions. Each labeled neighbor choice counts.
        result += schedules(residual)
    return result


def labeled(n):
    """Separate saturated, one deficient part, and one isolated edge cases."""
    regular = [[2] * 4] * n
    full = schedules(regular)
    total = full
    for zeros in range(5):
        for ones in range(0, 5 - zeros, 2):
            if zeros + ones:
                weight = n * comb(4, zeros) * comb(4 - zeros, ones)
                part = [1] * ones + [2] * (4 - zeros - ones)
                total += weight * schedules([part] + regular[1:])
    # Deficient vertices in different parts must already be neighbors.
    # Both have degree one, so they form a single isolated edge.
    total += comb(n, 2) * 16 * schedules([[2] * 3] * 2 + regular[2:])
    return full, total


def graph(n, d, edges, maximal=False):
    width, size = 2*d, n*2*d
    require(1 <= n <= 32 and 1 <= d <= 31 and size <= 64 and width**n <= 20_000_000,
            "unsupported size")
    require(type(edges) is list, "expected an edge list")
    adj = [set() for _ in range(size)]
    for e in edges:
        require(type(e) is list and len(e) == 2 and all(type(x) is int for x in e), "bad edge")
        u, v = e
        require(0 <= u < v < size and u // width != v // width, "bad endpoints")
        require(u not in adj[v], "duplicate edge")
        adj[u].add(v)
        adj[v].add(u)
    require(all(len(row) <= d for row in adj), "degree limit")
    if maximal:
        deficient = [i for i in range(size) if len(adj[i]) < d]
        for i, j in combinations(deficient, 2):
            require(i // width == j // width or j in adj[i], "missing legal edge")
        require(len(deficient) < size, "no saturated vertex")
    return adj


def recount(n, d, adj):
    parts = [range(i, i + 2*d) for i in range(0, n*2*d, 2*d)]
    return sum(all(v not in adj[u] for u, v in combinations(choice, 2))
               for choice in product(*parts))


def canonical(n, adj):
    # Walk components from their ends first. A leftover component is a cycle.
    visited = set()
    components = []
    for start in sorted(range(len(adj)), key=lambda v: len(adj[v])):
        if start in visited:
            continue
        word, v = "", start
        while v is not None:
            word += str(v // 4)
            visited.add(v)
            v = next(iter(adj[v] - visited), None)
        components.append((len(adj[start]) == 2, word))
    return min(".".join(sorted(normal(cycle, word.translate(table))
                               for cycle, word in components)) for table in relabels(n))


@lru_cache(None)
def relabels(n):
    alphabet = "0123"[:n]
    return [str.maketrans(alphabet, "".join(p)) for p in permutations(alphabet)]


@lru_cache(65536)
def normal(cycle, word):
    if not cycle:
        return "P" + min(word, word[::-1])
    return "C" + min(x[i:] + x[:i] for x in (word, word[::-1]) for i in range(len(x)))


def automorphisms(adj):
    """Count vertex bijections respecting adjacency and equality of parts."""
    # In a partial isomorphism, retain an ordering with as many prior incident
    # edges as possible. Preserve both edges and nonedges on each extension.
    order = []
    unseen = set(range(len(adj)))
    while unseen:
        u = max(unseen, key=lambda v: (len(adj[v] - unseen), len(adj[v])))
        unseen.remove(u)
        order.append(u)
    prior = [[j for j in range(i) if order[j] in adj[u]] for i, u in enumerate(order)]
    parts = [-1] * (len(adj)//4)
    image = []
    used = set()
    choices = [[j for j in order if len(adj[j]) == len(adj[u])] for u in order]

    def visit(i):
        if i == len(order):
            return 1
        part = order[i] // 4
        previous = parts[part]
        links = prior[i]
        targets = adj[image[links[0]]] if links else choices[i]
        num = 0
        for v in targets:
            p = v // 4
            if v in used or len(adj[v]) != len(adj[order[i]]):
                continue
            if (previous != -1 and p != previous) or (previous == -1 and p in parts):
                continue
            if len(adj[v] & used) != len(links) or (len(links) == 2 and image[links[1]] not in adj[v]):
                continue
            parts[part] = p
            image.append(v)
            used.add(v)
            num += visit(i+1)
            used.remove(v)
            image.pop()
            parts[part] = previous
        return num

    return visit(0)


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "duplicate JSON field")
    return dict(pairs)


def census(n, lines):
    require(n in (2, 3, 4), "unsupported number of parts")
    group = factorial(n) * factorial(4)**n
    full, total = labeled(n)
    sums = Counter()
    seen = set()
    mass = regular_mass = 0
    for i, line in enumerate(lines, 1):
        try:
            row = json.loads(line, object_pairs_hook=unique)
            require(type(row) is dict and set(row) == {"canon", "edges", "aut", "it"}, "schema")
            adj = graph(n, 2, row["edges"], maximal=True)
            key = canonical(n, adj)
            require(row["canon"] == key and key not in seen, "canonical name or duplicate class")
            seen.add(key)
            k = recount(n, 2, adj)
            require(type(row["it"]) is int and k == row["it"], "wrong count")
            aut = automorphisms(adj)
            require(type(row["aut"]) is int and aut == row["aut"] and aut > 0
                    and group % aut == 0, "wrong automorphism order")
            mass += group // aut
            if all(len(x) == 2 for x in adj):
                regular_mass += group // aut
            sums[k] += 1
        except ValueError as exc:
            raise ValueError(f"line {i} ({exc})") from exc
    require(seen, "empty census")
    require((regular_mass, mass) == (full, total), "labeled mass mismatch")
    values = sorted(sums)
    return dict(checked=len(seen), n=n, d=2, min_it=values[0],
                second_it=values[1] if len(values)>1 else None,
                extremal=sums[values[0]], histogram=dict(sums), labeled=mass,
                regular=regular_mass, verdict="PASS", failures=[])


def check_one(n, d, path, result):
    edges = [sorted(map(int, line.split())) for line in path.read_text().splitlines() if line.strip()]
    expected = recount(n, d, graph(n, d, edges))
    row = json.loads(result.read_bytes(), object_pairs_hook=unique)
    require(type(row) is dict and set(row) == {"it"} and type(row["it"]) is int
            and row["it"] == expected, "count mismatch")
    return dict(checked=1, it=expected, verdict="PASS", failures=[])


def kat():
    require(labeled(2)[0] == 90 and labeled(3)[0] == 804168, "regular DP check")
    for n, d in [(2,1), (3,1), (4,1), (2,2), (3,2), (4,2), (5,2),
                 (3,3), (4,3), (2,4), (3,4)]:
        edges = [sorted((i*2*d+d+x, ((i+1) % n)*2*d+y))
                 for i in range(n) for x in range(d) for y in range(d)]
        require(recount(n, d, graph(n, d, edges, True)) == 2*d**n, "ring recount")
        require(recount(n, d, graph(n, d, [])) == (2*d)**n, "empty recount")
    pairs = [((0,1),(6,7)), ((2,5),(10,13)), ((3,4),(11,12)), ((8,9),(14,15))]
    edges = [[u,v] for a,b in pairs for u in a for v in b]
    require(recount(4, 2, graph(4, 2, edges, True)) == 50, "four-block recount")


def main():
    try:
        kat()
        if len(sys.argv) == 3:
            with Path(sys.argv[2]).open(encoding="utf-8") as lines:
                report = census(int(sys.argv[1]), lines)
        elif len(sys.argv) == 6 and sys.argv[1] == "--count":
            report = check_one(int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4]), Path(sys.argv[5]))
        else:
            raise ValueError("expected N CENSUS or --count N D EDGES RESULT")
        print(json.dumps(report, sort_keys=True))
        return 0
    except (OSError, ValueError) as exc:
        print(json.dumps(dict(verdict="FAIL", failures=[str(exc)])), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
