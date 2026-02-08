import tarfile,os,sys,gzip,time,pickle,re
from search import find_subseq
# from ttdscw3.code.search import *

def load_index():
    # reads index from file
    filename = sys.argv[1]
    f = open(filename, 'rb')
    (proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map) = pickle.load(f)
    f.close()
    return (proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map)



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

        # grouping parens (but NOT the parens inside a #k(...) — those are
        # consumed together with the proximity token below)
        if ch in ('(', ')'):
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

        # any other contiguous non-space, non-paren run -> operator or bare term    
        match = re.match(r'[^\s()#]+', query[i:])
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


class UnaryNot:
    """NOT <operand>"""
    def __init__(self, operand):
        self.operand = operand

    def __repr__(self):
        return f"NOT({self.operand!r})"


class BinOp:
    """<left> AND|OR <right>"""
    def __init__(self, op: str, left, right):
        self.op = op                # 'and' | 'or'
        self.left = left
        self.right = right

    def __repr__(self):
        return f"{self.op.upper()}({self.left!r}, {self.right!r})"



# Precedence (lowest → highest):
#   OR
#   AND
#   NOT          (unary, prefix)
#   ( … )       (grouping)
#   term / #k() (atoms)
#
# Grammar:
#   expr      → and_expr ( 'or'  and_expr )*
#   and_expr  → not_expr ( 'and' not_expr )*
#   not_expr  → 'not' not_expr | atom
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
        """OR level (lowest precedence binary op)."""
        # check there exists a higher precedence expression on the left first OR -> AND -> NOT
        left = self.and_expr()
        # check for existence(not out of bounds) and if it is an 'or' operator
        while self.peek() and self.peek().lower() == 'or':
            self.advance()                      # consume 'or'
            right = self.and_expr()
            left = BinOp('or', left, right)
        return left

    def and_expr(self):
        """AND level."""
        left = self.not_expr()
        while self.peek() and self.peek().lower() == 'and':
            self.advance()                      # consume 'and'
            right = self.not_expr()
            left = BinOp('and', left, right)
        return left

    def not_expr(self):
        """NOT (unary prefix)."""
        if self.peek() and self.peek().lower() == 'not':
            self.advance()                      # consume 'not'
            operand = self.not_expr()           # allows chained NOTs
            return UnaryNot(operand)
        return self.atom()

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

        # bare term (protein sequence, keyword, …)
        # reject stray operators in term position
        if token.lower() in ('and', 'or', 'not', ')'):
            raise SyntaxError(f"Unexpected operator/token in term position: '{token}'")

        self.advance()
        return Term(token)

def wildcard_to_regex(pattern: str) -> tuple[str, bool, bool]:
    """
    Wildcard grammar:
      ^  beginning of string
      $  end of string
      .  any character
      *  any string
    """
    pattern = pattern.strip()
    has_start = pattern.startswith('^')
    has_end = pattern.endswith('$')

    # ^ only allowed at beginning, $ only allowed at end
    if '^' in pattern[1:]:
        raise SyntaxError("'^' is only allowed at the beginning of a wildcard term")
    if '$' in pattern[:-1]:
        raise SyntaxError("'$' is only allowed at the end of a wildcard term")

    # Escape regex metacharacters EXCEPT special ones: ^ $ . *
    esc = re.escape(pattern)
    esc = esc.replace(r'\^', '^').replace(r'\$', '$').replace(r'\.', '.').replace(r'\*', '*')

    # Translate '*' (any string) into regex '.*'
    esc = esc.replace('*', '.*')

    return esc, has_start, has_end


# ---───────────────────────────────────────────── replace this later ──────────────────────────────────────────────
def doc_sequence(doc_id: int) -> str:
    """
    Returns the protein sequence string for a given doc_id.
    """
    entry = proteins_array[doc_id]

    if isinstance(entry, (tuple, list)) and len(entry) >= 2:
        return entry[1]
    return entry

def extract_literals(pattern: str) -> list[str]:
    """
    From wildcard pattern, extract literals (A-Z)
    Example: '^MK*TYPS$' -> ['MK', 'TYPS']
    """
    # Strip anchors so they don't appear in literals
    p = pattern.strip()
    if p.startswith('^'):
        p = p[1:]
    if p.endswith('$'):
        p = p[:-1]
    return re.findall(r'[A-Z]+', p)


