-- ===========================================================================
-- In-database ML, PostgresML-style, built on PL/Python + scikit-learn.
--
--   PostgresML:  SELECT pgml.train('house_prices', 'regression', 'houses', 'price', algorithm => 'xgboost');
--                SELECT pgml.predict('house_prices', ARRAY[...]);
--   MADlib:      SELECT madlib.linregr_train('houses', 'houses_model', 'price', 'ARRAY[1, sqft, ...]');
--   Here:        SELECT * FROM ml.train('house_prices', 'houses', 'price', 'random_forest');
--                SELECT ml.predict('house_prices', to_jsonb(h)) FROM houses h;
--
-- Training data never leaves the database; the fitted model is pickled into
-- a bytea column and loaded (and cached per connection) by ml.predict().
-- ===========================================================================

CREATE TABLE IF NOT EXISTS houses (
    id             serial PRIMARY KEY,
    sqft           int     NOT NULL,
    bedrooms       int     NOT NULL,
    age_years      int     NOT NULL,
    dist_center_km float8  NOT NULL,
    has_garage     bool    NOT NULL,
    price          numeric NOT NULL,
    split          text    NOT NULL CHECK (split IN ('train', 'test'))
);

-- 2,000 synthetic houses. The "true" price formula is non-linear (the value
-- of floor space decays with distance from the centre), so tree models should
-- beat a straight linear regression.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM houses) THEN
        PERFORM setseed(0.42);
        INSERT INTO houses (sqft, bedrooms, age_years, dist_center_km, has_garage, price, split)
        SELECT sqft, bedrooms, age, dist, garage,
               round((60000
                      + 260 * sqft * exp(-dist / 18)
                      + 9000 * bedrooms
                      - 1100 * age
                      + CASE WHEN garage THEN 28000 ELSE 0 END
                      + (random() + random() + random() + random() - 2) * 30000)::numeric, -2),
               CASE WHEN random() < 0.8 THEN 'train' ELSE 'test' END
        FROM (
            SELECT sqft,
                   greatest(1, least(6, round(sqft / 700.0 + random() * 1.5 - 0.5)))::int AS bedrooms,
                   (random() * 90)::int             AS age,
                   round((0.5 + random() * 39.5)::numeric, 1)::float8 AS dist,
                   random() < 0.55                  AS garage
            FROM (SELECT (500 + random() * 3500)::int AS sqft FROM generate_series(1, 2000)) s
        ) g;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS ml.models (
    id         serial PRIMARY KEY,
    project    text        NOT NULL,
    algorithm  text        NOT NULL,
    target     text        NOT NULL,
    features   text[]      NOT NULL,
    metrics    jsonb       NOT NULL,
    model      bytea       NOT NULL,   -- pickled scikit-learn estimator
    created_at timestamptz NOT NULL DEFAULT now()
);

-- ml.train(project, relation, target, algorithm)
-- Uses rows with split = 'train' to fit and split = 'test' to score.
-- Every other numeric/bool column (except id) becomes a feature.
CREATE OR REPLACE FUNCTION ml.train(
    project   text,
    relation  text,
    target    text,
    algorithm text DEFAULT 'random_forest'
) RETURNS TABLE (model_id int, algo text, r2 float8, mae float8,
                 train_rows int, test_rows int, fit_seconds float8)
LANGUAGE plpython3u
AS $$
import json, pickle, time
import numpy as np
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, r2_score

algos = {
    "linear":            lambda: LinearRegression(),
    "random_forest":     lambda: RandomForestRegressor(n_estimators=60, min_samples_leaf=3, random_state=0),
    "gradient_boosting": lambda: GradientBoostingRegressor(n_estimators=200, max_depth=3, random_state=0),
}
if algorithm not in algos:
    plpy.error(f"unknown algorithm {algorithm!r}; pick one of {sorted(algos)}")

rows = plpy.execute(f"SELECT * FROM {plpy.quote_ident(relation)}")
if rows.nrows() == 0:
    plpy.error(f"{relation} is empty")
