\connect catalog_db

INSERT INTO categories (name) VALUES
('Processors'),
('Graphics Cards'),
('Monitors'),
('Accessories');

INSERT INTO products (category_id, name, description, price) VALUES
(1, 'AMD Ryzen 7 7800X3D', 'Gaming processor', 185000),
(1, 'AMD Ryzen 5 7500F', 'Six-core processor', 75000),
(2, 'NVIDIA RTX 5060', 'Graphics card 8GB', 210000),
(3, 'Gaming Monitor 240Hz', 'Full HD monitor', 120000),
(4, 'Gaming Mouse', 'Wireless mouse', 25000);

\connect inventory_db

INSERT INTO inventory (product_id, stock) VALUES
(1, 10),
(2, 15),
(3, 1),
(4, 8),
(5, 20);
