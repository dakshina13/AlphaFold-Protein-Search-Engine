import protein_search
import traceback
from os import path
from datetime import datetime
from ..code.constants import METADATA_FILE_COUNT, MAPS_PATH, show_results
from ..code.maps import load_taxid_info_from_bin_file, find_row_in_sorted_csv

import traceback
from os import path
from ..code.maps import load_taxid_info_from_bin_file, find_row_in_sorted_csv

def get_taxid_bounds(taxid: int, taxid_file_data: bytes) -> tuple[int, int]:
    """
    Returns the (first_line, last_line) representing the min_id and max_id
    for a given TaxID. If the TaxID is not found, returns None.
    """
    taxid_info = load_taxid_info_from_bin_file(taxid_file_data, taxid)
    if taxid_info is None:
        return None
    
    first_line, _, last_line, _ = taxid_info
    return (first_line, last_line)

def get_species_bounds(species_name: str, name_to_taxid_file: str, taxid_file_data: bytes) -> tuple[int, int]:
    """
    Maps a species name to a TaxID and returns the (first_line, last_line) doc_id bounds.
    """
    row = find_row_in_sorted_csv(name_to_taxid_file, species_name)
    if row is None:
        return None
    
    taxid = int(row.strip().split(",")[-1])
    return get_taxid_bounds(taxid, taxid_file_data)


# Filter functions
def filter_results_by_taxid(results: list, taxid: int, taxid_file_data: bytes, ranks: list = None) -> list:
    """Filters search results based on taxid using the taxid map file. Assumes results are a sorted list of protein IDs in ascending order."""    
    if len(results) == 0:
        return [], ranks

    first_result_id = results[0]
    last_result_id = results[-1]

    taxid_info = load_taxid_info_from_bin_file(taxid_file_data, taxid)
    if taxid_info is None:
        return [], ranks
    first_line, _, last_line, _ = taxid_info

    if last_line < first_result_id or first_line > last_result_id:
        return [], ranks
    
    # Since results and taxid map are both sorted by protein ID, we can use binary search to find the relevant slice of results
    left, right = 0, len(results) - 1
    while left <= right:
        mid = (left + right) // 2
        mid_result_id = results[mid]

        if mid_result_id < first_line:
            left = mid + 1
        elif mid_result_id > last_line:
            right = mid - 1
        else:
            # mid_result_id is within the taxid's range, so we need to find the full slice of results that fall within [first_line, last_line]
            start_index = mid
            while start_index > 0 and results[start_index - 1] >= first_line:
                start_index -= 1
            
            end_index = mid
            while end_index < len(results) - 1 and results[end_index + 1] <= last_line:
                end_index += 1
            

            if not ranks:
                return results[start_index:end_index + 1], ranks
            else:
                return results[start_index:end_index + 1], ranks[start_index: end_index + 1]


def filter_results_by_species_name(results: list, species_name: str, name_to_taxid_file: str, taxid_file_data: bytes, ranks: list = None) -> list:
    """Filters search results based on species name by first mapping to taxid and then filtering by taxid."""

    if len(results) < 1:
        return [], ranks
    
    row = find_row_in_sorted_csv(name_to_taxid_file, species_name)  # Debug print to verify binary search is working
    if row is None:
        #print(f"Species name '{species_name}' not found in name-to-taxid map.")
        return [], ranks
    
    else:
        #print(f"Found species '{species_name}' in name-to-taxid map: {row.strip()}")
        taxid = row.strip().split(",")[-1]
        return filter_results_by_taxid(results, int(taxid), taxid_file_data, ranks)


def filter_results_by_length(results: list, min_len: int = 0, max_len: int = 5000, length_map_file: str = path.join(MAPS_PATH, f"lengths_{METADATA_FILE_COUNT}.bin"), ranks: list = None) -> list:
    if len(results) < 1:
        return [], ranks
    
    try:
        if not path.exists(length_map_file):
            raise FileNotFoundError(f"Length map file not found: {length_map_file}")
        # Check length range
        if min_len > max_len:
            raise ValueError(f"min_len ({min_len}) > max_len ({max_len})")
        filtered_results = protein_search.filter_by_length(length_map_file, results, min_len,max_len)
        if not ranks:
            return filtered_results, ranks
        else:
            return filtered_results, [ranks[i] for i in range(len(results)) if results[i] in filtered_results]

    except IOError as e:
        print(f"Failed to read index file: {e}\nNo filtering performed.")
        return results, ranks
    except Exception as e:
        traceback.print_exc()
        raise RuntimeError(f"Search failed: {e}") from e


if __name__ == "__main__":
    import timeit

    FILES_TO_SCAN: int = METADATA_FILE_COUNT
    random_result = list(range(100000000, 200000000))
    
    with open(path.join(MAPS_PATH, "map_taxid.bin"), "rb") as f:
        taxid_file_data = f.read()
    
    timer = timeit.Timer(lambda: show_results(filter_results_by_species_name(
        random_result, "Abies ferreana", path.join(MAPS_PATH, "map_name_to_taxid.csv"), taxid_file_data
    )))
    elapsed_name = timer.timeit(1)

    timer = timeit.Timer(lambda: show_results(filter_results_by_taxid(
        random_result, 1045216, taxid_file_data
    )))
    elapsed_taxid = timer.timeit(1)


    timer = timeit.Timer(lambda: show_results(filter_results_by_length(
        random_result, 100, 200, path.join(MAPS_PATH, f"lengths_{METADATA_FILE_COUNT}.bin")
    )))
    elapsed_len = timer.timeit(1)
    print("")
    print(f'Time taken to filter {len(random_result)} results by species name: {elapsed_name:.6f} s.')
    print(f'Time taken to filter {len(random_result)} results by taxid: {elapsed_taxid:.6f} s.')
    print(f'Time taken to filter {len(random_result)} results by length: {elapsed_len:.6f} s.')
