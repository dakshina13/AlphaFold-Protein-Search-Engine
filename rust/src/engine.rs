use anyhow::Result;
use chrono::Local;
use csv::Reader as CsvReader;
use flate2::read::GzDecoder;
use memmap2::Mmap;
use rayon::prelude::*;
use serde::Deserialize;
use std::cmp::Ordering;
use std::collections::BinaryHeap;
use std::collections::HashMap;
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

pub struct TermPositions {
    pub offsets: Vec<u64>,
    pub data: Vec<u16>,
}

pub struct PostingCursor<'a> {
    pos: u16,
    slice: &'a [u8],
    cursor: Cursor<&'a [u8]>,
    current_doc: u64,
}

impl<'a> PostingCursor<'a> {
    pub fn new(pos: u16, slice: &'a [u8]) -> Self {
        Self {
            pos,
            slice,
            cursor: Cursor::new(slice),
            current_doc: 0,
        }
    }

    pub fn advance_to(&mut self, target_doc: u64) -> bool {
        while self.current_doc < target_doc && (self.cursor.position() as usize) < self.slice.len() {
            if let Ok(d) = self.cursor.read_u64_varint() {
                self.current_doc += d;
            } else {
                break;
            }
        }
        self.current_doc == target_doc
    }
}

impl TermPositions {
    #[inline]
    pub fn get_for_doc(&self, doc_id: u64) -> &[u16] {
        let d = doc_id as usize;
        if d >= self.offsets.len() - 1 {
            return &[];
        }
        let start = self.offsets[d] as usize;
        let end = self.offsets[d + 1] as usize;
        &self.data[start..end]
    }

    pub fn merge(others: Vec<Self>, num_docs: usize) -> Self {
        if others.is_empty() {
            return Self {
                offsets: vec![0; num_docs + 1],
                data: Vec::new(),
            };
        }
        if others.len() == 1 {
            return others.into_iter().next().unwrap();
        }

        let mut total_data_len = 0;
        for o in &others {
            total_data_len += o.data.len();
        }

        let mut offsets = vec![0u64; num_docs + 1];
        let mut data = vec![0u16; total_data_len];
        let mut current_offset = 0u64;

        for d in 0..num_docs {
            offsets[d] = current_offset;
            for o in &others {
                let start = o.offsets[d] as usize;
                let end = o.offsets[d + 1] as usize;
                let len = end - start;
                if len > 0 {
                    data[current_offset as usize..current_offset as usize + len]
                        .copy_from_slice(&o.data[start..end]);
                    current_offset += len as u64;
                }
            }
            if current_offset > offsets[d] {
                data[offsets[d] as usize..current_offset as usize].sort_unstable();
            }
        }
        offsets[num_docs] = current_offset;

        Self { offsets, data }
    }
}

pub struct NgramSearcher<const N: usize> {
    data_mmap: Mmap,
    offset_mmap: Mmap,
    starts_mmap: Mmap,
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
        Ok(Self {
            data_mmap,
            offset_mmap,
            starts_mmap,
        })
    }

    pub fn get_term_positions(
        &self,
        target_term: [u8; N],
        num_docs: usize,
    ) -> Result<TermPositions> {
        let slices = self.get_term_postings_slices(target_term, None)?;
        let mut counts = vec![0u32; num_docs];
        for (_, slice) in &slices {
            let mut c = Cursor::new(slice);
            let mut last = 0;
            while (c.position() as usize) < slice.len() {
                if let Ok(d) = c.read_u64_varint() {
                    last += d;
                    if (last as usize) < num_docs {
                        counts[last as usize] += 1;
                    }
                } else {
                    break;
                }
            }
        }
        let mut offsets = Vec::with_capacity(num_docs + 1);
        let mut total = 0u64;
        for c in counts {
            offsets.push(total);
            total += c as u64;
        }
        offsets.push(total);

        let mut data = vec![0u16; total as usize];
        let mut current_pos_in_doc = vec![0u32; num_docs];
        for (pos, slice) in slices {
            let mut c = Cursor::new(slice);
            let mut last = 0;
            while (c.position() as usize) < slice.len() {
                if let Ok(d) = c.read_u64_varint() {
                    last += d;
                    if (last as usize) < num_docs {
                        let idx =
                            (offsets[last as usize] + current_pos_in_doc[last as usize] as u64) as usize;
                        data[idx] = pos;
                        current_pos_in_doc[last as usize] += 1;
                    }
                } else {
                    break;
                }
            }
        }
        Ok(TermPositions { offsets, data })
    }

    pub fn get_term_count(&self, target_term: [u8; N]) -> usize {
        let starts = &self.starts_mmap;
        let es = N + 8;
        let num = starts.len() / es;
        let mut low = 0;
        let mut high = num;
        while low < high {
            let mid = low + (high - low) / 2;
            match starts[mid * es..mid * es + N].cmp(&target_term) {
                Ordering::Equal => {
                    let s = u64::from_le_bytes(
                        starts[mid * es + N..mid * es + N + 8].try_into().unwrap(),
                    ) as usize;
                    let e = if mid + 1 < num {
                        u64::from_le_bytes(
                            starts[(mid + 1) * es + N..(mid + 1) * es + N + 8]
                                .try_into()
                                .unwrap(),
                        ) as usize
                    } else {
                        self.offset_mmap.len() / 10
                    };
                    return e - s;
                }
                Ordering::Less => low = mid + 1,
                Ordering::Greater => high = mid,
            }
        }
        0
    }

    pub fn get_term_postings_slices(&self, target_term: [u8; N], pos_filter: Option<u16>) -> Result<Vec<(u16, &[u8])>> {
        let starts = &self.starts_mmap;
        let es = N + 8;
        let num = starts.len() / es;
        let mut low = 0;
        let mut high = num;
        let mut found = None;
        while low < high {
            let mid = low + (high - low) / 2;
            match starts[mid * es..mid * es + N].cmp(&target_term) {
                Ordering::Equal => {
                    found = Some(mid);
                    break;
                }
                Ordering::Less => low = mid + 1,
                Ordering::Greater => high = mid,
            }
        }
        let mut res = Vec::new();
        if let Some(idx) = found {
            let s = u64::from_le_bytes(starts[idx * es + N..idx * es + N + 8].try_into().unwrap())
                as usize;
            let e = if idx + 1 < num {
                u64::from_le_bytes(
                    starts[(idx + 1) * es + N..(idx + 1) * es + N + 8]
                        .try_into()
                        .unwrap(),
                ) as usize
            } else {
                self.offset_mmap.len() / 10
            };

            let (start_idx, end_idx) = if let Some(target_p) = pos_filter {
                // Binary search for the specific position
                let mut low_p = s;
                let mut high_p = e;
                let mut found_p = None;
                while low_p < high_p {
                    let mid_p = low_p + (high_p - low_p) / 2;
                    let p = u16::from_le_bytes(self.offset_mmap[mid_p * 10..mid_p * 10 + 2].try_into().unwrap());
                    match p.cmp(&target_p) {
                        Ordering::Equal => {
                            found_p = Some(mid_p);
                            break;
                        }
                        Ordering::Less => low_p = mid_p + 1,
                        Ordering::Greater => high_p = mid_p,
                    }
                }
                if let Some(mid_p) = found_p {
                    (mid_p, mid_p + 1)
                } else {
                    return Ok(vec![]);
                }
            } else {
                (s, e)
            };

            for i in start_idx..end_idx {
                let p =
                    u16::from_le_bytes(self.offset_mmap[i * 10..i * 10 + 2].try_into().unwrap());
                let off = u64::from_le_bytes(
                    self.offset_mmap[i * 10 + 2..i * 10 + 10]
                        .try_into()
                        .unwrap(),
                );
                let n_off = if i + 1 < self.offset_mmap.len() / 10 {
                    u64::from_le_bytes(
                        self.offset_mmap[(i + 1) * 10 + 2..(i + 1) * 10 + 10]
                            .try_into()
                            .unwrap(),
                    )
                } else {
                    self.data_mmap.len() as u64
                };
                
                // Safety check: handle corrupted or trailing zero offsets
                if n_off < off || (n_off == 0 && off > 0) {
                    eprintln!(
                        "Warning: Skipping corrupted index entry for ngram level {}: offset {} > next offset {} at entry {}. The index may be incomplete.",
                        N, off, n_off, i
                    );
                    continue;
                }
                
                // Bounds check against actual data mmap length to avoid Bus Error/Panic
                if n_off as usize > self.data_mmap.len() {
                    eprintln!(
                        "Warning: Skipping index entry for ngram level {}: next offset {} exceeds data file length {}. The index is likely truncated.",
                        N, n_off, self.data_mmap.len()
                    );
                    continue;
                }

                res.push((p, &self.data_mmap[off as usize..n_off as usize]));
            }
        }
        Ok(res)
    }
}

