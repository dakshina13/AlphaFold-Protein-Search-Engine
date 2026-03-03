use anyhow::Result;
use chrono::Local;
use csv::Reader as CsvReader;
use flate2::read::GzDecoder;
use memmap2::Mmap;
use rayon::prelude::*;
use serde::Deserialize;
use std::cmp::{Ordering, Reverse};
use std::collections::{BinaryHeap, HashMap};
use std::fs::File as StdFile;
use std::io::{Cursor, Read};
use std::path::Path;
use tokio::fs::{self, OpenOptions};
use tokio::io::AsyncWriteExt;
use varint_rs::{VarintReader, VarintWriter};

#[macro_export]
macro_rules! log_info {
    ($($arg:tt)*) => {
        println!("[{}] {}", Local::now().format("%Y-%m-%d %H:%M:%S.%f"), format!($($arg)*));
    }
}

#[derive(Deserialize)]
pub struct GcsListResponse {
    pub items: Vec<GcsItem>,
}

#[derive(Deserialize)]
pub struct GcsItem {
    pub name: String,
    #[serde(rename = "mediaLink")]
    pub media_link: String,
}

// Add this struct near the top of engine.rs
#[derive(Debug, Clone, Default)]
pub struct SearchFilters {
    pub doc_id_range: Option<(u64, u64)>,   // (min_id, max_id) inclusive bounds for TaxID/Species
    pub length_range: Option<(usize, usize)>, // (min_len, max_len) inclusive bounds for protein length
}

pub struct PositionalCursor<'a> {
    pub data: &'a [u8],
    pub skips: &'a [u8],
    pub num_docs: u32,
    pub cursor: Cursor<&'a [u8]>,
    pub current_doc: u64,
    pub current_positions: Vec<u16>,
    pub docs_read: u32,
}

impl<'a> PositionalCursor<'a> {
    pub fn new(data: &'a [u8], skips: &'a [u8], data_off: u64, _skip_off: u64, num_docs: u32) -> Self {
        let mut cursor = Cursor::new(data);
        cursor.set_position(data_off);
        Self {
            data,
            skips,
            num_docs,
            cursor,
            current_doc: 0,
            current_positions: Vec::new(),
            docs_read: 0,
        }
    }

    pub fn next(&mut self) -> bool {
        if self.docs_read >= self.num_docs { return false; }
        if let Ok(delta) = self.cursor.read_u64_varint() {
            self.current_doc += delta;
            let num_pos = self.cursor.read_u64_varint().unwrap();
            self.current_positions.clear();
            let mut last_p = 0u16;
            for _ in 0..num_pos {
                let p_delta = self.cursor.read_u64_varint().unwrap() as u16;
                last_p += p_delta;
                self.current_positions.push(last_p);
            }
            self.docs_read += 1;
            true
        } else { false }
    }

    pub fn advance_to(&mut self, target_doc: u64) -> bool {
        if self.current_doc >= target_doc && self.docs_read > 0 { return self.current_doc == target_doc; }

        let skip_block_size = 16;
        let num_skips = self.skips.len() / skip_block_size;
        let mut skip_idx = self.docs_read as usize / 128;
        
        while skip_idx + 1 < num_skips {
            let next_skip_doc = u64::from_le_bytes(self.skips[(skip_idx + 1) * skip_block_size..(skip_idx + 1) * skip_block_size + 8].try_into().unwrap());
            if next_skip_doc <= target_doc {
                let next_skip_off = u64::from_le_bytes(self.skips[(skip_idx + 1) * skip_block_size + 8..(skip_idx + 1) * skip_block_size + 16].try_into().unwrap());
                self.current_doc = next_skip_doc;
                self.cursor.set_position(next_skip_off);
                let _ = self.cursor.read_u64_varint(); 
                let num_pos = self.cursor.read_u64_varint().unwrap();
                self.current_positions.clear();
                let mut last_p = 0u16;
                for _ in 0..num_pos {
                    let p_delta = self.cursor.read_u64_varint().unwrap() as u16;
                    last_p += p_delta;
                    self.current_positions.push(last_p);
                }
                self.docs_read = (skip_idx + 1) as u32 * 128 + 1;
                skip_idx += 1;
            } else { break; }
        }

        while self.current_doc < target_doc {
            if !self.next() { break; }
        }
        self.current_doc == target_doc
    }
}

pub struct NgramSearcher<const N: usize> {
    pub data_mmap: Mmap,
    pub offset_mmap: Mmap,
    pub starts_mmap: Mmap,
    pub skips_mmap: Mmap,
}

impl<const N: usize> NgramSearcher<N> {
    pub fn new(ngram_name: &str, root_path: &str) -> Result<Self> {
        let root = Path::new(root_path);
        let data_mmap =
            unsafe { Mmap::map(&StdFile::open(root.join(format!("{}.data", ngram_name)))?)? };
        let offset_mmap = unsafe {
            Mmap::map(&StdFile::open(
                root.join(format!("{}.offsets", ngram_name)),
            )?)?
        };
        let starts_mmap =
            unsafe { Mmap::map(&StdFile::open(root.join(format!("{}.starts", ngram_name)))?)? };
        let skips_p = root.join(format!("{}.skips", ngram_name));
        let skips_mmap = if skips_p.exists() {
            unsafe { Mmap::map(&StdFile::open(skips_p)?)? }
        } else {
            unsafe { Mmap::map(&StdFile::open(root.join(format!("{}.data", ngram_name)))?)? } // Placeholder if empty
        };
        Ok(Self {
            data_mmap,
            offset_mmap,
            starts_mmap,
            skips_mmap,
        })
    }

    pub fn get_term_count(&self, target_term: [u8; N]) -> usize {
        if let Some((_, _, docs, _)) = self.get_term_info(target_term) {
            docs as usize
        } else { 0 }
    }

    pub fn get_term_info(&self, target_term: [u8; N]) -> Option<(u64, u64, u32, u32)> {
        let starts = &self.starts_mmap;
        let es = N + 8;
        let num = starts.len() / es;
        let mut low = 0;
        let mut high = num;
        while low < high {
            let mid = low + (high - low) / 2;
            match starts[mid * es..mid * es + N].cmp(&target_term) {
                Ordering::Equal => {
                    let idx = u64::from_le_bytes(starts[mid * es + N..mid * es + N + 8].try_into().unwrap()) as usize;
                    let off = idx * 24;
                    let data_off = u64::from_le_bytes(self.offset_mmap[off..off+8].try_into().unwrap());
                    let skip_off = u64::from_le_bytes(self.offset_mmap[off+8..off+16].try_into().unwrap());
                    let docs = u32::from_le_bytes(self.offset_mmap[off+16..off+20].try_into().unwrap());
                    let occs = u32::from_le_bytes(self.offset_mmap[off+20..off+24].try_into().unwrap());
                    return Some((data_off, skip_off, docs, occs));
                }
                Ordering::Less => low = mid + 1,
                Ordering::Greater => high = mid,
            }
        }
        None
    }

    pub fn get_term_skip_slice(&self, target_term: [u8; N]) -> &[u8] {
        if let Some((_, skip_off, docs, _)) = self.get_term_info(target_term) {
            let num_skips = (docs + 127) / 128;
            let len = (num_skips * 16) as usize;
            &self.skips_mmap[skip_off as usize..skip_off as usize + len]
        } else { &[] }
    }
}

pub struct WildcardSearcher {
    pub s1: NgramSearcher<1>,
    pub s2: NgramSearcher<2>,
    pub s3: NgramSearcher<3>,
    pub s4: NgramSearcher<4>,
    pub seq_data: Option<Mmap>,
    pub seq_offsets: Option<Mmap>,
}

