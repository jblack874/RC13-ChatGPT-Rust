//! Persistent fixed-anchor profile server for synthetic graphs.
//! Each line: job count, then n, four-anchor mask, edge count, and endpoint
//! pairs per job. Each reply is a complete JSON array in the request order.
use rc13_kernel::analyze;
use std::collections::HashMap;
use std::io::{self, BufRead, Read, Write};
use std::sync::{Arc, mpsc, atomic::{AtomicUsize, Ordering}};
use std::thread;

const LINE_LIMIT: usize = 1_048_576;
const MAX_JOBS: usize = 512;

struct Job {
    n: usize,
    anchors: u64,
    edges: Vec<(usize, usize)>,
}

fn number(tokens: &mut std::str::SplitAsciiWhitespace<'_>) -> Result<usize, String> {
    let s = tokens.next().ok_or("missing integer")?;
    if !s.bytes().all(|b| b.is_ascii_digit()) {
        return Err("expected unsigned decimal integer".into());
    }
    s.parse().map_err(|_| "integer overflow".into())
}

fn parse(line: &str) -> Result<Vec<Job>, String> {
    let mut t = line.split_ascii_whitespace();
    let count = number(&mut t)?;
    if !(1..=MAX_JOBS).contains(&count) {
        return Err("job count must be 1..512".into());
    }
    let mut jobs = Vec::with_capacity(count);
    for _ in 0..count {
        let n = number(&mut t)?;
        let anchors = number(&mut t)? as u64;
        let m = number(&mut t)?;
        if !(4..=20).contains(&n) || anchors.count_ones() != 4 || anchors >> n != 0 {
            return Err("expected order 4..20 and four distinct in-range anchors".into());
        }
        if m > n * (n - 1) / 2 {
            return Err("too many edges".into());
        }
        let mut edges = Vec::with_capacity(m);
        for _ in 0..m {
            edges.push((number(&mut t)?, number(&mut t)?));
        }
        jobs.push(Job { n, anchors, edges });
    }
    if t.next().is_some() {
        return Err("trailing input".into());
    }
    Ok(jobs)
}

fn low(s: u64) -> u64 { s & s.wrapping_neg() }

// Visit every feasible subset exactly once in increasing vertex order.
// Candidates exclude previously considered vertices and neighbors of chosen.
fn enumerate(mut candidates: u64, chosen: u64, adj: &[u64; 20],
             profile: &mut [u64], best: &mut u64) {
    let k = chosen.count_ones();
    profile[k as usize] += 1;
    if k > best.count_ones() || (k == best.count_ones() && chosen < *best) {
        *best = chosen;
    }
    while candidates != 0 {
        let v = low(candidates);
        candidates ^= v;
        let remaining = candidates & !adj[v.trailing_zeros() as usize];
        enumerate(remaining, chosen | v, adj, profile, best);
    }
}

// A maximum matching either leaves v unmatched or pairs it with one neighbor.
// Memoize only states encountered, using the original graph coordinates.
fn maximum(s: u64, adj: &[u64; 20], memo: &mut HashMap<u64, u32>) -> u32 {
    if s.count_ones() < 2 { return 0; }
    if let Some(&ans) = memo.get(&s) { return ans; }
    let v = low(s);
    let rest = s ^ v;
    let mut neighbors = rest & adj[v.trailing_zeros() as usize];
    let mut ans = maximum(rest, adj, memo);
    while neighbors != 0 && ans < s.count_ones() / 2 {
        let u = low(neighbors);
        neighbors ^= u;
        ans = ans.max(1 + maximum(rest ^ u, adj, memo));
    }
    memo.insert(s, ans);
    ans
}

#[derive(Debug)]
struct Profile {
    profile: Vec<u64>,
    witness: Option<u64>,
    matching: u32,
    greedy: u32,
    forced: u64,
    internal: bool,
    pairs: Vec<u64>,
}

