from os import path
from datetime import datetime
from ..code.rust_delegated_search import boolean_query, rank_query
from ..code.filtering import filter_results_by_length, filter_results_by_species_name, filter_results_by_taxid, show_results

from ..code.constants import MAPS_PATH, INDEX_PATH, MAX_PROTEINS

NAME_TO_TAXID_FILE = path.join(MAPS_PATH, "map_name_to_taxid.csv")
TAXID_FILE = path.join(MAPS_PATH, "map_taxid.bin")
LENGTHS_FILE = path.join(MAPS_PATH, "lengths_1.bin")
INFTY = 2147483647

def search(query: str, min_len: int = 0, max_len: int = 50000, filter_str: str = "", limit = INFTY, do_ranked_search: bool = True) -> list:
    start_time: datetime = datetime.now()
    print(f"[{start_time.strftime('%H:%M:%S.%f')}] Executing %s %s search for \"{query}\" with filter \"{filter_str}\", with len = [{min_len}, {max_len}]:"%("unlimited" if limit >= MAX_PROTEINS else f"{limit}-limited", "ranked" if do_ranked_search else "unranked"))
    if do_ranked_search:
        temp = rank_query(query, limit)
        result = [x[0] for x in temp]
        #ranks = [x[1] for x in temp]
        # No need to keep ranks since they are never used again after this point
        ranks = None

    else:
        result = boolean_query(query, limit)
        ranks = None

    prev_len = len(result)
    now = datetime.now()
    print(f"[{now.strftime('%H:%M:%S.%f')}] Query finished in {str(now - start_time)}: returned {len(result)} results.")

    if len(filter_str) > 0:
        try:
            taxid = int(filter_str)
            print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Filtering by TaxID {taxid}...")
            result, ranks = filter_results_by_taxid(result, taxid, TAXID_FILE, ranks)

        except ValueError:
            print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Filtering by Species name \"{filter_str}\"...")
            result, ranks = filter_results_by_species_name(result, filter_str, NAME_TO_TAXID_FILE, TAXID_FILE, ranks)

        print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Filter removed {prev_len - len(result)} (%.1f %%) results."%((prev_len-len(result))/prev_len))

    prev_len = len(result)
    if min_len > 0 or max_len < 50000:
        print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Filtering by length [{min_len}, {max_len}]...")
        result, ranks = filter_results_by_length(result, min_len, max_len, LENGTHS_FILE, ranks)
        print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Filter removed {prev_len - len(result)} (%.1f %%) results."%((prev_len-len(result))/prev_len))
    return result

if __name__ == "__main__":
    import os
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


                