#[derive(Debug)]
pub enum BooleanExpr {
    Pattern(String),
    And(Box<BooleanExpr>, Box<BooleanExpr>),
    Or(Box<BooleanExpr>, Box<BooleanExpr>),
    AndNot(Box<BooleanExpr>, Box<BooleanExpr>),
}

impl WildcardSearcher {
    pub fn new(root: &str) -> Result<Self> {
        let dp = Path::new(root).join("sequences.txt");
        let seq_data = if dp.exists() { Some(unsafe { Mmap::map(&StdFile::open(dp)?)? }) } else { None };
        let op = Path::new(root).join("seq_offsets.bin");
        let seq_offsets = if op.exists() { Some(unsafe { Mmap::map(&StdFile::open(op)?)? }) } else { None };
        Ok(Self {
            s1: NgramSearcher::new("unigram", root)?,
            s2: NgramSearcher::new("bigram", root)?,
            s3: NgramSearcher::new("trigram", root)?,
            s4: NgramSearcher::new("fourgram", root)?,
            seq_data,
            seq_offsets,
        })
    }

    pub fn tokenize(query: &str) -> Vec<String> {
        let mut tokens = Vec::new();
        let mut chars = query.chars().peekable();
        while let Some(&c) = chars.peek() {
            match c {
                '&' | '|' | '~' | '(' | ')' => {
                    tokens.push(c.to_string());
                    chars.next();
                }
                ' ' | '\t' | '\r' | '\n' => {
                    chars.next();
                }
                _ => {
                    let mut s = String::new();
                    while let Some(&nc) = chars.peek() {
                        if "&|~() ".contains(nc) { break; }
                        s.push(nc);
                        chars.next();
                    }
                    if !s.is_empty() { tokens.push(s); }
                }
            }
        }
        tokens
    }

    pub fn parse_expr(tokens: &[String], pos: &mut usize) -> Result<BooleanExpr> {
        let mut node = Self::parse_term(tokens, pos)?;
        while *pos < tokens.len() && tokens[*pos] == "|" {
            *pos += 1;
            let right = Self::parse_term(tokens, pos)?;
            node = BooleanExpr::Or(Box::new(node), Box::new(right));
        }
        Ok(node)
    }

    pub fn parse_term(tokens: &[String], pos: &mut usize) -> Result<BooleanExpr> {
        let mut node = Self::parse_factor(tokens, pos)?;
        loop {
            if *pos >= tokens.len() { break; }
            let op = tokens[*pos].clone();
            if op == "&" || op == "~" {
                *pos += 1;
                let right = Self::parse_factor(tokens, pos)?;
                if op == "&" { node = BooleanExpr::And(Box::new(node), Box::new(right)); }
                else { node = BooleanExpr::AndNot(Box::new(node), Box::new(right)); }
            } else if op == "|" || op == ")" {
                break;
            } else {
                let right = Self::parse_factor(tokens, pos)?;
                node = BooleanExpr::And(Box::new(node), Box::new(right));
            }
        }
        Ok(node)
    }

    pub fn parse_factor(tokens: &[String], pos: &mut usize) -> Result<BooleanExpr> {
        if *pos < tokens.len() && tokens[*pos] == "(" {
            *pos += 1;
            let node = Self::parse_expr(tokens, pos)?;
            if *pos < tokens.len() && tokens[*pos] == ")" {
                *pos += 1;
                Ok(node)
            } else {
                Err(anyhow::anyhow!("Missing closing parenthesis"))
            }
        } else if *pos < tokens.len() {
            let s = tokens[*pos].clone();
            *pos += 1;
            Ok(BooleanExpr::Pattern(s))
        } else {
            Err(anyhow::anyhow!("Unexpected end of query"))
        }
    }

    fn estimate_count(&self, expr: &BooleanExpr) -> usize {
        match expr {
            BooleanExpr::Pattern(p) => {
                let (segments, _, _, _, _) = Self::parse_to_segments(p);
                if segments.is_empty() { return 0; }
                segments.iter().map(|choices| {
                    choices.iter().map(|s| {
                        let info = match s.len() {
                            1 => self.s1.get_term_info(s.as_bytes()[0..1].try_into().unwrap()),
                            2 => self.s2.get_term_info(s.as_bytes()[0..2].try_into().unwrap()),
                            3 => self.s3.get_term_info(s.as_bytes()[0..3].try_into().unwrap()),
                            _ => self.s4.get_term_info(s.as_bytes()[0..4].try_into().unwrap()),
                        };
                        info.map(|(_, _, docs, _)| docs as usize).unwrap_or(0)
                    }).sum::<usize>()
                }).min().unwrap_or(0)
            }
            BooleanExpr::And(l, r) => self.estimate_count(l).min(self.estimate_count(r)),
            BooleanExpr::Or(l, r) => self.estimate_count(l) + self.estimate_count(r),
            BooleanExpr::AndNot(l, _r) => self.estimate_count(l),
        }
    }

    // Update evaluate to pass filters down the recursive chain
    pub fn evaluate(&self, expr: &BooleanExpr, filter: Option<&[u64]>, limit: Option<usize>, filters: &SearchFilters) -> Result<Vec<u64>> {
        match expr {
            BooleanExpr::Pattern(p) => self.search_internal(p, limit, filter, filters),
            BooleanExpr::And(l, r) => {
                let (rare, other) = if self.estimate_count(l) <= self.estimate_count(r) { (l, r) } else { (r, l) };
                let left = self.evaluate(rare, filter, None, filters)?;
                if left.is_empty() { return Ok(Vec::new()); }
                self.evaluate(other, Some(&left), limit, filters)
            }
            BooleanExpr::Or(l, r) => {
                let left = self.evaluate(l, filter, None, filters)?;
                let right = self.evaluate(r, filter, None, filters)?;
                let mut res = Self::union(&left, &right);
                if let Some(l) = limit { res.truncate(l); }
                Ok(res)
            }
            BooleanExpr::AndNot(l, r) => {
                let left = self.evaluate(l, filter, None, filters)?;
                if left.is_empty() { return Ok(Vec::new()); }
                let right = self.evaluate(r, Some(&left), None, filters)?;
                let mut res = Self::difference(&left, &right);
                if let Some(l) = limit { res.truncate(l); }
                Ok(res)
            }
        }
    }

    #[allow(dead_code)]
    fn intersect(a: &[u64], b: &[u64]) -> Vec<u64> {
        let mut res = Vec::new();
        let (mut i, mut j) = (0, 0);
        while i < a.len() && j < b.len() {
            if a[i] == b[j] { res.push(a[i]); i += 1; j += 1; }
            else if a[i] < b[j] { i += 1; }
            else { j += 1; }
        }
        res
    }

    fn union(a: &[u64], b: &[u64]) -> Vec<u64> {
        let mut res = Vec::with_capacity(a.len() + b.len());
        let (mut i, mut j) = (0, 0);
        while i < a.len() || j < b.len() {
            if i < a.len() && (j == b.len() || a[i] < b[j]) {
                res.push(a[i]); i += 1;
            } else if j < b.len() && (i == a.len() || b[j] < a[i]) {
                res.push(b[j]); j += 1;
            } else {
                res.push(a[i]); i += 1; j += 1;
            }
        }
        res
    }

