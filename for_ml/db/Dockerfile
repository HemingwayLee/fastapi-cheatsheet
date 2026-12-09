# postgres:16-alpine + the extensions this demo needs.
#
# The stock image ships plpython3u but no Python runtime, and none of
# pgvector / PostGIS / TimescaleDB. Alpine's own postgis/timescaledb packages
# target Alpine's postgresql package (in /usr), not the official image's build
# (in /usr/local), so the three extensions are compiled here against this
# exact server. First build takes several minutes; later builds are cached.

ARG PG_IMAGE=postgres:16-alpine

# --------------------------------------------------------------------------
# Stage 1: compile extensions, install them into /out (DESTDIR)
# --------------------------------------------------------------------------
FROM ${PG_IMAGE} AS build

ARG PGVECTOR_VERSION=0.8.7
ARG POSTGIS_VERSION=3.6.4
ARG TIMESCALEDB_VERSION=2.32.2

RUN apk add --no-cache \
        build-base git cmake perl bison flex autoconf automake libtool \
        clang21 llvm21 \
        geos-dev proj-dev json-c-dev libxml2-dev pcre2-dev \
        openssl-dev krb5-dev util-linux-dev icu-dev
WORKDIR /src

# pgvector: vector type, distance operators, HNSW / IVFFlat indexes
RUN git clone --depth 1 --branch "v${PGVECTOR_VERSION}" https://github.com/pgvector/pgvector.git \
 && make -C pgvector OPTFLAGS="" -j"$(nproc)" \
 && make -C pgvector install DESTDIR=/out

# PostGIS: geometry/geography types + spatial functions (no raster/GDAL)
RUN git clone --depth 1 --branch "${POSTGIS_VERSION}" https://github.com/postgis/postgis.git \
 && cd postgis \
 && ./autogen.sh \
 && ./configure --without-raster --without-protobuf --without-gui --without-topology \
 && make -j"$(nproc)" \
 && make install DESTDIR=/out

# TimescaleDB: hypertables, time_bucket, continuous aggregates, columnstore
RUN git clone --depth 1 --branch "${TIMESCALEDB_VERSION}" https://github.com/timescale/timescaledb.git \
 && cd timescaledb \
 && ./bootstrap -DREGRESS_CHECKS=OFF -DTAP_CHECKS=OFF -DWARNINGS_AS_ERRORS=OFF \
                -DGENERATE_DOWNGRADE_SCRIPT=OFF -DPROJECT_INSTALL_METHOD=docker \
 && make -C build -j"$(nproc)" \
 && make -C build install DESTDIR=/out

# --------------------------------------------------------------------------
# Stage 2: the runtime image
# --------------------------------------------------------------------------
FROM ${PG_IMAGE}

# Shared libraries the extensions link against, plus the Python runtime that
# plpython3u needs (same Python the image's plpython3.so was compiled for)
# with NumPy / SciPy / scikit-learn for the in-database ML examples.
RUN apk add --no-cache \
        geos proj json-c libxml2 pcre2 \
        python3 py3-numpy py3-scipy py3-scikit-learn

COPY --from=build /out/usr/local/ /usr/local/

# TimescaleDB must be preloaded; keep its telemetry off for a local demo.
RUN echo "shared_preload_libraries = 'timescaledb'" >> /usr/local/share/postgresql/postgresql.conf.sample \
 && echo "timescaledb.telemetry_level = off" >> /usr/local/share/postgresql/postgresql.conf.sample
