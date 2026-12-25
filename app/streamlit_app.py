"""Delhi Bus Reliability: route report cards from the recorded GTFS-RT feed.

    uv run streamlit run app/streamlit_app.py

Reads the dbt marts in data/warehouse.duckdb and the derived route paths in
data/marts/route_geometry.parquet, and -- when the stack is up -- the live state in Postgres.
Read-only: the app never builds anything.
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pandas as pd
import pydeck as pdk
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent

# `streamlit run app/streamlit_app.py` puts app/ on sys.path, not the project root, so neither
# `app.live` nor `analytics` is importable without this. Both imports must stay below it.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analytics import coverage  # noqa: E402
from app import live, route_map  # noqa: E402

WAREHOUSE = ROOT / "data" / "warehouse.duckdb"
GEOMETRY = ROOT / "data" / "marts" / "route_shapes.parquet"

BAND_ORDER = ["early", "am_peak", "midday", "pm_peak", "night"]
BAND_LABEL = {
    "early": "Early (04–07)",
    "am_peak": "Morning peak (07–11)",
    "midday": "Midday (11–16)",
    "pm_peak": "Evening peak (16–21)",
    "night": "Night (21–04)",
}

st.set_page_config(page_title="Delhi Bus Reliability", page_icon="bus", layout="wide")


MARTS = ("mart_route_reliability", "mart_point_wait", "mart_route_points", "fct_headways",
         "stg_crossings")


# mart_route_reliability has one row per route, band AND service day. Both the report card and
# the leaderboard read as if a row were a band, which showed the same route several times and
# ranked route-days instead of routes. This rolls the days up to the grain those two tabs mean,
# over whole band-days only, the way docs/findings.md counts. Rates are weighted by the number
# of headways behind them, so a day with 20 headways cannot outvote a day with 2,000, and the
# score is recomputed from the rolled-up rates rather than averaged -- the same formula as
# analytics/dbt/models/marts/mart_route_reliability.sql.
ROUTE_BAND_SQL = """
CREATE VIEW route_band AS
SELECT route_id,
       any_value(route_short_name)              AS route_short_name,
       any_value(route_key)                     AS route_key,
       any_value(direction_name)                AS direction_name,
       time_band,
       count(DISTINCT service_date)             AS days,
       sum(headways)                            AS headways,
       max(buses)                               AS buses,
       max(points_measured)                     AS points_measured,
       round(sum(typical_headway_min * headways) / sum(headways), 2) AS typical_headway_min,
       round(sum(awt_min * headways)             / sum(headways), 2) AS awt_min,
       max(worst_point_awt_min)                 AS worst_point_awt_min,
       round(sum(bunching_pct * headways)       / sum(headways), 1)  AS bunching_pct,
       round(sum(gap_pct * headways)            / sum(headways), 1)  AS gap_pct,
       round(greatest(0, 100
           - 2.0 * least(sum(awt_min * headways)      / sum(headways), 30)
           - 0.8 * sum(bunching_pct * headways)       / sum(headways)
           - 0.4 * sum(gap_pct * headways)            / sum(headways)
       ), 1)                                    AS reliability_score
