//! DEV05. Use a second disjoint packing only at the root of the DEV04.1 search.
//! Input line: count, then n expansion_budget m and m endpoint pairs per job.
//! WIDTH serves the candidate. --paired times the same pre-parsed jobs under both policies.
use rc13_kernel::analyze;
use std::collections::HashMap;
use std::hint::black_box;
use std::io::{self, BufRead, Read, Write};
use std::sync::{Arc, mpsc, atomic::{AtomicUsize, Ordering}};
use std::thread;
use std::time::Instant;

const LINE_LIMIT: usize = 1_048_576;
const MAX_JOBS: usize = 128;
const PAIRED_JOBS: usize = 6_000;
const ROOT_PACKING: i64 = -2;

struct Job {
    n: usize,
    budget: usize,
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
        return Err("job count must be 1..128".into());
    }
    let mut jobs = Vec::with_capacity(count);
    for _ in 0..count {
        let n = number(&mut t)?;
        let budget = number(&mut t)?;
        let m = number(&mut t)?;
        if n > 20 {
            return Err("expected order 0..20".into());
        }
        if m > n * n.saturating_sub(1) / 2 {
            return Err("too many edges".into());
        }
        let mut edges = Vec::with_capacity(m);
        for _ in 0..m {
            edges.push((number(&mut t)?, number(&mut t)?));
        }
        jobs.push(Job { n, budget, edges });
    }
    if t.next().is_some() {
        return Err("trailing input".into());
    }
    Ok(jobs)
}

fn low(s: u64) -> u64 { s & s.wrapping_neg() }

#[derive(Clone, Copy)]
struct Bounds {
    witness: u64,
    upper: u32,
}

impl Bounds {
    fn improve(&mut self, candidate: u64) {
        if candidate.count_ones() > self.witness.count_ones() {
            self.witness = candidate;
        }
    }
}

struct Answer {
    bounds: Bounds,
    expanded: usize,
    proof: Vec<[i64; 2]>,
}

impl Answer {
    fn json(&self, worker: usize) -> String {
        format!(concat!("{{\"lower\":{},\"upper\":{},\"witness\":{},\"nodes\":{},",
                        "\"expanded\":{},\"worker\":{},\"proof\":{:?}}}"),
                self.bounds.witness.count_ones(), self.bounds.upper, self.bounds.witness,
                self.proof.len(), self.expanded, worker, self.proof)
    }
}

// Repeatedly remove a highest-incidence vertex until no forbidden set remains.
fn greedy(mut s: u64, edges: &[u64]) -> u64 {
    loop {
        let mut degree = [0_u32; 20];
        let mut best = 0;
        for &e in edges {
            if s & e != e { continue; }
            let mut bits = e;
            while bits != 0 {
                let v = bits.trailing_zeros() as usize;
                degree[v] += 1;
                if degree[v] > degree[best] { best = v; }
                bits &= bits - 1;
            }
        }
        if degree[best] == 0 { return s; }
        s ^= 1 << best;
    }
}

fn components(edges: &[u64]) -> Vec<u64> {
    let mut parts = Vec::<u64>::new();
    for &e in edges {
        let mut merged = e;
        parts.retain(|&part| {
            if part & e == 0 { true } else { merged |= part; false }
        });
        parts.push(merged);
    }
    parts.sort_unstable();
    parts
}

// Each original constraint is a unique edge or triangle. Inclusion-exclusion
// gives the number of constraints intersecting it (including itself). For a
// triangle, only the triangle itself contains all three vertices.
fn conflict_order(edges: &[u64]) -> Vec<(u32, u32, u64)> {
    let mut degree = [0_u32; 20];
    let mut pairs = [[0_u32; 20]; 20];
    for &e in edges {
        let mut bits = e;
        while bits != 0 {
            let i = bits.trailing_zeros() as usize;
            bits &= bits - 1;
            degree[i] += 1;
            let mut others = bits;
            while others != 0 {
                let j = others.trailing_zeros() as usize;
                others &= others - 1;
                pairs[i][j] += 1;
            }
        }
    }
    let mut ranked = Vec::with_capacity(edges.len());
    for &e in edges {
        let a = e.trailing_zeros() as usize;
        let rest = e & (e - 1);
        let b = rest.trailing_zeros() as usize;
        let last = rest & (rest - 1);
        let ab = degree[a] + degree[b] - pairs[a][b];
        let conflicts = if last == 0 {
            ab
        } else {
            let c = last.trailing_zeros() as usize;
            ab + degree[c] + 1 - pairs[a][c] - pairs[b][c]
        };
        ranked.push((conflicts, e.count_ones(), e));
    }
    ranked.sort_unstable();
    ranked
}

