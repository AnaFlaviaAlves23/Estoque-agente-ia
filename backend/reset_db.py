from db import get_conn
import services as s

with get_conn() as conn, conn.cursor() as cur:
    cur.execute("DELETE FROM order_items")
    cur.execute("DELETE FROM orders")
    cur.execute("DELETE FROM products")

s.criar_produto("1", "Mouse", "50,00", 10)
s.criar_produto("2", "Teclado", "120,00", 8)
s.criar_produto("3", "Monitor", "800,00", 5)
print("Banco resetado com Mouse, Teclado e Monitor.")