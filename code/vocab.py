# Usage: python3 code/vocab.py xxx.tar yyy.index
import tarfile,os,sys,gzip,time,pickle

def create_index(tar_fname: str, index_fname: str) -> None:
    # array indexed by id of (protein_name, gz, sequence)
    proteins_array = []
    protein_id = 0

    # map from protein_name to id
    proteins_map = {}

    # map from term to map from position to set of protein_ids
    unigram_map = {}
    bigram_map = {}
    trigram_map = {}
    fourgram_map = {}

    # frequency counts
    unigrams = {}
    bigrams = {}
    trigrams = {}
    fourgrams = {}

    input_filename = tar_fname
    tar = tarfile.open(input_filename)
    for member in tar.getmembers():
        if member.name.endswith('.cif.gz'):
            f = tar.extractfile(member)
            gz = f.read()
            text = gzip.decompress(gz).decode()
            sections = text.split("#")

            entry_id = sections[1]
            
            with open("indexes/test.txt", "w") as fs:
                fs.write(text)
            find_entry = False
            find_length = False
            find_seq = False
            find_semi = False
            for word in words:
                match word:
                    case '_entry.id':
                        find_entry = True
                        continue
                    case '_ma_target_ref_db_details.seq_db_align_end':
                        find_length = True
                        continue
                    case '_entity_poly.pdbx_seq_one_letter_code_can':
                        find_seq = True
                        continue
                    case ';':
                        find_seq = False
                        continue
                if find_entry:
                    entry = word
                    find_entry = False
                elif find_length:
                    seq_length = int(word)
                    find_length = False
                elif find_seq:
                    if word[0] == ';':
                        seq = word[1:]
                        find_semi = True
                    elif find_semi:
                        seq += word
                    else:
                        seq = word
                        find_seq = False

            position = 0
            prev_3 = ''
            prev_2 = ''
            prev_1 = ''
            for un in seq:
                if un in unigrams:
                    unigrams[un] += 1
                else:
                    unigrams[un] = 1
                if un in unigram_map:
                    if position in unigram_map[un]:
                        unigram_map[un][position].add(protein_id)
                    else:
                        unigram_map[un][position] = set([protein_id])
                else:
                    unigram_map[un] = {position : set([protein_id])}

                if position > 0:
                    bi = prev_1 + un
                    if bi in bigrams:
                        bigrams[bi] += 1
                    else:
                        bigrams[bi] = 1
                    if bi in bigram_map:
                        if position-1 in bigram_map[bi]:
                            bigram_map[bi][position-1].add(protein_id)
                        else:
                            bigram_map[bi][position-1] = set([protein_id])
                    else:
                        bigram_map[bi] = {position-1 : set([protein_id])}
                if position > 1:
                    tri = prev_2 + bi
                    if tri in trigrams:
                        trigrams[tri] += 1
                    else:
                        trigrams[tri] = 1
                    if tri in trigram_map:
                        if position-2 in trigram_map[tri]:
                            trigram_map[tri][position-2].add(protein_id)
                        else:
                            trigram_map[tri][position-2] = set([protein_id])
                    else:
                        trigram_map[tri] = {position-2 : set([protein_id])}
                if position > 2:
                    four = prev_3 + tri
                    if four in fourgrams:
                        fourgrams[four] += 1
                    else:
                        fourgrams[four] = 1
                    if four in fourgram_map:
                        if position-3 in fourgram_map[four]:
                            fourgram_map[four][position-3].add(protein_id)
                        else:
                            fourgram_map[four][position-3] = set([protein_id])
                    else:
                        fourgram_map[four] = {position-3 : set([protein_id])}
                prev_3 = prev_2
                prev_2 = prev_1
                prev_1 = un
                position += 1

            if len(seq) != seq_length:
                print(f'ERROR: {len(seq)} != {seq_length}')
            proteins_array.append((entry, member.name, seq))
            proteins_map[entry] = protein_id
            protein_id += 1
            #print(f'{member.name} {entry} {seq_length:6} {seq}')

    tar.close()

    # Save index info in file
    index_info = (proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map)
    output_filename = index_fname
    f = open(output_filename, 'wb')
    pickle.dump(index_info, f)
    f.close()

    #print('unigrams:')
    #for un, freq in sorted(unigrams.items(), key=lambda it:it[1], reverse=True):
    #    print(f'{un} {freq}')

    #print('bigrams:')
    #for bi, freq in sorted(bigrams.items(), key=lambda it:it[1], reverse=True):
    #    print(f'{bi} {freq}')

    #print('trigrams:')
    #for tri, freq in sorted(trigrams.items(), key=lambda it:it[1], reverse=True):
    #    print(f'{tri} {freq}')

    #print('unigram_map')
    #for un, pos_map in sorted(unigram_map.items()):
    #    for pos, pos_set in sorted(pos_map.items()):
    #        print(f'{un}[{pos}] = (', end='')
    #        for protein_id in pos_set:
    #            print(f'{proteins_array[protein_id][0]}', end=',')
    #        print(')')


if __name__ == '__main__':
    input_filename = sys.argv[1]
    output_filename = sys.argv[2]

    create_index(input_filename, output_filename)