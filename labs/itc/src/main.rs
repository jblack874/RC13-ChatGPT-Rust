//! Independent transversals. L2 enumerates maximal cross-part graphs only.
//! Color i denotes part i. Vertices in one part have consecutive labels.
use std::{collections::BTreeSet, env, fs, io::{self, Write}};

type Edge = [usize; 2];
type ResultIt<T> = Result<T, String>;

fn count(n: usize, d: usize, edges: &[Edge]) -> ResultIt<u64> {
    if !(1..=32).contains(&n) || !(1..=31).contains(&d)
        || n * 2 * d > 64 || (2 * d).saturating_pow(n as u32) > 20_000_000
    {
        return Err("NOT_IMPLEMENTED count domain".into());
    }
    let w = 2 * d;
    let mut nb = [0u64; 64];
    for &[a, b] in edges {
        if a >= n*w || b >= n*w || a/w == b/w || nb[a] & (1u64 << b) != 0 {
            return Err("invalid or duplicate cross-part edge".into());
        }
        nb[a] |= 1u64 << b;
        nb[b] |= 1u64 << a;
        if nb[a].count_ones() > d as u32 || nb[b].count_ones() > d as u32 {
            return Err("maximum degree exceeded".into());
        }
    }
    fn dfs(nb: &[u64], w: usize, remaining: usize, blocked: u64) -> u64 {
        if remaining == 0 { return 1; }
        let mut choices = (((1u64 << w) - 1) << ((remaining - 1) * w)) & !blocked;
        let mut total = 0;
        while choices != 0 {
            let u = choices.trailing_zeros() as usize;
            choices &= choices - 1;
            total += dfs(nb, w, remaining - 1, blocked | nb[u]);
        }
        total
    }
    Ok(dfs(&nb, w, n, 0))
}

fn kat() -> ResultIt<usize> {
    let mut checked = 0;
    for (n,d) in [(2,1),(3,1),(4,1),(2,2),(3,2),(4,2),(5,2),(3,3),(4,3),(2,4),(3,4)] {
        let mut edges = Vec::new();
        for p in 0..n {
            for i in 0..d {
                for j in 0..d {
                    edges.push([((p+1)%n)*2*d+i, p*2*d+d+j]);
                }
            }
        }
        if count(n,d,&edges)? != 2*(d as u64).pow(n as u32)
            || count(n,d,&[])? != (2*d as u64).pow(n as u32) {
            return Err("ring or empty graph mismatch".into());
        }
        checked += 2;
    }
    let mut fixture = vec![];
    for (left,right) in [([0,1],[6,7]),([2,5],[10,13]),([3,4],[11,12]),([8,9],[14,15])] {
        for u in left { for v in right { fixture.push([u,v]); } }
    }
    if count(4,2,&fixture)? != 50 { return Err("four-block fixture mismatch".into()); }
    Ok(checked+1)
}

type Word = Vec<u8>;
type Perm = [u8;4];

fn permutations(n: usize) -> Vec<Perm> {
    fn visit(i: usize, n: usize, p: &mut Perm, all: &mut Vec<Perm>) {
        if i == n { all.push(*p); return; }
        for j in i..n {
            p.swap(i,j);
            visit(i+1,n,p,all);
            p.swap(i,j);
        }
    }
    let mut all = vec![];
    visit(0,n,&mut [0,1,2,3],&mut all);
    all
}

// The number of local symmetries taking a word to its least image equals
// its stabilizer size. An isolated vertex has just the identity.
fn normal(word: &[u8], cycle: bool) -> (Word,u64) {
    let size = word.len();
    let mut best = word.to_vec();
    let mut ties = 0;
    for reverse in 0..=((size > 1) as usize) {
        for offset in 0..(if cycle {size} else {1}) {
            let idx = |i: usize| {
                let j = if reverse == 1 { size-1-i } else { i };
                (offset + j) % size
            };
            let cmp = (0..size).map(|i| word[idx(i)]).cmp(best.iter().copied());
            if cmp.is_lt() {
                for (i,v) in best.iter_mut().enumerate() { *v = word[idx(i)]; }
                ties = 1;
            } else if cmp.is_eq() { ties += 1; }
        }
    }
    (best,ties)
}

