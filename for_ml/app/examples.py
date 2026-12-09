"""The examples shown in the UI: one tab per extension.

Each example is plain SQL, editable in the browser. `:name` placeholders are
bound from `params` (type: text | number | int | bool | select). `viz` tells
the page how to draw the result next to the table:

    bars     label, value
    line     x, y (list of columns) or x, y + series (a column that splits lines),
             dots (optional column: draw a marker where it is not null)
    scatter  x, y, color (optional category column), label, diagonal (y = x guide)
    map      lon/lat columns and/or a geojson column, label, color, highlight;
             a map example with lon/lat params moves its search point on click

`autorun` (default true): run the example as soon as it is opened.
"""

NYC = {"lon": -73.9855, "lat": 40.7580}  # Times Square

PGVECTOR = {
    "id": "pgvector",
    "title": "pgvector",
    "subtitle": "Vector search",
    "intro": (
        "<p><b>pgvector</b> adds a <code>vector(n)</code> column type, distance operators "
        "(<code>&lt;-&gt;</code> L2, <code>&lt;=&gt;</code> cosine, <code>&lt;#&gt;</code> negative inner product) "
        "and approximate-nearest-neighbour indexes (HNSW, IVFFlat). Embeddings sit next to the rest of your data, "
        "so a semantic search can also filter, join and paginate like any other query.</p>"
        "<p>Every recipe's description was embedded with a 384-dim model (bge-small). "
        "<code>embed(text)</code> is a <b>PL/Python</b> function that calls the embedding service, "
        "so the whole search is one SQL statement.</p>"
    ),
    "examples": [
        {
            "id": "semantic",
            "title": "Semantic search",
            "blurb": "Find recipes by <i>meaning</i>, not shared words. Try “something spicy”, "
                     "“slow cooked meat for a lazy Sunday” or “comfort food”. Small embedding models have "
                     "limits too: “a lot of heat” gets read as temperature.",
            "params": [{"name": "q", "label": "Question", "type": "text",
                        "value": "a hot soup for when I have a cold"}],
            "sql": """\
-- Embed the question, then rank recipes by cosine distance (<=>).
WITH query AS (SELECT embed(:q) AS v)
SELECT r.name,
       r.cuisine,
       round((1 - (r.embedding <=> query.v))::numeric, 3) AS similarity
FROM recipes r, query
ORDER BY r.embedding <=> query.v
LIMIT 8;""",
            "viz": {"type": "bars", "label": "name", "value": "similarity"},
        },
        {
            "id": "keyword",
            "title": "Compare: keyword search",
            "blurb": "The same question with classic full-text search. Every word must appear in the text, "
                     "so a natural question finds nothing. Try “soup” or “noodles” to see it work.",
            "params": [{"name": "q", "label": "Question", "type": "text",
                        "value": "a hot soup for when I have a cold"}],
            "sql": """\
-- Built-in full-text search: every (stemmed) word must appear.
SELECT name,
       cuisine,
       ts_rank(to_tsvector('english', name || ' ' || description),
               websearch_to_tsquery('english', :q)) AS rank
FROM recipes
WHERE to_tsvector('english', name || ' ' || description)
      @@ websearch_to_tsquery('english', :q)
ORDER BY rank DESC
LIMIT 8;""",
            "viz": {"type": "bars", "label": "name", "value": "rank"},
        },
        {
            "id": "hybrid",
            "title": "Hybrid: vectors + SQL filters",
            "blurb": "The real win of vectors <i>in</i> Postgres: combine similarity with ordinary "
                     "<code>WHERE</code> clauses, joins and constraints in one query.",
            "params": [
                {"name": "q", "label": "Question", "type": "text", "value": "something spicy"},
                {"name": "max_minutes", "label": "Max minutes", "type": "int", "value": 30},
                {"name": "vegetarian_only", "label": "Vegetarian only", "type": "bool", "value": False},
            ],
            "sql": """\
WITH query AS (SELECT embed(:q) AS v)
SELECT r.name,
       r.minutes,
       r.vegetarian,
       round((1 - (r.embedding <=> query.v))::numeric, 3) AS similarity
FROM recipes r, query
WHERE r.minutes <= :max_minutes::int
  AND (r.vegetarian OR NOT :vegetarian_only::bool)
ORDER BY r.embedding <=> query.v
LIMIT 8;""",
            "viz": {"type": "bars", "label": "name", "value": "similarity"},
        },
        {
            "id": "more_like_this",
            "title": "More like this",
            "blurb": "Use a stored embedding as the query vector: a recommendation in one self-join.",
            "params": [{"name": "name", "label": "Recipe", "type": "text", "value": "Pad Thai"}],
            "sql": """\
SELECT b.name,
       b.cuisine,
       round((1 - (a.embedding <=> b.embedding))::numeric, 3) AS similarity
FROM recipes a
JOIN recipes b ON b.id <> a.id
WHERE a.name = :name
ORDER BY b.embedding <=> a.embedding
LIMIT 6;""",
            "viz": {"type": "bars", "label": "name", "value": "similarity"},
        },
        {
            "id": "operators",
            "title": "Vectors & operators",
            "blurb": "A vector is just a column value. The three distance operators on toy vectors, "
                     "next to a real 384-dim embedding.",
            "params": [],
            "sql": """\
SELECT name,
       vector_dims(embedding)                          AS dims,
       round(vector_norm(embedding)::numeric, 3)       AS norm,  -- bge vectors are unit length
       '[1,2,3]'::vector <-> '[3,2,1]'                 AS l2_distance,
       '[1,2,3]'::vector <=> '[3,2,1]'                 AS cosine_distance,
       '[1,2,3]'::vector <#> '[3,2,1]'                 AS neg_inner_product,
       left(embedding::text, 40) || '…'                AS embedding
FROM recipes
ORDER BY id
LIMIT 5;""",
            "viz": None,
        },
        {
            "id": "hnsw",
            "title": "The HNSW index at work",
            "blurb": "On 50,000 random 64-dim vectors, <code>ORDER BY … &lt;-&gt; … LIMIT</code> uses the HNSW "
                     "index instead of scanning every row. <code>hnsw.ef_search</code> trades recall for speed; "
                     "remove the index hint (<code>SET LOCAL enable_indexscan = off</code>) to compare with an exact scan.",
            "params": [],
            "sql": """\
SET LOCAL hnsw.ef_search = 40;
-- SET LOCAL enable_indexscan = off;   -- uncomment: exact (sequential) search instead
EXPLAIN (ANALYZE, COSTS OFF)
SELECT id
FROM random_vectors
ORDER BY v <-> (SELECT v FROM random_vectors WHERE id = 1)
LIMIT 10;""",
            "viz": None,
        },
    ],
}