#[derive(Debug)]
pub enum QueryPart {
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

#[derive(Debug)]
enum BooleanExpr {
    Pattern(String),
    And(Box<BooleanExpr>, Box<BooleanExpr>),
    Or(Box<BooleanExpr>, Box<BooleanExpr>),
    AndNot(Box<BooleanExpr>, Box<BooleanExpr>),
}

impl WildcardSearcher {
    pub fn new(root: &str) -> Result<Self> {
        let lp = Path::new(root).join("lengths.bin");
        let lengths = if lp.exists() {
            Some(unsafe { Mmap::map(&StdFile::open(lp)?)? })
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

    fn tokenize(query: &str) -> Vec<String> {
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
                        if "&|~() ".contains(nc) {
                            break;
                        }
                        s.push(nc);
                        chars.next();
                    }
                    if !s.is_empty() {
                        tokens.push(s);
                    }
                }
            }
        }
        tokens
    }

    fn parse_expr(tokens: &[String], pos: &mut usize) -> Result<BooleanExpr> {
        let mut node = Self::parse_term(tokens, pos)?;
        while *pos < tokens.len() && tokens[*pos] == "|" {
            *pos += 1;
            let right = Self::parse_term(tokens, pos)?;
            node = BooleanExpr::Or(Box::new(node), Box::new(right));
        }
        Ok(node)
    }

    fn parse_term(tokens: &[String], pos: &mut usize) -> Result<BooleanExpr> {
        let mut node = Self::parse_factor(tokens, pos)?;
        loop {
            if *pos >= tokens.len() {
                break;
            }
            let op = tokens[*pos].clone();
            if op == "&" || op == "~" {
                *pos += 1;
                let right = Self::parse_factor(tokens, pos)?;
                if op == "&" {
                    node = BooleanExpr::And(Box::new(node), Box::new(right));
                } else {
                    node = BooleanExpr::AndNot(Box::new(node), Box::new(right));
                }
            } else if op == "|" || op == ")" {
                break;
            } else {
                // Implicit AND
                let right = Self::parse_factor(tokens, pos)?;
                node = BooleanExpr::And(Box::new(node), Box::new(right));
            }
        }
        Ok(node)
    }

    fn parse_factor(tokens: &[String], pos: &mut usize) -> Result<BooleanExpr> {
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
                if segments.is_empty() {
                    return 0;
                }
                segments
                    .iter()
                    .map(|choices| {
                        choices
                            .iter()
                            .map(|s| match s.len() {
                                1 => self.s1.get_term_count(s.as_bytes()[0..1].try_into().unwrap()),
                                2 => self.s2.get_term_count(s.as_bytes()[0..2].try_into().unwrap()),
                                3 => self.s3.get_term_count(s.as_bytes()[0..3].try_into().unwrap()),
                                _ => self.s4.get_term_count(s.as_bytes()[0..4].try_into().unwrap()),
                            })
                            .sum::<usize>()
                    })
                    .min()
                    .unwrap_or(0)
            }
            BooleanExpr::And(l, r) => self.estimate_count(l).min(self.estimate_count(r)),
            BooleanExpr::Or(l, r) => self.estimate_count(l) + self.estimate_count(r),
            BooleanExpr::AndNot(l, _r) => self.estimate_count(l),
        }
    }

    fn evaluate(&self, expr: &BooleanExpr, filter: Option<&[u64]>) -> Result<Vec<u64>> {
        match expr {
            BooleanExpr::Pattern(p) => self.search_internal(p, None, filter),
            BooleanExpr::And(l, r) => {
                let (rare, other) = if self.estimate_count(l) <= self.estimate_count(r) {
                    (l, r)
                } else {
                    (r, l)
                };
                let left = self.evaluate(rare, filter)?;
                if left.is_empty() {
                    return Ok(Vec::new());
                }
                self.evaluate(other, Some(&left))
            }
            BooleanExpr::Or(l, r) => {
                // OR can also use the filter, but it must be passed to both sides
                let left = self.evaluate(l, filter)?;
                let right = self.evaluate(r, filter)?;
                Ok(Self::union(&left, &right))
            }
            BooleanExpr::AndNot(l, r) => {
                let left = self.evaluate(l, filter)?;
                if left.is_empty() {
                    return Ok(Vec::new());
                }
                let right = self.evaluate(r, Some(&left))?;
                Ok(Self::difference(&left, &right))
            }
        }
    }

    #[allow(dead_code)]
    fn intersect(a: &[u64], b: &[u64]) -> Vec<u64> {
        let mut res = Vec::new();
        let (mut i, mut j) = (0, 0);
        while i < a.len() && j < b.len() {
            if a[i] == b[j] {
                res.push(a[i]);
                i += 1;
                j += 1;
            } else if a[i] < b[j] {
                i += 1;
            } else {
                j += 1;
            }
        }
        res
    }

    fn union(a: &[u64], b: &[u64]) -> Vec<u64> {
        let mut res = Vec::with_capacity(a.len() + b.len());
        let (mut i, mut j) = (0, 0);
        while i < a.len() || j < b.len() {
            if i < a.len() && (j == b.len() || a[i] < b[j]) {
                res.push(a[i]);
                i += 1;
            } else if j < b.len() && (i == a.len() || b[j] < a[i]) {
                res.push(b[j]);
                j += 1;
            } else {
                res.push(a[i]);
                i += 1;
                j += 1;
            }
        }
        res
    }

    fn difference(a: &[u64], b: &[u64]) -> Vec<u64> {
        let mut res = Vec::new();
        let (mut i, mut j) = (0, 0);
        while i < a.len() {
            if j < b.len() {
                if a[i] == b[j] {
                    i += 1;
                    j += 1;
                } else if a[i] < b[j] {
                    res.push(a[i]);
                    i += 1;
                } else {
                    j += 1;
                }
            } else {
                res.push(a[i]);
                i += 1;
            }
        }
        res
    }

    fn parse_to_segments(q: &str) -> (Vec<Vec<String>>, Vec<i32>, Vec<bool>, usize, bool) {
        let mut segments = Vec::new();
        let mut min_gaps = Vec::new();
        let mut is_var_gap = Vec::new();
        let mut cg = 0;
        let mut cv = false;

        let mut i = 0;
        let chars: Vec<char> = q.chars().collect();
        while i < chars.len() {
            match chars[i] {
                '.' => {
                    cg += 1;
                    i += 1;
                }
                '*' => {
                    cv = true;
                    i += 1;
                }
                '(' => {
                    let mut choices = Vec::new();
                    let mut current_choice = String::new();
                    i += 1;
                    let mut depth = 1;
                    while i < chars.len() && depth > 0 {
                        match chars[i] {
                            '(' => {
                                depth += 1;
                                current_choice.push('(');
                            }
                            ')' => {
                                depth -= 1;
                                if depth > 0 {
                                    current_choice.push(')');
                                }
                            }
                            '|' if depth == 1 => {
                                choices.push(current_choice.to_ascii_uppercase());
                                current_choice = String::new();
                            }
                            _ => current_choice.push(chars[i].to_ascii_uppercase()),
                        }
                        i += 1;
                    }
                    if !current_choice.is_empty() {
                        choices.push(current_choice.to_ascii_uppercase());
                    }
                    if !choices.is_empty() {
                        segments.push(choices);
                        min_gaps.push(cg as i32);
                        is_var_gap.push(cv);
                        cg = 0;
                        cv = false;
                    }
                }
                _ => {
                    let mut s = String::new();
                    while i < chars.len() && !".*(".contains(chars[i]) {
                        s.push(chars[i].to_ascii_uppercase());
                        i += 1;
                    }
                    if !s.is_empty() {
                        let mut j = 0;
                        while j < s.len() {
                            let len = (s.len() - j).min(4);
                            segments.push(vec![s[j..j + len].to_string()]);
                            min_gaps.push(if j == 0 { cg as i32 } else { 0 });
                            is_var_gap.push(if j == 0 { cv } else { false });
                            j += len;
                        }
                        cg = 0;
                        cv = false;
                    }
                }
            }
        }
        (segments, min_gaps, is_var_gap, cg as usize, cv)
    }

    fn check_match(
        idx: usize,
        current_p: i32,
        segments: &[Vec<String>],
        pos_lists: &[&[u16]],
        min_gaps: &[i32],
        is_var_gap: &[bool],
    ) -> bool {
        if idx == segments.len() {
            return true;
        }
        let min_p = (current_p + min_gaps[idx]).max(0) as u16;
        let pos_list = pos_lists[idx];
        let start_idx = match pos_list.binary_search(&min_p) {
            Ok(x) => x,
            Err(x) => x,
        };
        // Use length of the first choice for the next position
        // Ideally we should use the length of the choice that actually matched
        let segment_len = segments[idx][0].len() as i32;

        if is_var_gap[idx] {
            for &p in &pos_list[start_idx..] {
                if Self::check_match(
                    idx + 1,
                    p as i32 + segment_len,
                    segments,
                    pos_lists,
                    min_gaps,
                    is_var_gap,
                ) {
                    return true;
                }
            }
        } else {
            if start_idx < pos_list.len() && pos_list[start_idx] == min_p {
                return Self::check_match(
                    idx + 1,
                    min_p as i32 + segment_len,
                    segments,
                    pos_lists,
                    min_gaps,
                    is_var_gap,
                );
            }
        }
        false
    }

    pub fn search(&self, query: &str, limit: Option<usize>) -> Result<Vec<u64>> {
        let q = query.trim();
        if !q.contains('&') && !q.contains('~') && (q.contains('.') || q.contains('*')) {
            let res = self.search_internal(q, limit, None)?;
            if !res.is_empty() {
                return Ok(res);
            }
        }

        if q.contains('&') || q.contains('|') || q.contains('~') || q.contains('(') {
            let tokens = Self::tokenize(q);
            let mut pos = 0;
            let expr = Self::parse_expr(&tokens, &mut pos)?;
            if pos < tokens.len() {
                return Err(anyhow::anyhow!(
                    "Unexpected token at position {}: {}",
                    pos,
                    tokens[pos]
                ));
            }
            let mut res = self.evaluate(&expr, None)?;
            if let Some(l) = limit {
                res.truncate(l);
            }
            Ok(res)
        } else {
            self.search_internal(q, limit, None)
        }
    }

    fn search_internal(&self, query: &str, limit: Option<usize>, doc_filter: Option<&[u64]>) -> Result<Vec<u64>> {
        let mut q = query.trim();
        let starts_with_anchor = q.starts_with('^');
        if starts_with_anchor {
            q = &q[1..];
        }
        let ends_with_anchor = q.ends_with('$');
        if ends_with_anchor {
            q = &q[..q.len() - 1];
        }
        let (segments, min_gaps, mut is_var_gap, trailing_cg, trailing_cv) =
            Self::parse_to_segments(q);
        if segments.is_empty() {
            return Ok(Vec::new());
        }
        if !starts_with_anchor {
            is_var_gap[0] = true;
        }

        let segment_postings: Vec<Vec<Vec<(u16, &[u8])>>> = segments
            .iter()
            .enumerate()
            .map(|(i, choices)| {
                let pos_filter = if i == 0 && starts_with_anchor && !is_var_gap[0] {
                    Some(min_gaps[0] as u16)
                } else {
                    None
                };
                choices
                    .iter()
                    .map(|s| match s.len() {
                        1 => self.s1.get_term_postings_slices(s.as_bytes()[0..1].try_into().unwrap(), pos_filter),
                        2 => self.s2.get_term_postings_slices(s.as_bytes()[0..2].try_into().unwrap(), pos_filter),
                        3 => self.s3.get_term_postings_slices(s.as_bytes()[0..3].try_into().unwrap(), pos_filter),
                        _ => self.s4.get_term_postings_slices(s.as_bytes()[0..4].try_into().unwrap(), pos_filter),
                    })
                    .collect::<Result<Vec<_>>>()
            })
            .collect::<Result<Vec<_>>>()?;

        let mut segment_counts = Vec::new();
        for choices in &segment_postings {
            let mut total = 0;
            for slices in choices {
                for (_, slice) in slices {
                    total += slice.len();
                }
            }
            segment_counts.push(total);
        }

        let rarest_idx = (0..segment_counts.len())
            .min_by_key(|&i| segment_counts[i])
            .unwrap();

        if segment_counts[rarest_idx] == 0 {
            return Ok(Vec::new());
        }

        let num_docs = self.lengths.as_ref().map(|m| m.len() / 2).unwrap_or(215_000_000);
        
        // Parallel bitset generation over all slices of the rarest segment
        let all_slices: Vec<&[u8]> = segment_postings[rarest_idx].iter().flatten().map(|(_, s)| *s).collect();
        let bitset_atomic: Vec<std::sync::atomic::AtomicU64> = (0..(num_docs + 63) / 64)
            .map(|_| std::sync::atomic::AtomicU64::new(0)).collect();

        all_slices.par_iter().for_each(|slice| {
            let mut c = Cursor::new(*slice);
            let mut last = 0u64;
            while (c.position() as usize) < slice.len() {
                if let Ok(d) = c.read_u64_varint() {
                    last += d;
                    if (last as usize) < num_docs {
                        let word_idx = last as usize / 64;
                        let bit_idx = last % 64;
                        bitset_atomic[word_idx].fetch_or(1 << bit_idx, std::sync::atomic::Ordering::Relaxed);
                    }
                } else { break; }
            }
        });
        
        let bitset: Vec<u64> = bitset_atomic.into_iter().map(|a| a.into_inner()).collect();

        let mut min_query_len = 0;
        for (i, choices) in segments.iter().enumerate() {
            min_query_len += choices[0].len() as u16;
            min_query_len += min_gaps[i] as u16;
        }
        min_query_len += trailing_cg as u16;

        let mut candidate_docs = Vec::new();
        if let Some(filter) = doc_filter {
            for &id in filter {
                let idx = id as usize;
                if idx < num_docs && (bitset[idx / 64] & (1 << (idx % 64))) != 0 {
                    if let Some(ref l_mmap) = self.lengths {
                        let tl = u16::from_le_bytes(l_mmap[idx * 2..idx * 2 + 2].try_into().unwrap());
                        if tl >= min_query_len {
                            candidate_docs.push(id);
                        }
                    } else {
                        candidate_docs.push(id);
                    }
                }
            }
        } else {
            for (i, &word) in bitset.iter().enumerate() {
                if word == 0 { continue; }
                let mut temp = word;
                while temp != 0 {
                    let b = temp.trailing_zeros();
                    let d = i * 64 + b as usize;
                    if d >= num_docs { break; }
                    if let Some(ref l_mmap) = self.lengths {
                        let tl = u16::from_le_bytes(l_mmap[d * 2..d * 2 + 2].try_into().unwrap());
                        if tl >= min_query_len {
                            candidate_docs.push(d as u64);
                        }
                    } else {
                        candidate_docs.push(d as u64);
                    }
                    temp &= !(1 << b);
                }
            }
        }

        if candidate_docs.is_empty() {
            return Ok(Vec::new());
        }

        // Deduplicate segments for verification
        let mut unique_segments = Vec::new();
        let mut segment_to_unique = Vec::new();
        for s in &segments {
            if let Some(pos) = unique_segments.iter().position(|u| *u == s) {
                segment_to_unique.push(pos);
            } else {
                segment_to_unique.push(unique_segments.len());
                unique_segments.push(s);
            }
        }

        // Pre-fetch posting slices for all unique segments once
        let unique_segment_postings: Vec<Vec<Vec<(u16, &[u8])>>> = unique_segments.iter()
            .enumerate()
            .map(|(u_idx, choices)| {
                // Determine if this unique segment ever appears as an anchored first segment
                let mut pos_filter = None;
                for (s_idx, &u_ref_idx) in segment_to_unique.iter().enumerate() {
                    if u_ref_idx == u_idx && s_idx == 0 && starts_with_anchor && !is_var_gap[0] {
                        pos_filter = Some(min_gaps[0] as u16);
                        break;
                    }
                }

                choices.iter()
                    .map(|s| {
                        let term_bytes = s.as_bytes();
                        match s.len() {
                            1 => self.s1.get_term_postings_slices(term_bytes[0..1].try_into().unwrap(), pos_filter),
                            2 => self.s2.get_term_postings_slices(term_bytes[0..2].try_into().unwrap(), pos_filter),
                            3 => self.s3.get_term_postings_slices(term_bytes[0..3].try_into().unwrap(), pos_filter),
                            _ => self.s4.get_term_postings_slices(term_bytes[0..4].try_into().unwrap(), pos_filter),
                        }
                    })
                    .collect::<Result<Vec<_>>>()
            })
            .collect::<Result<Vec<_>>>()?;

        // Filter optimization
        if let Some(f) = doc_filter {
            candidate_docs = Self::intersect(&candidate_docs, f);
        }

        if candidate_docs.is_empty() {
            return Ok(Vec::new());
        }

        // Fast Path: If it's just a simple sequence with no anchors or wildcards, return now.
        if segments.len() == 1 && !starts_with_anchor && !ends_with_anchor && !trailing_cv && trailing_cg == 0 {
            if let Some(l) = limit {
                candidate_docs.truncate(l);
            }
            return Ok(candidate_docs);
        }

        let mut results = Vec::new();
        let max_m = limit.unwrap_or(usize::MAX);

        // Fast Path: If it's just a simple sequence with no anchors or wildcards, return now.
        if segments.len() == 1 && !starts_with_anchor && !ends_with_anchor && !trailing_cv && trailing_cg == 0 {
            if let Some(l) = limit {
                candidate_docs.truncate(l);
            }
            return Ok(candidate_docs);
        }

        let chunk_size = 100_000;
        for chunk in candidate_docs.chunks(chunk_size) {
            let num_threads = rayon::current_num_threads();
            let sub_chunk_size = (chunk.len() + num_threads - 1) / num_threads;
            
            let chunk_results: Vec<u64> = chunk.par_chunks(sub_chunk_size.max(1))
                .flat_map(|sub_chunk| {
                    let mut sub_results = Vec::new();
                    // Create cursors from pre-fetched slices
                    let mut unique_cursors: Vec<Vec<PostingCursor>> = unique_segment_postings.iter()
                        .map(|choices| {
                            choices.iter()
                                .flatten()
                                .map(|(p, slice)| PostingCursor::new(*p, slice))
                                .collect()
                        })
                        .collect();
                    
                    for &id in sub_chunk {
                        let mut unique_pos_lists = Vec::with_capacity(unique_segments.len());
                        let mut possible = true;
                        for i in 0..unique_segments.len() {
                            let mut doc_positions = Vec::new();
                            for cursor in &mut unique_cursors[i] {
                                if cursor.advance_to(id) {
                                    doc_positions.push(cursor.pos);
                                }
                            }
                            
                            let required_count = segment_to_unique.iter().filter(|&&idx| idx == i).count();
                            if doc_positions.len() < required_count {
                                possible = false;
                                break;
                            }
                            
                            doc_positions.sort_unstable();
                            unique_pos_lists.push(doc_positions);
                        }
                        if !possible {
                            continue;
                        }

                        let pos_lists: Vec<&[u16]> = segment_to_unique.iter()
                            .map(|&idx| unique_pos_lists[idx].as_slice())
                            .collect();

                        if starts_with_anchor {
                            if !is_var_gap[0] {
                                if pos_lists[0].binary_search(&(min_gaps[0] as u16)).is_err() {
                                    continue;
                                }
                            } else {
                                if *pos_lists[0].last().unwrap() < min_gaps[0] as u16 {
                                    continue;
                                }
                            }
                        }

                        if Self::check_match(0, 0, &segments, &pos_lists, &min_gaps, &is_var_gap) {
                            if ends_with_anchor {
                                if let Some(ref l_mmap) = self.lengths {
                                    let tl = u16::from_le_bytes(
                                        l_mmap[(id as usize * 2)..(id as usize * 2 + 2)]
                                            .try_into()
                                            .unwrap(),
                                    );
                                    let mut found_end = false;
                                    for &p_last in pos_lists.last().unwrap().iter() {
                                        let last_end = p_last + segments.last().unwrap()[0].len() as u16;
                                        if trailing_cv {
                                            if tl >= last_end + trailing_cg as u16 {
                                                found_end = true;
                                                break;
                                            }
                                        } else {
                                            if tl == last_end + trailing_cg as u16 {
                                                found_end = true;
                                                break;
                                            }
                                        }
                                    }
                                    if !found_end {
                                        continue;
                                    }
                                }
                            }
                            sub_results.push(id);
                        }
                    }
                    sub_results
                })
                .collect();
            
            results.extend(chunk_results);
            if results.len() >= max_m {
                results.truncate(max_m);
                break;
            }
        }
        Ok(results)
    }

    fn get_expr_segments(expr: &BooleanExpr, segments: &mut Vec<String>) {
        match expr {
            BooleanExpr::Pattern(p) => {
                let (s, _, _, _, _) = Self::parse_to_segments(p);
                for choices in s {
                    segments.extend(choices);
                }
            }
            BooleanExpr::And(l, r) | BooleanExpr::Or(l, r) | BooleanExpr::AndNot(l, r) => {
                Self::get_expr_segments(l, segments);
                Self::get_expr_segments(r, segments);
            }
        }
    }

    pub fn search_ranked(&self, query: &str, limit: usize) -> Result<Vec<(u64, f32)>> {
        let q = query.trim();
        let matches = self.search(q, Some(1000000))?;
        if matches.is_empty() {
            return Ok(Vec::new());
        }

        let mut segments_flattened = Vec::new();
        if q.contains('&') || q.contains('|') || q.contains('~') || q.contains('(') {
            let tokens = Self::tokenize(q);
            let mut pos = 0;
            let expr = Self::parse_expr(&tokens, &mut pos)?;
            Self::get_expr_segments(&expr, &mut segments_flattened);
        } else {
            let (s, _, _, _, _) = Self::parse_to_segments(q);
            for choices in s {
                segments_flattened.extend(choices);
            }
        }

        if segments_flattened.is_empty() {
            return Ok(matches.into_iter().map(|id| (id, 1.0)).collect());
        }

        let num_docs = self
            .lengths
            .as_ref()
            .map(|m| m.len() / 2)
            .unwrap_or(400_000_000);
        let segment_positions: Vec<TermPositions> = segments_flattened
            .par_iter()
            .map(|s| match s.len() {
                1 => self
                    .s1
                    .get_term_positions(s.as_bytes()[0..1].try_into().unwrap(), num_docs),
                2 => self
                    .s2
                    .get_term_positions(s.as_bytes()[0..2].try_into().unwrap(), num_docs),
                3 => self
                    .s3
                    .get_term_positions(s.as_bytes()[0..3].try_into().unwrap(), num_docs),
                _ => self
                    .s4
                    .get_term_positions(s.as_bytes()[0..4].try_into().unwrap(), num_docs),
            })
            .collect::<Result<Vec<_>>>()?;

        let mut segment_idfs = Vec::new();
        for s in &segments_flattened {
            let count = match s.len() {
                1 => self
                    .s1
                    .get_term_count(s.as_bytes()[0..1].try_into().unwrap()),
                2 => self
                    .s2
                    .get_term_count(s.as_bytes()[0..2].try_into().unwrap()),
                3 => self
                    .s3
                    .get_term_count(s.as_bytes()[0..3].try_into().unwrap()),
                _ => self
                    .s4
                    .get_term_count(s.as_bytes()[0..4].try_into().unwrap()),
            };
            segment_idfs.push((num_docs as f32 / (count as f32 + 1.0)).ln());
        }

        let mut res: Vec<_> = matches
            .into_par_iter()
            .map(|id| {
                let mut score = 0.0;
                for i in 0..segments_flattened.len() {
                    let tf = segment_positions[i].get_for_doc(id).len() as f32;
                    score += tf * segment_idfs[i];
                }
                if let Some(ref l_mmap) = self.lengths {
                    let tl = u16::from_le_bytes(
                        l_mmap[(id as usize * 2)..(id as usize * 2 + 2)]
                            .try_into()
                            .unwrap(),
                    ) as f32;
                    score /= (tl + 1.0).ln();
                }
                (id, score)
            })
            .collect();

        res.sort_unstable_by(|a, b| b.1.partial_cmp(&a.1).unwrap_or(Ordering::Equal));
        res.truncate(limit);
        Ok(res)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parser_trailing_tokens() {
        let tokens = WildcardSearcher::tokenize("(M|L).(K|S)");
        let mut pos = 0;
        let _expr = WildcardSearcher::parse_expr(&tokens, &mut pos).unwrap();
        assert_eq!(pos, tokens.len(), "Parser should consume all tokens, but it stopped at pos {} out of {}", pos, tokens.len());
    }

    #[test]
    fn test_parse_to_segments_choices() {
        let (segments, min_gaps, is_var_gap, trailing_cg, trailing_cv) = WildcardSearcher::parse_to_segments("(M|L).(K|S)");
        assert_eq!(segments.len(), 2);
        assert_eq!(segments[0], vec!["M", "L"]);
        assert_eq!(segments[1], vec!["K", "S"]);
        assert_eq!(min_gaps, vec![0, 1]);
        assert_eq!(is_var_gap, vec![false, false]);
        assert_eq!(trailing_cg, 0);
        assert_eq!(trailing_cv, false);
    }

    #[test]
    fn test_search_internal_basics() {
        // This is a placeholder since we don't have a real index in tests easily.
        // We could mock one but for now let's just make sure it compiles.
    }
}