    fn difference(a: &[u64], b: &[u64]) -> Vec<u64> {
        let mut res = Vec::new();
        let (mut i, mut j) = (0, 0);
        while i < a.len() {
            if j < b.len() {
                if a[i] == b[j] { i += 1; j += 1; }
                else if a[i] < b[j] { res.push(a[i]); i += 1; }
                else { j += 1; }
            } else {
                res.push(a[i]); i += 1;
            }
        }
        res
    }

    fn expand_dots(s: &str) -> Vec<String> {
        let mut res = vec![String::new()];
        for c in s.chars() {
            if c == '.' {
                let mut next = Vec::with_capacity(res.len() * 20);
                for r in res {
                    for &aa in b"ACDEFGHIKLMNPQRSTVWY" {
                        let mut r2 = r.clone();
                        r2.push(aa as char);
                        next.push(r2);
                    }
                }
                res = next;
            } else {
                for r in &mut res {
                    r.push(c);
                }
            }
        }
        res
    }

    pub fn parse_to_segments(q: &str) -> (Vec<Vec<String>>, Vec<i32>, Vec<bool>, usize, bool) {
        let mut segments = Vec::new();
        let mut min_gaps = Vec::new();
        let mut is_var_gap = Vec::new();
        let (mut cg, mut cv, mut i) = (0usize, false, 0usize);
        let chars: Vec<char> = q.chars().collect();
        while i < chars.len() {
            match chars[i] {
                '.' => { cg += 1; i += 1; }
                '*' => { cv = true; i += 1; }
                '(' => {
                    let (mut choices, mut current_choice, mut depth) = (Vec::new(), String::new(), 1);
                    i += 1;
                    while i < chars.len() && depth > 0 {
                        match chars[i] {
                            '(' => { depth += 1; current_choice.push('('); }
                            ')' => { depth -= 1; if depth > 0 { current_choice.push(')'); } }
                            '|' if depth == 1 => {
                                choices.extend(Self::expand_dots(&current_choice.to_ascii_uppercase()));
                                current_choice = String::new();
                            }
                            _ => current_choice.push(chars[i]),
                        }
                        i += 1;
                    }
                    if !current_choice.is_empty() { 
                        choices.extend(Self::expand_dots(&current_choice.to_ascii_uppercase())); 
                    }
                    if !choices.is_empty() {
                        segments.push(choices); min_gaps.push(cg as i32); is_var_gap.push(cv);
                        cg = 0; cv = false;
                    }
                }
                _ => {
                    let mut s = Vec::new();
                    while i < chars.len() && !"*(".contains(chars[i]) { s.push(chars[i].to_ascii_uppercase()); i += 1; }
                    if !s.is_empty() {
                        let mut j = 0;
                        while j < s.len() {
                            let mut take = 0;
                            for l in 1..=4 {
                                if j + l > s.len() { break; }
                                let sub = &s[j..j+l];
                                let dot_count = sub.iter().filter(|&&c| c == '.').count();
                                if dot_count > 1 { break; }
                                if dot_count == sub.len() { continue; } // All dots, handle as gap
                                if sub[sub.len() - 1] == '.' { continue; } // Don't end n-gram with dot
                                take = l;
                            }
                            if take > 0 {
                                let sub_str: String = s[j..j+take].iter().collect();
                                segments.push(Self::expand_dots(&sub_str));
                                min_gaps.push(cg as i32); is_var_gap.push(cv);
                                cg = 0; cv = false; j += take;
                            } else {
                                if s[j] == '.' { cg += 1; }
                                j += 1;
                            }
                        }
                    }
                }
            }
        }
        (segments, min_gaps, is_var_gap, cg as usize, cv)
    }

    pub fn check_match(idx: usize, current_p: i32, segments: &[Vec<String>], pos_lists: &[&[u16]], min_gaps: &[i32], is_var_gap: &[bool]) -> bool {
        if idx == segments.len() { return true; }
        let min_p = (current_p + min_gaps[idx]).max(0) as u16;
        let pos_list = pos_lists[idx];
        let start_idx = match pos_list.binary_search(&min_p) { Ok(x) => x, Err(x) => x };
        if is_var_gap[idx] {
            for &p in &pos_list[start_idx..] {
                // Determine which choice matched this position to get its length
                // Since pos_lists are flattened unique positions, we need to know WHICH segment choice it came from.
                // However, our PositionalCursor currently flattens choices.
                // For simplicity in this modern index, we assume all choices in a segment have same length for index verification, 
                // but the real fix is to check the cache or store length info.
                // Let's use the first choice length as a heuristic for the index verification.
                let segment_len = segments[idx][0].len() as i32;
                if Self::check_match(idx + 1, p as i32 + segment_len, segments, pos_lists, min_gaps, is_var_gap) { return true; }
            }
        } else {
            if start_idx < pos_list.len() && pos_list[start_idx] == min_p {
                let segment_len = segments[idx][0].len() as i32;
                return Self::check_match(idx + 1, min_p as i32 + segment_len, segments, pos_lists, min_gaps, is_var_gap);
            }
        }
        false
    }

    pub fn check_match_on_seq(idx: usize, current_p: usize, segments: &[Vec<String>], seq: &[u8], min_gaps: &[i32], is_var_gap: &[bool], t_cg: usize, t_cv: bool, e_anchor: bool) -> bool {
        if idx == segments.len() {
            if e_anchor {
                if t_cv { return seq.len() >= current_p + t_cg; }
                else { return seq.len() == current_p + t_cg; }
            }
            return true;
        }
        let start_pos = current_p + min_gaps[idx] as usize;
        if is_var_gap[idx] {
            for p in start_pos..=seq.len() {
                for choice in &segments[idx] {
                    if p + choice.len() <= seq.len() && &seq[p..p+choice.len()] == choice.as_bytes() {
                        if Self::check_match_on_seq(idx + 1, p + choice.len(), segments, seq, min_gaps, is_var_gap, t_cg, t_cv, e_anchor) { return true; }
                    }
                }
            }
        } else {
            if start_pos < seq.len() {
                for choice in &segments[idx] {
                    if start_pos + choice.len() <= seq.len() && &seq[start_pos..start_pos+choice.len()] == choice.as_bytes() {
                        if Self::check_match_on_seq(idx + 1, start_pos + choice.len(), segments, seq, min_gaps, is_var_gap, t_cg, t_cv, e_anchor) { return true; }
                    }
                }
            }
        }
        false
    }

    // Update search signature
    pub fn search(&self, query: &str, limit: Option<usize>, filters: &SearchFilters) -> Result<Vec<u64>> {
        let q = query.trim();
        if !q.contains('&') && !q.contains('~') && (q.contains('.') || q.contains('*')) {
            let res = self.search_internal(q, limit, None, filters)?;
            if !res.is_empty() { return Ok(res); }
        }
        if q.contains('&') || q.contains('|') || q.contains('~') || q.contains('(') {
            let tokens = Self::tokenize(q); let mut pos = 0;
            let expr = Self::parse_expr(&tokens, &mut pos)?;
            if pos < tokens.len() { return Err(anyhow::anyhow!("Unexpected token at position {}: {}", pos, tokens[pos])); }
            self.evaluate(&expr, None, limit, filters)
        } else {
            self.search_internal(q, limit, None, filters)
        }
    }

