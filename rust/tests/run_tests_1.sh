#!/bin/bash

# Configuration
EXE="./target/release/rust_indexer.exe"
ROOT="./index_1"

test_query() {
    local query=$1
    local expected_count=$2
    local expected_ids=$3
    local is_rank=$4

    if [ "$is_rank" == "true" ]; then
        echo "Testing rank query: '$query'"
        output=$(echo "rank $query" | $EXE "$ROOT")
        # Extract first ID from rank output
        id=$(echo "$output" | grep -oP 'Doc ID: \K[0-9]+' | head -n 1)
        if [ "$id" == "$expected_ids" ]; then
            echo "  [PASS] Top Doc ID: $id"
        else
            echo "  [FAIL] Top Doc ID: $id (Expected: $expected_ids)"
            exit 1
        fi
    else
        echo "Testing query: '$query'"
        output=$($EXE "$ROOT" "$query")
        # Extract match count
        count=$(echo "$output" | grep -oP 'Found \K[0-9]+(?= matches)')

        if [ "$count" -eq "$expected_count" ]; then
            echo "  [PASS] Match count: $count"
        else
            echo "  [FAIL] Match count: $count (Expected: $expected_count)"
            exit 1
        fi

        # Extract first IDs
        ids=$(echo "$output" | grep -oP 'First IDs: \K\[.*\]')
        if [[ "$ids" == "$expected_ids"* ]]; then
            echo "  [PASS] First IDs: $ids"
        else
            echo "  [FAIL] First IDs: $ids (Expected to start with: $expected_ids)"
            exit 1
        fi
    fi
    echo ""
}

echo "Starting Protein Search Integration Tests..."
echo "------------------------------------------"

# Test Cases based on current index ground truth
test_query "MVK" 8980 "[44, 549, 550, 551, 552, 554, 582, 583, 584, 585]"
test_query "^M" 459128 "[0, 1, 2, 3, 4, 5, 7, 8, 9, 10]"
test_query "LL$" 2546 "[357, 930, 1371, 1440, 1468, 1514, 1543, 1695, 1740, 1804]"
test_query "M.K" 122380 "[10, 37, 38, 41, 44, 46, 47, 48, 49, 50]"
test_query "M*K" 463956 "[0, 1, 2, 3, 4, 5, 6, 7, 8, 9]"
test_query "^M.V" 22967 "[2, 9, 12, 28, 34, 41, 54, 567, 573, 771]"
test_query "^MQIT*GCRR$" 2 "[475500, 478814]"
test_query "L*A*G*S*V" 457068 "[0, 1, 2, 3, 4, 5, 6, 7, 8, 9]"
test_query "MQITLLAGGLCSSPAAFSQEAAPADNSTVRIAYLTQEVEHPPALSNLDEPPADEGLAGARLAVADNNSTGRFLKQRFDLEAVTVPIDGDPAQALRDLVAAGHRIVVLDLPGETPGALARLPEAANLLLFNAGSTDDSLRNALCAPNLLHTAPDRAMLADALAQYLAVKRWTKWLLIVGTRPEDRLYAAAVKRAAKRFGAEVVEEKTWSEDHDARRTAQAEMPVFTQGKRHDVVIVADEIGDFGDYVLYRTWEPRPVAGTQGLVPTNWHRAHEAWGAAQLQSRFKAAAQRTMLPRDHAVWAAIRAVGEAATRTRSTDPTALAAHIRGPDFTLAAFKGVPLSFRSWDGQLRQPVLLAADRSLVSVSPQDGFLHPRTELDTLGHDQPETGCRR" 1 "[478814]"

# Boolean tests
test_query "MVK & LL$" 67 "[5258, 6055, 8916, 9256, 13317, 16369, 17348, 22107, 22740, 23067]"
test_query "MVK | LL$" 11459 "[44, 357, 549, 550, 551, 552, 554, 582, 583, 584]"
test_query "MVK ~ LL$" 8913 "[44, 549, 550, 551, 552, 554, 582, 583, 584, 585]"
test_query "(MVK | LL$) & ^M" 11074 "[549, 550, 551, 552, 554, 582, 583, 584, 585, 586]"
test_query "(M|L).(K|S)" 433476 "[0, 1, 2, 3, 4, 5, 7, 8, 9, 10]"

# Rank tests
test_query "MVK & LL$" 0 "9256" "true"
test_query "(MVK | LL$) & ^M" 0 "62593" "true"

# Negative tests
test_query "" 0 ""
test_query "X" 0 ""
test_query "中" 0 ""
test_query "MQITLLAGGLCSSPAAFSQEAAPADNSTVRIAYLTQEVEHPPALSNLDEPPADEGLAGARLAVADNNSTGRFLKQRFDLEAVTVPIDGDPAQALRDLVAAGHRIVVLDLPGETPGALARLPEAANLLLFNAGSTDDSLRNALCAPNLLHTAPDRAMLADALAQYLAVKRWTKWLLIVGTRPEDRLYAAAVKRAAKRFGAEVVEEKTWSEDHDARRTAQAEMPVFTQGKRHDVVIVADEIGDFGDYVLYRTWEPRPVAGTQGLVPTNWHRAHEAWGAAQLQSRFKAAAQRTMLPRDHAVWAAIRAVGEAATRTRSTDPTALAAHIRGPDFTLAAFKGVPLSFRSWDGQLRQPVLLAADRSLVSVSPQDGFLHPRTELDTLGHDQPETGCRRX" 0 ""

echo "------------------------------------------"
echo "All tests passed successfully!"
