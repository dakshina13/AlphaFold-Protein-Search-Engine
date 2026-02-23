import tarfile,os,sys,gzip,time,pickle,re
import protein_search
from array import array
from concurrent.futures import ThreadPoolExecutor

INDEX_PATH = r"C:\\Users\\Sh\\OneDrive\\Desktop\\TTDS CW3\\protein_data\\new_index"


def tokenize(query: str) -> list[str]:
    """"Tokenizes input string into list of tokens:
    Tokens can be:
    - operator -> AND, OR, NOT
    - parenthesis for ordering
    - proximity #num(term1 term1)
    - terms (protein sequences, keywords, etc)

    Input: query string
    Output: list of tokens"""
    tokens = []
    i = 0
    while i < len(query):
        ch = query[i]

        # skip whitespace
        if ch.isspace():
            i += 1
            continue

        # grouping parens and boolean operators (but NOT the parens inside a #k(...) — those are
        # consumed together with the proximity token below)
        if ch in ('(', ')', '&', '|', '!'):
            tokens.append(ch)
            i += 1
            continue

        # proximity token:  #<digits>(<term1> <term2>)
        if ch == '#':
            match = re.match(r'#(\d+)\(([^)]+)\)', query[i:])
            if match:
                tokens.append(match.group(0))   # e.g. '#10(CDE AJE)'
                i += match.end()
                continue
            else:
                raise SyntaxError(f"Malformed proximity token at position {i}: {query[i:]}")

        # any other contiguous non-space, non-paren, non-operator run -> bare term
        match = re.match(r'[^\s()#&|!]+', query[i:])
        if match:
            tokens.append(match.group(0))
            i += match.end()
            continue

        raise SyntaxError(f"Unexpected character at position {i}: '{ch}'")

    return tokens


class Term:
    """Leaf node — a bare protein sequence or proximity expression."""
    def __init__(self, value: str):
        self.value = value          # e.g. 'ABCD' or '#10(CDE AJE)'

    def __repr__(self):
        return f"Term({self.value!r})"


class BinOp:
    """<left> AND|OR|AND_NOT <right>"""
    def __init__(self, op: str, left, right):
        self.op = op                # 'and' | 'or' | 'and_not'
        self.left = left
        self.right = right

    def __repr__(self):
        return f"{self.op.upper()}({self.left!r}, {self.right!r})"


# Precedence (lowest → highest):
#   |  (OR)
#   &  (AND) / !  (AND NOT)
#   ( … )           (grouping)
#   term / #k()     (atoms)
#
# Grammar:
#   expr      → and_expr ( '|' and_expr )*
#   and_expr  → atom ( ('&' | '!' | ε) atom )*   ← '!' = AND NOT, juxtaposition = implicit AND
#   atom      → '(' expr ')' | TERM | PROXIMITY

class Parser:
    def __init__(self, tokens: list[str]):
        self.tokens = tokens
        self.pos = 0                # current position in token list

    # ── helpers ──────────────────────────────
    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def advance(self) -> str:
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def expect(self, value: str):
        token = self.advance()
        if token.lower() != value.lower():
            raise SyntaxError(f"Expected '{value}', got '{token}'")
        return token

    # ── grammar rules ────────────────────────
    def parse(self):
        """Entry point — parses the full expression and checks nothing is left."""
        tree = self.expr()
        if self.pos != len(self.tokens):
            raise SyntaxError(f"Unexpected token after expression: '{self.peek()}'")
        return tree

    def expr(self):
        """| (OR) level — lowest precedence binary op."""
        left = self.and_expr()
        while self.peek() and self.peek() == '|':
            self.advance()                      # consume '|'
            right = self.and_expr()
            left = BinOp('or', left, right)
        return left

    def and_expr(self):
        """& (AND) / ! (AND NOT) level. Juxtaposed atoms are implicit AND."""
        left = self.atom()
        while True:
            t = self.peek()
            if t is None or t == ')' or t == '|':
                break
            if t == '&':
                self.advance()                  # consume '&'
                right = self.atom()
                op = 'and'
            elif t == '!':
                self.advance()                  # consume '!'
                right = self.atom()
                op = 'and_not'
            else:
                # implicit AND: juxtaposed term, proximity, or '('
                right = self.atom()
                op = 'and'
            left = BinOp(op, left, right)
        return left

    def atom(self):
        """Grouping parens, proximity tokens, or bare terms."""
        token = self.peek()
        if token is None:
            raise SyntaxError("Unexpected end of query")

        # grouped sub-expression
        if token == '(':
            self.advance()                      # consume '('
            node = self.expr()                  # recurse for full precedence
            self.expect(')')                    # consume ')'
            return node

        # proximity token already captured as one unit by tokenizer
        if token.startswith('#'):
            self.advance()
            return Term(token)

        # reject stray operators in term position
        if token in ('&', '|', '!', ')'):
            raise SyntaxError(f"Unexpected operator in term position: '{token}'")

        self.advance()
        return Term(token)


