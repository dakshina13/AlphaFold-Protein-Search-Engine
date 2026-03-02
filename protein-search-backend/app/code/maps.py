import gzip
from google.cloud import storage
from os import path
from datetime import datetime
import concurrent.futures
import os
try:
    from ..code.constants import METADATA_FILE_COUNT, MAPS_PATH, METADATA_FILE_COUNT, print_progress_bar, calculate_elapsed, calculate_eta, INDEX_PATH, YELLOW, RESET, show_info
except:
    from constants import METADATA_FILE_COUNT, MAPS_PATH, METADATA_FILE_COUNT, print_progress_bar, calculate_elapsed, calculate_eta, INDEX_PATH, YELLOW, RESET, show_info


# Translation functions
def bin2txt_lengths(bin_file: str, output_file: str) -> None:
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


def bin2csv_taxid(bin_file: str, output_file: str, sep: str = ",") -> None:
    # Format: <uint32 taxid><uint32 first_line><uint16 first_file_id><uint32 last_line><uint16 last_file_id>
    with open(bin_file, "rb") as f:
        data = f.read()
    
    num_records = len(data) // 16  # 4 + 4 + 2 + 4 + 2 = 16 bytes per record

    with open(output_file, "w") as f:
        f.write(f"taxid{sep}first_line{sep}first_file_id{sep}last_line{sep}last_file_id\n")
        for i in range(num_records):
            offset = i * 16
            taxid =         int.from_bytes(data[offset:offset+4], byteorder='little')
            first_line =    int.from_bytes(data[offset+4:offset+8], byteorder='little')
            first_file_id = int.from_bytes(data[offset+8:offset+10], byteorder='little')
            last_line =     int.from_bytes(data[offset+10:offset+14], byteorder='little')
            last_file_id =  int.from_bytes(data[offset+14:offset+16], byteorder='little')

            f.write(f"{taxid}{sep}{first_line}{sep}{first_file_id}{sep}{last_line}{sep}{last_file_id}\n")


def csv2bin_taxid(csv_file: str, bin_file: str, sep: str = ",") -> None:
    with open(csv_file, "r") as f:
        lines = f.readlines()[1:]  # Skip header

    with open(bin_file, "wb") as f:
        for line in lines:
            taxid_str, first_line_str, first_file_id_str, last_line_str, last_file_id_str = line.strip().split(sep)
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


def map_prot_ids(bucket_name: str, num_files: int = METADATA_FILE_COUNT, output_dir: str = MAPS_PATH) -> None:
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

def cat_files(maps_dir: str = MAPS_PATH):
    files = [fname for fname in os.listdir(maps_dir) if "map_entry_id_" in fname]
    files.sort(key=lambda x: int(x.split(".")[0].split("_")[-1]))

    print(files[:3], "...", files[-3:])
    if input("Proceed? (y/n) ") != "y":
        return
    
    with open(path.join(maps_dir, "map_entry_id.txt"), "w") as fs:
        for fname in files:
            with open(path.join(maps_dir, fname), "r") as fs2:
                fs.write(fs2.read())
            

def map_taxids(bucket_name: str, num_files: int = METADATA_FILE_COUNT, output_dir: str = MAPS_PATH, output_binary: bool = True) -> None:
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


