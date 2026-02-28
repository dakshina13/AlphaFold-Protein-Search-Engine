use anyhow::{Context, Result};
use glob::glob;
use protein_search::engine::*;
use rustyline::error::ReadlineError;
use rustyline::DefaultEditor;

#[tokio::main]
async fn main() -> Result<()> {
    let mut root = "index_1".to_string();
    let mut metadata_dir = "data".to_string();
    let gcs_bucket = "tpadf_metadata_1";

    let args: Vec<String> = std::env::args().collect();
    if args.len() > 2 {
        let root = &args[1];
        let query = &args[2];
        let limit = args.get(3).and_then(|s| s.parse::<usize>().ok());

        let ws =
            WildcardSearcher::new(root).context(format!("Failed to load index from {}", root))?;
        let start = std::time::Instant::now();
        let m = ws.search(query, limit).context("Search failed")?;
        println!(
            "Found {} matches in {:?}\nFirst IDs: {:?}",
            m.len(),
            start.elapsed(),
            &m[..m.len().min(10)]
        );
        return Ok(());
    }

    let mut rl = DefaultEditor::new()?;
    println!("Protein Sequence CLI");
    println!("Current Index Root: {}", root);
    println!("Current Metadata Dir: {}", metadata_dir);
    println!("Commands: set_index_root <path>, set_metadata_dir <path>, index_local, build_cache [limit], index_gcs [limit], index_gcs_1 [limit], index_gcs_2 [limit], search <query> [limit], rank <query> [limit], check_index [root], exit");

    loop {
        let readline = rl.readline(">> ");
        match readline {
            Ok(line) => {
                let input = line.trim();
                if input.is_empty() {
                    continue;
                }
                let _ = rl.add_history_entry(input);

                if input == "exit" {
                    break;
                } else if input.starts_with("set_index_root ") {
                    root = input[15..].trim().to_string();
                    println!("Index root set to: {}", root);
                } else if input.starts_with("set_metadata_dir ") {
                    metadata_dir = input[17..].trim().to_string();
                    println!("Metadata dir set to: {}", metadata_dir);
                } else if input == "index_local" {
                    let pattern = format!("{}/metadata-*.gz", metadata_dir);
                    let files: Vec<String> = glob(&pattern)?
                        .filter_map(Result::ok)
                        .map(|p| p.to_string_lossy().into_owned())
                        .collect();
                    if files.is_empty() {
                        println!(
                            "No metadata files found in {} matching pattern {}",
                            metadata_dir, pattern
                        );
                        continue;
                    }
                    create_index_multi(&files, &root).await?;
                } else if input.starts_with("build_cache") {
                    let parts: Vec<&str> = input.split_whitespace().collect();
                    match list_gcs_objects(gcs_bucket) {
                        Ok(files) => {
                            let mut files = files;
                            if let Some(l) = parts.get(1).and_then(|s| s.parse::<usize>().ok()) {
                                files.truncate(l);
                            }
                            println!("Running build_cache for {} files from GCS...", files.len());
                            create_sequence_cache(&files, &root).await?;
                        }
                        Err(e) => println!("Error listing GCS objects from {}: {}", gcs_bucket, e),
                    }
                } else if input.starts_with("index_gcs_1") {
                    let parts: Vec<&str> = input.split_whitespace().collect();
                    match list_gcs_objects(gcs_bucket) {
                        Ok(files) => {
                            let mut files = files;
                            if let Some(l) = parts.get(1).and_then(|s| s.parse::<usize>().ok()) {
                                files.truncate(l);
                            }
                            println!("Running index_gcs_1 (part 1: unigram, bigram, trigram)...");
                            create_index_part1(&files, &root).await?;
                        }
                        Err(e) => println!("Error listing GCS objects from {}: {}", gcs_bucket, e),
                    }
                } else if input.starts_with("index_gcs_2") {
                    let parts: Vec<&str> = input.split_whitespace().collect();
                    match list_gcs_objects(gcs_bucket) {
                        Ok(files) => {
                            let mut files = files;
                            if let Some(l) = parts.get(1).and_then(|s| s.parse::<usize>().ok()) {
                                files.truncate(l);
                            }
                            println!("Running index_gcs_2 (part 2: fourgram)...");
                            create_index_part2(&files, &root).await?;
                        }
                        Err(e) => println!("Error listing GCS objects from {}: {}", gcs_bucket, e),
                    }
                } else if input.starts_with("index_gcs") {
                    let parts: Vec<&str> = input.split_whitespace().collect();
                    match list_gcs_objects(gcs_bucket) {
                        Ok(files) => {
                            let mut files = files;
                            if let Some(l) = parts.get(1).and_then(|s| s.parse::<usize>().ok()) {
                                files.truncate(l);
                            }
                            println!("Running index_gcs (full index)...");
                            create_index_multi(&files, &root).await?;
                        }
                        Err(e) => println!("Error listing GCS objects from {}: {}", gcs_bucket, e),
                    }
                } else if input.starts_with("search ") {
                    let rest = input[7..].trim();
                    if rest.is_empty() {
                        continue;
                    }
                    let parts: Vec<&str> = rest.split_whitespace().collect();
                    let (query, limit_str) = if parts.len() > 1
                        && parts.last().unwrap().parse::<usize>().is_ok()
                    {
                        (
                            rest[..rest.len() - parts.last().unwrap().len()].trim(),
                            Some(parts.last().unwrap()),
                        )
                    } else {
                        (rest, None)
                    };
                    let limit = limit_str.and_then(|s| s.parse::<usize>().ok());

                    match WildcardSearcher::new(&root) {
                        Ok(ws) => {
                            let start = std::time::Instant::now();
                            match ws.search(query, limit) {
                                Ok(m) => {
                                    println!(
                                        "Found {} matches in {:?}\nFirst IDs: {:?}",
                                        m.len(),
                                        start.elapsed(),
                                        &m[..m.len().min(10)]
                                    );
                                }
                                Err(e) => println!("Search error: {}", e),
                            }
                        }
                        Err(e) => println!("Error loading index from {}: {}", root, e),
                    }
                } else if input.starts_with("rank ") {
                    let rest = input[5..].trim();
                    if rest.is_empty() {
                        continue;
                    }
                    let parts: Vec<&str> = rest.split_whitespace().collect();
                    let (query, limit_str) = if parts.len() > 1
                        && parts.last().unwrap().parse::<usize>().is_ok()
                    {
                        (
                            rest[..rest.len() - parts.last().unwrap().len()].trim(),
                            Some(parts.last().unwrap()),
                        )
                    } else {
                        (rest, None)
                    };
                    let limit = limit_str
                        .and_then(|s| s.parse::<usize>().ok())
                        .unwrap_or(10);

                    match WildcardSearcher::new(&root) {
                        Ok(ws) => {
                            let start = std::time::Instant::now();
                            match ws.search_ranked(query, limit) {
                                Ok(m) => {
                                    println!("Top {} matches in {:?}", m.len(), start.elapsed());
                                    for (id, score) in m {
                                        println!("  Doc ID: {}, Score: {:.4}", id, score);
                                    }
                                }
                                Err(e) => println!("Ranking error: {}", e),
                            }
                        }
                        Err(e) => println!("Error loading index from {}: {}", root, e),
                    }
                } else if input.starts_with("check_index") {
                    let parts: Vec<&str> = input.split_whitespace().collect();
                    let target_root = if parts.len() > 1 { parts[1] } else { &root };
                    if let Err(e) = check_index_integrity(target_root) {
                        println!("Integrity check failed: {}", e);
                    }
                } else {
                    println!("Unknown command. Available commands: set_index_root, set_metadata_dir, index_local, index_gcs, index_gcs_1, index_gcs_2, search, rank, check_index, exit");
                }
            }
            Err(ReadlineError::Interrupted) => {
                println!("CTRL-C");
                break;
            }
            Err(ReadlineError::Eof) => {
                println!("CTRL-D");
                break;
            }
            Err(err) => {
                println!("Error: {:?}", err);
                break;
            }
        }
    }
    Ok(())
}
