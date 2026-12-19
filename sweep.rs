#[path = "pr/shared/start-checks/src/dynamic_ram.rs"]
mod policy;
#[path = "pr/shared/start-checks/src/startup_ram.rs"]
mod sizing;
use policy::{Controller, Sample};
fn main() {
    println!(
        "scope_gib,initial_mib,synthetic_used_mib,minimum_idle_grant_mib,elapsed_model_seconds,next_load_grant_mib"
    );
    for gib in 16_u32..=1024 {
        let total = u64::from(gib) * (1_u64 << 30);
        let plan = sizing::choose_gib(total, total, total, 4 << 30, 4).unwrap();
        let initial = plan.initial_gib * 1024;
        assert_eq!(initial, (gib / 2).min(16) * 1024);
        for used in [2048, 4096, 6144, 8192, 12288, 16384]
            .into_iter()
            .filter(|x| x + 2048 <= initial)
        {
            let mut c = Controller::default();
            let mut actual = initial;
            let mut low = initial;
            let mut at = 0;
            let ceiling = gib * 1024;
            let sample = |seconds, actual| Sample {
                seconds,
                actual,
                available: actual - used,
                committed: used + 512,
                growth_room: 4096,
                paging: false,
                host_busy: false,
                peer_waiting: false,
                reclaim: 0,
            };
            for sec in (0..=8000).step_by(5) {
                if let Some(next) = c.target(initial, ceiling, sample(sec, actual)) {
                    assert!(next >= 4096 && next <= ceiling && next >= used);
                    assert!(next.abs_diff(actual) <= 2048 && next % 256 == 0);
                    actual = next;
                    c.sent(actual, sec);
                }
                if actual < low {
                    low = actual;
                    at = sec;
                }
                assert!(!c.stopped());
            }
            let s = Sample {
                available: 512,
                committed: actual + 1024,
                ..sample(8005, actual)
            };
            let grow = c.target(initial, ceiling, s).unwrap();
            assert!(grow > actual && grow <= ceiling);
            println!("{gib},{initial},{used},{low},{at},{grow}");
        }
    }
}
