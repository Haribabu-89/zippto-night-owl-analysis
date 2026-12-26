-- Zippto Night Owl | DuckDB SQL
-- Run from project root. CSV files expected in data/.
-- Canonical rule: deduplicate by order_id, prefer app row; UTC Z timestamps -> IST +330 min.
CREATE OR REPLACE VIEW raw_orders AS
SELECT *,
  CASE WHEN RIGHT(created_at,1)='Z'
       THEN CAST(REPLACE(REPLACE(created_at,'T',' '),'Z','') AS TIMESTAMP) + INTERVAL 330 MINUTE
       ELSE CAST(created_at AS TIMESTAMP) END AS ts_ist,
  CASE
    WHEN LOWER(TRIM(city)) IN ('bombay','mumbai') THEN 'Mumbai'
    WHEN LOWER(TRIM(city)) IN ('bangalore','bengaluru','blr') THEN 'Bengaluru'
    WHEN LOWER(TRIM(city)) IN ('gurgaon','gurugram') THEN 'Gurugram'
    WHEN LOWER(TRIM(city)) IN ('hyd','hyderabad') THEN 'Hyderabad'
  END AS city_clean
FROM read_csv_auto('data/orders.csv');
CREATE OR REPLACE VIEW deduped AS
SELECT * EXCLUDE (rn) FROM (
 SELECT *, ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY CASE WHEN source_system='app' THEN 0 ELSE 1 END) rn
 FROM raw_orders
) WHERE rn=1;
CREATE OR REPLACE VIEW delivered AS
SELECT *, EXTRACT(HOUR FROM ts_ist)::INT AS hour,
       EXTRACT(HOUR FROM ts_ist)::INT BETWEEN 0 AND 3 AS is_night
FROM deduped WHERE status='DELIVERED' AND NOT is_test;
CREATE OR REPLACE VIEW since_launch AS
SELECT * FROM delivered WHERE ts_ist >= TIMESTAMP '2026-09-28 00:00:00';
CREATE OR REPLACE VIEW linked_refunds AS
SELECT r.order_id AS refund_order_id, REPLACE(r.order_id,'-R','') AS order_id,
       d.city_clean, d.ts_ist, d.is_night, r.gmv AS refund_gmv
FROM deduped r JOIN delivered d ON REPLACE(r.order_id,'-R','')=d.order_id
WHERE r.status='REFUNDED' AND d.ts_ist >= TIMESTAMP '2026-09-28 00:00:00';

-- Q1
SELECT COUNT(*) AS delivered_orders_after_cleaning FROM delivered;
-- Q2
SELECT s.city_clean, SUM(s.gmv) gross_gmv,
       COALESCE(SUM(r.refund_gmv),0) AS refund_gmv,
       SUM(s.gmv)+COALESCE(SUM(r.refund_gmv),0) AS net_gmv
FROM since_launch s LEFT JOIN linked_refunds r USING(order_id)
GROUP BY 1 ORDER BY net_gmv DESC;
-- Q3
SELECT 100.0*COUNT(*) FILTER(WHERE is_night)/COUNT(*) AS night_order_share_pct FROM since_launch;
-- Q4
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END period, AVG(gmv) AS average_gmv
FROM since_launch GROUP BY 1;
-- Q5
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END period,
  100.0*AVG((delivered_minutes<=promised_minutes)::INT) AS on_time_pct
FROM since_launch GROUP BY 1;
-- Q6: fixed night cost includes every enabled store-night, including zero-order nights.
WITH costed AS (
 SELECT s.*, 0.22*(gmv-discount)+delivery_fee AS net_revenue,
        c.rider_cost_per_order+7.0 AS variable_cost
 FROM since_launch s JOIN read_csv_auto('data/cost_rider_by_hour.csv') c ON s.hour=c.hour
), fixed AS (
 SELECT COUNT(*) FILTER(WHERE night_enabled)*
        (DATE_DIFF('day',DATE '2026-09-28',(SELECT MAX(ts_ist)::DATE FROM since_launch))+1)*2300.0 AS fixed_cost
 FROM read_csv_auto('data/stores.csv')
)
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END period,
 (SUM(net_revenue-variable_cost)-CASE WHEN is_night THEN MAX(fixed_cost) ELSE 0 END)/COUNT(*) AS contribution_margin_per_order
FROM costed CROSS JOIN fixed GROUP BY 1;
-- Q7: night CM by city; subtract all enabled store-nights in that city.
WITH v AS (
 SELECT s.city_clean, COUNT(*) n,
        SUM(0.22*(s.gmv-s.discount)+s.delivery_fee-c.rider_cost_per_order-7.0) variable_cm
 FROM since_launch s JOIN read_csv_auto('data/cost_rider_by_hour.csv') c ON s.hour=c.hour
 WHERE s.is_night GROUP BY 1
), st AS (
 SELECT CASE WHEN LOWER(city)='bengaluru' THEN 'Bengaluru' ELSE city END city_clean,
        COUNT(*) FILTER(WHERE night_enabled) enabled_stores
 FROM read_csv_auto('data/stores.csv') GROUP BY 1
), nights AS (
 SELECT DATE_DIFF('day',DATE '2026-09-28',(SELECT MAX(ts_ist)::DATE FROM since_launch))+1 n_nights
)
SELECT v.city_clean,(v.variable_cm-st.enabled_stores*n_nights*2300)/v.n AS night_cm_per_order
FROM v JOIN st USING(city_clean) CROSS JOIN nights ORDER BY 2 LIMIT 1;
-- Q8
WITH c AS (SELECT customer_id,COUNT(*) n FROM since_launch WHERE is_night GROUP BY 1)
SELECT COUNT(*) night_customers,COUNT(*) FILTER(WHERE n>=2) repeat_customers,
       100.0*COUNT(*) FILTER(WHERE n>=2)/COUNT(*) repeat_rate_pct FROM c;
-- Q9
SELECT CASE WHEN s.is_night THEN 'Night' ELSE 'Day' END period,
       SUM(s.gmv) gross_gmv,-SUM(COALESCE(r.refund_gmv,0)) refunded_gmv,
       100.0*-SUM(COALESCE(r.refund_gmv,0))/SUM(s.gmv) refund_rate_pct
FROM since_launch s LEFT JOIN linked_refunds r USING(order_id) GROUP BY 1;
-- Q10
SELECT COUNT(*)-COUNT(DISTINCT order_id) duplicate_rows_removed FROM raw_orders;
-- Q11
SELECT COUNT(*) utc_stamped_raw_rows FROM read_csv_auto('data/orders.csv') WHERE RIGHT(created_at,1)='Z';
-- Q12
WITH n AS (SELECT customer_id,COUNT(*) night_orders FROM since_launch WHERE is_night GROUP BY 1),
 g AS (SELECT e.experiment_group,COUNT(*) assigned_users,SUM(COALESCE(n.night_orders,0)) night_orders
       FROM read_csv_auto('data/experiment_assignment.csv') e LEFT JOIN n USING(customer_id) GROUP BY 1),
 r AS (SELECT *,night_orders::DOUBLE/assigned_users orders_per_assigned_user FROM g)
SELECT *,100.0*(MAX(orders_per_assigned_user) FILTER(WHERE experiment_group='free_delivery')/
 MAX(orders_per_assigned_user) FILTER(WHERE experiment_group='control')-1) lift_pct
FROM r GROUP BY ALL;