    // Update search_internal to actively apply the filters BEFORE pushing to results
    pub fn search_internal(&self, query: &str, limit: Option<usize>, doc_filter: Option<&[u64]>, filters: &SearchFilters) -> Result<Vec<u64>> {
        let mut q = query.trim();
        let starts_with_anchor = q.starts_with('^'); if starts_with_anchor { q = &q[1..]; }
        let ends_with_anchor = q.ends_with('$'); if ends_with_anchor { q = &q[..q.len() - 1]; }
        
        let (segments, min_gaps, mut is_var_gap, trailing_cg, trailing_cv) = Self::parse_to_segments(q);
        if segments.is_empty() { return Ok(Vec::new()); }
        if !starts_with_anchor { is_var_gap[0] = true; }
        
        let max_m = limit.unwrap_or(usize::MAX);
        let num_docs = self.seq_offsets.as_ref().map(|m| m.len() / 8 - 1).unwrap_or(215_000_000);
        let is_fast_path = segments.len() == 1 && !trailing_cv && trailing_cg == 0;

        if is_fast_path && doc_filter.is_none() {
            let mut results = Vec::new();
            let mut heap = BinaryHeap::new();
            // ... [Cursor initialization remains exactly the same] ...
            let mut cursors: Vec<PositionalCursor> = segments[0].iter().filter_map(|s| {
                let info = match s.len() {
                    1 => self.s1.get_term_info(s.as_bytes()[0..1].try_into().unwrap()),
                    2 => self.s2.get_term_info(s.as_bytes()[0..2].try_into().unwrap()),
                    3 => self.s3.get_term_info(s.as_bytes()[0..3].try_into().unwrap()),
                    _ => self.s4.get_term_info(s.as_bytes()[0..4].try_into().unwrap()),
                };
                info.map(|(d_off, s_off, docs, _)| {
                    let data = match s.len() { 1 => &self.s1.data_mmap, 2 => &self.s2.data_mmap, 3 => &self.s3.data_mmap, _ => &self.s4.data_mmap };
                    let skips = match s.len() { 1 => &self.s1.skips_mmap, 2 => &self.s2.skips_mmap, 3 => &self.s3.skips_mmap, _ => &self.s4.skips_mmap };
                    let skip_slice = &skips[s_off as usize..s_off as usize + ((docs as usize + 127) / 128) * 16];
                    PositionalCursor::new(data, skip_slice, d_off, s_off, docs)
                })
            }).collect();

            for i in 0..cursors.len() {
                if cursors[i].next() { heap.push(Reverse((cursors[i].current_doc, i))); }
            }

            let s_len = segments[0][0].len() as u16;
            while let Some(Reverse((doc_id, idx))) = heap.pop() {
                // --- APPLY FILTERS HERE FOR FAST PATH ---
                let mut valid_doc = true;
                
                // 1. Doc ID Filter (TaxID/Species)
                if let Some((min_id, max_id)) = filters.doc_id_range {
                    if doc_id < min_id || doc_id > max_id { valid_doc = false; }
                }

                // 2. Length Filter
                if valid_doc && filters.length_range.is_some() {
                    if let (Some(ref _s_data), Some(ref s_off)) = (self.seq_data.as_ref(), self.seq_offsets.as_ref()) {
                        let start = u64::from_le_bytes(s_off[doc_id as usize * 8..doc_id as usize * 8 + 8].try_into().unwrap());
                        let end = u64::from_le_bytes(s_off[(doc_id as usize + 1) * 8..(doc_id as usize + 1) * 8 + 8].try_into().unwrap());
                        let len = (end - start) as usize;
                        let (min_len, max_len) = filters.length_range.unwrap();
                        if len < min_len || len > max_len { valid_doc = false; }
                    }
                }

                if !valid_doc {
                    if cursors[idx].next() { heap.push(Reverse((cursors[idx].current_doc, idx))); }
                    continue; 
                }
                // --- END FILTERS ---

                let mut doc_matched = true;
                if starts_with_anchor || ends_with_anchor {
                    doc_matched = false;
                    for &p in &cursors[idx].current_positions {
                        if starts_with_anchor && p != min_gaps[0] as u16 { continue; }
                        if ends_with_anchor {
                            if let (Some(ref _s_data), Some(ref s_off)) = (self.seq_data.as_ref(), self.seq_offsets.as_ref()) {
                                let start = u64::from_le_bytes(s_off[doc_id as usize * 8..doc_id as usize * 8 + 8].try_into().unwrap());
                                let end = u64::from_le_bytes(s_off[(doc_id as usize + 1) * 8..(doc_id as usize + 1) * 8 + 8].try_into().unwrap());
                                let tl = (end - start) as u16;
                                if tl == p + s_len + trailing_cg as u16 { doc_matched = true; break; }
                            }
                        } else { doc_matched = true; break; }
                    }
                }
                
                if doc_matched {
                    results.push(doc_id);
                    // Since we've pre-filtered, max_m is now a true representation of valid matched documents
                    if results.len() >= max_m { 
                        results.sort_unstable(); results.dedup();
                        return Ok(results); 
                    }
                }

                if cursors[idx].next() { heap.push(Reverse((cursors[idx].current_doc, idx))); }
            }
            results.sort_unstable(); results.dedup();
            return Ok(results);
        }

        let mut bitset: Vec<u64> = if let Some(filter) = doc_filter {
            let mut b = vec![0u64; (num_docs + 63) / 64];
            for &id in filter { if (id as usize) < num_docs { b[id as usize / 64] |= 1 << (id % 64); } }
            b
        } else { vec![u64::MAX; (num_docs + 63) / 64] };

        let mut segments_info: Vec<_> = segments.iter().enumerate().map(|(i, choices)| {
            let count: usize = choices.iter().map(|s| {
                let info = match s.len() {
                    1 => self.s1.get_term_info(s.as_bytes()[0..1].try_into().unwrap()),
                    2 => self.s2.get_term_info(s.as_bytes()[0..2].try_into().unwrap()),
                    3 => self.s3.get_term_info(s.as_bytes()[0..3].try_into().unwrap()),
                    _ => self.s4.get_term_info(s.as_bytes()[0..4].try_into().unwrap()),
                };
                info.map(|(_, _, docs, _)| docs as usize).unwrap_or(0)
            }).sum();
            (i, count)
        }).collect();
        segments_info.sort_by_key(|&(_, c)| c);

        let mut bitset_initialized = doc_filter.is_some();
        for (seg_idx, count) in segments_info {
            if !bitset_initialized && count > 10_000_000 && max_m < 1000 { break; }
            if bitset_initialized && count > 2_000_000 { continue; }
            
            let seg_bitset_atomic: Vec<std::sync::atomic::AtomicU64> = (0..(num_docs + 63) / 64).map(|_| std::sync::atomic::AtomicU64::new(0)).collect();
            segments[seg_idx].par_iter().for_each(|s| {
                let info = match s.len() {
                    1 => self.s1.get_term_info(s.as_bytes()[0..1].try_into().unwrap()),
                    2 => self.s2.get_term_info(s.as_bytes()[0..2].try_into().unwrap()),
                    3 => self.s3.get_term_info(s.as_bytes()[0..3].try_into().unwrap()),
                    _ => self.s4.get_term_info(s.as_bytes()[0..4].try_into().unwrap()),
                };
                if let Some((data_off, _, docs, _)) = info {
                    let data = match s.len() {
                        1 => &self.s1.data_mmap, 2 => &self.s2.data_mmap, 3 => &self.s3.data_mmap, _ => &self.s4.data_mmap,
                    };
                    let mut c = Cursor::new(&data[data_off as usize..]);
                    let mut last = 0u64;
                    for _ in 0..docs {
                        if let Ok(d) = c.read_u64_varint() {
                            last += d;
                            if (last as usize) < num_docs {
                                if !bitset_initialized || (bitset[last as usize / 64] & (1 << (last % 64))) != 0 {
                                    seg_bitset_atomic[last as usize / 64].fetch_or(1 << (last % 64), std::sync::atomic::Ordering::Relaxed);
                                }
                            }
                            let num_pos = c.read_u64_varint().unwrap();
                            for _ in 0..num_pos { let _ = c.read_u64_varint(); }
                        } else { break; }
                    }
                }
            });
            for (g, s) in bitset.iter_mut().zip(seg_bitset_atomic) { *g = if bitset_initialized { *g & s.into_inner() } else { s.into_inner() }; }
            bitset_initialized = true;
        }

        let mut min_query_len = 0; for (i, choices) in segments.iter().enumerate() { min_query_len += choices[0].len() as u16 + min_gaps[i] as u16; }
        min_query_len += trailing_cg as u16;

        let mut unique_segments = Vec::new();
        let mut segment_to_unique = Vec::new();
        for s in &segments {
            if let Some(pos) = unique_segments.iter().position(|u| *u == s) { segment_to_unique.push(pos); }
            else { segment_to_unique.push(unique_segments.len()); unique_segments.push(s); }
        }

        let _unique_segment_postings: Vec<Vec<Vec<(u16, &[u8])>>> = if self.seq_data.is_none() {
            // This is actually now unused because we use PositionalCursor, 
            // but keeping empty vec to satisfy structure for now.
            Vec::new()
        } else { Vec::new() };

        let mut results = Vec::new();
        let chunk_size = 1024;
        for chunk_start in (0..bitset.len()).step_by(chunk_size) {
            let chunk_end = (chunk_start + chunk_size).min(bitset.len());
            let mut chunk_candidates = Vec::new();
            for w_idx in chunk_start..chunk_end {
                let mut word = bitset[w_idx];
                while word != 0 {
                    let b = word.trailing_zeros();
                    let d = w_idx * 64 + b as usize;
                    if d >= num_docs { break; }
                    
                    // --- APPLY FILTERS HERE FOR GENERAL PATH ---
                    let mut valid_doc = true;
                    if let Some((min_id, max_id)) = filters.doc_id_range {
                        if (d as u64) < min_id || (d as u64) > max_id { valid_doc = false; }
                    }

                    if valid_doc {
                        if let Some(ref s_off) = self.seq_offsets {
                            let start = u64::from_le_bytes(s_off[d * 8..d * 8 + 8].try_into().unwrap());
                            let end = u64::from_le_bytes(s_off[(d + 1) * 8..(d + 1) * 8 + 8].try_into().unwrap());
                            let len = (end - start) as usize;
                            
                            if let Some((min_len, max_len)) = filters.length_range {
                                if len < min_len || len > max_len { valid_doc = false; }
                            }
                            
                            if valid_doc && (len as u16) >= min_query_len { chunk_candidates.push(d as u64); }
                        } else { 
                            chunk_candidates.push(d as u64); 
                        }
                    }
                    // --- END FILTERS ---

                    word &= word.wrapping_sub(1);
                }
            }
            if chunk_candidates.is_empty() { continue; }

            let chunk_results: Vec<u64> = chunk_candidates.par_chunks((chunk_candidates.len() + rayon::current_num_threads() - 1) / rayon::current_num_threads())
                .flat_map(|sub_chunk| {
                    let mut sub_results = Vec::new();
                    let mut unique_cursors: Vec<Vec<PositionalCursor>> = if self.seq_data.is_none() {
                        unique_segments.iter().map(|choices| {
                            choices.iter().filter_map(|s| {
                                let info = match s.len() {
                                    1 => self.s1.get_term_info(s.as_bytes()[0..1].try_into().unwrap()),
                                    2 => self.s2.get_term_info(s.as_bytes()[0..2].try_into().unwrap()),
                                    3 => self.s3.get_term_info(s.as_bytes()[0..3].try_into().unwrap()),
                                    _ => self.s4.get_term_info(s.as_bytes()[0..4].try_into().unwrap()),
                                };
                                info.map(|(d_off, s_off, docs, _)| {
                                    let data = match s.len() { 1 => &self.s1.data_mmap, 2 => &self.s2.data_mmap, 3 => &self.s3.data_mmap, _ => &self.s4.data_mmap };
                                    let skips = match s.len() { 1 => &self.s1.skips_mmap, 2 => &self.s2.skips_mmap, 3 => &self.s3.skips_mmap, _ => &self.s4.skips_mmap };
                                    let skip_slice = &skips[s_off as usize..s_off as usize + ((docs as usize + 127) / 128) * 16];
                                    PositionalCursor::new(data, skip_slice, d_off, s_off, docs)
                                })
                            }).collect()
                        }).collect()
                    } else { Vec::new() };

                    for &id in sub_chunk {
                        if let (Some(ref s_data), Some(ref s_off)) = (self.seq_data.as_ref(), self.seq_offsets.as_ref()) {
                            let start = u64::from_le_bytes(s_off[id as usize * 8..id as usize * 8 + 8].try_into().unwrap()) as usize;
                            let end = u64::from_le_bytes(s_off[(id as usize + 1) * 8..(id as usize + 1) * 8 + 8].try_into().unwrap()) as usize;
                            let seq = &s_data[start..end];
                            if Self::check_match_on_seq(0, 0, &segments, seq, &min_gaps, &is_var_gap, trailing_cg, trailing_cv, ends_with_anchor) {
                                sub_results.push(id);
                            }
                        } else {
                            let mut unique_pos_lists = Vec::with_capacity(unique_segments.len());
                            let mut possible = true;
                            for cursors in &mut unique_cursors {
                                let mut positions = Vec::new();
                                for cursor in cursors {
                                    if cursor.advance_to(id) {
                                        positions.extend_from_slice(&cursor.current_positions);
                                    }
                                }
                                if positions.is_empty() {
                                    possible = false;
                                    break;
                                }
                                positions.sort_unstable();
                                positions.dedup();
                                unique_pos_lists.push(positions);
                            }
                            if !possible { continue; }
                            let segment_pos_lists: Vec<&[u16]> = segment_to_unique.iter().map(|&idx| &unique_pos_lists[idx][..]).collect();
                            if Self::check_match(0, 0, &segments, &segment_pos_lists, &min_gaps, &is_var_gap) {
                                sub_results.push(id);
                            }
                        }
                    }
                    sub_results
                }).collect();
            results.extend(chunk_results);
            if results.len() >= max_m { results.truncate(max_m); break; }
        }
        Ok(results)
    }

// search_ranked needs the filters passed through as well
    pub fn search_ranked(&self, query: &str, limit: usize, filters: &SearchFilters) -> Result<Vec<(u64, f32)>> {
        let q = query.trim();
        let matches = self.search(q, Some(1000000), filters)?; 
        if matches.is_empty() { return Ok(Vec::new()); }

        // Extract literal segments from the query string for biological scoring
        let mut segments = Vec::new();
        let mut current = String::new();
        for c in q.to_ascii_uppercase().chars() {
            if "ACDEFGHIKLMNPQRSTVWY".contains(c) {
                current.push(c);
            } else if !current.is_empty() {
                let mut j = 0;
                while j < current.len() {
                    let len = (current.len() - j).min(4);
                    segments.push(current[j..j + len].to_string());
                    j += len;
                }
                current.clear();
            }
        }
        if !current.is_empty() {
            let mut j = 0;
            while j < current.len() {
                let len = (current.len() - j).min(4);
                segments.push(current[j..j + len].to_string());
                j += len;
            }
        }

        // println!("Ranking query segments: {:?}", segments);
        if segments.is_empty() { return Ok(matches.into_iter().map(|id| (id, 1.0)).collect()); }

        let num_docs = self.seq_offsets.as_ref().map(|m| m.len() / 8 - 1).unwrap_or(215_000_000);
        let mut idfs = Vec::with_capacity(segments.len());
        for s in &segments {
            let info = match s.len() {
                1 => self.s1.get_term_info(s.as_bytes()[0..1].try_into().unwrap()),
                2 => self.s2.get_term_info(s.as_bytes()[0..2].try_into().unwrap()),
                3 => self.s3.get_term_info(s.as_bytes()[0..3].try_into().unwrap()),
                _ => self.s4.get_term_info(s.as_bytes()[0..4].try_into().unwrap()),
            };
            let count = info.map(|i| i.2).unwrap_or(0) as usize;
            idfs.push((num_docs as f32 / (count as f32 + 1.0)).ln());
        }

        let mut res: Vec<_> = matches.into_par_iter().map(|id| {
            let mut score = 0.0;
            if let (Some(ref s_data), Some(ref s_off)) = (self.seq_data.as_ref(), self.seq_offsets.as_ref()) {
                let start = u64::from_le_bytes(s_off[id as usize * 8..id as usize * 8 + 8].try_into().unwrap()) as usize;
                let end = u64::from_le_bytes(s_off[(id as usize + 1) * 8..(id as usize + 1) * 8 + 8].try_into().unwrap()) as usize;
                let seq = &s_data[start..end];
                for i in 0..segments.len() {
                    let term_bytes = segments[i].as_bytes();
                    let mut count = 0;
                    if !seq.is_empty() && !term_bytes.is_empty() {
                        let mut pos = 0;
                        while let Some(hit) = seq[pos..].windows(term_bytes.len()).position(|w| w == term_bytes) {
                            count += 1;
                            pos += hit + 1;
                        }
                    }
                    score += count as f32 * idfs[i];
                }
            } else {
                score = 1.0;
            }
            if let Some(ref s_off) = self.seq_offsets {
                let start = u64::from_le_bytes(s_off[id as usize * 8..id as usize * 8 + 8].try_into().unwrap());
                let end = u64::from_le_bytes(s_off[(id as usize + 1) * 8..(id as usize + 1) * 8 + 8].try_into().unwrap());
                let tl = (end - start) as f32;
                score /= (tl + 1.0).ln();
            }
            (id, score)
        }).collect();
        res.sort_unstable_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(Ordering::Equal));
        res.truncate(limit); Ok(res)
    }
}

