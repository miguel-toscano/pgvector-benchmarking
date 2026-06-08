-- Enable necessary extensions for metric tracking and vector calculations
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
CREATE EXTENSION IF NOT EXISTS pg_buffercache;
CREATE EXTENSION IF NOT EXISTS vector;

-- Drop tables if they already exist to ensure idempotency
DROP TABLE IF EXISTS s1_prototype CASCADE;
DROP TABLE IF EXISTS s2_growth CASCADE;
DROP TABLE IF EXISTS s3_production CASCADE;

-- Scenario 1: Prototype (1K vectors)
CREATE TABLE s1_prototype (
    id bigserial PRIMARY KEY,
    name text NOT NULL,
    category text NOT NULL,
    description text NOT NULL,
    embedding vector(768) NOT NULL
);

-- Scenario 2: Growth (1M vectors)
CREATE TABLE s2_growth (
    id bigserial PRIMARY KEY,
    name text NOT NULL,
    category text NOT NULL,
    description text NOT NULL,
    embedding vector(768) NOT NULL
);

-- Scenario 3: Production (10M vectors)
CREATE TABLE s3_production (
    id bigserial PRIMARY KEY,
    name text NOT NULL,
    category text NOT NULL,
    description text NOT NULL,
    embedding vector(768) NOT NULL
);
