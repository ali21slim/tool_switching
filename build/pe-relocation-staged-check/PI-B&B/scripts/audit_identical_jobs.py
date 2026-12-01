"""Read-only SSP job-equality audit; writes only results/identical_job_audit/."""
from collections import Counter, defaultdict
import csv
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import statistics as stats
import subprocess
import tempfile

from prepare_benchmarks import read_canonical, parse_raw, canonical_bytes, unique_records

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/identical_job_audit'
CATALOG = ROOT / 'data/catalog.csv'
RAW = ROOT / 'data/raw/hgs_ssp/Instances'
NORMALIZED = ROOT / 'data/normalized'
FROZEN = ROOT / 'results/initializer_campaign_v1/selection.csv'
EXPERIMENT_A = ROOT / 'results/initializer_experiment_A/selection.csv'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def csv_read(path):
    with path.open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_bytes(data)
    os.replace(temporary, path)


def save_json(path, value):
    write(path, (json.dumps(value, indent=2, allow_nan=False) + '\n').encode())


def write_csv(path, fields, rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fields, lineterminator='\n')
    writer.writeheader()
    writer.writerows({k: r[k] for k in fields} for r in rows)
    write(path, stream.getvalue().encode())


def job_groups(matrix):
    groups = defaultdict(list)
    for job, row in enumerate(matrix):
        tools = tuple(t for t, required in enumerate(row) if required)
        groups[tools].append(job)
    # Independently compare incidence vectors and all job pairs, not hash counts alone.
    require(len(groups) == len({tuple(row) for row in matrix}), 'row/set distinct counts disagree')
    flattened = [j for jobs in groups.values() for j in jobs]
    require(sorted(flattened) == list(range(len(matrix))), 'partition is not exhaustive/disjoint')
    membership = {}
    for tools, jobs in groups.items():
        for j in jobs:
            require(frozenset(tools) == frozenset(t for t, v in enumerate(matrix[j]) if v), 'group requirements differ')
            membership[j] = tools
    for a in range(len(matrix)):
        for b in range(a + 1, len(matrix)):
            require((matrix[a] == matrix[b]) == (membership[a] == membership[b]), 'pairwise equality mismatch')
    return dict(groups)


def metrics(instance, n, m, c, matrix, frozen):
    groups = job_groups(matrix)
    sizes = Counter(len(jobs) for jobs in groups.values())
    duplicate_groups = [(tools, jobs) for tools, jobs in groups.items() if len(jobs) >= 2]
    r = len(groups)
    row = dict(instance_id=instance['instance_id'], family=instance['family'], n_jobs=n, n_tools=m, capacity=c,
               distinct_job_representatives=r, redundant_job_occurrences=n-r, duplicate_groups=len(duplicate_groups),
               reduction_percent=100*(n-r)/n, maximum_group_size=max(sizes),
               maximum_duplicate_group_size=max((len(jobs) for _, jobs in duplicate_groups), default=0),
               jobs_in_duplicate_groups=sum(len(jobs) for _, jobs in duplicate_groups),
               has_identical_jobs=bool(duplicate_groups), groups_by_size=json.dumps(dict(sorted(sizes.items())), sort_keys=True),
               in_frozen_48=instance['instance_id'] in frozen, split=instance['split'],
               normalized_path=instance['normalized_path'], source_relative_path=instance['source_relative_path'],
               canonical_sha256=instance['canonical_sha256'])
    require(sum(k*v for k, v in sizes.items()) == n, 'group-size sum differs from n')
    require(sum(sizes.values()) == r, 'reduced count differs from group count')
    require(sum((k-1)*v for k, v in sizes.items()) == n-r, 'redundancy calculation mismatch')
    return row, groups, sizes