pub fn check_index_integrity(root: &str) -> Result<()> {
    let ngrams = ["unigram", "bigram", "trigram", "fourgram"];
    let sizes = [1, 2, 3, 4];
    for (&name, &n) in ngrams.iter().zip(sizes.iter()) {
        log_info!("Checking integrity for {}...", name);
        let root_p = Path::new(root);
        let data_p = root_p.join(format!("{}.data", name));
        let offset_p = root_p.join(format!("{}.offsets", name));
        let starts_p = root_p.join(format!("{}.starts", name));
        let skips_p = root_p.join(format!("{}.skips", name));
        if !data_p.exists() || !offset_p.exists() || !starts_p.exists() { continue; }
        let data_mmap = unsafe { Mmap::map(&StdFile::open(data_p)?)? };
        let offset_mmap = unsafe { Mmap::map(&StdFile::open(offset_p)?)? };
        let starts_mmap = unsafe { Mmap::map(&StdFile::open(starts_p)?)? };
        let skips_mmap = if skips_p.exists() { Some(unsafe { Mmap::map(&StdFile::open(skips_p)?)? }) } else { None };
        
        let num_entries = offset_mmap.len() / 24;
        let data_len = data_mmap.len() as u64;
        let skips_len = skips_mmap.as_ref().map(|m| m.len() as u64).unwrap_or(0);
        let mut errors = 0;
        for i in 0..num_entries {
            let off = u64::from_le_bytes(offset_mmap[i * 24..i * 24 + 8].try_into().unwrap());
            let skip_off = u64::from_le_bytes(offset_mmap[i * 24 + 8..i * 24 + 16].try_into().unwrap());
            let docs = u32::from_le_bytes(offset_mmap[i * 24 + 16..i * 24 + 20].try_into().unwrap());
            if off > data_len { errors += 1; }
            if skip_off > skips_len { errors += 1; }
            let num_skips = (docs as u64 + 127) / 128;
            if skip_off + num_skips * 16 > skips_len { errors += 1; }
        }
        let es = n + 8;
        for i in 0..(starts_mmap.len() / es) {
            let idx = u64::from_le_bytes(starts_mmap[i * es + n..i * es + n + 8].try_into().unwrap()) as usize;
            if idx >= num_entries { errors += 1; }
        }
        if errors == 0 { println!("  {} index is VALID.", name); } else { println!("  {} index is CORRUPTED ({} errors).", name, errors); }
    }
    Ok(())
}

