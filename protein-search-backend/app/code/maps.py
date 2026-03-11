import gzip
from google.cloud import storage
from os import path
from datetime import datetime
import logging

logger = logging.getLogger(__name__)
import os
try:
    from ..code.constants import METADATA_FILE_COUNT, MAPS_PATH, METADATA_FILE_COUNT, print_progress_bar, calculate_eta, INDEX_PATH, YELLOW, RESET
except:
    from constants import METADATA_FILE_COUNT, MAPS_PATH, METADATA_FILE_COUNT, print_progress_bar, calculate_eta, INDEX_PATH, YELLOW, RESET


# Translation functions
def bin2txt_lengths(bin_file: str, output_file: str) -> None:
    """Reads a binary file containing protein length distributions and writes it to a human-readable text file.
    Format: <uint32 taxid><uint32 first_line><uint16 first_file_id><uint32 last_line><uint16 last_file_id>

    Args:
        bin_file (str): Path to the binary file.
        output_file (str): Path to the output text file.
    """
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
    """Reads a binary file containing taxid mapping information and writes it to a CSV file.
    Format: <uint32 taxid><uint32 first_line><uint16 first_file_id><uint32 last_line><uint16 last_file_id>

    Args:
        bin_file (str): Path to the binary file.
        output_file (str): Path to the output CSV file.
        sep (str, optional): Separator for CSV fields. Defaults to ",".
    """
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
    """Converts a CSV file containing taxid mapping information to a binary file.

    Args:
        csv_file (str): Path to the input CSV file.
        bin_file (str): Path to the output binary file.
        sep (str, optional): Separator for CSV fields. Defaults to ",".
    """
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
    

def map_taxids(bucket_name: str, num_files: int = METADATA_FILE_COUNT, output_dir: str = MAPS_PATH, output_binary: bool = True) -> None:
    f"""
    Scans metadata files sequentially to generate a map of first and last occurrences of each taxid.

    Args:
        bucket_name (str): Name of the Google Cloud Storage bucket containing metadata files.
        num_files (int, optional): Number of metadata files to process. Defaults to {METADATA_FILE_COUNT}.
        output_dir (str, optional): Directory to save the output map files. Defaults to {MAPS_PATH}.
        output_binary (bool, optional): Whether to save the map in binary format. If False, saves as CSV. Defaults to True.
    """
    start_time = datetime.now()
    storage_client: storage.Client = storage.Client.create_anonymous_client()
    bucket: storage.Bucket = storage_client.get_bucket(bucket_name)
    logger.info(f"Connected to bucket \"{bucket.name}\".")

    iterator = bucket.list_blobs()
    files = [blob.name for blob in iterator if blob.name.startswith("metadata-")]
    files = files[:num_files]
    files.sort()

    taxid_map = {}
    name_to_taxid_map = {}
    last_taxid = None
    prot_id = 0

    logger.info(f"Processing {len(files)} files sequentially...")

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

    logger.info(f"Processing completed. {len(taxid_map)} unique taxids found. Saving to file...")
    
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


