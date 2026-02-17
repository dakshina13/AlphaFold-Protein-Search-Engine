#!/bin/bash

# Configuration
EXE="./target/debug/rust_indexer.exe"
# If running on Windows with bash (like Git Bash), the path might need adjustment
# EXE="./target/debug/rust_indexer.exe"

test_query() {
    local query=$1
    local expected_count=$2
    local expected_ids=$3

    echo "Testing query: '$query'"
    output=$($EXE "$query")
    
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
test_query "MQITLLAGGLCSSPAAFSQEAAPADNSTVRIAYLTQEVEHPPALSNLDEPPADEGLAGARLAVADNNSTGRFLKQRFDLEAVTVPIDGDPAQALRDLVAAGHRIVVLDLPGETPGALARLPEAANLLLFNAGSTDDSLRNALCAPNLLHTAPDRAMLADALAQYLAVKRWTKWLLIVGTRPEDRLYAAAVKRAAKRFGAEVVEEKTWSEDHDARRTAQAEMPVFTQGKRHDVVIVADEIGDFGDYVLYRTWEPRPVAGTQGLVPTNWHRAHEAWGAAQLQSRFKAAAQRTMLPRDHAVWAAIRAVGEAATRTRSTDPTALAAHIRGPDFTLAAFKGVPLSFRSWDGQLRQPVLLAADRSLVSVSPQDGFLHPRTELDTLGHDQPETGCRR" 1 "[478814]"

# Negative tests
test_query "" 0 ""
test_query "X" 0 ""
test_query "中" 0 ""
test_query "MQITLLAGGLCSSPAAFSQEAAPADNSTVRIAYLTQEVEHPPALSNLDEPPADEGLAGARLAVADNNSTGRFLKQRFDLEAVTVPIDGDPAQALRDLVAAGHRIVVLDLPGETPGALARLPEAANLLLFNAGSTDDSLRNALCAPNLLHTAPDRAMLADALAQYLAVKRWTKWLLIVGTRPEDRLYAAAVKRAAKRFGAEVVEEKTWSEDHDARRTAQAEMPVFTQGKRHDVVIVADEIGDFGDYVLYRTWEPRPVAGTQGLVPTNWHRAHEAWGAAQLQSRFKAAAQRTMLPRDHAVWAAIRAVGEAATRTRSTDPTALAAHIRGPDFTLAAFKGVPLSFRSWDGQLRQPVLLAADRSLVSVSPQDGFLHPRTELDTLGHDQPETGCRRX" 0 ""

echo "------------------------------------------"
echo "All tests passed successfully!"
