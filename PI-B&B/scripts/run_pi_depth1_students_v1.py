"""Train frozen E11 students and benchmark them in the native published PI solver."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
import hashlib
import inspect
import json
import math
import os
from pathlib import Path
import platform
import random
import shutil
from statistics import median
import struct
import subprocess
import sys
import time
import warnings

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/pi_depth1_students_v1"
E11 = ROOT / "results/pi_depth1_dataset_v1/e11_audit"
ONLINE = E11.parent / "online"
ARCHIVES = (ONLINE / "instance_cap_calibration", ONLINE, ONLINE / "generation_12h_v1")
SPLITS = {"train": (27805, 472), "validation": (5209, 102), "test": (6359, 100)}
METHODS = ("svmrank", "xgboost", "extratrees", "mlp")
SEED = 42
THREADS = os.cpu_count() or 1
sys.path.insert(0, str(OUT / "dependencies"))
sys.dont_write_bytecode = True

import numpy as np
from pi_mlp_training import FEATURE_NAMES
from run_pi_depth1_online_data_v1 import a1, state_key
from run_pi_depth1_targeted_11_13 import archive_paths, committed


def save(path, value):
    a1.atomic(path, (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())


def csv_save(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.with_suffix(".tmp").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(rows)
    path.with_suffix(".tmp").replace(path)


def assignment_index(path):
    states, folds = {}, {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key, instance, split = row["state_id"], row["original_instance_id"], row["split"]
            if key in states or split not in SPLITS or folds.setdefault(instance, split) != split:
                raise ValueError(f"Duplicate state or cross-split original instance: {key}, {instance}")
            states[key] = row
    return states, folds


def archive_rows(directory):
    return committed(directory, "completed_labels.jsonl", legacy=True)


def archive_sha(path):
    parts = archive_paths(path)
    if not parts:
        raise FileNotFoundError(path)
    digest = hashlib.sha256()
    for part in parts:
        with part.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    return digest.hexdigest()


@dataclass
class State:
    key: str
    instance: str
    family: str
    sha: str
    prefix: list
    remaining: list
    pi: int
    q: np.ndarray
    x: np.ndarray


def load_data():
    start = time.perf_counter()
    assignments, folds = assignment_index(E11 / "split_assignments.csv")
    splits = {name: [] for name in SPLITS}
    states = {}
    hashes = {}
    normalized_folds = {}
    for directory in ARCHIVES:
        path = directory / "completed_labels.jsonl"
        hashes[a1.rel(path)] = archive_sha(path)
        checkpoint = directory / "label_commit.json"
        if checkpoint.is_file():
            hashes[a1.rel(checkpoint)] = a1.sha(checkpoint)
        for row in archive_rows(directory):
            r, remaining, vector = row["remaining_n"], row["remaining"], row.get("Q1")
            n = row["original_n"]
            if (row.get("incumbent_mode") != "evolving" or row.get("status") != "COMPLETE"
                    or row.get("source") != "online_depth1_trajectory" or row.get("fallback") is not False
                    or r < 2 or len(remaining) != r or remaining != sorted(set(remaining))
                    or sorted(row["prefix"] + remaining) != list(range(n))
                    or row["PI_job"] not in remaining
                    or not isinstance(vector, list) or [v["job"] for v in vector] != remaining
                    or any(type(v["Q1"]) is not int or v["Q1"] < 0 for v in vector)
                    or row["feature_names"] != FEATURE_NAMES):
                raise ValueError("Archive row has invalid provenance, candidate IDs, costs, or feature schema")
            parent = dict(n=n, m=row["m"], c=row["c"], requirements=row["requirements"])
            key = state_key(parent, row)
            match = assignments[key]
            if (key != row["state_sha256"] or row["parent_id"] != match["original_instance_id"]
                    or row["family"] != match["family"]):
                raise ValueError(f"Archive row does not match its E11 identity: {key}")
            split = match["split"]
            sha = row["parent_sha"]
            if normalized_folds.setdefault(sha, split) != split:
                raise ValueError(f"Normalized instance crosses splits: {sha}")
            x = np.asarray(row["features"], dtype=np.float64)
            if x.shape != (r, len(FEATURE_NAMES)) or not np.isfinite(x).all():
                raise ValueError(f"Invalid feature matrix for {key}")
            q = np.asarray([v["Q1"] for v in vector], dtype=np.int64)
            if int(q.min()) != row["Q1_min"]:
                raise ValueError(f"Minimum Q1 differs from saved minimum for {key}")
            if key in states:
                other = states[key]
                if not (np.array_equal(other.x, x) and np.array_equal(other.q, q) and other.pi == row["PI_job"]):
                    raise ValueError(f"Conflicting E11 duplicate: {key}")
                continue
            state = State(key, row["parent_id"], row["family"], sha, row["prefix"], remaining, row["PI_job"], q, x)
            states[key] = state
            splits[split].append(state)
    if states.keys() != assignments.keys():
        raise ValueError("Complete archive union differs from the exact E11 assignment")
    for name, rows in splits.items():
        if (len(rows), len({s.instance for s in rows})) != SPLITS[name]:
            raise ValueError(f"E11 split count differs for {name}")
    hashes[a1.rel(E11 / "split_assignments.csv")] = a1.sha(E11 / "split_assignments.csv")
    meta = dict(hashes=hashes, split_counts={k: dict(states=n, instances=m) for k, (n, m) in SPLITS.items()},
                feature_names=FEATURE_NAMES, data_preparation_seconds=time.perf_counter() - start)
    return splits, meta


def flat(rows):
    return np.concatenate([s.x for s in rows]), np.concatenate([s.q for s in rows])


def pick(jobs, pi, scores, maximize=True):
    optimum = (max if maximize else min)(scores)
    ties = [j for j, score in zip(jobs, scores) if score == optimum]
    return pi if pi in ties else min(ties)


def pairwise(rows, scaled):
    matrices, weights = [], []
    offset = 0
    for s in rows:
        stop = offset + len(s.q)
        x = scaled[offset:stop]
        offset = stop
        good = 10 * s.q <= 11 * s.q.min()
        if good.all():
            continue
        delta = (x[good, None, :] - x[None, ~good, :]).reshape(-1, x.shape[1])
        matrices.append(delta)
        weights.append(np.full(len(delta), 1 / (2 * len(delta))))
    positive = np.concatenate(matrices)
    w = np.concatenate(weights)
    return np.concatenate((positive, -positive)), np.repeat([1, -1], len(positive)), np.tile(w, 2), len(matrices)


def make_mlp(torch, dimension):
    nn = torch.nn
    return nn.Sequential(nn.Linear(dimension, 64), nn.ReLU(), nn.Linear(64, 32), nn.ReLU(), nn.Linear(32, 1)).double()


def train_mlp(rows, scaler, torch):
    dimension = scaler.n_features_in_
    model = make_mlp(torch, dimension)
    optimizer = torch.optim.AdamW(model.parameters(), lr=.001, weight_decay=.0001)
    size = max(len(s.q) for subset in ("train", "validation") for s in rows[subset])

    def tensors(subset):
        x = np.zeros((len(subset), size, dimension), dtype=np.float64)
        valid = np.zeros((len(subset), size), dtype=bool)
        best = valid.copy()
        offset = 0
        transformed = scaler.transform(flat(subset)[0])
        for i, s in enumerate(subset):
            n = len(s.q)
            x[i, :n] = transformed[offset:offset + n]
            valid[i, :n] = True
            best[i, :n] = s.q == s.q.min()
            offset += n
        return tuple(torch.from_numpy(a) for a in (x, valid, best))

    train, val = (tensors(rows[name]) for name in ("train", "validation"))

    def loss(batch):
        x, valid, best = batch
        score = model(x).squeeze(-1)
        return (score.masked_fill(~valid, -torch.inf).logsumexp(1)
                - score.masked_fill(~best, -torch.inf).logsumexp(1)).mean()

    rng = torch.Generator().manual_seed(SEED)
    log, best_loss, best, best_epoch = [], math.inf, None, 0
    for epoch in range(1, 101):
        model.train()
        running = 0.
        order = torch.randperm(len(train[0]), generator=rng)
        for batch in order.split(128):
            optimizer.zero_grad()
            value = loss(tuple(x[batch] for x in train))
            value.backward()
            optimizer.step()
            running += value.item() * len(batch)
        model.eval()
        with torch.inference_mode():
            value = sum(loss(tuple(x[i:i+128] for x in val)).item() * min(128, len(val[0]) - i)
                        for i in range(0, len(val[0]), 128)) / len(val[0])
        log.append(dict(epoch=epoch, train_loss=running / len(train[0]), validation_loss=value))
        print(f"mlp epoch {epoch}: validation loss {value:.6f}", flush=True)
        if value < best_loss:
            best_epoch, best_loss = epoch, value
            best = {key: tensor.detach().clone() for key, tensor in model.state_dict().items()}
        if epoch - best_epoch >= 10:
            break
    model.load_state_dict(best)
    return model, log, best_epoch


def environment():
    import importlib.metadata
    import torch
    versions = {}
    for name in ("numpy", "scipy", "scikit-learn", "torch", "xgboost", "joblib"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return dict(python=sys.version, executable=sys.executable, platform=platform.platform(),
                cpu=platform.processor(), logical_cpus=THREADS, solver_threads=1,
                torch_threads=1, torch_interop_threads=1, torch_device="cpu",
                cuda_available=torch.cuda.is_available(), libraries=versions, seed=SEED)


def portable_model(method, model, scaler, destination, features=FEATURE_NAMES):
    """Write the compact little-endian v1 format consumed by students.hpp."""
    data = bytearray(b"SSPSTU1\0")
    data += struct.pack("<II", METHODS.index(method) + 1, len(features))
    for name in features:
        encoded = name.encode("ascii")
        data += struct.pack("<I", len(encoded)) + encoded

    def doubles(values):
        values = np.asarray(values, dtype="<f8")
        data.extend(values.tobytes(order="C"))

    def tree(features, left, right, values):
        data.extend(struct.pack("<I", len(features)))
        data.extend(b"".join(struct.pack("<iiid", f, a, b, v) for f, a, b, v in zip(features, left, right, values)))

    if scaler is not None:
        doubles(scaler.mean_)
        doubles(scaler.scale_)
    if method == "svmrank":
        doubles(model.coef_[0])
    elif method == "mlp":
        for layer in (model[0], model[2], model[4]):
            doubles(layer.weight.detach().numpy())
            doubles(layer.bias.detach().numpy())
    elif method == "extratrees":
        data += struct.pack("<I", len(model.estimators_))
        for estimator in model.estimators_:
            t = estimator.tree_
            values = np.where(t.children_left < 0, t.value[:, 0, 0], t.threshold)
            tree(np.where(t.children_left < 0, -1, t.feature), t.children_left, t.children_right, values)
    else:
        model.save_model(destination.with_suffix(".xgb.json"))
        learned = a1.read(destination.with_suffix(".xgb.json"))["learner"]
        base = learned["learner_model_param"]["base_score"]
        if isinstance(base, str):
            base = json.loads(base)
        if isinstance(base, list):
            (base,) = base
        booster = learned["gradient_booster"]["model"]
        trees = booster["trees"][:model.best_iteration + 1]
        data += struct.pack("<fI", base, len(trees))
        for t in trees:
            if any(t["split_type"]):
                raise ValueError("Categorical XGBoost nodes are outside the continuous feature contract")
            left, right = t["left_children"], t["right_children"]
            tree([j if child >= 0 else -1 for j, child in zip(t["split_indices"], left)],
                 left, right, t["split_conditions"])
    a1.atomic(destination, bytes(data))


def framework_scores(method, model, scaler, x):
    if method == "mlp":
        import torch
        with torch.inference_mode():
            return model(torch.from_numpy(scaler.transform(x))).squeeze(-1).numpy()
    if method == "svmrank":
        return model.decision_function(scaler.transform(x))
    return model.predict(x)


def actions(method, rows, model, scaler):
    start = time.perf_counter()
    x, _ = flat(rows)
    scores = framework_scores(method, model, scaler, x)
    prediction_seconds = time.perf_counter() - start
    offset = 0
    choices = []
    for s in rows:
        end = offset + len(s.q)
        choices.append(pick(s.remaining, s.pi, scores[offset:end], method in ("svmrank", "mlp")))
        offset = end
    return choices, prediction_seconds


def metrics(rows, choices):
    if not rows:
        return dict(n_states=0)
    minimum = np.asarray([s.q.min() for s in rows])
    pi_costs = np.asarray([s.q[s.remaining.index(s.pi)] for s in rows])
    chosen = np.asarray([s.q[s.remaining.index(j)] for s, j in zip(rows, choices)])
    regret = (chosen - minimum) / np.maximum(1, minimum)
    gain = (pi_costs - chosen) / np.maximum(1, pi_costs)
    return dict(n_states=len(rows), exact_minimum_hit_rate=float(np.mean(chosen == minimum)),
                pi_agreement=float(np.mean([s.pi == j for s, j in zip(rows, choices)])),
                regret_mean=float(regret.mean()), regret_median=float(np.median(regret)),
                regret_p90=float(np.quantile(regret, .9)), gain_mean=float(gain.mean()),
                gain_median=float(np.median(gain)), pct_better_than_pi=float(100 * np.mean(chosen < pi_costs)),
                pct_worse_than_pi=float(100 * np.mean(chosen > pi_costs)))


def offline(splits, methods, *, destination=None, baseline="pi"):
    destination = OUT if destination is None else destination
    output = []
    timings = {}
    for name in ("validation", "test"):
        states = splits[name]
        choices = {baseline: [s.pi for s in states],
                   "depth1_reference": [pick(s.remaining, s.pi, s.q, False) for s in states]}
        for method, (model, scaler) in methods.items():
            choices[method], seconds = actions(method, states, model, scaler)
            timings[f"{name}/{method}"] = seconds
        families = sorted({s.family for s in states})
        for method, predictions in choices.items():
            for band, lo, hi in (("all", 2, 13), ("2-4", 2, 4), ("5-6", 5, 6), ("7-10", 7, 10), ("11-13", 11, 13)):
                for family in ("all", *families):
                    i = [i for i, s in enumerate(states)
                         if lo <= len(s.q) <= hi and (family == "all" or family == s.family)]
                    output.append(dict(method=method, split=name, remaining_bin=band, family=family,
                                       **metrics([states[k] for k in i], [predictions[k] for k in i])))
    csv_save(destination / "offline_metrics.csv", output)
    save(destination / "offline_prediction_seconds.json", timings)


def train(splits, data_meta, *, destination=None, methods=METHODS, baseline="pi"):
    import joblib
    import torch
    from sklearn.ensemble import ExtraTreesRegressor
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import LinearSVC

    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    destination = OUT if destination is None else destination
    features = data_meta["feature_names"]
    models = destination / "models"
    models.mkdir(parents=True, exist_ok=True)
    save(destination / "data_manifest.json", data_meta)
    save(destination / "environment.json", environment())
    print("Frozen E11 input verified:", data_meta["split_counts"], flush=True)
    flat_started = time.perf_counter()
    xtr, qtr = flat(splits["train"])
    xva, qva = flat(splits["validation"])
    scaler = StandardScaler().fit(xtr)
    ytr, yva = np.log1p(qtr), np.log1p(qva)
    data_meta["shared_training_preparation_seconds"] = time.perf_counter() - flat_started
    save(destination / "data_manifest.json", data_meta)
    fitted = {}
    failures = {}
    for method in methods:
        start = time.perf_counter()
        print(f"Training {method}", flush=True)
        params = {}
        history = {}
        own_scaler = scaler if method in ("svmrank", "mlp") else None
        try:
            with warnings.catch_warnings(record=True) as warned:
                warnings.simplefilter("always")
                if method == "svmrank":
                    dx, labels, weights, contributing = pairwise(splits["train"], scaler.transform(xtr))
                    params = dict(C=1.0, max_iter=10000, random_state=SEED)
                    model = LinearSVC(**params, fit_intercept=False)
                    model.fit(dx, labels, sample_weight=weights)
                    history = dict(iterations=int(model.n_iter_), contributing_states=contributing, pair_examples=len(labels))
                    del dx, labels, weights
                elif method == "xgboost":
                    from xgboost import XGBRegressor
                    params = dict(n_estimators=500, max_depth=5, learning_rate=.05, subsample=.9,
                                  colsample_bytree=.9, min_child_weight=3, objective="reg:squarederror",
                                  random_state=SEED, n_jobs=THREADS)
                    fit = {}
                    if "early_stopping_rounds" in inspect.signature(XGBRegressor.fit).parameters:
                        fit["early_stopping_rounds"] = 30
                    else:
                        params["early_stopping_rounds"] = 30
                    model = XGBRegressor(**params)
                    model.fit(xtr, ytr, eval_set=[(xva, yva)], verbose=False, **fit)
                    params.update(fit)
                    history = dict(best_iteration_zero_based=model.best_iteration, evaluation=model.evals_result())
                elif method == "extratrees":
                    params = dict(n_estimators=200, min_samples_leaf=5, max_features=1.0, random_state=SEED, n_jobs=-1)
                    model = ExtraTreesRegressor(**params).fit(xtr, ytr)
                    # Use deterministic estimator order to reproduce native prediction sums.
                    model.n_jobs = 1
                else:
                    params = dict(layers=[len(features), 64, 32, 1], activation="ReLU", optimizer="AdamW",
                                  learning_rate=.001, weight_decay=.0001, batch_states=128,
                                  max_epochs=100, patience=10, dtype="float64", seed=SEED)
                    model, history, best_epoch = train_mlp(splits, scaler, torch)
                    params["best_epoch"] = best_epoch
            train_seconds = time.perf_counter() - start
            portable_model(method, model, own_scaler, models / f"{method}.sspmodel", features)
            if method == "mlp":
                torch.save(model.state_dict(), models / "mlp.pt")
                joblib.dump(own_scaler, models / "mlp_scaler.joblib")
            elif method != "xgboost":
                joblib.dump((model, own_scaler), models / f"{method}.joblib", compress=3)
            summary = dict(seed=SEED, parameters=params, training_wall_seconds=train_seconds,
                           warnings=[str(w.message) for w in warned],
                           direction="higher" if method in ("svmrank", "mlp") else "lower",
                           feature_names=features, portable_sha256=a1.sha(models / f"{method}.sspmodel"),
                           history=history, train_only_standard_scaling=own_scaler is not None)
            if method == "svmrank":
                summary["intercept"] = False
            for name in ("train", "validation"):
                selected, seconds = actions(method, splits[name], model, own_scaler)
                summary[name] = metrics(splits[name], selected)
                summary[name]["prediction_seconds"] = seconds
            save(destination / f"training_{method}.json", summary)
            fitted[method] = model, own_scaler
            print(f"{method} trained in {train_seconds:.3f}s", flush=True)
        except (ImportError, OSError) as error:
            failures[method] = f"{type(error).__name__}: {error}"
            print(f"{method} unavailable: {failures[method]}", flush=True)
    save(destination / "training_failures.json", failures)
    offline(splits, fitted, destination=destination, baseline=baseline)
    return failures


def load_models(*, destination=None, methods=METHODS):
    import joblib
    import torch
    torch.set_num_threads(1)
    destination = OUT if destination is None else destination
    locations = destination / "models"
    result = {}
    for method in methods:
        artifact = locations / f"{method}.sspmodel"
        if not (destination / f"training_{method}.json").exists():
            continue
        info = a1.read(destination / f"training_{method}.json")
        if info["portable_sha256"] != a1.sha(artifact):
            raise ValueError(f"Frozen portable model hash mismatch for {method}")
        if method == "mlp":
            model = make_mlp(torch, len(info["feature_names"]))
            model.load_state_dict(torch.load(locations / "mlp.pt", weights_only=True))
            result[method] = model.eval(), joblib.load(locations / "mlp_scaler.joblib")
        elif method == "xgboost":
            from xgboost import XGBRegressor
            model = XGBRegressor(n_jobs=THREADS)
            model.load_model(locations / "xgboost.xgb.json")
            result[method] = model, None
        else:
            result[method] = joblib.load(locations / f"{method}.joblib")
    return result


def build_solver():
    a1.tools_env()
    executable = shutil.which("cmake")
    if not executable:
        raise RuntimeError("CMake is unavailable")
    folder = OUT / "build"
    command = [executable, "-S", str(ROOT), "-B", str(folder), "-DCMAKE_BUILD_TYPE=Release"]
    if os.name == "nt" and not os.environ.get("CMAKE_GENERATOR"):
        command += ["-G", "MinGW Makefiles"]
    with (OUT / "solver_build.log").open("w", encoding="utf-8") as log:
        for args in [command, [executable, "--build", str(folder), "--config", "Release", "--target", "ssp_paper"]]:
            subprocess.run(args, cwd=ROOT, check=True, stdout=log, stderr=subprocess.STDOUT)
    binary = "ssp_paper.exe" if os.name == "nt" else "ssp_paper"
    for path in [folder / binary, folder / "Release" / binary]:
        if path.is_file():
            return path
    raise RuntimeError("Release ssp_paper binary is missing")


def native(binary, mode, instance, method, *, destination=None, **extra):
    request = dict(mode=mode, instance=str(instance), branching_policy=method, **extra)
    if method != "pi":
        destination = OUT if destination is None else destination
        request["model_path"] = str(destination / "models" / f"{method}.sspmodel")
    payload = json.dumps(request) + "\n"
    start = time.perf_counter()
    cap = request.get("seconds", SOLVER_LIMIT_SECONDS)
    if type(cap) not in (int, float) or not math.isfinite(cap) or cap < 0:
        raise ValueError("Invalid native comparison duration")
    try:
        execution = subprocess.run([str(binary)], input=payload, encoding="utf-8", capture_output=True,
                                   cwd=ROOT, timeout=cap + 5.)
    except subprocess.TimeoutExpired:
        return dict(status="TIME_LIMIT", termination_reason="EXTERNAL_WATCHDOG", proven_optimal=False), time.perf_counter() - start
    elapsed = time.perf_counter() - start
    try:
        result = json.loads(execution.stdout)
    except ValueError:
        result = dict(status="PROCESS_ERROR", error=(execution.stderr.strip() or execution.stdout.strip())[:2048])
    if execution.returncode and result.get("status") == "COMPLETE":
        result = dict(result, status="PROCESS_ERROR", proven_optimal=False, termination_reason="PROCESS_ERROR")
    return result, elapsed


def catalog_instances():
    with (ROOT / "data/catalog.csv").open(encoding="utf-8-sig", newline="") as stream:
        return {item["instance_id"]: item for item in csv.DictReader(stream)}


def compare_native(binary, splits, catalog, models, *, destination=None):
    destination = OUT if destination is None else destination
    sample = []
    for r in range(2, 14):
        rows = [s for name in ("validation", "train") for s in splits[name] if len(s.q) == r]
        # Space samples across each available size in the frozen validation and train sets.
        n = min(20, len(rows))
        if n:
            sample += [rows[i] for i in np.linspace(0, len(rows) - 1, n, dtype=int)]
    if len(sample) < 100:
        raise ValueError("Feature and model parity require at least 100 distinct saved states")
    by_parent = defaultdict(list)
    for state in sample:
        by_parent[state.instance].append(state)
    records = {}
    for method in ("pi", *models):
        maximum_x = maximum_scores = 0.
        score_tie_states = 0
        confirmed_states = 0
        for parent, rows in by_parent.items():
            response, _ = native(binary, "student_validate", ROOT / catalog[parent]["normalized_path"],
                                 method, destination=destination, states=[s.prefix for s in rows])
            if (response.get("status") != "COMPLETE" or len(response.get("states", [])) != len(rows)
                    or response.get("synthetic_ties") != [5, 5, 5, 5, 5]):
                raise RuntimeError(f"Native parity failed for {method}/{parent}: {response.get('error')}")
            x, _ = flat(rows)
            expected = framework_scores(method, *models[method], x) if method in models else None
            offset = 0
            for s, row in zip(rows, response["states"]):
                if row["remaining"] != s.remaining or row["PI_job"] != s.pi:
                    raise ValueError(f"Candidate IDs or PI mismatch for {s.key}")
                error = float(np.max(np.abs(s.x - np.asarray(row["features"]))))
                maximum_x = max(maximum_x, error)
                if not error <= 1e-6:
                    raise ValueError(f"Feature mismatch for {s.key}: {error}")
                if expected is not None:
                    scores = expected[offset:offset + len(s.q)]
                    observed = np.asarray(row["scores"])
                    tolerance = 1e-6 if method == "xgboost" else 1e-9
                    error = float(np.max(np.abs(scores - observed)))
                    maximum_scores = max(maximum_scores, error)
                    if not np.allclose(scores, observed, rtol=tolerance, atol=tolerance):
                        raise ValueError(f"Score mismatch for {method}/{s.key}: {error}")
                    higher = method in ("svmrank", "mlp")
                    expected_job = pick(s.remaining, s.pi, scores, higher)
                    if expected_job != row["chosen"]:
                        raise ValueError(f"Action mismatch for {method}/{s.key}: {expected_job} vs {row['chosen']} "
                                         f"with Python {scores.tolist()} and native {observed.tolist()}")
                    best = (max if higher else min)(scores)
                    score_tie_states += int(np.count_nonzero(scores == best) > 1)
                else:
                    if row["chosen"] != s.pi:
                        raise ValueError(f"Native PI choice mismatch for {s.key}")
                offset += len(s.q)
                confirmed_states += 1
        records[method] = dict(states=confirmed_states, max_feature_error=maximum_x,
                               max_score_error=maximum_scores if method in models else None,
                               exact_best_score_tie_states=score_tie_states if method in models else None,
                               synthetic_tie_checks=5)
        print(f"{method} native parity passed on {confirmed_states} saved states", flush=True)
    save(destination / "native_parity.json", dict(methods=records, remaining_counts=dict(Counter(len(s.q) for s in sample)),
                                        state_ids=[s.key for s in sample]))


def small_solver_checks(binary, catalog, splits, models, *, destination=None):
    destination = OUT if destination is None else destination
    methods = ("pi", *models)
    fixture = ROOT / "tests/fixtures/zero_switch.ssp"
    # A nontrivial small archived original is certified here by the existing exhaustive solver mode.
    instance = next(s.instance for s in splits["train"] if int(catalog[s.instance]["n_jobs"]) == 8)
    branching = ROOT / catalog[instance]["normalized_path"]
    certificate, _ = native(binary, "certify", branching, "pi")
    if certificate.get("status") != "COMPLETE":
        raise ValueError("Small exhaustive objective check did not complete")
    checks = []
    for path, optimum in [(fixture, 0), (branching, certificate["objective"])]:
        for method in methods:
            result, elapsed = native(binary, "paper_pi", path, method, destination=destination)
            if not result.get("proven_optimal") or result.get("objective") != optimum:
                raise ValueError(f"Small known optimum failure for {method}/{path.name}: {result}")
            if method == "pi" and (result["feature_seconds"] or result["inference_seconds"] or result["scored_decisions"]):
                raise ValueError("PI unexpectedly used model inference")
            if method != "pi" and path == branching and not result["scored_decisions"]:
                raise ValueError(f"Small instance did not exercise {method} inference")
            checks.append(dict(instance=path.name, method=method, seconds=elapsed, **result))
    save(destination / "small_solver_checks.json", checks)


SOLVER_LIMIT_SECONDS = 900.0  # Engine::seconds for ordinary paper_pi.
MEMO_LIMIT = 5_000_000       # Engine::maxmemo for ordinary paper_pi.
BENCHMARK_FIELDS = ("round", "original_instance_id", "family", "original_n", "method",
                    "objective", "initial_objective", "proven_optimal", "termination_reason", "wall_seconds",
                    "solver_wall_seconds", "nodes", "feature_seconds", "inference_seconds", "model_load_setup_seconds",
                    "branching_decisions", "scored_decisions", "solver_limit_seconds", "memo_limit", "solver_threads",
                    "normalized_sha256", "error")


def solver_row(binary, parent, method, round_number):
    path = ROOT / parent["normalized_path"]
    result, elapsed = native(binary, "paper_pi", path, method, seconds=SOLVER_LIMIT_SECONDS, memo_limit=MEMO_LIMIT)
    return dict(round=round_number, original_instance_id=parent["instance_id"], family=parent["family"],
                original_n=int(parent["n_jobs"]), method=method, objective=result.get("objective"),
                initial_objective=result.get("initial_objective"), proven_optimal=result.get("proven_optimal", False),
                termination_reason=result.get("termination_reason", result.get("status", "PROCESS_ERROR")),
                wall_seconds=elapsed, solver_wall_seconds=result.get("solver_wall_seconds"), nodes=result.get("tree_nodes"),
                feature_seconds=result.get("feature_seconds"), inference_seconds=result.get("inference_seconds"),
                model_load_setup_seconds=result.get("model_load_setup_seconds"),
                branching_decisions=result.get("branching_decisions"), scored_decisions=result.get("scored_decisions"),
                solver_limit_seconds=SOLVER_LIMIT_SECONDS, memo_limit=MEMO_LIMIT, solver_threads=1,
                normalized_sha256=parent["canonical_sha256"], error=result.get("error"))


def check_objectives(rows):
    results = defaultdict(list)
    for row in rows:
        results[row["original_instance_id"]].append(row)
    for instance, chosen in results.items():
        complete = {row["objective"] for row in chosen if is_solved(row)}
        initial = {row["initial_objective"] for row in chosen if row["initial_objective"] not in ("", None)}
        if len(complete) > 1 or len(initial) > 1:
            raise ValueError(f"Inconsistent optimum or starting solution across methods for {instance}")


def is_solved(row):
    return row["proven_optimal"] in (True, "True")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def run_round(binary, parents, methods, round_number, existing, *, destination=None, run_one=solver_row):
    path = (OUT if destination is None else destination) / "solver_results.csv"
    keys = {(int(row["round"]), row["original_instance_id"], row["method"]) for row in existing}
    with path.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, BENCHMARK_FIELDS)
        if stream.tell() == 0:
            writer.writeheader()
            stream.flush()
        for i, parent in enumerate(parents, 1):
            for method in methods:
                key = (round_number, parent["instance_id"], method)
                if key in keys:
                    continue
                row = run_one(binary, parent, method, round_number)
                writer.writerow(row)
                stream.flush()
                existing.append({k: str(v) if v is not None else "" for k, v in row.items()})
            if i == 1 or i % 5 == 0 or i == len(parents):
                print(f"Benchmark round {round_number}: {i}/{len(parents)} originals", flush=True)
    check_objectives(existing)


def benchmark():
    binary = build_solver()
    splits, data_meta = load_data()
    if data_meta["hashes"] != a1.read(OUT / "data_manifest.json")["hashes"]:
        raise ValueError("Frozen E11 inputs changed since training")
    catalog = catalog_instances()
    models = load_models()
    compare_native(binary, splits, catalog, models)
    small_solver_checks(binary, catalog, splits, models)
    ids = sorted({state.instance for state in splits["test"]})
    parents = []
    for instance in ids:
        parent = catalog[instance]
        if a1.sha(ROOT / parent["normalized_path"]) != parent["canonical_sha256"]:
            raise ValueError(f"Normalized test original changed: {instance}")
        parents.append(parent)
    methods = ("pi", *models)
    # A resume may append rows only for the same frozen binary, models and test cohort.
    manifest = dict(binary_sha256=a1.sha(binary), input_hashes=data_meta["hashes"],
                    model_sha256={m: a1.sha(OUT / "models" / f"{m}.sspmodel") for m in models},
                    original_instances=ids, methods=list(methods), solver_limit_seconds=SOLVER_LIMIT_SECONDS,
                    memo_limit=MEMO_LIMIT, solver_threads=1)
    ledger = OUT / "solver_benchmark_manifest.json"
    path = OUT / "solver_results.csv"
    if ledger.exists() and a1.read(ledger) != manifest:
        raise ValueError("Existing benchmark results were collected with a different frozen configuration")
    if path.exists() and not ledger.exists():
        raise ValueError("Benchmark results are missing their frozen configuration")
    save(ledger, manifest)
    rows = read_csv(path) if path.exists() else []
    run_round(binary, parents, methods, 1, rows)
    first = [r for r in rows if r["round"] == "1"]
    repeat = all(is_solved(r) for r in first) and sum(float(r["wall_seconds"]) for r in first) < SOLVER_LIMIT_SECONDS
    if repeat:
        run_round(binary, list(reversed(parents)), tuple(reversed(methods)), 2, rows)
    print(f"Measured {len(rows)} solver runs; repeat={repeat}", flush=True)
    report()


def paired_summary(rows, *, baseline="pi", methods=METHODS):
    base = {(r["round"], r["original_instance_id"]): r for r in rows if r["method"] == baseline}
    output = []
    for method in (baseline, *methods):
        chosen = [r for r in rows if r["method"] == method]
        if not chosen:
            continue
        wall = [float(r["wall_seconds"]) for r in chosen]
        charged = [t if is_solved(r) else max(t, float(r["solver_limit_seconds"])) for t, r in zip(wall, chosen)]
        paired = [((r["round"], r["original_instance_id"]), r) for r in chosen
                  if (r["round"], r["original_instance_id"]) in base]
        success = [(base[key], r) for key, r in paired if is_solved(base[key]) and is_solved(r)]
        speedups = [float(a["wall_seconds"]) / float(b["wall_seconds"]) for a, b in success]
        node_ratios = [int(b["nodes"]) / int(a["nodes"]) for a, b in success if int(a["nodes"]) > 0]
        base_nodes = sum(int(a["nodes"]) for a, _ in success)
        model_nodes = sum(int(b["nodes"]) for _, b in success)
        wins = losses = ties = 0
        for key, candidate in paired:
            baseline = base[key]
            if is_solved(candidate) != is_solved(baseline):
                result = 1 if is_solved(candidate) else -1
            elif is_solved(candidate):
                a, b = float(candidate["wall_seconds"]), float(baseline["wall_seconds"])
                result = (b > a) - (b < a)
            else:
                result = 0
            wins += result > 0
            losses += result < 0
            ties += result == 0
        timings = {}
        for field in ("feature_seconds", "inference_seconds", "model_load_setup_seconds"):
            timings[field] = math.fsum(float(r[field]) for r in chosen if r[field])
        output.append(dict(method=method, solves=len(chosen), solved=sum(is_solved(r) for r in chosen),
                           elapsed_seconds=math.fsum(wall), charged_seconds=math.fsum(charged),
                           median_seconds=median(wall), jointly_solved=len(success),
                           geomean_speedup=math.exp(math.fsum(map(math.log, speedups)) / len(speedups)) if speedups else None,
                           median_node_ratio=median(node_ratios) if node_ratios else None,
                           total_node_ratio=model_nodes / base_nodes if base_nodes else None,
                           node_pairs=len(node_ratios), wins=wins, losses=losses, ties=ties,
                           timeouts=sum(r["termination_reason"] == "TIME_LIMIT" for r in chosen),
                           failures=sum(not is_solved(r) and r["termination_reason"] != "TIME_LIMIT" for r in chosen),
                           **timings))
    return output


def markdown_table(headers, rows):
    def line(items):
        return "| " + " | ".join(str(item).replace("|", "\\|") for item in items) + " |"
    return "\n".join([line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)])


def fmt(value, digits=3):
    if value in (None, ""):
        return "—"
    return f"{float(value):,.{digits}f}"


def proportion(value):
    return "—" if value in (None, "") else f"{float(value):.2%}"


def report():
    data = a1.read(OUT / "data_manifest.json")
    env = a1.read(OUT / "environment.json")
    timings = a1.read(OUT / "offline_prediction_seconds.json")
    offline_rows = read_csv(OUT / "offline_metrics.csv")
    train_rows = {m: a1.read(OUT / f"training_{m}.json") for m in METHODS
                  if (OUT / f"training_{m}.json").is_file()}
    missing = a1.read(OUT / "training_failures.json")
    measured = read_csv(OUT / "solver_results.csv") if (OUT / "solver_results.csv").is_file() else []
    measurements_by_round = defaultdict(list)
    for row in measured:
        measurements_by_round[row["round"]].append(row)
    manifest = a1.read(OUT / "solver_benchmark_manifest.json") if measured else {}
    measured_methods = set(manifest.get("methods", []))
    expected_pairs = {(instance, method) for instance in manifest.get("original_instances", [])
                      for method in ("pi", *METHODS)}
    full = bool(measurements_by_round) and all(
        len(rows) == len(expected_pairs)
        and {(r["original_instance_id"], r["method"]) for r in rows} == expected_pairs
        for rows in measurements_by_round.values()
    )
    by_round = defaultdict(list)
    for round_id, records in measurements_by_round.items():
        policies = defaultdict(set)
        for r in records:
            policies[r["original_instance_id"]].add(r["method"])
        by_round[round_id] = [r for r in records if policies[r["original_instance_id"]] == measured_methods]
    solver = [r for records in by_round.values() for r in records]
    comparison = paired_summary(solver)
    baseline = next((r for r in comparison if r["method"] == "pi"), None)
    ranking = sorted(comparison, key=lambda r: (-r["solved"], r["elapsed_seconds"])) if full else []
    winning = ranking[0] if ranking else None
    if winning and winning["method"] == "pi":
        verdict = ("**Keep published PI.** It ranked first by proof count and full elapsed solver runtime "
                   "on the frozen test instances.")
    elif winning:
        verdict = (f"**{winning['method']} ranked first** by proof count and full elapsed solver runtime on this "
                   f"cohort. It proved {winning['solved']}/{winning['solves']} cases in {fmt(winning['elapsed_seconds'])} s, "
                   f"versus {baseline['solved']}/{baseline['solves']} in {fmt(baseline['elapsed_seconds'])} s for published PI.")
    else:
        verdict = "**An end-to-end winner is unavailable.** The full five-policy benchmark has yet to be verified."
    lines = [
        "# Depth-1 branching students",
        "",
        verdict,
        "",
        "## Dataset and execution environment",
        "",
        "The training input was the 39,373-state E11 canonical union of the three complete evolving-incumbent "
        "archives. The loader checks candidate IDs, finite features, canonical keys, duplicate equivalence and "
        "original-instance isolation. It opens only the three audited complete-label archives and the E11 assignment. "
        "The 31 model inputs are the repository's ordered inference-time SSP features. The training recipes use seed 42.",
        "",
        markdown_table(["Partition", "States", "Original instances"],
                       [(s, f"{data['split_counts'][s]['states']:,}", data["split_counts"][s]["instances"]) for s in SPLITS]),
        "",
        f"Loading, hashing and validating the data took **{fmt(data['data_preparation_seconds'])} s**, and building shared "
        f"training arrays and the train-only scaler took **{fmt(data['shared_training_preparation_seconds'])} s**. "
        "Per-model training wall time includes any recipe-specific staging and validation during fitting.",
        "",
        f"Training ran on {env['platform']} with {env['cpu']} and {env['logical_cpus']} logical CPUs. "
        f"PyTorch used the CPU with one intra-op and one inter-op thread. CUDA availability was {env['cuda_available']}. "
        f"Extra Trees fitted on all cores and inferred in estimator order on one thread. XGBoost used {env['logical_cpus']} threads. "
        "Native solver runs were sequential and single-threaded.",
        "",
        markdown_table(["Library", "Version"], [(k, v or "unavailable") for k, v in sorted(env["libraries"].items())]),
        "",
        "Exact hashes and feature order are recorded in the manifest. "
        "[Data manifest](data_manifest.json) · [Environment](environment.json) · "
        "[E11 audit](../pi_depth1_dataset_v1/e11_audit/REPORT.md)",
        "",
        "## Training and offline results",
        "",
        markdown_table(["Policy", "Recipe", "Training s", "Validation hit rate", "Selection"],
                       [(m,
                         {"svmrank": "Standardized LinearSVC, C=1, symmetric 10% near-best pairs with equal state mass",
                          "xgboost": "log1p(Q1), depth 5, rate .05, 500-tree ceiling, patience 30",
                          "extratrees": "log1p(Q1), 200 trees, minimum leaf 5",
                          "mlp": "31–64–32–1 ReLU, AdamW, exact-minimum probability mass, patience 10"}[m],
                         fmt(info["training_wall_seconds"]), proportion(info["validation"]["exact_minimum_hit_rate"]),
                         (f"Epoch {info['parameters']['best_epoch']}" if m == "mlp" else
                          f"{info['history']['best_iteration_zero_based'] + 1} trees" if m == "xgboost" else "Fixed recipe"))
                        for m, info in train_rows.items()]),
        "",
        "Model settings, fit histories, and per-partition metrics are recorded in "
        + " · ".join(f"[{m}](training_{m}.json)" for m in train_rows) + ".",
        "",
        markdown_table(["Method", "Split", "States", "Exact-minimum hit", "PI agreement", "Mean regret", "p90 regret",
                        "Mean gain vs PI", "Better / worse than PI", "Batch prediction s"],
                       [(r["method"], r["split"], r["n_states"], proportion(r["exact_minimum_hit_rate"]),
                         proportion(r["pi_agreement"]), proportion(r["regret_mean"]), proportion(r["regret_p90"]),
                         proportion(r["gain_mean"]), f"{fmt(r['pct_better_than_pi'], 2)}% / {fmt(r['pct_worse_than_pi'], 2)}%",
                         fmt(timings.get(f"{r['split']}/{r['method']}")))
                        for r in offline_rows if r["remaining_bin"] == r["family"] == "all"]),
        "",
        "Each offline state has equal weight. Reported regret and gain compare saved continuation costs. "
        "Offline batch prediction timing includes forming the input array and calling the framework predictor. "
        "[Full validation/test metrics by remaining-job bin and family](offline_metrics.csv) · "
        "[Batch timing](offline_prediction_seconds.json)",
        "",
        markdown_table(["Test method", "2–4 jobs", "5–6 jobs", "7–10 jobs", "11–13 jobs"],
                       [(m, *(next((f"{proportion(r['exact_minimum_hit_rate'])} ({r['n_states']})"
                                     for r in offline_rows if r["method"] == m and r["split"] == "test"
                                     and r["family"] == "all" and r["remaining_bin"] == band), "—")
                              for band in ("2-4", "5-6", "7-10", "11-13")))
                        for m in ("pi", *train_rows, "depth1_reference")]),
        "",
        "The depth table gives exact-minimum hit rate and its state count. High remaining-job counts are sparse. "
        "These observations were sampled on archived online trajectories, while each deployed policy changes which "
        "states its own search visits.",
        "",
        "## Native verification and solver benchmark",
        "",
    ]
    if missing:
        lines += ["Training blockers", "", *(f"- {m} — {reason}" for m, reason in missing.items()), ""]
    parity_path = OUT / "native_parity.json"
    if parity_path.is_file():
        parity = a1.read(parity_path)
        lines += [
            markdown_table(["Policy", "Saved states", "Max feature error", "Max score error", "Exact score ties"],
                           [(m, x["states"], f"{x['max_feature_error']:.3g}",
                             "—" if x["max_score_error"] is None else f"{x['max_score_error']:.3g}",
                             x["exact_best_score_tie_states"] if x["exact_best_score_tie_states"] is not None else "—")
                            for m, x in parity["methods"].items()]),
            "",
            "Candidate IDs and chosen jobs matched on every checked saved state. Synthetic tests exercised exact PI "
            "tie preference, smallest-ID fallback, and a strict one-ULP score difference. "
            "[Parity results](native_parity.json) · [Small-instance objective checks](small_solver_checks.json)",
            "",
        ]
    if solver:
        if (OUT / "benchmark_shared_load_observation.json").is_file():
            telemetry = OUT / "benchmark_load_samples.csv"
            load = read_csv(telemetry) if telemetry.is_file() else []
            workers = Counter(int(row["label_generation_workers"]) for row in load if row["label_generation_workers"])
            lines += [
                "The separately launched targeted label-generation campaign was active on the same machine "
                "during this benchmark. Background work can change wall times and makes these results specific "
                "to the observed shared-load conditions. "
                "[Process observation](benchmark_shared_load_observation.json)", "",
            ]
            if workers:
                active = sum(n for count, n in workers.items() if count)
                lines += [
                    f"After concurrent activity was first observed, process sampling at approximately 20-second "
                    f"intervals saw label-generation workers in **{active:,} of {sum(workers.values()):,} samples**. "
                    "Worker counts and the growth of the solver-results file are recorded in the sample log. "
                    "The samples describe measured overlap. Proof counts and node counts provide separate evidence "
                    "about search behavior, and elapsed times retain the observed contention. "
                    "[Load samples](benchmark_load_samples.csv)", "",
                ]
        if not full:
            lines += [
                f"The CSV contains {len(measured):,} measured runs. The comparison uses the {len(solver):,} runs "
                "from instance-round pairs measured by every available method. The full test cohort is incomplete.", "",
            ]
        lines += [
            "Each run used the ordinary `paper_pi` solver with its existing 900 s engine time limit and 5,000,000-entry "
            "memo setting, original numeric order as the feasible incumbent, and the same published PI seed, bounds "
            "and ascending insertion positions. Learned policies changed only the choice of the next job. "
            "With one remaining job, the solver takes the forced choice without scoring. "
            "End-to-end wall time includes one process launch per solve, instance loading and all model overhead. "
            "The repeat reverses both instance and method order. The runner repeats only when every first-round "
            "solve proves optimality and the combined first-round wall time is below one existing per-instance limit.",
            "",
            markdown_table(["Method", "Proven / runs", "Timeouts / failures", "All wall s", "Charged s", "Median s",
                            "Joint proofs", "Paired speedup", "Median nodes / PI (n)", "Wins / losses / ties",
                            "Feature + score s", "Model setup s"],
                           [(r["method"], f"{r['solved']} / {r['solves']}", f"{r['timeouts']} / {r['failures']}",
                             fmt(r["elapsed_seconds"]), fmt(r["charged_seconds"]), fmt(r["median_seconds"]),
                             r["jointly_solved"], fmt(r["geomean_speedup"]),
                             f"{fmt(r['median_node_ratio'])} ({r['node_pairs']})",
                             f"{r['wins']} / {r['losses']} / {r['ties']}",
                             fmt(r["feature_seconds"] + r["inference_seconds"]), fmt(r["model_load_setup_seconds"]))
                            for r in comparison]),
            "",
            "Charged time uses actual elapsed time for proven runs and at least the shared 900 s limit for unproven "
            "runs. Paired speedup is the geometric mean of PI wall time divided by policy wall time on joint proofs. "
            "Node ratios use joint proofs with nonzero PI nodes. Wins prioritize proof success and then lower elapsed "
            "time when both methods prove optimality. Two unproven outcomes count as a tie for that comparison. "
            "[Per-solve data](solver_results.csv) · [Frozen benchmark configuration](solver_benchmark_manifest.json)",
            "",
            markdown_table(["Round", "Method", "Proven / runs", "Wall s", "Native solver s"],
                           [(rnd, r["method"], f"{r['solved']} / {r['solves']}", fmt(r["elapsed_seconds"]),
                             fmt(math.fsum(float(x["solver_wall_seconds"]) for x in by_round[rnd]
                                           if x["method"] == r["method"] and x["solver_wall_seconds"])))
                            for rnd in sorted(by_round) for r in paired_summary(by_round[rnd])]),
            "",
            markdown_table(["Cohort", "Method", "Proven / runs", "Elapsed s", "Paired speedup", "Median nodes / PI"],
                           [(f"{field} {value}", r["method"], f"{r['solved']} / {r['solves']}", fmt(r["elapsed_seconds"]),
                             fmt(r["geomean_speedup"]), fmt(r["median_node_ratio"]))
                            for field in ("family", "original_n") for value in sorted({x[field] for x in solver})
                            for r in paired_summary([x for x in solver if x[field] == value])]),
            "",
            "Node reductions and timing overhead are reported together because a cheaper search tree can still "
            "take longer when model setup, feature extraction or scoring are expensive. On very short solves, "
            "process launch latency contributes to the measured end-to-end time. The benchmark covers the original "
            "instance sizes in the E11 test cohort, so it yields no timing evidence outside those sizes.",
            "",
        ]
        if winning:
            strongest_offline = max(
                (r for r in offline_rows if r["split"] == "test" and r["remaining_bin"] == r["family"] == "all"
                 and r["method"] in METHODS), key=lambda r: float(r["exact_minimum_hit_rate"])
            )
            lines += [
                "The ranking by proof count and then full wall time is " +
                " → ".join(row["method"] for row in ranking) + ".",
                f"Among learned policies, {strongest_offline['method']} had the highest pooled test exact-minimum "
                f"hit rate at {proportion(strongest_offline['exact_minimum_hit_rate'])}. "
                "That statistic does not enter the solver-runtime ranking.", "",
            ]
            for model in comparison:
                if model["method"] == "pi":
                    continue
                node = model["median_node_ratio"]
                lines.append(f"- {model['method']} took {fmt(model['elapsed_seconds'] / baseline['elapsed_seconds'], 2)}× "
                             f"PI's full elapsed time, with median paired node ratio {fmt(node)}, a summed node ratio "
                             f"of {fmt(model['total_node_ratio'])} on joint proofs, and "
                             f"{fmt(model['model_load_setup_seconds'] + model['feature_seconds'] + model['inference_seconds'])} s "
                             f"of measured model overhead.")
            lines.append("")
    else:
        lines += ["No end-to-end solver results are available yet.", ""]
    lines += [
        "## Reproduction", "", "From the repository root in the environment above, run the following commands.", "",
        "```powershell",
        f"$studentPython = '{env['executable']}'",
        "& $studentPython -B -u scripts/run_pi_depth1_students_v1.py train",
        "& $studentPython -B -u scripts/run_pi_depth1_students_v1.py benchmark",
        "& $studentPython -B scripts/run_pi_depth1_students_v1.py report",
        "& $studentPython -B -m unittest discover -s tests -p test_pi_depth1_students_v1.py -v",
        "```", "",
        "[Dependency setup and portable format](README.md) · [Training console](train_console.log) · "
        "[Benchmark console](benchmark_console.log)", "",
    ]
    a1.atomic(OUT / "REPORT.md", "\n".join(lines).encode("utf-8"))
    write_readme(env)


def write_readme(env):
    versions = env["libraries"]
    python_version = env["python"].split()[0]
    packages = " ".join(f"{name}=={versions[name]}" for name in
                        ("numpy", "scipy", "scikit-learn", "joblib", "xgboost") if versions[name])
    torch_index = " --index-url https://download.pytorch.org/whl/cpu" if versions["torch"].endswith("+cpu") else ""
    generator = os.environ.get("CMAKE_GENERATOR")
    build_setup = ""
    if generator == "Ninja":
        build_setup = "\n".join((
            "& $studentPython -m pip install cmake ninja",
            "$env:Path = (Split-Path $studentPython) + [IO.Path]::PathSeparator + $env:Path",
            "$env:CMAKE_GENERATOR = 'Ninja'",
            "",
        ))
    body = f"""# Reproduce the Depth-1 student benchmark