pub async fn process_ngram_level_multi<const N: usize>(ngram_name: &str, files: &[String], root: &str) -> Result<()> {
    log_info!("Processing {} level...", ngram_name);
    if Path::new(root).join(format!("{}.data", ngram_name)).exists() { return Ok(()); }
    let chunk_dir = Path::new(root).join("chunks");
    let mut chunk_idx = 0; let mut global_doc_id = 0;
    for file_chunk in files.chunks(10) {
        if chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx)).exists() {
            for f in file_chunk { global_doc_id += CsvReader::from_reader(GzDecoder::new(get_reader(f)?)).records().count() as u64; }
            chunk_idx += 1; continue;
        }
        let mut map: HashMap<[u8; N], Vec<(u64, u16)>> = HashMap::new();
        for f in file_chunk {
            log_info!("  - Parsing metadata file: {}", f);
            let mut rdr = CsvReader::from_reader(GzDecoder::new(get_reader(f)?));
            let mut record = csv::StringRecord::new();
            while rdr.read_record(&mut record)? {
                let text = record.get(record.len() - 1).unwrap().as_bytes();
                for pos in 0..text.len() {
                    if pos + N <= text.len() {
                        let mut term = [0u8; N]; term.copy_from_slice(&text[pos..pos + N]);
                        map.entry(term).or_default().push((global_doc_id, pos as u16));
                    }
                }
                global_doc_id += 1;
            }
        }
        write_ngram_chunk(ngram_name, chunk_idx, map, root).await?; chunk_idx += 1;
    }
    merge_chunks(ngram_name, chunk_idx, root, N).await?; Ok(())
}

pub async fn create_index_part1(files: &[String], root: &str) -> Result<()> {
    create_sequence_cache(files, root).await?;
    process_ngram_level_multi::<1>("unigram", files, root).await?;
    process_ngram_level_multi::<2>("bigram", files, root).await?;
    Ok(())
}

pub async fn create_index_part2(files: &[String], root: &str) -> Result<()> {
    process_ngram_level_multi::<3>("trigram", files, root).await?;
    process_ngram_level_multi::<4>("fourgram", files, root).await?;
    Ok(())
}

pub async fn create_index_multi(files: &[String], root: &str) -> Result<()> {
    create_index_part1(files, root).await?;
    create_index_part2(files, root).await?;
    Ok(())
}

pub fn list_gcs_objects(bucket: &str) -> Result<Vec<String>> {
    let url = format!("https://storage.googleapis.com/storage/v1/b/{}/o", bucket);
    let resp: GcsListResponse = reqwest::blocking::get(url)?.json()?;
    Ok(resp.items.into_iter().filter(|i| i.name.ends_with(".gz")).map(|i| i.media_link).collect())
}