// For each part permutation, equal colored components can be permuted
// arbitrarily. Each source-to-target component map is a coset of its local
// stabilizer. Summing maps to the least image gives |Aut| of the graph.
fn canonical(parts: &[Word], perms: &[Perm]) -> (String,u64) {
    let mut best = String::new();
    let mut aut = 0;
    for p in perms {
        let mut mapped = Vec::with_capacity(parts.len());
        let mut ways = 1;
        for component in parts {
            let w: Word = component[1..].iter().map(|&x| p[x as usize]).collect();
            let (digits, local) = normal(&w, component[0] == b'C');
            let mut item = String::from(component[0] as char);
            item.extend(digits.iter().map(|x| (b'0'+*x) as char));
            mapped.push(item);
            ways *= local;
        }
        mapped.sort_unstable();
        let mut mult = 1;
        for pair in mapped.windows(2) {
            mult = if pair[0] == pair[1] {mult+1} else {1};
            ways *= mult;
        }
        let key = mapped.join(".");
        if best.is_empty() || key < best {
            best = key;
            aut = ways;
        } else if key == best { aut += ways; }
    }
    (best,aut)
}

fn representative(code: &str) -> Vec<Edge> {
    let mut used = [0;4];
    let mut edges = vec![];
    for item in code.split('.') {
        let mut vertices = vec![];
        for b in item.bytes().skip(1) {
            let p = (b-b'0') as usize;
            vertices.push(p*4 + used[p]);
            used[p] += 1;
        }
        if item.starts_with('C') { vertices.push(vertices[0]); }
        for pair in vertices.windows(2) {
            edges.push([pair[0].min(pair[1]),pair[0].max(pair[1])]);
        }
    }
    edges.sort_unstable();
    edges
}

// In a maximal graph every deficient vertex is adjacent to all deficient
// vertices of other colors. Hence either the deficient vertices have one
// color, or they form exactly one isolated edge. Generate paths first and
// cycles last. Path endpoints (including isolated vertices) are deficient.
struct Census {
    n: usize,
    perms: Vec<Perm>,
    classes: BTreeSet<(String,u64)>,
}

impl Census {
    fn visit(&mut self, parts: &mut Vec<Word>, left: [u8;4], cycle: bool, word: &mut Word) {
        let m = word.len();
        let remains = left.iter().sum::<u8>() as usize;
        let min_length = match parts.last() {
            Some(prev) if (prev[0] == b'C') == cycle => prev.len()-1,
            _ => if cycle {3} else {1},
        };
        if m + remains < min_length { return; }
        let end_ok = if cycle {
            m >= 3 && word.first() != word.last()
        } else {
            m == 1 || (m == 2 && parts.is_empty()) || (m >= 3 && word.first() == word.last())
        };
        if m >= min_length && end_ok && normal(word,cycle).0 == *word {
            let mut component = vec![if cycle {b'C'} else {b'P'}];
            component.extend_from_slice(word);
            let ordered = parts.last().map_or(true, |prev|
                prev[0] != component[0] || prev.len() < component.len() || prev <= &component);
            if ordered {
                parts.push(component);
                if remains == 0 {
                    self.classes.insert(canonical(parts,&self.perms));
                } else {
                    if !cycle && m != 2 {
                        self.visit(parts,left,false,&mut vec![]);
                    }
                    if remains >= 3 { self.visit(parts,left,true,&mut vec![]); }
                }
                parts.pop();
            }
        }
        // First appearances can always use consecutive colors. For a fixed
        // shape list choose the lexicographically least flattened word over
        // all labels, local symmetries and equal-shape component orders.
        // It simultaneously obeys this rule and both ordering tests above.
        for c in 0..self.n {
            let fresh = left[c] == 4;
            if left[c] != 0 && word.last() != Some(&(c as u8))
                && (!cycle || m == 0 || c as u8 >= word[0])
                && (cycle || m != 0 || c == 0)
            {
                let mut next = left;
                next[c] -= 1;
                word.push(c as u8);
                self.visit(parts,next,cycle,word);
                word.pop();
            }
            if fresh { break; }
        }
    }
}