POSTGIS = {
    "id": "postgis",
    "title": "PostGIS",
    "subtitle": "Geospatial",
    "intro": (
        "<p><b>PostGIS</b> adds <code>geometry</code> and <code>geography</code> types, hundreds of spatial "
        "functions (<code>ST_DWithin</code>, <code>ST_Contains</code>, <code>ST_Buffer</code>…) and GiST indexes. "
        "<code>geography</code> measures on the earth's surface, so distances are in metres.</p>"
        "<p>The data is 45 Manhattan / Brooklyn places (the cafés are made up) and six rough neighbourhood "
        "outlines. <b>Click the map</b> to move the search point.</p>"
    ),
    "examples": [
        {
            "id": "radius",
            "title": "Within a radius",
            "blurb": "Everything within N metres of a point, nearest first. <code>ST_DWithin</code> on "
                     "<code>geography</code> uses the GiST index.",
            "params": [
                {"name": "lon", "label": "Longitude", "type": "number", "value": NYC["lon"]},
                {"name": "lat", "label": "Latitude", "type": "number", "value": NYC["lat"]},
                {"name": "radius_m", "label": "Radius (m)", "type": "number", "value": 800},
            ],
            "sql": """\
WITH here AS (
    SELECT ST_SetSRID(ST_MakePoint(:lon::float8, :lat::float8), 4326)::geography AS g
)
SELECT p.name,
       p.kind,
       round(ST_Distance(p.geom, here.g)) AS meters,
       ST_X(p.geom::geometry) AS lon,
       ST_Y(p.geom::geometry) AS lat
FROM places p, here
WHERE ST_DWithin(p.geom, here.g, :radius_m::float8)
ORDER BY meters;""",
            "viz": {"type": "map", "lon": "lon", "lat": "lat", "label": "name", "radius": "radius_m"},
        },
        {
            "id": "knn",
            "title": "K nearest cafés",
            "blurb": "The <code>&lt;-&gt;</code> operator in <code>ORDER BY</code> is an index-assisted "
                     "k-nearest-neighbour search: no radius needed.",
            "params": [
                {"name": "lon", "label": "Longitude", "type": "number", "value": -73.9973},
                {"name": "lat", "label": "Latitude", "type": "number", "value": 40.7308},
                {"name": "k", "label": "k", "type": "int", "value": 5},
            ],
            "sql": """\
WITH here AS (
    SELECT ST_SetSRID(ST_MakePoint(:lon::float8, :lat::float8), 4326)::geography AS g
)
SELECT p.name,
       round(ST_Distance(p.geom, here.g)) AS meters,
       ST_X(p.geom::geometry) AS lon,
       ST_Y(p.geom::geometry) AS lat
FROM places p, here
WHERE p.kind = 'cafe'
ORDER BY p.geom <-> here.g
LIMIT :k::int;""",
            "viz": {"type": "map", "lon": "lon", "lat": "lat", "label": "name", "spokes": True},
        },
        {
            "id": "contains",
            "title": "Point in polygon & spatial join",
            "blurb": "Which neighbourhood contains the point, how many places fall in each "
                     "(a join <i>on a spatial predicate</i>), and each area in km².",
            "params": [
                {"name": "lon", "label": "Longitude", "type": "number", "value": NYC["lon"]},
                {"name": "lat", "label": "Latitude", "type": "number", "value": NYC["lat"]},
            ],
            "sql": """\
SELECT n.name,
       ST_Contains(n.geom, ST_SetSRID(ST_MakePoint(:lon::float8, :lat::float8), 4326)) AS contains_point,
       count(p.id)                                                AS places,
       round((ST_Area(n.geom::geography) / 1e6)::numeric, 2)      AS area_km2,
       ST_AsGeoJSON(n.geom)                                       AS geojson
FROM neighborhoods n
LEFT JOIN places p ON ST_Intersects(n.geom, p.geom::geometry)
GROUP BY n.id
ORDER BY contains_point DESC, places DESC;""",
            "viz": {"type": "map", "geojson": "geojson", "label": "name", "highlight": "contains_point"},
        },
        {
            "id": "route",
            "title": "Build & measure a route",
            "blurb": "Turn an ordered list of stops into a line with <code>ST_MakeLine</code> and measure its "
                     "length on the globe. Edit the array to plan your own walk.",
            "params": [],
            "sql": """\
WITH stops AS (
    SELECT p.name, p.geom::geometry AS geom, s.ord
    FROM unnest(ARRAY['Battery Park', 'Wall Street', 'Brooklyn Bridge',
                      'Washington Square Park', 'Union Square', 'Flatiron Building',
                      'Empire State Building', 'Times Square', 'Bethesda Terrace'])
         WITH ORDINALITY AS s(name, ord)
    JOIN places p USING (name)
)
SELECT string_agg(name, ' → ' ORDER BY ord)                                        AS route,
       count(*)                                                                    AS stops,
       round((ST_Length(ST_MakeLine(geom ORDER BY ord)::geography) / 1000)::numeric, 2) AS km,
       ST_AsGeoJSON(ST_MakeLine(geom ORDER BY ord))                                AS geojson
FROM stops;""",
            "viz": {"type": "map", "geojson": "geojson", "label": "route"},
        },
        {
            "id": "buffer",
            "title": "Buffers: cafés near each park",
            "blurb": "<code>ST_Buffer</code> draws a 400 m zone around each park; "
                     "<code>ST_DWithin</code> counts the cafés inside it.",
            "params": [{"name": "meters", "label": "Buffer (m)", "type": "number", "value": 400}],
            "sql": """\
SELECT park.name                                             AS park,
       count(cafe.id)                                        AS cafes,
       string_agg(cafe.name, ', ' ORDER BY ST_Distance(park.geom, cafe.geom)) AS nearby,
       ST_AsGeoJSON(ST_Buffer(park.geom, :meters::float8))   AS geojson
FROM places park
LEFT JOIN places cafe
       ON cafe.kind = 'cafe' AND ST_DWithin(park.geom, cafe.geom, :meters::float8)
WHERE park.kind = 'park'
GROUP BY park.id
ORDER BY cafes DESC, park;""",
            "viz": {"type": "map", "geojson": "geojson", "label": "park"},
        },
    ],
}

