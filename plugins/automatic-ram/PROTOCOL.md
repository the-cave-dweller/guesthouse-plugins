# Automatic RAM client protocol

This is the experimental client's wire format. The names are provisional. Guesthouse API 1 cannot load this package. It can load the separate monitor, which only uses events.

## Startup

Before QEMU starts, a host with the extension checks machine consent for `memory-start` and reads the approved manifest and machine setting. The `memory_start` table supplies the toggle key, starting percentage, maximum starting grant, ceiling policy and eligible live targets. No plugin process runs at this point.

The host recalculates the offer on each full start. Use the lower of physical RAM and all visible cgroup limits. Exclude swap. Round half down to GiB and apply both `max_initial_mib` (16,384 MiB) and the admissible startup offer. Keep the live address limit independent. All scopes above 32 GiB target 16 GiB initially and can exceed that after launch. Reject a start that cannot meet the minimum. Preserve the manual setting. The host budget controls the maximum address range and any smaller backend limit. Do not reserve that whole range as physical pages.

Allow one controller per machine. A native policy, another controller, a missing driver or a disabled setting prevents a second live owner. The host retains responsibility for urgent reclaim. Stop new work on revocation, disable, disconnect or reboot.

## Session

Use the regular per-machine Linux socket, hello and events subscription. Every message is a separate JSON packet. No guest port, credentials or file descriptors are needed.

1. With `memory-status`, send the following request once. Set subscribe to false without live permission.
2. The host replies with the same id, the boot identity, the confirmed initial size and whether this client has an active live lease. With live disabled the client displays the start value and makes no adjustments.
3. On a live Windows lease the host pushes current summaries at least every five seconds and immediately on pressure. Use a fresh driver sample before a move. All amounts are whole MiB. Timestamps use Linux CLOCK_MONOTONIC in milliseconds shared by host and plugin.

~~~json
{"t":"memory-status","id":2,"subscribe":true}
{"t":"answer","id":2,"ok":true,"active":true,"live":true,"boot":"boot-7","start_mib":8192}
{"t":"memory-status","boot":"boot-7","active":true,"seq":9,"measured_ms":75000,"uptime_s":72,"capacity_mib":16384,"start_mib":8192,"floor_mib":4096,"limit_mib":16384,"grant_mib":8192,"growth_room_mib":2048,"available_mib":256,"committed_mib":9216,"reclaim_mib":0,"host_busy":false,"peer_waiting":false,"paging":false,"can_grow":true,"can_return":true,"backed_mib":7936}
~~~

Use a new opaque boot ID per launch. Sequence and measurement time must increase. The floor is the driver's current minimum. The limit is its maximum within effective capacity. The host reports incremental growth room after Linux and GPU reserves, competing machines and outstanding obligations. Guest available memory and commit must refer to the same sample. Paging indicates unsafe page output or commit pressure. Only include backing when verified. A drop in grant alone cannot establish a physical return.

## Changes

With `memory-request`, only the approved Windows owner can ask for a signed delta in 256 MiB blocks, up to 2 GiB in either direction. Use the original boot ID and sample sequence. Before the deadline the host must recheck the owner, driver, reserves, current grant and competing requests under its admission lock. Reject stale requests, deduplicate IDs and rate-limit operations. Never execute a request after its expiration.

~~~json
{"t":"memory-request","id":3,"boot":"boot-7","seq":9,"delta_mib":2048,"expires_ms":77000}
{"t":"answer","id":3,"boot":"boot-7","ok":true,"accepted_mib":1024}
~~~

Reply before publishing a changed grant. An accepted amount must have the requested sign and may be smaller. For a refusal return the same ID and boot with ok set to false. The client waits ten seconds after a refusal. An acceptance stays pending until a later summary reports the expected grant. In this example that is 9216 MiB. A missing answer or unconfirmed grant stops decisions within twelve seconds. The host should revoke the lease before an independent emergency change.

The client rejects a wrong boot, out-of-order readings, samples over two seconds old, incomplete reports and invalid confirmations. It blocks growth for twenty seconds after Linux pressure. Terminating the client leaves the last safe grant under host control. A new full start requires fresh admission.
