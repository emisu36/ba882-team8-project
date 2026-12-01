# Train one game-outcome model from ai_datasets.ml_training_set (built by dbt).
#   Option B: does Polymarket add information beyond the sportsbooks? (nested models)
#   Option A: is each venue (and our model) well calibrated? (reliability bins + ECE on the test set)
# No feature engineering here (team rule): only feature selection, fitted preprocessing
# (impute / scale / one-hot, fit on TRAIN only), a time-based split, and evaluation.
#
# Two modes (same function, same deploy):
#   train   (default): fit + evaluate one config, save model.pkl to GCS, return metrics
#   predict ("mode": "predict"): load a saved model.pkl and score every row of a dbt table
#           (ai_datasets.ml_scoring_set = upcoming games, latest snapshot). Returns the rows;
#           the Airflow DAG writes them to mlops.predictions.
#   walk_forward ("mode": "walk_forward"): honest backtest. For each week, fit on games BEFORE
#           that week only and predict that week's games. Returns one row per game (written to
#           mlops.backtest_predictions by scripts/run_backtest.py).

import io
import os

import functions_framework
import joblib
import numpy as np
import pandas as pd
from google.cloud import bigquery, storage
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, log_loss, roc_auc_score
from sklearn.model_selection import GridSearchCV, TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

GCS_BUCKET = os.environ.get("GCS_BUCKET", "ba882-team8-fall26-ml")
EPS = 1e-6
# Candidate regularization strengths for logistic regression when C = "auto".
# Smaller C = stronger pull toward 50/50; picked by time-ordered cross-validation on TRAIN only.
C_GRID = [0.01, 0.03, 0.1, 0.3, 1.0]

PROBLEMS = {
    "game_outcome": {
        "table": "ai_datasets.ml_training_set",
        "label": "team_won",
        "time_col": "game_date",
        # market prices used directly as forecasts; the model must beat these
        "price_baselines": {"book": "book_mid", "poly": "poly_mid"},
    },
}

FEATURE_SETS = {
    # Option B: nested models. If book_poly beats book_only, Polymarket adds information.
    "book_only": {"num": ["book_logit"], "cat": []},
    "book_poly": {"num": ["book_logit", "poly_logit"], "cat": []},
    "outcome_full": {
        "num": ["book_logit", "poly_logit", "abs_gap", "book_range", "poly_spread",
                "n_books", "book_move", "poly_move", "hours_to_start", "outside_spread"],
        "cat": ["league"],
    },
}


def brier(y, p):
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


def scores(y, p):
    p = np.clip(np.asarray(p, dtype=float), EPS, 1 - EPS)
    out = {"brier": round(brier(y, p), 5), "log_loss": round(float(log_loss(y, p, labels=[0, 1])), 5)}
    out["auc"] = round(float(roc_auc_score(y, p)), 4) if len(set(y)) == 2 else None
    out["accuracy"] = round(float(accuracy_score(y, (p >= 0.5).astype(int))), 4)
    return out


def calibration(y, p, n_bins=10):
    """Option A: reliability bins and expected calibration error (ECE).
    ECE = weighted average gap between predicted probability and actual win rate."""
    y, p = np.asarray(y, dtype=float), np.asarray(p, dtype=float)
    bins = np.minimum((p * n_bins).astype(int), n_bins - 1)
    table, ece = [], 0.0
    for b in range(n_bins):
        m = bins == b
        if m.sum() == 0:
            continue
        gap = float(y[m].mean() - p[m].mean())
        ece += m.mean() * abs(gap)
        table.append({"bin": b, "n": int(m.sum()), "avg_pred": round(float(p[m].mean()), 3),
                      "win_rate": round(float(y[m].mean()), 3)})
    return round(float(ece), 4), table


def paired_t(d):
    """t-statistic for the mean of paired differences d (one value per game)."""
    d = np.asarray(d, dtype=float)
    sd = d.std(ddof=1)
    return round(float(d.mean() / (sd / np.sqrt(len(d)))), 3) if len(d) > 2 and sd > 0 else None


def market_diagnostics(frame, label):
    """Emily's sandbox checks, on every finished game in the table (no model involved):
    - paired Brier: book Brier minus Polymarket Brier per game; > 0 = Polymarket more accurate
    - home bias: actual home win rate minus predicted; < 0 = home teams overpriced"""
    y = frame[label].to_numpy(dtype=float)
    book, poly = frame["book_mid"].to_numpy(dtype=float), frame["poly_mid"].to_numpy(dtype=float)
    d = (book - y) ** 2 - (poly - y) ** 2
    out = {"n_games": int(len(y)),
           "brier_book_minus_poly": round(float(d.mean()), 5), "brier_book_minus_poly_t": paired_t(d)}
    for name, p in [("book", book), ("poly", poly)]:
        e = y - p
        out[f"home_bias_{name}_pts"] = round(float(e.mean() * 100), 2)
        out[f"home_bias_{name}_t"] = paired_t(e)
    return out


