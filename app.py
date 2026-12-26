from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Zippto Night Owl", layout="wide")
st.title("Zippto Night Owl | Night delivery economics")

DATA_DIR = Path(__file__).parent / "data"


def read_csv_required(filename, **kwargs):
    path = DATA_DIR / filename
    if not path.exists():
        available = sorted(p.name for p in DATA_DIR.glob("*"))
        st.error(f"Required file is missing: data/{filename}")
        st.write("Files currently found in the data folder:", available)
        st.stop()
    return pd.read_csv(path, **kwargs)


# Support either compressed upload or the original CSV filename.
orders_gz = DATA_DIR / "since_launch_orders.csv.gz"
orders_csv = DATA_DIR / "since_launch_orders.csv"
if orders_gz.exists():
    df = pd.read_csv(orders_gz, compression="gzip", parse_dates=["ts_ist"])
elif orders_csv.exists():
    df = pd.read_csv(orders_csv, parse_dates=["ts_ist"])
else:
    st.error("Missing data/since_launch_orders.csv.gz (or since_launch_orders.csv).")
    st.write("Upload the cleaned order file into the repository's data/ folder.")
    st.stop()

exp = read_csv_required("experiment_assignment.csv")
cm = read_csv_required("city_hourband_margin.csv")
weekly_exp = read_csv_required("weekly_experiment.csv")
experiment_summary = read_csv_required("experiment_summary.csv")

# Normalize types and join experiment assignment.
df["night"] = df["night"].astype(str).str.lower().isin(["true", "1", "yes"])
df["week"] = pd.to_numeric(df["week"], errors="coerce").fillna(0).astype(int)
df["hour"] = pd.to_numeric(df["hour"], errors="coerce")
df["ts_ist"] = pd.to_datetime(df["ts_ist"], errors="coerce")
df = df.merge(
    exp[["customer_id", "experiment_group"]].drop_duplicates("customer_id"),
    on="customer_id",
    how="left",
)
df["hour_band"] = df["night"].map(
    {True: "Night (00:00–03:59)", False: "Day"}
)

# Sidebar filters.
st.sidebar.header("Dashboard filters")
city_options = ["All"] + sorted(df["city_clean"].dropna().astype(str).unique().tolist())
city = st.sidebar.selectbox("City", city_options)
band_options = ["Night (00:00–03:59)", "Day"]
bands = st.sidebar.multiselect("Hour band", band_options, default=band_options)
week_values = sorted(df["week"].dropna().unique().tolist())
if week_values:
    week_range = st.sidebar.slider(
        "Week range",
        min_value=int(min(week_values)),
        max_value=int(max(week_values)),
        value=(int(min(week_values)), int(max(week_values))),
    )
else:
    week_range = (0, 0)
group_options = ["All"] + sorted(
    df["experiment_group"].dropna().astype(str).unique().tolist()
)
group = st.sidebar.selectbox("Experiment group", group_options)

x = df[
    df["hour_band"].isin(bands)
    & df["week"].between(week_range[0], week_range[1])
].copy()
if city != "All":
    x = x[x["city_clean"] == city]
if group != "All":
    x = x[x["experiment_group"] == group]

# Variable contribution is shown for the currently filtered order set.
# Fully-loaded night contribution, including zero-order store-nights, is
# shown separately in the precomputed city/hour-band economics table.
x["net_revenue"] = 0.22 * (x["gmv"] - x["discount"]) + x["delivery_fee"]
rider = read_csv_required("cost_rider_by_hour.csv")
x = x.merge(rider, on="hour", how="left")
x["variable_cm"] = (
    x["net_revenue"] - x["rider_cost_per_order"].fillna(0) - 7
)

night_x = x[x["night"]]
night_customer_orders = night_x.groupby("customer_id").size()
repeat_rate = (
    100 * night_customer_orders.ge(2).mean()
    if len(night_customer_orders)
    else 0.0
)
on_time_pct = (
    100 * (x["delivered_minutes"] <= x["promised_minutes"]).mean()
    if len(x)
    else 0.0
)
cm_per_order = x["variable_cm"].mean() if len(x) else 0.0

c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Delivered orders", f"{len(x):,}")
c2.metric("GMV", f"INR {x['gmv'].sum():,.0f}")
c3.metric("AOV", f"INR {x['gmv'].mean():,.2f}" if len(x) else "—")
c4.metric("Variable CM / order", f"INR {cm_per_order:,.2f}" if len(x) else "—")
c5.metric("On-time", f"{on_time_pct:.1f}%")
c6.metric("Night repeat rate", f"{repeat_rate:.1f}%")

st.caption(
    "The headline contribution metric is variable contribution. "
    "The table below contains fully loaded night contribution, including "
    "night-store costs for store-nights with zero orders."
)

left, right = st.columns(2)
with left:
    st.subheader("Orders and GMV by week")
    if len(x):
        weekly = (
            x.groupby("week", as_index=False)
            .agg(orders=("order_id", "count"), gmv=("gmv", "sum"))
        )
        st.plotly_chart(
            px.bar(weekly, x="week", y="orders", hover_data=["gmv"]),
            use_container_width=True,
        )
    else:
        st.info("No orders match the selected filters.")

with right:
    st.subheader("Orders by hour")
    if len(x):
        hourly = (
            x.groupby("hour", as_index=False)
            .agg(orders=("order_id", "count"), gmv=("gmv", "sum"))
        )
        st.plotly_chart(
            px.bar(hourly, x="hour", y="orders", hover_data=["gmv"]),
            use_container_width=True,
        )

st.subheader("Unit economics by city and hour band")
show = cm.copy()
if city != "All":
    show = show[show["city"] == city]
st.dataframe(show, use_container_width=True, hide_index=True)

st.subheader("Experiment group readout")
st.dataframe(experiment_summary, use_container_width=True, hide_index=True)

st.subheader("Night orders per assigned user by week")
# The supplied CSV uses free_per_user (not free_delivery_per_user).
required_week_cols = {"week", "free_per_user", "control_per_user"}
if required_week_cols.issubset(weekly_exp.columns):
    weekly_plot = weekly_exp.rename(
        columns={
            "free_per_user": "Free delivery",
            "control_per_user": "Control",
        }
    )
    st.plotly_chart(
        px.line(
            weekly_plot,
            x="week",
            y=["Free delivery", "Control"],
            markers=True,
        ),
        use_container_width=True,
    )
else:
    st.error(
        "weekly_experiment.csv must contain: "
        "week, free_per_user, control_per_user."
    )
    st.dataframe(weekly_exp, use_container_width=True, hide_index=True)

st.subheader("Order drill-down")
drill_cols = [
    "order_id",
    "customer_id",
    "city_clean",
    "ts_ist",
    "hour",
    "hour_band",
    "gmv",
    "discount",
    "delivery_fee",
    "promised_minutes",
    "delivered_minutes",
    "experiment_group",
]
available_cols = [col for col in drill_cols if col in x.columns]
st.dataframe(
    x[available_cols].sort_values("ts_ist", ascending=False),
    use_container_width=True,
    hide_index=True,
)
