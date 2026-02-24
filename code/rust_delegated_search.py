import os, sys, re, time
import protein_search

INDEX_PATH = r"C:\\Users\\Sh\\OneDrive\\Desktop\\TTDS CW3\\protein_data\\new_index"


def tokenize(query):
    """Tokenize a query string into a list of tokens.

    Operators:  &  (AND)   |  (OR)   ~  (AND NOT)
    Grouping:   (  )
    Proximity:  #k(term1 term2)
    Terms:      any run of characters not in the above set
    """
    tokens = []
    i = 0
    while i < len(query):
        ch = query[i]

        if ch.isspace():
            i += 1
            continue

        # single-character operators and grouping
        if ch in ('(', ')', '&', '|', '~'):
            tokens.append(ch)
            i += 1
            continue

        # proximity token:  #<digits>(<term1> <term2>)
        if ch == '#':
            match = re.match(r'#(\d+)\(([^)]+)\)', query[i:])
            if match:
                tokens.append(match.group(0))
                i += match.end()
                continue
            else:
                raise SyntaxError(f"Malformed proximity token at position {i}: {query[i:]}")

        # bare term
        match = re.match(r'[^\s()#&|~]+', query[i:])
        if match:
            tokens.append(match.group(0))
            i += match.end()
            continue

        raise SyntaxError(f"Unexpected character at position {i}: '{ch}'")

    return tokens


def insert_implicit_and(tokens):
    """Insert & between two adjacent tokens that are both terms/groups."""
    result = []
    ops = {'&', '|', '~'}
    for i, tok in enumerate(tokens):
        result.append(tok)
        if i + 1 < len(tokens):
            nxt = tokens[i + 1]
            if tok not in ops and tok != '(' \
               and nxt not in ops and nxt != ')':
                result.append('&')
    return result


def proximity_to_query_string(term1, term2, k) :
    """
    Expand #k(term1 term2) into a parenthesised OR of wildcard patterns
    that Rust can evaluate natively:
      (term1 term2 | term1.term2 | ... | term2 term1 | term2.term1 | ...)
    Gap size j (characters between terms) ranges from 0 to k, both orderings.
    Duplicates removed (e.g. when term1 == term2).
    """
    patterns = []
    for j in range(k + 1):
        patterns.append(term1 + '.' * j + term2)
    for j in range(k + 1):
        patterns.append(term2 + '.' * j + term1)
    unique = list(dict.fromkeys(patterns))
    return '(' + ' | '.join(unique) + ')'


def preprocess_query(query):
    """
    Transform a query into a Rust-compatible boolean query string:
      - Inserts & between juxtaposed terms (implicit AND)
      - Expands #k(A B) proximity tokens into (A B | A.B | ...) OR patterns
      - & | ~ ( ) pass through unchanged to Rust's boolean parser
    """
    tokens = insert_implicit_and(tokenize(query))
    result = []
    for tok in tokens:
        if tok.startswith('#'):
            match = re.match(r'#(\d+)\((\S+)[\s,]+(\S+)\)', tok)
            if not match:
                raise SyntaxError(f"Malformed proximity token: {tok}")
            k = int(match.group(1))
            term1, term2 = match.group(2), match.group(3)
            result.append(proximity_to_query_string(term1, term2, k))
        else:
            result.append(tok)
    return ' '.join(result)


def boolean_query(query: str, limit: int):
    """
    Evaluate a boolean query against the protein index.
    Python handles: implicit AND insertion, proximity expansion.
    Rust handles:   wildcard matching, & | ~ boolean merging.
    """
    preprocessed = preprocess_query(query)
    return list(protein_search.search(INDEX_PATH, preprocessed, limit))

def rank_query(query: str, limit: int ):
    """
    Evaluate a boolean query and return ranked results.
    """
    preprocessed = preprocess_query(query)
    return list(protein_search.search_ranked(INDEX_PATH, preprocessed, limit))


if __name__ == '__main__':
    print(rank_query("MVK & LL$", 10))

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
