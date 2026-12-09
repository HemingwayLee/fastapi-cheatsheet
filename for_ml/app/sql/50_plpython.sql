-- ===========================================================================
-- PL/Python: database functions written in Python, with NumPy, SciPy and
-- scikit-learn available inside the query. Arrays arrive as Python lists,
-- set-returning functions return lists of tuples/dicts.
-- ===========================================================================

-- py.describe(values) -> one row of summary statistics (NumPy + SciPy)
CREATE OR REPLACE FUNCTION py.describe(vals float8[])
RETURNS TABLE (n int, mean float8, std float8, min float8, p05 float8,
               median float8, p95 float8, max float8, skew float8)
LANGUAGE plpython3u IMMUTABLE
AS $$
import numpy as np
from scipy import stats
a = np.asarray([v for v in vals if v is not None], dtype=float)
if a.size == 0:
    return []
p05, med, p95 = np.percentile(a, [5, 50, 95])
# float(): NumPy 2 scalars would otherwise reach Postgres as "np.float64(...)"
return [(int(a.size), *map(float, (a.mean(), a.std(ddof=1), a.min(), p05, med, p95, a.max(),
                                    stats.skew(a))))]
$$;

-- py.anomalies(times, values, threshold) -> the points that deviate from a
-- rolling median by more than `threshold` robust z-scores (median/MAD).
CREATE OR REPLACE FUNCTION py.anomalies(ts timestamptz[], vals float8[],
                                        threshold float8 DEFAULT 4, window_size int DEFAULT 31)
RETURNS TABLE (at timestamptz, value float8, expected float8, score float8)
LANGUAGE plpython3u IMMUTABLE
AS $$
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
v = np.asarray(vals, dtype=float)
if v.size < window_size:
    return []
half = window_size // 2
padded = np.pad(v, half, mode="edge")
med = np.median(sliding_window_view(padded, window_size), axis=1)   # rolling median
resid = v - med
mad = np.median(np.abs(resid - np.median(resid))) * 1.4826 or 1e-9  # robust sigma
z = resid / mad
idx = np.where(np.abs(z) > threshold)[0]
return [(ts[i], float(v[i]), float(med[i]), float(z[i])) for i in idx]
$$;

-- py.kmeans(xs, ys, k) -> cluster label per input point (scikit-learn)
CREATE OR REPLACE FUNCTION py.kmeans(xs float8[], ys float8[], k int)
RETURNS int[]
LANGUAGE plpython3u IMMUTABLE
AS $$
import numpy as np
from sklearn.cluster import KMeans
X = np.column_stack([xs, ys])
return KMeans(n_clusters=k, n_init=10, random_state=0).fit_predict(X).tolist()
$$;

-- py.pca2(matrix) -> (row index, x, y): project high-dimensional vectors
-- (e.g. pgvector embeddings cast to real[]) down to 2-D.
CREATE OR REPLACE FUNCTION py.pca2(m real[])
RETURNS TABLE (idx int, x float8, y float8)
LANGUAGE plpython3u IMMUTABLE
AS $$
import numpy as np
from sklearn.decomposition import PCA
X = np.asarray(m, dtype=float)               # array_agg(vector::real[]) -> 2-D list
xy = PCA(n_components=2, random_state=0).fit_transform(X)
return [(i + 1, float(a), float(b)) for i, (a, b) in enumerate(xy)]   # 1-based, like SQL arrays
$$;

-- py.top_terms(labels, docs, n) -> the n most distinctive words per label (TF-IDF)
CREATE OR REPLACE FUNCTION py.top_terms(labels text[], docs text[], n int DEFAULT 3)
RETURNS TABLE (label text, rank int, term text, score float8)
LANGUAGE plpython3u IMMUTABLE
AS $$
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
vec = TfidfVectorizer(stop_words="english")
M = vec.fit_transform(docs).toarray()
vocab = vec.get_feature_names_out()
out = []
for label, row in zip(labels, M):
    for r, j in enumerate(np.argsort(row)[::-1][:n], start=1):
        out.append((label, r, vocab[j], float(row[j])))
return out
$$;
