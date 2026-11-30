"""Build a local router variant with standalone PI mode and optional diagnostics."""
from pathlib import Path
import subprocess

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PI = ROOT / "PI-B&B/src"
NATIVE = ROOT / "router/native"
BUILD = OUT / "build"
BUILD.mkdir(exist_ok=True)

def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(old)
    return source.replace(old, new)

core = (PI / "paper_ssp/core.hpp").read_text()
core = replace_once(core, ' U64 job_selection_count=0;',
    ' U64 job_selection_count=0;\n std::function<void(const Engine&)> improvement_hook;')
core = replace_once(core, 'if(!freeze&&z<U){U=z;best=p;}',
    'if(!freeze&&z<U){U=z;best=p;if(improvement_hook)improvement_hook(*this);}')
(BUILD / "core.hpp").write_text(core)

header = (NATIVE / "cbb.hpp").read_text().replace('"paper_ssp/core.hpp"', '"core.hpp"')
header = replace_once(header, '    U64 nodes = 0;', '''    U64 nodes = 0;
    U64 prunes = 0, bound_evals = 0, mst_evals = 0, cache_hits = 0, decisions = 0;''')
header = replace_once(header, '            {"status", status},', '''            {"prunes", prunes}, {"bound_evals", bound_evals}, {"mst_evals", mst_evals},
            {"cache_hits", cache_hits}, {"branching_decisions", decisions},
            {"status", status},''')
header = replace_once(header, '    result.nodes = engine.nodes;', '''    result.nodes = engine.nodes;
    result.prunes = engine.prunes;
    result.bound_evals = engine.bound_evals;
    result.mst_evals = engine.mst_evals;
    result.cache_hits = engine.cache_hits;
    result.decisions = engine.job_selection_count;''')
(BUILD / "cbb.hpp").write_text(header)

main = (NATIVE / "main.cpp").read_text()
main = replace_once(main, '    const auto& snapshot = request.at("snapshot");', '''    const bool standalone = request.at("mode").s() == "standalone";
    J standalone_state;
    if (standalone) {
        Model model(original);
        P order(original.n);
        std::iota(order.begin(), order.end(), 0);
        const int upper = model.iga(order);
        Engine bounds(original);
        const int lower = bounds.l3({});
        standalone_state = J::object({{"status", "ROUTE_ELIGIBLE"}, {"UB", upper},
            {"LB", lower}, {"witness", ints(order)}, {"sha256", "standalone_input_order"}});
    }
    const auto& snapshot = standalone ? standalone_state : request.at("snapshot");''')
main = replace_once(main, '    if (lower >= seed.upper)', '    if (!standalone && lower >= seed.upper)')
main = replace_once(main, '    const auto result = search(original, algorithm ==', '''    J progression = J::array();
    const bool trace = request.o.count("trace") && request.at("trace").b();
    if (trace) {
        auto setup = configure;
        configure = [&, setup](Engine& engine) {
            if (setup) setup(engine);
            engine.improvement_hook = [&](const Engine& state) {
                progression.a.push_back(J::object({{"UB", state.U}, {"nodes", state.nodes},
                    {"wall_seconds", seconds_json(elapsed(start))}, {"witness", ints(state.best)}}));
            };
        };
    }
    const auto result = search(original, algorithm ==''')
main = replace_once(main, '    if (configure) {\n        output["branching_policy"]',
    '    if (trace) output["incumbent_progression"] = progression;\n    if (predictor) {\n        output["branching_policy"]')
main = replace_once(main, 'else if (mode == "solve")', 'else if (mode == "solve" || mode == "standalone")')
(BUILD / "main.cpp").write_text(main)

# Redirect the two headers that otherwise pick up the repository copy of Engine.
for name, source in (("enriched_hgs.hpp", NATIVE / "enriched_hgs.hpp"),
                     ("learned_order.hpp", NATIVE / "learned_order.hpp"),
                     ("students.hpp", PI / "paper_ssp/students.hpp"),
                     ("mlp.hpp", PI / "paper_ssp/mlp.hpp"),
                     ("depth1.hpp", PI / "paper_ssp/depth1.hpp"),
                     ("pe_students.hpp", ROOT / "PE-B&B/src/pe_students.hpp")):
    if source.exists():
        (BUILD / name).write_text(source.read_text().replace('"paper_ssp/students.hpp"', '"students.hpp"')
            .replace('"paper_ssp/core.hpp"', '"core.hpp"'))

command = ["g++", "-std=c++17", "-O3", "-DNDEBUG", "-static",
           "-I", "investigation/build", "-I", "PI-B&B/src", "-I", "PI-B&B/src/paper_ssp",
           "-I", "PE-B&B/src",
           "investigation/build/main.cpp", "PI-B&B/src/instance.cpp",
           "-o", "investigation/build/ssp_investigation.exe"]
print(command, flush=True)
subprocess.run(command, check=True, cwd=ROOT)

reference = ["g++", "-std=c++17", "-O3", "-DNDEBUG", "-static",
             "-I", "PI-B&B/src", "-I", "PE-B&B/src",
             "router/native/main.cpp", "PI-B&B/src/instance.cpp",
             "-o", "investigation/build/ssp_reference.exe"]
print(reference, flush=True)
subprocess.run(reference, check=True, cwd=ROOT)
