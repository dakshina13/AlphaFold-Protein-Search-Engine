# Usage: python3 code/search.py yyy.index
import tarfile,os,sys,gzip,time,pickle

# Load the index from file and run queries
filename = sys.argv[1]
f = open(filename, 'rb')
(proteins_array, proteins_map, unigram_map, bigram_map, trigram_map, fourgram_map) = pickle.load(f)
f.close()

def print_protein_set(pos, pos_set):
    comma = ''
    for id in pos_set:
        print(f'{comma}{proteins_array[id][0]}[{pos}]', end='')
        comma = ','

def find_unigram(pos, un):
    if un in unigram_map and pos in unigram_map[un]:
        return unigram_map[un][pos]
    else:
        return set([])

def find_bigram(pos, bi):
    if bi in bigram_map and pos in bigram_map[bi]:
        return bigram_map[bi][pos]
    else:
        return set([])

def find_trigram(pos, tri):
    if tri in trigram_map and pos in trigram_map[tri]:
        return trigram_map[tri][pos]
    else:
        return set([])

def find_fourgram(pos, four):
    if four in fourgram_map and pos in fourgram_map[four]:
        return fourgram_map[four][pos]
    else:
        return set([])

def find_subseq(pos, phrase):
    match len(phrase):
        case 1:
            return find_unigram(pos, phrase)
        case 2:
            return find_bigram(pos, phrase)
        case 3:
            return find_trigram(pos, phrase)
        case 4:
            return find_fourgram(pos, phrase)
        case _:
            four = phrase[:4]
            rest = phrase[4:]
            pos_set = find_fourgram(pos, four)
            if len(pos_set) > 0:
                pos_set = pos_set.intersection(find_subseq(pos + 4, rest))
            return pos_set

def find_seq(phrase):
    four = phrase[:4]
    pos_map = fourgram_map[four]
    print(f'{phrase} = (', end='')
    for pos in sorted(pos_map):
        pos_set = find_subseq(pos, phrase)
        if len(pos_set) > 0:
            print_protein_set(pos, pos_set)
    print(')')

if __name__ == '__main__':
    elapsed_time = -time.perf_counter()
    find_seq('EIPE')
    elapsed_time += time.perf_counter()
    print(f'indexed search time {elapsed_time * 1000000:.0f} us')

    elapsed_time = -time.perf_counter()
    find_seq('MIPIKRSSRRWKKKGRMRWKWYKKRLRRLKRERKRARS')
    elapsed_time += time.perf_counter()
    print(f'indexed search time {elapsed_time * 1000000:.0f} us')
