"""PI-style automatic Release worker build; no native search during setup."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import time

import run_cbb as router
from paired_journal import atomic_json

ROOT = router.ROOT
targeted = router.targeted


def source_fingerprint():
    pe = ROOT.parent / 'PE-B&B'
    paths = [ROOT / 'CMakeLists.txt', router.PI / 'CMakeLists.txt', pe / 'CMakeLists.txt',
             *ROOT.joinpath('native').rglob('*'), *router.PI.joinpath('src').rglob('*'),
             *pe.joinpath('src').rglob('*')]
    return router.fingerprint({p.relative_to(ROOT.parent).as_posix(): targeted.a1.sha(p)
                               for p in sorted(paths) if p.is_file()})


def toolchain_fingerprint(cache):
    settings = {}
    for line in cache.read_text(encoding='utf-8', errors='replace').splitlines():
        key, sep, value = line.partition('=')
        name = key.split(':', 1)[0]
        if sep and name.startswith(('CMAKE_CXX_', 'CMAKE_EXE_LINKER_', 'CMAKE_GENERATOR',
                                    'CMAKE_TOOLCHAIN_FILE', 'CMAKE_BUILD_TYPE', 'CMAKE_COMMAND')):
            settings[name] = value
    for name in ('CMAKE_CXX_COMPILER', 'CMAKE_TOOLCHAIN_FILE', 'CMAKE_COMMAND'):
        file = Path(settings.get(name, ''))
        if file.is_file():
            settings[name + '_sha256'] = targeted.a1.sha(file)
    for config in sorted(cache.parent.glob('CMakeFiles/*/CMakeCXXCompiler.cmake')):
        settings[config.relative_to(cache.parent).as_posix()] = targeted.a1.sha(config)
    settings['environment'] = {name: os.environ.get(name) for name in
                               ('CXX', 'CXXFLAGS', 'LDFLAGS', 'CMAKE_GENERATOR', 'CMAKE_TOOLCHAIN_FILE')}
    return router.fingerprint(settings)


def release_cache(worker):
    for parent in (worker.parent, worker.parent.parent):
        cache = parent / 'CMakeCache.txt'
        if not cache.is_file():
            continue
        lines = dict(line.split('=', 1) for line in cache.read_text(errors='replace').splitlines()
                     if '=' in line and not line.startswith(('//', '#')))
        if lines.get('CMAKE_BUILD_TYPE:STRING', '').lower() == 'release':
            # Multi-config builds ignore CMAKE_BUILD_TYPE; require the Release directory.
            if not lines.get('CMAKE_CONFIGURATION_TYPES:STRING') or worker.parent.name.lower() == 'release':
                return cache
        if ('Release' in lines.get('CMAKE_CONFIGURATION_TYPES:STRING', '').split(';')
                and worker.parent.name.lower() == 'release'):
            return cache
    raise ValueError('Router worker is not a verifiable CMake Release executable; use the automatic builder.')


def provenance(worker):
    release_cache(worker)
    try:
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT.parent,
                                         text=True, stderr=subprocess.DEVNULL, timeout=5).strip()
    except (OSError, subprocess.SubprocessError):
        commit = 'source-sha256:' + source_fingerprint()
    return dict(commit=commit, compile_mode='Release')


def ensure_worker(args, frozen, began, seconds):
    """Reuse a matching build or build with the original PI watchdog and tool discovery."""
    budget = targeted.Budget(began, seconds, time.perf_counter)
    budget.check()
    if args.worker is not None:
        worker = args.worker.resolve()
        if not worker.is_file():
            raise ValueError(f'Explicit worker does not exist: {worker}')
        release_cache(worker)
        if frozen and targeted.a1.sha(worker) != frozen['worker_sha256']:
            raise ValueError('Explicit worker differs from frozen runtime measurements. Use original worker or a new output directory.')
        return worker
    build = args.build_dir.resolve()
    stamp = build / 'router_build_provenance.json'
    source = source_fingerprint()
    worker = None
    clean_rebuild = False
    try:
        worker = router.worker_at(build)
        cache = release_cache(worker)
    except ValueError:
        worker = None
    if worker is not None:
        digest = targeted.a1.sha(worker)
        if frozen and digest == frozen['worker_sha256']:
            print(f'Reusing frozen Release worker: {worker}', file=sys.stderr, flush=True)
            return worker
        saved = targeted.a1.read(stamp) if stamp.is_file() else {}
        toolchain = toolchain_fingerprint(cache)
        if (not frozen and saved.get('source_sha256') == source and saved.get('worker_sha256') == digest
                and saved.get('toolchain_sha256') == toolchain
                and saved.get('generator') == args.cmake_generator and saved.get('platform') == args.cmake_platform):
            print(f'Reusing Release worker: {worker}', file=sys.stderr, flush=True)
            return worker
        clean_rebuild = True
        environment = {key: os.environ.get(key) for key in ('CXX', 'CXXFLAGS', 'LDFLAGS')}
        if saved.get('compiler_environment', environment) != environment:
            raise ValueError('Compiler environment changed. Use a fresh --build-dir for the new toolchain.')
    if frozen and worker is not None:
        raise ValueError('Existing worker differs from the frozen campaign. Restore the original worker or use a new --output-dir.')
    targeted.a1.tools_env()
    cmake = shutil.which('cmake')
    if cmake is None:
        try:
            from cmake import CMAKE_BIN_DIR
        except ImportError:
            pass
        else:
            cmake = shutil.which('cmake', path=str(CMAKE_BIN_DIR))
    if cmake is None:
        raise RuntimeError('CMake was not found after PI compiler discovery. Install/configure the same CMake and C++ compiler used by PI-B&B.')
    generator = args.cmake_generator or os.environ.get('CMAKE_GENERATOR')
    compiler = None
    if not generator and not (build / 'CMakeCache.txt').exists() and os.name == 'nt':
        if shutil.which('g++') and (shutil.which('ninja') or shutil.which('mingw32-make')):
            generator = 'Ninja' if shutil.which('ninja') else 'MinGW Makefiles'
            if not os.environ.get('CXX'):
                compiler = shutil.which('g++')
    configure = [cmake, '-S', str(ROOT), '-B', str(build), '-DCMAKE_BUILD_TYPE=Release']
    if generator:
        configure += ['-G', generator]
    if args.cmake_platform:
        configure += ['-A', args.cmake_platform]
    if compiler:
        configure.append(f'-DCMAKE_CXX_COMPILER={compiler}')
    logs = build / 'build_logs'
    print(f'Building Router Release worker automatically (logs: {logs})', file=sys.stderr, flush=True)
    compile_worker = [cmake, '--build', str(build), '--config', 'Release', '--target', 'ssp_router']
    if clean_rebuild:
        compile_worker.append('--clean-first')
    for name, command in [('configure', configure), ('compile', compile_worker)]:
        budget.check()
        process = targeted.Process(command, logs / name, None, budget.work_deadline - budget.clock(),
                                   'GLOBAL_DEADLINE', budget, targeted.memory_limit())
        try:
            child = process.child
            while (outcome := process.poll()) is None:
                time.sleep(.02)
            if outcome.reason == 'GLOBAL_DEADLINE':
                raise targeted.BudgetExpired
            if child.returncode != 0 or outcome.reason:
                raise RuntimeError(f'Router build {name} failed; see {process.error} and {process.output}. '
                                   'For a different CMake toolchain use a new --build-dir.')
        finally:
            process.stop()
    worker = router.worker_at(build)
    cache = release_cache(worker)
    digest = targeted.a1.sha(worker)
    if frozen and digest != frozen['worker_sha256']:
        raise ValueError('Rebuilt worker differs from the frozen campaign. Restore the original worker or use a new --output-dir.')
    if source_fingerprint() != source:
        raise ValueError('Native sources changed during build; retry with stable sources.')
    atomic_json(stamp, dict(source_sha256=source, worker_sha256=digest,
                            toolchain_sha256=toolchain_fingerprint(cache),
                            compiler_environment={key: os.environ.get(key) for key in
                                                  ('CXX', 'CXXFLAGS', 'LDFLAGS')},
                            generator=args.cmake_generator, platform=args.cmake_platform))
    return worker
