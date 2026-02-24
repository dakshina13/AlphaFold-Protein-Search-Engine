extern crate rayon;
extern crate memmap2;
use std::fs::File;
use std::io::{BufReader, BufWriter, Read, Write, Result};
use memmap2::MmapOptions;
use rayon::prelude::*;
use std::time::Instant;
use std::convert::TryInto;


/// Filters protein IDs using a memory-mapped file for zero-copy I/O routing.
pub fn filter_protein_ids_by_length_mmap(
    index_file: &str,
    input_ids: &[u32],
    target_min: u16,
    target_max: u16,
) -> Result<Vec<u32>> {
    let file = File::open(index_file)?;

    // 1. Memory-map the file. 
    // This is marked `unsafe` in Rust because another process modifying the file 
    // while we are reading it could cause a segmentation fault. If you control 
    // the file, this is perfectly safe.
    let mmap = unsafe { MmapOptions::new().map(&file)? };

    // Basic bounds check to ensure the file isn't empty
    if mmap.len() < 4 {
        return Ok(Vec::new());
    }

    // 2. Read header directly from the mapped memory slice (zero-copy)
    let file_min = u16::from_le_bytes(mmap[0..2].try_into().unwrap());
    let file_max = u16::from_le_bytes(mmap[2..4].try_into().unwrap());

    if target_max < file_min || target_min > file_max {
        return Ok(Vec::new());
    }

    let q_min = target_min.max(file_min);
    let q_max = target_max.min(file_max);

    // 3. Read the counts array from the mapped memory
    let counts_len = (file_max as usize) - (file_min as usize) + 1;
    let counts_start = 4;
    let counts_end = counts_start + counts_len * 4;

    let mut skip_count: u64 = 0;
    let mut match_count: u64 = 0;

    for i in 0..counts_len {
        let length = file_min as usize + i;
        let count_idx = counts_start + i * 4;
        let count = u32::from_le_bytes(
            mmap[count_idx..count_idx + 4].try_into().unwrap()
        ) as u64;

        if length < q_min as usize {
            skip_count += count;
        } else if length <= q_max as usize {
            match_count += count;
        }
    }

    if match_count == 0 {
        return Ok(Vec::new());
    }

    // 4. Define the exact byte slice of the target IDs in the mmap
    // We haven't copied a single byte of data into our own application memory yet!
    let ids_start = counts_end + (skip_count as usize) * 4;
    let ids_end = ids_start + (match_count as usize) * 4;
    let target_bytes = &mmap[ids_start..ids_end];

    // 5. Parse the targeted bytes to u32 and sort in PARALLEL
    // We only allocate heap memory for the exact subset of IDs we need to process.
    let mut valid_ids: Vec<u32> = target_bytes
        .rchunks_exact(4)
        .map(|chunk| u32::from_le_bytes(chunk.try_into().unwrap()))
        .collect();

    valid_ids.par_sort_unstable();

    // 6. Intersect the lists in PARALLEL using binary search
    let result: Vec<u32> = input_ids
        .iter()
        .filter(|&&id| valid_ids.binary_search(&id).is_ok())
        .copied()
        .collect();

    Ok(result)
}


/// Creates a binary index file for protein lengths.
/// 
/// Input: sequence of little-endian <u16> lengths. (Index represents protein ID)
/// Output: <u16> min length, <u16> max length, sequence of <u32> counts, sequence of <u32> sorted protein IDs.
pub fn create_lengths_index_from_file(input_file: &str, output_file: &str) -> Result<()> {
    println!("Creating lengths index from file {} and saving to {}...", input_file, output_file);

    // 1. Read the input binary file
    let mut f = BufReader::new(File::open(input_file)?);
    let mut data = Vec::new();
    f.read_to_end(&mut data)?;

    let num_proteins = data.len() / 2;
    let mut lengths: Vec<u16> = Vec::with_capacity(num_proteins);

    // Parse bytes into u16 (little-endian)
    for chunk in data.chunks_exact(2) {
        lengths.push(u16::from_le_bytes([chunk[0], chunk[1]]));
    }

    println!("Read lengths for {} proteins. Processing...", num_proteins);

    // 2. Enumerate to keep track of the original protein ID, and pair them: (protein_id, length)
    let mut sorted_proteins: Vec<(u32, u16)> = lengths
        .into_iter()
        .enumerate()
        .map(|(i, len)| (i as u32, len))
        .collect();

    // 3. Sort pairs by length
    sorted_proteins.sort_by_key(|&(_, length)| length);

    println!("Sorting complete.");

    // Handle edge case where the file is completely empty
    if sorted_proteins.is_empty() {
        println!("Input file was empty. No index created.");
        return Ok(());
    }

    // 4. Calculate min/max and counts
    let min_length = sorted_proteins.first().unwrap().1;
    let max_length = sorted_proteins.last().unwrap().1;

    let counts_len = (max_length as usize) - (min_length as usize) + 1;
    let mut length_counts = vec![0u32; counts_len];

    println!("Counting lengths...");
    for &(_, length) in &sorted_proteins {
        length_counts[(length - min_length) as usize] += 1;
    }

    // 5. Write binary index file
    println!("Writing binary index file...");
    let out_file = File::create(output_file)?;
    let mut writer = BufWriter::new(out_file);

    // Write min and max lengths (2 bytes each, little-endian)
    writer.write_all(&min_length.to_le_bytes())?;
    writer.write_all(&max_length.to_le_bytes())?;

    // Write the counts (4 bytes each, little-endian)
    for count in length_counts {
        writer.write_all(&count.to_le_bytes())?;
    }

    // Write the sorted protein IDs (4 bytes each, little-endian)
    for (protein_id, _) in sorted_proteins {
        writer.write_all(&protein_id.to_le_bytes())?;
    }

    // Ensure all data is flushed to the file
    writer.flush()?;
    println!("Done.");

    Ok(())
}

// Example usage
fn main() -> Result<()> {
    // You can test the function here
    //create_lengths_index_from_file("../../maps/index_1-lengths.bin", "../../maps/lengths_1.bin")?;
    let index_file = "lengths.bin";
    
    // 1. Generate the arbitrary set of input IDs (1,000,000 to 2,000,000 inclusive)
    // This creates a vector of 1,000,001 contiguous, sorted IDs.
    println!("Generating input IDs (1,000,000 to 2,000,000)...");
    let input_ids: Vec<u32> = (1_000_000..=2_000_000).collect();

    // 2. Define an arbitrary length range for the test
    let target_min: u16 = 250; 
    let target_max: u16 = 400; 

    println!("Filtering for lengths between {} and {} using memory mapping...", target_min, target_max);

    // Start the timer
    let start_time = Instant::now();

    // 3. Execute the parallelized, memory-mapped filter
    match filter_protein_ids_by_length_mmap(
        index_file,
        &input_ids,
        target_min,
        target_max,
    ) {
        Ok(matched_ids) => {
            // Stop the timer
            let duration = start_time.elapsed();

            // 4. Report the results
            println!("Operation completed in {:?}", duration);
            println!("Found {} matching protein IDs.", matched_ids.len());
            
            // Print a sample of the results (up to the first 5) to verify
            if !matched_ids.is_empty() {
                let sample_size = matched_ids.len().min(5);
                println!("First few matches: {:?}", &matched_ids[..sample_size]);
            } else {
                println!("No overlapping IDs were found in that length range.");
            }
        }
        Err(e) => {
            eprintln!("Error reading the index file: {}", e);
            eprintln!("Ensure 'lengths.bin' exists and was created by the indexing function.");
        }
    }

    Ok(())
}