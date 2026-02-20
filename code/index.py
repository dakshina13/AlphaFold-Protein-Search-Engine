import gzip
from google.cloud import storage
import concurrent.futures
from os import path
from datetime import datetime, timedelta

MAPS_DIR: str = "maps"
MAX_PROTEINS: int = 214683829
METADATA_COLUMNS: dict = {
    "taxId": 0,
    "organismScientificName": 1,
    "entryId": 2,
    "uniprotDescription": 3,
    "uniprotStart": 4,
    "uniprotSequence": 5,
}


def print_progress_bar(iteration, total, prefix='', suffix='', decimals=1, length=100, fill='█'):
    """
    Call in a loop to create terminal progress bar
    @params:
        iteration   - Required  : current iteration (Int)
        total       - Required  : total iterations (Int)
        prefix      - Optional  : prefix string (Str)
        suffix      - Optional  : suffix string (Str)
        decimals    - Optional  : positive number of decimals in percent complete (Int)
        length      - Optional  : character length of bar (Int)
        fill        - Optional  : bar fill character (Str)
    """
    percent = ("{0:." + str(decimals) + "f}").format(100 * (iteration / float(total)))
    filled_length = int(length * iteration // total)
    bar = fill * filled_length + '-' * (length - filled_length)
    print(f'\r{prefix} |{bar}| {percent}% {suffix}', end='\r')
    # Print New Line on Complete
    if iteration == total:
        print()


def calculate_eta(start_time: datetime, current_progress: int, total_progress: int) -> str:
    if current_progress == 0:
        return "N/A".center(8)
    elapsed_time = datetime.now() - start_time
    estimated_total_time = (elapsed_time / current_progress) * total_progress
    eta = estimated_total_time - elapsed_time
    return str(eta).split('.')[0]  # Return ETA as HH:MM:SS format, ignoring microseconds

def translate_lengths_index_to_text(bin_file: str, output_file: str) -> None:
    with open(bin_file, "rb") as f:
        data = f.read()
    
    min_length = int.from_bytes(data[0:2], byteorder='little')
    max_length = int.from_bytes(data[2:4], byteorder='little')
    num_lengths = max_length - min_length + 1
    length_counts = [int.from_bytes(data[4+i*4:8+i*4], byteorder='little') for i in range(num_lengths)]
    protein_ids = [int.from_bytes(data[4+num_lengths*4+i*4:8+num_lengths*4+i*4], byteorder='little') for i in range(sum(length_counts))]

    with open(output_file, "w") as f:
        f.write(f"min_length: {min_length}\n")
        f.write(f"max_length: {max_length}\n")
        f.write("length,count\n")
        for i, count in enumerate(length_counts):
            print_progress_bar(i, len(length_counts), length=50)
            f.write(f"{min_length + i},{count}\n")
        f.write("protein_id,length\n")
        length = min_length
        i = 0
        for protein_id in protein_ids:
            print_progress_bar(length, max_length, length=50)
            if i >= length_counts[length - min_length]:
                length += 1
                i = 0
            f.write(f"{protein_id},{length}\n")
            i += 1



def create_maps_from_bucket(bucket_name: str, num_files: int = 450, output_dir: str = MAPS_DIR, output_binary: bool = True) -> None:
    """
    Scans metadata files sequentially to generate a map of first and last occurrences of each taxid.
    """
    start_time = datetime.now()
    storage_client: storage.Client = storage.Client.create_anonymous_client()
    bucket: storage.Bucket = storage_client.get_bucket(bucket_name)
    print(f"Connected to bucket \"{bucket.name}\".")

    iterator = bucket.list_blobs()
    files = [blob.name for blob in iterator if blob.name.startswith("metadata-")]
    files = files[:num_files]
    files.sort()

    taxid_map = {}
    name_to_taxid_map = {}
    last_taxid = None
    prot_id = 0

    print(f"Processing {len(files)} files sequentially...")

    for blob_name in files:
        blob: storage.Blob = bucket.blob(blob_name)
        
        # Extract file ID (e.g., from "metadata-123.txt.gz" -> 123)
        blob_id = int(blob_name.split("-")[1].split(".")[0])
        
        compressed: bytes = blob.download_as_bytes()
        decompressed: str = gzip.decompress(compressed).decode('utf-8')
        lines = decompressed.splitlines()[1:]
        eta = calculate_eta(start_time, blob_id, len(files))
        print_progress_bar(prot_id, len(lines) * len(files), prefix=f'[{eta}] Progress:', suffix=f"complete (File {blob_id} / {len(files)})\r", length=50)
        
        for line in lines:
            split = line.split(",")
            taxid = int(split[0])
            species_name = split[1]
            name_to_taxid_map[species_name] = taxid
            
            # When the taxid changes, finalize the end markers for the previous taxid
            if taxid != last_taxid:
                if last_taxid is not None:
                    start_id, start_file, _, _ = taxid_map[last_taxid]
                    taxid_map[last_taxid] = (start_id, start_file, prot_id, blob_id)
                
                # If this is the first time we've seen the new taxid, initialize it
                if taxid not in taxid_map:
                    taxid_map[taxid] = (prot_id, blob_id, prot_id, blob_id)
                
                last_taxid = taxid
                
            prot_id += 1

    # Ensure the very last taxid in the final file gets its end pointers updated
    if last_taxid is not None:
        start_id, start_file, _, _ = taxid_map[last_taxid]
        taxid_map[last_taxid] = (start_id, start_file, prot_id, blob_id)

    print(f"Processing completed. {len(taxid_map)} unique taxids found. Saving to file...")
    
    if output_binary:
        with open(path.join(output_dir, "map_taxid.bin"), "wb") as f:
            # Format: <uint32 taxid><uint32 first_line><uint16 first_file_id><uint32 last_line><uint16 last_file_id>
            all_taxids = sorted(taxid_map.keys())
            for taxid in all_taxids:
                start_id, start_file, end_id, end_file = taxid_map[taxid]
                
                f.write(taxid.to_bytes(4, byteorder='little'))
                f.write(start_id.to_bytes(4, byteorder='little'))
                f.write(start_file.to_bytes(2, byteorder='little'))
                f.write(end_id.to_bytes(4, byteorder='little'))
                f.write(end_file.to_bytes(2, byteorder='little'))
    else:
        with open(path.join(output_dir, "map_taxid.csv"), "w") as f:
            f.write("taxid,first_line,first_file_id,last_line,last_file_id\n")
            all_taxids = sorted(taxid_map.keys())
            for taxid in all_taxids:
                start_id, start_file, end_id, end_file = taxid_map[taxid]
                f.write(f"{taxid},{start_id},{start_file},{end_id},{end_file}\n")

    with open(path.join(output_dir, "map_name_to_taxid.csv"), "w") as f:
        f.write("species_name,taxid\n")
        for name in sorted(name_to_taxid_map.keys()):
            taxid = name_to_taxid_map[name]
            f.write(f"{name},{taxid}\n")


def translate_bin_file_to_text(bin_file: str, output_file: str) -> None:
    # Format: <uint32 taxid><uint32 first_line><uint16 first_file_id><uint32 last_line><uint16 last_file_id>
    with open(bin_file, "rb") as f:
        data = f.read()
    
    num_records = len(data) // 16  # 4 + 4 + 2 + 4 + 2 = 16 bytes per record

    with open(output_file, "w") as f:
        f.write("taxid\tfirst_line\tfirst_file_id\tlast_line\tlast_file_id\n")
        for i in range(num_records):
            offset = i * 16
            taxid =         int.from_bytes(data[offset:offset+4], byteorder='little')
            first_line =    int.from_bytes(data[offset+4:offset+8], byteorder='little')
            first_file_id = int.from_bytes(data[offset+8:offset+10], byteorder='little')
            last_line =     int.from_bytes(data[offset+10:offset+14], byteorder='little')
            last_file_id =  int.from_bytes(data[offset+14:offset+16], byteorder='little')

            f.write(f"{taxid}\t{first_line}\t{first_file_id}\t{last_line}\t{last_file_id}\n")


def translate_csv_file_to_bin(csv_file: str, bin_file: str) -> None:
    with open(csv_file, "r") as f:
        lines = f.readlines()[1:]  # Skip header

    with open(bin_file, "wb") as f:
        for line in lines:
            taxid_str, first_line_str, first_file_id_str, last_line_str, last_file_id_str = line.strip().split(",")
            taxid = int(taxid_str)
            first_line = int(first_line_str)
            first_file_id = int(first_file_id_str)
            last_line = int(last_line_str)
            last_file_id = int(last_file_id_str)

            f.write(taxid.to_bytes(4, byteorder='little'))
            f.write(first_line.to_bytes(4, byteorder='little'))
            f.write(first_file_id.to_bytes(2, byteorder='little'))
            f.write(last_line.to_bytes(4, byteorder='little'))
            f.write(last_file_id.to_bytes(2, byteorder='little'))


def load_taxid_info_from_bin_file(bin_file: str, taxid: int) -> tuple[int, int, int, int] | None:
    with open(bin_file, "rb") as f:
        data = f.read()
    
    num_records = len(data) // 16  # 4 + 4 + 2 + 4 + 2 = 16 bytes per record

    # since binary is in ascending order of taxid, we can do a binary search
    left, right = 0, num_records - 1
    while left <= right:
        mid = (left + right) // 2
        offset = mid * 16
        mid_taxid = int.from_bytes(data[offset:offset+4], byteorder='little')

        if mid_taxid == taxid:
            first_line =    int.from_bytes(data[offset+4:offset+8], byteorder='little')
            first_file_id = int.from_bytes(data[offset+8:offset+10], byteorder='little')
            last_line =     int.from_bytes(data[offset+10:offset+14], byteorder='little')
            last_file_id =  int.from_bytes(data[offset+14:offset+16], byteorder='little')
            return (first_line, first_file_id, last_line, last_file_id)
        elif mid_taxid < taxid:
            left = mid + 1
        else:
            right = mid - 1

    return None


def filter_results_by_taxid(results: list, taxid_map_file: str, taxid: int) -> list:
    """Filters search results based on taxid using the taxid map file. Assumes results are a sorted list of protein IDs in ascending order."""

    first_result_id = results[0]
    last_result_id = results[-1]

    taxid_info = load_taxid_info_from_bin_file(taxid_map_file, taxid)
    if taxid_info is None:
        return []

    first_line, _, last_line, _ = taxid_info

    if last_line < first_result_id or first_line > last_result_id:
        return []
    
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
            
            return results[start_index:end_index + 1]


def filter_results_by_species_name(results: list, name_to_taxid_file: str, species_name: str, taxid_map_file: str) -> list:
    """Filters search results based on species name by first mapping to taxid and then filtering by taxid."""

    row = find_row_in_sorted_csv(name_to_taxid_file, species_name)  # Debug print to verify binary search is working
    if row is None:
        print(f"Species name '{species_name}' not found in name-to-taxid map.")
        return []
    else:
        print(f"Found species '{species_name}' in name-to-taxid map: {row.strip()}")
        taxid = row.strip().split(",")[-1]
        return filter_results_by_taxid(results, taxid_map_file, int(taxid))


def show_results(results: list, max_results: int = 10) -> None:
    if results is None:
        print("No results to show.")
        return
    print(f"Showing {min(len(results), max_results)} of {len(results)} results:")
    print(results[:max_results])


def find_row_in_sorted_csv(file_path: str, target: str) -> str | None:
    """
    Finds a row in a large, alphabetically sorted CSV file using binary search.
    
    :param file_path: Path to the large CSV file.
    :type file_path: str
    :param target: The alphabetical value to search for in the first column.
    :type target: str
    :return: The matching row as a string, or None if not found.
    :rtype: str | None
    """
    file_size = path.getsize(file_path)
    
    # Open in binary mode ('rb') to safely seek via byte offsets
    with open(file_path, 'rb') as f:
        low = 0
        high = file_size
        
        while low <= high:
            mid = (low + high) // 2
            f.seek(mid)
            
            # If we aren't at the exact start of the file, we likely landed 
            # in the middle of a line. Read to the end of it so we can start fresh.
            if mid > 0:
                f.readline()
            
            # Read the target line to evaluate
            line_bytes = f.readline()
            
            # If line_bytes is empty, we hit the end of the file
            if not line_bytes:
                high = mid - 1
                continue
                
            # Decode the bytes to a string
            line_str = line_bytes.decode('utf-8', errors='ignore').strip()
            
            # Skip empty lines
            if not line_str:
                high = mid - 1
                continue
                
            # Extract the first column value
            current_val = line_str.split(',')[0]
            
            # Binary search logic
            if current_val == target:
                return line_str
            elif current_val < target:
                # The target is alphabetically after current_val, search the right half
                low = f.tell()
            else:
                # The target is alphabetically before current_val, search the left half
                high = mid - 1
                
    return None


def generate_random_search_results(num_results: int, max_protein_id: int) -> list:
    import random
    return sorted(random.sample(range(max_protein_id), num_results))


def get_length(prot_id):
    with open("maps/index_450-lengths.bin", "rb") as fs:
        fs.seek(2*prot_id)
        print(int.from_bytes(fs.read(2), byteorder="little"))



if __name__ == "__main__":
    import timeit

    FILES_TO_SCAN: int = 450

    #timer = timeit.Timer(lambda: create_maps_from_bucket("tpadf_metadata_1", num_files=FILES_TO_SCAN, output_dir=MAPS_DIR, output_binary=True))
    #elapsed = timer.timeit(1)
    #print(f'Time taken for index generation of EntryID: {elapsed:.6f} seconds, averaging {elapsed/FILES_TO_SCAN:.6f} seconds per file.')
    #print(f"Predicted time for full dataset (450 files): {elapsed/FILES_TO_SCAN*450:.2f} seconds ({(elapsed/FILES_TO_SCAN*450)/3600:.2f} hours).")

    #create_lengths_index_from_file(path.join(MAPS_DIR, "index_450-lengths.bin"), path.join(MAPS_DIR, "lengths.bin"))
    #translate_lengths_index_to_text(path.join(MAPS_DIR, "lengths.bin"), path.join(MAPS_DIR, "lengths.txt"))
    #exit(0)

    random_result = generate_random_search_results(200000, 200000000)
    random_result = list(range(100000000, 200000000))

    timer = timeit.Timer(lambda: show_results(filter_results_by_species_name(
        random_result, path.join(MAPS_DIR, "map_name_to_taxid.csv"), "Abies ferreana", path.join(MAPS_DIR, "map_taxid.bin")
        )))
    elapsed = timer.timeit(1)
    print(f'Time taken to filter {len(random_result)} results by species name: {elapsed*1000000:.6f} microseconds.')


    timer = timeit.Timer(lambda: show_results(filter_results_by_taxid(random_result, path.join(MAPS_DIR, "map_taxid.bin"), 1045216)))
    elapsed = timer.timeit(1)
    print(f'Time taken to filter {len(random_result)} results by taxid: {elapsed*1000000:.6f} microseconds.')


# This is very slow. Use Rust version instead.
"""
def create_lengths_index_from_file(input_file: str, output_file: str) -> None:
    # input file structure: sequence of <uint16> lengths in ascending order of protein ID

    # output file structure: 2 bytes per protein ID for length, sorted by protein ID in ascending order. 
    # output file structure:
    # <uint16> min length
    # <uint16> max length
    # sequence of <uint32> for count of each length in ascending order of length
    # sequence of <uint32> for protein IDs in order of length

    print(f"Creating lengths index from file {input_file} and saving to {output_file}...")
    with open(input_file, "rb") as f:
        data = f.read()
    num_proteins = len(data) // 2
    lengths = [int.from_bytes(data[i*2:(i+1)*2], byteorder='little') for i in range(num_proteins)]
    print(f"Read lengths for {num_proteins} proteins. Processing...")
    sorted_proteins = sorted(enumerate(lengths), key=lambda x: x[1])  # Sort by length
    print("Sorting complete.")
    min_length = sorted_proteins[0][1]
    max_length = sorted_proteins[-1][1]
    length_counts = [0] * (max_length - min_length + 1)

    print("Counting lengths...")
    for length in lengths:
        length_counts[length - min_length] += 1

    print("Writing binary index file...")
    with open(output_file, "wb") as f:
        f.write(min_length.to_bytes(2, byteorder='little'))
        f.write(max_length.to_bytes(2, byteorder='little'))
        for count in length_counts:
            f.write(count.to_bytes(4, byteorder='little'))
        for protein_id, length in sorted_proteins:
            f.write(protein_id.to_bytes(4, byteorder='little'))
"""


# Slower implementation attempts
"""
def filter_results_by_length_2(results: list, query_min_length: int, query_max_length: int, lengths_bin_file: str) -> list:
    protein_ids: set = set(results)
    with open(lengths_bin_file, "rb") as f:
        file_min_length = int.from_bytes(f.read(2), byteorder='little')
        print("min length =", file_min_length)
        file_max_length = int.from_bytes(f.read(2), byteorder='little')
        print("max length =", file_max_length)

        min_length = max(file_min_length, query_min_length)
        max_length = min(file_max_length, query_max_length)

        offset = min_length - file_min_length
        print("offset =", offset)

        file_num_lengths = file_max_length - file_min_length + 1
        length_counts = [int.from_bytes(f.read(4), byteorder='little') for i in range(file_num_lengths)]

        offset2 = sum(length_counts[:offset])
        print("Skip", offset2)

        print(length_counts[offset:offset+10])
        ammount = sum(length_counts[offset:max_length])

        print(f"{ammount} candidates found")

        f.seek(4+file_num_lengths*4+offset2*4)
        protein_ids.intersection_update([int.from_bytes(f.read(4), byteorder="little") for _ in range(ammount)])

    protein_ids = list(protein_ids)
    protein_ids.sort()
    return protein_ids


def filter_results_by_length_3(results: list, min_length: int, max_length: int, lengths_bin_file: str) -> list:
    # file structure: 2 bytes per protein ID for length, sorted by protein ID in ascending order. So we can read the file and create a mapping of protein ID to length, then filter results based on that.

    
    filtered_results = []
    with open(lengths_bin_file, "rb") as f:
        for protein_id in results:
            offset = protein_id * 2
            f.seek(offset)
            length = int.from_bytes(f.read(2), byteorder='little')
            if min_length <= length <= max_length:
                filtered_results.append(protein_id)

    return filtered_results
"""

'''
def filter_results_by_length(results: list, min_length: int, max_length: int, lengths_bin_file: str) -> list:
    # file structure: 2 bytes per protein ID for length, sorted by protein ID in ascending order. So we can read the file and create a mapping of protein ID to length, then filter results based on that.
    with open(lengths_bin_file, "rb") as f:
        data = f.read()
    num_proteins = len(data) // 2
    
    filtered_results = []
    for protein_id in results:
        offset = protein_id * 2
        length = int.from_bytes(data[offset:offset+2], byteorder='little')
        if min_length <= length <= max_length:
            filtered_results.append(protein_id)

    return filtered_results
'''