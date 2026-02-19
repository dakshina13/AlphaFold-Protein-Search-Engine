use anyhow::Result;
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
use std::cmp::Ordering;
use rayon::prelude::*;
use dashmap::DashMap;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering as AtomicOrdering};
use glob::glob;
use serde::Deserialize;

macro_rules! log_info {
    ($($arg:tt)*) => {
        println!("[{}] {}", Local::now().format("%Y-%m-%d %H:%M:%S"), format!($($arg)*));
    }
}

#[derive(Deserialize)]
struct GcsListResponse { items: Vec<GcsItem> }
#[derive(Deserialize)]
struct GcsItem { name: String, #[serde(rename = "mediaLink")] media_link: String }

pub struct NgramSearcher<const N: usize> { data_mmap: Mmap, offset_mmap: Mmap, starts_mmap: Mmap }

impl<const N: usize> NgramSearcher<N> {
    pub fn new(ngram_name: &str, root_path: &str) -> Result<Self> {
        let root = Path::new(root_path);
        let data_mmap = unsafe { Mmap::map(&StdFile::open(root.join(format!("{}.data", ngram_name)))?)? };
        let offset_mmap = unsafe { Mmap::map(&StdFile::open(root.join(format!("{}.offsets", ngram_name)))?)? };
        let starts_mmap = unsafe { Mmap::map(&StdFile::open(root.join(format!("{}.starts", ngram_name)))?)? };
        Ok(Self { data_mmap, offset_mmap, starts_mmap })
    }

    pub fn get_term_count(&self, target_term: [u8; N]) -> usize {
        let starts = &self.starts_mmap; let es = N + 8; let num = starts.len() / es;
        let mut low = 0; let mut high = num;
        while low < high {
            let mid = low + (high - low) / 2;
            match starts[mid*es..mid*es+N].cmp(&target_term) {
                Ordering::Equal => {
                    let s = u64::from_le_bytes(starts[mid*es+N..mid*es+N+8].try_into().unwrap()) as usize;
                    let e = if mid+1 < num { u64::from_le_bytes(starts[(mid+1)*es+N..(mid+1)*es+N+8].try_into().unwrap()) as usize } else { self.offset_mmap.len()/10 };
                    return e - s;
                }
                Ordering::Less => low = mid + 1, Ordering::Greater => high = mid,
            }
        }
        0
    }

    pub fn get_postings_slice(&self, target_term: [u8; N], target_pos: u16) -> Result<Option<&[u8]>> {
        let starts = &self.starts_mmap; let es = N + 8; let num = starts.len() / es;
        let mut low = 0; let mut high = num; let mut term_idx = None;
        while low < high {
            let mid = low + (high - low) / 2;
            match starts[mid*es..mid*es+N].cmp(&target_term) {
                Ordering::Equal => { term_idx = Some(mid); break; }
                Ordering::Less => low = mid + 1, Ordering::Greater => high = mid,
            }
        }
        if let Some(idx) = term_idx {
            let mut s = u64::from_le_bytes(starts[idx*es+N..idx*es+N+8].try_into().unwrap()) as usize;
            let mut e = if idx+1 < num { u64::from_le_bytes(starts[(idx+1)*es+N..(idx+1)*es+N+8].try_into().unwrap()) as usize } else { self.offset_mmap.len()/10 };
            while s < e {
                let mid = s + (e - s) / 2;
                let p = u16::from_le_bytes(self.offset_mmap[mid*10..mid*10+2].try_into().unwrap());
                match p.cmp(&target_pos) {
                    Ordering::Equal => {
                        let off = u64::from_le_bytes(self.offset_mmap[mid*10+2..mid*10+10].try_into().unwrap());
                        let n_off = if mid+1 < self.offset_mmap.len()/10 { u64::from_le_bytes(self.offset_mmap[(mid+1)*10+2..(mid+1)*10+10].try_into().unwrap()) } else { self.data_mmap.len() as u64 };
                        return Ok(Some(&self.data_mmap[off as usize..n_off as usize]));
                    }
                    Ordering::Less => s = mid + 1, Ordering::Greater => e = mid,
                }
            }
        }
        Ok(None)
    }

    pub fn get_term_postings_slices(&self, target_term: [u8; N]) -> Result<Vec<(u16, &[u8])>> {
        let starts = &self.starts_mmap; let es = N + 8; let num = starts.len() / es;
        let mut low = 0; let mut high = num; let mut found = None;
        while low < high {
            let mid = low + (high - low) / 2;
            match starts[mid*es..mid*es+N].cmp(&target_term) {
                Ordering::Equal => { found = Some(mid); break; }
                Ordering::Less => low = mid + 1, Ordering::Greater => high = mid,
            }
        }
        let mut res = Vec::new();
        if let Some(idx) = found {
            let s = u64::from_le_bytes(starts[idx*es+N..idx*es+N+8].try_into().unwrap()) as usize;
            let e = if idx+1 < num { u64::from_le_bytes(starts[(idx+1)*es+N..(idx+1)*es+N+8].try_into().unwrap()) as usize } else { self.offset_mmap.len()/10 };
            for i in s..e {
                let p = u16::from_le_bytes(self.offset_mmap[i*10..i*10+2].try_into().unwrap());
                let off = u64::from_le_bytes(self.offset_mmap[i*10+2..i*10+10].try_into().unwrap());
                let n_off = if i+1 < self.offset_mmap.len()/10 { u64::from_le_bytes(self.offset_mmap[(i+1)*10+2..(i+1)*10+10].try_into().unwrap()) } else { self.data_mmap.len() as u64 };
                res.push((p, &self.data_mmap[off as usize..n_off as usize]));
            }
        }
        Ok(res)
    }

