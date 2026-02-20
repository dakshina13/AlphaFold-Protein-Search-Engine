use anyhow::{Result, Context};
use tokio::io::{AsyncBufReadExt, BufReader};
use glob::glob;
use protein_search::engine::*;

#[tokio::main]
async fn main() -> Result<()> {
    // Set a more sensible default for Linux, or use current directory
    let mut root = "index_1".to_string();
    let mut metadata_dir = "data".to_string();
    
    let args: Vec<String> = std::env::args().collect();
    if args.len() > 2 {
        let root = &args[1]; 
        let query = &args[2]; 
        let limit = args.get(3).and_then(|s| s.parse::<usize>().ok());
        
        let ws = WildcardSearcher::new(root).context(format!("Failed to load index from {}", root))?;
        let start = std::time::Instant::now();
        let m = ws.search(query, limit).context("Search failed")?;
        println!("Found {} matches in {:?}\nFirst IDs: {:?}", m.len(), start.elapsed(), &m[..m.len().min(10)]);
        return Ok(());
    }

    let mut stdin = BufReader::new(tokio::io::stdin()).lines();
    println!("Protein Sequence CLI");
    println!("Current Index Root: {}", root);
    println!("Current Metadata Dir: {}", metadata_dir);
    println!("Commands: set_index_root <path>, set_metadata_dir <path>, index_local, index_gcs <bucket>, search <query> [limit], rank <query> [limit], exit");
    
    while let Some(line) = stdin.next_line().await? {
        let input = line.trim();
        if input.is_empty() { continue; }
        
        if input == "exit" { break; }
        else if input.starts_with("set_index_root ") { 
            root = input[15..].trim().to_string(); 
            println!("Index root set to: {}", root);
        }
        else if input.starts_with("set_metadata_dir ") { 
            metadata_dir = input[17..].trim().to_string(); 
            println!("Metadata dir set to: {}", metadata_dir);
        }
        else if input == "index_local" {
            let pattern = format!("{}/metadata-*.gz", metadata_dir);
            let files: Vec<String> = glob(&pattern)?.filter_map(Result::ok).map(|p| p.to_string_lossy().into_owned()).collect();
            if files.is_empty() {
                println!("No metadata files found in {} matching pattern {}", metadata_dir, pattern);
                continue;
            }
            create_index_multi(&files, &root).await?;
        } else if input.starts_with("index_gcs ") {
            let parts: Vec<&str> = input.split_whitespace().collect();
            if parts.len() < 2 { continue; }
            match list_gcs_objects(parts[1]) {
                Ok(files) => {
                    let mut files = files;
                    if let Some(l) = parts.get(2).and_then(|s| s.parse::<usize>().ok()) { files.truncate(l); }
                    create_index_multi(&files, &root).await?;
                }
                Err(e) => println!("Error listing GCS objects: {}", e),
            }
        } else if input.starts_with("search ") {
            let parts: Vec<&str> = input[7..].split_whitespace().collect();
            if parts.is_empty() { continue; }
            let query = parts[0];
            let limit = parts.get(1).and_then(|s| s.parse::<usize>().ok());
            
            match WildcardSearcher::new(&root) {
                Ok(ws) => {
                    let start = std::time::Instant::now();
                    match ws.search(query, limit) {
                        Ok(m) => {
                            println!("Found {} matches in {:?}\nFirst IDs: {:?}", m.len(), start.elapsed(), &m[..m.len().min(10)]);
                        }
                        Err(e) => println!("Search error: {}", e),
                    }
                }
                Err(e) => println!("Error loading index from {}: {}", root, e),
            }
        } else if input.starts_with("rank ") {
            let parts: Vec<&str> = input[5..].split_whitespace().collect();
            if parts.is_empty() { continue; }
            let query = parts[0];
            let limit = parts.get(1).and_then(|s| s.parse::<usize>().ok()).unwrap_or(10);
            
            match WildcardSearcher::new(&root) {
                Ok(ws) => {
                    let start = std::time::Instant::now();
                    match ws.search_ranked(query, limit) {
                        Ok(m) => {
                            println!("Top {} matches in {:?}", m.len(), start.elapsed());
                            for (id, score) in m { println!("  Doc ID: {}, Score: {:.4}", id, score); }
                        }
                        Err(e) => println!("Ranking error: {}", e),
                    }
                }
                Err(e) => println!("Error loading index from {}: {}", root, e),
            }
        } else {
            println!("Unknown command. Available commands: set_index_root, set_metadata_dir, index_local, index_gcs, search, rank, exit");
        }
    }
    Ok(())
}