# utilizing merge algorithm for documents containing both terms
# returns sorted list of document IDs that contain both terms
def merge_and(term1, term2):
    i = j = 0
    la, lb = len(term1), len(term2)
    out = []

    while i < la and j < lb:
        av = term1[i]
        bv = term2[j]
        if av == bv:
            out.append(av)
            i += 1
            j += 1
        elif av < bv:
            i += 1
        else:
            j += 1

    return out


def merge_or(term1, term2):
    i = j = 0
    la, lb = len(term1), len(term2)
    out = []

    while i < la and j < lb:
        av = term1[i]
        bv = term2[j]
        if av == bv:
            out.append(av)
            i += 1
            j += 1
        elif av < bv:
            out.append(av)
            i += 1
        else:
            out.append(bv)
            j += 1

    if i < la: out.extend(term1[i:])
    if j < lb: out.extend(term2[j:])
    return out


def merge_and_not(term1, term2):
    """Return docs in term1 that are NOT in term2 (both sorted lists)."""
    i = j = 0
    la, lb = len(term1), len(term2)
    out = []

    while i < la and j < lb:
        av = term1[i]
        bv = term2[j]
        if av == bv:
            i += 1
            j += 1
        elif av < bv:
            out.append(av)
            i += 1
        else:
            j += 1

    if i < la:
        out.extend(term1[i:])
    return out


def expand_proximity_to_wildcards(term1: str, term2: str, k: int) -> list[str]:
    """
    Expand #k(term1 term2) into all non-overlapping wildcard patterns whose
    gap size j (characters between the two terms) ranges from 0 to k:
      term1 + '.'*j + term2   for j in 0..k  (term1 before term2)
      term2 + '.'*j + term1   for j in 0..k  (term2 before term1)
    Duplicates are removed (e.g. when term1 == term2).
    """
    patterns = []
    for j in range(k + 1):
        patterns.append(term1 + '.' * j + term2)
    for j in range(k + 1):
        patterns.append(term2 + '.' * j + term1)
    return list(dict.fromkeys(patterns))  # deduplicate, preserve order


def proximity_via_wildcards(term1: str, term2: str, k: int, limit=None) -> list:
    """
    Evaluate #k(term1 term2) by:
      1. Expanding into 2*(k+1) wildcard patterns (all gap sizes 0..k, both orderings).
      2. Querying each pattern concurrently via the Rust engine.
      3. OR-ing (union) all result sets.
    """
    patterns = expand_proximity_to_wildcards(term1, term2, k)

    with ThreadPoolExecutor() as ex:
        results = list(ex.map(lambda p: protein_search.search(INDEX_PATH, p, limit=limit), patterns))

    combined: set[int] = set()
    for r in results:
        combined.update(r)
    return sorted(combined)