def candidate_docs_for_literal(lit: str) -> set[int]:
    """
    Return doc_ids that contain literal lit somewhere.
    Uses fourgram_map primarily. For lit >= 4 this is strong pruning.
    """
    if len(lit) >= 4:
        four = lit[:4]
        pos_map = fourgram_map.get(four, {})

        candidates = set()

        for pos, docset in pos_map.items():
            # Verify that the whole literal matches at that position using index recursion
            if find_subseq(pos, lit):
                candidates |= docset

        return candidates

    # Weak pruning fallback for 1-3 char literals
    if len(lit) == 3:
        pos_map = trigram_map.get(lit, {})
    elif len(lit) == 2:
        pos_map = bigram_map.get(lit, {})
    elif len(lit) == 1:
        pos_map = unigram_map.get(lit, {})
    else:
        return set(range(len(proteins_array)))

    candidates = set()
    for _, docset in pos_map.items():
        candidates |= docset
    return candidates



def candidate_docs_for_pattern(pattern: str) -> set[int]:
    """
    Fast candidate pruning:
      - extract all literal chunks
      - use all chunks length>=4 if available
      - intersect candidate sets
      - start intersection from the smallest set to minimize work
    """
    lits = extract_literals(pattern)

    if not lits:
        return set(range(len(proteins_array)))

    # Prefer strong literals (>=4). else fall back to the single longest literal.
    strong = [x for x in lits if len(x) >= 4]
    if strong:
        chosen = strong
    else:
        chosen = [max(lits, key=len)]  # best we can do

    # Build candidate sets for each chosen literal
    cand_sets = []
    for lit in chosen:
        c = candidate_docs_for_literal(lit)
        cand_sets.append(c)
        if not c:   # early exit: no docs contain this chunk => no matches at all
            return set()

    # Intersect starting from the smallest set
    cand_sets.sort(key=len)
    candidates = cand_sets[0].copy()
    for s in cand_sets[1:]:
        candidates &= s
        if not candidates:
            return set()

    return candidates



def get_posting_wildcard(pattern: str):
    regex, has_start, has_end = wildcard_to_regex(pattern)
    compiled = re.compile(regex)

    posting = {}

    matches_empty = compiled.match("") is not None

    # use intersection-pruned candidates
    candidates = candidate_docs_for_pattern(pattern)

    for doc_id in candidates:
        seq = doc_sequence(doc_id)

        if has_start or has_end:
            m = compiled.search(seq)
            if m:
                posting[str(doc_id)] = [m.start()]
        else:
            if matches_empty:
                posting[str(doc_id)] = [0]
                continue
            overlap = re.compile(f"(?=({regex}))")
            hits = [m.start() for m in overlap.finditer(seq)]
            if hits:
                posting[str(doc_id)] = hits

    return posting



def is_wildcard_term(term: str) -> bool:
    return any(ch in term for ch in ['^', '$', '.', '*'])

# for testing purposes only: dummy implementation of get_posting
def get_posting(phrase):
    """
    input: term like 'ABCD' or '^MK.*TY$' etc
    output: posting list {docID: [pos...]}
    """
    if is_wildcard_term(phrase):
        return get_posting_wildcard(phrase)
    
    four = phrase[:4]
    pos_map = fourgram_map.get(four, {})
    posting = {}
    for pos in sorted(pos_map):
        pos_set = find_subseq(pos, phrase)
        if len(pos_set) > 0:
            posting[pos] = pos_set
    return posting


# utilizting merge algorthm for searching for searching for documents that contain term1 and term2, for efficient searching
# returns sorted list of document IDs that contain both terms
def merge_and(posting_1, posting_2):
    """input: posting_1 = {docID1: [pos1, pos2, ...]} etc..  
    output: result = {docID: [pos1, pos2, ...]} where docID contains both posting_1 and posting_2 
    
    positions are concatenated lists of positions from both terms for that docID
    """

    # get the keys (document IDs) from both term postings for comparison(no need for positions here)
    keys_a = sorted(posting_1.keys(), key=int)
    keys_b = sorted(posting_2.keys(), key=int)
    result = {}
    i, j = 0, 0

    while i < len(keys_a) and j < len(keys_b):

        if keys_a[i] == keys_b[j]:
            result[keys_a[i]] = posting_1[keys_a[i]] + posting_2[keys_b[j]]  # add to result if both terms found in same document
            i += 1
            j += 1
        elif keys_a[i] < keys_b[j]:
            i += 1
        else:
            j += 1
    return result

def merge_or(posting_1, posting_2):
    """"
    input: posting_1 = {docID1: [pos1, pos2, ...]} etc..  
    output: result = {docID: [pos1, pos2, ...]} where docID contains either posting_1 or posting_2 or both"""

    result = dict(posting_1)
    for doc, positions in posting_2.items():
        if doc in result:
            result[doc] += positions
        else:
            result[doc] = positions
    return result