impl Profile {
    fn json(&self, worker: usize) -> String {
        let witness = self.witness.map_or_else(|| "null".to_string(), |v| v.to_string());
        format!(r#"{{"profile":{:?},"witness":{},"matching":{},"greedy":{},"forced":{},"internal":{},"pairs":{:?},"worker":{}}}"#,
                self.profile, witness, self.matching, self.greedy,
                self.forced, self.internal, self.pairs, worker)
    }
}

fn solve(j: &Job) -> Result<Profile, String> {
    let maximal = analyze(j.n, &j.edges)?.maximal_23.ok_or("K4 outside profile scope")?;
    let mut internal = false;
    let mut forced = 0;
    let mut pairs = Vec::new();
    for e in maximal {
        if e & j.anchors == 0 { continue; }
        let p = e & !j.anchors;
        match p.count_ones() {
            0 => internal = true,
            1 => forced |= p,
            2 => pairs.push(p),
            _ => return Err("unexpected projection".into()),
        }
    }
    pairs.retain(|p| *p & forced == 0);
    pairs.sort_unstable();
    pairs.dedup();
    let mut adj = [0u64; 20];
    let (mut used, mut greedy) = (0u64, 0u32);
    let mut endpoints = 0u64;
    for &p in &pairs {
        let a = low(p);
        let b = p ^ a;
        adj[a.trailing_zeros() as usize] |= b;
        adj[b.trailing_zeros() as usize] |= a;
        endpoints |= p;
        if used & p == 0 {
            used |= p;
            greedy += 1;
        }
    }
    let matching = maximum(endpoints, &adj, &mut HashMap::new());
    let mut profile = vec![0; j.n - 3];
    let witness = if internal {
        None
    } else {
        let outside = ((1u64 << j.n) - 1) & !(j.anchors | forced);
        let mut best = 0;
        enumerate(outside, 0, &adj, &mut profile, &mut best);
        Some(best)
    };
    Ok(Profile { profile, witness, matching, greedy, forced, internal, pairs })
}

struct Batch {
    jobs: Vec<Job>,
    next: AtomicUsize,
}
type Replies = Vec<(usize, Result<String, String>)>;
type Task = (Arc<Batch>, mpsc::Sender<Replies>);

fn worker(id: usize, tasks: mpsc::Receiver<Task>) {
    for (batch, tx) in tasks {
        // One guaranteed initial job, then dynamic claims. Even worker counts
        // cannot lock each worker into a single parity of job indices.
        let mut i = id;
        let mut replies = Vec::new();
        while i < batch.jobs.len() {
            replies.push((i, solve(&batch.jobs[i]).map(|p| p.json(id))));
            i = batch.next.fetch_add(1, Ordering::Relaxed);
        }
        if tx.send(replies).is_err() { break; }
    }
}

fn execute(jobs: Vec<Job>, pool: &[mpsc::Sender<Task>]) -> Result<String, String> {
    let n = jobs.len();
    let active = pool.len().min(n);
    let batch = Arc::new(Batch { jobs, next: AtomicUsize::new(active) });
    let (tx, rx) = mpsc::channel();
    for peer in &pool[..active] {
        peer.send((Arc::clone(&batch), tx.clone())).map_err(|_| "worker unavailable")?;
    }
    drop(tx);
    let mut ordered = vec![String::new(); n];
    for replies in rx {
        for (i, item) in replies {
            ordered[i] = item.map_err(|e| format!("job {}: {}", i, e))?;
        }
    }
    if ordered.iter().any(String::is_empty) { return Err("missing worker result".into()); }
    Ok(format!("[{}]", ordered.join(",")))
}