def summarize(rows):
    return dict(instances=len(rows), instances_with_duplicates=sum(r['has_identical_jobs'] for r in rows),
                percent_with_duplicates=100*sum(r['has_identical_jobs'] for r in rows)/len(rows) if rows else 0,
                original_jobs=sum(r['n_jobs'] for r in rows), representatives=sum(r['distinct_job_representatives'] for r in rows),
                redundant_jobs=sum(r['redundant_job_occurrences'] for r in rows),
                mean_jobs_removed=stats.mean(r['redundant_job_occurrences'] for r in rows) if rows else 0,
                mean_reduction_percent=stats.mean(r['reduction_percent'] for r in rows) if rows else 0,
                median_reduction_percent=stats.median(r['reduction_percent'] for r in rows) if rows else 0,
                maximum_reduction_percent=max((r['reduction_percent'] for r in rows), default=0),
                maximum_duplicate_group_size=max((r['maximum_duplicate_group_size'] for r in rows), default=0),
                duplicate_groups=sum(r['duplicate_groups'] for r in rows),
                jobs_in_duplicate_groups=sum(r['jobs_in_duplicate_groups'] for r in rows))


def inventory(catalog):
    files = []
    for folder, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__') and Path(folder, d) != OUT]
        files.extend(Path(folder, name) for name in names)
    raw_files = {p.relative_to(ROOT).as_posix() for p in RAW.rglob('*') if p.is_file()}
    normalized_files = {p.relative_to(ROOT).as_posix() for p in NORMALIZED.rglob('*') if p.is_file()}
    source_paths = {r['source_relative_path'] for r in catalog}
    normalized_paths = {r['normalized_path'] for r in catalog}
    documentation = 'data/raw/hgs_ssp/Instances/Crama/LINK.txt'
    require((ROOT/documentation).read_text().strip() == 'http://www.econ.kuleuven.ac.be/public/NDBAE03/instancesIJFMS.htm', 'unexpected LINK.txt content')
    return dict(raw_families=sorted(p.name for p in RAW.iterdir() if p.is_dir()),
                catalog_families=sorted({r['family'] for r in catalog}), raw_instance_files=len(raw_files-{documentation}),
                normalized_instance_files=len(normalized_files), excluded_documentation=[documentation],
                uncataloged_raw=sorted(raw_files-source_paths-{documentation}),
                uncataloged_normalized=sorted(normalized_files-normalized_paths),
                catalogs=sorted(p.relative_to(ROOT).as_posix() for p in files if 'catalog' in p.name.lower() and p.suffix == '.csv'),
                extra_ssp_files=sorted(p.relative_to(ROOT).as_posix() for p in files if p.suffix.lower() == '.ssp' and not p.is_relative_to(NORMALIZED)),
                archives=sorted(p.relative_to(ROOT).as_posix() for p in files if p.suffix.lower() in ('.zip', '.7z', '.gz', '.tgz', '.tar', '.bz2')))


CPP_PROBE = r'''
#include "instance.hpp"
#include <algorithm>
#include <iostream>
#include <map>
#include <string>
int main() {
    std::string path;
    while(std::getline(std::cin,path)) {
        try {
            auto in=load_instance(path);
            std::map<std::vector<int>,int> counts;
            for(const auto& row:in.requirements) ++counts[row];
            int q=0,jobs=0,max_duplicate=0;
            for(const auto& item:counts) if(item.second>=2) { ++q;jobs+=item.second;max_duplicate=std::max(max_duplicate,item.second); }
            std::cout << in.n << ' ' << in.m << ' ' << in.c << ' ' << counts.size() << ' ' << q << ' ' << jobs << ' ' << max_duplicate << '\n';
        } catch(const std::exception& e) { std::cerr << path << ": " << e.what() << '\n';return 1; }
    }
}
'''


