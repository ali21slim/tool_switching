"""Fixed sequential 48 x 4 initializer-only campaign; standard library only."""
from collections import Counter, defaultdict
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import shutil
import statistics as stats
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/initializer_campaign_v1'
METHODS = ('baseline', 'dijkstra', 'astar', 'hybrid')
SETTINGS = dict(max_expansions=3000, frontier_cap=256, eviction_limit=3,
                hybrid_warmup_expansions=500, greedy_completion_stride=100, depth_milestone=5)
WATCHDOG = 120
SELECTION_CSV = '''instance_id,family,n_jobs,n_tools,capacity,normalized_path,canonical_sha256
Yanasse__Tabela1__L28-2,Yanasse,8,25,5,data/normalized/Yanasse/Tabela1/L28-2.ssp,1faf28bf8b713552997c858a81ce60964e15a6acd144c9d87d836e2a905252f3
Yanasse__Tabela1__L31-2,Yanasse,8,25,20,data/normalized/Yanasse/Tabela1/L31-2.ssp,1c48d4143af3686f5d126fe139523c65bd53ffdfc210fafd8ccaa92d65840458
Yanasse__Tabela2__L30-5,Yanasse,9,25,5,data/normalized/Yanasse/Tabela2/L30-5.ssp,ccdaa3169313688d06e8cb710975494f2ce1a4ba3ee36148431b897347bf727a
Yanasse__Tabela2__L33-2,Yanasse,9,25,20,data/normalized/Yanasse/Tabela2/L33-2.ssp,3fd953a573a25e064a80fba788a92ed51927fd7585790122e88880dc747bd285
Yanasse__Tabela5__L1-2,Yanasse,10,10,4,data/normalized/Yanasse/Tabela5/L1-2.ssp,eeedef0fca2baf5c6e0139ba5ce6a19c8d2b7698b9cfeff958d38f353afa5306
Yanasse__Tabela5__L4-6,Yanasse,10,10,7,data/normalized/Yanasse/Tabela5/L4-6.ssp,a92786c4c88b7156ce82aa2d403058420d32116f1bb628220335b0678635fd44
Yanasse__Tabela3__L15-3,Yanasse,15,25,5,data/normalized/Yanasse/Tabela3/L15-3.ssp,5a3176af23295fd96f045ef6ddb6841b57f30338210c6188798ac11231a528d5
Yanasse__Tabela3__L25-10,Yanasse,15,25,20,data/normalized/Yanasse/Tabela3/L25-10.ssp,668d795e014922d75d1aabe430db08fb7664479545779481f3a02422ddd7946f
Yanasse__Tabela4__L9-1,Yanasse,20,25,5,data/normalized/Yanasse/Tabela4/L9-1.ssp,637dbca1d1cb9a1c50133650a91a76d06d3f3d749432694bdf8023139e7d852d
Yanasse__Tabela4__L15-5,Yanasse,20,25,20,data/normalized/Yanasse/Tabela4/L15-5.ssp,3345980e125d844d1be88c276aca344c120ebe54e088d1e9d8d9e1373cb8e4de
Yanasse__Tabela4__L22-4,Yanasse,25,25,10,data/normalized/Yanasse/Tabela4/L22-4.ssp,f2bf90c92fda01983c2658aef8ab354a57bd4889d477d847e7e32355a6c83fbe
Yanasse__Tabela4__L24-4,Yanasse,25,25,20,data/normalized/Yanasse/Tabela4/L24-4.ssp,fb5da300df2f3e9fd478183fd87359d676a8c66eba5d5804b99063e708efa45d
Crama__Tabela1__s1n009,Crama,10,10,4,data/normalized/Crama/Tabela1/s1n009.ssp,497e39ae8316f5b7287c5f5ff25a7057c0c89a36c32af4c885710cba07efedcc
Crama__Tabela4__s1n001,Crama,10,10,7,data/normalized/Crama/Tabela4/s1n001.ssp,8bc987a2ae651588fe9c329aab49407fa8f23aea261bc6fdb9ae0cd37951e003
Crama__Tabela3__s1n009,Crama,10,10,6,data/normalized/Crama/Tabela3/s1n009.ssp,8156e3d2109a8f9af422f0cf28dd5be180031a436d34e460f2997e1e7771a345
Crama__Tabela1__s1n006,Crama,10,10,4,data/normalized/Crama/Tabela1/s1n006.ssp,6632069f55a3815cb33d3bdadec917c464a3f560b052214eb80c32e1312ae657
Crama__Tabela1__s2n010,Crama,15,20,6,data/normalized/Crama/Tabela1/s2n010.ssp,07b0e812a2298656bfa2b405f15f7588022e4d7fb1eb865b1e6a2cb9a88f86c4
Crama__Tabela4__s2n010,Crama,15,20,12,data/normalized/Crama/Tabela4/s2n010.ssp,24f0f774501ea7ec401d64ab0612e04bc6582d8a6d77b170a90b63d4476d9e2d
Crama__Tabela3__s2n010,Crama,15,20,10,data/normalized/Crama/Tabela3/s2n010.ssp,48d4fa38f175338120dd11dcf3ced116d72f6345956c46aa65cdf8bc98feee71
Crama__Tabela2__s2n008,Crama,15,20,8,data/normalized/Crama/Tabela2/s2n008.ssp,7cda53195f396922d7aa723b633855ae6b00dd352bf5fd938b7a26ff9db2ed6a
Crama__Tabela1__s3n006,Crama,30,40,15,data/normalized/Crama/Tabela1/s3n006.ssp,2c3d88a75268e64fa537580a010abacde90c3224fa38f2d7e733be8bbd569041
Crama__Tabela4__s3n003,Crama,30,40,25,data/normalized/Crama/Tabela4/s3n003.ssp,900a5dca23137e845858874daf8002e898c1ab8e4a01c30227e9cee027ceea32
Crama__Tabela1__s4n009,Crama,40,60,20,data/normalized/Crama/Tabela1/s4n009.ssp,d88654fc22a144daaa35fbbee40f14a245bce1c0872652030a868ce04732edbb
Crama__Tabela4__s4n009,Crama,40,60,30,data/normalized/Crama/Tabela4/s4n009.ssp,1037b17f6ab383efc0534a648200081c3555af275f6d3b1ece9239e0f68927eb
Catanzaro__Tabela1__datA7,Catanzaro,10,10,4,data/normalized/Catanzaro/Tabela1/datA7.ssp,e2d0492bb038184408cda1d264c59abedfdc8e5be55fdd779a31ea53697d856c
Catanzaro__Tabela4__datA2,Catanzaro,10,10,7,data/normalized/Catanzaro/Tabela4/datA2.ssp,b3424051775dca7f24800aa4e703e24a705d0777e0fd1e2da199fee9da9bc1f6
Catanzaro__Tabela1__datA8,Catanzaro,10,10,4,data/normalized/Catanzaro/Tabela1/datA8.ssp,61df81ddf7c3e7400c145445bc384bb833a31b49f270a4c05dd76fbd52515cfa
Catanzaro__Tabela1__datA9,Catanzaro,10,10,4,data/normalized/Catanzaro/Tabela1/datA9.ssp,b102df4dfc46003060f5b741fdb80a4fbdcfceb6076c962e5acb03f02a2e9ac4
Catanzaro__Tabela1__datB7,Catanzaro,15,20,6,data/normalized/Catanzaro/Tabela1/datB7.ssp,545066812f0b38a8ed4fae70df60f023efcbcbb1fa182d1d5022fc695d138b5b
Catanzaro__Tabela4__datB4,Catanzaro,15,20,12,data/normalized/Catanzaro/Tabela4/datB4.ssp,b3ef1bcb6cac6a6158298fe1b8869a47afc4bee1ebf7f110fa9e25279de2cd51
Catanzaro__Tabela3__datB7,Catanzaro,15,20,10,data/normalized/Catanzaro/Tabela3/datB7.ssp,64c6d09844504e708be2914e11716c499899512e372f10d05496eddc16aa1444
Catanzaro__Tabela1__datB2,Catanzaro,15,20,6,data/normalized/Catanzaro/Tabela1/datB2.ssp,a5d0d5fdaf74df9bd270310809ff5c487c742eafa7b30b462a52f13f332a853f
Catanzaro__Tabela1__datC10,Catanzaro,30,40,15,data/normalized/Catanzaro/Tabela1/datC10.ssp,34f47e9b58e99ca6e5fdf45892ebc72fc8cc2e2cffd1f61f2a1b5a716b815d20
Catanzaro__Tabela4__datC5,Catanzaro,30,40,25,data/normalized/Catanzaro/Tabela4/datC5.ssp,4eb2c2b09d96eaa1d57fb33931fbecfd04da5b3dedb950cae056c37b5763d444
Catanzaro__Tabela1__datD2,Catanzaro,40,60,20,data/normalized/Catanzaro/Tabela1/datD2.ssp,67f4f2d0125a8607f27437230e6c1a32f59fd327a894191a45877f0b081c4bb7
Catanzaro__Tabela4__datD7,Catanzaro,40,60,30,data/normalized/Catanzaro/Tabela4/datD7.ssp,47fd1a61d1fd4bf8f7b19a528995b866c7bb755fa6837a51336046c94fa8d16f
Mecler__Tabela1__F1001,Mecler,50,75,25,data/normalized/Mecler/Tabela1/F1001.ssp,1ea62ef83ba02558b81f00b4dd6ec11660ae20fd1a425e27daa5130879d8bdf0
Mecler__Tabela4__F1001,Mecler,50,75,40,data/normalized/Mecler/Tabela4/F1001.ssp,eb4dafa640a100714a59f08382ccca1bb68c66abcfb9f2a7b28f1a40be19316b
Mecler__Tabela3__F1001,Mecler,50,75,35,data/normalized/Mecler/Tabela3/F1001.ssp,cfe0d959c6b94757fefbdf88d0caa90643062e569b052fa8dc3e02a5a692d020
Mecler__Tabela1__F1003,Mecler,50,75,25,data/normalized/Mecler/Tabela1/F1003.ssp,2d84cfcce41ff39719115ff7fb7cbc7473d9b74eb544b3587f757b3f505fa4a8
Mecler__Tabela1__F2004,Mecler,60,90,35,data/normalized/Mecler/Tabela1/F2004.ssp,6ac890ebb88a3b814e219b1d0103d221a76e3a7a11ef65727dd29a67aab02476
Mecler__Tabela4__F2004,Mecler,60,90,50,data/normalized/Mecler/Tabela4/F2004.ssp,3bc06d02c69a4421014f99c577da7b22d65fd97fe270d7e04ad00853ea812177
Mecler__Tabela3__F2004,Mecler,60,90,45,data/normalized/Mecler/Tabela3/F2004.ssp,25be2cc00992f01658381d38ebc3fc2254d44a549940012b92eaeb096078617c
Mecler__Tabela1__F2002,Mecler,60,90,35,data/normalized/Mecler/Tabela1/F2002.ssp,b3daf4ba761be52c58a514e1a05826100dbf0ec06655837a951b95ff873a03e5
Mecler__Tabela1__F3003,Mecler,70,105,40,data/normalized/Mecler/Tabela1/F3003.ssp,8388258d02c4ac4aebb9b02a7b7d9bb8aa6d41b9bd1e36df8777f2a02c10ec47
Mecler__Tabela4__F3005,Mecler,70,105,55,data/normalized/Mecler/Tabela4/F3005.ssp,ae29c7c0f6a9c855cca66b84d1051c7800550ca2dac755f5d5b27c88fc22a9bc
Mecler__Tabela2__F3002,Mecler,70,105,45,data/normalized/Mecler/Tabela2/F3002.ssp,aa12c79c4fd2e150dee11a1c303cd84691fc6212db1f08bcf79c94dd030a7304
Mecler__Tabela4__F3003,Mecler,70,105,55,data/normalized/Mecler/Tabela4/F3003.ssp,f14a330f6a41c82cc7e4cc5a37f37459ab16a9337d2a03cc43eaf8275ad2031c
'''
COUNTERS = ('expansions', 'popped_states', 'generated_successors', 'deduplicated_states',
            'discarded_frontier_states', 'maximum_frontier_size', 'goal_states_found',
            'anytime_greedy_completions', 'anytime_greedy_improvements', 'terminal_greedy_completions',
            'frontier_completion_candidates', 'maximum_popped_depth', 'zero_cost_successors')
