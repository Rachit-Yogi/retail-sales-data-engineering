/* =============================================================================
   07_analytics.sql
   TRANSFORMED -> ANALYTICS : business-ready objects + business insight queries

   WHERE TO RUN : Snowsight SQL worksheet, after 05 and 06
   HOW TO RUN   : Run All (sections 1-3 build objects; section 4 is reports)
   RE-RUNNABLE  : Yes (CREATE OR REPLACE)

   Objects created:
     ANALYTICS.CUSTOMER_SALES_SUMMARY  TABLE  one row per customer
     ANALYTICS.PRODUCT_PERFORMANCE     TABLE  one row per product, ranked
     ANALYTICS.MONTHLY_SALES           VIEW   one row per month

   Why two tables and one view?
     TABLE = results are stored; fast to read; must be rebuilt to refresh
             (good for heavier aggregations that dashboards read often).
     VIEW  = a saved query; always up to date; computed each time it is read
             (good for small, always-fresh results).

   REVENUE RULE used everywhere: only Delivered, Shipped and Processing orders
   count as completed sales. Cancelled AND Returned orders are excluded
   (TRANSFORMED.ORDERS.is_revenue_order = FALSE, net_revenue = 0).
   ============================================================================= */

USE ROLE SYSADMIN;
USE WAREHOUSE RETAIL_WH;
USE DATABASE RETAIL_DB;


/* =============================================================================
   SECTION 1 - CUSTOMER_SALES_SUMMARY
   Line by line:
     WITH customer_orders AS (...)  CTE: aggregate orders to one row per customer
       COUNT_IF(is_revenue_order)   number of completed (non-cancelled/returned) orders
       SUM(net_revenue)             total spend (cancelled/returned contribute 0)
       MAX(CASE WHEN ... END)       latest date of a completed purchase
     FROM TRANSFORMED.CUSTOMERS c   start from ALL customers...
     LEFT JOIN customer_orders o    ...so customers with no orders are kept (NULLs)
     COALESCE(x, 0)                 turn those NULLs into 0
     NULLIF(total_orders, 0)        avoid divide-by-zero for customers with 0 orders
     CASE ... END                   segment customers by spend
     RANK() OVER (ORDER BY ...)     1 = biggest spender; ties share a rank
   ============================================================================= */
CREATE OR REPLACE TABLE ANALYTICS.CUSTOMER_SALES_SUMMARY
COMMENT = 'One row per customer: completed orders, spend, AOV, recency, segment'
AS
WITH customer_orders AS (
    SELECT
        customer_id,
        COUNT_IF(is_revenue_order)                           AS total_orders,
        SUM(net_revenue)                                     AS total_spending,
        MAX(CASE WHEN is_revenue_order THEN order_date END)  AS last_purchase_date,
        COUNT_IF(order_status = 'Cancelled')                 AS cancelled_orders,
        COUNT_IF(order_status = 'Returned')                  AS returned_orders
    FROM TRANSFORMED.ORDERS
    GROUP BY customer_id
)
SELECT
    c.customer_id,
    c.full_name                                              AS customer_name,
    c.city,
    c.state,
    COALESCE(o.total_orders, 0)                              AS total_orders,
    CAST(COALESCE(o.total_spending, 0) AS NUMBER(14,2))      AS total_spending,
    CAST(ROUND(o.total_spending / NULLIF(o.total_orders, 0), 2) AS NUMBER(14,2))
                                                             AS average_order_value,  -- NULL if no completed orders
    o.last_purchase_date,
    COALESCE(o.cancelled_orders, 0)                          AS cancelled_orders,
    COALESCE(o.returned_orders, 0)                           AS returned_orders,
    CASE
        WHEN COALESCE(o.total_spending, 0) >= 200000 THEN 'Platinum'
        WHEN COALESCE(o.total_spending, 0) >=  75000 THEN 'Gold'
        WHEN COALESCE(o.total_spending, 0) >=  20000 THEN 'Silver'
        WHEN COALESCE(o.total_spending, 0) >       0 THEN 'Bronze'
        ELSE 'No Purchases'
    END                                                      AS customer_segment,
    RANK() OVER (ORDER BY COALESCE(o.total_spending, 0) DESC) AS spending_rank,
    CURRENT_TIMESTAMP()                                      AS _refreshed_at
FROM TRANSFORMED.CUSTOMERS c
LEFT JOIN customer_orders o
       ON c.customer_id = o.customer_id;


/* =============================================================================
   SECTION 2 - PRODUCT_PERFORMANCE
   Line by line:
     product_sales CTE              units and revenue per product (completed orders only)
     LEFT JOIN from PRODUCTS        products that never sold still appear with 0
     RANK() OVER (ORDER BY revenue DESC)                    overall ranking
     RANK() OVER (PARTITION BY category ORDER BY ...)        ranking inside each category
     SUM(...) OVER ()               grand total over ALL rows (empty window) -> share %
   ============================================================================= */