    pub fn search_anywhere(&self, target_term: [u8; N]) -> Result<HashMap<u64, Vec<u16>>> {
        let slices = self.get_term_postings_slices(target_term)?;
        let mut results: HashMap<u64, Vec<u16>> = HashMap::new();
        for (pos, slice) in slices {
            let mut c = Cursor::new(slice); let mut last = 0;
            while (c.position() as usize) < slice.len() {
                if let Ok(d) = c.read_u64_varint() { last += d; results.entry(last).or_default().push(pos); } else { break; }
            }
        }
        Ok(results)
    }

    pub fn contains_doc_id(&self, target_term: [u8; N], target_pos: u16, doc_id: u64) -> Result<bool> {
        if let Some(slice) = self.get_postings_slice(target_term, target_pos)? {
            let mut c = Cursor::new(slice); let mut last = 0;
            while (c.position() as usize) < slice.len() {
                if let Ok(d) = c.read_u64_varint() { last += d; if last == doc_id { return Ok(true); } if last > doc_id { break; } } else { break; }
            }
        }
        Ok(false)
    }
}

#[derive(Debug)]
enum QueryPart { Fixed(String), AnyOne, AnySequence }

pub struct WildcardSearcher { s1: NgramSearcher<1>, s2: NgramSearcher<2>, s3: NgramSearcher<3>, s4: NgramSearcher<4>, lengths: Option<Mmap> }

impl WildcardSearcher {
    pub fn new(root: &str) -> Result<Self> {
        let lp = Path::new(root).join("lengths.bin");
        let lengths = if lp.exists() { Some(unsafe { Mmap::map(&StdFile::open(lp)?)? }) } else { None };
        Ok(Self { s1: NgramSearcher::new("unigram", root)?, s2: NgramSearcher::new("bigram", root)?, s3: NgramSearcher::new("trigram", root)?, s4: NgramSearcher::new("fourgram", root)?, lengths })
    }

    fn parse_to_segments(q: &str) -> (Vec<String>, Vec<i32>, Vec<bool>, usize, bool) {
        let mut original_parts = Vec::new(); let mut cur = String::new();
        for c in q.chars() { match c { '.'|'*' => { if !cur.is_empty() { original_parts.push(QueryPart::Fixed(cur.clone())); cur.clear(); }
                                                   if c=='.' { original_parts.push(QueryPart::AnyOne); } else { original_parts.push(QueryPart::AnySequence); } }
                                      _ => cur.push(c.to_ascii_uppercase()), } }
        if !cur.is_empty() { original_parts.push(QueryPart::Fixed(cur)); }
        let mut segments = Vec::new(); let mut min_gaps = Vec::new(); let mut is_var_gap = Vec::new();
        let (mut cg, mut cv) = (0, false);
        for part in original_parts { match part { QueryPart::Fixed(s) => {
            if s.len() <= 4 { segments.push(s); min_gaps.push(cg as i32); is_var_gap.push(cv); cg=0; cv=false; }
            else { for i in 0..=s.len()-4 { segments.push(s[i..i+4].to_string()); min_gaps.push(if i==0 {cg as i32} else {-3}); is_var_gap.push(if i==0 {cv} else {false}); } cg=0; cv=false; }
        } QueryPart::AnyOne => cg += 1, QueryPart::AnySequence => cv = true, } }
        (segments, min_gaps, is_var_gap, cg as usize, cv)
    }