Run from the repository root with Python {python_version} and a C++17 compiler available to CMake. The benchmark uses the exact existing E11 assignments and checks the normalized instance hashes.

The published Extra Trees model files use Git LFS. Run `git lfs pull` to retrieve the fitted Python and native artifacts after cloning.

```powershell
$studentPython = '{env['executable']}'
& $studentPython -m pip install {packages}
& $studentPython -m pip install torch=={versions['torch']}{torch_index}
{build_setup}& $studentPython -B -u scripts/run_pi_depth1_students_v1.py train 2>&1 | Tee-Object -FilePath results/pi_depth1_students_v1/train_console.log
& $studentPython -B -u scripts/run_pi_depth1_students_v1.py benchmark 2>&1 | Tee-Object -FilePath results/pi_depth1_students_v1/benchmark_console.log
& $studentPython -B scripts/run_pi_depth1_students_v1.py report
& $studentPython -B -m unittest discover -s tests -p test_pi_depth1_students_v1.py -v
```

The benchmark builds the Release `ssp_paper` target, runs saved-state parity and small objective checks, and uses the exact original E11 test IDs with the default published PI per-solve settings. A same-configuration rerun resumes from saved rows. To collect independent timings, preserve the existing results and use a fresh copy of the result directory with its frozen model artifacts.

