# H02 aggregate resource enforcement

The shared watchdog previously applied process containment and individual worker limits without charging the controller or other active workers. `PI-B&B/scripts/campaign_resources.py` now gives each campaign budget one synchronized admission and sampling manager. The shared `Process` wrapper uses it for targeted and balanced PI workers, PE collection and worker builds, and canonical Router workers that use this launcher.

| Control | Contract |
| --- | --- |
| `SSP_CAMPAIGN_MEMORY_BYTES` | Optional positive byte ceiling, bounded by the existing host memory policy |
| `SSP_MEMORY_HEADROOM_PERCENT` | Optional nonnegative available-memory reserve percentage from 0 to 99. Defaults to 20 |
| `SSP_MAX_WORKERS` | Optional positive maximum number of simultaneously admitted worker trees |
| Per-worker reservation | Clamp the request to safe remaining capacity. Windows enforces the grant with a Job Object commit limit. Linux router/targeted workers also use their own address-space limit |
| RSS watchdog | Sample the controller and each live worker and observed descendant. Mark over-budget trees and invalidate over-budget invocations with explicit reasons |
| Entry-count limit | PI memo, retained labels and bound-cache budgets remain separate structure counts |

The two-worker regression reserved 56 MiB per tree, allocated 24 MiB in each actual child, and restricted the campaign to two workers. The third admission was rejected. The test then forced resident growth in the controller and verified aggregate termination, retained flushed diagnostic events, reaped child processes and empty worker reservations. The synchronized PE timeout test independently verifies hard cleanup of a descendant. The Linux FIFO test verifies that a native model-open operation blocked in the kernel can be stopped without returning a certificate.

RSS sums may count shared pages more than once, the sampling loop can miss short spikes, and the controller itself remains alive to finish durable commits. This is per-invocation enforcement, using Windows Job Objects and POSIX groups as available. It does not install a Linux cgroup or enforce one combined budget across unrelated controller invocations. The pure in-process native memory fields remain byte or entry limits according to their documented meaning.

See [Windows resource and contract tests](evidence/python-windows-targeted.log) and [Ubuntu resource and contract tests](evidence/python-linux-targeted.log).