fn serve(width: usize, mut input: impl BufRead, mut output: impl Write) -> Result<(), String> {
    if !(1..=64).contains(&width) { return Err("width must be 1..64".into()); }
    thread::scope(|scope| {
        let mut pool = Vec::with_capacity(width);
        for id in 0..width {
            let (tx, rx) = mpsc::channel::<Task>();
            thread::Builder::new().spawn_scoped(scope, move || worker(id, rx))
                .map_err(|e| e.to_string())?;
            pool.push(tx);
        }
        let mut line = Vec::new();
        loop {
            line.clear();
            let n = input.by_ref().take((LINE_LIMIT + 1) as u64)
                .read_until(b'\n', &mut line).map_err(|e| e.to_string())?;
            if n == 0 { return Ok(()); }
            if n > LINE_LIMIT { return Err("line too long".into()); }
            let text = std::str::from_utf8(&line).map_err(|_| "invalid text")?;
            let reply = execute(parse(text)?, &pool)?;
            writeln!(output, "{}", reply).and_then(|_| output.flush())
                .map_err(|e| e.to_string())?;
        }
    })
}

fn main() {
    let mut args = std::env::args_os().skip(1);
    let width = args.next().and_then(|s| s.to_str()?.parse::<usize>().ok());
    let result = match width {
        Some(w) if args.next().is_none() => serve(w, io::stdin().lock(), io::stdout().lock()),
        _ => Err("usage: math04 WIDTH".into()),
    };
    if let Err(e) = result {
        eprintln!("math04: {}", e);
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_and_full_order() {
        let jobs = parse("2 4 15 0 20 15 0").unwrap();
        let empty = solve(&jobs[0]).unwrap();
        assert_eq!(empty.profile, vec![1]);
        assert_eq!(empty.witness, Some(0));
        let all = solve(&jobs[1]).unwrap();
        assert_eq!(all.profile.iter().sum::<u64>(), 65536);
        assert_eq!(all.profile[8], 12870);
        assert_eq!(all.witness, Some((1 << 20) - 16));
    }

    #[test]
    fn exact_matching_improves_greedy() {
        // Path 6--4--5--7. The middle pair is the first in mask order.
        let jobs = parse("1 8 15 7 0 4 0 5 0 6 0 7 4 5 4 6 5 7").unwrap();
        let a = solve(&jobs[0]).unwrap();
        assert_eq!(a.pairs, vec![48, 80, 160]);
        assert_eq!((a.greedy, a.matching), (1, 2));
        assert_eq!(a.profile, vec![1, 4, 3, 0, 0]);
        assert_eq!(a.witness, Some(96));
    }

    #[test]
    fn internal_forced_and_duplicate_pairs() {
        let jobs = parse("3 6 15 4 1 2 0 4 0 5 4 5 6 15 4 1 4 0 4 0 5 4 5 6 15 5 0 4 0 5 1 4 1 5 4 5").unwrap();
        let a = solve(&jobs[0]).unwrap();
        assert!(a.internal);
        assert_eq!(a.profile, vec![0, 0, 0]);
        assert_eq!(a.witness, None);
        assert_eq!(a.matching, 1);
        let b = solve(&jobs[1]).unwrap();
        assert_eq!(b.forced, 16);
        assert!(b.pairs.is_empty());
        assert_eq!(b.profile, vec![1, 1, 0]);
        assert_eq!(solve(&jobs[2]).unwrap().pairs, vec![48]);
    }

    #[test]
    fn ordered_repeated_requests_and_atomic_rejection() {
        let mut out = Vec::new();
        serve(4, &b"2 4 15 0 5 15 0\r\n1 4 15 0"[..], &mut out).unwrap();
        let text = String::from_utf8(out).unwrap();
        let lines: Vec<_> = text.lines().collect();
        assert_eq!(lines.len(), 2);
        assert!(lines[0].starts_with(r#"[{"profile":[1],"witness":0,"#));
        assert!(lines[0].contains(r#""profile":[1, 1],"witness":16,"#));
        for bad in [
            "0", "513", "1 5 3 0", "1 4 23 0", "1 21 15 0", "1 4 15 0 extra",
            "2 4 15 0 5 15 1 0 0", "1 5 15 2 0 4 0 4",
            "1 4 15 6 0 1 0 2 0 3 1 2 1 3 2 3",
        ] {
            let mut out = Vec::new();
            assert!(serve(2, bad.as_bytes(), &mut out).is_err());
            assert!(out.is_empty());
        }
    }
}
