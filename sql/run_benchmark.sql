-- Drop tables if they already exist to ensure idempotency
DROP TABLE IF EXISTS bench_10m_float CASCADE;
DROP TABLE IF EXISTS bench_10m_halfvec CASCADE;
DROP TABLE IF EXISTS bench_10m_binary CASCADE;

-- 1. Create the Base Float32 Table
CREATE TABLE bench_10m_float (
    id serial PRIMARY KEY, 
    embedding vector(768)
);

-- 2. Fast Import the CSV
\copy bench_10m_float(embedding) FROM '~/vectors_10m.csv' WITH (FORMAT csv);

-- 3. Create the Isolated Optimized Tables
CREATE TABLE bench_10m_halfvec AS 
SELECT id, embedding::halfvec(768) AS embedding FROM bench_10m_float;

CREATE TABLE bench_10m_binary AS 
SELECT id, binary_quantize(embedding)::bit(768) AS embedding FROM bench_10m_float;

-- 4. Set Memory and Build Indexes (This takes ~20 to 25 mins total)
SET maintenance_work_mem = '8GB';
SET max_parallel_maintenance_workers = 8;
\timing on

CREATE INDEX idx_b10m_float ON bench_10m_float USING hnsw (embedding vector_cosine_ops);
CREATE INDEX idx_b10m_half ON bench_10m_halfvec USING hnsw (embedding halfvec_cosine_ops);
CREATE INDEX idx_b10m_bit ON bench_10m_binary USING hnsw (embedding bit_hamming_ops);