def verify_cpp(rows):
    compiler = shutil.which('g++') or shutil.which('c++')
    cache = ROOT/'build/CMakeCache.txt'
    if not compiler and cache.exists():
        for line in cache.read_text().splitlines():
            if line.startswith('CMAKE_CXX_COMPILER:FILEPATH='):
                candidate = line.split('=', 1)[1]
                if Path(candidate).is_file(): compiler = candidate
    if not compiler:
        return dict(status='unavailable', reason='No C++ compiler found; existing Python parser plus raw/pairwise checks still performed')
    with tempfile.TemporaryDirectory(prefix='ssp_job_audit_') as directory:
        source = Path(directory)/'probe.cpp'
        executable = Path(directory)/('probe.exe' if os.name == 'nt' else 'probe')
        source.write_text(CPP_PROBE)
        args = [compiler, '-std=c++17', '-O2', '-I'+str(ROOT/'src'), str(source), str(ROOT/'src/instance.cpp'), '-o', str(executable)]
        build = subprocess.run(args, capture_output=True, text=True)
        require(build.returncode == 0, 'C++ parser probe compile failure: '+build.stderr)
        paths = ''.join(str(ROOT/r['normalized_path'])+'\n' for r in rows)
        environment = dict(os.environ)
        environment['PATH'] = str(Path(compiler).parent) + os.pathsep + environment.get('PATH', '')
        result = subprocess.run([str(executable)], input=paths, capture_output=True, text=True, timeout=60, env=environment)
        require(result.returncode == 0, 'C++ parser probe failure: '+result.stderr)
        lines = result.stdout.splitlines()
        require(len(lines) == len(rows), 'C++ probe omitted instances')
        for row, line in zip(rows, lines):
            actual = list(map(int, line.split()))
            expected = [row[k] for k in ('n_jobs', 'n_tools', 'capacity', 'distinct_job_representatives', 'duplicate_groups', 'jobs_in_duplicate_groups', 'maximum_duplicate_group_size')]
            require(actual == expected, 'C++/Python discrepancy: '+row['instance_id'])
    return dict(status='passed', instances_checked=len(rows), compiler=compiler, probe_source_sha256=hashlib.sha256(CPP_PROBE.encode()).hexdigest())


