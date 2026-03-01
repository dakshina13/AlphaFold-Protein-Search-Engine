from datetime import datetime

METADATA_FILE_COUNT: int = 450
METADATA_COLUMNS: dict = {
    "taxId": 0,
    "organismScientificName": 1,
    "entryId": 2,
    "uniprotDescription": 3,
    "uniprotStart": 4,
    "uniprotSequence": 5,
}

INDEX_PATH = f"data/index_{METADATA_FILE_COUNT}"
MAPS_PATH = f"data/maps_{METADATA_FILE_COUNT}"
LENGTH_BIN_PATH = f"data/maps_{METADATA_FILE_COUNT}/lengths_{METADATA_FILE_COUNT}.bin"
# INDEX_PATH = "/mnt/ssd2/index_450"
# MAPS_PATH = "/mnt/ssd1/maps_450"
# LENGTH_BIN_PATH = "/mnt/ssd1/maps_450/lengths_450.bin"
MAX_PROTEINS: int = 214683829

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