fn census(n: usize, d: usize, mut out: impl Write) -> ResultIt<()> {
    if d != 2 || !(2..=4).contains(&n) {
        return Err("NOT_IMPLEMENTED census domain".into());
    }
    let mut data = Census { n, perms: permutations(n), classes: BTreeSet::new() };
    let mut left = [0;4];
    left[..n].fill(4);
    for cycle in [false,true] {
        data.visit(&mut vec![],left,cycle,&mut vec![]);
    }
    if data.classes.is_empty() { return Err("empty census".into()); }
    for (code,aut) in data.classes {
        let edges = representative(&code);
        let it = count(n,d,&edges)?;
        writeln!(out,r#"{{"canon":"{code}","edges":{edges:?},"it":{it},"aut":{aut}}}"#)
            .map_err(|e| e.to_string())?;
    }
    out.flush().map_err(|e| e.to_string())
}

fn number(s: &str) -> ResultIt<usize> {
    s.parse().map_err(|_| "expected a non-negative integer".into())
}

fn main() -> ResultIt<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    match args.as_slice() {
        [cmd] if cmd=="kat" => {
            let checked = kat()?;
            println!(r#"{{"status":"PASS","checked":{checked}}}"#);
            Ok(())
        }
        [cmd,n,d,path] if cmd=="count" => {
            let text = fs::read_to_string(path).map_err(|e| e.to_string())?;
            let mut edges = vec![];
            for line in text.lines().filter(|x| !x.trim().is_empty()) {
                let row: Vec<_> = line.split_ascii_whitespace().collect();
                if row.len()!=2 { return Err("expected one pair per line".into()); }
                edges.push([number(row[0])?,number(row[1])?]);
            }
            let it = count(number(n)?,number(d)?,&edges)?;
            println!(r#"{{"it":{it}}}"#);
            Ok(())
        }
        [cmd,n,d] if cmd=="census" => census(number(n)?, number(d)?, io::stdout().lock()),
        _ => Err("NOT_IMPLEMENTED command or arguments".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn known_counts_and_invalid_inputs() {
        assert_eq!(kat().unwrap(),23);
        assert_eq!(count(2,2,&[[0,4]]).unwrap(),15);
        for bad in [vec![[0,1]], vec![[0,8]], vec![[1,4],[4,1]], vec![[0,4],[0,5],[0,6]]] {
            assert!(count(2,2,&bad).is_err());
        }
        assert!(census(5,2,io::sink()).is_err());
        assert!(census(3,3,io::sink()).is_err());
    }

    #[test]
    fn automorphism_factors() {
        assert_eq!(normal(&[0],false).1,1);
        assert_eq!(normal(&[0,1,0],false).1,2);
        assert_eq!(normal(&[0,1,0,1],true).1,4);
        let c = vec![b'C',0,1,0,1];
        let (code,aut) = canonical(&[c.clone(),c],&permutations(2));
        assert_eq!(code,"C0101.C0101");
        assert_eq!(aut,2*2*4*4);
        assert_eq!(count(2,2,&representative(&code)).unwrap(),8);
    }

    #[test]
    fn two_parts_labeled_mass() {
        let mut data = Census { n:2, perms:permutations(2), classes:BTreeSet::new() };
        for cycle in [false,true] {
            data.visit(&mut vec![],[4,4,0,0],cycle,&mut vec![]);
        }
        // Enumerate every labeled bipartite graph separately.
        let mut expected = 0u64;
        for mask in 0u32..(1<<16) {
            let mut degree = [0u32;8];
            for i in 0..16 {
                let value = (mask >> i)&1;
                degree[i/4] += value;
                degree[4+i%4] += value;
            }
            if degree.iter().all(|&d| d<=2)
                && (0..16).all(|i| degree[i/4]==2 || degree[4+i%4]==2 || mask & (1<<i)!=0)
            {
                expected += 1;
            }
        }
        let actual: u64 = data.classes.iter().map(|(_,aut)| 1152 / *aut).sum();
        assert_eq!(actual,expected);
    }
}
