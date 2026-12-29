//! Dependency-free, versioned batched execution. Bounded input, node and worker limits.
use crate::{analyze, free_set, Status, MAX_NODES, MAX_ORDER};
use crate::anchor::fixed_anchor;

pub const MAX_INPUT: usize=524_288;
pub const MAX_JOBS: usize=512;
pub const MAX_WORKERS: usize=8;
pub const MAX_BATCH_NODES: u64=2_000_000;

#[derive(Debug)]
enum Kind { Graph, Anchor(u64) }
#[derive(Debug)]
struct Job { kind: Kind, n: usize, k: usize, budget: u64, edges: Vec<(usize,usize)> }

fn parse<T: std::str::FromStr>(t: &mut std::str::SplitWhitespace<'_>) -> Result<T,String> {
    t.next().ok_or_else(||"missing token".to_string())?.parse().map_err(|_|"invalid token".into())
}
fn status_json(s: Status) -> (&'static str,String) {
    match s {
        Status::Found(w)=>("FOUND",w.to_string()),
        Status::Exhausted=>("EXHAUSTED","null".into()),
        Status::HoldBudget=>("HOLD_BUDGET","null".into()),
        Status::NotApplicable=>("NOT_APPLICABLE","null".into()),
    }
}
fn run_job(j: &Job) -> Result<String,String> {
    match &j.kind {
        Kind::Graph => {
            let g=analyze(j.n,&j.edges)?;
            let (status,nodes)=match &g.maximal_23 {
                Some(e)=>{let r=free_set(j.n,e,j.k,j.budget)?;(r.status,r.nodes)},
                None=>(Status::NotApplicable,0),
            };
            let (status,witness)=status_json(status);
            let support:Vec<[u64;3]>=g.support.iter().map(|&(a,b,s)|[a as u64,b as u64,s as u64]).collect();
            let maximal=g.maximal_23.map(|e|format!("{:?}",e)).unwrap_or_else(||"null".into());
            Ok(format!("{{\"kind\":\"graph\",\"n\":{},\"degrees\":{:?},\"triangle_counts\":{:?},\"triangles\":{:?},\"support\":{:?},\"k4_free\":{},\"maximal_23\":{},\"status\":\"{}\",\"witness\":{},\"nodes\":{}}}",
                j.n,g.degrees,g.triangle_counts,g.triangles,support,g.k4_free,maximal,status,witness,nodes))
        }
        Kind::Anchor(a) => {
            let r=fixed_anchor(j.n,&j.edges,*a,j.k,j.budget)?;
            let (status,witness)=status_json(r.status);
            Ok(format!("{{\"kind\":\"anchor\",\"n\":{},\"anchors\":{},\"outside_size\":{},\"method\":\"{}\",\"forced\":{},\"matching\":{:?},\"internal\":{},\"lower_bound\":{},\"deletion_budget\":{},\"status\":\"{}\",\"witness\":{},\"nodes\":{}}}",
                j.n,a,j.k,r.method,r.forced,r.matching,r.internal,r.lower_bound,r.deletion_budget,status,witness,r.nodes))
        }
    }
}

pub fn run_batch(input: &str) -> Result<String,String> {
    if input.len()>MAX_INPUT { return Err("batch input too large".into()); }
    let mut t=input.split_whitespace();
    if t.next()!=Some("RC13_BATCH_V2") { return Err("invalid batch protocol".into()); }
    let count:usize=parse(&mut t)?;
    let workers:usize=parse(&mut t)?;
    if count==0 || count>MAX_JOBS || workers==0 || workers>MAX_WORKERS {
        return Err("invalid batch count or workers".into());
    }
    let mut jobs=Vec::with_capacity(count);
    let mut total=0_u64;
    for _ in 0..count {
        let kind=t.next().ok_or_else(||"missing job type".to_string())?;
        let n:usize=parse(&mut t)?;
        let k:usize=parse(&mut t)?;
        let budget:u64=parse(&mut t)?;
        if n>MAX_ORDER || k>n || budget>MAX_NODES { return Err("invalid job bounds".into()); }
        total=total.checked_add(budget).ok_or_else(||"budget overflow".to_string())?;
        if total>MAX_BATCH_NODES { return Err("aggregate node budget exceeded".into()); }
        let kind=match kind {
            "G"=>Kind::Graph,
            "A"=>Kind::Anchor(parse(&mut t)?),
            _=>return Err("unknown job type".into()),
        };
        let m:usize=parse(&mut t)?;
        if m>n*n.saturating_sub(1)/2 { return Err("invalid edge count".into()); }
        let mut edges=Vec::with_capacity(m);
        for _ in 0..m { edges.push((parse(&mut t)?,parse(&mut t)?)); }
        jobs.push(Job{kind,n,k,budget,edges});
    }
    if t.next().is_some() { return Err("trailing input".into()); }
    let chunk_size=(count+workers-1)/workers;
    let used=(count+chunk_size-1)/chunk_size;
    let results=std::thread::scope(|scope| -> Result<Vec<String>,String> {
        let handles:Vec<_>=jobs.chunks(chunk_size).map(|chunk| {
            scope.spawn(move || chunk.iter().map(run_job).collect::<Result<Vec<String>,String>>())
        }).collect();
        let mut out=Vec::with_capacity(count);
        for h in handles {
            let items=h.join().map_err(|_|"batch worker panicked".to_string())??;
            out.extend(items);
        }
        Ok(out)
    })?;
    Ok(format!("{{\"schema\":\"rc13.batch.v2\",\"backend\":\"rust\",\"workers_used\":{},\"count\":{},\"results\":[{}]}}",
        used,count,results.join(",")))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sample_and_errors() {
        let input="RC13_BATCH_V2 2 2 G 3 2 100 1 0 1 A 6 1 100 15 3 0 4 0 5 4 5";
        let result=run_batch(input).unwrap();
        assert!(result.contains("\"workers_used\":2"));
        assert!(result.contains("\"kind\":\"graph\""));
        assert!(result.contains("\"kind\":\"anchor\""));
        assert!(run_batch("RC13_BATCH_V2 0 1").is_err());
        assert!(run_batch("RC13_BATCH_V2 1 9 G 0 0 0 0").is_err());
        assert!(run_batch("RC13_BATCH_V2 1 1 G 3 2 100 1 1 1").is_err());
        assert!(run_batch("RC13_BATCH_V2 1 1 G 0 0 0 0 extra").is_err());
    }
}