    pub fn search(&self, query: &str, limit: Option<usize>) -> Result<Vec<u64>> {
        let mut q = query.trim();
        let starts_with_anchor = q.starts_with('^'); if starts_with_anchor { q = &q[1..]; }
        let ends_with_anchor = q.ends_with('$'); if ends_with_anchor { q = &q[..q.len()-1]; }
        let (segments, min_gaps, is_var_gap, trailing_cg, trailing_cv) = Self::parse_to_segments(q);
        if segments.is_empty() { return Ok(Vec::new()); }

        let mut segment_data = Vec::new();
        for s in &segments {
            let slices = match s.len() { 1=>self.s1.get_term_postings_slices(s.as_bytes()[0..1].try_into().unwrap()), 2=>self.s2.get_term_postings_slices(s.as_bytes()[0..2].try_into().unwrap()), 3=>self.s3.get_term_postings_slices(s.as_bytes()[0..3].try_into().unwrap()), _=>self.s4.get_term_postings_slices(s.as_bytes()[0..4].try_into().unwrap()), }?;
            let count = slices.iter().map(|(_, sl)| sl.len()).sum::<usize>(); segment_data.push((slices, count));
        }
        let mut sorted_indices: Vec<usize> = (0..segments.len()).collect(); sorted_indices.sort_by_key(|&i| segment_data[i].1);
        let rarest_idx = sorted_indices[0]; if segment_data[rarest_idx].1 == 0 { return Ok(Vec::new()); }

        let num_docs = self.lengths.as_ref().map(|m| m.len() / 2).unwrap_or(400_000_000);
        let bitset_threshold = (num_docs / 100).max(500); 
        let bitsets: DashMap<usize, Vec<AtomicU64>> = DashMap::new();
        sorted_indices.par_iter().skip(1).for_each(|&i| {
            if segment_data[i].1 > bitset_threshold && segment_data[i].1 < 10_000_000 {
                let bits: Vec<AtomicU64> = (0..(num_docs+63)/64).map(|_| AtomicU64::new(0)).collect();
                segment_data[i].0.par_iter().for_each(|(_, sl)| {
                    let mut c = Cursor::new(sl); let mut last = 0; while (c.position() as usize) < sl.len() { if let Ok(d) = c.read_u64_varint() { last+=d; bits[(last/64) as usize].fetch_or(1<<(last%64), AtomicOrdering::Relaxed); } else { break; } }
                });
                bitsets.insert(i, bits);
            }
        });

        let mut abs_min = vec![0i32; segments.len()]; let mut d_acc = 0i32;
        for i in 0..segments.len() { d_acc += min_gaps[i]; abs_min[i] = d_acc; d_acc += segments[i].len() as i32; }
        let mut rel_min = vec![0i32; segments.len()]; let mut has_var = vec![false; segments.len()];
        let (mut df, mut vf) = (0i32, false); for i in rarest_idx+1..segments.len() { df += segments[i-1].len() as i32 + min_gaps[i]; vf|=is_var_gap[i]; rel_min[i]=df; has_var[i]=vf; }
        let (mut db, mut vb) = (0i32, false); for i in (0..rarest_idx).rev() { db -= segments[i].len() as i32 + min_gaps[i+1]; vb|=is_var_gap[i+1]; rel_min[i]=db; has_var[i]=vb; }

        let rare_map_cache: DashMap<usize, HashMap<u64, Vec<u16>>> = DashMap::new(); 
        let m_count = AtomicUsize::new(0); let max_m = limit.unwrap_or(usize::MAX);
        
        let verify = |id: u64, p_p: u16| -> bool {
            if m_count.load(AtomicOrdering::Relaxed) >= max_m { return false; }
            for entry in bitsets.iter() { let b = entry.value(); if (b[(id/64) as usize].load(AtomicOrdering::Relaxed) & (1<<(id%64))) == 0 { return false; } }
            
            let t_len = self.lengths.as_ref().map(|m| u16::from_le_bytes(m[(id as usize * 2)..(id as usize * 2 + 2)].try_into().unwrap()));
            if starts_with_anchor { 
                let p_a = abs_min[rarest_idx]; 
                let v_b = (0..=rarest_idx).any(|i| is_var_gap[i]); 
                if (v_b && p_p < p_a as u16) || (!v_b && p_p != p_a as u16) { return false; } 
            }
            
            let mut forced_last = None;
            if ends_with_anchor { if let Some(tl) = t_len { 
                let l_idx = segments.len()-1; let l_len = segments[l_idx].len() as i32; let r_m = rel_min[l_idx]; let is_v = has_var[l_idx];
                let min_p_last = p_p as i32 + r_m;
                if trailing_cv { if (tl as i32) < min_p_last + l_len + trailing_cg as i32 { return false; } }
                else { let p_req = tl as i32 - trailing_cg as i32 - l_len; if p_req < min_p_last { return false; } if !is_v && p_req != min_p_last { return false; } forced_last = Some(p_req as u16); }
            }}
            
            for i in 0..segments.len() { if i == rarest_idx { continue; } 
                let s = &segments[i]; let r_m = rel_min[i]; let is_v = has_var[i]; let t_m = (p_p as i32 + r_m) as u16;
                let mut found = false;
                let p_req = if i == segments.len()-1 { forced_last } else { None };
                
                if let Some(pr) = p_req {
                    found = match s.len() { 1=>self.s1.contains_doc_id(s.as_bytes()[0..1].try_into().unwrap(), pr, id), 2=>self.s2.contains_doc_id(s.as_bytes()[0..2].try_into().unwrap(), pr, id), 3=>self.s3.contains_doc_id(s.as_bytes()[0..3].try_into().unwrap(), pr, id), _=>self.s4.contains_doc_id(s.as_bytes()[0..4].try_into().unwrap(), pr, id), }.unwrap_or(false);
                } else if !is_v { 
                    found = match s.len() { 1=>self.s1.contains_doc_id(s.as_bytes()[0..1].try_into().unwrap(), t_m, id), 2=>self.s2.contains_doc_id(s.as_bytes()[0..2].try_into().unwrap(), t_m, id), 3=>self.s3.contains_doc_id(s.as_bytes()[0..3].try_into().unwrap(), t_m, id), _=>self.s4.contains_doc_id(s.as_bytes()[0..4].try_into().unwrap(), t_m, id), }.unwrap_or(false);
                } else {
                    let map_entry = rare_map_cache.entry(i).or_insert_with(|| {
                        if segment_data[i].1 < 100_000 {
                            match s.len() { 1=>self.s1.search_anywhere(s.as_bytes()[0..1].try_into().unwrap()), 2=>self.s2.search_anywhere(s.as_bytes()[0..2].try_into().unwrap()), 3=>self.s3.search_anywhere(s.as_bytes()[0..3].try_into().unwrap()), _=>self.s4.search_anywhere(s.as_bytes()[0..4].try_into().unwrap()), }.unwrap_or_default()
                        } else { HashMap::new() }
                    });
                    if !map_entry.is_empty() {
                        if let Some(pl) = map_entry.get(&id) { if r_m > 0 { found = pl.iter().any(|&p| p >= t_m); } else { found = pl.iter().any(|&p| p <= t_m); } }
                    } else {
                        for &(p, sl) in &segment_data[i].0 {
                            if (r_m > 0 && p >= t_m) || (r_m < 0 && p <= t_m) {
                                let mut c = Cursor::new(sl); let mut last = 0;
                                while (c.position() as usize) < sl.len() { if let Ok(d) = c.read_u64_varint() { last += d; if last == id { found = true; break; } if last > id { break; } } else { break; } }
                            }
                            if found { break; }
                        }
                    }
                }
                if !found { return false; }
            } true
        };
        
        let (tx, rx) = std::sync::mpsc::channel();
        segment_data[rarest_idx].0.par_iter().for_each_with(tx, |tx, &(p_p, sl)| {
            let mut c = Cursor::new(sl); let mut last = 0; while (c.position() as usize) < sl.len() {
                if m_count.load(AtomicOrdering::Relaxed) >= max_m { break; }
                if let Ok(d) = c.read_u64_varint() { last += d; if verify(last, p_p) { if m_count.fetch_add(1, AtomicOrdering::Relaxed) < max_m { let _ = tx.send(last); } else { break; } } } else { break; }
            }
        });
        let mut res = Vec::new(); while let Ok(id) = rx.try_recv() { res.push(id); } res.sort_unstable(); res.dedup(); if let Some(l) = limit { res.truncate(l); } Ok(res)
    }

