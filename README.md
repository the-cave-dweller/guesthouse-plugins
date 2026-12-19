# Automatic RAM review files

[Open the one-page design](Guesthouse-RAM.pdf). The control is a mock-up. The code and the discussion are in the upstream pull request. These files let reviewers inspect the samples without adding binaries to the app.

## QEMU startup checks

[QEMU-layouts.csv](QEMU-layouts.csv) records 35 paused KVM configurations on the same AMD host. I supplied 23 effective RAM sizes from 16 through 1,024 GiB, including 31, 32, 33, 34 and 48 GiB. With sufficient headroom, the target was half up to 32 GiB and 16 GiB on every larger host. I also restricted available memory for the 1,024 GiB case to test every smaller start from 4 to 15 GiB. The preview generated the Q35 memory arguments for each case. QEMU 11.1.3 ran with `-S`, a size-sealed sparse file, the VMBus bridge and the Windows Dynamic Memory device. No VM disk, network or GPU was attached. The probe skipped physical preallocation and ran inside a 512 MiB Linux scope.

The initial size matched both `query-balloon` and the base size in `query-memory-size-summary` every time. QEMU includes the extension range in `plugged-memory` before Windows starts. That field alone cannot measure a grant. For a 16 GiB start and a GPU window at 1 TiB, the 948 GiB extension begins at 32 GiB. It leaves room for the Q35 PCI aperture below the AMD reserved range. With 14 slots, 964 GiB was accepted and 965 GiB failed the address check. The [QEMU PC memory map](https://github.com/qemu/qemu/blob/master/hw/i386/pc.c#L562-L577) accounts for the padding per slot. The [Q35 default](https://github.com/qemu/qemu/blob/master/hw/pci-host/q35.c#L43) adds a 32 GiB PCI aperture.

QEMU still warns about the alignment. The results confirm device placement and initial size before the first guest instruction. They do not establish physical capacity, full growth to the address limit or Windows boot on a physical 1 TiB machine. The running Windows tests below used an earlier 32-slot layout.

## Reading the Windows controller runs

[Live-RAM.csv](Live-RAM.csv) has one row per observation. [Live-workloads.csv](Live-workloads.csv) contains the readings from inside the test process. Each run starts its own relative clock. A GiB is 1,024 MiB. Blank fields mean unavailable. A zero for both free and committed on the first sample means the memory driver had yet to report.

| Run | Scope | Description |
|---|---:|---|
| plugin | 24 GiB | Earlier plugin policy with a laboratory transport and safety checks. 12 GiB start, 16 GiB device maximum. |
| policy | 24 GiB | Early native decision loop with the same 12 and 16 GiB limits. |
| cached | 16 GiB | Earlier controller, ordinary snapshot I/O, 8 GiB start, 16 GiB address limit. Linux added 1,280 MiB twice. |
| direct | 16 GiB | Native controller and separate disposable disk overlay with direct I/O. 8 GiB start, 16 GiB address limit. Linux added 4,096 MiB at 128.25 s, added 1,536 MiB at 143.42 s and released both at 163.56 s. |
| sealed | 24 GiB | Native controller with 12 GiB at boot and up to 24 GiB addressable. Ordinary snapshot I/O. |

The last three cases used one shared RAM file with seals against size changes, the real Windows Dynamic Memory device and QEMU monitor, and the app's controller. The lab used SSH as a test transport for Windows counters. Production GPU mappings and their pinned pages still need testing. File I/O, cache state, policy revision and Linux loads differ between runs.

- `driver_mib` is the grant acknowledged by QEMU. `driver_free_mib` and `committed_mib` come from its Windows driver report. The controller checks a separate OS reading and uses the lower free count. `os_mib` records available samples of the Windows total. In the last three runs the OS samples are on a separate clock. See [Windows-counters.csv](Windows-counters.csv) for their order.
- `ram_file_mib` counts allocated blocks in the shared RAM file. It excludes unused address space. `shared_mib` is the shared memory charged to the scope and includes the guest file. Do not add the two.
- `scope_free_mib` is the hard limit less the current charge, rounded to MiB. File cache counts as used. Host availability outside the scope can also limit a grant. The controller does not assume all inactive cache can be freed.
- Host readings are sequential. The pulse times mark the start of allocation. The first 4 GiB took about 1.43 s to touch. The next 1.5 GiB took 0.43 s. Times to a changed grant include the observer's sampling delay. The last Windows readings can extend into a requested reboot after host sampling stopped.

## Workload and earlier controls

[Memory-workload.c](Memory-workload.c) writes a deterministic buffer, reads it twice per pass for five passes, then frees it. Set `SIZE` in MiB at compile time. Windows uses the `start` entry and Kernel32. Linux uses `main`. The newer 16 GiB runs used 3,584 MiB in Windows. The 24 GiB runs used 6,144 MiB and changed the post-fill wait from 3 to 24 seconds to keep the workload resident across several controller checks. Linux held an additional 512 MiB in those runs. Preserve checksums as text when importing the CSVs.

The earlier runs used 2,048 MiB per guest and a 512 MiB Linux companion alongside sustained anonymous allocations. [Measurements.csv](Measurements.csv) contains host and QEMU observations. [Workloads.csv](Workloads.csv) has the timings in microseconds. The earlier live adjustments were scripted by phase. They test the underlying mechanism independently of the controller.

All limits were Linux cgroup v2 scopes with swap disabled in the scope on a larger PC. Each condition is a single observation. These scans characterize memory behavior. They cannot predict application speed or frame rate.

## Policy simulation

[Policy-sweep.csv](Policy-sweep.csv) runs the controller against synthetic readings. The host size runs from 16 to 1,024 GiB in 1 GiB increments. Each case calls the startup rule in the PR with enough headroom. With up to 32 GiB of effective RAM, the start is half rounded down to GiB. Above 32 GiB the target stays at 16 GiB. The live ceiling is separate. The assumed Windows working sets are 2, 4, 6, 8 and 12 GiB when at least 2 GiB can remain free at startup. The model assumes no paging, a constant 4 GiB growth allowance and a successful acknowledgement on the next five-second sample. The final sample asks for more. The simulation checks the 4 GiB floor, step sizes, alignment and regrowth. It models the decision logic alone. It does not establish hardware support for these capacities or predict how a Windows desktop will behave.

To repeat it, put [sweep.rs](sweep.rs) next to a directory named `pr` containing the code from the pull request. Compile with `rustc --edition 2024 -O sweep.rs -o sweep` and run `./sweep`. Model elapsed time is in simulated seconds.
