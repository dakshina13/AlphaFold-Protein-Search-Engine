import tarfile,os,sys,gzip,time,pickle,re

# from ttdscw3.code.search import *

def load_index():
    # reads index from file
    filename = sys.argv[1]
    f = open(filename, 'rb')
    (proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map) = pickle.load(f)
    f.close()
    return (proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map)


# ------------------------------ BOOLEAN SEARCH ------------------------------

# Assume there is a function that can that looks up a sequence of characters of any length and 
# returns the set of protein IDs that contain that sequence at the specified position
import re


# ─────────────────────────────────────────────
# STEP 1 — TOKENIZER
# ─────────────────────────────────────────────
# Splits raw query string into a flat list of tokens.
# Handles:
#   • Parenthesised groups          → '(' and ')' as separate tokens
#   • Proximity syntax              → '#10(CDE AJE)' kept as one token
#   • Boolean operators             → 'and', 'or', 'not' (case-insensitive)
#   • Bare terms                    → 'ABCD', 'CD', 'RAD', …
# ─────────────────────────────────────────────
def tokenize(query: str) -> list[str]:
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


# ─────────────────────────────────────────────
# STEP 2 — AST NODE TYPES
# ─────────────────────────────────────────────
# We build a small tree so that the evaluation order is unambiguous.
# ─────────────────────────────────────────────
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


# ─────────────────────────────────────────────
# STEP 3 — RECURSIVE-DESCENT PARSER  (operator precedence)
# ─────────────────────────────────────────────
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
# ─────────────────────────────────────────────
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
        left = self.and_expr()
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



# ─────────────────────────────────────────────
# QUICK SMOKE TESTS
# ─────────────────────────────────────────────
if __name__ == "__main__":
    tests = [
        # basic cases
        "ABCD",
        "ABCD and CD",
        "ABCD or CD",
        "not ABCD",

        # your target query (no outer parens)
        "ABCD and CD and not RAD or #10(CDE AJE)",

        # with explicit grouping
        "(ABCD and CD) and not RAD or #10(CDE AJE)",

        # nested groups
        "(ABCD and (CD or RAD)) and not #5(X Y)",

        # chained NOTs
        "not not ABCD",

        # multiple proximity
        "#3(A B) and #7(C D) or not RAD",
    ]

    for q in tests:
        print(f"\n── Query: {q}")
        try:
            tree = parse_query(q)
            print("  AST :", tree)
        except SyntaxError as e:
            print("  ERROR:", e)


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
def merge_diff(posting_1, posting_2):
    """ input: posting_1 = {docID1: [pos1, pos2, ...]} etc..  
    output: result = {docID: [pos1, pos2, ...]} where docID contains posting_1 but NOT posting_2
    """
    keys_b = set(posting_2.keys())
    return {doc: pos for doc, pos in posting_1.items() if doc not in keys_b}


def proximity_search(posting_1, posting_2, k, ordered=False):
    # call to and function to get documents that contain both term1 and term2 to speed up processing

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

    return sorted([int(x) for x in hits], key=int)

def parser(query):

    tokens = tokenize(query)
    print("Tokens:", tokens)
    tree = Parser(tokens).parse()
    
    # split by space, but keep quoted phrases together
    # Match in this order:
    # match string with double quote or string with #number(parentheses) or non-space string
    pattern = r'"[^"]+"|#\d+\([^)]*\)|\S+'
    tokens = re.findall(pattern, query)
    tokens = [t.strip('"') for t in tokens]

    postings = []
        
    operator = None
    not_direction = None

    for i, token in enumerate(tokens):
        if token.startswith("#"):
            # proximity search
            match = re.match(r"#(\d+)\(([^,]+),\s*([^)]+)\)", token)
            if match:
                # matching for #k(term1, term2) where k is the proximity distance, and term1 and term2 are the two search terms
                k = int(match.group(1))
                term1 = match.group(2)
                term2 = match.group(3)

                word_posting = proximity_search(term1, term2, k, inverted_index, ordered=False, stem=stem)
                postings.append(word_posting)


        elif " " in token:
            # phrase search
            terms = token.split()
            if len(terms) == 2:
                word_posting = phrase_search(terms[0], terms[1], inverted_index,  stem=stem)
                postings.append(word_posting)

        elif token.lower() in ("and", "or"):
            # boolean search
            operator = token.lower()
            
        elif token.lower() == "not":
            # boolean search with NOT operator
            not_direction = "left" if i == 0 else "right"
        else:
            # single term
            word_posting = lookup_term(token, inverted_index, stem=stem)
            postings.append(word_posting)
    
    if len(postings) == 1:
        # case 1: single term/phrase/proximity
        return postings[0]
    
    elif len(postings) == 2 and operator:
        # case 2: two terms/phrases/proximities with one operator (and/or/not)
        if operator == "and" and not_direction == "left":
            return merge_diff(postings[1], postings[0])
        elif operator == "and" and not_direction == "right":
            return merge_diff(postings[0], postings[1])
        elif operator == "and":
            return merge_and(postings[0], postings[1])
        elif operator == "or":
            return merge_or(postings[0], postings[1])
        else:
            raise ValueError("Unsupported operator or query format.")
    return 