CREATE OR REPLACE TABLE ANALYTICS.PRODUCT_PERFORMANCE
COMMENT = 'One row per product: units sold, revenue, overall and category rank'
AS
WITH product_sales AS (
    SELECT
        product_id,
        COUNT(*)          AS order_count,
        SUM(quantity)     AS total_units_sold,
        SUM(net_revenue)  AS total_revenue
    FROM TRANSFORMED.ORDERS
    WHERE is_revenue_order                     -- excludes Cancelled and Returned
    GROUP BY product_id
)
SELECT
    p.product_id,
    p.product_name,
    p.category,
    p.brand,
    p.price,
    p.price_band,
    COALESCE(s.order_count, 0)                                   AS order_count,
    COALESCE(s.total_units_sold, 0)                              AS total_units_sold,
    CAST(COALESCE(s.total_revenue, 0) AS NUMBER(14,2))           AS total_revenue,
    RANK() OVER (ORDER BY COALESCE(s.total_revenue, 0) DESC)     AS product_rank,
    RANK() OVER (PARTITION BY p.category
                 ORDER BY COALESCE(s.total_revenue, 0) DESC)     AS category_rank,
    ROUND(100 * COALESCE(s.total_revenue, 0)
              / NULLIF(SUM(COALESCE(s.total_revenue, 0)) OVER (), 0), 2) AS revenue_share_pct,
    CURRENT_TIMESTAMP()                                          AS _refreshed_at
FROM TRANSFORMED.PRODUCTS p
LEFT JOIN product_sales s
       ON p.product_id = s.product_id;


/* =============================================================================
   SECTION 3 - MONTHLY_SALES (view)
   Line by line:
     order_month                       first day of the month (built in step 05)
     COUNT(*)                          completed orders in the month
     SUM(net_revenue)                  revenue in the month
     AVG(net_revenue)                  average order value (all rows here are revenue orders)
     LAG(SUM(net_revenue)) OVER (...)  previous month's revenue -> month-over-month growth
     WHERE is_revenue_order            cancelled/returned orders excluded
     GROUP BY order_month              one row per month
   ============================================================================= */
CREATE OR REPLACE VIEW ANALYTICS.MONTHLY_SALES
COMMENT = 'Completed orders, revenue and AOV per month with month-over-month growth'
AS
SELECT
    order_month                                               AS month,
    TO_CHAR(order_month, 'YYYY-MM')                           AS month_label,
    COUNT(*)                                                  AS total_orders,
    CAST(SUM(net_revenue) AS NUMBER(14,2))                    AS total_revenue,
    CAST(ROUND(AVG(net_revenue), 2) AS NUMBER(14,2))          AS average_order_value,
    COUNT(DISTINCT customer_id)                               AS unique_customers,
    ROUND(100 * (SUM(net_revenue) - LAG(SUM(net_revenue)) OVER (ORDER BY order_month))
              / NULLIF(LAG(SUM(net_revenue)) OVER (ORDER BY order_month), 0), 2)
                                                              AS revenue_growth_pct
FROM TRANSFORMED.ORDERS
WHERE is_revenue_order
GROUP BY order_month;


/* =============================================================================
   SECTION 4 - BUSINESS INSIGHTS (read-only reports)
   ============================================================================= */

-- 4.1 Headline KPIs. Expected on the provided data:
--     8,026 completed orders, revenue 54,748,380.00, AOV 6,821.38
SELECT
    COUNT_IF(is_revenue_order)                                       AS completed_orders,
    COUNT_IF(order_status = 'Cancelled')                             AS cancelled_orders,
    COUNT_IF(order_status = 'Returned')                              AS returned_orders,
    SUM(net_revenue)                                                 AS total_revenue,
    ROUND(SUM(net_revenue) / NULLIF(COUNT_IF(is_revenue_order), 0), 2) AS average_order_value,
    ROUND(100 * COUNT_IF(order_status = 'Cancelled') / COUNT(*), 2)  AS cancellation_rate_pct
FROM TRANSFORMED.ORDERS;

-- 4.2 Monthly trend (festive season Oct-Nov should be the busiest)
SELECT month_label, total_orders, total_revenue, average_order_value, revenue_growth_pct
FROM ANALYTICS.MONTHLY_SALES
ORDER BY month;

-- 4.3 Top 10 customers
SELECT spending_rank, customer_id, customer_name, city, total_orders,
       total_spending, average_order_value, last_purchase_date, customer_segment
FROM ANALYTICS.CUSTOMER_SALES_SUMMARY
ORDER BY spending_rank
LIMIT 10;

-- 4.4 Top 10 products overall
SELECT product_rank, product_id, product_name, category, total_units_sold,
       total_revenue, revenue_share_pct
FROM ANALYTICS.PRODUCT_PERFORMANCE
ORDER BY product_rank
LIMIT 10;

-- 4.5 Top 3 products in EVERY category.
--     QUALIFY filters on the result of a window function (Snowflake feature),
--     the way HAVING filters on the result of GROUP BY. Without QUALIFY you
--     would need a CTE/subquery and WHERE rnk <= 3.
SELECT category,
       product_name,
       total_units_sold,
       total_revenue,
       RANK() OVER (PARTITION BY category ORDER BY total_revenue DESC) AS rnk