FROM mart_route_reliability
JOIN complete_band_days USING (service_date, time_band)
GROUP BY route_id, time_band
"""


@st.cache_resource
def connect() -> duckdb.DuckDBPyConnection:
    """In-memory connection with the warehouse attached read-only.

    The views have to live somewhere writable, and the warehouse is opened read-only so that
    the app can never be what corrupts it while dbt is rebuilding.
    """
    con = duckdb.connect()
    # ATTACH takes no bind parameters, so the path goes in literally.
    con.execute(f"ATTACH '{WAREHOUSE.as_posix()}' AS w (READ_ONLY)")
    for table in MARTS:
        con.execute(f"CREATE VIEW {table} AS SELECT * FROM w.main.{table}")
    # The same whole-band-day filter the documents use, so the front page cannot advertise a
    # different headway count from findings.md. See analytics/coverage.py.
    coverage.prepare(con)
    con.execute(
        f"CREATE VIEW geometry AS SELECT * FROM read_parquet('{GEOMETRY.as_posix()}')"
    )
    con.execute(ROUTE_BAND_SQL)
    return con


@st.cache_data(ttl=300)
def query(sql: str, params: tuple = ()) -> pd.DataFrame:
    return connect().execute(sql, list(params)).df()


@st.cache_data(ttl=15)
def fetch_live(max_age_s: int) -> pd.DataFrame:
    """Live positions. Cached for 15 s, which is also how often the feed moves."""
    return live.fetch(max_age_s=max_age_s)


def band_label(band: str) -> str:
    return BAND_LABEL.get(band, band)


# Routes used to be labelled by arithmetic on the realtime id, which was wrong for 470 of 2,103
# groups (docs/route_identity.md). The static feed names them, so the name is read, not computed.


if not WAREHOUSE.exists():
    st.error(
        "No warehouse yet. Build it first:\n\n"
        "```\npython -m analytics.silver\n"
        "python -m analytics.route_geometry\n"
        "python -m analytics.crossings\n"
        "cd analytics/dbt && dbt build --profiles-dir .\n```"
    )
    st.stop()

st.title("Delhi Bus Reliability")
st.caption(
    "How long you actually wait for a Delhi cluster bus, measured from the live GPS feed. "
    "Observed service only — the feed carries no timetable, so nothing here is a claim about "
    "punctuality. See **Method and limits** at the bottom."
)

overview = query("""
    SELECT count(DISTINCT route_id) AS route_directions,
           count(DISTINCT route_key) AS routes,
           sum(headways) AS headways,
           count(DISTINCT service_date) AS days,
           round(avg(awt_min), 1) AS avg_wait
    FROM mart_route_reliability
    JOIN complete_band_days USING (service_date, time_band)
