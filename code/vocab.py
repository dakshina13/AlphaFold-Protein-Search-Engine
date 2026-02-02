# Usage: python3 code/vocab.py xxx.tar yyy.index
import tarfile,os,sys,gzip,time,pickle, json

aminoacids: list =  ["ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE", "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP", "TYR", "VAL"]
abbrev: list =      ["A",   "R",   "N",   "D",   "C",   "Q",   "E",   "G",   "H",   "I",   "L",   "K",   "M",   "F",   "P",   "S",   "T",   "W",   "Y",   "V"]

aa_map: dict = {aminoacids[i]: {"id": i, "abbrev": abbrev[i]} for i in range(len(aminoacids))}

def create_index(data_dir: str) -> tuple:
    protein_id = 0
    metadata = {}
    aa_index: dict = {aa: {} for aa in abbrev}
    name_index: dict = {}
    length_index: dict = {}
    aa_term_frequency: dict = {aa: 0 for aa in abbrev}
    
    for input_filename in os.listdir(data_dir):
        print(input_filename)
        if input_filename[-4:] != ".tar":
            continue

        tar = tarfile.open(os.path.join(data_dir, input_filename))
        for member in tar.getmembers():
            if not member.name.endswith('.cif.gz'):
                continue

            f_compressed = tar.extractfile(member).read()
            f_plaintext = gzip.decompress(f_compressed).decode()
            sections = f_plaintext.split("#")

            entry_id = sections[1].strip().split()[1]
            try:
                pdbx_description = sections[9].strip().splitlines()[3].split('\"')[1]
            except IndexError:
                pdbx_description = ""
            try:
                organism_scientific = sections[21].strip().splitlines()[5].split("\"")[1]
            except IndexError:
                organism_scientific = ""
            aminoacids_data = sections[11].strip().splitlines()
            seq = []
            seq_start_flag = False
            for line in aminoacids_data:
                if not seq_start_flag and line == "_entity_poly_seq.num":
                    seq_start_flag = True
                
                elif seq_start_flag:
                    try:
                        aa = line.split()[2]
                        seq.append(aa_map[aa]["abbrev"])
                    except:
                        break
            
            seq_length = len(seq)

            for i in range(seq_length):
                aa = seq[i]
                try:
                    aa_index[aa][protein_id].append(i)
                except KeyError:
                    aa_index[aa] |= {protein_id: [i]}

                if i < 1:
                    continue

                aa2 = seq[i-1] + aa
                try:
                    aux = aa_index[aa2]
                    try:
                        aa_index[aa2][protein_id].append(i-1)
                    except KeyError:
                        aa_index[aa2] |= {protein_id: [i-1]}
                except KeyError:
                    aa_index |= {aa2: {protein_id: [i-1]}}
                    aa_term_frequency[aa2] = 0

                if i < 2:
                    continue

                aa3 = seq[i-2] + aa2
                try:
                    aux = aa_index[aa3]
                    try:
                        aa_index[aa3][protein_id].append(i-2)
                    except KeyError:
                        aa_index[aa3] |= {protein_id: [i-2]}
                except KeyError:
                    aa_index |= {aa3: {protein_id: [i-2]}}
                    aa_term_frequency[aa3] = 0

                if i < 3:
                    continue

                aa4 = seq[i-3] + aa3
                try:
                    aux = aa_index[aa4]
                    try:
                        aa_index[aa4][protein_id].append(i-3)
                    except KeyError:
                        aa_index[aa4] |= {protein_id: [i-3]}
                except KeyError:
                    aa_index |= {aa4: {protein_id: [i-3]}}
                    aa_term_frequency[aa4] = 0

                aa_term_frequency[aa] += 1
                aa_term_frequency[aa2] += 1
                aa_term_frequency[aa3] += 1
                aa_term_frequency[aa4] += 1

            """
            metadata |= {protein_id: {
                "id": entry_id,
                "length": seq_length,
                "organism": organism_scientific,
                "name": pdbx_description,
            }}
            """
            try:
                length_index[seq_length].append(protein_id)
            except KeyError:
                length_index |= {seq_length: [protein_id]}

            name = (organism_scientific + " " + pdbx_description).lower().replace("(", "").replace(")", "").replace("-", " ").replace("/", " ").split()
            for i in range(len(name)):
                word = name[i]
                try:
                    aux = name_index[word]
                    try:
                        name_index[word][protein_id].append(i)
                    except KeyError:
                        name_index[word] |= {protein_id: [i]}
                except KeyError:
                    name_index |= {word: {protein_id: [i]}}

            protein_id += 1

    tar.close()
    return (aa_index, name_index, length_index, aa_term_frequency)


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


if __name__ == '__main__':
    try:
        input_filename = sys.argv[1]
        output_filename = sys.argv[2]

        index = create_index(input_filename)
        save_index(index, output_filename)

    except:
        index = create_index("data")
        save_index(index, "indexes/__index.index")