    pub fn search_ranked(&self, query: &str, limit: usize) -> Result<Vec<(u64, f32)>> {
        let mut q = query.trim();
        let starts_with_anchor = q.starts_with('^'); if starts_with_anchor { q = &q[1..]; }
        let ends_with_anchor = q.ends_with('$'); if ends_with_anchor { q = &q[..q.len()-1]; }
        let (segments, min_gaps, is_var_gap, trailing_cg, trailing_cv) = Self::parse_to_segments(q);
        if segments.is_empty() { return Ok(Vec::new()); }
        let mut segment_data = Vec::new();
        for s in &segments {
            let slices = match s.len() { 1=>self.s1.get_term_postings_slices(s.as_bytes()[0..1].try_into().unwrap()), 2=>self.s2.get_term_postings_slices(s.as_bytes()[0..2].try_into().unwrap()), 3=>self.s3.get_term_postings_slices(s.as_bytes()[0..3].try_into().unwrap()), _=>self.s4.get_term_postings_slices(s.as_bytes()[0..4].try_into().unwrap()), }?;
            let count = slices.iter().map(|(_, sl)| sl.len()).sum::<usize>(); segment_data.push((slices, count));
        }
        let mut sorted_indices: Vec<usize> = (0..segments.len()).collect(); sorted_indices.sort_by_key(|&i| segment_data[i].1);
        let rarest_idx = sorted_indices[0]; if segment_data[rarest_idx].1 == 0 { return Ok(Vec::new()); }
        let num_docs = self.lengths.as_ref().map(|m| m.len() / 2).unwrap_or(400_000_000);
        let bitset_threshold = (num_docs / 100).max(500); 
        let bitsets: DashMap<usize, Vec<AtomicU64>> = DashMap::new();
        sorted_indices.par_iter().skip(1).for_each(|&i| {
            if segment_data[i].1 > bitset_threshold && segment_data[i].1 < 10_000_000 {
                let bits: Vec<AtomicU64> = (0..(num_docs+63)/64).map(|_| AtomicU64::new(0)).collect();
                segment_data[i].0.par_iter().for_each(|(_, sl)| {
                    let mut c = Cursor::new(sl); let mut last = 0; while (c.position() as usize) < sl.len() { if let Ok(d) = c.read_u64_varint() { last+=d; bits[(last/64) as usize].fetch_or(1<<(last%64), AtomicOrdering::Relaxed); } else { break; } }
                });
                bitsets.insert(i, bits);
            }
        });
        let mut abs_min = vec![0i32; segments.len()]; let mut d_acc = 0i32;
        for i in 0..segments.len() { d_acc += min_gaps[i]; abs_min[i] = d_acc; d_acc += segments[i].len() as i32; }
        let mut rel_min = vec![0i32; segments.len()]; let mut has_var = vec![false; segments.len()];
        let (mut df, mut vf) = (0i32, false); for i in rarest_idx+1..segments.len() { df += segments[i-1].len() as i32 + min_gaps[i]; vf|=is_var_gap[i]; rel_min[i]=df; has_var[i]=vf; }
        let (mut db, mut vb) = (0i32, false); for i in (0..rarest_idx).rev() { db -= segments[i].len() as i32 + min_gaps[i+1]; vb|=is_var_gap[i+1]; rel_min[i]=db; has_var[i]=vb; }
        let n = num_docs as f32; let mut total_idf = 0.0; for i in 0..segments.len() { total_idf += (n / (segment_data[i].1 as f32 + 1.0)).ln(); }
        let rare_map_cache: DashMap<usize, HashMap<u64, Vec<u16>>> = DashMap::new();
        let count_tf = |id: u64, p_p: u16| -> usize {
            for entry in bitsets.iter() { let b = entry.value(); if (b[(id/64) as usize].load(AtomicOrdering::Relaxed) & (1<<(id%64))) == 0 { return 0; } }
            let t_l = self.lengths.as_ref().map(|m| u16::from_le_bytes(m[(id as usize * 2)..(id as usize * 2 + 2)].try_into().unwrap()));
            if starts_with_anchor { let p_a = abs_min[rarest_idx]; let v_b = (0..=rarest_idx).any(|i| is_var_gap[i]); if (v_b && p_p < p_a as u16) || (!v_b && p_p != p_a as u16) { return 0; } }
            let mut forced_last = None;
            if ends_with_anchor { if let Some(tl) = t_l { 
                let l_idx = segments.len()-1; let l_len = segments[l_idx].len() as i32; let r_m = rel_min[l_idx]; let is_v = has_var[l_idx];
                let min_p_last = p_p as i32 + r_m;
                if trailing_cv { if (tl as i32) < min_p_last + l_len + trailing_cg as i32 { return 0; } }
                else { let p_req = tl as i32 - trailing_cg as i32 - l_len; if p_req < min_p_last { return 0; } if !is_v && p_req != min_p_last { return 0; } forced_last = Some(p_req as u16); }
            }}
            for i in 0..segments.len() { if i == rarest_idx { continue; } let s = &segments[i]; let r_m = rel_min[i]; let is_v = has_var[i]; let t_m = (p_p as i32 + r_m) as u16;
                let mut found = false; let p_req = if i == segments.len()-1 { forced_last } else { None };
                if let Some(pr) = p_req { found = match s.len() { 1=>self.s1.contains_doc_id(s.as_bytes()[0..1].try_into().unwrap(), pr, id), 2=>self.s2.contains_doc_id(s.as_bytes()[0..2].try_into().unwrap(), pr, id), 3=>self.s3.contains_doc_id(s.as_bytes()[0..3].try_into().unwrap(), pr, id), _=>self.s4.contains_doc_id(s.as_bytes()[0..4].try_into().unwrap(), pr, id), }.unwrap_or(false); }
                else if !is_v { found = match s.len() { 1=>self.s1.contains_doc_id(s.as_bytes()[0..1].try_into().unwrap(), t_m, id), 2=>self.s2.contains_doc_id(s.as_bytes()[0..2].try_into().unwrap(), t_m, id), 3=>self.s3.contains_doc_id(s.as_bytes()[0..3].try_into().unwrap(), t_m, id), _=>self.s4.contains_doc_id(s.as_bytes()[0..4].try_into().unwrap(), t_m, id), }.unwrap_or(false); }
                else {
                    let map_e = rare_map_cache.entry(i).or_insert_with(|| { if segment_data[i].1 < 100_000 { match s.len() { 1=>self.s1.search_anywhere(s.as_bytes()[0..1].try_into().unwrap()), 2=>self.s2.search_anywhere(s.as_bytes()[0..2].try_into().unwrap()), 3=>self.s3.search_anywhere(s.as_bytes()[0..3].try_into().unwrap()), _=>self.s4.search_anywhere(s.as_bytes()[0..4].try_into().unwrap()), }.unwrap_or_default() } else { HashMap::new() } });
                    if !map_e.is_empty() { if let Some(pl) = map_e.get(&id) { if r_m > 0 { found = pl.iter().any(|&p| p >= t_m); } else { found = pl.iter().any(|&p| p <= t_m); } } }
                    else { for &(p, sl) in &segment_data[i].0 { if (r_m > 0 && p >= t_m) || (r_m < 0 && p <= t_m) { let mut c = Cursor::new(sl); let mut last = 0;
                                while (c.position() as usize) < sl.len() { if let Ok(d) = c.read_u64_varint() { last += d; if last == id { found = true; break; } if last > id { break; } } else { break; } } } if found { break; } } }
                }
                if !found { return 0; }
            } 1
        };
        let scores = DashMap::<u64, f32>::new();
        segment_data[rarest_idx].0.par_iter().for_each(|&(p_p, sl)| {
            let mut c = Cursor::new(sl); let mut last = 0; while (c.position() as usize) < sl.len() {
                if let Ok(d) = c.read_u64_varint() { last += d; let tf = count_tf(last, p_p); if tf > 0 { *scores.entry(last).or_insert(0.0) += tf as f32 * total_idf; } } else { break; }
            }
        });
        let mut res: Vec<_> = scores.into_iter().collect(); res.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(Ordering::Equal)); res.truncate(limit); Ok(res)
    }
}

