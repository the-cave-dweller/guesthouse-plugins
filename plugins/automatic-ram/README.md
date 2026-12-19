# Automatic RAM

On PCs with up to 32 GiB of effective RAM, start Windows with half. **Above 32 GiB, start with 16 GiB.** Let a busy Windows guest borrow more when Linux has room, then return unused memory even below the starting size.

**For current Guesthouse, use the read-only monitor.** It shows an estimate on the plugin row. The controller is an experimental client for the [memory permissions discussed in Guesthouse #1191](https://github.com/ruxnlabs/guesthouse/pull/1191#issuecomment-7870946038). Neither standard API 1 nor the native RAM implementation in that PR provides those permissions.

| Package | Windows on Linux |
| --- | --- |
| `automatic-ram.zip` · RAM Monitor | Read-only Linux estimate |
| `automatic-ram-control.zip` · Automatic RAM | Startup rule and live policy on a compatible host |

Both builds use the same plugin ID. Choose one per machine. The API 1 ZIP omits the controller. The control ZIP is expected to fail import on standard Guesthouse. Neither needs a guest helper, QEMU monitor access or a CPU placement plugin.

## Current Guesthouse

Select the machine, open **Plugins → Choose ZIP**, choose **automatic-ram.zip**, then allow events. While the VM runs, the row shows the effective RAM in the plugin's Linux scope, current headroom and a rough start estimate. It refreshes every ten seconds. Disable or remove the plugin to stop monitoring.

The estimate includes the running VM's current cost. The next full start can have more or less room. The plugin sees the limits of its own Linux process, which may differ from the VM's limits. It assumes a 2 GiB GPU I/O allowance and cannot see unbacked commitments to other VMs. It makes no changes to RAM or swap.

## On a host with memory support

With the VM stopped, allow the memory permissions and turn on **Set RAM automatically**. This per-machine switch starts off. The host reads the approved rule before launching the VM and retains the saved manual value. Turn it off to stop new requests and use the manual value at the next full start.

- **Startup** uses the smaller of physical RAM and visible memory limits. Through 32 GiB, halve that amount and round down to whole GiB. Above 32 GiB, target 16 GiB. The host checks its own offer, current headroom, other VMs and device reserves. Windows needs at least 4 GiB. If the minimum does not fit, the host must decline the automatic start.
- **Windows** uses one request at a time. Low free memory or rising commit can trigger a loan after the first minute. Linux pressure blocks growth and can trigger a return on the next fresh sample. Paging, rising demand or a busy working set can veto the cut. The policy spaces idle returns at least 20 seconds apart.
- **Limits** follow each machine. A 16 GiB scope targets 8 GiB at launch, a 32 GiB scope targets 16 GiB and larger scopes from 33 GiB through 1 TiB and beyond also target 16 GiB when admitted. The 16 GiB cap applies only at launch. A supported Windows guest can grow beyond it and fall below its initial grant. Manual RAM settings are independent. A maximum address range is different from a driver grant or physical backing.

The plugin cannot guarantee that an abrupt Linux allocation will succeed. The host must reserve memory, arbitrate competing VMs and handle pressure even if the plugin stops. See PROTOCOL.md in the source tree or control ZIP for the exact exchange and failure behavior.

## Build and test

Run from the repository root on Linux with Python 3.11 or newer. Each command produces one ZIP. Choose an empty output directory because the packer preserves existing files.

~~~sh
python3 -B plugins/automatic-ram/build.py target/ram
python3 -B plugins/automatic-ram/build.py target/ram --control
python3 -B -m unittest discover -s plugins/api1/tests -p 'test_automatic_ram.py'
~~~

The tests unpack the ZIPs and run their entry points against a local simulated socket. They exercise the real Linux monitor and the proposed client protocol without installing anything or allocating guest pages. A compatible host and guest driver are still required for live measurements.

## Replay the recorded Windows workload

Download [Live-RAM.csv](https://github.com/the-cave-dweller/guesthouse-plugins/blob/057e2afbefbfe789a46fc9d280baab1cbcbdbab1/Live-RAM.csv) and run `python3 -B plugins/automatic-ram/replay.py Live-RAM.csv > decisions.csv` from the repository root.

The tool scores the 271 direct I/O samples from the 16 GiB run. The recorded grant, driver free memory, commit, file backing and scope headroom are inputs. The model assumes one guest, a 4 GiB reserve, no paging veto and both directions enabled. It discounts unbacked grants and models request spacing. The next sample always uses the original recording. Do not add the deltas together or interpret them as completed changes.

| Elapsed time | Recorded grant | Policy request | Reason |
| --- | ---: | ---: | --- |
| 78.20 s | 8,192 MiB | +2,048 MiB | Guest commit rises as the application allocates memory |
| 129.72 s | 9,216 MiB | −1,792 MiB | Linux pressure with idle guest pages |
| 143.88 s | 7,168 MiB | −1,536 MiB | A second Linux allocation below the startup size |

These are offline decisions. A real host must check guest paging, other commitments, actual backing and current pressure before accepting any request.