TIMES = ('baseline_elapsed_ms', 'search_elapsed_ms', 'total_elapsed_ms', 'completion_elapsed_ms')
OBJECTIVES = ('baseline_U', 'method_raw_U', 'method_refined_U', 'returned_U', 'anytime_greedy_best_U')
PERMUTATIONS = ('baseline_permutation', 'returned_permutation', 'method_best_permutation')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('wb') as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporary, path)


def save(path, value):
    atomic(path, (json.dumps(value, indent=2, allow_nan=False) + '\n').encode())


def load_json(text):
    def invalid(token):
        raise ValueError('nonfinite JSON constant: ' + token)
    return json.loads(text, parse_constant=invalid)


def checked(command):
    command = list(map(str, command))
    print('Preparation: ' + subprocess.list2cmdline(command), flush=True)
    p = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    preparation.append(dict(command=command, exit_code=p.returncode, stdout=p.stdout, stderr=p.stderr))
    if p.returncode:
        print(p.stdout + p.stderr, flush=True)
        raise RuntimeError('preparation failed: ' + repr(command))


def selection():
    if not (ROOT / 'data/catalog.csv').is_file():
        raise RuntimeError('Data absent. Run: python scripts/fetch_benchmarks.py; python scripts/prepare_benchmarks.py')
    rows = list(csv.DictReader(io.StringIO(SELECTION_CSV)))
    with (ROOT / 'data/catalog.csv').open(encoding='utf-8', newline='') as stream:
        catalog = {r['instance_id']: r for r in csv.DictReader(stream)}
    if len(rows) != 48 or len({r['instance_id'] for r in rows}) != 48 or len({r['canonical_sha256'] for r in rows}) != 48:
        raise ValueError('selection must contain 48 unique IDs and canonical hashes')
    for row in rows:
        actual = catalog.get(row['instance_id'], {})
        if actual.get('split') != 'train' or any(actual.get(k) != v for k, v in row.items()):
            raise ValueError('catalog/selection mismatch: ' + row['instance_id'])
        path = ROOT / row['normalized_path']
        if not path.is_file():
            raise ValueError('Missing normalized input; run python scripts/prepare_benchmarks.py: ' + str(path))
        if digest(path) != row['canonical_sha256']:
            raise ValueError('normalized hash mismatch: ' + str(path))
        lines = path.read_text().splitlines()
        if lines[0] != 'SSP1' or list(map(int, lines[1].split())) != [int(row[k]) for k in ('n_jobs', 'n_tools', 'capacity')]:
            raise ValueError('normalized dimensions mismatch')
    previous = ROOT / 'results/branching_campaign_v1/selection.csv'
    if previous.exists():
        with previous.open(encoding='utf-8', newline='') as stream:
            old = {r['canonical_sha256'] for r in csv.DictReader(stream)}
        if old & {r['canonical_sha256'] for r in rows}:
            raise ValueError('selection overlaps first branching campaign')
    return rows


