from os import path
from rust_delegated_search import boolean_query, rank_query
from filtering import filter_results_by_length, filter_results_by_species_name, filter_results_by_taxid, show_results

from constants import MAPS_PATH, INDEX_PATH, MAX_PROTEINS

NAME_TO_TAXID_FILE = path.join(MAPS_PATH, "map_name_to_taxid.csv")
TAXID_FILE = path.join(MAPS_PATH, "map_taxid.bin")
LENGTHS_FILE = path.join(MAPS_PATH, "lengths_1.bin")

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
max_len = 50000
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
            max_len = 50000
            print(f"Displaying results with protein chain length in [{min_len}, {max_len}].\n")
            continue

        case "query":
            result = boolean_query(" ".join(split_input[1:]), limit)
            if filter_enabled:
                if is_name:
                    result = filter_results_by_species_name(result, filter_name, NAME_TO_TAXID_FILE, TAXID_FILE)
                else:
                    result = filter_results_by_taxid(result, filter_name, TAXID_FILE)

            if min_len > 0 or max_len < 50000:
                result = filter_results_by_length(result, min_len, max_len, LENGTHS_FILE)
            
            show_results(result)
            print("")

        case "rank":
            aux = rank_query(" ".join(split_input[1:]), limit)
            aux.sort(key=lambda x: x[0])

            result = [x[0] for x in aux]
            rank = [x[1] for x in aux]

            if filter_enabled:
                if is_name:
                    result, rank = filter_results_by_species_name(result, filter_name, NAME_TO_TAXID_FILE, TAXID_FILE, rank)
                else:
                    result, rank = filter_results_by_taxid(result, filter_name, TAXID_FILE, rank)

            if min_len > 0 or max_len < 50000:
                result, rank = filter_results_by_length(result, min_len, max_len, LENGTHS_FILE, rank)
            
            aux = [(result[i], rank[i]) for i in range(len(result))]
            aux.sort(key=lambda x: x[1])

            show_results(result)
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


