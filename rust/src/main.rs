use anyhow::{Result, Context};
use tokio::fs::{self, OpenOptions};
use tokio::io::{AsyncWriteExt, AsyncBufReadExt, BufReader};
use varint_rs::{VarintReader, VarintWriter};
use std::io::{Cursor, Read};
use flate2::read::GzDecoder;
use csv::Reader as CsvReader;
use std::collections::HashMap;
use chrono::Local;
use std::path::Path;
use memmap2::Mmap;
use std::fs::File as StdFile;
use std::collections::BinaryHeap;
use std::cmp::{Ordering, Reverse};
use glob::glob;
use serde::Deserialize;

macro_rules! log_info {
    ($($arg:tt)*) => {
        println!("[{}] {}", Local::now().format("%Y-%m-%d %H:%M:%S"), format!($($arg)*));
    }
}

#[derive(Deserialize)]
struct GcsListResponse {
    items: Vec<GcsItem>,
}

#[derive(Deserialize)]
struct GcsItem {
    name: String,
    #[serde(rename = "mediaLink")]
    media_link: String,
}

pub struct NgramSearcher<const N: usize> {
    data_mmap: Mmap,
    offset_mmap: Mmap,
    starts_mmap: Mmap,
    entry_size: usize,
}

impl<const N: usize> NgramSearcher<N> {
    pub fn new(ngram_name: &str, root_path: &str) -> Result<Self> {
        let data_path = Path::new(root_path).join(format!("{}.data", ngram_name));
        let offset_path = Path::new(root_path).join(format!("{}.offsets", ngram_name));
        let starts_path = Path::new(root_path).join(format!("{}.starts", ngram_name));

        let data_file = StdFile::open(&data_path).context(format!("Missing index file: {:?}", data_path))?;
        let offset_file = StdFile::open(&offset_path).context(format!("Missing index file: {:?}", offset_path))?;
        let starts_file = StdFile::open(&starts_path).context(format!("Missing index file: {:?}", starts_path))?;

        let data_mmap = unsafe { Mmap::map(&data_file)? };
        let offset_mmap = unsafe { Mmap::map(&offset_file)? };
        let starts_mmap = unsafe { Mmap::map(&starts_file)? };

        let entry_size = 2 + 8; // pos(2) + offset(8)
        Ok(Self { data_mmap, offset_mmap, starts_mmap, entry_size })
    }

    pub fn search_anywhere(&self, target_term: [u8; N]) -> Result<HashMap<u64, Vec<u16>>> {
        let mut results: HashMap<u64, Vec<u16>> = HashMap::new();
        let num_entries = self.offset_mmap.len() / self.entry_size;
        let starts = &self.starts_mmap;
        let starts_entry_size = N + 8;
        let num_unique = starts.len() / starts_entry_size;

        let mut low = 0;
        let mut high = num_unique;
        let mut found_idx = None;

        while low < high {
            let mid = low + (high - low) / 2;
            let start = mid * starts_entry_size;
            let term = &starts[start..start + N];
            match term.cmp(&target_term) {
                Ordering::Equal => { found_idx = Some(mid); break; }
                Ordering::Less => low = mid + 1,
                Ordering::Greater => high = mid,
            }
        }

        let (start_idx, end_idx) = match found_idx {
            Some(idx) => {
                let start_entry_off = idx * starts_entry_size + N;
                let start_idx = u64::from_le_bytes(starts[start_entry_off..start_entry_off + 8].try_into().unwrap()) as usize;
                let end_idx = if idx + 1 < num_unique {
                    let next_entry_off = (idx + 1) * starts_entry_size + N;
                    u64::from_le_bytes(starts[next_entry_off..next_entry_off + 8].try_into().unwrap()) as usize
                } else {
                    num_entries
                };
                (start_idx, end_idx)
            }
            None => return Ok(results),
        };

        // If we have many entries, we'll collect them all and sort to be faster than HashMap inserts
        let total_estimated_hits = (end_idx - start_idx) * 100; // heuristic

        if total_estimated_hits > 100000 {
            let mut all_hits = Vec::with_capacity(total_estimated_hits);
            for idx in start_idx..end_idx {
                let start = idx * self.entry_size;
                let pos = u16::from_le_bytes(self.offset_mmap[start..start + 2].try_into().unwrap());
                let offset = u64::from_le_bytes(self.offset_mmap[start + 2..start + 10].try_into().unwrap());

                let next_offset = if idx + 1 < num_entries {
                    u64::from_le_bytes(self.offset_mmap[(idx + 1) * self.entry_size + 2..(idx + 1) * self.entry_size + 10].try_into().unwrap())
                } else {
                    self.data_mmap.len() as u64
                };
                let length = next_offset - offset;

                let encoded_data = &self.data_mmap[offset as usize..(offset + length) as usize];
                let mut cursor = Cursor::new(encoded_data);
                let mut last_doc_id = 0;
                while (cursor.position() as usize) < encoded_data.len() {
                    let delta = cursor.read_u64_varint()?;
                    let doc_id = last_doc_id + delta;
                    all_hits.push((doc_id, pos));
                    last_doc_id = doc_id;
                }
            }
            all_hits.sort_unstable_by_key(|h| h.0);
            for (doc_id, pos) in all_hits {
                results.entry(doc_id).or_default().push(pos);
            }
        } else {
            for idx in start_idx..end_idx {
                let start = idx * self.entry_size;
                let pos = u16::from_le_bytes(self.offset_mmap[start..start + 2].try_into().unwrap());
                let offset = u64::from_le_bytes(self.offset_mmap[start + 2..start + 10].try_into().unwrap());

                let next_offset = if idx + 1 < num_entries {
                    u64::from_le_bytes(self.offset_mmap[(idx + 1) * self.entry_size + 2..(idx + 1) * self.entry_size + 10].try_into().unwrap())
                } else {
                    self.data_mmap.len() as u64
                };
                let length = next_offset - offset;

                let encoded_data = &self.data_mmap[offset as usize..(offset + length) as usize];
                let mut cursor = Cursor::new(encoded_data);
                let mut last_doc_id = 0;
                while (cursor.position() as usize) < encoded_data.len() {
                    let delta = cursor.read_u64_varint()?;
                    let doc_id = last_doc_id + delta;
                    results.entry(doc_id).or_default().push(pos);
                    last_doc_id = doc_id;
                }
            }
        }
        Ok(results)
    }