`ssp_paper` accepts a JSON line containing `mode="paper_pi"`, `instance`, and `branching_policy`. The default `pi` requires no artifact. The other four policies take `model_path` pointing to their native artifact.

## Portable model format

All integers and IEEE-754 floating values are little-endian. Each file begins with eight bytes `SSPSTU1\\0`, a uint32 policy ID (1 SVMRank, 2 XGBoost, 3 Extra Trees, 4 MLP), and a uint32 dimension of 31. The 31 feature names follow as uint32 byte lengths plus ASCII bytes.

- SVMRank and MLP store 31 float64 means and 31 positive float64 scales. SVMRank then stores 31 float64 weights. MLP stores row-major float64 weights and output biases for each of the fixed 31→64→32→1 layers, with ReLU between layers.
- XGBoost stores a float32 base score, then the tree list. Extra Trees stores the tree list directly. The list begins with a uint32 tree count. Each tree begins with a uint32 node count and has 20-byte records of three int32 values (feature index, left child, right child) and a float64 split threshold or leaf value. The root has index zero and a feature of −1 marks a leaf.
- Tree feature inputs are rounded to float32, matching both frameworks. XGBoost uses strict less-than splits and sequential float32 accumulation. Extra Trees uses less-than-or-equal splits and the mean of its float64 leaf outputs.
- SVMRank and MLP maximize scores. The tree models minimize predicted log cost. Exact ties prefer the published PI job, then the smallest original job ID.
"""
    a1.atomic(OUT / "README.md", body.encode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("train", "benchmark", "report"))
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.phase == "train":
        train(*load_data())
    elif args.phase == "benchmark":
        benchmark()
    else:
        report()


if __name__ == "__main__":
    main()
