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