    pub fn get_term_count(&self, target_term: [u8; N]) -> usize {
        let starts = &self.starts_mmap;
        let entry_size = N + 8;
        let num_unique = starts.len() / entry_size;
        let mut low = 0;
        let mut high = num_unique;

        while low < high {
            let mid = low + (high - low) / 2;
            let start = mid * entry_size;
            let term = &starts[start..start + N];
            match term.cmp(&target_term) {
                Ordering::Equal => {
                    let start_entry_off = mid * entry_size + N;
                    let start_idx = u64::from_le_bytes(starts[start_entry_off..start_entry_off + 8].try_into().unwrap()) as usize;
                    let end_idx = if mid + 1 < num_unique {
                        let next_entry_off = (mid + 1) * entry_size + N;
                        u64::from_le_bytes(starts[next_entry_off..next_entry_off + 8].try_into().unwrap()) as usize
                    } else {
                        self.offset_mmap.len() / self.entry_size
                    };
                    return end_idx - start_idx;
                }
                Ordering::Less => low = mid + 1,
                Ordering::Greater => high = mid,
            }
        }
        0
    }

    pub fn search(&self, target_term: [u8; N], target_pos: u16) -> Result<Vec<u64>> {
        let num_entries = self.offset_mmap.len() / self.entry_size;
        let starts = &self.starts_mmap;
        let starts_entry_size = N + 8;
        let num_unique = starts.len() / starts_entry_size;

        let mut l = 0;
        let mut h = num_unique;
        let mut found_idx = None;

        while l < h {
            let mid = l + (h - l) / 2;
            let start = mid * starts_entry_size;
            let term = &starts[start..start + N];
            match term.cmp(&target_term) {
                Ordering::Equal => { found_idx = Some(mid); break; }
                Ordering::Less => l = mid + 1,
                Ordering::Greater => h = mid,
            }
        }

        let (mut low, mut high) = match found_idx {
            Some(idx) => {
                let start_entry_off = idx * starts_entry_size + N;
                let start_idx = u64::from_le_bytes(starts[start_entry_off..start_entry_off + 8].try_into().unwrap()) as usize;
                let end_idx = if idx + 1 < num_unique {
                    let next_entry_off = (idx + 1) * starts_entry_size + N;
                    u64::from_le_bytes(starts[next_entry_off..next_entry_off + 8].try_into().unwrap()) as usize
                } else {
                    num_entries
                };
                (start_idx, end_idx)
            }
            None => return Ok(Vec::new()),
        };

        while low < high {
            let mid = low + (high - low) / 2;
            let start = mid * self.entry_size;
            let pos = u16::from_le_bytes(self.offset_mmap[start..start + 2].try_into().unwrap());
            match pos.cmp(&target_pos) {
                Ordering::Equal => {
                    let offset = u64::from_le_bytes(self.offset_mmap[start + 2..start + 10].try_into().unwrap());
                    let next_offset = if mid + 1 < num_entries {
                        u64::from_le_bytes(self.offset_mmap[(mid + 1) * self.entry_size + 2..(mid + 1) * self.entry_size + 10].try_into().unwrap())
                    } else {
                        self.data_mmap.len() as u64
                    };
                    let length = next_offset - offset;

                    let encoded_data = &self.data_mmap[offset as usize..(offset + length) as usize];
                    let mut cursor = Cursor::new(encoded_data);
                    let mut decoded = Vec::new();
                    let mut last_doc_id = 0;
                    while (cursor.position() as usize) < encoded_data.len() {
                        let delta = cursor.read_u64_varint()?;
                        let doc_id = last_doc_id + delta;
                        decoded.push(doc_id);
                        last_doc_id = doc_id;
                    }
                    return Ok(decoded);
                }
                Ordering::Less => low = mid + 1,
                Ordering::Greater => high = mid,
            }
        }
        Ok(Vec::new())
    }

    pub fn get_postings_slice(&self, target_term: [u8; N], target_pos: u16) -> Result<Option<&[u8]>> {
        let num_entries = self.offset_mmap.len() / self.entry_size;
        let starts = &self.starts_mmap;
        let starts_entry_size = N + 8;
        let num_unique = starts.len() / starts_entry_size;

        let mut low = 0;
        let mut high = num_unique;
        let mut found_idx = None;

        while low < high {
            let mid = low + (high - low) / 2;
            let start = mid * starts_entry_size;
            let term = &starts[start..start + N];
            match term.cmp(&target_term) {
                Ordering::Equal => { found_idx = Some(mid); break; }
                Ordering::Less => low = mid + 1,
                Ordering::Greater => high = mid,
            }
        }

        let (mut l_idx, mut h_idx) = match found_idx {
            Some(idx) => {
                let s_off = idx * starts_entry_size + N;
                let s_idx = u64::from_le_bytes(starts[s_off..s_off + 8].try_into().unwrap()) as usize;
                let e_idx = if idx + 1 < num_unique {
                    let n_off = (idx + 1) * starts_entry_size + N;
                    u64::from_le_bytes(starts[n_off..n_off + 8].try_into().unwrap()) as usize
                } else { num_entries };
                (s_idx, e_idx)
            }
            None => return Ok(None),
        };

        while l_idx < h_idx {
            let mid = l_idx + (h_idx - l_idx) / 2;
            let start = mid * self.entry_size;
            let p = u16::from_le_bytes(self.offset_mmap[start..start + 2].try_into().unwrap());
            match p.cmp(&target_pos) {
                Ordering::Equal => {
                    let off = u64::from_le_bytes(self.offset_mmap[start + 2..start + 10].try_into().unwrap());
                    let n_off = if mid + 1 < num_entries {
                        u64::from_le_bytes(self.offset_mmap[(mid + 1) * self.entry_size + 2..(mid + 1) * self.entry_size + 10].try_into().unwrap())
                    } else { self.data_mmap.len() as u64 };
                    return Ok(Some(&self.data_mmap[off as usize..n_off as usize]));
                }
                Ordering::Less => l_idx = mid + 1,
                Ordering::Greater => h_idx = mid,
            }
        }
        Ok(None)
    }