pub fn check_index_integrity(root: &str) -> Result<()> {
    let ngrams = ["unigram", "bigram", "trigram", "fourgram"];
    let sizes = [1, 2, 3, 4];

    for (&name, &n) in ngrams.iter().zip(sizes.iter()) {
        log_info!("Checking integrity for {}...", name);
        let root_path = Path::new(root);
        
        let data_path = root_path.join(format!("{}.data", name));
        let offset_path = root_path.join(format!("{}.offsets", name));
        let starts_path = root_path.join(format!("{}.starts", name));

        if !data_path.exists() || !offset_path.exists() || !starts_path.exists() {
            println!("  Skipping {}: One or more files missing.", name);
            continue;
        }

        let data_mmap = unsafe { Mmap::map(&StdFile::open(data_path)?)? };
        let offset_mmap = unsafe { Mmap::map(&StdFile::open(offset_path)?)? };
        let starts_mmap = unsafe { Mmap::map(&StdFile::open(starts_path)?)? };

        let num_entries = offset_mmap.len() / 10;
        let data_len = data_mmap.len() as u64;

        let mut errors = 0;
        let mut last_offset = 0u64;

        // Check Offsets
        for i in 0..num_entries {
            let off = u64::from_le_bytes(offset_mmap[i * 10 + 2..i * 10 + 10].try_into().unwrap());
            
            if off < last_offset {
                if errors < 10 {
                    println!("  [ERROR] {} offsets: Entry {} has offset {} which is less than previous offset {}", name, i, off, last_offset);
                }
                errors += 1;
            }
            
            if off > data_len {
                if errors < 10 {
                    println!("  [ERROR] {} offsets: Entry {} has offset {} which exceeds data file size {}", name, i, off, data_len);
                }
                errors += 1;
            }
            last_offset = off;
        }

        // Check Starts
        let es = n + 8;
        let num_starts = starts_mmap.len() / es;
        let mut last_idx = 0usize;
        for i in 0..num_starts {
            let idx = u64::from_le_bytes(starts_mmap[i * es + n..i * es + n + 8].try_into().unwrap()) as usize;
            if i > 0 && idx < last_idx {
                if errors < 10 {
                    println!("  [ERROR] {} starts: Entry {} has index {} which is not greater than previous index {}", name, i, idx, last_idx);
                }
                errors += 1;
            }
            if idx >= num_entries {
                if errors < 10 {
                    println!("  [ERROR] {} starts: Entry {} has index {} which exceeds total offset entries {}", name, i, idx, num_entries);
                }
                errors += 1;
            }
            last_idx = idx;
        }

        if errors == 0 {
            println!("  {} index is VALID ({} entries, {} bytes data).", name, num_entries, data_len);
        } else {
            println!("  {} index is CORRUPTED with {} errors.", name, errors);
        }
    }
    Ok(())
}

