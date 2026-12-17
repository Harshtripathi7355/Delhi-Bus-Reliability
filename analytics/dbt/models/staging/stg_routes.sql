-- Every route the static feed publishes, with the identity the realtime feed does not carry.
--
-- The realtime feed sends a bare numeric `route_id` and nothing else. Until the static feed
-- arrived, which two ids were the two directions of one road had to be guessed arithmetically,
-- and the guess was wrong for 470 of 2,103 groups (docs/route_identity.md). `route_short_name`
-- settles it: the bus number with UP or DOWN appended.
select
    route_id,
    agency_id,
    route_short_name,
    route_long_name,
    route_desc,
    route_key,
    direction_id,
    case direction_id when 1 then 'UP' when 0 then 'DOWN' end as direction_name
from read_parquet('{{ var("static_dir") }}/dim_routes.parquet')