    pub fn get_term_postings_slices(&self, target_term: [u8; N]) -> Result<Vec<(u16, &[u8])>> {
        let num_entries = self.offset_mmap.len() / self.entry_size;
        let starts = &self.starts_mmap;
        let starts_entry_size = N + 8;
        let num_unique = starts.len() / starts_entry_size;

        let mut low = 0;
        let mut high = num_unique;
        let mut found_idx = None;

        while low < high {
            let mid = low + (high - low) / 2;
            let start = mid * starts_entry_size;
            let term = &starts[start..start + N];
            match term.cmp(&target_term) {
                Ordering::Equal => { found_idx = Some(mid); break; }
                Ordering::Less => low = mid + 1,
                Ordering::Greater => high = mid,
            }
        }

        let (s_idx, e_idx) = match found_idx {
            Some(idx) => {
                let s_off = idx * starts_entry_size + N;
                let s_idx = u64::from_le_bytes(starts[s_off..s_off + 8].try_into().unwrap()) as usize;
                let e_idx = if idx + 1 < num_unique {
                    let n_off = (idx + 1) * starts_entry_size + N;
                    u64::from_le_bytes(starts[n_off..n_off + 8].try_into().unwrap()) as usize
                } else { num_entries };
                (s_idx, e_idx)
            }
            None => return Ok(Vec::new()),
        };

        let mut res = Vec::new();
        for mid in s_idx..e_idx {
            let start = mid * self.entry_size;
            let p = u16::from_le_bytes(self.offset_mmap[start..start + 2].try_into().unwrap());
            let off = u64::from_le_bytes(self.offset_mmap[start + 2..start + 10].try_into().unwrap());
            let n_off = if mid + 1 < num_entries {
                u64::from_le_bytes(self.offset_mmap[(mid + 1) * self.entry_size + 2..(mid + 1) * self.entry_size + 10].try_into().unwrap())
            } else { self.data_mmap.len() as u64 };
            res.push((p, &self.data_mmap[off as usize..n_off as usize]));
        }
        Ok(res)
    }
}

#[derive(Debug)]
enum QueryPart {
    Fixed(String),
    AnyOne,
    AnySequence,
}

pub struct WildcardSearcher {
    s1: NgramSearcher<1>,
    s2: NgramSearcher<2>,
    s3: NgramSearcher<3>,
    s4: NgramSearcher<4>,
    lengths: Option<Mmap>,
}

impl WildcardSearcher {
    pub fn new(root: &str) -> Result<Self> {
        let lp = Path::new(root).join("lengths.bin");
        let lengths = if lp.exists() {
            let file = StdFile::open(lp)?;
            Some(unsafe { Mmap::map(&file)? })
        } else {
            None
        };

        Ok(Self {
            s1: NgramSearcher::new("unigram", root)?,
            s2: NgramSearcher::new("bigram", root)?,
            s3: NgramSearcher::new("trigram", root)?,
            s4: NgramSearcher::new("fourgram", root)?,
            lengths,
        })
    }

    fn parse_query(query: &str) -> Vec<QueryPart> {
        let mut parts = Vec::new();
        let mut current_fixed = String::new();

        let flush_fixed = |f: &mut String, ps: &mut Vec<QueryPart>| {
            if f.is_empty() { return; }
            let chars: Vec<char> = f.chars().collect();
            for chunk in chars.chunks(4) {
                ps.push(QueryPart::Fixed(chunk.iter().collect()));
            }
            f.clear();
        };

        for c in query.chars() {
            match c {
                '.' => { flush_fixed(&mut current_fixed, &mut parts); parts.push(QueryPart::AnyOne); }
                '*' => { flush_fixed(&mut current_fixed, &mut parts); parts.push(QueryPart::AnySequence); }
                '^' | '$' => { flush_fixed(&mut current_fixed, &mut parts); }
                _ => current_fixed.push(c.to_ascii_uppercase()),
            }
        }
        flush_fixed(&mut current_fixed, &mut parts);
        parts
    }