fn alternative_upper(s: u64, edges: &[u64]) -> u32 {
    let mut upper = s.count_ones();
    let mut used = 0;
    for (_, _, e) in conflict_order(edges) {
        if used & e == 0 {
            used |= e;
            upper -= 1;
        }
    }
    upper
}

struct Search {
    budget: usize,
    expanded: usize,
    memo: HashMap<u64, Bounds>,
    proof: Vec<[i64; 2]>,
}

impl Search {
    // Every record is reached through a parent rule. Children always have
    // fewer vertices, so memoization emits a unique postorder proof DAG.
    fn visit<const TRY_SECOND: bool>(&mut self, s: u64, original: &[u64]) -> Bounds {
        if let Some(&known) = self.memo.get(&s) { return known; }
        let mut upper = s.count_ones();
        let mut used = 0;
        let mut active = Vec::new();
        for &e in original {
            if s & e != e { continue; }
            active.push(e);
            if e & used == 0 {
                used |= e;
                upper -= 1;
            }
        }
        let mut result = Bounds { witness: greedy(s, &active), upper };
        let mut rule = 0;
        if TRY_SECOND && result.witness.count_ones() < upper {
            let alternative = alternative_upper(s, &active);
            // If search must continue, preserve the original traversal and
            // certificate. Rule -2 is only valid as a solitary root record.
            if alternative < upper
                && (self.budget == 0 || alternative == result.witness.count_ones())
            {
                upper = alternative;
                result.upper = upper;
                rule = ROOT_PACKING;
            }
        }
        if self.expanded < self.budget && result.witness.count_ones() < upper {
            self.expanded += 1;
            let parts = components(&active);
            if parts.len() > 1 {
                rule = -1;
                let mut isolated = s;
                let mut combined = 0;
                result.upper = 0;
                for part in parts {
                    isolated &= !part;
                    let child = self.visit::<false>(part, &active);
                    combined |= child.witness;
                    result.upper += child.upper;
                }
                result.improve(combined | isolated);
                result.upper += isolated.count_ones();
            } else {
                // Any feasible subset omits at least one vertex of this edge.
                let mut e = active[0];
                rule = e as i64;
                result.upper = 0;
                while e != 0 {
                    let child = self.visit::<false>(s ^ low(e), &active);
                    result.improve(child.witness);
                    result.upper = result.upper.max(child.upper);
                    e &= e - 1;
                }
            }
        }
        self.proof.push([s as i64, rule]);
        self.memo.insert(s, result);
        result
    }
}

fn solve_policy<const TRY_SECOND: bool>(j: &Job) -> Result<Answer, String> {
    let mut forbidden = analyze(j.n, &j.edges)?.maximal_23.ok_or("K4 outside scope")?;
    forbidden.sort_unstable_by_key(|&e| (e.count_ones(), e));
    let mut search = Search {
        budget: j.budget, expanded: 0, memo: HashMap::new(), proof: Vec::new(),
    };
    let bounds = search.visit::<TRY_SECOND>((1 << j.n) - 1, &forbidden);
    Ok(Answer { bounds, expanded: search.expanded, proof: search.proof })
}

fn solve(j: &Job) -> Result<Answer, String> {
    solve_policy::<true>(j)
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

fn read_jobs(input: &mut impl BufRead, line: &mut Vec<u8>) -> Result<Option<Vec<Job>>, String> {
    line.clear();
    let n = input.by_ref().take((LINE_LIMIT + 1) as u64)
        .read_until(b'\n', line).map_err(|e| e.to_string())?;
    if n == 0 { return Ok(None); }
    if n > LINE_LIMIT { return Err("line too long".into()); }
    let text = std::str::from_utf8(line).map_err(|_| "invalid text")?;
    parse(text).map(Some)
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
        while let Some(jobs) = read_jobs(&mut input, &mut line)? {
            let reply = execute(jobs, &pool)?;
            writeln!(output, "{}", reply).and_then(|_| output.flush())
                .map_err(|e| e.to_string())?;
        }
        Ok(())
    })
}

