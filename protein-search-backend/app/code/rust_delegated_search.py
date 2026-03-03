import protein_search
import os, re, time
from os import path
from datetime import datetime
from ..code.filtering import get_species_bounds, get_taxid_bounds
from ..code.constants import MAPS_PATH, INDEX_PATH, MAX_PROTEINS, show_results, YELLOW, RESET
from ..code.maps import get_protein_info_from_ids

NAME_TO_TAXID_FILE = path.join(MAPS_PATH, "map_name_to_taxid.csv")
TAXID_FILE = path.join(MAPS_PATH, "map_taxid.bin")
INFTY = 2147483647

def check_index(root: str) -> bool:
    print(f"Looking for index files in \"{path.abspath(root)}\"...")
    files = sorted(os.listdir(root))
    expected_standalone = ['proteins.tsv', 'seq_offsets.bin', 'sequences.txt']
    expected_ngram = ['.data', '.offsets', '.skips', '.starts']

    missing_files = [fname for fname in expected_standalone if fname not in files]

    for fname in expected_ngram:
        for ngram in ['unigram', 'bigram', 'trigram', 'fourgram']:
            if ngram + fname not in files:
                missing_files.append(ngram + fname)

    if len(missing_files) == 0:
        print("All index files located.")
        return True
    else:
        print(f"Error: Missing {len(missing_files)} files:")
        for fname in missing_files:
            print(f" • {fname}")
        return False


def search(query: str, min_len: int = 0, max_len: int = 50000, filter_str: str = "", limit = INFTY, do_ranked_search: bool = True) -> list:
    start_time: datetime = datetime.now()
    extra_limit = int(limit * 1.5 + 100)  # Fetch extra results to account for filtering, with a minimum buffer of 100
    query = clean_query(query)

    taxid_file_data: bytes | str = TAXID_FILE
    print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Parsing filter {filter_str}...")
    if len(filter_str) > 0:
        f = open(TAXID_FILE, "rb")
        taxid_file_data = f.read()
        f.close()
        try:
            taxid = int(filter_str)
            print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Filtering by TaxID {taxid}...")
            taxid_bounds = get_taxid_bounds(taxid, taxid_file_data)

        except ValueError:
            print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Filtering by Species name \"{filter_str}\"...")
            taxid_bounds = get_species_bounds(filter_str, NAME_TO_TAXID_FILE, taxid_file_data)

        if taxid_bounds is None:
            print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] No matching species found for filter \"{filter_str}\". Returning 0 results.")
            return []
        else:
            min_id, max_id = taxid_bounds
            print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Found filter bounds: [{min_id}, {max_id}]. Applying filter to search...")
    else:
        min_id, max_id = None, None

    print(f"[{start_time.strftime('%H:%M:%S.%f')}] Executing %s %s search for \"{query}\" with filter \"{filter_str}\", with len = [{min_len}, {max_len}]:"%("unlimited" if limit >= MAX_PROTEINS else f"{limit}-limited", "ranked" if do_ranked_search else "unranked"))
    if do_ranked_search:
        temp = rank_query(query, extra_limit, min_id, max_id, min_len, max_len)
        if len(filter_str) > 0:
            # reorder by prot_id for species filtering
            temp.sort(key=lambda x: x[0])

        result = [x[0] for x in temp]
        ranks = [x[1] for x in temp]

    else:
        result = boolean_query(query, extra_limit, min_id, max_id, min_len, max_len)
        ranks = [1.0 for _ in result]

    now = datetime.now()
    print(f"[{now.strftime('%H:%M:%S.%f')}] Query returned {len(result)} results in {YELLOW}{str(now - start_time)}{RESET}.")
    
    total_time = datetime.now() - start_time
    print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Search completed in {YELLOW}{total_time}{RESET} and yielded {len(result)} results.")
    
    #show_results(result)
    
    info = get_protein_info_from_ids(result[:limit], taxid_file_data, ranks)
    return info