# find documents that contain term1 but not term2 using set difference
# unused in final implementation but kept for reference
def merge_diff(posting_1, posting_2):
    """ input: posting_1 = {docID1: [pos1, pos2, ...]} etc..  
    output: result = {docID: [pos1, pos2, ...]} where docID contains posting_1 but NOT posting_2
    """
    keys_b = set(posting_2.keys())
    return {doc: pos for doc, pos in posting_1.items() if doc not in keys_b}


def proximity_search(posting_1, posting_2, k, ordered=False):
    """ input: posting_1 = {docID1: [pos1, pos2, ...]} etc..  
    output: result = {docID: [pos1, pos2, ...]} where docID contains all matched positions within k distance
    ordered: if True, word2 must appear within k positions after word1
    unordered: if False, word2 can appear within k positions before or after word1(absolute position difference)
    """

    # faster than using the AND function because we dont need the full position lists for all documents
    # contains docIDs that contain both terms
    common_docs = posting_1.keys() & posting_2.keys()

    hits = {}
    for d in common_docs:
        # get position lists for both terms in this document
        A = posting_1.get(d, [])
        B = posting_2.get(d, [])
        
        i = j = 0
        found = False
        if not ordered:
            # unordered proximity search, dont care about order of words 
            while i < len(A) and j < len(B):
                if abs(A[i] - B[j]) <= k:
                    # if we find it within the ditance k, we stop searching this document and add it to hits
                    found = True
                    break
                if A[i] < B[j]:
                    i += 1
                else:
                    j += 1
        else:
            # Ordered proximity: word2 must appear within k positions after word1
            while i < len(A) and j < len(B):
                diff = B[j] - A[i]
                if 0 <= diff <= k:
                    found = True
                    break
                if A[i] <= B[j]:
                    i += 1
                else:
                    j += 1
        if found:
            hits[d] = A + B  # concatenate position lists for both terms

    return hits

def evaluate(node, all_doc_ids):
    """ Recursively evaluates the AST node and returns the posting list (dict) for that node."""
    print(f"Evaluating node: {node!r}")

    # first we check if it is a leaf node (term/proximity)
    # if so we get its posting list directly
    if isinstance(node, Term):
        value = node.value

    # proximity token: #k(term1 term2)
        if value.startswith('#'):
            match = re.match(r'#(\d+)\((\S+)\s+(\S+)\)', value)
            if not match:
                raise SyntaxError(f"Malformed proximity token: {value}")
            k = int(match.group(1))
            term1 = match.group(2)
            term2 = match.group(3)
            # look up each term's postings, hand both dicts to proximity_search
            postings_1 = get_posting(term1)
            postings_2 = get_posting(term2)
            
            # could make ordered a different option that can be changed by user(later)
            return proximity_search(postings_1, postings_2, k, ordered=False)

        # bare protein sequence — return its postings dict directly
        return get_posting(value)
    
    # NOT node
    elif isinstance(node, UnaryNot):
        # if a NOT node is encountered, first we evaluate the operand inside the NOT to get its posting list
        # then we compute the set difference between all_doc_ids and the operand's posting list to get the documents that do NOT contain the term
        evaluated_operand = evaluate(node.operand, all_doc_ids)

        # we leave the positions list empty as we only care about document IDs here(cant really use positions for NOT)
        return {str(doc): [] for doc in all_doc_ids if str(doc) not in evaluated_operand}

    # if it is a binary operator node (AND/OR)
    elif isinstance(node, BinOp):
        postings_1 = evaluate(node.left, all_doc_ids)
        postings_2 = evaluate(node.right, all_doc_ids)

        if node.op == 'and':
            return merge_and(postings_1, postings_2)
        elif node.op == 'or':
            return merge_or(postings_1, postings_2)
        else:
            raise ValueError(f"Unsupported AST node type: {type(node)}")
        
    raise TypeError(f"Unrecognised AST node type: {type(node)}")


def parser(query, all_docs_ids):
    tokens = tokenize(query)
    tree = Parser(tokens).parse()
    return evaluate(tree, all_docs_ids)

(proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map) = load_index()
all_doc_ids = set(range(len(proteins_array)))
elapsed_time = -time.perf_counter()
result_postings = parser('ILEILE AND NOT ABCD OR NOT XYZ AND #10(XY GH) ', all_doc_ids)
result_postings = parser('^MK*TYPS$ AND NOT ABCD', all_doc_ids)
result_postings = parser('MK.NPY OR FG*LAG', all_doc_ids)

result_postings = parser('MKNPY AND FGFLAG AND TYPS', all_doc_ids)
print(result_postings)

elapsed_time += time.perf_counter()
print(f"Query executed in {elapsed_time:.6f} seconds")
# for doc_id, positions in result_postings.items():
    # print(f"Doc ID: {proteins_array[doc_id][0]}, Positions: {positions}")