""").iloc[0]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Routes scored", f"{int(overview.routes):,}")
c2.metric("Route directions", f"{int(overview.route_directions):,}")
c3.metric("Headways measured", f"{int(overview.headways):,}")
c4.metric("Typical wait", f"{overview.avg_wait:.1f} min")

tab_live, tab_route, tab_board, tab_method = st.tabs(
    ["Live map", "Route report card", "Leaderboards", "Method and limits"]
)

with tab_live:
    st.caption(
        "Where every bus is now, from the streaming job's Postgres sink. Needs the stack running: "
        "`docker compose up -d` and the Spark job. Nothing here comes from the batch tier."
    )
    left, right = st.columns([1, 3])
    max_age = left.slider("Heard from within (seconds)", 60, 900, live.MAX_AGE_S, step=60)
    radius = right.slider(
        "Call two buses bunched within (metres)", 50, 1000, int(live.BUNCHED_M), step=50
    )
    moving_only = left.checkbox(
        "Only buses that are moving", value=True,
        help="A parked bus keeps transmitting. A depot full of one route's buses is not bunching.",
    )
    if st.button("Refresh", key="live_refresh"):
        st.cache_data.clear()

    try:
        buses = fetch_live(max_age)
        standing = len(buses)
        if moving_only:
            buses = live.moving(buses)
            standing -= len(buses)
        buses = live.mark_bunched(buses, radius)
    except live.LiveStateUnavailable as exc:
        buses = pd.DataFrame()
        st.warning(
            "No live state to show. Start the stack with `docker compose up -d` and run "
            "`docker compose --profile spark run --rm spark`, then refresh.\n\n"
            f"Postgres said: {exc}"
        )

    if not buses.empty:
        s_ = live.summary(buses)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Buses live", f"{s_['buses']:,}")
        m2.metric("Route directions", f"{s_['routes']:,}")
        m3.metric("Bunched now", f"{s_['bunched']:,}", f"{s_['bunched_pct']}% of live buses")
        m4.metric("Oldest fix", f"{s_['oldest_age_s']} s ago",
                  f"{standing:,} standing, hidden" if moving_only else None, delta_color="off")

        # Bunched buses drawn on top and in a different colour: the point of the map is to show
        # the pairs, and at a few thousand points the rest is a backdrop.
        plain = buses[~buses.bunched]
        close = buses[buses.bunched]
        st.pydeck_chart(
            pdk.Deck(
                map_style=None,
                initial_view_state=pdk.ViewState(
                    latitude=float(buses.lat.median()),
                    longitude=float(buses.lon.median()),
                    zoom=9.5,
                ),
                layers=[
                    pdk.Layer(
                        "ScatterplotLayer", data=plain, get_position=["lon", "lat"],
                        get_radius=90, get_fill_color=[70, 130, 180, 140], pickable=True,
                    ),
                    pdk.Layer(
                        "ScatterplotLayer", data=close, get_position=["lon", "lat"],
                        get_radius=160, get_fill_color=[220, 70, 40, 220], pickable=True,
                    ),
                ],
                tooltip={"text": "{label}\nroute {route_id}\n{age_s} s ago"},
            )
        )
        st.caption(
            f"Blue: {len(plain):,} buses. Red: {len(close):,} within {radius} m of another bus "
            "on the same route — the feed's `route_id` is already one direction of one route, so "
            "two buses passing in opposite directions are not counted. A bus parked at a depot "
            "still transmits, so some red is buses standing together rather than running together."
        )
        with st.expander("The bunched buses"):
            st.dataframe(
                close[["route_id", "vehicle_id", "label", "trip_id", "age_s"]]
                .sort_values(["route_id", "vehicle_id"]),
                use_container_width=True, hide_index=True,
            )

with tab_route:
    routes = query("""
        SELECT route_id, route_short_name, route_key, direction_name,
               sum(headways) AS headways
        FROM route_band GROUP BY 1, 2, 3, 4 ORDER BY headways DESC
    """)
    if routes.empty:
        st.info("No routes have enough data yet.")
        st.stop()
    routes["label"] = [
        f"{r.route_short_name}  ({int(r.headways):,} headways)"
        for r in routes.itertuples()
    ]
    picked = st.selectbox("Route", routes["label"], index=0)
    row = routes[routes["label"] == picked].iloc[0]
    rid = str(row.route_id)

    card = query("SELECT * FROM route_band WHERE route_id = ?", (rid,))
    card["band_rank"] = card["time_band"].map({b: i for i, b in enumerate(BAND_ORDER)})
    card = card.sort_values("band_rank")

    best = card.sort_values("reliability_score").iloc[-1]
    worst = card.sort_values("reliability_score").iloc[0]
    m1, m2, m3 = st.columns(3)
    m1.metric("Best time to travel", band_label(best.time_band), f"score {best.reliability_score}")
    m2.metric("Worst", band_label(worst.time_band), f"score {worst.reliability_score}",
              delta_color="inverse")
    m3.metric("Longest typical wait", f"{card['awt_min'].max():.1f} min")

    st.subheader("By time of day")
    show = card[[
        "time_band", "typical_headway_min", "awt_min", "worst_point_awt_min",
        "bunching_pct", "gap_pct", "buses", "points_measured", "days", "reliability_score",
    ]].copy()
    show["time_band"] = show["time_band"].map(band_label)
    st.dataframe(
        show.rename(columns={
            "time_band": "Time of day",
            "typical_headway_min": "Typical gap between buses (min)",
            "awt_min": "What you actually wait (min)",
            "worst_point_awt_min": "Worst stop on the route (min)",
            "bunching_pct": "Bunched %",
            "gap_pct": "Long gaps %",
            "buses": "Buses",
            "points_measured": "Points measured",
            "days": "Days",
            "reliability_score": "Score /100",
        }),
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "**What you actually wait** is the Average Wait Time for someone turning up at a random "
        "moment. It is normally well above half the typical gap: buses arrive unevenly, and more "
        "people are waiting during a long gap than a short one."
    )

    st.subheader("Where on the route the waiting happens")
    points = query("""
        SELECT ref_point_m / 1000.0 AS km_from_start, stop_name, time_band, awt_min,
               median_headway_min
        FROM mart_point_wait WHERE route_id = ? ORDER BY ref_point_m
    """, (rid,))
    all_points = query(
        "SELECT ref_point_m / 1000.0 AS km_from_start, stop_name, ambiguous "
        "FROM mart_route_points WHERE route_id = ? ORDER BY ref_point_m",
        (rid,),
    )
    if points.empty:
        st.info("Not enough crossings along this route to chart.")
    else:
        chart = points.pivot_table(index="km_from_start", columns="time_band", values="awt_min")
        # Reindex onto every reference point on the route, so a point with no measurement
        # becomes a break in the line instead of the chart joining straight across it.
        if not all_points.empty:
            chart = chart.reindex(sorted(all_points["km_from_start"].unique()))
        st.line_chart(
            chart, x_label="km from the start of the route", y_label="wait (min)",
        )
        # The worst stop, by name, is the thing a reader can act on.
        worst = points.loc[points["awt_min"].idxmax()] if not points.empty else None
        if worst is not None and isinstance(worst.get("stop_name"), str):
            st.caption(
                f"Longest wait on this route: **{worst['stop_name']}**, "
                f"{worst['awt_min']:.1f} min at {worst['km_from_start']:.1f} km "
                f"({band_label(worst['time_band'])})."
            )
        missing = int(chart.isna().all(axis=1).sum())
        if missing:
            st.caption(
                f"The line breaks at {missing} of this route's {len(chart)} stops: "
                "either too few buses crossed them, or the path passes close to itself there and "
                "the crossing cannot be told apart. The map below marks the second kind."
            )

    geom = query(
        "SELECT wkt_wgs84, length_m, median_fit_m, pct_within_150m, n_trips_scheduled, "
        "n_shapes FROM geometry "
        "WHERE route_id = ?", (rid,)
    )
    if not geom.empty:
        from shapely import from_wkt

        line = from_wkt(geom.iloc[0].wkt_wgs84)
        coords = [[x, y] for x, y in line.coords]
        st.subheader("The route, as the buses actually drive it")
        flagged = query(
            "SELECT ref_point_m FROM mart_route_points "
            "WHERE route_id = ? AND ambiguous ORDER BY ref_point_m",
            (rid,),
        )
        every_point = query(
            "SELECT ref_point_m FROM mart_route_points WHERE route_id = ? ORDER BY ref_point_m",
            (rid,),
        )["ref_point_m"].tolist()
        dropped = route_map.span_paths(
            line, flagged["ref_point_m"].tolist(), all_points_m=every_point
        )
        layers = [pdk.Layer(
            "PathLayer",
            data=[{"path": coords}],
            get_path="path",
            get_color=[220, 70, 40],
            width_min_pixels=4,
        )]
        if dropped:
            # Drawn over the route, wider, so the eye reads it as a stretch taken out rather
            # than as a second route.
            layers.append(pdk.Layer(
                "PathLayer",
                data=[{"path": path} for path in dropped],
                get_path="path",
                get_color=[130, 130, 145],
                width_min_pixels=7,
            ))
        st.pydeck_chart(pdk.Deck(
            map_style=None,
            initial_view_state=pdk.ViewState(
                latitude=sum(c[1] for c in coords) / len(coords),
                longitude=sum(c[0] for c in coords) / len(coords),
                zoom=10.2,
            ),
            layers=layers,
        ))
        g = geom.iloc[0]
        st.caption(
            f"The route's **official** path from the static feed, used by "
            f"{int(g.n_trips_scheduled)} scheduled trips: {g.length_m / 1000:.1f} km. "
            f"The observed positions sit a median {g.median_fit_m:.0f} m from it, and "
            f"{g.pct_within_150m:.0f}% within 150 m -- this is the one number in the project "
            f"checked against something other than its own output."
        )
        if dropped:
            share = route_map.flagged_share(
                route_map.flagged_spans(
                    flagged["ref_point_m"].tolist(), float(g.length_m),
                    all_points_m=every_point,
                ),
                float(g.length_m),
            )
            st.caption(
                f"**Grey** marks the {share:.0f}% of this route where the path comes back close "
                "to itself. A bus there could be on either strand, so no gap is measured at "
                "those stops and the chart above breaks over them."
            )
        else:
            st.caption(
                "This route never comes back close to itself, so every stop on it is measured."
            )

with tab_board:
    band = st.selectbox("Time of day", BAND_ORDER, index=3, format_func=band_label)
    # Headways are now summed over every whole band-day a route was seen on, so the old bar of
    # 100 let in cells a quarter the size of the median. Days matter separately: a route seen
    # once can top the table on a quiet evening and never repeat it (docs/repeatability.md).
    bar_l, bar_r = st.columns(2)
    min_headways = bar_l.slider("Minimum headways measured", 100, 5000, 1000, step=100)
    min_days = bar_r.slider("Minimum days seen", 1, 8, 3)
    board = query("""
        SELECT route_short_name, reliability_score, awt_min, typical_headway_min,
               bunching_pct, gap_pct, buses, headways, days
        FROM route_band
        WHERE time_band = ? AND headways >= ? AND days >= ?
        ORDER BY reliability_score DESC
    """, (band, min_headways, min_days))
    if board.empty:
        st.info("No routes clear that bar in this time band.")
    else:
        board = board.rename(columns={"route_short_name": "route"})
        left, right = st.columns(2)
        left.subheader("Most reliable")
        left.dataframe(board.head(15), hide_index=True, width="stretch")
        right.subheader("Least reliable")
        right.dataframe(board.tail(15).iloc[::-1], hide_index=True, width="stretch")
        st.caption(
            f"{len(board):,} route directions clear both bars in this band. Each row is the "
            "route rolled up over the whole band-days it was seen on, with rates weighted by "
            "how many headways stand behind them — not a single day's showing."
        )

with tab_method:
    st.markdown("""