def prepare():
    if sys.version_info < (3, 11):
        raise RuntimeError('Python 3.11+ required')
    if not shutil.which('cmake'):
        raise RuntimeError('CMake missing from PATH; use README Windows PATH setup')
    checked([sys.executable, 'scripts/audit_benchmarks.py'])
    checked(['cmake', '-S', '.', '-B', 'build', '-DCMAKE_BUILD_TYPE=Release'])
    checked(['cmake', '--build', 'build', '--config', 'Release', '-j', '4'])
    checked(['ctest', '--test-dir', 'build', '-C', 'Release', '--output-on-failure'])
    checked([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_*.py'])
    for name in ('build/Release/ssp_initializer.exe', 'build/ssp_initializer.exe', 'build/Release/ssp_initializer', 'build/ssp_initializer'):
        if (ROOT / name).is_file():
            return ROOT / name
    raise RuntimeError('Release ssp_initializer not found')


def manifest(exe):
    source = [ROOT / 'CMakeLists.txt', ROOT / 'Codex_Magazine_Aware_Shortest_Path_Plan.md', ROOT / 'README.md',
              ROOT / 'SSP_GRAPH_CAMPAIGN_V2_SELECTION.csv']
    for directory, suffixes in [('src', ('.cpp', '.hpp')), ('scripts', ('.py',)), ('tests', ('.py', '.cpp', '.ssp'))]:
        source.extend(p for p in (ROOT / directory).rglob('*') if p.is_file() and p.suffix in suffixes)
    compiler_path = None
    for line in (ROOT / 'build/CMakeCache.txt').read_text().splitlines():
        if line.startswith('CMAKE_CXX_COMPILER:FILEPATH='):
            compiler_path = line.split('=', 1)[1]
    compiler = subprocess.run([compiler_path, '--version'], capture_output=True, text=True).stdout if compiler_path else 'unknown'
    identity = dict(campaign='initializer_campaign_v1', settings=SETTINGS, watchdog_seconds=WATCHDOG,
                    executable=exe.relative_to(ROOT).as_posix(), executable_sha256=digest(exe),
                    sources={p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(source)},
                    catalog_sha256=digest(ROOT / 'data/catalog.csv'),
                    selection_sha256=hashlib.sha256(SELECTION_CSV.encode()).hexdigest(),
                    source_lock=load_json((ROOT / 'data/source.lock.json').read_text()),
                    os=platform.platform(), cpu=platform.processor() or os.environ.get('PROCESSOR_IDENTIFIER', 'unknown'),
                    python=sys.version, compiler=compiler, compiler_path=compiler_path,
                    method_order=METHODS, sequential=True)
    # JSON canonicalization also normalizes tuples for comparison with saved JSON.
    identity = json.loads(json.dumps(identity))
    signature = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    target = OUT / 'manifest.json'
    if target.exists():
        old = load_json(target.read_text())
        if old['identity'] != identity or old['signature'] != signature:
            raise ValueError('provenance mismatch; existing campaign will not be overwritten')
        return old
    result = dict(identity=identity, signature=signature, created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),
                  preparation=preparation)
    save(target, result)
    return result


def integer(value):
    return type(value) is int and value >= 0


def validate(output, row, method, baseline=None):
    if not isinstance(output, dict) or output.get('status') != 'COMPLETED' or output.get('instance') != row['normalized_path'] or output.get('method') != method:
        raise ValueError('wrong output identity/status')
    for key in COUNTERS:
        if not integer(output.get(key)):
            raise ValueError('invalid counter ' + key)
    for key in TIMES:
        value = output.get(key)
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError('invalid time ' + key)
    emergency = output.get('used_emergency_fallback')
    if type(emergency) is not bool:
        raise ValueError('fallback must be boolean')
    for key in OBJECTIVES:
        if key not in output or (output[key] is None and key not in ('anytime_greedy_best_U', 'method_raw_U', 'method_refined_U')):
            raise ValueError('missing objective ' + key)
        if output[key] is not None and not integer(output[key]):
            raise ValueError('invalid objective ' + key)
    for key in PERMUTATIONS:
        p = output.get(key)
        if key == 'method_best_permutation' and emergency and p == []:
            continue
        if not isinstance(p, list) or any(type(j) is not int for j in p) or sorted(p) != list(range(int(row['n_jobs']))):
            raise ValueError('invalid permutation ' + key)
    if output['returned_U'] > output['baseline_U']:
        raise ValueError('fallback invariant violated')
    if emergency:
        if output['method_raw_U'] is not None or output['method_refined_U'] is not None or output['method_best_source'] != 'none':
            raise ValueError('invalid emergency candidate')
    elif output['method_refined_U'] is None or output['method_raw_U'] is None or output['method_refined_U'] > output['method_raw_U']:
        raise ValueError('invalid refinement')
    if output.get('method_best_source') not in ('goal', 'anytime', 'terminal', 'none'):
        raise ValueError('invalid source')
    if method != 'baseline' and not emergency and output['method_best_source'] == 'none':
        raise ValueError('missing method candidate source')
    use_method = not emergency and output['method_refined_U'] < output['baseline_U']
    expected_U = output['method_refined_U'] if use_method else output['baseline_U']
    expected_p = output['method_best_permutation'] if use_method else output['baseline_permutation']
    if output['returned_U'] != expected_U or output['returned_permutation'] != expected_p:
        raise ValueError('returned candidate selection inconsistent')
    if output['popped_states'] != output['expansions'] or output['expansions'] > SETTINGS['max_expansions'] or output['maximum_frontier_size'] > SETTINGS['frontier_cap']:
        raise ValueError('search budget invariant violated')
    if output['terminal_greedy_completions'] != output['frontier_completion_candidates'] or output['terminal_greedy_completions'] > 8:
        raise ValueError('terminal counter invariant')
    if output['anytime_greedy_completions'] > 1 + SETTINGS['max_expansions']//SETTINGS['greedy_completion_stride'] + int(row['n_jobs'])//5:
        raise ValueError('anytime completion budget')
    if output['anytime_greedy_improvements'] > output['anytime_greedy_completions'] or (output['anytime_greedy_best_U'] is None) != (output['anytime_greedy_completions'] == 0):
        raise ValueError('anytime counter consistency')
    if output['zero_cost_successors'] > output['generated_successors'] or output['goal_states_found'] > output['generated_successors'] + (2 if int(row['n_jobs']) == 1 else 0):
        raise ValueError('successor/goal counts inconsistent')
    if output['maximum_popped_depth'] >= int(row['n_jobs']):
        raise ValueError('goal was popped')
    if output['completion_elapsed_ms'] > output['search_elapsed_ms'] or output['baseline_elapsed_ms'] + output['search_elapsed_ms'] > output['total_elapsed_ms'] + .01:
        raise ValueError('time accounting invariant')
    expected_switch = SETTINGS['hybrid_warmup_expansions'] if method == 'hybrid' and output['expansions'] >= SETTINGS['hybrid_warmup_expansions'] else None
    if output.get('hybrid_switched_at_expansion') != expected_switch:
        raise ValueError('incorrect hybrid switch')
    if method == 'baseline':
        if output['method_best_source'] != 'none' or any(output[k] for k in COUNTERS) or output['search_elapsed_ms'] != 0 or output['completion_elapsed_ms'] != 0:
            raise ValueError('baseline performed search')
        if any(output[k] != output['baseline_U'] for k in ('method_raw_U', 'method_refined_U', 'returned_U')):
            raise ValueError('baseline objectives inconsistent')
    if baseline and (output['baseline_U'] != baseline['baseline_U'] or output['baseline_permutation'] != baseline['baseline_permutation']):
        raise ValueError('baseline differs between methods')


def command(exe, row, method):
    args = [str(exe), '--instance', row['normalized_path'], '--method', method]
    for k, v in SETTINGS.items():
        if k != 'depth_milestone':
            args += ['--' + k.replace('_', '-'), str(v)]
    return args


def run_one(exe, row, method, signature, baseline):
    path = OUT / 'runs' / (row['instance_id'] + '__' + method + '.json')
    args = command(exe, row, method)
    if path.exists():
        wrapper = load_json(path.read_text())
        if wrapper.get('signature') != signature or wrapper.get('instance') != row or wrapper.get('method') != method or wrapper.get('command') != args:
            raise ValueError('run provenance mismatch: ' + str(path))
        if wrapper['run_status'] == 'VALID':
            if wrapper['exit_code'] != 0 or load_json(wrapper['stdout']) != wrapper['output']:
                raise ValueError('saved wrapper inconsistent: ' + str(path))
            validate(wrapper['output'], row, method, baseline)
        # Preserve failures/timeouts too: never silently retry a censored attempt.
        return wrapper, True
    wrapper = dict(signature=signature, instance=row, method=method, command=args,
                   started_utc=dt.datetime.now(dt.timezone.utc).isoformat(), exit_code=None,
                   stdout='', stderr='', output=None, failure=None, run_status='ERROR')
    start = time.perf_counter()
    try:
        p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=WATCHDOG)
        wrapper.update(exit_code=p.returncode, stdout=p.stdout, stderr=p.stderr)
        if p.returncode:
            raise ValueError('nonzero executable exit: ' + str(p.returncode))
        output = load_json(p.stdout)
        validate(output, row, method, baseline)
        wrapper.update(output=output, run_status='VALID')
    except subprocess.TimeoutExpired as error:
        def decoded(value):
            return value.decode(errors='replace') if isinstance(value, bytes) else value or ''
        wrapper.update(stdout=decoded(error.stdout), stderr=decoded(error.stderr), run_status='TIMEOUT', failure='120-second external watchdog')
    except (OSError, ValueError, TypeError, KeyError) as error:
        wrapper['failure'] = str(error)
    wrapper['wall_elapsed_ms'] = (time.perf_counter() - start) * 1000
    save(path, wrapper)
    return wrapper, False