pub fn get_reader(path_or_url: &str) -> Result<Box<dyn Read>> {
    if path_or_url.starts_with("http") { Ok(Box::new(reqwest::blocking::get(path_or_url)?)) }
    else { Ok(Box::new(StdFile::open(path_or_url)?)) }
}

#[derive(Eq, PartialEq)]
pub struct MergeEntry { pub term: Vec<u8>, pub doc_id: u64, pub chunk_idx: usize }
impl Ord for MergeEntry {
    fn cmp(&self, other: &Self) -> Ordering {
        match other.term.cmp(&self.term) { Ordering::Equal => other.doc_id.cmp(&self.doc_id), ord => ord }
    }
}
impl PartialOrd for MergeEntry { fn partial_cmp(&self, other: &Self) -> Option<Ordering> { Some(self.cmp(other)) } }

pub async fn write_ngram_chunk<const N: usize>(ngram_name: &str, chunk_idx: usize, ngram_map: HashMap<[u8; N], Vec<(u64, u16)>>, root_path: &str) -> Result<()> {
    let chunk_dir = Path::new(root_path).join("chunks"); fs::create_dir_all(&chunk_dir).await?;
    let mut data_file = OpenOptions::new().write(true).create(true).truncate(true).open(chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx))).await?;
    let mut offset_file = OpenOptions::new().write(true).create(true).truncate(true).open(chunk_dir.join(format!("{}_{}.offsets", ngram_name, chunk_idx))).await?;
    let mut starts_file = OpenOptions::new().write(true).create(true).truncate(true).open(chunk_dir.join(format!("{}_{}.starts", ngram_name, chunk_idx))).await?;
    let mut skips_file = OpenOptions::new().write(true).create(true).truncate(true).open(chunk_dir.join(format!("{}_{}.skips", ngram_name, chunk_idx))).await?;
    let (mut current_offset, mut current_skip_offset, mut entry_count) = (0u64, 0u64, 0u64);
    let (mut data_buffer, mut offset_buffer, mut starts_buffer, mut skips_buffer): (Vec<u8>, Vec<u8>, Vec<u8>, Vec<u8>) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    let mut entries: Vec<_> = ngram_map.into_iter().collect(); entries.sort_unstable_by(|(k1, _), (k2, _)| k1.cmp(k2));
    for (term, mut doc_positions) in entries {
        starts_buffer.extend_from_slice(&term); starts_buffer.extend_from_slice(&entry_count.to_le_bytes());
        doc_positions.sort_unstable();
        let mut last_doc_id: u64 = 0;
        let mut total_docs = 0u32;
        let mut i = 0;
        let start_data_off = current_offset + data_buffer.len() as u64;
        let start_skip_off = current_skip_offset + skips_buffer.len() as u64;
        while i < doc_positions.len() {
            let doc_id = doc_positions[i].0;
            if total_docs % 128 == 0 {
                skips_buffer.extend_from_slice(&doc_id.to_le_bytes());
                skips_buffer.extend_from_slice(&(current_offset + data_buffer.len() as u64).to_le_bytes());
            }
            data_buffer.write_u64_varint(doc_id - last_doc_id).unwrap();
            let mut j = i;
            while j < doc_positions.len() && doc_positions[j].0 == doc_id { j += 1; }
            let num_pos = (j - i) as u64;
            data_buffer.write_u64_varint(num_pos).unwrap();
            let mut last_pos = 0u16;
            for k in i..j {
                let pos = doc_positions[k].1;
                data_buffer.write_u64_varint((pos - last_pos) as u64).unwrap();
                last_pos = pos;
            }
            last_doc_id = doc_id; i = j; total_docs += 1;
        }
        offset_buffer.extend_from_slice(&start_data_off.to_le_bytes());
        offset_buffer.extend_from_slice(&start_skip_off.to_le_bytes());
        offset_buffer.extend_from_slice(&total_docs.to_le_bytes());
        offset_buffer.extend_from_slice(&(doc_positions.len() as u32).to_le_bytes());
        entry_count += 1;
        if data_buffer.len() > 32 * 1024 * 1024 { data_file.write_all(&data_buffer).await?; current_offset += data_buffer.len() as u64; data_buffer.clear(); }
        if offset_buffer.len() > 32 * 1024 * 1024 { offset_file.write_all(&offset_buffer).await?; offset_buffer.clear(); }
        if skips_buffer.len() > 32 * 1024 * 1024 { skips_file.write_all(&skips_buffer).await?; current_skip_offset += skips_buffer.len() as u64; skips_buffer.clear(); }
    }
    data_file.write_all(&data_buffer).await?; offset_file.write_all(&offset_buffer).await?; starts_file.write_all(&starts_buffer).await?; skips_file.write_all(&skips_buffer).await?; Ok(())
}