def boot_brier_diff(y, p_model, p_base, n=1000, seed=42):
    """95% bootstrap CI for Brier(model) - Brier(baseline) on the test set. Below 0 = model better."""
    y, p_model, p_base = map(np.asarray, (y, p_model, p_base))
    rng, k = np.random.default_rng(seed), len(y)
    diffs = []
    for _ in range(n):
        s = rng.integers(0, k, k)
        diffs.append(brier(y[s], p_model[s]) - brier(y[s], p_base[s]))
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return round(float(lo), 5), round(float(hi), 5)


def build_model(algorithm, hp, num, cat):
    steps = [("num", Pipeline([("impute", SimpleImputer(strategy="constant", fill_value=0)),
                               ("scale", StandardScaler())]), num)]
    if cat:
        steps.append(("cat", OneHotEncoder(handle_unknown="ignore"), cat))
    pre = ColumnTransformer(steps)
    if algorithm == "logistic_regression":
        c = hp.get("C", "auto")
        clf = LogisticRegression(max_iter=hp.get("max_iter", 1000), C=1.0 if c == "auto" else float(c))
    elif algorithm == "gradient_boosting":
        clf = GradientBoostingClassifier(n_estimators=hp.get("n_estimators", 100),
                                         max_depth=hp.get("max_depth", 2),
                                         learning_rate=hp.get("learning_rate", 0.05),
                                         random_state=42)
    else:
        raise ValueError(f"unknown algorithm: {algorithm}")
    return Pipeline([("pre", pre), ("clf", clf)])


def cast_types(df):
    """Type casts only, not features: booleans -> 0/1, BigQuery NUMERIC (Decimal) -> float."""
    for c in df.columns:
        if df[c].dtype == bool or str(df[c].dtype) == "boolean":
            df[c] = df[c].astype("float")
        elif df[c].dtype == object:
            conv = pd.to_numeric(df[c], errors="coerce")
            if conv.notna().sum() == df[c].notna().sum():
                df[c] = conv.astype(float)
    return df


