#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Keep the two feature builds distinct. Verify named cases so an empty filter cannot pass.
set -euo pipefail
export CARGO_TERM_COLOR=never
logs=$(mktemp -d)
trap 'rm -f "$logs"/{policy,preview,default}.log; rmdir "$logs"' EXIT
run_suite() {
    local name="$1"
    shift
    cargo test --locked "$@" | tee "$logs/$name.log"
    grep -Eq '^test result: ok\. [1-9][0-9]* passed' "$logs/$name.log"
}
require_test() {
    local name="$1" case_name="$2"
    if ! grep -Fq "::${case_name} ... ok" "$logs/$name.log"; then
        printf 'Missing required test in %s: %s\n' "$name" "$case_name" >&2
        exit 1
    fi
}
run_suite policy -p guesthouse-start-checks-core --lib
require_test policy grow_from_the_initial_amount_hold_under_load_and_return_only_after_confirmation
require_test policy no_duplicate_or_unfunded_grant_and_no_reclaim_while_paging
require_test policy linux_pressure_does_not_override_windows_paging_or_consume_its_reserve
require_test policy an_unconfirmed_move_or_a_new_boot_disarms_the_old_controller
run_suite preview -p guesthouse-app-core --features live-ram-preview --lib
require_test preview a_live_gpu_plan_extends_the_boot_ram_in_the_full_qemu_command
require_test preview only_an_empty_first_windows_reply_gets_one_retry
require_test preview missing_or_conflicting_windows_counters_never_authorize_a_cut
require_test preview growth_uses_the_same_sealed_file_with_the_gpu_offset_and_stops_on_guest_reset
require_test preview windows_can_report_more_than_boot_on_a_machine_with_a_hot_add_range
require_test preview lending_is_not_limited_to_the_start_offer_or_to_a_fixed_pc_size
require_test preview a_server_keeps_a_tenth_free_and_a_desktop_a_quarter
require_test preview the_server_of_1175_starts_automatically_beside_a_16_gib_machine
require_test preview a_second_automatic_start_goes_once_the_first_has_launched
run_suite default -p guesthouse-app-core --lib vm_args::
if grep -Fq '::a_live_gpu_plan_extends_the_boot_ram_in_the_full_qemu_command' "$logs/default.log"; then
    echo 'The live preview unexpectedly ran in the default build' >&2
    exit 1
fi
for name in policy preview default; do
    printf 'RAM-CI %s ' "$name"
    grep '^test result:' "$logs/$name.log"
done