// Single-thread kernel timing includes graph analysis, search, proof creation,
// aggregate counters and deallocation. Parsing and output are outside the timer.
fn timed<const TRY_SECOND: bool>(
    round: usize, jobs: &[Job], output: &mut impl Write,
) -> Result<(), String> {
    let mut nodes = 0_u64;
    let mut expanded = 0_u64;
    let mut certified = 0_u64;
    let mut sum_lower = 0_u64;
    let mut sum_upper = 0_u64;
    let start = Instant::now();
    for j in jobs {
        let answer = black_box(solve_policy::<TRY_SECOND>(black_box(j))?);
        let lower = answer.bounds.witness.count_ones();
        let upper = answer.bounds.upper;
        nodes += answer.proof.len() as u64;
        expanded += answer.expanded as u64;
        certified += u64::from(lower == upper);
        sum_lower += u64::from(lower);
        sum_upper += u64::from(upper);
    }
    let ns = start.elapsed().as_nanos();
    let arm = if TRY_SECOND { "B" } else { "A" };
    writeln!(output, "{round} {arm} {ns} {nodes} {expanded} {certified} {sum_lower} {sum_upper}")
        .and_then(|_| output.flush()).map_err(|e| e.to_string())
}

fn paired(mut input: impl BufRead, mut output: impl Write) -> Result<(), String> {
    let mut line = Vec::new();
    let mut jobs = Vec::with_capacity(PAIRED_JOBS);
    while let Some(batch) = read_jobs(&mut input, &mut line)? {
        if jobs.len() + batch.len() > PAIRED_JOBS {
            return Err("expected exactly 6000 jobs".into());
        }
        jobs.extend(batch);
    }
    if jobs.len() != PAIRED_JOBS { return Err("expected exactly 6000 jobs".into()); }
    // Round zero is a warm-up. The six measured pairs counterbalance order.
    for round in 0..=6 {
        if round % 2 == 1 {
            timed::<false>(round, &jobs, &mut output)?;
            timed::<true>(round, &jobs, &mut output)?;
        } else {
            timed::<true>(round, &jobs, &mut output)?;
            timed::<false>(round, &jobs, &mut output)?;
        }
    }
    Ok(())
}

