//! DEV-02: fixed-anchor exhaustion certificates and bounded exact search.
//! Fixed-anchor search uses a matching bound on projected constraints.
//! Only fresh synthetic graphs, n <= 20; never invokes RC12 production targets.
use crate::{analyze, bit, bits, free_set, Status, MAX_NODES, MAX_ORDER};

#[derive(Debug, PartialEq, Eq)]
pub struct AnchorResult {
    pub status: Status,
    pub method: &'static str,
    pub nodes: u64,
    pub forced: u64,
    pub matching: Vec<u64>,
    pub internal: bool,
    pub lower_bound: u32,
    pub deletion_budget: usize,
}

pub fn fixed_anchor(n: usize, edges: &[(usize, usize)], anchors: u64,
                    k: usize, budget: u64) -> Result<AnchorResult, String> {
    if !(4..=MAX_ORDER).contains(&n) || k > n-4 || budget > MAX_NODES {
        return Err("invalid fixed-anchor bounds".into());
    }
    let universe = (1_u64 << n)-1;
    if anchors.count_ones()!=4 || anchors & !universe != 0 {
        return Err("exactly four distinct anchors inside universe required".into());
    }
    let g = analyze(n, edges)?;
    let mut result = AnchorResult { status: Status::NotApplicable, method: "not_applicable",
        nodes: 0, forced: 0, matching: vec![], internal: false, lower_bound: 0,
        deletion_budget: n-4-k };
    let maximal = match g.maximal_23 { Some(e) => e, None => return Ok(result) };
    let mut projected: Vec<u64> = maximal.into_iter().filter(|e| *e & anchors != 0)
        .map(|e| e & !anchors).collect();
    projected.sort_unstable();
    projected.dedup();
    result.internal = projected.contains(&0);
    // A singleton projection must be removed; residual disjoint pairs each
    // require a distinct additional removal. This is a lower bound, not an optimum.
    for &p in &projected {
        if p.count_ones()==1 { result.forced |= p; }
    }
    let mut used = result.forced;
    for &p in &projected {
        if p.count_ones()==2 && p & used == 0 {
            result.matching.push(p);
            used |= p;
        }
    }
    result.lower_bound = result.forced.count_ones() + result.matching.len() as u32;
    if result.internal || result.lower_bound as usize > result.deletion_budget {
        result.status = Status::Exhausted;
        result.method = "certificate";
        return Ok(result);
    }
    // Compact the complement so the existing exact search operates only on
    // outside vertices. Witnesses are expanded back into original graph coordinates.
    let outside: Vec<usize> = bits(universe & !anchors).collect();
    let compact = |p: u64| -> u64 {
        outside.iter().enumerate().fold(0, |m,(i,&v)| if p & bit(v)!=0 { m|bit(i) } else { m })
    };
    let constraints: Vec<u64> = projected.into_iter().map(compact).collect();
    let search = free_set(outside.len(), &constraints, k, budget)?;
    result.nodes=search.nodes;
    result.method="search";
    result.status=match search.status {
        Status::Found(w) => Status::Found(bits(w).fold(0,|m,i| m|bit(outside[i]))),
        s => s,
    };
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn certificate_internal_forced_and_matching() {
        let a=15;
        let r=fixed_anchor(6,&[(0,1)],a,0,0).unwrap();
        assert!(r.internal);
        assert_eq!(r.status,Status::Exhausted);
        let r=fixed_anchor(6,&[(0,4),(1,5)],a,1,0).unwrap();
        assert_eq!(r.forced,48);
        assert_eq!(r.lower_bound,2);
        assert_eq!(r.method,"certificate");
        let r=fixed_anchor(6,&[(0,4),(0,5),(4,5)],a,2,0).unwrap();
        assert_eq!(r.matching,vec![48]);
        assert_eq!(r.status,Status::Exhausted);
    }
    #[test]
    fn search_witness_and_hold() {
        let e=[(0,4),(0,5),(4,5)];
        let r=fixed_anchor(6,&e,15,1,100).unwrap();
        assert!(matches!(r.status,Status::Found(16)|Status::Found(32)));
        let r=fixed_anchor(6,&e,15,1,0).unwrap();
        assert_eq!(r.status,Status::HoldBudget);
        assert_eq!(r.nodes,0);
    }
    #[test]
    fn invalid_and_k4() {
        assert!(fixed_anchor(3,&[],7,0,1).is_err());
        assert!(fixed_anchor(6,&[],7,0,1).is_err());
        assert!(fixed_anchor(6,&[],71,0,1).is_err());
        assert!(fixed_anchor(6,&[],15,3,1).is_err());
        let r=fixed_anchor(4,&[(0,1),(0,2),(0,3),(1,2),(1,3),(2,3)],15,0,100).unwrap();
        assert_eq!(r.status,Status::NotApplicable);
    }
}