    pub fn search(&self, query: &str, limit: Option<usize>) -> Result<Vec<u64>> {
        let mut q = query.trim();
        let starts_with_anchor = q.starts_with('^');
        if starts_with_anchor { q = &q[1..]; }
        let ends_with_anchor = q.ends_with('$');
        if ends_with_anchor { q = &q[..q.len()-1]; }

        let parts = Self::parse_query(q);
        if parts.is_empty() { return Ok(Vec::new()); }

        let mut segments = Vec::new();
        let mut min_gaps = Vec::new();
        let mut is_var_gap = Vec::new();
        let mut current_gap = 0;
        let mut current_is_var = false;

        for part in parts {
            match part {
                QueryPart::Fixed(s) => {
                    segments.push(s);
                    min_gaps.push(current_gap);
                    is_var_gap.push(current_is_var);
                    current_gap = 0;
                    current_is_var = false;
                }
                QueryPart::AnyOne => current_gap += 1,
                QueryPart::AnySequence => current_is_var = true,
            }
        }
        let final_gap = current_gap;
        let final_is_var = current_is_var;

        if segments.is_empty() { anyhow::bail!("Query must contain fixed segments"); }

        // 1. Identify rare and common segments
        let mut segment_info: Vec<_> = segments.iter().enumerate().map(|(i, s)| {
            let count = match s.len() {
                1 => self.s1.get_term_count((*s.as_bytes()).try_into().unwrap()),
                2 => self.s2.get_term_count((*s.as_bytes()).try_into().unwrap()),
                3 => self.s3.get_term_count((*s.as_bytes()).try_into().unwrap()),
                _ => self.s4.get_term_count(s.as_bytes()[0..4].try_into().unwrap()),
            };
            (i, count)
        }).collect();

        segment_info.sort_by_key(|&(_, count)| count);
        let rarest_idx = segment_info[0].0;
        let rarest_count = segment_info[0].1;

        if rarest_count == 0 { return Ok(Vec::new()); }

        let mut abs_min_dists = vec![0i32; segments.len()];
        let mut d = 0i32;
        for i in 0..segments.len() {
            d += min_gaps[i] as i32;
            abs_min_dists[i] = d;
            d += segments[i].len() as i32;
        }

        let mut rel_min_dists = vec![0i32; segments.len()];
        let mut has_var_between = vec![false; segments.len()];
        let (mut df, mut vf) = (0i32, false);
        for i in rarest_idx + 1..segments.len() {
            df += (segments[i-1].len() + min_gaps[i]) as i32;
            vf |= is_var_gap[i];
            rel_min_dists[i] = df;
            has_var_between[i] = vf;
        }
        let (mut db, mut vb) = (0i32, false);
        for i in (0..rarest_idx).rev() {
            db -= (segments[i].len() + min_gaps[i+1]) as i32;
            vb |= is_var_gap[i+1];
            rel_min_dists[i] = db;
            has_var_between[i] = vb;
        }

        let mut cache: HashMap<(usize, u16), Vec<u64>> = HashMap::new();
        let mut any_map_cache: HashMap<usize, HashMap<u64, Vec<u16>>> = HashMap::new();

        let mut verify_doc = |id: u64, pos_list: &[u16]| -> Result<bool> {
            let t_len = self.lengths.as_ref().map(|m| u16::from_le_bytes(m[(id as usize * 2)..(id as usize * 2 + 2)].try_into().unwrap()));
            for &p_pivot in pos_list {
                if starts_with_anchor {
                    let pivot_abs_pos = abs_min_dists[rarest_idx];
                    let pivot_is_var_before = (0..=rarest_idx).any(|i| is_var_gap[i]);
                    if (pivot_is_var_before && p_pivot < pivot_abs_pos as u16) || (!pivot_is_var_before && p_pivot != pivot_abs_pos as u16) { continue; }
                }

                if ends_with_anchor {
                    if let Some(tl) = t_len {
                        let l_idx = segments.len() - 1;
                        let last_seg_len = segments[l_idx].len() as i32;
                        let r_min = rel_min_dists[l_idx];
                        let is_v = has_var_between[l_idx];
                        if final_is_var {
                            if (tl as i32) < p_pivot as i32 + r_min + last_seg_len + final_gap as i32 { continue; }
                        } else {
                            let req = tl as i32 - final_gap as i32 - last_seg_len;
                            if req < 0 || (is_v && req < p_pivot as i32 + r_min) || (!is_v && req != p_pivot as i32 + r_min) { continue; }
                        }
                    }
                }

                let mut all_match = true;
                for i in 0..segments.len() {
                    if i == rarest_idx { continue; }
                    let s = &segments[i];
                    let r_min = rel_min_dists[i];
                    let is_v = has_var_between[i];
                    let t_min = (p_pivot as i32 + r_min) as u16;

                    if !is_v {
                        let list = if let Some(l) = cache.get(&(i, t_min)) { l } else {
                            let l = match s.len() {
                                1 => self.s1.search((*s.as_bytes()).try_into().unwrap(), t_min)?,
                                2 => self.s2.search((*s.as_bytes()).try_into().unwrap(), t_min)?,
                                3 => self.s3.search((*s.as_bytes()).try_into().unwrap(), t_min)?,
                                _ => self.s4.search(s.as_bytes()[0..4].try_into().unwrap(), t_min)?,
                            };
                            cache.insert((i, t_min), l); cache.get(&(i, t_min)).unwrap()
                        };
                        if list.binary_search(&id).is_err() { all_match = false; break; }
                    } else {
                        let map = if let Some(m) = any_map_cache.get(&i) { m } else {
                            let count = segment_info.iter().find(|(idx, _)| *idx == i).unwrap().1;
                            if count < 50000 {
                                let m = match s.len() {
                                    1 => self.s1.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                                    2 => self.s2.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                                    3 => self.s3.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                                    _ => self.s4.search_anywhere(s.as_bytes()[0..4].try_into().unwrap())?,
                                };
                                any_map_cache.insert(i, m); any_map_cache.get(&i).unwrap()
                            } else {
                                all_match = false; break;
                            }
                        };
                        if let Some(pos_list) = map.get(&id) {
                            if r_min > 0 { if !pos_list.iter().any(|&p| p >= t_min) { all_match = false; break; } }
                            else { if !pos_list.iter().any(|&p| p <= t_min) { all_match = false; break; } }
                        } else { all_match = false; break; }
                    }
                }
                if all_match { return Ok(true); }
            }
            Ok(false)
        };

        let mut final_ids = Vec::new();
        if rarest_count > 100000 && limit.is_some() {
            let s = &segments[rarest_idx];
            let postings = match s.len() {
                1 => self.s1.get_term_postings_slices((*s.as_bytes()).try_into().unwrap())?,
                2 => self.s2.get_term_postings_slices((*s.as_bytes()).try_into().unwrap())?,
                3 => self.s3.get_term_postings_slices((*s.as_bytes()).try_into().unwrap())?,
                _ => self.s4.get_term_postings_slices(s.as_bytes()[0..4].try_into().unwrap())?,
            };
            
            let mut heap = BinaryHeap::new();
            let mut iters: Vec<(u16, Cursor<&[u8]>, u64)> = postings.into_iter().map(|(p, slice)| (p, Cursor::new(slice), 0u64)).collect();
            for i in 0..iters.len() {
                if let Ok(delta) = iters[i].1.read_u64_varint() {
                    iters[i].2 += delta;
                    heap.push(Reverse((iters[i].2, iters[i].0, i)));
                }
            }

            while let Some(Reverse((id, pos, idx))) = heap.pop() {
                let mut p_list = vec![pos];
                while let Some(Reverse((next_id, next_pos, _))) = heap.peek() {
                    if *next_id == id {
                        p_list.push(*next_pos);
                        let Reverse((_, _, i)) = heap.pop().unwrap();
                        if let Ok(delta) = iters[i].1.read_u64_varint() {
                            iters[i].2 += delta;
                            heap.push(Reverse((iters[i].2, iters[i].0, i)));
                        }
                    } else { break; }
                }
                if (iters[idx].1.position() as usize) < iters[idx].1.get_ref().len() {
                    if let Ok(delta) = iters[idx].1.read_u64_varint() {
                        iters[idx].2 += delta;
                        heap.push(Reverse((iters[idx].2, iters[idx].0, idx)));
                    }
                }

                if verify_doc(id, &p_list)? {
                    final_ids.push(id);
                    if let Some(l) = limit { if final_ids.len() >= l { break; } }
                }
            }
        } else {
            let s = &segments[rarest_idx];
            let pivot_map = match s.len() {
                1 => self.s1.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                2 => self.s2.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                3 => self.s3.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                _ => self.s4.search_anywhere(s.as_bytes()[0..4].try_into().unwrap())?,
            };
            
            let mut ids: Vec<_> = pivot_map.keys().cloned().collect();
            ids.sort_unstable();
            for id in ids {
                if verify_doc(id, &pivot_map[&id])? {
                    final_ids.push(id);
                    if let Some(l) = limit { if final_ids.len() >= l { break; } }
                }
            }
        }
        final_ids.sort_unstable();
        Ok(final_ids)
    }