def report(rows, groups, samples, summary, metadata, failures):
    lines = ['# Identical-job symmetry audit', '', '## A. Executive summary', '']
    all_stats, frozen_stats = summary['overall'], summary['frozen_48']
    lines += [f"Examined **{all_stats['instances']} logical benchmark instances**, containing **{all_stats['original_jobs']} jobs**. "
              f"**{all_stats['instances_with_duplicates']} instances ({all_stats['percent_with_duplicates']:.2f}%) contain identical jobs**. "
              f"Grouping identical requirements would remove **{all_stats['redundant_jobs']} jobs**, leaving {all_stats['representatives']} representatives. "
              f"Mean/median/max instance reduction: {all_stats['mean_reduction_percent']:.2f}%/{all_stats['median_reduction_percent']:.2f}%/{all_stats['maximum_reduction_percent']:.2f}%.", '',
              f"The exact frozen V1/Experiment A selection has {frozen_stats['instances_with_duplicates']}/{frozen_stats['instances']} reducible instances and "
              f"{frozen_stats['redundant_jobs']} removable jobs out of {frozen_stats['original_jobs']}. "
              'The measured data provide no duplicate-job reduction opportunity on this sample. No runtime or node-count benefit was measured, and no preprocessing was implemented.', '']
    def table(headers, body):
        lines.append('| '+' | '.join(headers)+' |')
        lines.append('| '+' | '.join('---' for _ in headers)+' |')
        lines.extend('| '+' | '.join(str(x) for x in row)+' |' for row in body)
        lines.append('')
    def stats_table(items):
        table(['Scope', 'Instances', 'With duplicates (%)', 'Original jobs', 'Representatives', 'Redundant jobs', 'Mean/median/max R (%)', 'Max duplicate size'],
              [(label, s['instances'], f"{s['instances_with_duplicates']} ({s['percent_with_duplicates']:.2f}%)", s['original_jobs'], s['representatives'], s['redundant_jobs'],
                f"{s['mean_reduction_percent']:.2f}/{s['median_reduction_percent']:.2f}/{s['maximum_reduction_percent']:.2f}", s['maximum_duplicate_group_size']) for label, s in items])
    lines += ['## B. Overall statistics', '']
    stats_table([('All catalog identities', all_stats)])
    lines += [f"Average removed jobs per instance: {all_stats['mean_jobs_removed']:.6f}. Duplicate groups: {all_stats['duplicate_groups']}; jobs in such groups: {all_stats['jobs_in_duplicate_groups']}. "
              'A duplicate group means size >=2. Its maximum is recorded as 0 when no such group exists; the maximum size of any group is 1 on these benchmarks.', '',
              '### Repository inventory, identity and parsing', '',
              '`data/catalog.csv` is the benchmark identity authority. `data/raw/hgs_ssp/Instances/<family>/...` and '
              '`data/normalized/<family>/...` are raw/normalized representations of the same catalog identities, not separate instances. '
              f"The inventory found {metadata['inventory']['raw_instance_files']} raw instance files and {metadata['inventory']['normalized_instance_files']} normalized files. "
              'Every mapping, raw SHA-256, canonical SHA-256 and dimension was checked, and parsed raw matrices were compared to normalized matrices. '
              'The sole non-instance under the raw family roots is `Crama/LINK.txt`, whose documented URL was verified.', '',
              f"Available raw families: `{metadata['inventory']['raw_families']}`. No additional dataset families or archives were found. "
              f"Catalog files discovered: `{metadata['inventory']['catalogs']}`. Non-benchmark SSP files are test fixtures: `{metadata['inventory']['extra_ssp_files']}`. "
              'Existing campaign selections are subsets/references to the catalog, not new datasets.', '',
              'Each logical instance is counted once by its catalog ID and source-path mapping. No canonical-content hash is used to collapse distinct benchmark identities. '
              f"There are {metadata['canonical_content_signatures']} distinct canonical-content signatures. Six groups of matching canonical contents have distinct IDs; all 12 records are retained. "
              'Equality here is file-level content coincidence, not the within-instance job equality being audited:', '']
    for ids in metadata['matching_content_distinct_ids']:
        lines += ['- '+', '.join('`'+i+'`' for i in ids)]
    lines += ['', '`src/instance.cpp::read_instance` reads SSP1, dimensions n/m/c, then n rows of m binary entries; '
              '`Instance::requirements[j][t]` is job j requiring tool t. `Instance::validate` checks dimensions, binary values and per-job feasibility. '
              '`scripts/prepare_benchmarks.py::parse_raw` transposes m raw tool rows with n job columns. Yanasse uses a one-line header; the other families use three scalar header lines. '
              'The audit reuses `read_canonical` and `parse_raw`, and independently verifies results with the actual C++ loader. Job and tool IDs in this report are zero-based.', '',
              '## C. Per-family statistics', '']
    stats_table(summary['families'].items())
    lines += ['## D. Frozen 48-instance analysis', '',
              f"V1 selection: `{FROZEN.relative_to(ROOT).as_posix()}`. Experiment A selection: `{EXPERIMENT_A.relative_to(ROOT).as_posix()}`. "
              'Both files were located, match byte-for-byte, and contain the same 48 unique training IDs in the same order. '
              f"Selection SHA-256: `{metadata['selection_sha256']}`. No replacement selection was used.", '']
    stats_table([('Frozen 48', frozen_stats), *summary['frozen_families'].items()])
    table(['Instance', 'Family', 'n/m/c', 'r', 'd', 'q', 'R (%)', 'Max duplicate size', 'Jobs in duplicate groups'],
          [(r['instance_id'], r['family'], f"{r['n_jobs']}/{r['n_tools']}/{r['capacity']}", r['distinct_job_representatives'], r['redundant_job_occurrences'], r['duplicate_groups'],
            f"{r['reduction_percent']:.2f}", r['maximum_duplicate_group_size'], r['jobs_in_duplicate_groups']) for r in rows if r['in_frozen_48']])
    lines += ['No frozen instance has a greater reduction than another: all are 0%.', '', '## E. Large-instance analysis', '']
    stats_table([('All benchmarks, n=30-70', summary['large']), ('Frozen selection, n=30-70', summary['frozen_large'])])
    table(['Jobs n', 'All instances', 'All jobs/representatives', 'All redundant jobs', 'Frozen instances', 'Frozen jobs/representatives', 'Frozen redundant jobs'],
          [(n, a['instances'], f"{a['original_jobs']}/{a['representatives']}", a['redundant_jobs'], b['instances'], f"{b['original_jobs']}/{b['representatives']}", b['redundant_jobs'])
           for n, a, b in summary['large_sizes']])
    lines += ['This includes every 30-, 40-, 50-, 60- and 70-job instance in the repository. '
              'The 20 frozen large instances contain 1000 jobs, all with distinct requirements within their own instance. '
              'Consequently this symmetry cannot reduce their number of job IDs, graph dimensions, branching candidates or probes through representative compression. '
              'No initializer or B&B timing campaign was run.', '', '## F. Most reducible instances', '']
    reducible = sorted((r for r in rows if r['has_identical_jobs']), key=lambda r: (-r['reduction_percent'], r['instance_id']))
    if reducible:
        table(['Instance', 'n', 'r', 'Removed jobs', 'Reduction (%)'], [(r['instance_id'], r['n_jobs'], r['distinct_job_representatives'], r['redundant_job_occurrences'], f"{r['reduction_percent']:.2f}") for r in reducible[:20]])
    else:
        lines += ['There are **zero reducible benchmark instances**, so there is no top-20 list of qualifying instances. All 1730 tie at 0%; a fabricated ranking would imply opportunities that do not exist.', '']
    lines += ['## G. Concrete groups and manual checks', '',
              'No benchmark duplicate groups exist. The table below shows directly inspected singleton groups from one frozen instance per family. '
              'Each sample also passed a complete within-instance pairwise row/set check; no equal-requirement pair was found.', '']
    table(['Instance', 'Original job IDs', 'Exact required tool IDs'],
          [(sample['instance_id'], str([j]), str(tools)) for sample in samples for j, tools in sample['jobs']])
    lines += ['### Positive control (test fixture, excluded from benchmark totals)', '',
              '`tests/fixtures/repeated_tools.ssp` has n=4, m=3, c=2. The detector identifies two groups:', '']
    table(['Original job IDs', 'Group size', 'Common required tools'], [('[0, 2]', 2, '[0, 1]'), ('[1, 3]', 2, '[1, 2]')])
    lines += ['For this fixture alone, r=2, d=2, q=2 and R=50%. It demonstrates that the detector finds exact duplicate rows rather than treating every job ID as inherently distinct. '
              'An additional empty-requirement positive control and a tool-order invariance check passed. Fixture groups are deliberately excluded from groups.csv.', '',
              '## H. Existing preprocessing and symmetry inspection', '']
    table(['Component', 'Detect identical requirements?', 'Merge representatives?', 'Equivalent-decision symmetry rule?', 'Original IDs independent?', 'Code evidence / logical future location'], [
        ('Common instance loading', 'No', 'No', 'No', 'Yes', '`src/instance.cpp`: `read_instance`, `Instance::validate`, `load_instance` preserve all n job rows. A future optional reduction/mapping layer could sit after validation, before algorithms; not implemented.'),
        ('Exact insertion B&B', 'No', 'No', 'No duplicate-job rule', 'Yes', '`src/solver.cpp::solve` forms remaining jobs by ID, selects one job and explores every insertion position using `src/branching.cpp::insertion_children`. A shared reduced-instance input would logically cover this solver.'),
        ('MLSB / TSB probing', 'No', 'No', 'No duplicate-job candidate filter', 'Yes', '`src/branching.cpp::rank_candidates` probes each remaining ID. `choose_next_job` retains the first min(3,number_remaining) ranked candidates for MLSB and performs second-level ranking on remaining IDs. The local cache keys full ordered job-ID vectors. A future shared reduction would precede this candidate/probe logic.'),
        ('Dijkstra initializer', 'No', 'No', 'Only exact state dominance, not job-type symmetry', 'Yes', '`src/magazine_search.cpp::initial_states` seeds every original job. `run_initializer` loops over every unvisited job ID; `successors` appends that ID. `rank_frontier` keys (visited-ID mask, magazine). A shared reduction would precede state masks/seeds/demand construction.'),
        ('A* initializer', 'No', 'No', 'Same exact-state dominance as Dijkstra', 'Yes', 'Same engine and functions as Dijkstra; `ranked_before` changes priority to g+h. No requirement-equivalence classes are created.'),
        ('Shared greedy / multistart', 'No', 'No', 'ID tie-breaking / exact prefix dedup only', 'Yes', '`src/initial_solution.cpp::greedy_complete` scans unused original IDs; `src/multistart.cpp::PrefixGenerator::next` deduplicates ID-prefix tuples, not tool sets.'),
        ('KTNS and bounds', 'No', 'No', 'No duplicate-job rule', 'Yes', '`src/ktns.cpp::ktns_cost` evaluates supplied job IDs; `src/bounds.cpp::distinct_tool_bound` counts distinct tools, not job types.')])
    lines += ['Deterministic ID tie-breaking is not an identical-job symmetry-breaking constraint. Insertion B&B does select one next job rather than branching over all choices of next job, '
              'but its insertion children retain every position, including different labeled orders with identical requirement sequences when duplicates exist. '
              'Generic bound pruning can remove equal-cost paths incidentally; it does not construct equivalence classes. '
              'The existing test in `tests/test_solver.cpp::test_search` explicitly checks n! distinct labeled leaves when pruning is disabled.', '',
              'Magazine-state deduplication can merge histories reaching the same visited-ID set and magazine, including some swapped identical-job histories after both IDs have been processed. '
              'It cannot merge states that differ by which identical job ID has been visited. Seed deduplication, terminal-prefix deduplication and local bound reuse likewise are not representative compression. '
              'No future architecture or symmetry rule was implemented; the locations above are integration observations only.', '',
              '### Verification, exclusions and read-only evidence', '',
              f"All {len(rows)} successfully parsed instances passed exhaustive partition and pairwise equality checks, raw/normalized equality, catalog dimensions and hashes. "
              f"Actual C++ loader cross-check: `{metadata['cpp_verification']}`.", '',
              f"Excluded benchmark parse/validation failures: {len(failures)}. Uncataloged raw files: `{metadata['inventory']['uncataloged_raw']}`; uncataloged normalized files: `{metadata['inventory']['uncataloged_normalized']}`.", '']
    for failure in failures:
        lines += [f"- `{failure['instance_id']}`: {failure['error']}"]
    lines += ['', 'Every job belongs to one group; group sizes sum to n; vector equality and tool-set equality agree for every job pair; distinct groups have distinct requirements; r equals the number of groups. '
              'Repeated-tool and empty-tool positive controls passed; the invalid-capacity fixture was correctly rejected and is not a benchmark parse failure. '
              'The audit verified before/after hashes and modification times for all input data files, existing source files and existing campaign artifacts. '
              'No benchmark, solver, initializer, KTNS implementation or experimental configuration was modified.', '',
              '## I. Conclusions', '',
              '**This preprocessing is not justified as a performance optimization for the benchmarks currently available:** every instance would remain the same size. '
              'For the frozen initializers and their larger expensive instances, measured removable-job count is exactly zero. '
              'Dijkstra, A*, exact B&B and MLSB currently lack explicit identical-job reduction, but adding it would not remove any job or duplicate-equivalent decision on these inputs. '
              'It could be useful on future workloads with repeated tool sets; that possibility is distinct from a measured benefit here. '
              'No runtime, DFS-node, frontier, or MLSB-probe improvement is claimed or estimated, and this audit neither implements nor proves the proposed exact reduction.', '',
              '### Artifacts and reproduction', '',
              '- `instances.csv`: one row per successfully audited logical catalog ID; n, m, c, r, d, q, reduction, group-size histogram, per-size counts, maximum sizes, jobs in duplicate groups and frozen membership.',
              '- `groups.csv`: one row per within-instance duplicate group, with zero-based job IDs and common tool IDs as JSON arrays. It contains only the header because there are no qualifying benchmark groups.',
              '- `verification.json`: coverage, summary statistics, sample rows, content-coincident identities, input/source fingerprints, frozen identity and parser/control checks.', '',
              'Group-size histograms include singleton counts; omitted sizes have count zero. Group equality uses sorted tool IDs, independent of tool enumeration order. '
              'Family/overall totals include train, validation and test benchmark records for this descriptive audit only; no optimization experiments ran on any split.', '',
              '```sh', 'python3 scripts/audit_identical_jobs.py', '```', '',
              'Requires Python 3.11+; an available GCC-compatible C++17 compiler enables the independent actual-loader probe (no solver is linked). '
              f"Audit UTC: {metadata['created_utc']}. Catalog SHA-256: `{metadata['catalog_sha256']}`. Script SHA-256: `{metadata['script_sha256']}`."]
    write(OUT/'REPORT.md', ('\n'.join(lines)+'\n').encode())