def evaluate(node, limit=None):
    """Recursively evaluates the AST node and returns a sorted list of matching doc IDs."""

    if isinstance(node, Term):
        value = node.value

        # proximity token: #k(term1 term2)
        # Expanded to wildcard: term1{'.'*k}term2 OR term2{'.'*k}term1
        if value.startswith('#'):
            match = re.match(r'#(\d+)\((\S+)[\s,]+(\S+)\)', value)
            if not match:
                raise SyntaxError(f"Malformed proximity token: {value}")
            k = int(match.group(1))
            term1 = match.group(2)
            term2 = match.group(3)
            return proximity_via_wildcards(term1, term2, k, limit=limit)

        # bare protein sequence
        return protein_search.search(INDEX_PATH, value, limit=limit)

    elif isinstance(node, BinOp):
        with ThreadPoolExecutor(max_workers=2) as ex:
            # parallel evaluation of left and right subtrees to utilize multiple CPU cores for potentially expensive operations
            f_left  = ex.submit(evaluate, node.left, limit=limit)
            f_right = ex.submit(evaluate, node.right, limit=limit)
            postings_1 = f_left.result()
            postings_2 = f_right.result()

        if node.op == 'and_not':
            return merge_and_not(postings_1, postings_2)
        elif node.op == 'and':
            return merge_and(postings_1, postings_2)
        elif node.op == 'or':
            return merge_or(postings_1, postings_2)
        else:
            raise ValueError(f"Unknown op: {node.op!r}")

    raise TypeError(f"Unrecognised AST node type: {type(node)}")


def insert_implicit_and(tokens: list[str]) -> list[str]:
    """Insert & between two adjacent tokens that are both terms/groups."""
    result = []
    ops = {'&', '|', '!'}
    for i, tok in enumerate(tokens):
        result.append(tok)
        if i + 1 < len(tokens):
            nxt = tokens[i + 1]
            if tok not in ops and tok != '(' \
               and nxt not in ops and nxt != ')':
                result.append('&')
    return result


def evaluate_boolean(query, limit=None):
    tokens = insert_implicit_and(tokenize(query))
    tree = Parser(tokens).parse()
    return evaluate(tree, limit=limit)


if __name__ == '__main__':
    tests = [
        # ── basic terms ───────────────────────────────────────────────────────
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
        ("AND NOT (!)",                 "MK ! AL"),

        # ── parallelisation stress ────────────────────────────────────────────
        ("same term OR itself",         "M | M"),        # both subtrees run in parallel, result == M
        ("same term AND itself",        "M & M"),        # result should equal single M

        # ── proximity ─────────────────────────────────────────────────────────
        ("proximity k=2",               "#2(MK AL)"),
        ("proximity k=10",              "#10(MK AL)"),
        ("proximity same term",         "#3(MK MK)"),    # deduplication in expand_proximity
        ("proximity very large k",      "#30(MK AL)"),   # 62 patterns, stresses thread pool

        # ── nesting & parentheses ─────────────────────────────────────────────
        ("parenthesised OR then AND",   "(MK | AL) & GP"),
        ("de-composed to check correctness parenthesised OR then AND",   "MK & GP | AL & GP"),
        ("deeply nested",               "((MK | AL) & (GP | ST)) & VK"),
        ("implicit AND with parens",    "MK (AL | GP) ST"),
        ("complex mixed",               "((MK | AL) ! GP) | (ST & VK)"),

        # ── adversarial / edge cases ──────────────────────────────────────────
        ("empty query",                 ""),             # expect SyntaxError
        ("mismatched paren",            "(MK & AL"),     # expect SyntaxError
        ("stray operator",              "| MK"),         # expect SyntaxError
        ("operator as only token",      "&"),            # expect SyntaxError
    ]

    print(f"{'TIME':>8}  {'RESULTS':>10}  LABEL  (query)")
    print("-" * 72)
    for label, query in tests:
        try:
            t = -time.perf_counter()
            result = evaluate_boolean(query)
            t += time.perf_counter()
            print(f"{t:7.3f}s  {len(result):>10}  {label}  ({query!r})")
        except Exception as e:
            print(f"{'ERROR':>8}  {'':>10}  {label}  ({query!r})  ->  {type(e).__name__}: {e}")