    pub fn search_ranked(&self, query: &str, limit: usize) -> Result<Vec<(u64, f32)>> {
        let mut q = query.trim();
        let starts_with_anchor = q.starts_with('^');
        if starts_with_anchor { q = &q[1..]; }
        let ends_with_anchor = q.ends_with('$');
        if ends_with_anchor { q = &q[..q.len()-1]; }

        let parts = Self::parse_query(q);
        if parts.is_empty() { return Ok(Vec::new()); }

        let mut segments = Vec::new();
        let mut min_gaps = Vec::new();
        let mut is_var_gap = Vec::new();
        let mut current_gap = 0;
        let mut current_is_var = false;

        for part in parts {
            match part {
                QueryPart::Fixed(s) => {
                    segments.push(s);
                    min_gaps.push(current_gap);
                    is_var_gap.push(current_is_var);
                    current_gap = 0;
                    current_is_var = false;
                }
                QueryPart::AnyOne => current_gap += 1,
                QueryPart::AnySequence => current_is_var = true,
            }
        }
        let final_gap = current_gap;
        let final_is_var = current_is_var;

        if segments.is_empty() { anyhow::bail!("Query must contain fixed segments"); }

        let mut segment_maps = Vec::with_capacity(segments.len());
        let n = self.lengths.as_ref().map(|m| (m.len() / 2) as f32).unwrap_or(100_000_000.0);
        let mut total_idf = 0.0;

        for s in &segments {
            let map = match s.len() {
                1 => self.s1.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                2 => self.s2.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                3 => self.s3.search_anywhere((*s.as_bytes()).try_into().unwrap())?,
                _ => self.s4.search_anywhere(s.as_bytes()[0..4].try_into().unwrap())?,
            };
            if map.is_empty() { return Ok(Vec::new()); }
            let df = map.len() as f32;
            total_idf += (n / (df + 1.0)).ln();
            segment_maps.push(map);
        }

        let mut min_count = usize::MAX;
        let mut pivot_idx = 0;
        for (i, map) in segment_maps.iter().enumerate() {
            if map.len() < min_count {
                min_count = map.len();
                pivot_idx = i;
            }
        }

        let mut abs_min_dists = vec![0i32; segments.len()];
        let mut d = 0i32;
        for i in 0..segments.len() {
            d += min_gaps[i] as i32;
            abs_min_dists[i] = d;
            d += segments[i].len() as i32;
        }

        let mut rel_min_dists = vec![0i32; segments.len()];
        let mut has_var_between = vec![false; segments.len()];
        let (mut df, mut vf) = (0i32, false);
        for i in pivot_idx + 1..segments.len() {
            df += (segments[i-1].len() + min_gaps[i]) as i32;
            vf |= is_var_gap[i];
            rel_min_dists[i] = df;
            has_var_between[i] = vf;
        }
        let (mut db, mut vb) = (0i32, false);
        for i in (0..pivot_idx).rev() {
            db -= (segments[i].len() + min_gaps[i+1]) as i32;
            vb |= is_var_gap[i+1];
            rel_min_dists[i] = db;
            has_var_between[i] = vb;
        }

        let mut heap: BinaryHeap<ScoreEntry> = BinaryHeap::new();
        let pivot_map = &segment_maps[pivot_idx];

        for (id, pivot_positions) in pivot_map {
            let t_len = self.lengths.as_ref().map(|m| u16::from_le_bytes(m[(*id as usize * 2)..(*id as usize * 2 + 2)].try_into().unwrap()));
            let mut tf = 0;

            for &p_pivot in pivot_positions {
                if starts_with_anchor {
                    let pivot_abs_pos = abs_min_dists[pivot_idx];
                    let pivot_is_var_before = (0..=pivot_idx).any(|i| is_var_gap[i]);
                    if (pivot_is_var_before && p_pivot < pivot_abs_pos as u16) || (!pivot_is_var_before && p_pivot != pivot_abs_pos as u16) { continue; }
                }

                if ends_with_anchor {
                    if let Some(tl) = t_len {
                        let l_idx = segments.len() - 1;
                        let last_seg_len = segments[l_idx].len() as i32;
                        let r_min = rel_min_dists[l_idx];
                        let is_v = has_var_between[l_idx];
                        if final_is_var {
                            if (tl as i32) < p_pivot as i32 + r_min + last_seg_len + final_gap as i32 { continue; }
                        } else {
                            let req = tl as i32 - final_gap as i32 - last_seg_len;
                            if req < 0 || (is_v && req < p_pivot as i32 + r_min) || (!is_v && req != p_pivot as i32 + r_min) { continue; }
                        }
                    }
                }

                let mut all_match = true;
                for i in 0..segments.len() {
                    if i == pivot_idx { continue; }
                    let r_min = rel_min_dists[i];
                    let is_v = has_var_between[i];
                    let t_min = (p_pivot as i32 + r_min) as u16;

                    if let Some(next_positions) = segment_maps[i].get(id) {
                        if r_min >= 0 {
                            if !next_positions.iter().any(|&p_next| (is_v && p_next as i32 >= t_min as i32) || (!is_v && p_next as i32 == t_min as i32)) {
                                all_match = false; break;
                            }
                        } else {
                            if !next_positions.iter().any(|&p_next| (is_v && p_next as i32 <= t_min as i32) || (!is_v && p_next as i32 == t_min as i32)) {
                                all_match = false; break;
                            }
                        }
                    } else {
                        all_match = false; break;
                    }
                }
                if all_match { tf += 1; }
            }

            if tf > 0 {
                let score = (tf as f32) * total_idf;
                if heap.len() < limit {
                    heap.push(ScoreEntry { doc_id: *id, score });
                } else if let Some(min_entry) = heap.peek() {
                    if score > min_entry.score {
                        heap.pop();
                        heap.push(ScoreEntry { doc_id: *id, score });
                    }
                }
            }
        }

        let mut results: Vec<_> = heap.into_iter().map(|e| (e.doc_id, e.score)).collect();
        results.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(Ordering::Equal));
        Ok(results)
    }
}

#[derive(PartialEq)]
struct ScoreEntry {
    doc_id: u64,
    score: f32,
}

impl Eq for ScoreEntry {}

impl Ord for ScoreEntry {
    fn cmp(&self, other: &Self) -> Ordering {
        other.score.partial_cmp(&self.score).unwrap_or(Ordering::Equal)
            .then_with(|| self.doc_id.cmp(&other.doc_id))
    }
}