pub async fn save_lengths(files: &[String], root: &str) -> Result<()> {
    let path = Path::new(root).join("lengths.bin");
    if path.exists() {
        return Ok(());
    }
    log_info!("Indexing lengths...");
    let mut file = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .open(path)
        .await?;
    let mut buffer = Vec::with_capacity(10 * 1024 * 1024);
    for f in files {
        let mut rdr = CsvReader::from_reader(GzDecoder::new(get_reader(f)?));
        for result in rdr.records() {
            let record = result?;
            let text = record.get(record.len() - 1).unwrap();
            buffer.extend_from_slice(&(text.len() as u16).to_le_bytes());
            if buffer.len() > 8 * 1024 * 1024 {
                file.write_all(&buffer).await?;
                buffer.clear();
            }
        }
    }
    file.write_all(&buffer).await?;
    Ok(())
}

pub async fn process_ngram_level_multi<const N: usize>(
    ngram_name: &str,
    files: &[String],
    root: &str,
) -> Result<()> {
    log_info!("Processing {} level...", ngram_name);
    if Path::new(root)
        .join(format!("{}.data", ngram_name))
        .exists()
    {
        return Ok(());
    }
    let chunk_dir = Path::new(root).join("chunks");
    let mut chunk_idx = 0;
    let mut global_doc_id = 0;
    for file_chunk in files.chunks(23) {
        if chunk_dir
            .join(format!("{}_{}.data", ngram_name, chunk_idx))
            .exists()
        {
            for f in file_chunk {
                global_doc_id += CsvReader::from_reader(GzDecoder::new(get_reader(f)?))
                    .records()
                    .count() as u64;
            }
            chunk_idx += 1;
            continue;
        }
        let mut map: HashMap<([u8; N], u16), Vec<u64>> = HashMap::new();
        for f in file_chunk {
            let mut rdr = CsvReader::from_reader(GzDecoder::new(get_reader(f)?));
            for result in rdr.records() {
                let record = result?;
                let text = record.get(record.len() - 1).unwrap().as_bytes();
                for pos in 0..text.len() {
                    if pos + N <= text.len() {
                        let mut term = [0u8; N];
                        term.copy_from_slice(&text[pos..pos + N]);
                        map.entry((term, pos as u16))
                            .or_default()
                            .push(global_doc_id);
                    }
                }
                global_doc_id += 1;
            }
        }
        write_ngram_chunk(ngram_name, chunk_idx, map, root).await?;
        chunk_idx += 1;
    }
    merge_chunks(ngram_name, chunk_idx, root, N).await?;
    Ok(())
}