SENSOR_OPTIONS = [{"value": 1, "label": "greenhouse"}, {"value": 2, "label": "office"},
                  {"value": 3, "label": "warehouse"}]

TIMESCALE = {
    "id": "timescale",
    "title": "TimescaleDB",
    "subtitle": "Time series",
    "intro": (
        "<p><b>TimescaleDB</b> turns a table into a <i>hypertable</i>: rows are partitioned by time into "
        "chunks automatically, and you get <code>time_bucket</code>, gap filling, continuous aggregates "
        "(incrementally-refreshed rollups) and columnar compression, still queried with plain SQL.</p>"
        "<p>The data is 14 days of 1-minute readings from three temperature sensors (~60k rows), "
        "regenerated on start-up so it always ends <i>now</i>. It includes a few spikes and a 2-hour outage.</p>"
    ),
    "examples": [
        {
            "id": "bucket",
            "title": "time_bucket",
            "blurb": "Downsample raw readings into buckets of any width: try <code>15 minutes</code>, "
                     "<code>6 hours</code> or <code>1 day</code>.",
            "params": [
                {"name": "bucket", "label": "Bucket", "type": "text", "value": "1 hour"},
                {"name": "days", "label": "Last N days", "type": "int", "value": 3},
            ],
            "sql": """\
SELECT time_bucket(:bucket::text::interval, r.time) AS bucket,
       s.name                                      AS sensor,
       round(avg(r.temperature)::numeric, 2)       AS avg_temp
FROM readings r
JOIN sensors s ON s.id = r.sensor_id
WHERE r.time > now() - make_interval(days => :days::int)
GROUP BY bucket, sensor
ORDER BY bucket;""",
            "viz": {"type": "line", "x": "bucket", "y": ["avg_temp"], "series": "sensor", "unit": "°C"},
        },
        {
            "id": "cagg",
            "title": "Continuous aggregate",
            "blurb": "<code>readings_hourly</code> is a materialized hourly rollup that TimescaleDB keeps "
                     "up to date incrementally. Querying it scans ~1k rows instead of ~60k.",
            "params": [{"name": "sensor", "label": "Sensor", "type": "select", "value": 1,
                        "options": SENSOR_OPTIONS}],
            "sql": """\
-- CREATE MATERIALIZED VIEW readings_hourly WITH (timescaledb.continuous) AS
--   SELECT time_bucket('1 hour', time) AS bucket, sensor_id, avg(temperature) AS avg_temp, ...
SELECT time_bucket('6 hours', bucket)     AS period,
       round(min(min_temp)::numeric, 1)   AS min_temp,
       round(avg(avg_temp)::numeric, 1)   AS avg_temp,
       round(max(max_temp)::numeric, 1)   AS max_temp,
       sum(n)                             AS raw_rows
FROM readings_hourly
WHERE sensor_id = :sensor::int
GROUP BY period
ORDER BY period;""",
            "viz": {"type": "line", "x": "period", "y": ["max_temp", "avg_temp", "min_temp"], "unit": "°C"},
        },
        {
            "id": "gapfill",
            "title": "Gap filling",
            "blurb": "The greenhouse sensor went offline for 2 hours. <code>time_bucket_gapfill</code> emits "
                     "the missing buckets; <code>locf</code> carries the last value forward, "
                     "<code>interpolate</code> draws a straight line.",
            "params": [],
            "sql": """\
-- locf() / interpolate() must be the outermost call in their column.
SELECT time_bucket_gapfill('10 minutes', time)   AS bucket,
       avg(temperature)                          AS raw,
       locf(avg(temperature))                    AS locf,
       interpolate(avg(temperature))             AS interpolated
FROM readings
WHERE sensor_id = 1
  AND time >= now() - interval '2 days 6 hours'
  AND time <  now() - interval '1 day 22 hours'
GROUP BY bucket
ORDER BY bucket;""",
            "viz": {"type": "line", "x": "bucket", "y": ["raw", "locf", "interpolated"], "unit": "°C"},
        },
        {
            "id": "chunks",
            "title": "Hypertable chunks",
            "blurb": "Under the hood a hypertable is a set of 1-day child tables. Chunks older than 3 days were "
                     "converted to the columnstore (compressed); a time filter only touches the chunks it needs.",
            "params": [],
            "sql": """\
SELECT chunk_name,
       range_start,
       range_end,
       is_compressed,
       pg_size_pretty(pg_total_relation_size(format('%I.%I', chunk_schema, chunk_name)::regclass)) AS size
FROM timescaledb_information.chunks
WHERE hypertable_name = 'readings'
ORDER BY range_start DESC;""",
            "viz": None,
        },
        {
            "id": "compression",
            "title": "Compression ratio",
            "blurb": "Columnar storage segmented by <code>sensor_id</code>: similar values sit together and "
                     "compress very well.",
            "params": [],
            "sql": """\
SELECT number_compressed_chunks                          AS compressed_chunks,
       total_chunks,
       pg_size_pretty(before_compression_total_bytes)    AS before,
       pg_size_pretty(after_compression_total_bytes)     AS after,
       round(before_compression_total_bytes::numeric
             / nullif(after_compression_total_bytes, 0), 1) AS ratio
FROM hypertable_compression_stats('readings');""",
            "viz": None,
        },
        {
            "id": "last",
            "title": "first() / last()",
            "blurb": "Time-series aggregates: the earliest and latest value per group, by time.",
            "params": [],
            "sql": """\
SELECT s.name                                    AS sensor,
       round(first(temperature, time)::numeric, 1) AS first_temp,
       min(time)                                   AS first_at,
       round(last(temperature, time)::numeric, 1)  AS latest_temp,
       max(time)                                   AS latest_at,
       count(*)                                    AS readings
FROM readings r
JOIN sensors s ON s.id = r.sensor_id
GROUP BY s.name
ORDER BY s.name;""",
            "viz": None,
        },
    ],
}

