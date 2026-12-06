# Modal run specs

**Historical since 23 Oct 2026.** Paid compute now runs on Hugging Face (AGENTS.md hard rule 11): no new paid Modal launches. These specs record past runs; launch rules for new runs are in Scrolls-private's AGENTS.md rule 10 (access required).

The rest of this page is the procedure as it stood until 23 Oct 2026, kept to explain the specs below. One file per job that was to run on Modal rather than for hours on CPU (the rule 11 of that time). A Claude cloud session could run Modal after `pip install 'modal[api-proxy-support]'`, Chase's sign-in and an allow rule (18 Oct 2026); an agent without Modal writes the spec here and gives the user a short prompt to paste into Codex, or commands to run on their own computer. The agent that runs it records the outcome in the spec and the time in the compute ledger ([`../../compute.md`](../../compute.md)).

This folder is public. Only generic jobs on public data belong here; a job about a target scroll, or one whose outputs could show a possible finding, gets its spec in Scrolls-private instead (rule 1).

Name: `YYYY-MM-DD-<slug>.md`. Each spec says:

1. **Goal**, and the preregistration if the job produces a map that needs one (rule 3).
2. **Inputs**: public URLs, with checksums where known.
3. **Code**: repository, branch and commit, plus the exact commands.
4. **Machine**: GPU type and count, CPU cores and memory, expected wall time and cost ([pricing](../modal-pricing.md)), and the cap past which to stop and ask. Default to B300 with fallbacks, `gpu=["B300", "B200", "H200", "H100"]`, and for CPU work `cpu=(16, 16)` with threads set to match, unless a measurement says otherwise ([defaults](../modal-pricing.md#default-gpu-and-cpu-for-new-jobs)). Price the run at the B300 rate.
5. **Outputs**: where they go (never git) and what to copy back.
6. **Checks**: how to tell the run worked, including its control (rule 4).
7. **Prompt for the runner**: a few lines the user can paste as is.
