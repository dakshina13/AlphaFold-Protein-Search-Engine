METADATA_FILE_COUNT: int = 450
METADATA_COLUMNS: dict = {
    "taxId": 0,
    "organismScientificName": 1,
    "entryId": 2,
    "uniprotDescription": 3,
    "uniprotStart": 4,
    "uniprotSequence": 5,
}

INDEX_PATH = f"index_{METADATA_FILE_COUNT}"
MAPS_PATH = f"maps_{METADATA_FILE_COUNT}"
MAX_PROTEINS: int = 214683829