impl PartialOrd for ScoreEntry {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

#[derive(Eq, PartialEq)]
struct MergeEntry {
    term: Vec<u8>,
    pos: u16,
    chunk_idx: usize,
}

impl Ord for MergeEntry {
    fn cmp(&self, other: &Self) -> Ordering {
        match other.term.cmp(&self.term) { Ordering::Equal => other.pos.cmp(&self.pos), ord => ord }
    }
}

impl PartialOrd for MergeEntry {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> { Some(self.cmp(other)) }
}

async fn write_ngram_chunk<const N: usize>(
    ngram_name: &str, chunk_idx: usize, ngram_map: HashMap<([u8; N], u16), Vec<u64>>, root_path: &str,
) -> Result<()> {
    let chunk_dir = Path::new(root_path).join("chunks");
    fs::create_dir_all(&chunk_dir).await?;
    let data_path = chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx));
    let offset_path = chunk_dir.join(format!("{}_{}.offsets", ngram_name, chunk_idx));
    let starts_path = chunk_dir.join(format!("{}_{}.starts", ngram_name, chunk_idx));

    let mut data_file = OpenOptions::new().write(true).create(true).truncate(true).open(&data_path).await?;
    let mut offset_file = OpenOptions::new().write(true).create(true).truncate(true).open(&offset_path).await?;
    let mut starts_file = OpenOptions::new().write(true).create(true).truncate(true).open(&starts_path).await?;

    let mut current_offset: u64 = 0;
    let mut entry_count: u64 = 0;
    let mut data_buffer = Vec::with_capacity(10 * 1024 * 1024);
    let mut offset_buffer = Vec::with_capacity(10 * 1024 * 1024);
    let mut starts_buffer = Vec::with_capacity(1 * 1024 * 1024);

    let mut entries: Vec<_> = ngram_map.into_iter().collect();
    entries.sort_unstable_by(|(k1, p1), (k2, p2)| k1.cmp(k2).then(p1.cmp(p2)));

    let mut last_term: Option<[u8; N]> = None;

    for ((term, pos), mut doc_ids) in entries {
        if last_term != Some(term) {
            starts_buffer.extend_from_slice(&term);
            starts_buffer.extend_from_slice(&entry_count.to_le_bytes());
            last_term = Some(term);
        }

        doc_ids.sort_unstable();
        let mut last_doc_id: u64 = 0;
        let start_data_len = data_buffer.len();
        for &doc_id in &doc_ids {
            data_buffer.write_u64_varint(doc_id - last_doc_id)?;
            last_doc_id = doc_id;
        }
        let len = (data_buffer.len() - start_data_len) as u64;

        offset_buffer.extend_from_slice(&pos.to_le_bytes());
        offset_buffer.extend_from_slice(&current_offset.to_le_bytes());

        current_offset += len;
        entry_count += 1;

        if data_buffer.len() > 32 * 1024 * 1024 { data_file.write_all(&data_buffer).await?; data_buffer.clear(); }
        if offset_buffer.len() > 32 * 1024 * 1024 { offset_file.write_all(&offset_buffer).await?; offset_buffer.clear(); }
    }
    data_file.write_all(&data_buffer).await?;
    offset_file.write_all(&offset_buffer).await?;
    starts_file.write_all(&starts_buffer).await?;
    Ok(())
}