#[derive(Eq, PartialEq)]
struct MergeEntry { term: Vec<u8>, pos: u16, chunk_idx: usize }
impl Ord for MergeEntry { fn cmp(&self, other: &Self) -> Ordering { match other.term.cmp(&self.term) { Ordering::Equal => other.pos.cmp(&self.pos), ord => ord } } }
impl PartialOrd for MergeEntry { fn partial_cmp(&self, other: &Self) -> Option<Ordering> { Some(self.cmp(other)) } }

async fn write_ngram_chunk<const N: usize>(ngram_name: &str, chunk_idx: usize, ngram_map: HashMap<([u8; N], u16), Vec<u64>>, root_path: &str) -> Result<()> {
    let chunk_dir = Path::new(root_path).join("chunks"); fs::create_dir_all(&chunk_dir).await?;
    let mut data_file = OpenOptions::new().write(true).create(true).truncate(true).open(chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx))).await?;
    let mut offset_file = OpenOptions::new().write(true).create(true).truncate(true).open(chunk_dir.join(format!("{}_{}.offsets", ngram_name, chunk_idx))).await?;
    let mut starts_file = OpenOptions::new().write(true).create(true).truncate(true).open(chunk_dir.join(format!("{}_{}.starts", ngram_name, chunk_idx))).await?;
    let mut current_offset: u64 = 0; let mut entry_count: u64 = 0;
    let mut data_buffer = Vec::with_capacity(10 * 1024 * 1024); let mut offset_buffer = Vec::with_capacity(10 * 1024 * 1024); let mut starts_buffer = Vec::with_capacity(1 * 1024 * 1024);
    let mut entries: Vec<_> = ngram_map.into_iter().collect(); entries.sort_unstable_by(|(k1, p1), (k2, p2)| k1.cmp(k2).then(p1.cmp(p2)));
    let mut last_term: Option<[u8; N]> = None;
    for ((term, pos), mut doc_ids) in entries {
        if last_term != Some(term) { starts_buffer.extend_from_slice(&term); starts_buffer.extend_from_slice(&entry_count.to_le_bytes()); last_term = Some(term); }
        doc_ids.sort_unstable(); let mut last_id: u64 = 0; let start_len = data_buffer.len();
        for &doc_id in &doc_ids { data_buffer.write_u64_varint(doc_id - last_id).unwrap(); last_id = doc_id; }
        let len = (data_buffer.len() - start_len) as u64; offset_buffer.extend_from_slice(&pos.to_le_bytes()); offset_buffer.extend_from_slice(&current_offset.to_le_bytes());
        current_offset += len; entry_count += 1;
        if data_buffer.len() > 32 * 1024 * 1024 { data_file.write_all(&data_buffer).await?; data_buffer.clear(); }
        if offset_buffer.len() > 32 * 1024 * 1024 { offset_file.write_all(&offset_buffer).await?; offset_buffer.clear(); }
    }
    data_file.write_all(&data_buffer).await?; offset_file.write_all(&offset_buffer).await?; starts_file.write_all(&starts_buffer).await?; Ok(())
}

