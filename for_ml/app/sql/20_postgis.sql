-- ===========================================================================
-- PostGIS: geometry / geography types, spatial functions, GiST indexes.
-- `geography` measures on the earth's surface, so distances come out in metres.
-- Coordinates are approximate; the cafés are fictional.
-- ===========================================================================

CREATE TABLE IF NOT EXISTS places (
    id   serial PRIMARY KEY,
    name text UNIQUE NOT NULL,
    kind text NOT NULL,                       -- landmark | museum | park | cafe | station
    geom geography(Point, 4326) NOT NULL      -- WGS 84 lon/lat
);
CREATE INDEX IF NOT EXISTS ix_places_geom ON places USING gist (geom);

CREATE TABLE IF NOT EXISTS neighborhoods (
    id   serial PRIMARY KEY,
    name text UNIQUE NOT NULL,
    geom geometry(Polygon, 4326) NOT NULL     -- rough outlines, for the demo only
);
CREATE INDEX IF NOT EXISTS ix_neighborhoods_geom ON neighborhoods USING gist (geom);

INSERT INTO places (name, kind, geom)
SELECT name, kind, ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography
FROM (VALUES
    ('Times Square',            'landmark', -73.9855, 40.7580),
    ('Empire State Building',   'landmark', -73.9857, 40.7484),
    ('Rockefeller Center',      'landmark', -73.9787, 40.7587),
    ('Chrysler Building',       'landmark', -73.9755, 40.7516),
    ('Flatiron Building',       'landmark', -73.9897, 40.7411),
    ('One World Trade Center',  'landmark', -74.0134, 40.7127),
    ('Wall Street',             'landmark', -74.0113, 40.7069),
    ('Brooklyn Bridge',         'landmark', -73.9969, 40.7061),
    ('The Vessel',              'landmark', -74.0022, 40.7538),
    ('Chelsea Market',          'landmark', -74.0060, 40.7424),
    ('Carnegie Hall',           'landmark', -73.9799, 40.7651),
    ('Lincoln Center',          'landmark', -73.9835, 40.7725),
    ('MoMA',                    'museum',   -73.9776, 40.7614),
    ('The Met',                 'museum',   -73.9632, 40.7794),
    ('Natural History Museum',  'museum',   -73.9740, 40.7813),
    ('Guggenheim',              'museum',   -73.9590, 40.7830),
    ('Whitney Museum',          'museum',   -74.0089, 40.7396),
    ('9/11 Memorial & Museum',  'museum',   -74.0134, 40.7115),
    ('New York Public Library', 'museum',   -73.9822, 40.7532),
    ('Bethesda Terrace',        'park',     -73.9712, 40.7740),
    ('Bryant Park',             'park',     -73.9832, 40.7536),
    ('Madison Square Park',     'park',     -73.9881, 40.7420),
    ('Union Square',            'park',     -73.9903, 40.7359),
    ('Washington Square Park',  'park',     -73.9973, 40.7308),
    ('The High Line',           'park',     -74.0048, 40.7480),
    ('Battery Park',            'park',     -74.0170, 40.7033),
    ('Tompkins Square Park',    'park',     -73.9818, 40.7265),
    ('Brooklyn Bridge Park',    'park',     -73.9967, 40.7003),
    ('Grand Central Terminal',  'station',  -73.9772, 40.7527),
    ('Penn Station',            'station',  -73.9935, 40.7506),
    ('Bean There Café',         'cafe',     -73.9870, 40.7560),
    ('Grind House',             'cafe',     -73.9790, 40.7545),
    ('Midtown Espresso',        'cafe',     -73.9760, 40.7590),
    ('Park Side Coffee',        'cafe',     -73.9680, 40.7700),
    ('Village Roast',           'cafe',     -73.9990, 40.7330),
    ('Union Brew',              'cafe',     -73.9890, 40.7350),
    ('Chelsea Pour',            'cafe',     -74.0010, 40.7440),
    ('Flatiron Drip',           'cafe',     -73.9900, 40.7400),
    ('Downtown Beans',          'cafe',     -74.0090, 40.7080),
    ('Harbor Coffee',           'cafe',     -74.0150, 40.7050),
    ('East Village Cup',        'cafe',     -73.9840, 40.7270),
    ('Upper West Latte',        'cafe',     -73.9780, 40.7840),
    ('Museum Mile Café',        'cafe',     -73.9600, 40.7800),
    ('DUMBO Roasters',          'cafe',     -73.9890, 40.7025),
    ('Hudson Yards Coffee',     'cafe',     -74.0010, 40.7530)
) AS v(name, kind, lon, lat)
ON CONFLICT (name) DO NOTHING;

INSERT INTO neighborhoods (name, geom) VALUES
('Midtown',           ST_GeomFromText('POLYGON((-73.9946 40.7517, -73.9819 40.7681, -73.9662 40.7614, -73.9787 40.7465, -73.9946 40.7517))', 4326)),
('Central Park',      ST_GeomFromText('POLYGON((-73.9819 40.7681, -73.9580 40.8005, -73.9496 40.7968, -73.9730 40.7644, -73.9819 40.7681))', 4326)),
('Chelsea',           ST_GeomFromText('POLYGON((-74.0090 40.7405, -74.0055 40.7540, -73.9915 40.7478, -73.9975 40.7375, -74.0090 40.7405))', 4326)),
('Greenwich Village', ST_GeomFromText('POLYGON((-74.0085 40.7285, -74.0085 40.7400, -73.9905 40.7360, -73.9968 40.7255, -74.0085 40.7285))', 4326)),
('Lower Manhattan',   ST_GeomFromText('POLYGON((-74.0195 40.7005, -74.0160 40.7175, -74.0010 40.7150, -73.9985 40.7075, -74.0110 40.7000, -74.0195 40.7005))', 4326)),
('DUMBO',             ST_GeomFromText('POLYGON((-73.9990 40.6990, -73.9950 40.7050, -73.9850 40.7045, -73.9870 40.6960, -73.9990 40.6990))', 4326))
ON CONFLICT (name) DO NOTHING;