async fn merge_chunks(ngram_name: &str, num_chunks: usize, root_path: &str, term_size: usize) -> Result<()> {
    log_info!("Merging {} chunks for {}...", num_chunks, ngram_name);
    let chunk_dir = Path::new(root_path).join("chunks");
    let mut offset_mmaps = Vec::new();
    let mut data_mmaps = Vec::new();
    let mut chunk_starts_data = Vec::new();
    let mut chunk_term_ptrs = vec![0usize; num_chunks];

    for i in 0..num_chunks {
        let op = chunk_dir.join(format!("{}_{}.offsets", ngram_name, i));
        let dp = chunk_dir.join(format!("{}_{}.data", ngram_name, i));
        let sp = chunk_dir.join(format!("{}_{}.starts", ngram_name, i));

        offset_mmaps.push(Some(unsafe { Mmap::map(&StdFile::open(op)?)? }));
        data_mmaps.push(Some(unsafe { Mmap::map(&StdFile::open(dp)?)? }));

        let starts_file = StdFile::open(sp)?;
        let starts_mmap = unsafe { Mmap::map(&starts_file)? };
        let mut chunk_starts = Vec::new();
        let mut cursor = Cursor::new(&starts_mmap);
        while (cursor.position() as usize) < starts_mmap.len() {
            let mut term = vec![0u8; term_size];
            cursor.read_exact(&mut term)?;
            let mut buf = [0u8; 8];
            cursor.read_exact(&mut buf)?;
            let start_idx = u64::from_le_bytes(buf);
            chunk_starts.push((term, start_idx as usize));
        }
        chunk_starts_data.push(chunk_starts);
    }

    let final_data_path = Path::new(root_path).join(format!("{}.data", ngram_name));
    let final_offset_path = Path::new(root_path).join(format!("{}.offsets", ngram_name));
    let final_starts_path = Path::new(root_path).join(format!("{}.starts", ngram_name));

    let mut final_data_file = OpenOptions::new().write(true).create(true).truncate(true).open(final_data_path).await?;
    let mut final_offset_file = OpenOptions::new().write(true).create(true).truncate(true).open(final_offset_path).await?;
    let mut final_starts_file = OpenOptions::new().write(true).create(true).truncate(true).open(final_starts_path).await?;

    let mut heap = BinaryHeap::new();
    let mut chunk_ptrs = vec![0usize; num_chunks];

    for i in 0..num_chunks {
        if let Some(ref mmap) = offset_mmaps[i] {
            if !mmap.is_empty() {
                let term = chunk_starts_data[i][0].0.clone();
                let pos = u16::from_le_bytes(mmap[0..2].try_into().unwrap());
                heap.push(MergeEntry { term, pos, chunk_idx: i });
            }
        }
    }

    let mut current_offset: u64 = 0;
    let mut entry_count: u64 = 0;
    let mut data_buffer = Vec::with_capacity(32 * 1024 * 1024);
    let mut offset_buffer = Vec::with_capacity(32 * 1024 * 1024);
    let mut starts_buffer = Vec::with_capacity(1 * 1024 * 1024);
    let mut last_term: Option<Vec<u8>> = None;

    while let Some(top) = heap.pop() {
        let mut combined_postings = Vec::new();
        let current_term = top.term.clone();
        let current_pos = top.pos;
        let mut current_entries = vec![top];

        while let Some(next) = heap.peek() {
            if next.term == current_term && next.pos == current_pos {
                current_entries.push(heap.pop().unwrap());
            } else { break; }
        }

        if last_term.as_deref() != Some(&current_term) {
            starts_buffer.extend_from_slice(&current_term);
            starts_buffer.extend_from_slice(&entry_count.to_le_bytes());
            last_term = Some(current_term.clone());
        }

        for entry in &current_entries {
            let chunk_idx = entry.chunk_idx;
            let start = chunk_ptrs[chunk_idx] * 10;

            let (offset, length) = {
                let mmap = offset_mmaps[chunk_idx].as_ref().unwrap();
                let off = u64::from_le_bytes(mmap[start + 2..start + 10].try_into().unwrap());
                let next_off = if (chunk_ptrs[chunk_idx] + 1) * 10 < mmap.len() {
                    let next_start = (chunk_ptrs[chunk_idx] + 1) * 10;
                    u64::from_le_bytes(mmap[next_start + 2..next_start + 10].try_into().unwrap())
                } else {
                    data_mmaps[chunk_idx].as_ref().unwrap().len() as u64
                };
                (off, next_off - off)
            };

            let encoded = &data_mmaps[chunk_idx].as_ref().unwrap()[offset as usize..(offset + length) as usize];
            let mut cursor = Cursor::new(encoded);
            let mut last_doc_id = 0;
            while (cursor.position() as usize) < encoded.len() {
                let delta = cursor.read_u64_varint()?;
                let doc_id = last_doc_id + delta;
                combined_postings.push(doc_id);
                last_doc_id = doc_id;
            }

            chunk_ptrs[chunk_idx] += 1;
            let mmap_len = offset_mmaps[chunk_idx].as_ref().unwrap().len();
            if chunk_ptrs[chunk_idx] * 10 < mmap_len {
                let s = chunk_ptrs[chunk_idx] * 10;
                let mmap = offset_mmaps[chunk_idx].as_ref().unwrap();
                let term_ptr = chunk_term_ptrs[chunk_idx];
                let mut next_term_ptr = term_ptr;
                if term_ptr + 1 < chunk_starts_data[chunk_idx].len() {
                    if chunk_ptrs[chunk_idx] >= chunk_starts_data[chunk_idx][term_ptr + 1].1 {
                        next_term_ptr += 1;
                        chunk_term_ptrs[chunk_idx] = next_term_ptr;
                    }
                }
                let next_term = chunk_starts_data[chunk_idx][next_term_ptr].0.clone();
                let next_pos = u16::from_le_bytes(mmap[s..s+2].try_into().unwrap());
                heap.push(MergeEntry { term: next_term, pos: next_pos, chunk_idx });
            } else {
                offset_mmaps[chunk_idx] = None;
                data_mmaps[chunk_idx] = None;
                let _ = std::fs::remove_file(chunk_dir.join(format!("{}_{}.offsets", ngram_name, chunk_idx)));
                let _ = std::fs::remove_file(chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx)));
                let _ = std::fs::remove_file(chunk_dir.join(format!("{}_{}.starts", ngram_name, chunk_idx)));
                log_info!("Exhausted and deleted chunk {} for {}.", chunk_idx, ngram_name);
            }
        }

        combined_postings.sort_unstable(); combined_postings.dedup();
        let mut last_doc_id = 0;
        let start_len = data_buffer.len();
        for doc_id in combined_postings {
            data_buffer.write_u64_varint(doc_id - last_doc_id)?;
            last_doc_id = doc_id;
        }
        let len = (data_buffer.len() - start_len) as u64;
        offset_buffer.extend_from_slice(&current_pos.to_le_bytes());
        offset_buffer.extend_from_slice(&current_offset.to_le_bytes());
        current_offset += len;
        entry_count += 1;
        if data_buffer.len() > 64 * 1024 * 1024 { final_data_file.write_all(&data_buffer).await?; data_buffer.clear(); }
        if offset_buffer.len() > 64 * 1024 * 1024 { final_offset_file.write_all(&offset_buffer).await?; offset_buffer.clear(); }
        if starts_buffer.len() > 8 * 1024 * 1024 { final_starts_file.write_all(&starts_buffer).await?; starts_buffer.clear(); }
    }
    final_data_file.write_all(&data_buffer).await?;
    final_offset_file.write_all(&offset_buffer).await?;
    final_starts_file.write_all(&starts_buffer).await?;
    log_info!("Merged {} into final files ({} entries).", ngram_name, entry_count);
    Ok(())
}

fn get_reader(path_or_url: &str) -> Result<Box<dyn Read>> {
    if path_or_url.starts_with("http") {
        let resp = reqwest::blocking::get(path_or_url)?;
        Ok(Box::new(resp))
    } else {
        Ok(Box::new(StdFile::open(path_or_url)?))
    }
}

async fn save_lengths(files: &[String], root: &str) -> Result<()> {
    let path = Path::new(root).join("lengths.bin");
    if path.exists() {
        log_info!("lengths.bin already exists, skipping length indexing.");
        return Ok(());
    }
    log_info!("Indexing sequence lengths...");
    let mut file = OpenOptions::new().write(true).create(true).truncate(true).open(path).await?;
    let mut buffer = Vec::with_capacity(10 * 1024 * 1024);
    for f_path in files {
        let reader = get_reader(f_path)?;
        let mut rdr = CsvReader::from_reader(GzDecoder::new(reader));
        for result in rdr.records() {
            let record = result?;
            let text = record.get(record.len()-1).unwrap();
            buffer.extend_from_slice(&(text.len() as u16).to_le_bytes());
            if buffer.len() > 8 * 1024 * 1024 { file.write_all(&buffer).await?; buffer.clear(); }
        }
    }
    file.write_all(&buffer).await?;
    Ok(())
}