### How this is measured

Every 15 seconds the project records Delhi's live bus feed (GTFS-Realtime VehiclePositions from
the Delhi Transport Stack). Each snapshot is deduplicated down to distinct GPS fixes, cleaned, and
turned into reliability metrics:

1. **Route paths are the official ones.** The static GTFS feed ships `shapes.txt`, so each route
   is measured along the path the operator publishes. The buses sit a median **10 m** from it —
   the one figure here checked against something other than this project's own output.
2. **Routes are named, not computed.** The realtime feed sends a bare numeric id; the static feed
   says that id 1 is `102ADOWN` and id 4 is `102AUP`. Until it arrived the pairing had to be
   guessed arithmetically, and the guess merged unrelated routes — see `docs/route_identity.md`.
3. **Waits are measured at the real stops.** The static feed's 6,862 stops are placed on each
   route's official path, and the time a bus passed each one is interpolated between its two
   surrounding GPS fixes. Stops where the route path passes close to itself are dropped — grey on
   the route map — because a position there cannot be placed on one strand or the other. The few
   routes whose scheduled stop order disagrees with their shape fall back to a point every 500 m,
   which is what every route used before the static feed arrived — and which turned out to be
   within 8 m of the real median stop spacing.
4. **Headway** is the gap between one bus and the next at the same point.
5. **What you actually wait** is Average Wait Time, `sum(h²) / (2 × sum(h))`, for a passenger
   arriving at a random moment.