INDB_ML = {
    "id": "ml",
    "title": "In-DB ML",
    "subtitle": "PostgresML / MADlib style",
    "intro": (
        "<p><b>PostgresML</b> and <b>MADlib</b> train and run models <i>inside</i> the database: "
        "<code>pgml.train(…)</code>, <code>pgml.predict(…)</code>, <code>madlib.linregr_train(…)</code>. "
        "Neither builds on <code>postgres:16-alpine</code>: PostgresML ships its own Ubuntu-based image "
        "(Rust + Python + GPU libraries), and MADlib doesn't support PostgreSQL 16.</p>"
        "<p>So this tab rebuilds the same idea in ~100 lines of <b>PL/Python + scikit-learn</b> "
        "(<code>app/sql/40_ml.sql</code>): <code>ml.train()</code> fits on the rows where "
        "<code>split = 'train'</code> and stores the pickled model in a table. <code>ml.predict()</code> scores "
        "any row with the best model. The data never leaves Postgres.</p>"
        "<pre>-- PostgresML equivalent\nSELECT pgml.train('house_prices', 'regression', 'houses', 'price', algorithm => 'xgboost');\n"
        "SELECT pgml.predict('house_prices', (sqft, bedrooms, age_years, dist_center_km, has_garage)) FROM houses;</pre>"
    ),
    "examples": [
        {
            "id": "data",
            "title": "The training data",
            "blurb": "2,000 synthetic houses. Price per sqft drops with distance from the centre, "
                     "a non-linear effect that a linear model will miss.",
            "params": [],
            "sql": """\
SELECT sqft,
       price,
       CASE WHEN dist_center_km < 10 THEN 'central (< 10 km)'
            ELSE 'outer (≥ 10 km)' END AS location
FROM houses
ORDER BY id;""",
            "viz": {"type": "scatter", "x": "sqft", "y": "price", "color": "location"},
        },
        {
            "id": "train",
            "title": "Train a model",
            "blurb": "Train each algorithm in turn and compare test-set R² and mean absolute error. "
                     "Training runs inside the Postgres backend process.",
            "params": [{"name": "algorithm", "label": "Algorithm", "type": "select", "value": "gradient_boosting",
                        "options": [{"value": "linear", "label": "linear regression"},
                                    {"value": "random_forest", "label": "random forest"},
                                    {"value": "gradient_boosting", "label": "gradient boosting"}]}],
            "sql": """\
SELECT * FROM ml.train(
    project   => 'house_prices',
    relation  => 'houses',
    target    => 'price',
    algorithm => :algorithm
);""",
            "viz": None,
            "autorun": False,  # every run adds a model; run it on purpose
        },
        {
            "id": "registry",
            "title": "Model registry",
            "blurb": "Models are rows. The best one by test R² is “deployed” (a view) and used by "
                     "<code>ml.predict</code>.",
            "params": [],
            "sql": """\
SELECT m.id,
       m.algorithm,
       round((m.metrics->>'r2')::numeric, 4)  AS r2,
       round((m.metrics->>'mae')::numeric)    AS mae,
       d.id IS NOT NULL                       AS deployed,
       pg_size_pretty(length(m.model)::bigint) AS pickled_size,
       m.created_at
FROM ml.models m
LEFT JOIN ml.deployed d ON d.id = m.id
WHERE m.project = 'house_prices'
ORDER BY m.id DESC;""",
            "viz": None,
        },
        {
            "id": "predict",
            "title": "Predict in a SELECT",
            "blurb": "Score held-out rows inline. Points on the diagonal are perfect predictions.",
            "params": [{"name": "limit", "label": "Rows", "type": "int", "value": 300}],
            "sql": """\
SELECT id,
       price                                                  AS actual,
       round(ml.predict('house_prices', to_jsonb(h))::numeric, -2) AS predicted,
       sqft,
       dist_center_km
FROM houses h
WHERE split = 'test'
ORDER BY id
LIMIT :limit::int;""",
            "viz": {"type": "scatter", "x": "actual", "y": "predicted", "diagonal": True, "label": "id"},
        },
        {
            "id": "new_house",
            "title": "Predict a new listing",
            "blurb": "Any JSON object with the feature columns works, e.g. straight from an API request.",
            "params": [
                {"name": "sqft", "label": "sqft", "type": "int", "value": 1800},
                {"name": "bedrooms", "label": "Bedrooms", "type": "int", "value": 3},
                {"name": "age_years", "label": "Age (years)", "type": "int", "value": 15},
                {"name": "dist_center_km", "label": "Distance to centre (km)", "type": "number", "value": 5},
                {"name": "has_garage", "label": "Garage", "type": "bool", "value": True},
            ],
            "sql": """\
SELECT round(ml.predict('house_prices', jsonb_build_object(
           'sqft',           :sqft::int,
           'bedrooms',       :bedrooms::int,
           'age_years',      :age_years::int,
           'dist_center_km', :dist_center_km::float8,
           'has_garage',     :has_garage::bool
       ))::numeric, -2) AS predicted_price,
       (SELECT algorithm FROM ml.deployed WHERE project = 'house_prices') AS model;""",
            "viz": None,
        },
        {
            "id": "bargains",
            "title": "Find under-priced houses",
            "blurb": "Prediction is just an expression, so you can filter and sort by it: "
                     "listings priced furthest below what the model expects.",
            "params": [],
            "sql": """\
SELECT id, sqft, bedrooms, dist_center_km, price,
       round(ml.predict('house_prices', to_jsonb(h))::numeric, -2)          AS predicted,
       round(ml.predict('house_prices', to_jsonb(h))::numeric - price, -2)  AS below_model
FROM houses h
ORDER BY below_model DESC
LIMIT 10;""",
            "viz": {"type": "bars", "label": "id", "value": "below_model"},
        },
        {
            "id": "importance",
            "title": "Feature importance",
            "blurb": "What the deployed model relies on (tree importances, or standardised coefficients "
                     "for linear regression).",
            "params": [],
            "sql": "SELECT * FROM ml.feature_importance('house_prices');",
            "viz": {"type": "bars", "label": "feature", "value": "importance"},
        },
    ],
}

