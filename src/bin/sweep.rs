// Each bipartite graph includes a perfect matching. One shore is feasible,
// and no independent set can contain both ends of a matched pair.
use rc13_kernel::{analyze,free_set,Status};
fn trial(seed:u64) -> u64 {
    let m=8+(seed%3) as usize;
    let mut x=seed+13003;
    let mut edges=Vec::new();
    for a in 0..m {
        for b in 0..m {
            x=x.wrapping_mul(6364136223846793005).wrapping_add(1);
            if a==b || (x>>60)<3 {edges.push((a,b+m));}
        }
    }
    let k=m+(seed%2) as usize;
    let g=analyze(2*m,&edges).unwrap();
    assert!(g.triangles.is_empty());
    let r=free_set(2*m,&g.maximal_23.unwrap(),k,100_000).unwrap();
    match r.status {
        Status::Found(w)=>{
            assert_eq!(k,m);
            assert_eq!(w.count_ones() as usize,k);
            assert!(w < 1u64<<(2*m));
            assert!(edges.iter().all(|&(a,b)| w>>a&1==0 || w>>b&1==0));
        },
        Status::Exhausted=>assert_eq!(k,m+1),
        _=>panic!("unresolved seed {}",seed),
    }
    r.nodes
}
fn main(){
    let p:Vec<u64>=std::env::args().skip(1).map(|v|v.parse().unwrap()).collect();
    let (start,count,n)=(p[0],p[1],p[2]);
    assert!((1..=64).contains(&n) && count>=n && count<=65536);
    let handles:Vec<_>=(0..n).map(|i|std::thread::spawn(move||
        (start+i..start+count).step_by(n as usize).map(trial).sum::<u64>()
    )).collect();
    let nodes:u64=handles.into_iter().map(|h|h.join().unwrap()).sum();
    println!("{} {} {} {}",start,count,n,nodes);
}
#[test]
fn both_outcomes(){for s in 0..24 {assert!(trial(s)>0);}}