def save_csv(wrappers):
    fields = ['instance_id', 'family', 'n_jobs', 'n_tools', 'capacity', 'method', 'run_status', *OBJECTIVES,
              *TIMES, *COUNTERS, 'method_best_source', 'hybrid_switched_at_expansion', 'used_emergency_fallback',
              'wall_elapsed_ms', 'exit_code', 'failure', 'raw_json']
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator='\n'); writer.writeheader()
    for w in wrappers:
        row = {k: w['instance'][k] for k in ('instance_id', 'family', 'n_jobs', 'n_tools', 'capacity')}
        row.update({k: w[k] for k in ('method', 'run_status', 'wall_elapsed_ms', 'exit_code', 'failure')})
        row['raw_json'] = 'runs/' + row['instance_id'] + '__' + w['method'] + '.json'
        if w['run_status'] == 'VALID':
            row.update({k: v for k, v in w['output'].items() if k in fields})
        writer.writerow(row)
    atomic(OUT / 'runs.csv', out.getvalue().encode())


def mean(values):
    return stats.mean(values) if values else 0


def median(values):
    return stats.median(values) if values else 0


def wtl(records, metric):
    d = [r['baseline_U'] - r[metric] for r in records if r[metric] is not None]
    return f'{sum(x > 0 for x in d)}/{sum(x == 0 for x in d)}/{sum(x < 0 for x in d)}'