pub async fn merge_chunks(ngram_name: &str, num_chunks: usize, root_path: &str, term_size: usize) -> Result<()> {
    log_info!("Merging {} chunks for {} into positional index...", num_chunks, ngram_name);
    let root = Path::new(root_path);
    if num_chunks == 1 {
        let chunk_dir = root.join("chunks");
        let exts = ["data", "offsets", "starts", "skips"];
        for ext in exts {
            let src = chunk_dir.join(format!("{}_0.{}", ngram_name, ext));
            let dst = root.join(format!("{}.{}", ngram_name, ext));
            fs::rename(src, dst).await?;
        }
        return Ok(());
    }

    let chunk_dir = root.join("chunks");
    let mut data_mmaps = Vec::new();
    let mut offset_mmaps = Vec::new();
    let mut skips_mmaps = Vec::new();
    let mut chunk_starts_data = Vec::new();

    for i in 0..num_chunks {
        data_mmaps.push(unsafe { Mmap::map(&StdFile::open(chunk_dir.join(format!("{}_{}.data", ngram_name, i)))?)? });
        offset_mmaps.push(unsafe { Mmap::map(&StdFile::open(chunk_dir.join(format!("{}_{}.offsets", ngram_name, i)))?)? });
        skips_mmaps.push(unsafe { Mmap::map(&StdFile::open(chunk_dir.join(format!("{}_{}.skips", ngram_name, i)))?)? });
        let s_mmap = unsafe { Mmap::map(&StdFile::open(chunk_dir.join(format!("{}_{}.starts", ngram_name, i)))?)? };
        let mut starts = Vec::new();
        let mut cursor = Cursor::new(&s_mmap);
        while (cursor.position() as usize) < s_mmap.len() {
            let mut term = vec![0u8; term_size]; cursor.read_exact(&mut term)?;
            let mut buf = [0u8; 8]; cursor.read_exact(&mut buf)?;
            starts.push((term, u64::from_le_bytes(buf) as usize));
        }
        chunk_starts_data.push(starts);
    }

    let mut final_data_file = OpenOptions::new().write(true).create(true).truncate(true).open(root.join(format!("{}.data", ngram_name))).await?;
    let mut final_offset_file = OpenOptions::new().write(true).create(true).truncate(true).open(root.join(format!("{}.offsets", ngram_name))).await?;
    let mut final_starts_file = OpenOptions::new().write(true).create(true).truncate(true).open(root.join(format!("{}.starts", ngram_name))).await?;
    let mut final_skips_file = OpenOptions::new().write(true).create(true).truncate(true).open(root.join(format!("{}.skips", ngram_name))).await?;

    let mut heap = BinaryHeap::new();
    let mut chunk_term_ptrs = vec![0usize; num_chunks];
    for i in 0..num_chunks {
        if !chunk_starts_data[i].is_empty() {
            heap.push((std::cmp::Reverse(chunk_starts_data[i][0].0.clone()), i));
        }
    }

    let (mut current_offset, mut current_skip_offset, mut entry_count) = (0u64, 0u64, 0u64);
    let (mut data_buffer, mut offset_buffer, mut starts_buffer, mut skips_buffer): (Vec<u8>, Vec<u8>, Vec<u8>, Vec<u8>) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());

    while let Some((std::cmp::Reverse(term), _)) = heap.peek() {
        let current_term = term.clone();
        let mut chunks_with_term = Vec::new();
        while let Some((std::cmp::Reverse(t), idx)) = heap.pop() {
            if t == current_term { chunks_with_term.push(idx); }
            else { heap.push((std::cmp::Reverse(t), idx)); break; }
        }
        chunks_with_term.sort_unstable();

        starts_buffer.extend_from_slice(&current_term);
        starts_buffer.extend_from_slice(&entry_count.to_le_bytes());
        let term_data_start = current_offset + data_buffer.len() as u64;
        let term_skip_start = current_skip_offset + skips_buffer.len() as u64;

        let mut term_docs = 0u32;
        let mut term_occs = 0u32;
        let mut last_doc_id = 0u64;

        for chunk_idx in chunks_with_term {
            let ptr = chunk_term_ptrs[chunk_idx];
            let offset_idx = chunk_starts_data[chunk_idx][ptr].1;
            let off = offset_idx * 24;
            let data_off = u64::from_le_bytes(offset_mmaps[chunk_idx][off..off+8].try_into().unwrap());
            let docs = u32::from_le_bytes(offset_mmaps[chunk_idx][off+16..off+20].try_into().unwrap());
            let occs = u32::from_le_bytes(offset_mmaps[chunk_idx][off+20..off+24].try_into().unwrap());

            let mut cursor = Cursor::new(&data_mmaps[chunk_idx][data_off as usize..]);
            let mut chunk_last_doc = 0u64;
            for _ in 0..docs {
                let delta = cursor.read_u64_varint()?;
                let absolute_doc_id = chunk_last_doc + delta;
                chunk_last_doc = absolute_doc_id;

                if term_docs % 128 == 0 {
                    skips_buffer.extend_from_slice(&absolute_doc_id.to_le_bytes());
                    skips_buffer.extend_from_slice(&(current_offset + data_buffer.len() as u64).to_le_bytes());
                }
                data_buffer.write_u64_varint(absolute_doc_id - last_doc_id)?;
                last_doc_id = absolute_doc_id;

                let num_pos = cursor.read_u64_varint()?;
                data_buffer.write_u64_varint(num_pos)?;
                for _ in 0..num_pos {
                    let pos_delta = cursor.read_u64_varint()?;
                    data_buffer.write_u64_varint(pos_delta)?;
                }
                term_docs += 1;
            }
            term_occs += occs;
            chunk_term_ptrs[chunk_idx] += 1;
            if chunk_term_ptrs[chunk_idx] < chunk_starts_data[chunk_idx].len() {
                heap.push((std::cmp::Reverse(chunk_starts_data[chunk_idx][chunk_term_ptrs[chunk_idx]].0.clone()), chunk_idx));
            }
        }

        offset_buffer.extend_from_slice(&term_data_start.to_le_bytes());
        offset_buffer.extend_from_slice(&term_skip_start.to_le_bytes());
        offset_buffer.extend_from_slice(&term_docs.to_le_bytes());
        offset_buffer.extend_from_slice(&term_occs.to_le_bytes());
        entry_count += 1;

        if data_buffer.len() > 64 * 1024 * 1024 { final_data_file.write_all(&data_buffer).await?; current_offset += data_buffer.len() as u64; data_buffer.clear(); }
        if offset_buffer.len() > 64 * 1024 * 1024 { final_offset_file.write_all(&offset_buffer).await?; offset_buffer.clear(); }
        if skips_buffer.len() > 64 * 1024 * 1024 { final_skips_file.write_all(&skips_buffer).await?; current_skip_offset += skips_buffer.len() as u64; skips_buffer.clear(); }
        if starts_buffer.len() > 8 * 1024 * 1024 { final_starts_file.write_all(&starts_buffer).await?; starts_buffer.clear(); }
        if entry_count % 10000 == 0 { log_info!("Merged {} terms...", entry_count); }
    }
    final_data_file.write_all(&data_buffer).await?; final_offset_file.write_all(&offset_buffer).await?; final_starts_file.write_all(&starts_buffer).await?; final_skips_file.write_all(&skips_buffer).await?;
    
    // Explicitly drop mmaps before deletion
    drop(data_mmaps);
    drop(offset_mmaps);
    drop(skips_mmaps);
    
    // Eagerly delete temporary chunk files
    for i in 0..num_chunks {
        let exts = ["data", "offsets", "starts", "skips"];
        for ext in exts {
            let path = chunk_dir.join(format!("{}_{}.{}", ngram_name, i, ext));
            if path.exists() { let _ = fs::remove_file(path).await; }
        }
    }

    log_info!("Merged {} final index and cleaned up chunks.", ngram_name); Ok(())
}

pub async fn create_sequence_cache(files: &[String], root: &str) -> Result<()> {
    let data_path = Path::new(root).join("sequences.txt");
    let offset_path = Path::new(root).join("seq_offsets.bin");
    let prot_path = Path::new(root).join("proteins.tsv");
    if data_path.exists() && offset_path.exists() && prot_path.exists() { return Ok(()); }
    log_info!("Creating sequence cache and proteins.tsv...");
    let mut data_file = OpenOptions::new().write(true).create(true).truncate(true).open(data_path).await?;
    let mut offset_file = OpenOptions::new().write(true).create(true).truncate(true).open(offset_path).await?;
    let mut prot_file = OpenOptions::new().write(true).create(true).truncate(true).open(prot_path).await?;
    let mut data_buf = Vec::with_capacity(32 * 1024 * 1024);
    let mut offset_buf = Vec::with_capacity(32 * 1024 * 1024);
    let mut prot_buf = String::with_capacity(32 * 1024 * 1024);
    let mut current_offset = 0u64;
    offset_buf.extend_from_slice(&current_offset.to_le_bytes());
    for f in files {
        let mut rdr = CsvReader::from_reader(GzDecoder::new(get_reader(f)?));
        for result in rdr.records() {
            let record = result?;
            let entry_id = record.get(2).unwrap_or("");
            let description = record.get(3).unwrap_or("");
            prot_buf.push_str(&format!("{}\t{}\n", entry_id, description));
            
            let text = record.get(record.len() - 1).unwrap().as_bytes();
            data_buf.extend_from_slice(text);
            current_offset += text.len() as u64;
            offset_buf.extend_from_slice(&current_offset.to_le_bytes());
            
            if data_buf.len() > 16 * 1024 * 1024 {
                data_file.write_all(&data_buf).await?; data_buf.clear();
            }
            if offset_buf.len() > 16 * 1024 * 1024 {
                offset_file.write_all(&offset_buf).await?; offset_buf.clear();
            }
            if prot_buf.len() > 16 * 1024 * 1024 {
                prot_file.write_all(prot_buf.as_bytes()).await?; prot_buf.clear();
            }
        }
    }
    data_file.write_all(&data_buf).await?; offset_file.write_all(&offset_buf).await?; 
    prot_file.write_all(prot_buf.as_bytes()).await?; Ok(())
}