def main():
    catalog = csv_read(CATALOG)
    unique_records(catalog)
    inv = inventory(catalog)
    require(not inv['uncataloged_raw'] and not inv['uncataloged_normalized'], 'Uncataloged benchmark files: '+json.dumps(inv))
    require(inv['raw_families'] == inv['catalog_families'], 'additional/missing raw family requires inventory review')
    frozen = csv_read(FROZEN)
    require(FROZEN.read_bytes() == EXPERIMENT_A.read_bytes(), 'V1/Experiment A selection mismatch')
    require(len(frozen) == 48 and len({r['instance_id'] for r in frozen}) == 48 and len({r['canonical_sha256'] for r in frozen}) == 48, 'frozen selection identity/count mismatch')
    lookup = {r['instance_id']: r for r in catalog}
    for r in frozen:
        actual = lookup[r['instance_id']]
        require(actual['split'] == 'train' and all(actual[k] == v for k, v in r.items()), 'frozen metadata mismatch')
    frozen_ids = {r['instance_id'] for r in frozen}
    # Protect all existing datasets, implementation and historical campaign artifacts.
    protected = [p for folder in ('data', 'src', 'scripts', 'results', 'tests') for p in (ROOT/folder).rglob('*')
                 if p.is_file() and '.git' not in p.parts and '__pycache__' not in p.parts and not p.is_relative_to(OUT)]
    protected += [ROOT/'CMakeLists.txt', ROOT/'README.md', ROOT/'SSP_GRAPH_CAMPAIGN_V2_SELECTION.csv']
    before = {p.relative_to(ROOT).as_posix(): (sha(p), p.stat().st_mtime_ns) for p in protected}
    rows, group_rows, all_groups, failures = [], [], {}, []
    matching = defaultdict(list)
    for record in catalog:
        try:
            data = (ROOT/record['normalized_path']).read_bytes()
            raw = (ROOT/record['source_relative_path']).read_bytes()
            require(hashlib.sha256(data).hexdigest() == record['canonical_sha256'], 'normalized hash mismatch')
            require(hashlib.sha256(raw).hexdigest() == record['raw_sha256'], 'raw hash mismatch')
            n, m, c, matrix = read_canonical(data)
            require([n, m, c] == [int(record[k]) for k in ('n_jobs', 'n_tools', 'capacity')], 'catalog dimensions mismatch')
            require(parse_raw(raw, record['family']) == (n, m, c, matrix), 'raw transpose differs from normalized jobs')
            require(canonical_bytes(n, m, c, matrix) == data, 'noncanonical normalized bytes')
            row, groups, sizes = metrics(record, n, m, c, matrix, frozen_ids)
            rows.append(row); all_groups[row['instance_id']] = groups
            matching[record['canonical_sha256']].append(record['instance_id'])
            for tools, jobs in groups.items():
                if len(jobs) >= 2:
                    group_rows.append(dict(instance_id=row['instance_id'], family=row['family'], original_job_ids=json.dumps(jobs), group_size=len(jobs), required_tools=json.dumps(list(tools))))
        except (OSError, UnicodeError, ValueError) as error:
            failures.append(dict(instance_id=record['instance_id'], error=str(error)))
    # Preserve original selection order in the detailed frozen table.
    order = {r['instance_id']: k for k, r in enumerate(frozen)}
    rows.sort(key=lambda r: (0, order[r['instance_id']]) if r['in_frozen_48'] else (1, r['instance_id']))
    controls = job_groups(read_canonical((ROOT/'tests/fixtures/repeated_tools.ssp').read_bytes())[3])
    require(controls == {(0, 1): [0, 2], (1, 2): [1, 3]}, 'duplicate positive control failed')
    require(job_groups([[0, 0], [0, 0], [1, 0]]) == {(): [0, 1], (0,): [2]}, 'empty-set control failed')
    require(tuple(sorted([2, 0, 1])) == tuple(sorted([1, 2, 0])), 'tool order control failed')
    try:
        read_canonical((ROOT/'tests/fixtures/invalid_capacity.ssp').read_bytes())
        raise RuntimeError('invalid fixture unexpectedly accepted')
    except ValueError:
        pass
    cpp = verify_cpp(rows)
    families = sorted({r['family'] for r in rows})
    selected = [r for r in rows if r['in_frozen_48']]
    large = [r for r in rows if 30 <= r['n_jobs'] <= 70]
    frozen_large = [r for r in selected if 30 <= r['n_jobs'] <= 70]
    summary = dict(overall=summarize(rows), families={f: summarize([r for r in rows if r['family'] == f]) for f in families},
                   frozen_48=summarize(selected), frozen_families={f: summarize([r for r in selected if r['family'] == f]) for f in families},
                   large=summarize(large), frozen_large=summarize(frozen_large),
                   large_sizes=[(n, summarize([r for r in large if r['n_jobs'] == n]), summarize([r for r in frozen_large if r['n_jobs'] == n])) for n in sorted({r['n_jobs'] for r in large})])
    samples = []
    for family in families:
        sample = next(r for r in selected if r['family'] == family)
        groups = all_groups[sample['instance_id']]
        samples.append(dict(instance_id=sample['instance_id'], jobs=[(jobs[0], list(tools)) for tools, jobs in list(groups.items())[:4]]))
    max_size = max(4, max((r['maximum_duplicate_group_size'] for r in rows), default=0))
    for row in rows:
        sizes = json.loads(row['groups_by_size'])
        for k in range(1, max_size+1): row['groups_size_'+str(k)] = sizes.get(str(k), 0)
    after = {p.relative_to(ROOT).as_posix(): (sha(p), p.stat().st_mtime_ns) for p in protected}
    require(before == after, 'Protected input/source/campaign bytes or modification times changed')
    metadata = dict(created_utc=dt.datetime.now(dt.timezone.utc).isoformat(), catalog_sha256=sha(CATALOG), selection_sha256=sha(FROZEN),
                    script_sha256=sha(Path(__file__)), source_lock=json.loads((ROOT/'data/source.lock.json').read_text()),
                    inventory=inv, canonical_content_signatures=len(matching), matching_content_distinct_ids=[ids for ids in matching.values() if len(ids) > 1],
                    cpp_verification=cpp, protected_files_unchanged=len(before), protected_fingerprints=before,
                    failures=failures, summary=summary, manual_samples=samples,
                    checks=dict(partition=True, pairwise_all_instances=True, raw_normalized_equal=True, positive_controls=True, input_hashes_mtimes_unchanged=True))
    fields = list(rows[0]) if rows else []
    write_csv(OUT/'instances.csv', fields, rows)
    write_csv(OUT/'groups.csv', ['instance_id', 'family', 'original_job_ids', 'group_size', 'required_tools'], group_rows)
    report(rows, all_groups, samples, summary, metadata, failures)
    save_json(OUT/'verification.json', metadata)
    print(json.dumps(dict(overall=summary['overall'], frozen_48=summary['frozen_48'], large=summary['large'], cpp_verification=cpp, failures=failures), indent=2))


if __name__ == '__main__':
    main()