def report(wrappers, info):
    valid = [w for w in wrappers if w['run_status'] == 'VALID']
    groups = {m: [w['output'] for w in valid if w['method'] == m] for m in METHODS}
    failures = [w for w in wrappers if w['run_status'] != 'VALID']
    lines = ['# Magazine-aware initializer campaign v1', '',
             f"Generated UTC: {dt.datetime.now(dt.timezone.utc).isoformat()}. Manifest signature: `{info['signature']}`.", '',
             '## Executive summary', '',
             f'{len(wrappers)}/192 intended invocations attempted; {len(valid)} valid; {len(failures)} failures/timeouts. '
             'One sequential run per configuration; timing confidence intervals are unavailable.', '']
    totals = {m: sum(r['returned_U'] for r in groups[m]) for m in METHODS if len(groups[m]) == 48}
    if totals:
        best = [m for m, value in totals.items() if value == min(totals.values())]
        fastest = min((m for m in totals), key=lambda m: mean([r['total_elapsed_ms'] for r in groups[m]]))
        lines += [f"Best aggregate returned upper bound: {', '.join(best)}; objective sums: `{totals}`. "
                  f"Fastest mean construction time: {fastest}. "
                  'The table below quantifies whether the additional computation buys smaller upper bounds.', '']
    lines += ['## Methodology', '',
              'States use byte masks for visited jobs and full magazines, plus order, insertion route cost g, and incremental remaining demand. '
              'Deduplication is on (visited, magazine), retaining lower g and then lexical order, within the current frontier batch. '
              'Initial loading is free. Each first job gets a frequency seed and, if distinct, a partner seed; partner ties use missing tools, larger requirements, then smaller job ID. '
              'Frequency filling uses remaining demand then tool ID. Transitions insert only missing required tools; removals are free. '
              'Up to three distinct eviction sets use least remaining frequency, largest IDs, and protection of the nearest remaining job. No combinations are enumerated.', '',
              'Dijkstra ranks by (g, -depth, order, magazine); A* by (g+h, -depth, g, order, magazine), with h counting unloaded tools still demanded. '
              'Hybrid uses Dijkstra for 500 non-goal expansions, then permanently reorders by g+h. All use 3000 expansions, frontier cap 256, and eviction limit 3. '
              'A deeper equal-g state wins in Dijkstra, but never precedes a strictly smaller-g state. Goals are evaluated when generated and never enqueued. '
              'Search does not prune using incumbents. Frontier truncation uses exactly the active ranking.', '',
              'Anytime greedy rollouts run before expansion 1, every 100th expansion, and the first pop at each depth multiple of 5; overlapping triggers run once. '
              'A rollout preserves the partial order and appends the smallest-ID KTNS-minimizing next job. At termination, independently choose the first four by f and first four by depth, '
              'then deduplicate by partial order, preserving selection order without replacement. Actual terminal counts may be below eight. '
              'User clarification overrides the original cost-tie permutation rule: the first method candidate and source survive ALL equal-cost discoveries. '
              'Refine the single best candidate with at most three original first-improving relocations, then compare with the untouched baseline; equal costs return baseline. '
              'Best-source labels refer to pre-refinement discovery. Goals use actual route costs only as a feasibility consistency check; all reported objectives use KTNS.', '',
              'These are heuristic upper bounds, not optimality proofs or certified approximation ratios. Sampled seeds/evictions and resource limits remove global search guarantees. '
              'No experimental instance was passed to the exact solver. Existing exact-solver tests and fixture smoke checks are verification only.', '',
              '## Quality comparison', '',
              'W/T/L means improved/tied/regressed relative to baseline. Raw and refined are before fallback. Percent improvement excludes zero baselines.', '',
              '| Method | Valid | Raw W/T/L | Refined W/T/L | Returned W/T/L | Mean/median returned gain | Gain range | Mean % gain (base>0) | Improve fraction | Base=0 |',
              '|---|---:|---|---|---|---|---|---:|---:|---:|']
    for m, records in groups.items():
        gains = [r['baseline_U'] - r['returned_U'] for r in records]
        percent = [100 * (r['baseline_U'] - r['returned_U']) / r['baseline_U'] for r in records if r['baseline_U'] > 0]
        lines += [f"| {m} | {len(records)} | {wtl(records, 'method_raw_U')} | {wtl(records, 'method_refined_U')} | {wtl(records, 'returned_U')} | "
                  f"{mean(gains):.3f}/{median(gains):.3f} | {min(gains,default=0)}â€“{max(gains,default=0)} | {mean(percent):.3f} | "
                  f"{sum(g > 0 for g in gains)}/{len(gains)} | {sum(r['baseline_U']==0 for r in records)} |"]
    lines += ['', '| Method | Stage | Mean absolute gain | Median absolute gain | Mean % gain (base>0) |', '|---|---|---:|---:|---:|']
    for m in METHODS[1:]:
        for metric in ('method_raw_U', 'method_refined_U', 'returned_U'):
            records = [r for r in groups[m] if r[metric] is not None]
            gains = [r['baseline_U'] - r[metric] for r in records]
            percentages = [100 * (r['baseline_U'] - r[metric])/r['baseline_U'] for r in records if r['baseline_U']]
            lines += [f'| {m} | {metric} | {mean(gains):.3f} | {median(gains):.3f} | {mean(percentages):.3f} |']
    lines += ['', '## Time cost', '', 'Milliseconds; each cell is mean / median / minimumâ€“maximum. Search includes graph work, goal KTNS evaluations, rollout work, and refinement. Completion is the subset spent in anytime/terminal rollouts.', '',
              '| Method | Baseline ms | Incremental search ms | Total ms | Completion ms |', '|---|---|---|---|---|']
    for m, records in groups.items():
        cells = []
        for key in TIMES:
            values = [r[key] for r in records]
            cells.append(f'{mean(values):.3f} / {median(values):.3f} / {min(values,default=0):.3f}â€“{max(values,default=0):.3f}')
        lines += ['| ' + m + ' | ' + ' | '.join(cells) + ' |']
    lines += ['', '## Search behavior and discovery attribution', '',
              '| Method | Expansions sum (range) | Goals | Anytime count / strict improvements | Anytime best U range | Terminal count (range) | Discarded | Deduplicated | Max frontier | Max popped depth range | Zero-cost successors | Switches | Emergency |',
              '|---|---|---:|---|---|---|---:|---:|---:|---|---:|---:|---:|']
    for m in METHODS[1:]:
        rr = groups[m]
        def total(k): return sum(r[k] for r in rr)
        def span(k):
            vv = [r[k] for r in rr if r[k] is not None]
            return f'{min(vv,default=0)}â€“{max(vv,default=0)}'
        lines += [f"| {m} | {total('expansions')} ({span('expansions')}) | {total('goal_states_found')} | {total('anytime_greedy_completions')} / {total('anytime_greedy_improvements')} | "
                  f"{span('anytime_greedy_best_U')} | {total('terminal_greedy_completions')} ({span('terminal_greedy_completions')}) | {total('discarded_frontier_states')} | "
                  f"{total('deduplicated_states')} | {max((r['maximum_frontier_size'] for r in rr),default=0)} | {span('maximum_popped_depth')} | {total('zero_cost_successors')} | "
                  f"{sum(r['hybrid_switched_at_expansion'] is not None for r in rr)} | {sum(r['used_emergency_fallback'] for r in rr)} |"]
    lines += ['', '| Method | Best raw source counts | Raw wins by source | Refined by relocation | Baseline selected (including ties) |', '|---|---|---|---:|---:|']
    for m in METHODS[1:]:
        rr = groups[m]
        sources = dict(Counter(r['method_best_source'] for r in rr))
        wins = dict(Counter(r['method_best_source'] for r in rr if r['method_raw_U'] is not None and r['method_raw_U'] < r['baseline_U']))
        lines += [f"| {m} | {sources} | {wins} | {sum(r['method_refined_U'] is not None and r['method_refined_U'] < r['method_raw_U'] for r in rr)} | "
                  f"{sum(r['method_refined_U'] is None or r['method_refined_U'] >= r['baseline_U'] for r in rr)} |"]
    lines += ['', 'Dijkstra depth and zero-cost-successor counts show how far the specified deeper-first tie order progressed. '
              'There is no alternate tie-order control in this campaign, so these observations cannot establish a causal improvement from that rule. '
              'Source counts above distinguish actual search goals from early greedy and terminal completions; relocations are counted separately. '
              'Frontier expansions are not PI-B&B DFS nodes.', '', '## Family and job-size summaries', '',
              'Each cell summarizes returned upper bounds on valid runs only. Small subsets do not support broad family rankings. Capacity is c/m, not c/n.', '',
              '| Group | Method | Count | Wins/ties/losses | Mean gain | Mean total ms |', '|---|---|---:|---|---:|---:|']
    for group_key in ('family', 'n_jobs'):
        labels = sorted({w['instance'][group_key] for w in wrappers}, key=lambda x: int(x) if group_key == 'n_jobs' else x)
        for label in labels:
            for m in METHODS:
                rr = [w['output'] for w in valid if w['method'] == m and w['instance'][group_key] == label]
                lines += [f"| {group_key}={label} | {m} | {len(rr)} | {wtl(rr,'returned_U')} | "
                          f"{mean([r['baseline_U']-r['returned_U'] for r in rr]):.3f} | {mean([r['total_elapsed_ms'] for r in rr]):.3f} |"]
    lines += ['', '## All 192 attempts', '',
              '| Instance | Method | n/m/c | Status | Base | Raw | Refined | Returned | Total/search/completion ms | Expansions | Goals | Anytime | Terminal | Best source | Raw JSON |',
              '|---|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|']
    for w in wrappers:
        row = w['instance']; r = w['output'] if w['run_status'] == 'VALID' else {}
        def get(k): return r.get(k, 'â€”')
        times = '/'.join(f'{r[k]:.3f}' for k in ('total_elapsed_ms','search_elapsed_ms','completion_elapsed_ms')) if r else 'â€”'
        raw = f"runs/{row['instance_id']}__{w['method']}.json"
        lines += [f"| {row['instance_id']} | {w['method']} | {row['n_jobs']}/{row['n_tools']}/{row['capacity']} | {w['run_status']} | {get('baseline_U')} | "
                  f"{get('method_raw_U')} | {get('method_refined_U')} | {get('returned_U')} | {times} | {get('expansions')} | {get('goal_states_found')} | "
                  f"{get('anytime_greedy_completions')} | {get('terminal_greedy_completions')} | {get('method_best_source')} | [JSON]({raw}) |"]
    lines += ['', '## Named examples and policy differences', '']
    wins = [w for w in valid if w['method'] != 'baseline' and w['output']['returned_U'] < w['output']['baseline_U']]
    ties = [w for w in valid if w['method'] != 'baseline' and w['output']['returned_U'] == w['output']['baseline_U']]
    def examples(candidates, count, title):
        seen = set(); chosen = []
        for w in candidates:
            name = w['instance']['instance_id']
            if name not in seen:
                chosen.append(w); seen.add(name)
            if len(chosen) == count: break
        lines.extend([f'### {title}', ''])
        for w in chosen:
            r = w['output']
            lines.extend([f"**{w['instance']['instance_id']} / {w['method']}**: baseline KTNS {r['baseline_U']}, raw {r['method_raw_U']}, refined {r['method_refined_U']}, returned {r['returned_U']}; source {r['method_best_source']}.", '',
                          f"Baseline order: `{r['baseline_permutation']}`.", '',
                          f"Refined method order (KTNS {r['method_refined_U']}): `{r['method_best_permutation']}`.", '',
                          f"Returned order (KTNS {r['returned_U']}): `{r['returned_permutation']}`.", ''])
        if not chosen: lines.extend(['No qualifying cases.', ''])
    examples(sorted(wins, key=lambda w: w['output']['returned_U']-w['output']['baseline_U']), 2, 'Incumbent improvements')
    examples(ties, 2, 'Ties / no returned improvement')
    by_id = defaultdict(dict)
    for w in valid: by_id[w['instance']['instance_id']][w['method']] = w
    differences = []
    for name, methods in by_id.items():
        if 'dijkstra' not in methods: continue
        d = methods['dijkstra']['output']
        for m in ('astar', 'hybrid'):
            if m not in methods: continue
            r = methods[m]['output']
            if (r['method_raw_U'],r['method_refined_U'],r['returned_U']) != (d['method_raw_U'],d['method_refined_U'],d['returned_U']):
                differences.append((name,m,d,r))
    lines += [f'### All objective differences from Dijkstra ({len(differences)} instance/method pairs)', '',
              '| Instance | Method | Dijkstra raw/refined/returned | Other raw/refined/returned |', '|---|---|---|---|']
    for name,m,d,r in differences:
        lines += [f"| {name} | {m} | {d['method_raw_U']}/{d['method_refined_U']}/{d['returned_U']} | {r['method_raw_U']}/{r['method_refined_U']}/{r['returned_U']} |"]
    examples([by_id[name][m] for name,m,_,_ in differences], 2, 'Exact orders for policy differences')
    lines += ['## Failures and large instances', '']
    large = [w for w in wrappers if int(w['instance']['n_jobs']) >= 50]
    lines += [f"Mecler n=50â€“70: {len(large)} attempts, {sum(w['run_status']=='VALID' for w in large)} valid. External watchdog timeouts: {sum(w['run_status']=='TIMEOUT' for w in wrappers)}.", '']
    for w in failures: lines += [f"- {w['instance']['instance_id']} / {w['method']}: {w['run_status']}: {w['failure']}"]
    if not failures: lines += ['No failures or censored runs.']
    lines += ['', '## Conclusion and next steps', '']
    if totals:
        improved = [m for m in METHODS[1:] if m in totals and totals[m] < totals.get('baseline', -1)]
        if improved:
            choice = min(improved, key=lambda m: (totals[m], mean([r['total_elapsed_ms'] for r in groups[m]])))
            lines += [f'{choice} is the first candidate worth testing in the exact solver later, based on aggregate returned quality with mean time as a tie-break. '
                      'The quality/time tables quantify its added initialization cost. A smaller upper bound does not establish a reduction in full B&B runtime.']
        else:
            lines += ['The measured searches did not improve aggregate returned quality; retain the baseline for now.']
    lines += ['', 'No exact benchmark solver, TSB/MLSB campaign, model training, or optimal-objective computation was run.', '',
              '## Reproduction and artifacts', '',
              f"Executable: `{info['identity']['executable']}`; SHA-256 `{info['identity']['executable_sha256']}`. Compiler: `{info['identity']['compiler'].splitlines()[0]}`.", '',
              f"OS: `{info['identity']['os']}`. CPU: `{info['identity']['cpu']}`. Python: `{info['identity']['python']}`.", '',
              f"Source catalog SHA-256: `{info['identity']['catalog_sha256']}`. Literal selection SHA-256: `{info['identity']['selection_sha256']}`. "
              'All 48 literal training instances are verified against catalog metadata and normalized bytes; no replacements or tuning.', '',
              f"Settings: `{SETTINGS}`. External watchdog: 120 seconds; methods run in baseline/dijkstra/astar/hybrid order for each instance, one process at a time.", '',
              'Portable shell (Python 3.11+, CMake and C++17 compiler on PATH):', '', '```sh',
              'python3 scripts/run_initializer_campaign.py', '```', '', 'PowerShell on this workstation:', '', '```powershell',
              "$env:Path = 'C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\Common7\\IDE\\CommonExtensions\\Microsoft\\CMake\\CMake\\bin;C:\\msys64\\ucrt64\\bin;' + $env:Path",
              "$sspPython = 'C:\\Users\\aliab\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\python\\python.exe'",
              '& $sspPython scripts/run_initializer_campaign.py', '```', '',
              'The runner audits data, configures/builds Release, and runs CTest and Python unittest before measurement. '
              'Preparation commands and their captured output are in manifest.json. The initial Windows configuration used the existing MinGW Makefiles build tree; '
              'a fresh Windows build may need `cmake -S . -B build -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release` first.', '',
              '`selection.csv` preserves the literal subset order. `runs/<instance_id>__<method>.json` contains command, stdout/stderr, exit code, wall time, validated output, and failures. '
              '`runs.csv` contains all attempted runs. `manifest.json` pins executable, source/tests/scripts, catalog, settings, environment, and provenance. '
              'The same command resumes matching existing results without overwriting valid runs or retrying recorded failures; provenance mismatch fails. '
              'No source edits are permitted after measurement begins. All KTNS checks use the existing C++ evaluator; Python independently checks permutations, fields, counters, and cross-method baselines.']
    atomic(OUT / 'REPORT.md', ('\n'.join(lines)+'\n').encode())


preparation = []


def main():
    rows = selection()
    exe = prepare()
    info = manifest(exe)
    selection_path = OUT / 'selection.csv'
    if selection_path.exists() and selection_path.read_bytes() != SELECTION_CSV.encode():
        raise ValueError('saved selection differs from literal specification')
    if not selection_path.exists(): atomic(selection_path, SELECTION_CSV.encode())
    wrappers = []
    for row in rows:
        baseline = None
        for method in METHODS:
            w, skipped = run_one(exe, row, method, info['signature'], baseline)
            wrappers.append(w)
            if method == 'baseline' and w['run_status'] == 'VALID': baseline = w['output']
            print(f"{len(wrappers)}/192 {row['instance_id']} {method}: {w['run_status']}" + (' (saved)' if skipped else ''), flush=True)
            save_csv(wrappers)
    report(wrappers, info)
    print('Saved: ' + str(OUT / 'REPORT.md'), flush=True)
    return 0 if all(w['run_status'] == 'VALID' for w in wrappers) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print('ERROR: ' + str(error), file=sys.stderr)
        sys.exit(1)