FROM ANALYTICS.PRODUCT_PERFORMANCE
QUALIFY rnk <= 3
ORDER BY category, rnk;

-- 4.6 Revenue by category, only categories above INR 10 lakh (GROUP BY + HAVING)
SELECT p.category,
       COUNT(*)                      AS completed_orders,
       SUM(o.quantity)               AS units_sold,
       SUM(o.net_revenue)            AS revenue,
       ROUND(AVG(o.net_revenue), 2)  AS avg_order_value
FROM TRANSFORMED.ORDERS o
INNER JOIN TRANSFORMED.PRODUCTS p ON o.product_id = p.product_id
WHERE o.is_revenue_order
GROUP BY p.category
HAVING SUM(o.net_revenue) > 1000000
ORDER BY revenue DESC;

-- 4.7 Cancellation and return rate by category (CASE inside aggregates)
SELECT p.category,
       COUNT(*)                                                        AS all_orders,
       SUM(CASE WHEN o.order_status = 'Cancelled' THEN 1 ELSE 0 END)   AS cancelled,
       SUM(CASE WHEN o.order_status = 'Returned'  THEN 1 ELSE 0 END)   AS returned,
       ROUND(100 * SUM(CASE WHEN o.order_status IN ('Cancelled', 'Returned') THEN 1 ELSE 0 END)
                 / COUNT(*), 2)                                        AS lost_order_pct
FROM TRANSFORMED.ORDERS o
INNER JOIN TRANSFORMED.PRODUCTS p ON o.product_id = p.product_id
GROUP BY p.category
ORDER BY lost_order_pct DESC;

-- 4.8 Revenue by city - top 10
SELECT c.city, c.state,
       COUNT(DISTINCT o.customer_id) AS buying_customers,
       SUM(o.net_revenue)            AS revenue
FROM TRANSFORMED.ORDERS o
INNER JOIN TRANSFORMED.CUSTOMERS c ON o.customer_id = c.customer_id
WHERE o.is_revenue_order
GROUP BY c.city, c.state
ORDER BY revenue DESC
LIMIT 10;

-- 4.9 Payment method mix
SELECT payment_method,
       COUNT(*)                                            AS orders,
       ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)    AS pct_of_orders,
       SUM(net_revenue)                                    AS revenue
FROM TRANSFORMED.ORDERS
WHERE is_revenue_order
GROUP BY payment_method
ORDER BY orders DESC;

-- 4.10 Loyal customers: 20 or more completed orders (HAVING)
SELECT customer_id, customer_name, total_orders, total_spending
FROM ANALYTICS.CUSTOMER_SALES_SUMMARY
WHERE total_orders >= 20
ORDER BY total_orders DESC;

-- 4.11 Customers who never ordered - re-engagement campaign list (LEFT JOIN anti-join)
SELECT c.customer_id, c.full_name, c.email, c.city, c.registration_date
FROM TRANSFORMED.CUSTOMERS c
LEFT JOIN TRANSFORMED.ORDERS o ON c.customer_id = o.customer_id
WHERE o.order_id IS NULL
ORDER BY c.registration_date;

-- 4.12 Customer segments
SELECT customer_segment,
       COUNT(*)              AS customers,
       SUM(total_spending)   AS segment_revenue,
       ROUND(100 * SUM(total_spending) / SUM(SUM(total_spending)) OVER (), 2) AS pct_of_revenue
FROM ANALYTICS.CUSTOMER_SALES_SUMMARY
GROUP BY customer_segment
ORDER BY segment_revenue DESC;

-- 4.13 Each customer's first and latest order with ROW_NUMBER (window function)
WITH numbered AS (
    SELECT customer_id, order_id, order_date, net_revenue,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date, order_id) AS order_seq
    FROM TRANSFORMED.ORDERS
    WHERE is_revenue_order
)
SELECT customer_id, order_id AS first_order_id, order_date AS first_order_date
FROM numbered
WHERE order_seq = 1
ORDER BY first_order_date, customer_id
LIMIT 20;

-- 4.14 Revenue tests: the three analytics objects must agree with the fact table
SELECT
    (SELECT SUM(net_revenue)    FROM TRANSFORMED.ORDERS)                 AS fact_revenue,
    (SELECT SUM(total_spending) FROM ANALYTICS.CUSTOMER_SALES_SUMMARY)   AS customer_summary_revenue,
    (SELECT SUM(total_revenue)  FROM ANALYTICS.PRODUCT_PERFORMANCE)      AS product_performance_revenue,
    (SELECT SUM(total_revenue)  FROM ANALYTICS.MONTHLY_SALES)            AS monthly_sales_revenue,
    fact_revenue = customer_summary_revenue
      AND fact_revenue = product_performance_revenue
      AND fact_revenue = monthly_sales_revenue                           AS all_match;
