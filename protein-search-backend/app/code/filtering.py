import protein_search
import gzip
import time
from google.cloud import storage
from os import path
from datetime import datetime, timedelta
import concurrent.futures
import os
try:
    from ..code.constants import METADATA_FILE_COUNT, MAPS_PATH, METADATA_COLUMNS
except:
    from constants import METADATA_FILE_COUNT, MAPS_PATH, METADATA_COLUMNS
# Auxiliary/print functions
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


def calculate_elapsed(start_time: datetime) -> str:
    elapsed_time = datetime.now() - start_time
    return str(elapsed_time).split('.')[0]  # Return ETA as HH:MM:SS format, ignoring microseconds


def calculate_eta(start_time: datetime, current_progress: int, total_progress: int) -> str:
    if current_progress == 0:
        return "N/A".center(8)
    elapsed_time = datetime.now() - start_time
    estimated_total_time = (elapsed_time / current_progress) * total_progress
    eta = estimated_total_time - elapsed_time
    return str(eta).split('.')[0]  # Return ETA as HH:MM:SS format, ignoring microseconds


def show_results(results: list, max_results: int = 10) -> None:
    if results is None:
        print("No results to show.")
        return
    print(f"Showing {min(len(results), max_results)} of {len(results)} results:")
    print(results[:max_results])


def generate_random_search_results(num_results: int, max_protein_id: int) -> list:
    import random
    return sorted(random.sample(range(max_protein_id), num_results))


# Translation functions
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


# Map creation functions
def _process_blob(i: int, bucket_name: str, blob_name: str, output_dir: str) -> tuple[int, int]:
    """Worker function to process a single blob in parallel."""
    # Instantiating a new client per thread is generally safer for GCS 
    # to avoid underlying connection pool contention.
    storage_client = storage.Client.create_anonymous_client()
    bucket = storage_client.bucket(bucket_name)
    blob = bucket.blob(blob_name)
    
    # Download and decompress
    compressed: bytes = blob.download_as_bytes()
    decompressed: str = gzip.decompress(compressed).decode('utf-8')
    lines = decompressed.splitlines()[1:]
    
    # Extract protein names 
    # (Using list comprehension is slightly faster and more Pythonic than map + lambda)
    prot_names = [line.split(",")[2] for line in lines]
    
    # Write to individual map_entry file
    output_file = path.join(output_dir, f"map_entry_id_{i}.txt")
    with open(output_file, "w") as fs:
        fs.writelines(f"{name}\n" for name in prot_names)
        
    # Return the file index and how many proteins were found to update limits later
    return i, len(prot_names)


def map_prot_ids_from_bucket_mt(bucket_name: str, num_files: int = METADATA_FILE_COUNT, output_dir: str = MAPS_PATH) -> None:
    start_time = datetime.now()
    storage_client = storage.Client.create_anonymous_client()
    bucket = storage_client.bucket(bucket_name)
    print(f"Connected to bucket \"{bucket.name}\".")

    # Get and filter blobs
    iterator = bucket.list_blobs()
    files = [blob.name for blob in iterator if blob.name.startswith("metadata-")]
    files = files[:num_files]
    files.sort()

    # Prepare limits file header
    limits_file = path.join(MAPS_PATH, "map_limits.csv")
    with open(limits_file, "w") as fs:
        fs.write("id,start,end\n")

    results = []
    completed = 0
    total_files = len(files)

    # Parallelize downloads and parsing
    # Adjust max_workers depending on your network bandwidth (10-20 is usually a good sweet spot)
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
        # Submit all tasks (index i starts at 1 to match your original script)
        futures = [
            executor.submit(_process_blob, i + 1, bucket_name, blob_name, output_dir)
            for i, blob_name in enumerate(files)
        ]

        # Process results as they complete to keep the progress bar updating
        for future in concurrent.futures.as_completed(futures):
            try:
                result = future.result()
                results.append(result)
                completed += 1
                
                # Update progress bar
                print_progress_bar(
                    completed, total_files, length=50, 
                    suffix=f"Processed {completed}/{total_files} files...", 
                    prefix=f"{calculate_elapsed(start_time)}/{calculate_eta(start_time, completed, total_files)}"
                )
            except Exception as e:
                print(f"\nError processing a file: {e}")

    # Synchronous wrap-up: Update map_limits.csv in the correct order
    print("\nUpdating map_limits.csv...")
    
    # Since threads finish at random times, we must sort the results back by index `i`
    results.sort(key=lambda x: x[0])
    
    last = 0
    with open(limits_file, "a") as fs:
        for i, count in results:
            fs.write(f"{i},{last},{last + count - 1}\n")
            last += count
            
    print("\nProcess finished.")

