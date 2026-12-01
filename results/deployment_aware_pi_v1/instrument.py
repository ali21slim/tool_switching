"""Generate an instrumented copy of the canonical router for parity testing."""

from pathlib import Path

from audit import OUT, ROOT, freeze, require, sha


def replace(text, pattern, addition):
    require(text.count(pattern) == 1, f"Canonical instrumentation anchor moved: {pattern}")
    return text.replace(pattern, addition)


def generate():
    sources = ROOT / "router/native"
    destination = OUT / "native/instrumented"
    destination.mkdir(exist_ok=True)
    header = (sources / "cbb.hpp").read_text(encoding="utf-8")
    header = replace(header, "    U64 nodes = 0;", """    U64 nodes = 0;
    U64 bounds = 0, mst = 0, memo_hits = 0, decisions = 0;
    double search_setup_seconds = 0., root_bound_seconds = 0., witness_verification_seconds = 0.;""")
    header = replace(header, '            {"status", status}', '''            {"bound_evaluations", bounds}, {"mst_evaluations", mst},
            {"memo_hits", memo_hits}, {"branching_decisions", decisions},
            {"search_setup_seconds", seconds_json(search_setup_seconds)},
            {"root_bound_seconds", seconds_json(root_bound_seconds)},
            {"final_witness_verification_seconds", seconds_json(witness_verification_seconds)},
            {"status", status}''')
    header = replace(header, "        search_start = Clock::now();", """        search_start = Clock::now();
        result.search_setup_seconds = std::chrono::duration<double>(search_start - stage_start).count();""")
    header = replace(header, "        if (result.root_lower < engine.U) {", """        result.root_bound_seconds = elapsed(search_start);
        if (result.root_lower < engine.U) {""")
    header = replace(header, "    if (!result.incumbent.order.empty()) verify(engine.model, result.incumbent);",
                     """    const auto verify_start = Clock::now();
    if (!result.incumbent.order.empty()) verify(engine.model, result.incumbent);
    result.witness_verification_seconds = elapsed(verify_start);
    result.bounds = engine.bound_evals;
    result.mst = engine.mst_evals;
    result.memo_hits = engine.cache_hits;
    result.decisions = engine.job_selection_count;""")
    main = (sources / "main.cpp").read_text(encoding="utf-8")
    main = replace(main, "    Engine validation(original);", """    const auto restore_start = Clock::now();
    Engine validation(original);""")
    main = replace(main, "    students::Accounting stats;", """    const double restore_seconds = elapsed(restore_start);
    students::Accounting stats;
    std::array<U64, 3> bucket_counts{};
    std::array<double, 3> bucket_features{}, bucket_inference{};""")
    main = replace(main, "                    return stats.or_published([&] {return stats.choose(*predictor, model, prefix);},",
                   """                    return stats.or_published([&] {
                        const auto prior_count = stats.scored_nodes;
                        const double prior_feature = stats.feature_seconds, prior_inference = stats.inference_seconds;
                        const int job = stats.choose(*predictor, model, prefix);
                        if (stats.scored_nodes != prior_count) {
                            const auto r = static_cast<std::size_t>(model.in.n) - prefix.size();
                            const int band = r <= 9 ? 0 : r <= 13 ? 1 : 2;
                            ++bucket_counts[band];
                            bucket_features[band] += stats.feature_seconds - prior_feature;
                            bucket_inference[band] += stats.inference_seconds - prior_inference;
                        }
                        return job;
                    },""")
    main = replace(main, '    output["native_search_seconds"]', '''    output["snapshot_restore_seconds"] = seconds_json(restore_seconds);
    output["inference_bands"] = J::array();
    const char* names[] = {"2-9", "10-13", ">13"};
    for (int i = 0; i < 3; ++i) {
        output["inference_bands"].a.push_back(J::object({
            {"remaining", names[i]}, {"scored_decisions", bucket_counts[i]},
            {"feature_seconds", seconds_json(bucket_features[i])},
            {"inference_seconds", seconds_json(bucket_inference[i])}}));
    }
    output["native_search_seconds"]''')
    dependencies = {"main.cpp": main, "cbb.hpp": header}
    for name in ("enriched_hgs.hpp", "learned_order.hpp"):
        dependencies[name] = (sources / name).read_text(encoding="utf-8")
    for name, text in dependencies.items():
        path = destination / name
        if path.exists():
            require(path.read_text(encoding="utf-8") == text, f"Generated timing source changed: {name}")
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
    freeze(destination / "sources.json", {
        "upstream": {name: sha(sources / name) for name in dependencies},
        "compiled": {name: sha(destination / name) for name in dependencies},
        "generator_sha256": sha(Path(__file__)),
    })


if __name__ == "__main__":
    generate()