def iso(col):
    return pd.to_datetime(col, utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def predict(b):
    """Batch inference: score every row of the scoring table with a saved model."""
    if not b.get("artifact") or not b.get("gcp_project"):
        return {"error": "predict needs artifact (gs://...) and gcp_project"}, 400
    bucket, path = b["artifact"].replace("gs://", "").split("/", 1)
    art = joblib.load(io.BytesIO(storage.Client().bucket(bucket).blob(path).download_as_bytes()))

    table = b.get("table", "ai_datasets.ml_scoring_set")
    bq = bigquery.Client(project=b["gcp_project"])
    df = cast_types(bq.query(f"SELECT * FROM `{b['gcp_project']}.{table}`").to_dataframe())
    if df.empty:
        return {"n": 0, "predictions": []}, 200

    p = art["model"].predict_proba(df[art["features"]])[:, 1]
    out = pd.DataFrame({
        "league": df["league"], "game_date": df["game_date"].astype(str),
        "matchup_code": df["matchup_code"], "team_code": df["team_code"],
        "snapshot_hour": iso(df["snapshot_hour"]), "commence_ts": iso(df["commence_ts"]),
        "book_mid": df["book_mid"].round(4), "poly_mid": df["poly_mid"].round(4),
        "p_model": np.round(p, 4),
    })
    return {"n": int(len(out)), "predictions": out.to_dict("records")}, 200


def fit_model(algorithm, hp, fs, train, label):
    """Fit one config on time-sorted training rows; C picked by time-series CV if C = "auto"."""
    cols = fs["num"] + fs["cat"]
    model = build_model(algorithm, hp, fs["num"], fs["cat"])
    if algorithm == "logistic_regression" and hp.get("C", "auto") == "auto":
        search = GridSearchCV(model, {"clf__C": C_GRID}, scoring="neg_log_loss",
                              cv=TimeSeriesSplit(n_splits=4))
        search.fit(train[cols], train[label])
        return search.best_estimator_, float(search.best_params_["clf__C"])
    model.fit(train[cols], train[label])
    return model, None


def walk_forward(b):
    """Weekly walk-forward backtest: train on all games before week W, predict week W."""
    prob = PROBLEMS[b.get("problem", "game_outcome")]
    fs = FEATURE_SETS[b.get("feature_set", "book_only")]
    algorithm = b.get("algorithm", "logistic_regression")
    hp = b.get("hyperparameters", {"C": "auto"})
    min_train = int(b.get("min_train", 100))
    label, time_col, cols = prob["label"], prob["time_col"], fs["num"] + fs["cat"]

    bq = bigquery.Client(project=b["gcp_project"])
    df = cast_types(bq.query(f"SELECT * FROM `{b['gcp_project']}.{prob['table']}`").to_dataframe())
    t = pd.to_datetime(df[time_col])
    df["_week"] = (t - pd.to_timedelta(t.dt.weekday, unit="D")).dt.normalize()   # Monday

    rows, weeks = [], []
    for w in sorted(df["_week"].unique()):
        train = df[df["_week"] < w].sort_values(time_col)
        test = df[df["_week"] == w]
        if len(train) < min_train or train[label].nunique() < 2 or test.empty:
            continue
        model, c = fit_model(algorithm, hp, fs, train, label)
        p = model.predict_proba(test[cols])[:, 1]
        y = test[label].to_numpy()
        weeks.append({"week_start": str(pd.Timestamp(w).date()), "n_train": int(len(train)),
                      "n_test": int(len(test)), "chosen_C": c,
                      "brier_model": round(brier(y, p), 4),
                      "brier_book": round(brier(y, test["book_mid"]), 4),
                      "brier_poly": round(brier(y, test["poly_mid"]), 4)})
        part = pd.DataFrame({
            "league": test["league"], "game_date": test[time_col].astype(str),
            "matchup_code": test["matchup_code"], "team_code": test["team_code"],
            "snapshot_hour": iso(test["snapshot_hour"]), "commence_ts": iso(test["commence_ts"]),
            "book_mid": test["book_mid"].round(4), "poly_mid": test["poly_mid"].round(4),
            "p_model": np.round(p, 4), "team_won": test[label].astype(int),
            "week_start": str(pd.Timestamp(w).date()),
            "train_end": str(pd.to_datetime(train[time_col]).max().date()),
            "n_train": int(len(train)), "chosen_C": c})
        rows.extend(part.to_dict("records"))
    return {"n": len(rows), "weeks": weeks, "rows": rows}, 200


@functions_framework.http
def task(request):
    """
    Predict mode JSON body: mode="predict", artifact (gs://.../model.pkl), gcp_project,
                            table (default ai_datasets.ml_scoring_set)
    Train mode JSON body: run_id, model_id, dataset_id, gcp_project, problem, feature_set,
               algorithm, hyperparameters, test_days (default 14),
               train_end (optional YYYY-MM-DD: train on games up to this date and test on the
                          following test_days, for walk-forward backtests)
    """
    b = request.get_json(silent=True) or {}
    if b.get("mode") == "predict":
        return predict(b)
    if b.get("mode") == "walk_forward":
        if not b.get("gcp_project"):
            return {"error": "walk_forward needs gcp_project"}, 400
        return walk_forward(b)
    need = ["run_id", "model_id", "dataset_id", "gcp_project", "problem", "feature_set"]
    if not all(b.get(k) for k in need):
        return {"error": f"missing one of {need}"}, 400

    prob = PROBLEMS[b["problem"]]
    fs = FEATURE_SETS[b["feature_set"]]
    algorithm = b.get("algorithm", "logistic_regression")
    hp = b.get("hyperparameters", {})
    test_days = int(b.get("test_days", 14))
    label, time_col = prob["label"], prob["time_col"]

    # ---- load (no SQL logic, just the dbt table) ----
    bq = bigquery.Client(project=b["gcp_project"])
    df = bq.query(f"SELECT * FROM `{b['gcp_project']}.{prob['table']}`").to_dataframe()
    if df.empty:
        return {"error": f"{prob['table']} is empty"}, 400
    df = cast_types(df)

    # ---- time-based split: newest test_days are the test set ----
    t = pd.to_datetime(df[time_col])
    if b.get("train_end"):                       # backtest: fixed cutoff in the past
        cutoff = pd.Timestamp(b["train_end"])
        train, test = df[t <= cutoff], df[(t > cutoff) & (t <= cutoff + pd.Timedelta(days=test_days))]
    else:                                         # normal: newest test_days are the test set
        cutoff = t.max() - pd.Timedelta(days=test_days)
        train, test = df[t <= cutoff], df[t > cutoff]
    if len(train) < 50 or len(test) < 20 or train[label].nunique() < 2:
        return {"error": f"not enough data: train={len(train)} test={len(test)}"}, 400

    cols = fs["num"] + fs["cat"]
    train = train.sort_values(time_col)          # time order, so CV folds never look ahead
    model = build_model(algorithm, hp, fs["num"], fs["cat"])
    chosen = {}
    if algorithm == "logistic_regression" and hp.get("C", "auto") == "auto":
        # pick C with time-series CV inside the training data (test set untouched)
        search = GridSearchCV(model, {"clf__C": C_GRID}, scoring="neg_log_loss",
                              cv=TimeSeriesSplit(n_splits=4))
        search.fit(train[cols], train[label])
        model = search.best_estimator_
        chosen = {"chosen_C": float(search.best_params_["clf__C"]),
                  "cv_log_loss_by_C": {str(c): round(float(-v), 5) for c, v in
                                       zip(C_GRID, search.cv_results_["mean_test_score"])}}
    else:
        model.fit(train[cols], train[label])
    p_model = model.predict_proba(test[cols])[:, 1]
    y = test[label].to_numpy()

    # ---- metrics: model vs baselines on the SAME test rows ----
    metrics = {"n_train": int(len(train)), "n_test": int(len(test)),
               "train_end": str(cutoff.date()), "test_end": str(pd.to_datetime(test[time_col]).max().date()),
               "test_positive_rate": round(float(y.mean()), 4)}
    metrics.update(scores(y, p_model))
    metrics.update(chosen)

    base_rate = np.full(len(y), train[label].mean())          # "no skill" baseline
    metrics["baseline_base_rate"] = scores(y, base_rate)
    for name, col in prob["price_baselines"].items():
        metrics[f"baseline_{name}"] = scores(y, test[col])
    ref = test["book_mid"] if "book" in prob["price_baselines"] else base_rate
    metrics["ref_baseline"] = "book" if "book" in prob["price_baselines"] else "base_rate"
    metrics["brier_minus_ref"] = round(metrics["brier"] - brier(y, ref), 5)
    metrics["brier_minus_ref_ci95"] = boot_brier_diff(y, p_model, ref)
    metrics["beats_ref"] = metrics["brier_minus_ref_ci95"][1] < 0   # whole CI below 0

    # Option A: calibration of the model and of each venue on the same test games
    metrics["ece"], metrics["calibration_bins"] = calibration(y, p_model)
    for name, col in prob["price_baselines"].items():
        metrics[f"baseline_{name}"]["ece"] = calibration(y, test[col])[0]

    # Brier by league on the test set (model and both venues)
    metrics["brier_by_league"] = {
        lg: {"n": int(len(g)),
             "model": round(brier(g[label], p_model[test["league"].to_numpy() == lg]), 4),
             "book": round(brier(g[label], g["book_mid"]), 4),
             "poly": round(brier(g[label], g["poly_mid"]), 4)}
        for lg, g in test.groupby("league")}

    # market-level checks (same for every config): all finished games, and the test window
    metrics["market_all_games"] = market_diagnostics(df, label)
    metrics["market_test_window"] = market_diagnostics(test, label)

    # coefficients (logistic regression only) for interpretation
    if algorithm == "logistic_regression":
        names = model.named_steps["pre"].get_feature_names_out()
        coefs = model.named_steps["clf"].coef_[0]
        metrics["coefficients"] = {n: round(float(c), 4) for n, c in zip(names, coefs)}

    # ---- final model for production ----
    # Metrics above come from the held-out test set. The saved file is refit on ALL finished
    # games with the same settings (same chosen C), so predictions use the newest data.
    # Backtests (train_end set) keep the train-only model.
    if b.get("train_end"):
        final, metrics["artifact_fit_on"] = model, "train_only"
        metrics["n_fit"] = int(len(train))
    else:
        full = df.sort_values(time_col)
        final = clone(model).fit(full[cols], full[label])
        metrics["artifact_fit_on"], metrics["n_fit"] = "all_games", int(len(full))

    # ---- save artifact ----
    buf = io.BytesIO()
    joblib.dump({"model": final, "features": cols, "problem": b["problem"]}, buf)
    buf.seek(0)
    path = (f"models/model_id={b['model_id']}/dataset_id={b['dataset_id']}/"
            f"run_id={b['run_id']}/model.pkl")
    storage.Client().bucket(GCS_BUCKET).blob(path).upload_from_file(buf)

    return {"run_id": b["run_id"], "artifact": f"gs://{GCS_BUCKET}/{path}", "metrics": metrics}, 200