def cat_prot_name_maps(maps_dir: str = MAPS_PATH):
    files = [fname for fname in os.listdir(maps_dir) if "map_entry_id_" in fname]
    files.sort(key=lambda x: int(x.split(".")[0].split("_")[-1]))

    print(files[:3], "...", files[-3:])
    if input("Proceed? (y/n) ") != "y":
        return
    
    with open(path.join(maps_dir, "map_entry_id.txt"), "w") as fs:
        for fname in files:
            with open(path.join(maps_dir, fname), "r") as fs2:
                fs.write(fs2.read())
            


def map_prot_ids_from_bucket(bucket_name: str, num_files: int = METADATA_FILE_COUNT, output_dir: str = MAPS_PATH) -> None:
    start_time = datetime.now()
    storage_client: storage.Client = storage.Client.create_anonymous_client()
    bucket: storage.Bucket = storage_client.get_bucket(bucket_name)
    print(f"Connected to bucket \"{bucket.name}\".")

    iterator = bucket.list_blobs()
    files = [blob.name for blob in iterator if blob.name.startswith("metadata-")]
    files = files[:num_files]
    files.sort()

    compendium: list = []
    i: int = 0
    with open(path.join(MAPS_PATH, "map_limits.csv"), "w") as fs:
        fs.write("id,start,end\n")

    last = 0
    for blob_name in files:
        print_progress_bar(i, METADATA_FILE_COUNT, length=50, suffix=f"Downloading {blob_name}...", prefix=f"{calculate_elapsed(start_time)}/{calculate_eta(start_time, i, METADATA_FILE_COUNT)}")
        i += 1
        blob: storage.Blob = bucket.blob(blob_name)

        compressed: bytes = blob.download_as_bytes()
        decompressed: str = gzip.decompress(compressed).decode('utf-8')
        lines = decompressed.splitlines()[1:]

        prot_names = map(lambda line: line.split(",")[2], lines)
        compendium += prot_names

        print_progress_bar(i, METADATA_FILE_COUNT, length=50, suffix=f"Writing map_entry_id_{i}.txt...", prefix=f"{calculate_elapsed(start_time)}/{calculate_eta(start_time, i, METADATA_FILE_COUNT)}")
        
        with open(path.join(output_dir, f"map_entry_id_{i}.txt"), "w") as fs:
            fs.writelines(map(lambda x: x + "\n", compendium))

        print_progress_bar(i, METADATA_FILE_COUNT, length=50, suffix=f"Updating map_limits.csv...", prefix=f"{calculate_elapsed(start_time)}/{calculate_eta(start_time, i, METADATA_FILE_COUNT)}")
        
        with open(path.join(MAPS_PATH, "map_limits.csv"), "a") as fs:
            fs.write(f"{i},{last},{last+len(compendium)-1}\n")
        last += len(compendium)
        compendium = []
    print("")



def create_maps_from_bucket(bucket_name: str, num_files: int = METADATA_FILE_COUNT, output_dir: str = MAPS_PATH, output_binary: bool = True) -> None:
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