fn main() {
    let mut args = std::env::args_os().skip(1);
    let mode = args.next().and_then(|s| s.into_string().ok());
    let usage = "usage: opt05 WIDTH | --paired";
    let result = match (mode.as_deref(), args.next()) {
        (Some("--paired"), None) => paired(io::stdin().lock(), io::stdout().lock()),
        (Some(s), None) => match s.parse::<usize>() {
            Ok(w) => serve(w, io::stdin().lock(), io::stdout().lock()),
            Err(_) => Err(usage.into()),
        },
        _ => Err(usage.into()),
    };
    if let Err(e) = result {
        eprintln!("opt05: {}", e);
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cycles(count: usize, budget: usize) -> Job {
        let mut edges = Vec::new();
        for offset in (0..5*count).step_by(5) {
            for a in offset..offset+4 { edges.push((a, a+1)); }
            edges.push((offset, offset+4));
        }
        Job { n: 5*count, budget, edges }
    }

    #[test]
    fn incidence_ranking_matches_direct_intersections() {
        // Include shared pairs, shared vertices, isolated constraints and ties.
        for edges in [
            vec![],
            vec![3_u64, 5, 10],
            vec![7, 11, 22, 48, 192, 384],
            vec![7, 11, 19, 35, 67, 131, 259, 515, 1027, 2051],
        ] {
            let mut direct = edges.iter().map(|&e| {
                let count = edges.iter().filter(|&&f| f & e != 0).count();
                (count as u32, e.count_ones(), e)
            }).collect::<Vec<_>>();
            direct.sort_unstable();
            assert_eq!(conflict_order(&edges), direct);
        }
    }

    #[test]
    fn path_closes_at_root_even_with_positive_budget() {
        // In this labelling the old order packs only the middle edge.
        for budget in [0, 1, 20_000] {
            let j = Job { n: 4, budget, edges: vec![(0, 1), (0, 2), (1, 3)] };
            let a = solve_policy::<false>(&j).unwrap();
            let b = solve(&j).unwrap();
            assert_eq!(a.bounds.upper, if budget == 0 { 3 } else { 2 });
            assert_eq!(b.bounds.witness, 12);
            assert_eq!(b.bounds.upper, 2);
            assert_eq!(b.expanded, 0);
            assert_eq!(b.proof, vec![[15, ROOT_PACKING]]);
        }
    }

    #[test]
    fn improved_interval_stays_open_and_expanded_search_is_unchanged() {
        // The path can be closed, the disjoint odd cycle cannot. With a
        // positive budget even the path child must use the original policy.
        let mut j = Job {
            n: 9, budget: 0,
            edges: vec![(0, 1), (0, 2), (1, 3), (4, 5), (5, 6), (6, 7), (7, 8), (4, 8)],
        };
        let b = solve(&j).unwrap();
        assert_eq!(solve_policy::<false>(&j).unwrap().bounds.upper, 6);
        assert_eq!((b.bounds.witness.count_ones(), b.bounds.upper), (4, 5));
        assert_eq!(b.proof, vec![[511, ROOT_PACKING]]);
        for budget in [1, 2, 20_000] {
            j.budget = budget;
            let a = solve_policy::<false>(&j).unwrap();
            let b = solve(&j).unwrap();
            assert_eq!(a.json(0), b.json(0));
            assert!(b.proof.iter().all(|row| row[1] != ROOT_PACKING));
        }
    }

    #[test]
    fn paired_count_order_and_totals() {
        let batch = format!("100{}\n", " 0 0 0".repeat(100));
        for count in [59, 61] {
            assert!(paired(batch.repeat(count).as_bytes(), io::sink()).is_err());
        }
        let mut out = Vec::new();
        paired(batch.repeat(60).as_bytes(), &mut out).unwrap();
        let text = String::from_utf8(out).unwrap();
        assert_eq!(text.lines().count(), 14);
        for (index, line) in text.lines().enumerate() {
            let fields = line.split_ascii_whitespace().collect::<Vec<_>>();
            assert_eq!(fields.len(), 8);
            assert_eq!(fields[0].parse::<usize>().unwrap(), index / 2);
            assert_eq!(fields[1], ["B", "A", "A", "B"][index % 4]);
            assert!(fields[2].parse::<u128>().is_ok());
            assert_eq!(&fields[3..], &["6000", "0", "6000", "0", "0"]);
        }
    }

    #[test]
    fn odd_cycle_budget_and_exact() {
        let a = solve(&cycles(1, 0)).unwrap();
        assert_eq!((a.bounds.witness.count_ones(), a.bounds.upper), (2, 3));
        assert_eq!(a.proof, vec![[31, 0]]);
        let b = solve(&cycles(1, 100)).unwrap();
        assert_eq!((b.bounds.witness.count_ones(), b.bounds.upper), (2, 2));
        assert_eq!(b.proof.last(), Some(&[31, 3]));
    }

    #[test]
    fn disconnected_with_isolate() {
        let mut j = cycles(2, 100);
        j.n += 1;
        let a = solve(&j).unwrap();
        assert_eq!(a.proof.last(), Some(&[2047, -1]));
        assert_eq!((a.bounds.witness.count_ones(), a.bounds.upper), (5, 5));
        assert_ne!(a.bounds.witness & 1024, 0);
    }

    #[test]
    fn triangle_and_empty_in_order() {
        let mut out = Vec::new();
        serve(2, &b"2 3 100 3 0 1 0 2 1 2 0 0 0\n1 1 0 0\n"[..], &mut out).unwrap();
        let text = String::from_utf8(out).unwrap();
        assert!(text.starts_with("[{\"lower\":2,\"upper\":2,"));
        assert!(text.contains("},{\"lower\":0,\"upper\":0,"));
        assert!(text.lines().nth(1).unwrap().starts_with("[{\"lower\":1,\"upper\":1,"));
    }

    #[test]
    fn malformed_and_k4() {
        for line in ["0", "129", "1 21 0 0", "1 1 0 1 0 0", "1 2 5 1 0", "1 0 0 0 x"] {
            assert!(parse(line).is_err());
        }
        for line in ["1 3 0 2 0 1 0 1", "1 4 10 6 0 1 0 2 0 3 1 2 1 3 2 3"] {
            assert!(solve(&parse(line).unwrap()[0]).is_err());
        }
    }
}