def get_protein_info_from_ids(ids: list, taxid_file_data: bytes | str, block: int = 550, fname: str = "protein_offsets.bin", scores: list = None) -> list:
    """Fetches protein information (name, description, taxid, species) for a list of protein IDs.

    Args:
        ids (list): List of numeric protein IDs to fetch information for.
        taxid_file_data (bytes | str): The raw data or path to the taxid mapping file.
        block (int, optional): The number of proteins per block in the protein offsets file. Defaults to 550.
        fname (str, optional): The name of the protein offsets file. Defaults to "protein_offsets.bin".

    Returns:
        list: A list of lists containing the rank and protein information for each requested ID.
    """
    start_time = datetime.now()
    logger.info(f"[{datetime.now().strftime('%H:%M:%S.%f')}] Fetching protein information for {len(ids)} proteins...")

    # Protein names/descriptions
    offsets = fetch_protein_offsets(block, fname)

    # TaxIDs/Species names
    taxid_info = fetch_species_tsv(taxid_file_data)

    now = datetime.now()
    logger.info(f"[{now.strftime('%H:%M:%S.%f')}] Fetched TaxID and species info in {YELLOW}{str(now - start_time)}{RESET}.")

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
        try:
            while prot_id > (current_block + 1) * block - 1:
                current_block += 1
                current_block_offset += current_block_len
                current_block_len = offsets[current_block + 1]
                current_block_data = None
        except IndexError:
            logger.warning(f"WARNING: Attempt to read info for non-registered protein #{prot_id}. Continuing with previous proteins.")
            break
            #print(f"Current block ({current_block}: ???): [{current_block * block}, {current_block * block + block}?]")

        if not current_block_data:
            #print(f"Reading block [{current_block * block}, {(current_block + 1) * block - 1}]...")
            fs.seek(current_block_offset)
            current_block_data = [x.split("\t") for x in fs.read(current_block_len).splitlines()]

        #print(f"Current block ({current_block}: {len(current_block_data)}): [{current_block * block}, {current_block * block + len(current_block_data)}]")
        #print(f"Current id {prot_id} = {current_block * block} + {prot_id - current_block * block}")
        try:
            current_block_info = current_block_data[prot_id - current_block * block]
            results.append((rank, {
                #(rank, [prot_id] + current_block_data[prot_id - current_block * block] + [int(taxid), species_name])
                'rank': rank,
                'prot_id': prot_id,
                'prot_name': current_block_info[0],
                'prot_desc': current_block_info[1],
                'taxid': int(taxid),
                'species': species_name
            }))
        except IndexError:
            logger.warning(f"WARNING: Attempt to read info for non-registered protein #{prot_id}. Continuing with previous proteins.")
            break
    fs.close()
    
    # resort by rank
    results.sort(key=lambda x: x[0])
    results = [x[1] for x in results]

    now = datetime.now()
    logger.info(f"[{now.strftime('%H:%M:%S.%f')}] Fetched information in {YELLOW}{str(now - start_time)}{RESET}.")
    if scores:
        for i in range(len(results)):
            results[i]['score'] = scores[i]

    return results


def fetch_protein_offsets(block: int = 550, fname: str = "protein_offsets.bin") -> list:
    """Loads meta information to parse the proteins.tsv file from the protein offsets file and creates it if it doesn't exist.

    Args:
        block (int, optional): block size used in the protein offsets file (number of proteins per block). Defaults to 550.
        fname (str, optional): The name of the protein offsets file. Defaults to "protein_offsets.bin".

    Returns:
        list: A list of integers representing the byte offsets for each block in the protein file.
    """
    start_time = datetime.now()
    logger.info(f"[{start_time.strftime('%H:%M:%S.%f')}] Fetching protein names and descriptions...")

    if fname not in os.listdir(MAPS_PATH):
        logger.warning(f"{YELLOW}WARNING: {RESET} Protein name offset file not found in {path.abspath(path.join(MAPS_PATH, fname))}. Creating file...")
        
        now2 = datetime.now()
        logger.info(f"[{now.strftime('%H:%M:%S.%f')}] Fetching protein names...")

        lines: list
        with open(path.join(INDEX_PATH, "proteins.tsv"), "r") as fs:
            lines = fs.readlines()

        now = datetime.now()
        logger.info(f"[{now.strftime('%H:%M:%S.%f')}] Fetched protein names in {YELLOW}{str(now - now2)}{RESET}.")

        total_offset = 0
        block_countdown = 0
        #block_ctr = 0
        with open(path.join(MAPS_PATH, fname), "wb") as fs:
            for i in range(len(lines)):
                if i % 100000 == 0:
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
        logger.info(f"[{now.strftime('%H:%M:%S.%f')}] File created in {YELLOW}{str(now - now2)}{RESET}.")

    offsets = []
    with open(path.join(MAPS_PATH, fname), "rb") as fs:
        buffer = fs.read(4)
        while buffer:
            offsets.append(int.from_bytes(buffer, "little"))
            buffer = fs.read(4)

    now = datetime.now()
    logger.info(f"[{now.strftime('%H:%M:%S.%f')}] Fetched protein names and descriptions in {YELLOW}{str(now - start_time)}{RESET}.")

    return offsets