pub async fn create_index_part1(files: &[String], root: &str) -> Result<()> {
    save_lengths(files, root).await?;
    process_ngram_level_multi::<1>("unigram", files, root).await?;
    process_ngram_level_multi::<2>("bigram", files, root).await?;
    process_ngram_level_multi::<3>("trigram", files, root).await?;
    Ok(())
}

pub async fn create_index_part2(files: &[String], root: &str) -> Result<()> {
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
    Ok(resp
        .items
        .into_iter()
        .filter(|i| i.name.ends_with(".gz"))
        .map(|i| i.media_link)
        .collect())
}

pub fn get_reader(path_or_url: &str) -> Result<Box<dyn Read>> {
    if path_or_url.starts_with("http") {
        Ok(Box::new(reqwest::blocking::get(path_or_url)?))
    } else {
        Ok(Box::new(StdFile::open(path_or_url)?))
    }
}

#[derive(Eq, PartialEq)]
pub struct MergeEntry {
    pub term: Vec<u8>,
    pub pos: u16,
    pub chunk_idx: usize,
}
impl Ord for MergeEntry {
    fn cmp(&self, other: &Self) -> Ordering {
        match other.term.cmp(&self.term) {
            Ordering::Equal => other.pos.cmp(&self.pos),
            ord => ord,
        }
    }
}
impl PartialOrd for MergeEntry {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

pub async fn write_ngram_chunk<const N: usize>(
    ngram_name: &str,
    chunk_idx: usize,
    ngram_map: HashMap<([u8; N], u16), Vec<u64>>,
    root_path: &str,
) -> Result<()> {
    let chunk_dir = Path::new(root_path).join("chunks");
    fs::create_dir_all(&chunk_dir).await?;
    let mut data_file = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .open(chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx)))
        .await?;
    let mut offset_file = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .open(chunk_dir.join(format!("{}_{}.offsets", ngram_name, chunk_idx)))
        .await?;
    let mut starts_file = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .open(chunk_dir.join(format!("{}_{}.starts", ngram_name, chunk_idx)))
        .await?;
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
        let mut last_id: u64 = 0;
        let start_len = data_buffer.len();
        for &doc_id in &doc_ids {
            data_buffer.write_u64_varint(doc_id - last_id).unwrap();
            last_id = doc_id;
        }
        let len = (data_buffer.len() - start_len) as u64;
        offset_buffer.extend_from_slice(&pos.to_le_bytes());
        offset_buffer.extend_from_slice(&current_offset.to_le_bytes());
        current_offset += len;
        entry_count += 1;
        if data_buffer.len() > 32 * 1024 * 1024 {
            data_file.write_all(&data_buffer).await?;
            data_buffer.clear();
        }
        if offset_buffer.len() > 32 * 1024 * 1024 {
            offset_file.write_all(&offset_buffer).await?;
            offset_buffer.clear();
        }
    }
    data_file.write_all(&data_buffer).await?;
    offset_file.write_all(&offset_buffer).await?;
    starts_file.write_all(&starts_buffer).await?;
    Ok(())
}

