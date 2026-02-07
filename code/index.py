import tarfile
import os
import sys
import gzip
import pickle
import json
from datetime import datetime, timedelta


def save_index(index: tuple, index_fname, USE_JSON: bool = False) -> None:
    # Save index info in file
    index_info = index
    output_filename = index_fname
    if USE_JSON:
        with open(output_filename + ".json", "w") as fs:
            fs.write(json.dumps(index, indent=4))
    else:
        f = open(output_filename, 'wb')
        pickle.dump(index_info, f)
        f.close()


def load_index():
    # reads index from file
    filename = sys.argv[1]
    f = open(filename, 'rb')
    (proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map) = pickle.load(f)
    f.close()
    return (proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map)


aminoacids: list =  ["ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE", "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP", "TYR", "VAL"]
abbrev: list =      ["A",   "R",   "N",   "D",   "C",   "Q",   "E",   "G",   "H",   "I",   "L",   "K",   "M",   "F",   "P",   "S",   "T",   "W",   "Y",   "V"  ]

aa_map: dict = {aminoacids[i]: {"id": i, "abbrev": abbrev[i]} for i in range(len(aminoacids))}

def map_proteins(data_dir: str) -> dict:
    proteins: set = set()

    for input_filename in os.listdir(data_dir):
        if input_filename[-4:] != ".tar":
            continue

        print("Reading file: %50s"%input_filename, end='\r')
        tar = tarfile.open(os.path.join(data_dir, input_filename))
        for member in tar.getmembers():
            if not member.name.endswith('.cif.gz'):
                continue

            f_compressed = tar.extractfile(member).read()
            f_plaintext = gzip.decompress(f_compressed).decode()
            sections = f_plaintext.split("#")

            entry_id = sections[1].strip().split()[1]
            proteins.add(entry_id)

    return {protein: id for id, protein in enumerate(proteins)}


def create_index(data_dir: str) -> tuple:
    protein_map = map_proteins(data_dir)