async fn merge_chunks(ngram_name: &str, num_chunks: usize, root_path: &str, term_size: usize) -> Result<()> {
    log_info!("Merging {} chunks for {}...", num_chunks, ngram_name);
    let chunk_dir = Path::new(root_path).join("chunks");
    let mut offset_mmaps = Vec::new(); let mut data_mmaps = Vec::new(); let mut chunk_starts_data = Vec::new(); let mut chunk_term_ptrs = vec![0usize; num_chunks];
    for i in 0..num_chunks {
        offset_mmaps.push(Some(unsafe { Mmap::map(&StdFile::open(chunk_dir.join(format!("{}_{}.offsets", ngram_name, i)))?)? }));
        data_mmaps.push(Some(unsafe { Mmap::map(&StdFile::open(chunk_dir.join(format!("{}_{}.data", ngram_name, i)))?)? }));
        let starts_mmap = unsafe { Mmap::map(&StdFile::open(chunk_dir.join(format!("{}_{}.starts", ngram_name, i)))?)? };
        let mut chunk_starts = Vec::new(); let mut cursor = Cursor::new(&starts_mmap);
        while (cursor.position() as usize) < starts_mmap.len() {
            let mut term = vec![0u8; term_size]; cursor.read_exact(&mut term).unwrap();
            let mut buf = [0u8; 8]; cursor.read_exact(&mut buf).unwrap(); chunk_starts.push((term, u64::from_le_bytes(buf) as usize));
        }
        chunk_starts_data.push(chunk_starts);
    }
    let mut final_data_file = OpenOptions::new().write(true).create(true).truncate(true).open(Path::new(root_path).join(format!("{}.data", ngram_name))).await?;
    let mut final_offset_file = OpenOptions::new().write(true).create(true).truncate(true).open(Path::new(root_path).join(format!("{}.offsets", ngram_name))).await?;
    let mut final_starts_file = OpenOptions::new().write(true).create(true).truncate(true).open(Path::new(root_path).join(format!("{}.starts", ngram_name))).await?;
    let mut heap = BinaryHeap::new(); let mut chunk_ptrs = vec![0usize; num_chunks];
    for i in 0..num_chunks { if let Some(ref mmap) = offset_mmaps[i] { if !mmap.is_empty() { let term = chunk_starts_data[i][0].0.clone(); let pos = u16::from_le_bytes(mmap[0..2].try_into().unwrap()); heap.push(MergeEntry { term, pos, chunk_idx: i }); } } }
    let mut current_offset: u64 = 0; let mut entry_count: u64 = 0;
    let mut data_buffer = Vec::with_capacity(32 * 1024 * 1024); let mut offset_buffer = Vec::with_capacity(32 * 1024 * 1024); let mut starts_buffer = Vec::with_capacity(1 * 1024 * 1024);
    let mut last_term: Option<Vec<u8>> = None;
    while let Some(top) = heap.pop() {
        let mut combined_postings = Vec::new(); let current_term = top.term.clone(); let current_pos = top.pos; let mut current_entries = vec![top];
        while let Some(next) = heap.peek() { if next.term == current_term && next.pos == current_pos { current_entries.push(heap.pop().unwrap()); } else { break; } }
        if last_term.as_deref() != Some(&current_term) { starts_buffer.extend_from_slice(&current_term); starts_buffer.extend_from_slice(&entry_count.to_le_bytes()); last_term = Some(current_term.clone()); }
        for entry in &current_entries {
            let chunk_idx = entry.chunk_idx; let start = chunk_ptrs[chunk_idx] * 10;
            let (off, len) = { let mmap = offset_mmaps[chunk_idx].as_ref().unwrap(); let off = u64::from_le_bytes(mmap[start + 2..start + 10].try_into().unwrap());
                let next_off = if (chunk_ptrs[chunk_idx] + 1) * 10 < mmap.len() { u64::from_le_bytes(mmap[(chunk_ptrs[chunk_idx] + 1) * 10 + 2..(chunk_ptrs[chunk_idx] + 1) * 10 + 10].try_into().unwrap()) } else { data_mmaps[chunk_idx].as_ref().unwrap().len() as u64 }; (off, next_off - off) };
            let mut cursor = Cursor::new(&data_mmaps[chunk_idx].as_ref().unwrap()[off as usize..(off + len) as usize]);
            let mut last_id = 0; while (cursor.position() as usize) < len as usize { let delta = cursor.read_u64_varint().unwrap(); let doc_id = last_id + delta; combined_postings.push(doc_id); last_id = doc_id; }
            chunk_ptrs[chunk_idx] += 1; let mmap_len = offset_mmaps[chunk_idx].as_ref().unwrap().len();
            if chunk_ptrs[chunk_idx] * 10 < mmap_len {
                let s = chunk_ptrs[chunk_idx] * 10; let mmap = offset_mmaps[chunk_idx].as_ref().unwrap(); let term_ptr = chunk_term_ptrs[chunk_idx]; let mut next_term_ptr = term_ptr;
                if term_ptr + 1 < chunk_starts_data[chunk_idx].len() { if chunk_ptrs[chunk_idx] >= chunk_starts_data[chunk_idx][term_ptr + 1].1 { next_term_ptr += 1; chunk_term_ptrs[chunk_idx] = next_term_ptr; } }
                let next_term = chunk_starts_data[chunk_idx][next_term_ptr].0.clone(); let next_pos = u16::from_le_bytes(mmap[s..s+2].try_into().unwrap());
                heap.push(MergeEntry { term: next_term, pos: next_pos, chunk_idx });
            } else {
                offset_mmaps[chunk_idx] = None; data_mmaps[chunk_idx] = None;
                let _ = std::fs::remove_file(chunk_dir.join(format!("{}_{}.offsets", ngram_name, chunk_idx)));
                let _ = std::fs::remove_file(chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx)));
                let _ = std::fs::remove_file(chunk_dir.join(format!("{}_{}.starts", ngram_name, chunk_idx)));
                log_info!("Exhausted chunk {} for {}.", chunk_idx, ngram_name);
            }
        }
        combined_postings.sort_unstable(); combined_postings.dedup();
        let mut last_id = 0; let start_len = data_buffer.len();
        for id in combined_postings { data_buffer.write_u64_varint(id - last_id).unwrap(); last_id = id; }
        let len = (data_buffer.len() - start_len) as u64; offset_buffer.extend_from_slice(&current_pos.to_le_bytes()); offset_buffer.extend_from_slice(&current_offset.to_le_bytes());
        current_offset += len; entry_count += 1;
        if data_buffer.len() > 64 * 1024 * 1024 { final_data_file.write_all(&data_buffer).await?; data_buffer.clear(); }
        if offset_buffer.len() > 64 * 1024 * 1024 { final_offset_file.write_all(&offset_buffer).await?; offset_buffer.clear(); }
        if starts_buffer.len() > 8 * 1024 * 1024 { final_starts_file.write_all(&starts_buffer).await?; starts_buffer.clear(); }
    }
    final_data_file.write_all(&data_buffer).await?; final_offset_file.write_all(&offset_buffer).await?; final_starts_file.write_all(&starts_buffer).await?; log_info!("Merged {} final index.", ngram_name); Ok(())
}

