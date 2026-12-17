-- The 6,862 stops the static feed publishes. Not yet used for arrivals: crossings still fall on
-- reference points every 500 m, and swapping them for stops is a change of input, not of method.
select
    stop_id,
    stop_code,
    stop_name,
    stop_lat,
    stop_lon
from read_parquet('{{ var("static_dir") }}/dim_stops.parquet')
