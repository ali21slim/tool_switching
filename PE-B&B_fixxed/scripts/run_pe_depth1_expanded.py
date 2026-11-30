"""Generate exact PE Depth-1 labels from a frozen E11 split."""
from collections import Counter
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
PE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PE / "scripts"))

import pe_depth1_data as data
from pe_depth1_store import Budget, INVOCATIONS, writer
from pe_expanded_campaign import CampaignStore, Scheduler, SCHEMA_VERSION, SOURCE, PIPELINE, run
from pe_expanded_report import report
from pe_expanded_sources import roster

shared, a1 = data.shared, data.a1
ONLINE = data.PE_ROOT / "online"


def positive(value):
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("must be positive and finite")
    return result


def reserve(seconds):
    return min(120., seconds * .10)


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("train", "validation", "test"), default="train")
    parser.add_argument("--trajectory-source", choices=(SOURCE, "cbb_without_hgs"), default=SOURCE)
    parser.add_argument("--max-wall-hours", "--hours", type=positive, required=True,
                        help="Wall-clock allowance for this invocation, including setup")
    parser.add_argument("--workers", type=int, default=0,
                        help="0 uses the PI default (up to four workers), subject to the memory limit")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--worker", type=Path, help="Use an explicitly built Release PE Depth-1 executable")
    parser.add_argument("--cmake-generator", help="Override the CMake generator")
    parser.add_argument("--cmake-platform", help="Override the CMake platform")
    parser.add_argument("--progress-seconds", type=positive, default=30., help="Console progress interval")
    parser.add_argument("--reserved-manifest", action="append", type=Path, default=[])
    parser.add_argument("--vector-cap-r4-9", type=positive, default=5.)
    parser.add_argument("--vector-cap-r10-13", type=positive, default=60.)
    parser.add_argument("--vector-cap-r14-plus", type=positive, default=120.)
    parser.add_argument("--include-r14-plus", action="store_true")
    parser.add_argument("--quota-r14-plus", type=int, help="Required per-original/per-depth quota for r >= 14")
    parser.add_argument("--confirm-final-test-collection", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Verify enrollment and print the plan without writing data")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--retry-censored", action="store_true",
                        help="With --resume, retry incomplete states only when their vector cap is higher")
    args = parser.parse_args(argv)
    args.seconds = args.max_wall_hours * 3600
    if not math.isfinite(args.seconds):
        parser.error("--max-wall-hours exceeds the supported seconds range")
    if args.trajectory_source != SOURCE:
        parser.error("cbb_without_hgs is unavailable: there is no verified PE Depth-1 parent-capture path")
    if args.split == "test" and not args.confirm_final_test_collection:
        parser.error("--split test requires --confirm-final-test-collection")
    if args.include_r14_plus != (args.quota_r14_plus is not None) or (
            args.quota_r14_plus is not None and args.quota_r14_plus < 1):
        parser.error("--include-r14-plus requires a positive --quota-r14-plus and vice versa")
    cpus = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    memory = shared.memory_limit()
    worker_limit = max(1, min(cpus, memory // (256 * 1024 ** 2)))
    if not 0 <= args.workers <= worker_limit:
        parser.error(f"--workers must be between 0 and {worker_limit}")
    args.workers = args.workers or min(worker_limit, 4, max(1, cpus - 1))
    args.memory = memory // args.workers
    args.output_dir = (args.output_dir or ONLINE / f"expanded_{args.split}_v1").resolve()
    args.reserved_manifest = [path.resolve() for path in args.reserved_manifest]
    args.worker = args.worker.resolve() if args.worker else None
    return args


def configuration(args, parents):
    maximum = max((parent["n"] for parent in parents), default=13)
    quotas = {r: 3 if r < 10 else 2 for r in range(4, 14)}
    if args.include_r14_plus:
        quotas.update({r: args.quota_r14_plus for r in range(14, maximum + 1)})
    caps = {r: args.vector_cap_r4_9 if r < 10 else
            args.vector_cap_r10_13 if r < 14 else args.vector_cap_r14_plus for r in quotas}
    return quotas, caps


def discover_tools():
    """Use the same Windows PATH and Python-CMake discovery as PI."""
    a1.tools_env()
    cmake = shutil.which("cmake")
    if cmake is None:
        try:
            from cmake import CMAKE_BIN_DIR
        except ImportError:
            pass
        else:
            cmake = shutil.which("cmake", path=str(CMAKE_BIN_DIR))
    return cmake, shutil.which("g++")


def worker_path(args, budget, out):
    """Build the PE Release target with PI-compatible tool discovery."""
    # Also prepare PATH for runtime DLLs when reusing a MinGW executable.
    cmake, gcc = discover_tools()
    if args.worker:
        if not args.worker.is_file():
            raise ValueError(f"Release worker does not exist: {args.worker}")
        return args.worker, "provided_release_binary"
    build = out / "_build"
    binary = build / ("ssp_pe_depth1.exe" if os.name == "nt" else "ssp_pe_depth1")
    build.mkdir(exist_ok=True)
    if binary.is_file():
        return binary, a1.read(build / "configuration.json")["configuration"]
    generator = args.cmake_generator or os.environ.get("CMAKE_GENERATOR")
    platform = args.cmake_platform or os.environ.get("CMAKE_GENERATOR_PLATFORM")
    if not generator and os.name == "nt" and shutil.which("mingw32-make"):
        generator = "MinGW Makefiles"
    options = []
    if cmake:
        target = build / ("cmake-" + a1.digest([generator, platform])[:12])
        configure = [cmake, "-S", str(PE), "-B", str(target), "-DCMAKE_BUILD_TYPE=Release"]
        if generator:
            configure += ["-G", generator]
        if platform:
            configure += ["-A", platform]
        options.append(("CMake Release", [configure, [cmake, "--build", str(target),
            "--config", "Release", "--target", "ssp_pe_depth1"]],
            [target / binary.name, target / "Release" / binary.name]))
    # Respect explicitly requested CMake configurations: do not silently substitute GCC.
    if gcc and not (args.cmake_generator or args.cmake_platform or platform):
        pending = build / ("pending_" + binary.name)
        options.append(("GCC -O3 -DNDEBUG", [[gcc, "-O3", "-DNDEBUG", "-std=c++17", "-I",
            str(data.SOURCE / "src"), str(PE / "src/pe_bb.cpp"), str(PE / "src/pe_depth1_main.cpp"),
            str(data.SOURCE / "src/instance.cpp"), "-o", str(pending)]], [pending]))
    if not options:
        raise ValueError("No usable build tools found after PI tool discovery. Check CMake, a C++ compiler, "
                         "or g++; alternatively pass --worker with a Release executable.")
    errors = []
    for configuration_name, commands, products in options:
        try:
            for index, command in enumerate(commands):
                budget.check()
                log = build / (("gcc-" if configuration_name.startswith("GCC") else "compile-") + str(index))
                print(f"[PE] {configuration_name}: {command[0]} (step {index + 1}/{len(commands)})",
                      file=sys.stderr, flush=True)
                process = shared.Process(command, log, None, budget.work_deadline - budget.clock(),
                                         "BUILD_TIME_LIMIT", budget, shared.memory_limit())
                try:
                    child = process.child
                    while (outcome := process.poll()) is None:
                        budget.check()
                        time.sleep(.025)
                    if child.returncode or outcome.reason:
                        raise RuntimeError(f"Release build failed. See {log / 'stderr.txt'} and {log / 'stdout.jsonl'}")
                finally:
                    process.stop()
            product = next((path for path in products if path.is_file()), None)
            if product is None:
                raise RuntimeError("Release build succeeded without producing ssp_pe_depth1")
            shared.durable_save(build / "configuration.json", dict(configuration=configuration_name))
            shared.replace_with_retry(product, binary)
            return binary, configuration_name
        except (OSError, RuntimeError) as exc:
            if isinstance(exc, shared.BudgetExpired):
                raise
            errors.append(str(exc))
            print(f"[PE] {exc}", file=sys.stderr, flush=True)
    raise RuntimeError("; ".join(errors))


def build_info(worker, configuration_name, budget):
    paths = [PE / "src" / name for name in ("pe_bb.cpp", "pe_bb.hpp", "pe_depth1_main.cpp")]
    paths.extend(data.SOURCE / "src" / name for name in ("diagnostic_json.hpp", "instance.cpp", "instance.hpp"))
    hashes = {path.relative_to(ROOT).as_posix(): a1.sha(path) for path in paths}
    revision = None
    if shutil.which("git"):
        budget.check()
        git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                             timeout=max(.001, budget.work_deadline - budget.clock()))
        revision = git.stdout.strip() if git.returncode == 0 else None
    return dict(sha256=a1.sha(worker), source_sha256=hashes, git_commit=revision, configuration=configuration_name)


def execute(args, began):
    out = args.output_dir
    for directory in (out, *out.parents):
        if ((directory / "label_commit.json").exists() or
                (directory != out and (directory / CampaignStore.ledger).exists())):
            raise ValueError(f"Output would modify an existing PE archive: {directory}")
    path = out / "manifest.json"
    with writer(out / ".campaign.lock"):
        if path.is_file() and not args.resume:
            args.resume = True
            print(f"[PE] Resuming existing campaign: {out}", file=sys.stderr, flush=True)
        if args.retry_censored and not args.resume:
            raise ValueError("--retry-censored requires an existing campaign")
        if not args.resume and any(item.name != ".campaign.lock" for item in out.iterdir()):
            raise ValueError("Output directory already contains files. Use --resume for the same campaign.")
        if args.resume and not path.is_file():
            raise ValueError("No expanded campaign manifest to resume")
        settings = dict(split=args.split, trajectory_source=SOURCE, pipeline_variant=PIPELINE,
                        include_r14_plus=args.include_r14_plus, quota_r14_plus=args.quota_r14_plus,
                        reserved_manifests=[item.as_posix() for item in args.reserved_manifest],
                        policy=data.POLICY, schema_sha256=data.SCHEMA["sha256"])
        if args.resume:
            manifest = a1.read(path)
            if manifest["schema_version"] != SCHEMA_VERSION or manifest["config"] != settings:
                raise ValueError("Resume must retain split, provenance, quotas, and reservation sources")
        else:
            manifest = dict(schema_version=SCHEMA_VERSION, config=settings, status="STARTING")
            shared.durable_save(path, manifest)
        budget = Budget(out / "budget.json", args.seconds, began=began, reserve=reserve(args.seconds),
                        per_invocation=True)
        if budget.deadline <= budget.start:
            raise ValueError("Saved wall budget is exhausted")
        invocation = uuid.uuid4().hex
        status = "INTERRUPTED"
        error = None
        with budget:
            committed_enrollment = manifest.get("enrollment")
            enrollment = committed_enrollment or dict(parents=[], source_census=[], inputs={}, frozen_originals={})
            quotas, caps = configuration(args, enrollment["parents"])
            caps_json = manifest.get("vector_caps_s", {str(key): value for key, value in caps.items()})
            shared.durable_save(out / "feature_schema.json", data.SCHEMA)
            store = CampaignStore(out, recover=True)
            setup = budget.clock() - began
            try:
                scanned = roster(args.split, args.reserved_manifest, budget.check)
                if committed_enrollment is not None and committed_enrollment != scanned:
                    raise ValueError("Frozen enrollment inputs or catalog contents changed")
                enrollment = scanned
                quotas, caps = configuration(args, enrollment["parents"])
                old_caps = manifest.get("vector_caps_s")
                new_caps = {str(key): value for key, value in caps.items()}
                if old_caps and old_caps != new_caps and (not args.retry_censored or
                        any(value < old_caps[key] for key, value in new_caps.items())):
                    raise ValueError("Use --retry-censored with equal or higher vector caps to change the caps")
                manifest.update(enrollment=enrollment, quotas={str(key): value for key, value in quotas.items()},
                                max_wall_hours=args.max_wall_hours, shutdown_reserve_s=reserve(args.seconds))
                args.worker, native_configuration = worker_path(args, budget, out)
                build = build_info(args.worker, native_configuration, budget)
                previous_build = manifest.get("solver_build")
                if previous_build:
                    # Preserve the original binary build provenance in the audit rows.
                    # Unrelated Git commits alone do not invalidate an identical binary/source set.
                    comparable = lambda value: {k: v for k, v in value.items() if k != "git_commit"}
                    if comparable(previous_build) != comparable(build):
                        raise ValueError("Native solver build or sources changed since enrollment; use a new output directory")
                    build = previous_build
                caps_json = new_caps
                manifest.update(solver_build=build, vector_caps_s=caps_json, status="RUNNING")
                shared.durable_save(path, manifest)
                setup = budget.clock() - began
                print(f"[PE] {len(enrollment['parents'])} eligible originals; {args.workers} workers; "
                      f"{args.max_wall_hours:g} hours this invocation; {len(store.valid)} existing valid labels",
                      file=sys.stderr, flush=True)
                scheduler = Scheduler(enrollment["parents"], store, quotas, caps, args.retry_censored)
                status = run(store, scheduler, budget, args, invocation, build)
            except shared.BudgetExpired:
                status = "TIME_BUDGET_REACHED"
            except KeyboardInterrupt:
                status = "INTERRUPTED"
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                status, error = "FAILED", str(exc)
            budget.prepare_shutdown()
            if error:
                manifest["last_error"] = error
            else:
                manifest.pop("last_error", None)
            if not store.poisoned:
                store.commit(**{INVOCATIONS: [dict(invocation_id=invocation, reason=status, workers=args.workers,
                    setup_wall_s=setup, dispatch_wall_s=store.dispatch_s, archive_commit_wall_s=store.commit_s,
                    serialization_s=store.serialization_s, vector_caps_s=caps_json, command=sys.argv)]})
                summary = report(out, enrollment, store, quotas, status,
                                 lambda: budget.base + budget.clock() - began)
                manifest["summary"] = summary
            manifest["status"] = status
            shared.durable_save(path, manifest)
        print(json.dumps(dict(status=status, output_dir=str(out), summary=manifest.get("summary"))))
        if error:
            print(f"PE Depth-1 expansion: {error}", file=sys.stderr)
    return 2 if error else 0


def main(argv=None):
    began = time.monotonic()
    args = parse(argv)
    if args.dry_run:
        enrollment = roster(args.split, args.reserved_manifest)
        parents = enrollment["parents"]
        quotas, caps = configuration(args, parents)
        print(json.dumps(dict(status="DRY_RUN", split=args.split, trajectory_source=SOURCE,
            output_dir=str(args.output_dir), frozen_originals=enrollment["frozen_originals"],
            enrolled=len(parents), partial_roster=[row["original_instance_id"] for row in parents[:12]],
            enrolled_by_family=dict(Counter(row["family"] for row in parents)), quotas=quotas,
            vector_caps_s=caps, workers=args.workers, max_wall_s=args.seconds,
            shutdown_reserve_s=reserve(args.seconds)), indent=2))
        return 0
    return execute(args, began)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"PE Depth-1 expansion: {error}", file=sys.stderr)
        sys.exit(2)