def clean_query(query: str) -> str:
    """Remove all characters except letters, parentheses, and boolean operators."""
    CLEAN_RE = re.compile(r'[^A-Za-z()^$&|~\*\.]+')
    return CLEAN_RE.sub('', query)


def boolean_query(query: str, limit: int | None = None, min_id: int | None = None, max_id: int | None = None, min_len: int | None = None, max_len: int | None = None) -> list:
    """Pass query directly to Rust. Rust handles all parsing and error reporting."""
    return list(protein_searcher.search(query, limit, min_id, max_id, min_len, max_len))


def rank_query(query: str, limit: int, min_id: int | None = None, max_id: int | None = None, min_len: int | None = None, max_len: int | None = None) -> list:
    """
    Evaluate a boolean query and return ranked results.
    """
    return list(protein_searcher.search_ranked(query, limit, min_id, max_id, min_len, max_len))


# Load the index once (this maps the files into memory)
check_index(INDEX_PATH)
protein_searcher = protein_search.ProteinSearcher(INDEX_PATH)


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

    print(f"{MAPS_PATH} -> {os.listdir(MAPS_PATH)}")
    print(f"{INDEX_PATH} -> {os.listdir(INDEX_PATH)}")
    user_input = ""
    print("""
        Options:
        > set_filter <taxid|name>
        > set_min_len <min_len>
        > set_max_len <max_len>
        > set_limit <limit>
        > unset_filter
        > unset_min_len
        > unset_max_len
        > unset_limit
        > query <query>
        > rank <query>
        > exit
        """)

    is_ranked = False
    filter_enabled = False
    is_name: bool = False
    filter_name = ""
    min_len = 0
    max_len = INFTY
    limit = MAX_PROTEINS
    while user_input != "exit":
        user_input = input()
        split_input = user_input.split()
        match split_input[0]:
            case "exit":
                break

            case "set_filter":
                if len(split_input) < 2:
                    print("Error - correct use:\n> set_filter <taxid|name>")
                    continue

                try:
                    filter_name = int(split_input[1])
                    is_name = False
                    print(f"Set to filter only proteins in TaxID {filter_name}.\n")

                except:
                    filter_name = " ".join(split_input[1:])
                    is_name = True
                    print(f"Set to filter only proteins in species name \"{filter_name}\".\n")

                filter_enabled = True
                continue

            case "unset_filter":
                print(f"No longer filtering by %s {filter_name}%s.\n"%("species name \"" if is_name else "TaxID", "\"" if is_name else ""))
                filter_name = ""
                filter_enabled = False
                continue

            case "set_min_len":
                min_len = int(split_input[1])
                print(f"Displaying results with protein chain length in [{min_len}, {max_len}].\n")
                continue

            case "set_limit":
                limit = int(split_input[1])
                print(f"Limiting results to {limit} protein IDs.\n")
                continue

            case "unset_limit":
                limit = MAX_PROTEINS
                print(f"Returning unlimited results.\n")
                continue

            case "unset_min_len":
                min_len = 0
                print(f"Displaying results with protein chain length in [{min_len}, {max_len}].\n")
                continue

            case "set_max_len":
                max_len = int(split_input[1])
                print(f"Displaying results with protein chain length in [{min_len}, {max_len}].\n")
                continue

            case "unset_max_len":
                max_len = INFTY
                print(f"Displaying results with protein chain length in [{min_len}, {max_len}].\n")
                continue

            case "query":
                query = " ".join(split_input[1:])
                show_results(search(query, min_len, max_len, str(filter_name), limit, False))
                print("")

            case "rank":
                query = " ".join(split_input[1:])
                show_results(search(query, min_len, max_len, str(filter_name), limit, True))
                print("")

            case _:
                print("""Unknown command.
                    Options:
                    > set_filter <taxid|name>
                    > set_min_len <min_len>
                    > set_max_len <max_len>
                    > unset_filter
                    > unset_min_len
                    > unset_max_len
                    > query <query>s
                    > rank <query>
                    > exit
                    """)
                continue