def fetch_species_tsv(taxid_file_data: bytes | str, fname: str = 'species.tsv') -> list:
    """Loads species names and TaxIDs from species.tsv file or creates it from the taxid mapping file if it doesn't exist.

    Args:
        taxid_file_data (bytes | str): The raw data or path to the taxid mapping file.
        fname (str, optional): The name of the species info file. Defaults to 'species.tsv'.

    Raises:
        TypeError: If the taxid_file_data is not of type bytes or str, an error is raised indicating an issue with reading the taxid file.

    Returns:
        list: A list of lists containing taxid, species name, and last protein ID for each species.
    """
    start_time = datetime.now()
    logger.info(f"[{start_time.strftime('%H:%M:%S.%f')}] Fetching species names and TaxIDs...")
    if type(taxid_file_data) == str:
        f = open(taxid_file_data, "rb")
        taxid_file_data = f.read()
        f.close()
    
    if type(taxid_file_data) != bytes:
        raise TypeError(f"Error reading taxid file: Expected bytes, got {type(taxid_file_data)}")

    taxid_info: list = []
    if fname not in os.listdir(INDEX_PATH):
        logger.info(f"{YELLOW}WARNING: {RESET} TaxID info file not found in {path.abspath(path.join(INDEX_PATH, fname))}. Creating file...")
        
        # Species name info
        with open(path.join(MAPS_PATH, "map_name_to_taxid.csv"), "r") as fs:
            taxid_name_map = {int(split[1]): split[0] for split in map(lambda x: x.split(','), fs.read().splitlines()[1:])}
        
        now = datetime.now()
        logger.info(f"[{now.strftime('%H:%M:%S.%f')}] Fetched species names in {YELLOW}{str(now - start_time)}{RESET}.")

        num_records = len(taxid_file_data) // 16

        for i in range(num_records):
            offset = i * 16
            taxid =         int.from_bytes(taxid_file_data[offset:offset+4], byteorder='little')
            #dirst_prot_id =    int.from_bytes(data[offset+4:offset+8], byteorder='little')
            #first_file_id = int.from_bytes(data[offset+8:offset+10], byteorder='little')
            last_prot_id =     int.from_bytes(taxid_file_data[offset+10:offset+14], byteorder='little')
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

    now = datetime.now()
    logger.info(f"[{now.strftime('%H:%M:%S.%f')}] Fetched species names and TaxIDs in {YELLOW}{str(now - start_time)}{RESET}.")
    return taxid_info


def load_taxid_info_from_bin_file(data: bytes, taxid: int) -> tuple[int, int, int, int] | None:
    """Loads TaxID information from the binary file data.

    Args:
        data (bytes): The raw binary data containing TaxID information.
        taxid (int): The TaxID to search for.

    Returns:
        tuple[int, int, int, int] | None: A tuple containing (first_line, first_file_id, last_line, last_file_id) if the taxid is found, otherwise None.
    """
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


if __name__ == "__main__":
    def test():
        import random as rd
        from constants import MAX_PROTEINS, show_info
        test_results = [rd.randrange(0, MAX_PROTEINS) for _ in range(1000)]
        taxid_file_data: bytes
        with open(path.join(MAPS_PATH, "map_taxid.bin"), "rb") as fs:
            taxid_file_data = fs.read()

            test_info = get_protein_info_from_ids(test_results, taxid_file_data)
            show_info(test_info, 10)
        
        exit(0)

    # test()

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

    #map_prot_ids(bucket_name, num_files, save_dir, output_binary=True)
    map_taxids(bucket_name, num_files, save_dir)
