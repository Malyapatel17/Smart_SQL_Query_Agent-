from sqlalchemy import create_engine, text

DATABASE_URL = "sqlite:///C:/Users/malya/Downloads/test.sqlite"

engine = create_engine(DATABASE_URL)

with engine.connect() as conn:
    result = conn.execute(text("SELECT T1.customer_unique_id FROM customers AS T1 INNER JOIN orders AS T2 ON T1.customer_id = T2.customer_id GROUP BY T1.customer_unique_id HAVING MAX(T2.order_purchase_timestamp) < (SELECT DATE(MAX(order_purchase_timestamp), '-6 months') FROM orders);"))
    for row in result:
        print(row)