async fn process_ngram_level_multi<const N: usize>(ngram_name: &str, files: &[String], root: &str) -> Result<()> {
    log_info!("--- Processing {} level ---", ngram_name);
    let final_data = Path::new(root).join(format!("{}.data", ngram_name));
    let final_offsets = Path::new(root).join(format!("{}.offsets", ngram_name));
    let final_starts = Path::new(root).join(format!("{}.starts", ngram_name));

    if final_data.exists() && final_offsets.exists() && final_starts.exists() {
        log_info!("Final index for {} already exists, skipping level.", ngram_name);
        return Ok(());
    }

    let chunk_dir = Path::new(root).join("chunks");
    let mut chunk_idx = 0;
    let mut global_doc_id = 0;
    let chunk_size = 23;

    for file_chunk in files.chunks(chunk_size) {
        let data_path = chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx));
        let offset_path = chunk_dir.join(format!("{}_{}.offsets", ngram_name, chunk_idx));
        let starts_path = chunk_dir.join(format!("{}_{}.starts", ngram_name, chunk_idx));

        let exists = data_path.exists() && offset_path.exists() && starts_path.exists();
        let valid = exists &&
                    fs::metadata(&data_path).await?.len() > 0 &&
                    fs::metadata(&offset_path).await?.len() > 0 &&
                    fs::metadata(&starts_path).await?.len() > 0;

        if valid {
            log_info!("Chunk {} exists and is valid. Syncing doc_id...", chunk_idx);
            let start_id = global_doc_id;
            for f_path in file_chunk {
                let reader = get_reader(f_path)?;
                let mut rdr = CsvReader::from_reader(GzDecoder::new(reader));
                global_doc_id += rdr.records().count() as u64;
            }
            log_info!("Chunk {} covers doc_ids {} to {}.", chunk_idx, start_id, global_doc_id - 1);
            chunk_idx += 1;
            continue;
        }

        let mut map: HashMap<([u8; N], u16), Vec<u64>> = HashMap::new();
        let start_id = global_doc_id;
        for f_path in file_chunk {
            log_info!("Indexing {}...", f_path);
            let reader = get_reader(f_path)?;
            let mut rdr = CsvReader::from_reader(GzDecoder::new(reader));
            let mut local_count = 0;
            for result in rdr.records() {
                let record = result?;
                let text = record.get(record.len()-1).unwrap().as_bytes();
                let doc_id = global_doc_id + local_count;
                for pos in 0..text.len() {
                    if pos + N <= text.len() {
                        let mut term = [0u8; N];
                        term.copy_from_slice(&text[pos..pos+N]);
                        map.entry((term, pos as u16)).or_default().push(doc_id);
                    }
                }
                local_count += 1;
            }
            global_doc_id += local_count;
        }
        log_info!("Writing chunk {} (doc_ids {} to {})...", chunk_idx, start_id, global_doc_id - 1);
        write_ngram_chunk(ngram_name, chunk_idx, map, root).await?;
        chunk_idx += 1;
    }
    merge_chunks(ngram_name, chunk_idx, root, N).await?;
    Ok(())
}

async fn create_index_multi(files: &[String], root: &str) -> Result<()> {
    save_lengths(files, root).await?;
    process_ngram_level_multi::<1>("unigram", files, root).await?;
    process_ngram_level_multi::<2>("bigram", files, root).await?;
    process_ngram_level_multi::<3>("trigram", files, root).await?;
    process_ngram_level_multi::<4>("fourgram", files, root).await?;
    Ok(())
}

fn list_gcs_objects(bucket: &str) -> Result<Vec<String>> {
    let url = format!("https://storage.googleapis.com/storage/v1/b/{}/o", bucket);
    let resp: GcsListResponse = reqwest::blocking::get(url)?.json()?;
    Ok(resp.items.into_iter()
        .filter(|i| i.name.ends_with(".gz"))
        .map(|i| i.media_link)
        .collect())
}

#[tokio::main]
async fn main() -> Result<()> {
    let mut root = "C:\\Users\\pkolt\\ed\\ttds\\projects\\ttdscw3\\rust\\index".to_string();
    let mut metadata_dir = "C:\\Users\\pkolt\\Downloads".to_string();

    let args: Vec<String> = std::env::args().collect();
    if args.len() > 2 {
        let root = &args[1];
        let query = &args[2];
        let limit = args.get(3).and_then(|s| s.parse::<usize>().ok());
        match WildcardSearcher::new(&root) {
            Ok(ws) => {
                let start = std::time::Instant::now();
                match ws.search(query, limit) {
                    Ok(matches) => {
                        println!("Found {} matches in {:?}", matches.len(), start.elapsed());
                        if !matches.is_empty() {
                            println!("First IDs: {:?}", &matches[..matches.len().min(10)]);
                        }
                    }
                    Err(e) => println!("Search error: {}", e),
                }
            }
            Err(e) => println!("Indexer error (check index root): {}", e),
        }
        return Ok(());
    }

    let mut stdin = BufReader::new(tokio::io::stdin()).lines();
    println!("Protein Sequence CLI");
    println!("Current Index Root: {}", root);
    println!("Current Metadata Dir: {}", metadata_dir);
    println!("Commands:");
    println!("  set_index_root <path>    - Set the directory for index files");
    println!("  set_metadata_dir <path>  - Set the directory for local .gz files");
    println!("  index_local              - Index .gz files from metadata dir");
    println!("  index_gcs <bucket> [lim] - Index .gz files from a GCS bucket");
    println!("  search <query> [limit]   - Search the index (supports ^, $, ., *)");
    println!("  rank <query> [limit]     - Search and rank by TF-IDF relevance");
    println!("  exit                     - Exit the program");

    while let Some(line) = stdin.next_line().await? {
        let input = line.trim();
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
                println!("No .gz files found in {} matching metadata-*.gz", metadata_dir);
                continue;
            }
            log_info!("Found {} files locally. Starting indexing...", files.len());
            create_index_multi(&files, &root).await?;
            log_info!("Completed indexing.");
        } else if input.starts_with("index_gcs ") {
            let parts: Vec<&str> = input.split_whitespace().collect();
            if parts.len() < 2 {
                println!("Usage: index_gcs <bucket> [limit]");
                continue;
            }
            let bucket = parts[1];
            let limit = parts.get(2).and_then(|s| s.parse::<usize>().ok());

            match list_gcs_objects(bucket) {
                Ok(mut files) => {
                    if let Some(l) = limit {
                        files.truncate(l);
                    }
                    log_info!("Found {} files in GCS bucket '{}'. Starting indexing...", files.len(), bucket);
                    create_index_multi(&files, &root).await?;
                    log_info!("Completed indexing.");
                }
                Err(e) => println!("GCS error: {}", e),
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
                        Ok(matches) => {
                            println!("Found {} matches in {:?}", matches.len(), start.elapsed());
                            if !matches.is_empty() {
                                println!("First IDs: {:?}", &matches[..matches.len().min(10)]);
                            }
                        }
                        Err(e) => println!("Search error: {}", e),
                    }
                }
                Err(e) => println!("Indexer error (check index root): {}", e),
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
                        Ok(matches) => {
                            println!("Top {} matches in {:?}", matches.len(), start.elapsed());
                            for (id, score) in matches {
                                println!("  Doc ID: {}, Score: {:.4}", id, score);
                            }
                        }
                        Err(e) => println!("Rank error: {}", e),
                    }
                }
                Err(e) => println!("Indexer error: {}", e),
            }
        } else {
            println!("Unknown command. Commands: set_index_root, set_metadata_dir, index_local, index_gcs, search, rank, exit");
        }
    }
    Ok(())
}