PLPYTHON = {
    "id": "plpython",
    "title": "PL/Python",
    "subtitle": "Python in SQL",
    "intro": (
        "<p><b>PL/Python</b> lets you write database functions in Python, with NumPy, SciPy and scikit-learn "
        "available inside the query. Aggregate a column into an array, hand it to Python, and get rows back. "
        "The functions live in <code>app/sql/50_plpython.sql</code>.</p>"
        "<p><code>plpython3u</code> is <i>untrusted</i> (full OS access), so only superusers can create "
        "functions in it. Treat it like deploying code to the database server.</p>"
    ),
    "examples": [
        {
            "id": "describe",
            "title": "NumPy statistics",
            "blurb": "<code>array_agg</code> a column, compute percentiles and skew in NumPy/SciPy, "
                     "return a typed row.",
            "params": [],
            "sql": """\
WITH a AS (
    SELECT sensor_id, array_agg(temperature) AS temps
    FROM readings
    WHERE time > now() - interval '7 days'
    GROUP BY sensor_id
)
SELECT s.name AS sensor, d.*
FROM a
JOIN sensors s ON s.id = a.sensor_id
CROSS JOIN LATERAL py.describe(a.temps) d
ORDER BY s.name;""",
            "viz": None,
        },
        {
            "id": "anomalies",
            "title": "Anomaly detection",
            "blurb": "A rolling-median robust z-score in NumPy flags the injected spikes in the "
                     "TimescaleDB sensor data. Anomalies are listed first and marked on the chart.",
            "params": [
                {"name": "sensor", "label": "Sensor", "type": "select", "value": 1, "options": SENSOR_OPTIONS},
                {"name": "threshold", "label": "Threshold (z)", "type": "number", "value": 5},
            ],
            "sql": """\
WITH series AS (
    SELECT array_agg(time ORDER BY time)        AS ts,
           array_agg(temperature ORDER BY time) AS vals
    FROM readings
    WHERE sensor_id = :sensor::int AND time > now() - interval '5 days'
),
found AS (
    SELECT a.* FROM series, py.anomalies(series.ts, series.vals, :threshold::float8) a
)
SELECT r.time,
       round(r.temperature::numeric, 2) AS temperature,
       round(f.score::numeric, 1)       AS anomaly_z
FROM readings r
LEFT JOIN found f ON f.at = r.time
WHERE r.sensor_id = :sensor::int AND r.time > now() - interval '5 days'
ORDER BY f.score IS NULL, abs(f.score) DESC, r.time;""",
            "viz": {"type": "line", "x": "time", "y": ["temperature"], "dots": "anomaly_z", "unit": "°C"},
        },
        {
            "id": "kmeans",
            "title": "k-means on PostGIS points",
            "blurb": "scikit-learn clusters the places by location (PostGIS → arrays → Python → labels). "
                     "Change k and re-run.",
            "params": [{"name": "k", "label": "k (clusters)", "type": "int", "value": 3}],
            "sql": """\
WITH pts AS (
    SELECT array_agg(id ORDER BY id)                   AS ids,
           array_agg(ST_X(geom::geometry) ORDER BY id) AS xs,
           array_agg(ST_Y(geom::geometry) ORDER BY id) AS ys
    FROM places
)
SELECT p.name, p.kind, c.cluster + 1 AS cluster,
       ST_X(p.geom::geometry) AS lon, ST_Y(p.geom::geometry) AS lat
FROM pts
CROSS JOIN LATERAL unnest(pts.ids, py.kmeans(pts.xs, pts.ys, :k::int)) AS c(id, cluster)
JOIN places p ON p.id = c.id
ORDER BY cluster, p.name;""",
            "viz": {"type": "map", "lon": "lon", "lat": "lat", "label": "name", "color": "cluster"},
        },
        {
            "id": "pca",
            "title": "PCA of pgvector embeddings",
            "blurb": "Cast the 384-dim recipe embeddings to <code>real[]</code>, project to 2-D with "
                     "scikit-learn PCA. Similar dishes land near each other. Hover a point for its name.",
            "params": [],
            "sql": """\
WITH m AS (
    SELECT array_agg(id ORDER BY id)                AS ids,
           array_agg(embedding::real[] ORDER BY id) AS vecs   -- a 2-D array
    FROM recipes
)
SELECT r.name, r.cuisine,
       CASE WHEN r.vegetarian THEN 'vegetarian' ELSE 'meat / fish' END AS diet,
       round(p.x::numeric, 3) AS x, round(p.y::numeric, 3) AS y
FROM m
CROSS JOIN LATERAL py.pca2(m.vecs) p
JOIN recipes r ON r.id = m.ids[p.idx];""",
            "viz": {"type": "scatter", "x": "x", "y": "y", "color": "diet", "label": "name"},
        },
        {
            "id": "tfidf",
            "title": "TF-IDF keywords",
            "blurb": "scikit-learn's <code>TfidfVectorizer</code> finds the most distinctive words of each "
                     "cuisine's recipe descriptions.",
            "params": [{"name": "n", "label": "Terms per cuisine", "type": "int", "value": 3}],
            "sql": """\
WITH docs AS (
    SELECT cuisine, string_agg(description, ' ') AS text
    FROM recipes
    GROUP BY cuisine
)
SELECT t.label AS cuisine,
       string_agg(t.term, ', ' ORDER BY t.rank) AS top_terms
FROM (SELECT array_agg(cuisine) AS labels, array_agg(text) AS texts FROM docs) d
CROSS JOIN LATERAL py.top_terms(d.labels, d.texts, :n::int) t
GROUP BY t.label
ORDER BY t.label;""",
            "viz": None,
        },
        {
            "id": "custom",
            "title": "Write your own",
            "blurb": "Create a function and call it in the same run (statements run in one transaction). "
                     "Edit the Python and press Run.",
            "params": [],
            "sql": """\
CREATE OR REPLACE FUNCTION py.slugify(s text)
RETURNS text
LANGUAGE plpython3u IMMUTABLE
AS $$
import re, unicodedata
ascii_ = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
return re.sub(r"[^a-z0-9]+", "-", ascii_.lower()).strip("-")
$$;

SELECT name, py.slugify(name) AS slug
FROM recipes
WHERE name ~ '[^A-Za-z ]'
ORDER BY name;""",
            "viz": None,
        },
        {
            "id": "source",
            "title": "Read the source",
            "blurb": "PL/Python functions are stored in the catalog like any other function.",
            "params": [],
            "sql": """\
SELECT n.nspname || '.' || p.proname AS function,
       pg_get_function_arguments(p.oid) AS arguments,
       p.prosrc AS python_source
FROM pg_proc p
JOIN pg_namespace n ON n.oid = p.pronamespace
JOIN pg_language l ON l.oid = p.prolang
WHERE l.lanname = 'plpython3u'
ORDER BY 1;""",
            "viz": None,
        },
    ],
}

TABS = [PGVECTOR, POSTGIS, TIMESCALE, INDB_ML, PLPYTHON]