fn get_reader(path_or_url: &str) -> Result<Box<dyn Read>> {
    if path_or_url.starts_with("http") { Ok(Box::new(reqwest::blocking::get(path_or_url)?)) } else { Ok(Box::new(StdFile::open(path_or_url)?)) }
}

async fn save_lengths(files: &[String], root: &str) -> Result<()> {
    let path = Path::new(root).join("lengths.bin"); if path.exists() { return Ok(()); }
    log_info!("Indexing lengths..."); let mut file = OpenOptions::new().write(true).create(true).truncate(true).open(path).await?;
    let mut buffer = Vec::with_capacity(10 * 1024 * 1024);
    for f in files {
        let mut rdr = CsvReader::from_reader(GzDecoder::new(get_reader(f)?));
        for result in rdr.records() { let record = result?; let text = record.get(record.len()-1).unwrap(); buffer.extend_from_slice(&(text.len() as u16).to_le_bytes()); if buffer.len() > 8 * 1024 * 1024 { file.write_all(&buffer).await?; buffer.clear(); } }
    }
    file.write_all(&buffer).await?; Ok(())
}

async fn process_ngram_level_multi<const N: usize>(ngram_name: &str, files: &[String], root: &str) -> Result<()> {
    log_info!("Processing {} level...", ngram_name); if Path::new(root).join(format!("{}.data", ngram_name)).exists() { return Ok(()); }
    let chunk_dir = Path::new(root).join("chunks"); let mut chunk_idx = 0; let mut global_doc_id = 0;
    for file_chunk in files.chunks(23) {
        if chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx)).exists() {
            for f in file_chunk { global_doc_id += CsvReader::from_reader(GzDecoder::new(get_reader(f)?)).records().count() as u64; }
            chunk_idx += 1; continue;
        }
        let mut map: HashMap<([u8; N], u16), Vec<u64>> = HashMap::new();
        for f in file_chunk {
            let mut rdr = CsvReader::from_reader(GzDecoder::new(get_reader(f)?));
            for result in rdr.records() {
                let record = result?; let text = record.get(record.len()-1).unwrap().as_bytes();
                for pos in 0..text.len() { if pos + N <= text.len() { let mut term = [0u8; N]; term.copy_from_slice(&text[pos..pos+N]); map.entry((term, pos as u16)).or_default().push(global_doc_id); } }
                global_doc_id += 1;
            }
        }
        write_ngram_chunk(ngram_name, chunk_idx, map, root).await?; chunk_idx += 1;
    }
    merge_chunks(ngram_name, chunk_idx, root, N).await?; Ok(())
}