features = [c for c in rows.colnames() if c not in ("id", target, "split")]

def xy(split):
    rs = [r for r in rows if r["split"] == split]
    X = np.array([[float(r[c]) for c in features] for r in rs])
    y = np.array([float(r[target]) for r in rs])
    return X, y

X_train, y_train = xy("train")
X_test, y_test = xy("test")

model = algos[algorithm]()
t0 = time.perf_counter()
model.fit(X_train, y_train)
fit_seconds = time.perf_counter() - t0
pred = model.predict(X_test)

metrics = {
    "r2": float(r2_score(y_test, pred)),
    "mae": float(mean_absolute_error(y_test, pred)),
    # feature std on the training set, used to make linear coefficients comparable
    "feature_std": dict(zip(features, X_train.std(axis=0).tolist())),
}
plan = plpy.prepare(
    "INSERT INTO ml.models (project, algorithm, target, features, metrics, model) "
    "VALUES ($1, $2, $3, $4, $5, $6) RETURNING id",
    ["text", "text", "text", "text[]", "jsonb", "bytea"])
model_id = plpy.execute(plan, [project, algorithm, target, features,
                               json.dumps(metrics), pickle.dumps(model)])[0]["id"]

return [(model_id, algorithm, metrics["r2"], metrics["mae"],
         len(y_train), len(y_test), fit_seconds)]
$$;

-- The "deployed" model of a project: the one with the best test R².
CREATE OR REPLACE VIEW ml.deployed AS
SELECT DISTINCT ON (project) id, project, algorithm, features, metrics, created_at
FROM ml.models
ORDER BY project, (metrics->>'r2')::float8 DESC, id DESC;

-- ml.predict(project, row) -> float8
-- `row` is any JSON object holding the feature columns, e.g. to_jsonb(h).
CREATE OR REPLACE FUNCTION ml.predict(project text, row_data jsonb)
RETURNS float8
LANGUAGE plpython3u STABLE
AS $$
import json, pickle

if "find" not in SD:
    SD["find"] = plpy.prepare("SELECT id FROM ml.deployed WHERE project = $1", ["text"])
    SD["load"] = plpy.prepare("SELECT features, model FROM ml.models WHERE id = $1", ["int"])
    SD["models"] = {}

found = plpy.execute(SD["find"], [project])
if not found:
    plpy.error(f"no trained model for project {project!r}; run ml.train first")
model_id = found[0]["id"]

if model_id not in SD["models"]:                     # unpickle once per connection
    r = plpy.execute(SD["load"], [model_id])[0]
    SD["models"][model_id] = (r["features"], pickle.loads(r["model"]))
features, model = SD["models"][model_id]

row = json.loads(row_data)
x = [[float(row[f]) for f in features]]
return float(model.predict(x)[0])
$$;

-- ml.feature_importance(project): tree importances, or |coef| x std for linear.
CREATE OR REPLACE FUNCTION ml.feature_importance(project text)
RETURNS TABLE (feature text, importance float8)
LANGUAGE plpython3u STABLE
AS $$
import json, pickle
plan = plpy.prepare(
    "SELECT m.features, m.model, m.metrics FROM ml.models m "
    "JOIN ml.deployed d ON d.id = m.id WHERE d.project = $1", ["text"])
rows = plpy.execute(plan, [project])
if not rows:
    plpy.error(f"no trained model for project {project!r}")
features, model = rows[0]["features"], pickle.loads(rows[0]["model"])
if hasattr(model, "feature_importances_"):
    imp = [float(v) for v in model.feature_importances_]
else:
    std = json.loads(rows[0]["metrics"])["feature_std"]
    imp = [float(abs(c) * std[f]) for c, f in zip(model.coef_, features)]
total = sum(imp) or 1.0
return sorted(((f, v / total) for f, v in zip(features, imp)), key=lambda t: -t[1])
$$;
