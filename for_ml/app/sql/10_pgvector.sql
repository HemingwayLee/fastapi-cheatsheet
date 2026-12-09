-- ===========================================================================
-- pgvector: a `vector` column type, distance operators and ANN indexes.
-- ===========================================================================

CREATE TABLE IF NOT EXISTS recipes (
    id          serial PRIMARY KEY,
    name        text UNIQUE NOT NULL,
    cuisine     text NOT NULL,
    minutes     int  NOT NULL,
    vegetarian  bool NOT NULL,
    description text NOT NULL,
    embedding   vector(384)          -- filled in by embed() after seeding
);

-- HNSW index for approximate nearest-neighbour search by cosine distance (<=>).
CREATE INDEX IF NOT EXISTS ix_recipes_embedding
    ON recipes USING hnsw (embedding vector_cosine_ops);

-- embed(text) -> vector: PL/Python calls the embedder service over HTTP, so
-- queries can turn text into a vector inline. Results are cached per session.
CREATE OR REPLACE FUNCTION embed(content text, kind text DEFAULT 'query')
RETURNS vector
LANGUAGE plpython3u STABLE
AS $$
import json, os, urllib.request

cache = SD.setdefault("cache", {})
key = (kind, content)
if key not in cache:
    url = os.environ.get("EMBEDDER_URL", "http://embedder:8000") + "/embed"
    body = json.dumps({"texts": [content], "kind": kind}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        vec = json.load(resp)["vectors"][0]
    if len(cache) > 1000:
        cache.clear()
    cache[key] = json.dumps(vec)      # '[0.01, -0.2, ...]' is valid vector input
return cache[key]
$$;

INSERT INTO recipes (name, cuisine, minutes, vegetarian, description) VALUES
('Chicken Noodle Soup',  'American',  50, false, 'Slow-simmered broth with tender chicken, carrots, celery and egg noodles; the classic remedy when you are feeling under the weather.'),
('Ramen',                'Japanese', 240, false, 'Rich pork-bone broth poured over springy wheat noodles, topped with chashu, a soft-boiled egg and scallions.'),
('Pho Bo',               'Vietnamese',180, false, 'Clear beef broth fragrant with star anise and charred ginger, ladled over rice noodles with thin slices of beef and fresh herbs.'),
('French Onion Soup',    'French',    75, false, 'Deeply caramelized onions in beef stock under a lid of toasted bread and bubbling Gruyère.'),
('Minestrone',           'Italian',   45, true,  'Hearty vegetable soup with beans, pasta and tomatoes, finished with olive oil and parmesan.'),
('Tom Yum Goong',        'Thai',      30, false, 'Hot and sour lemongrass soup with shrimp, galangal, lime leaves and chili.'),
('Pad Thai',             'Thai',      25, false, 'Stir-fried rice noodles with shrimp, tofu, egg, bean sprouts and crushed peanuts in a tangy tamarind sauce.'),
('Dan Dan Noodles',      'Chinese',   25, false, 'Sichuan noodles in chili oil with numbing peppercorns, minced pork and preserved vegetables.'),
('Mapo Tofu',            'Chinese',   25, false, 'Silken tofu and ground pork simmered in a fiery, tingly broad-bean chili sauce.'),
('Kimchi Jjigae',        'Korean',    35, false, 'Bubbling stew of fermented kimchi, pork belly and tofu with gochugaru heat.'),
('Bibimbap',             'Korean',    40, true,  'Rice bowl topped with seasoned vegetables, a fried egg and gochujang, stirred together at the table.'),
('Japchae',              'Korean',    35, true,  'Glass noodles stir-fried with spinach, mushrooms, carrots and sesame oil.'),
('Margherita Pizza',     'Italian',   30, true,  'Thin crust topped with San Marzano tomato, fresh mozzarella and basil, baked blisteringly hot.'),
('Spaghetti Carbonara',  'Italian',   20, false, 'Pasta tossed with eggs, pecorino, guanciale and black pepper into a silky sauce.'),
('Mushroom Risotto',     'Italian',   40, true,  'Arborio rice stirred slowly with stock, porcini and parmesan until creamy.'),
('Tiramisu',             'Italian',   30, true,  'Espresso-soaked ladyfingers layered with mascarpone cream and cocoa; served chilled.'),
('Lasagna',              'Italian',   90, false, 'Layers of pasta, slow-cooked meat ragù, béchamel and cheese baked until golden.'),
('Chicken Tikka Masala', 'Indian',    50, false, 'Charred yogurt-marinated chicken in a creamy spiced tomato sauce.'),
('Chana Masala',         'Indian',    35, true,  'Chickpeas simmered with onion, tomato, ginger and garam masala.'),
('Dal Tadka',            'Indian',    40, true,  'Yellow lentils tempered with sizzling ghee, cumin, garlic and dried chilies.'),
('Palak Paneer',         'Indian',    35, true,  'Cubes of fresh cheese in a smooth, garlicky spinach purée.'),
('Vindaloo',             'Indian',    70, false, 'Fiery Goan pork curry with vinegar, garlic and plenty of dried red chilies.'),
('Tacos al Pastor',      'Mexican',   60, false, 'Achiote-marinated pork with pineapple on small corn tortillas, cilantro and onion.'),
('Guacamole',            'Mexican',   10, true,  'Mashed ripe avocado with lime, onion, cilantro and jalapeño; a dip for tortilla chips.'),
('Chiles Rellenos',      'Mexican',   60, true,  'Roasted poblano peppers stuffed with cheese, battered and fried, served with tomato sauce.'),
('Pozole',               'Mexican',  150, false, 'Hominy and pork stew in a red chile broth, garnished with radish, cabbage and lime.'),
('Black Bean Quesadilla','Mexican',   15, true,  'Crisp flour tortilla folded around black beans, melted cheese and salsa.'),
('Greek Salad',          'Greek',     10, true,  'Tomatoes, cucumber, red onion, olives and a slab of feta dressed with oregano and olive oil.'),
('Moussaka',             'Greek',    120, false, 'Baked layers of eggplant, spiced lamb and creamy béchamel.'),
('Spanakopita',          'Greek',     60, true,  'Flaky phyllo pie filled with spinach, feta and dill.'),
('Falafel Wrap',         'Middle Eastern', 30, true, 'Crispy chickpea fritters in flatbread with tahini, pickles and salad.'),
('Hummus',               'Middle Eastern', 10, true, 'Silky purée of chickpeas, tahini, lemon and garlic.'),
('Shakshuka',            'Middle Eastern', 25, true, 'Eggs poached in a simmering sauce of tomatoes, peppers and cumin; great for brunch.'),
('Lamb Tagine',          'Moroccan', 150, false, 'Slow-braised lamb with apricots, almonds and warm spices in a clay pot.'),
('Beef Bourguignon',     'French',   210, false, 'Beef braised for hours in red wine with mushrooms, pearl onions and bacon.'),
('Ratatouille',          'French',    60, true,  'Provençal medley of eggplant, zucchini, peppers and tomato stewed in olive oil.'),
('Crêpes',               'French',    20, true,  'Paper-thin pancakes filled with sugar and lemon, jam or chocolate.'),
('Croque Monsieur',      'French',    15, false, 'Grilled ham and cheese sandwich smothered in béchamel and broiled.'),
('Mac and Cheese',       'American',  30, true,  'Elbow macaroni baked in a creamy cheddar sauce under crunchy breadcrumbs.'),
('BBQ Pulled Pork',      'American', 480, false, 'Pork shoulder smoked low and slow, shredded and tossed in tangy barbecue sauce.'),
('Buttermilk Pancakes',  'American',  20, true,  'Fluffy stack with maple syrup and butter for a lazy weekend morning.'),
('Chili con Carne',      'American',  90, false, 'Ground beef, kidney beans and tomatoes stewed with chili powder and cumin.'),
('Caesar Salad',         'American',  15, false, 'Crisp romaine with anchovy dressing, parmesan and garlic croutons.'),
('Sushi Rolls',          'Japanese',  60, false, 'Vinegared rice and raw fish rolled in nori, served with soy sauce and wasabi.'),
('Chicken Katsu Curry',  'Japanese',  45, false, 'Panko-fried chicken cutlet with a mild, sweet curry sauce over rice.'),
('Miso Soup',            'Japanese',  10, false, 'Light dashi broth with miso paste, tofu cubes and wakame seaweed.'),
('Matcha Ice Cream',     'Japanese',  20, true,  'Frozen custard flavored with bittersweet green tea powder.'),
('Green Curry',          'Thai',      35, false, 'Chicken and Thai eggplant in coconut milk with green chili paste and basil.'),
('Mango Sticky Rice',    'Thai',      40, true,  'Sweet coconut sticky rice with ripe mango slices.'),
('Banh Mi',              'Vietnamese',20, false, 'Crusty baguette with grilled pork, pickled carrot and daikon, cilantro and chili.'),
('Fresh Spring Rolls',   'Vietnamese',25, true,  'Rice paper rolls with vermicelli, herbs, lettuce and tofu, dipped in peanut sauce.'),
('Kung Pao Chicken',     'Chinese',   25, false, 'Wok-fried chicken with peanuts, dried chilies and Sichuan pepper.'),
('Pork Dumplings',       'Chinese',   60, false, 'Pleated dumplings filled with pork and cabbage, pan-fried or steamed.'),
('Gazpacho',             'Spanish',   15, true,  'Chilled blended soup of ripe tomatoes, cucumber, peppers and olive oil; refreshing on a hot afternoon.'),
('Paella',               'Spanish',   60, false, 'Saffron rice cooked in a wide pan with chicken, chorizo, prawns and mussels.'),
('Overnight Oats',       'American',   5, true,  'Oats soaked in milk overnight with chia seeds and berries; a grab-and-go breakfast.')
ON CONFLICT (name) DO NOTHING;

-- 50,000 random 64-dim vectors, to show the HNSW index doing real work
-- (the recipe table is too small for the planner to bother with an index).
CREATE TABLE IF NOT EXISTS random_vectors (
    id int PRIMARY KEY,
    v  vector(64) NOT NULL
);
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM random_vectors) THEN
        INSERT INTO random_vectors
        SELECT g, (SELECT array_agg(random()::real) FROM generate_series(1, 64) WHERE g > 0)::vector
        FROM generate_series(1, 50000) g;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS ix_random_vectors_v ON random_vectors USING hnsw (v vector_l2_ops);