pub async fn merge_chunks(
    ngram_name: &str,
    num_chunks: usize,
    root_path: &str,
    term_size: usize,
) -> Result<()> {
    log_info!("Merging {} chunks for {}...", num_chunks, ngram_name);
    let chunk_dir = Path::new(root_path).join("chunks");
    let mut offset_mmaps = Vec::new();
    let mut data_mmaps = Vec::new();
    let mut chunk_starts_data = Vec::new();
    let mut chunk_term_ptrs = vec![0usize; num_chunks];
    for i in 0..num_chunks {
        offset_mmaps.push(Some(unsafe {
            Mmap::map(&StdFile::open(
                chunk_dir.join(format!("{}_{}.offsets", ngram_name, i)),
            )?)?
        }));
        data_mmaps.push(Some(unsafe {
            Mmap::map(&StdFile::open(
                chunk_dir.join(format!("{}_{}.data", ngram_name, i)),
            )?)?
        }));
        let starts_mmap = unsafe {
            Mmap::map(&StdFile::open(
                chunk_dir.join(format!("{}_{}.starts", ngram_name, i)),
            )?)?
        };
        let mut chunk_starts = Vec::new();
        let mut cursor = Cursor::new(&starts_mmap);
        while (cursor.position() as usize) < starts_mmap.len() {
            let mut term = vec![0u8; term_size];
            cursor.read_exact(&mut term).unwrap();
            let mut buf = [0u8; 8];
            cursor.read_exact(&mut buf).unwrap();
            chunk_starts.push((term, u64::from_le_bytes(buf) as usize));
        }
        chunk_starts_data.push(chunk_starts);
    }
    let mut final_data_file = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .open(Path::new(root_path).join(format!("{}.data", ngram_name)))
        .await?;
    let mut final_offset_file = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .open(Path::new(root_path).join(format!("{}.offsets", ngram_name)))
        .await?;
    let mut final_starts_file = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(true)
        .open(Path::new(root_path).join(format!("{}.starts", ngram_name)))
        .await?;
    let mut heap = BinaryHeap::new();
    let mut chunk_ptrs = vec![0usize; num_chunks];
    for i in 0..num_chunks {
        if let Some(ref mmap) = offset_mmaps[i] {
            if !mmap.is_empty() {
                let term = chunk_starts_data[i][0].0.clone();
                let pos = u16::from_le_bytes(mmap[0..2].try_into().unwrap());
                heap.push(MergeEntry {
                    term,
                    pos,
                    chunk_idx: i,
                });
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
            } else {
                break;
            }
        }
        if last_term.as_deref() != Some(&current_term) {
            starts_buffer.extend_from_slice(&current_term);
            starts_buffer.extend_from_slice(&entry_count.to_le_bytes());
            last_term = Some(current_term.clone());
        }
        for entry in &current_entries {
            let chunk_idx = entry.chunk_idx;
            let start = chunk_ptrs[chunk_idx] * 10;
            let (off, len) = {
                let mmap = offset_mmaps[chunk_idx].as_ref().unwrap();
                let off = u64::from_le_bytes(mmap[start + 2..start + 10].try_into().unwrap());
                let next_off = if (chunk_ptrs[chunk_idx] + 1) * 10 < mmap.len() {
                    u64::from_le_bytes(
                        mmap[(chunk_ptrs[chunk_idx] + 1) * 10 + 2
                            ..(chunk_ptrs[chunk_idx] + 1) * 10 + 10]
                            .try_into()
                            .unwrap(),
                    )
                } else {
                    data_mmaps[chunk_idx].as_ref().unwrap().len() as u64
                };
                (off, next_off - off)
            };
            let mut cursor = Cursor::new(
                &data_mmaps[chunk_idx].as_ref().unwrap()[off as usize..(off + len) as usize],
            );
            let mut last_id = 0;
            while (cursor.position() as usize) < len as usize {
                let delta = cursor.read_u64_varint().unwrap();
                let doc_id = last_id + delta;
                combined_postings.push(doc_id);
                last_id = doc_id;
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
                let next_pos = u16::from_le_bytes(mmap[s..s + 2].try_into().unwrap());
                heap.push(MergeEntry {
                    term: next_term,
                    pos: next_pos,
                    chunk_idx,
                });
            } else {
                offset_mmaps[chunk_idx] = None;
                data_mmaps[chunk_idx] = None;
                let _ = std::fs::remove_file(
                    chunk_dir.join(format!("{}_{}.offsets", ngram_name, chunk_idx)),
                );
                let _ = std::fs::remove_file(
                    chunk_dir.join(format!("{}_{}.data", ngram_name, chunk_idx)),
                );
                let _ = std::fs::remove_file(
                    chunk_dir.join(format!("{}_{}.starts", ngram_name, chunk_idx)),
                );
                log_info!("Exhausted chunk {} for {}.", chunk_idx, ngram_name);
            }
        }
        combined_postings.sort_unstable();
        combined_postings.dedup();
        let mut last_id = 0;
        let start_len = data_buffer.len();
        for id in combined_postings {
            data_buffer.write_u64_varint(id - last_id).unwrap();
            last_id = id;
        }
        let len = (data_buffer.len() - start_len) as u64;
        offset_buffer.extend_from_slice(&current_pos.to_le_bytes());
        offset_buffer.extend_from_slice(&current_offset.to_le_bytes());
        current_offset += len;
        entry_count += 1;
        if data_buffer.len() > 64 * 1024 * 1024 {
            final_data_file.write_all(&data_buffer).await?;
            data_buffer.clear();
        }
        if offset_buffer.len() > 64 * 1024 * 1024 {
            final_offset_file.write_all(&offset_buffer).await?;
            offset_buffer.clear();
        }
        if starts_buffer.len() > 8 * 1024 * 1024 {
            final_starts_file.write_all(&starts_buffer).await?;
            starts_buffer.clear();
        }
    }
    final_data_file.write_all(&data_buffer).await?;
    final_offset_file.write_all(&offset_buffer).await?;
    final_starts_file.write_all(&starts_buffer).await?;
    log_info!("Merged {} final index.", ngram_name);
    Ok(())
}