# Map parsing functions
def get_protein_names_from_ids(ids: list) -> list:
    start_time = datetime.now()
    print(f"[{start_time.strftime('%H:%M:%S.%f')}] Fetching protein names for {len(ids)} results...")
    enum = [list(x) for x in enumerate(ids)]
    enum.sort(key=lambda x: x[1])

    fs = open(path.join(MAPS_PATH, "map_limits.csv"), "r")
    limits = [list(map(int, line.split(","))) for line in fs.read().splitlines()[1:]]
    fs.close()

    current_fid = 0
    lines = None
    for i in range(len(enum)):
        _, prot_id = enum[i]
        while limits[current_fid][2] < prot_id:
            current_fid += 1
            lines = None

        if lines == None:
            try:
                with open(path.join(MAPS_PATH, f"map_entry_id_{current_fid+1}.txt"), "r") as fs:
                    lines = fs.readlines()
            except FileExistsError:
                print(f"Error: file \"map_entry_id_{current_fid+1}.txt\" does not exist.")
                break

        enum[i][1] = lines[prot_id - limits[current_fid][1]][:-1]

    enum.sort(key=lambda x: x[0])
    end_time = datetime.now()
    print(f"[{end_time.strftime('%H:%M:%S.%f')}] Fetched {len(enum)} ids in {end_time - start_time}.")
    return [x[1] for x in enum]


def load_taxid_info_from_bin_file(bin_file: str, taxid: int) -> tuple[int, int, int, int] | None:
    #print(bin_file)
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


def get_length(prot_id):
    with open(f"maps/index_{METADATA_FILE_COUNT}-lengths.bin", "rb") as fs:
        fs.seek(2*prot_id)
        #print(int.from_bytes(fs.read(2), byteorder="little"))


# Filter functions
def filter_results_by_taxid(results: list, taxid: int, taxid_map_file: str, ranks: list = None) -> list:
    """Filters search results based on taxid using the taxid map file. Assumes results are a sorted list of protein IDs in ascending order."""    
    if len(results) == 0:
        return [], ranks

    first_result_id = results[0]
    last_result_id = results[-1]

    taxid_info = load_taxid_info_from_bin_file(taxid_map_file, taxid)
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


def filter_results_by_species_name(results: list, species_name: str, name_to_taxid_file: str, taxid_map_file: str, ranks: list = None) -> list:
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
        return filter_results_by_taxid(results, int(taxid), taxid_map_file, ranks)


def filter_results_by_length(results: list, min_len: int = 0, max_len: int = 5000, length_map_file: str = path.join(MAPS_PATH, f"lengths_{METADATA_FILE_COUNT}.bin"), ranks: list = None) -> list:
    if len(results) < 1:
        return [], ranks
    
    try:
        # Returns a standard Python list of integers
        filtered_results = protein_search.filter_by_length(
            length_map_file, 
            results, 
            min_len,  # target_min
            max_len   # target_max
        )
        if not ranks:
            return filtered_results, ranks
        else:
            return filtered_results, [ranks[i] for i in range(len(results)) if results[i] in filtered_results]

    except IOError as e:
        print(f"Failed to read index file: {e}\nNo filtering performed.")
        return results, ranks

if __name__ == "__main__":
    #map_prot_ids_from_bucket_mt("tpadf_metadata_1")
    cat_prot_name_maps("data/maps_450")
    exit(0)


    import timeit

    FILES_TO_SCAN: int = METADATA_FILE_COUNT

    random_result = generate_random_search_results(200000, 200000000)
    random_result = list(range(100000000, 200000000))

    timer = timeit.Timer(lambda: show_results(filter_results_by_species_name(
        random_result, "Abies ferreana", path.join(MAPS_PATH, "map_name_to_taxid.csv"), path.join(MAPS_PATH, "map_taxid.bin")
    )))
    elapsed_name = timer.timeit(1)


    timer = timeit.Timer(lambda: show_results(filter_results_by_taxid(
        random_result, 1045216, path.join(MAPS_PATH, "map_taxid.bin")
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
