import os, sys, re, time
import protein_search

from ..code.constants import INDEX_PATH

def clean_query(query: str) -> str:
    """Remove all characters except letters, parentheses, and boolean operators."""
    CLEAN_RE = re.compile(r'[^A-Za-z()#&|~]+')
    return CLEAN_RE.sub('', query)

def boolean_query(query: str, limit: int | None = None):
    """Pass query directly to Rust. Rust handles all parsing and error reporting."""
    query = clean_query(query)
    return list(protein_search.search(INDEX_PATH, query, limit))

def rank_query(query: str, limit: int ):
    """
    Evaluate a boolean query and return ranked results.
    """
    query = clean_query(query)
    return list(protein_search.search_ranked(INDEX_PATH, query, limit))


if __name__ == '__main__':
    boolean_tests = [
        # ── basic terms ───────────────────────────────────────────────────────
        ("Arabic term/s",                 "السلام عليكم"),         # test unicode handling
        ("Limiting M", ""),
        ("empty query",                 ""),             # expect error
        ("single char (common)",        "M"),            # Met, very common start residue
        ("two char term",               "MK"),           # Met-Lys
        ("four char term",              "ACDE"),         # Ala-Cys-Asp-Glu
        ("term that does not exist",    "WWWWWWWW"),     # 8x Trp in a row, expect 0

        # ── wildcards ─────────────────────────────────────────────────────────
        ("wildcard prefix anchor",      "^MK*"),         # sequences starting with MK
        ("wildcard suffix anchor",      "*ACDE$"),       # sequences ending with ACDE
        ("wildcard any-char (.)",       "M.K"),          # M, any residue, K
        ("wildcard mid-sequence",       "MK*AL"),        # MK followed anywhere by AL

        # ── implicit AND (juxtaposition) ──────────────────────────────────────
        ("implicit AND two terms",      "MK AL"),
        ("implicit AND three terms",    "MK AL GP"),
        ("implicit AND five terms",     "MK AL GP ST VK"),

        # ── explicit boolean operators ────────────────────────────────────────
        ("explicit AND (&)",            "MK & AL"),
        ("OR (|)",                      "MK | AL"),
        ("AND NOT (~)",                 "MK ~ AL"),

        # ── same-term stress ──────────────────────────────────────────────────
        ("same term OR itself",         "M | M"),        # result == M
        ("same term AND itself",        "M & M"),        # result == M

        # ── proximity ─────────────────────────────────────────────────────────
        ("proximity k=2",               "#2(MK AL)"),
        ("proximity k=10",              "#10(MK AL)"),
        ("proximity same term",         "#3(MK MK)"),    # deduplication in expand
        ("proximity very large k",      "#30(MK AL)"),   # 62 patterns

        # ── nesting & parentheses ─────────────────────────────────────────────
        ("parenthesised OR then AND",   "(MK | AL) & GP"),
        ("decomposed equivalent",       "MK & GP | AL & GP"),
        ("deeply nested",               "((MK | AL) & (GP | ST)) & VK"),
        ("implicit AND with parens",    "MK (AL | GP) ST"),
        ("complex mixed",               "((MK | AL) ~ GP) | (ST & VK)"),

        # ── adversarial / edge cases ──────────────────────────────────────────
        ("empty query",                 ""),             # expect error
        ("mismatched paren",            "(MK & AL"),     # expect error
        ("stray operator",              "| MK"),         # expect error
        ("operator as only token",      "&"),            # expect error
        ("Malformed query",             "(( AND AND)"),     
    ]


    print(f"{'TIME':>8}  {'RESULTS':>10}  LABEL  (query)")
    print("-" * 72)
    for label, query in boolean_tests:
        try:
            t = -time.perf_counter()
            result = boolean_query(query, limit=100)
            t += time.perf_counter()
            print(f"{t:7.3f}s  {len(result):>10}  {label}  ({query!r})")
        except Exception as e:
            print(f"{'ERROR':>8}  {'':>10}  {label}  ({query!r})  ->  {type(e).__name__}: {e}")