def get_protein_info_from_ids(ids: list, data: bytes, block: int = 550, fname: str = "protein_offsets.bin") -> list:
    if fname not in os.listdir(MAPS_PATH):
        print(f"{YELLOW}WARNING: {RESET} Protein name offset file not found in {path.abspath(path.join(MAPS_PATH, fname))}. Creating file...")
        list_offsets_in_info(block, fname)

    start_time = datetime.now()
    print(f"[{start_time.strftime('%H:%M:%S.%f')}] Fetching protein names for {len(ids)} results...")

    offsets = load_offsets_in_info(fname)

    now = datetime.now()
    print(f"[{now.strftime('%H:%M:%S.%f')}] Fetched offsets in {YELLOW}{str(now - start_time)}{RESET}.")

    # TaxID info
    taxid_info: list = []
    if "species.tsv" not in os.listdir(INDEX_PATH):
        print(f"{YELLOW}WARNING: {RESET} TaxID info file not found in {path.abspath(path.join(INDEX_PATH, 'taxid_sorted_by_protid.tsv'))}. Creating file...")
        
        # Species name info
        with open(path.join(MAPS_PATH, "map_name_to_taxid.csv"), "r") as fs:
            taxid_name_map = {int(split[1]): split[0] for split in map(lambda x: x.split(','), fs.read().splitlines()[1:])}
        print(f"[{now.strftime('%H:%M:%S.%f')}] Fetched species names in {YELLOW}{str(datetime.now() - now)}{RESET}.")

        num_records = len(data) // 16

        for i in range(num_records):
            offset = i * 16
            taxid =         int.from_bytes(data[offset:offset+4], byteorder='little')
            #dirst_prot_id =    int.from_bytes(data[offset+4:offset+8], byteorder='little')
            #first_file_id = int.from_bytes(data[offset+8:offset+10], byteorder='little')
            last_prot_id =     int.from_bytes(data[offset+10:offset+14], byteorder='little')
            #last_file_id =  int.from_bytes(data[offset+14:offset+16], byteorder='little')
            taxid_info.append([taxid, taxid_name_map.get(taxid, "Unknown"), last_prot_id])
        
        taxid_info.sort(key=lambda x: x[2])


        with open(path.join(INDEX_PATH, "species.tsv"), "w") as fs:
            fs.write("taxid\tspecies_name\tlast_prot_id\n")
            for taxid, species_name, last_prot_id in taxid_info:
                fs.write(f"{taxid}\t{species_name}\t{last_prot_id}\n")
    else:
        with open(path.join(INDEX_PATH, "species.tsv"), "r") as fs:
            taxid_info = [line.split("\t") for line in fs.read().splitlines()[1:]]
        
    print(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Fetched TaxID info in {YELLOW}{str(datetime.now() - now)}{RESET}.")
    now = datetime.now()

    # Sort ids
    enum = [list(x) for x in enumerate(ids)]
    enum.sort(key=lambda x: x[1])

    fs = open(path.join(INDEX_PATH, "proteins.tsv"), "r", encoding="utf-8")

    current_block = 0
    current_block_len = offsets[current_block + 1]
    current_block_offset = 0
    current_block_data = [x.split("\t") for x in fs.read(current_block_len).splitlines()]

    current_taxid_ptr = 0

    results = []
    for rank, prot_id in enum:
        #print(f"Current block: [{current_block * block}, {(current_block + 1) * block - 1}] <- {prot_id}")
        # get taxid
        taxid, species_name, last_prot_id = taxid_info[current_taxid_ptr]
        last_prot_id = int(last_prot_id)

        while prot_id > last_prot_id:
            current_taxid_ptr += 1
            taxid, species_name, last_prot_id = taxid_info[current_taxid_ptr]
            last_prot_id = int(last_prot_id)

        # seek correct block while adding offsets
        while prot_id > (current_block + 1) * block - 1:
            current_block += 1
            current_block_offset += current_block_len
            current_block_len = offsets[current_block + 1]
            current_block_data = None

            #print(f"Current block ({current_block}: ???): [{current_block * block}, {current_block * block + block}?]")

        if not current_block_data:
            #print(f"Reading block [{current_block * block}, {(current_block + 1) * block - 1}]...")
            fs.seek(current_block_offset)
            current_block_data = [x.split("\t") for x in fs.read(current_block_len).splitlines()]

        #print(f"Current block ({current_block}: {len(current_block_data)}): [{current_block * block}, {current_block * block + len(current_block_data)}]")
        #print(f"Current id {prot_id} = {current_block * block} + {prot_id - current_block * block}")
        try:
            results.append((rank, [prot_id] + current_block_data[prot_id - current_block * block] + [int(taxid), species_name]))
        except IndexError:
            print(f"{YELLOW}WARNING:{RESET} Attempt to read info for non-registered protein #{prot_id}. Continuing with previous proteins.")
            break
    fs.close()
    
    # resort by rank
    results.sort(key=lambda x: x[0])

    now = datetime.now()
    print(f"[{now.strftime('%H:%M:%S.%f')}] Fetched information in {YELLOW}{str(now - start_time)}{RESET}.")
    return [x[1] for x in results]        


def load_offsets_in_info(fname="protein_offsets.bin") -> list:
    offsets = []
    with open(path.join(MAPS_PATH, fname), "rb") as fs:
        buffer = fs.read(4)
        while buffer:
            offsets.append(int.from_bytes(buffer, "little"))
            buffer = fs.read(4)

    return offsets


def list_offsets_in_info(block: int = 550, fname="protein_offsets.bin") -> None:
    start_time = datetime.now()
    print(f"[{start_time.strftime('%H:%M:%S.%f')}] Fetching protein names...")

    lines: list
    with open(path.join(INDEX_PATH, "proteins.tsv"), "r") as fs:
        lines = fs.readlines()

    now = datetime.now()
    print(f"[{now.strftime('%H:%M:%S.%f')}] Fetched protein names in {YELLOW}{str(now - start_time)}{RESET}.")

    total_offset = 0
    block_countdown = 0
    #block_ctr = 0
    with open(path.join(MAPS_PATH, fname), "wb") as fs:
        for i in range(len(lines)):
            print_progress_bar(i, len(lines), suffix=f"Processing line {i} of {len(lines)}...")
            offset = len(lines[i])
            if i >= len(lines) - 1:
                total_offset += offset
            if block_countdown <= 0 or i >= len(lines) - 1:
                fs.write(total_offset.to_bytes(4, "little"))
                #print(f"Block %4d: %4d lines, %7d bytes -- last line: \"%s\""%(block_ctr, block - block_countdown, total_offset, lines[i]))
                #block_ctr += 1
                block_countdown = block
                total_offset = 0
            block_countdown -= 1
            total_offset += offset

    now = datetime.now()
    print(f"[{now.strftime('%H:%M:%S.%f')}] File created in {YELLOW}{str(now - start_time)}{RESET}.")


def load_taxid_info_from_bin_file(data: bytes, taxid: int) -> tuple[int, int, int, int] | None:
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


def get_protein_length(prot_id):
    with open(f"maps/index_{METADATA_FILE_COUNT}-lengths.bin", "rb") as fs:
        fs.seek(2*prot_id)
        #print(int.from_bytes(fs.read(2), byteorder="little"))


if __name__ == "__main__":
    import random as rd
    from constants import MAX_PROTEINS
    test_results = [rd.randrange(0, MAX_PROTEINS) for _ in range(1000)]
    with open(path.join(MAPS_PATH, "map_taxid.bin"), "rb") as fs:
        taxid_file_data = fs.read()

    test_info = get_protein_info_from_ids(test_results, taxid_file_data)
    show_info(test_info, 10)

    exit(0)
    clear = False
    while not clear:
        bucket_name = input("Enter google bucket name (blank for \"tpadf_metadata_1\"): ")
        if not bucket_name:
            bucket_name = "tpadf_metadata_1"
        
        num_files = input(f"Enter number of files (leave blank for {METADATA_FILE_COUNT}): ")
        if num_files:
            num_files = int(num_files)
        else:
            num_files = METADATA_FILE_COUNT

        save_dir = input(f"Enter directory path (leave blank for {os.path.abspath(MAPS_PATH)}): ")
        if not save_dir:
            save_dir = MAPS_PATH

        if input("Proceed with map creation? y/N") == "y":
            clear = True

    map_prot_ids(bucket_name, num_files, save_dir, output_binary=True)
    map_taxids(bucket_name, num_files, save_dir)
