-- Replace quantflow-lab7-var07-example with the actual bucket name.
CREATE EXTERNAL TABLE IF NOT EXISTS ticks (
  symbol string,
  ts_ms bigint,
  price_cents bigint,
  volume bigint
)
PARTITIONED BY (dt string)
STORED AS PARQUET
LOCATION 's3://quantflow-lab7-var07-example/curated/ticks/'
TBLPROPERTIES (
  'projection.enabled' = 'true',
  'projection.dt.type' = 'date',
  'projection.dt.format' = 'yyyy-MM-dd',
  'projection.dt.range' = '2026-01-05,2026-01-09',
  'projection.dt.interval' = '1',
  'projection.dt.interval.unit' = 'DAYS',
  'storage.location.template' = 's3://quantflow-lab7-var07-example/curated/ticks/dt=${dt}/'
);

SELECT avg(price_cents) FROM ticks WHERE dt = '2026-01-07';