6. **Bunched** means a gap under a quarter of that route's own typical gap for that time of day;
   **long gaps** means over twice it.

### What this is not

- **Not punctuality.** The static feed does carry a timetable now, but it cannot be joined to what
  the buses did: only 6.6% of observed trips start at a time the schedule lists for their route,
  and the nearest scheduled start is a median 5 minutes away. Matching them would be a guess, so
  there is still no Excess Wait Time, no on-time performance, and no count of trips that never ran.
- **Not all of Delhi.** The feed carries cluster buses; DTC buses are listed as coming later.
- **Not boardings.** A crossing is when a bus passed a stop, not whether it stopped, opened its
  doors, or had room. The feed cannot see any of that.
- **Not a long year.** 156 hours over 11 service days, so most route/time-band cells have now
  been seen on more than one day (93.5% of the cells thick enough to score) and the figures here
  are a fortnight's behaviour, not a single evening's. They are still not a season's: no summer,
  no monsoon, no holiday timetable.
- **Not ground-truthed.** Nobody has stood at a stop with a notebook and checked an arrival time.

The feed's own `speed` field is ignored: it moves opposite to how fast buses are really going
(correlation −0.50 against speed derived from positions), so every speed here comes from positions.

Full write-up: `docs/findings.md` and `docs/route_identity.md` in the repository.
""")