async fn create_index_multi(files: &[String], root: &str) -> Result<()> {
    save_lengths(files, root).await?; process_ngram_level_multi::<1>("unigram", files, root).await?; process_ngram_level_multi::<2>("bigram", files, root).await?; process_ngram_level_multi::<3>("trigram", files, root).await?; process_ngram_level_multi::<4>("fourgram", files, root).await?; Ok(())
}

fn list_gcs_objects(bucket: &str) -> Result<Vec<String>> {
    let url = format!("https://storage.googleapis.com/storage/v1/b/{}/o", bucket);
    let resp: GcsListResponse = reqwest::blocking::get(url)?.json()?;
    Ok(resp.items.into_iter().filter(|i| i.name.ends_with(".gz")).map(|i| i.media_link).collect())
}

#[tokio::main]
async fn main() -> Result<()> {
    let mut root = "C:\\Users\\pkolt\\ed\\ttds\\projects\\ttdscw3\\rust\\index".to_string();
    let mut metadata_dir = "C:\\Users\\pkolt\\Downloads".to_string();
    let args: Vec<String> = std::env::args().collect();
    if args.len() > 2 {
        let root = &args[1]; let query = &args[2]; let limit = args.get(3).and_then(|s| s.parse::<usize>().ok());
        if let Ok(ws) = WildcardSearcher::new(root) {
            let start = std::time::Instant::now();
            if let Ok(m) = ws.search(query, limit) {
                println!("Found {} matches in {:?}\nFirst IDs: {:?}", m.len(), start.elapsed(), &m[..m.len().min(10)]);
            }
        }
        return Ok(());
    }
    let mut stdin = BufReader::new(tokio::io::stdin()).lines();
    println!("Protein Sequence CLI\nCurrent Index Root: {}\nCurrent Metadata Dir: {}\nCommands: set_index_root, set_metadata_dir, index_local, index_gcs, search, rank, exit", root, metadata_dir);
    while let Some(line) = stdin.next_line().await? {
        let input = line.trim();
        if input == "exit" { break; }
        else if input.starts_with("set_index_root ") { root = input[15..].trim().to_string(); }
        else if input.starts_with("set_metadata_dir ") { metadata_dir = input[17..].trim().to_string(); }
        else if input == "index_local" {
            let pattern = format!("{}/metadata-*.gz", metadata_dir);
            let files: Vec<String> = glob(&pattern)?.filter_map(Result::ok).map(|p| p.to_string_lossy().into_owned()).collect();
            create_index_multi(&files, &root).await?;
        } else if input.starts_with("index_gcs ") {
            let parts: Vec<&str> = input.split_whitespace().collect();
            if parts.len() < 2 { continue; }
            if let Ok(mut files) = list_gcs_objects(parts[1]) {
                if let Some(l) = parts.get(2).and_then(|s| s.parse::<usize>().ok()) { files.truncate(l); }
                create_index_multi(&files, &root).await?;
            }
        } else if input.starts_with("search ") {
            let parts: Vec<&str> = input[7..].split_whitespace().collect();
            if parts.is_empty() { continue; }
            let limit = parts.get(1).and_then(|s| s.parse::<usize>().ok());
            if let Ok(ws) = WildcardSearcher::new(&root) {
                let start = std::time::Instant::now();
                if let Ok(m) = ws.search(parts[0], limit) {
                    println!("Found {} matches in {:?}\nFirst IDs: {:?}", m.len(), start.elapsed(), &m[..m.len().min(10)]);
                }
            }
        } else if input.starts_with("rank ") {
            let parts: Vec<&str> = input[5..].split_whitespace().collect();
            if parts.is_empty() { continue; }
            let limit = parts.get(1).and_then(|s| s.parse::<usize>().ok()).unwrap_or(10);
            if let Ok(ws) = WildcardSearcher::new(&root) {
                let start = std::time::Instant::now();
                if let Ok(m) = ws.search_ranked(parts[0], limit) {
                    println!("Top {} matches in {:?}", m.len(), start.elapsed());
                    for (id, score) in m { println!("  Doc ID: {}, Score: {:.4}", id, score); }
                }
            }
        }
    }
    Ok(())
}
