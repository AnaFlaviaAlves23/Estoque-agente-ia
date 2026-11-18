from collections import defaultdict
from decimal import Decimal

from db import get_conn


class RegraNegocioError(Exception):
    """Erro de regra de negócio, com mensagem clara para o usuário."""


# ---------- helpers ----------

def _int_positivo(valor, campo):
    try:
        n = int(valor)
    except (TypeError, ValueError):
        raise RegraNegocioError(f"{campo} inválida: '{valor}' não é um número inteiro.")
    return n


def _preco(valor):
    try:
        p = Decimal(str(valor).replace(",", "."))
    except Exception:
        raise RegraNegocioError(f"Preço inválido: '{valor}'.")
    if p < 0:
        raise RegraNegocioError("Preço inválido: não pode ser negativo.")
    return p.quantize(Decimal("0.01"))


def _limpar(texto, campo, obrigatorio=True):
    texto = (texto or "").strip()
    if obrigatorio and not texto:
        raise RegraNegocioError(f"{campo} é obrigatório(a).")
    return texto


def _get_produto(cur, code, lock=False):
    sql = "SELECT * FROM products WHERE code=%s" + (" FOR UPDATE" if lock else "")
    cur.execute(sql, (code,))
    return cur.fetchone()


def _get_pedido(cur, order_id, lock=False):
    sql = "SELECT * FROM orders WHERE id=%s" + (" FOR UPDATE" if lock else "")
    cur.execute(sql, (order_id,))
    pedido = cur.fetchone()
    if not pedido:
        raise RegraNegocioError(f"Pedido '{order_id}' não existe.")
    return pedido


def _exigir_rascunho(pedido):
    if pedido["status"] != "RASCUNHO":
        raise RegraNegocioError(
            f"Pedido '{pedido['id']}' está {pedido['status']}: só pedidos em "
            "RASCUNHO podem ter itens alterados. Cancele e crie outro pedido."
        )


# ---------- produtos ----------

def criar_produto(code, description, unit_price, stock):
    code = _limpar(code, "Código")
    description = _limpar(description, "Descrição")
    preco = _preco(unit_price)
    estoque = _int_positivo(stock, "Quantidade em estoque")
    if estoque < 0:
        raise RegraNegocioError("Quantidade em estoque não pode ser negativa.")
    with get_conn() as conn, conn.cursor() as cur:
        if _get_produto(cur, code):
            raise RegraNegocioError(f"Código de produto '{code}' já está em uso.")
        cur.execute(
            "INSERT INTO products (code, description, unit_price, stock) "
            "VALUES (%s,%s,%s,%s)",
            (code, description, preco, estoque),
        )
    return {"code": code}


def editar_produto(code, description=None, unit_price=None):
    with get_conn() as conn, conn.cursor() as cur:
        if not _get_produto(cur, code, lock=True):
            raise RegraNegocioError(f"Produto '{code}' não existe.")
        if description is not None:
            cur.execute("UPDATE products SET description=%s WHERE code=%s",
                        (_limpar(description, "Descrição"), code))
        if unit_price is not None:
            cur.execute("UPDATE products SET unit_price=%s WHERE code=%s",
                        (_preco(unit_price), code))
    return {"code": code}


def ajustar_estoque(code, stock):
    novo = _int_positivo(stock, "Quantidade em estoque")
    if novo < 0:
        raise RegraNegocioError("Quantidade em estoque não pode ser negativa.")
    with get_conn() as conn, conn.cursor() as cur:
        if not _get_produto(cur, code, lock=True):
            raise RegraNegocioError(f"Produto '{code}' não existe.")
        cur.execute("UPDATE products SET stock=%s WHERE code=%s", (novo, code))
    return {"code": code, "stock": novo}


def listar_produtos(busca=None):
    with get_conn() as conn, conn.cursor() as cur:
        if busca:
            like = f"%{busca}%"
            cur.execute(
                "SELECT * FROM products WHERE code LIKE %s OR description LIKE %s "
                "ORDER BY code", (like, like))
        else:
            cur.execute("SELECT * FROM products ORDER BY code")
        return cur.fetchall()


# ---------- pedidos ----------

def criar_pedido(order_id, customer=None):
    order_id = _limpar(order_id, "Identificador do pedido")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM orders WHERE id=%s", (order_id,))
        if cur.fetchone():
            raise RegraNegocioError(f"Identificador de pedido '{order_id}' já está em uso.")
        cur.execute("INSERT INTO orders (id, customer) VALUES (%s,%s)",
                    (order_id, (customer or "").strip() or None))
    return {"id": order_id}


def adicionar_item(order_id, product_code, quantity):
    qtd = _int_positivo(quantity, "Quantidade")
    if qtd <= 0:
        raise RegraNegocioError("Quantidade inválida: deve ser maior que zero.")
    with get_conn() as conn, conn.cursor() as cur:
        pedido = _get_pedido(cur, order_id, lock=True)
        _exigir_rascunho(pedido)
        if not _get_produto(cur, product_code):
            raise RegraNegocioError(f"Produto '{product_code}' não existe.")
        cur.execute("INSERT INTO order_items (order_id, product_code, quantity) "
                    "VALUES (%s,%s,%s)", (order_id, product_code, qtd))
    return {"order_id": order_id}


def alterar_item(item_id, quantity):
    qtd = _int_positivo(quantity, "Quantidade")
    if qtd <= 0:
        raise RegraNegocioError("Quantidade inválida: deve ser maior que zero.")
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM order_items WHERE id=%s", (item_id,))
        item = cur.fetchone()
        if not item:
            raise RegraNegocioError(f"Item '{item_id}' não existe.")
        _exigir_rascunho(_get_pedido(cur, item["order_id"], lock=True))
        cur.execute("UPDATE order_items SET quantity=%s WHERE id=%s", (qtd, item_id))
    return {"order_id": item["order_id"]}


def remover_item(item_id):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM order_items WHERE id=%s", (item_id,))
        item = cur.fetchone()
        if not item:
            raise RegraNegocioError(f"Item '{item_id}' não existe.")
        _exigir_rascunho(_get_pedido(cur, item["order_id"], lock=True))
        cur.execute("DELETE FROM order_items WHERE id=%s", (item_id,))
    return {"order_id": item["order_id"]}


def confirmar_pedido(order_id):
    with get_conn() as conn, conn.cursor() as cur:
        pedido = _get_pedido(cur, order_id, lock=True)
        if pedido["status"] == "CONFIRMADO":
            raise RegraNegocioError(f"Pedido '{order_id}' já está confirmado.")
        if pedido["status"] == "CANCELADO":
            raise RegraNegocioError(f"Pedido '{order_id}' está cancelado e não pode ser confirmado.")

        cur.execute("SELECT * FROM order_items WHERE order_id=%s", (order_id,))
        itens = cur.fetchall()
        if not itens:
            raise RegraNegocioError("Pedido sem itens não pode ser confirmado.")

        # soma por produto (um produto pode aparecer várias vezes)
        por_produto = defaultdict(int)
        for it in itens:
            por_produto[it["product_code"]] += it["quantity"]

        # trava as linhas em ordem fixa (evita deadlock) e valida TODO o estoque
        produtos = {}
        for code in sorted(por_produto):
            prod = _get_produto(cur, code, lock=True)
            if not prod:
                raise RegraNegocioError(f"Produto '{code}' não existe.")
            produtos[code] = prod
            if prod["stock"] < por_produto[code]:
                raise RegraNegocioError(
                    f"Estoque insuficiente para '{code}' ({prod['description']}): "
                    f"solicitado {por_produto[code]}, disponível {prod['stock']}."
                )

        # tudo validado: baixa estoque, congela preços, calcula total
        total = Decimal("0.00")
        for code, qtd in por_produto.items():
            cur.execute("UPDATE products SET stock = stock - %s WHERE code=%s", (qtd, code))
        for it in itens:
            preco = produtos[it["product_code"]]["unit_price"]
            cur.execute("UPDATE order_items SET unit_price=%s WHERE id=%s",
                        (preco, it["id"]))
            total += preco * it["quantity"]
        cur.execute(
            "UPDATE orders SET status='CONFIRMADO', total=%s, confirmed_at=NOW() WHERE id=%s",
            (total, order_id))
    return {"id": order_id, "total": str(total)}


def cancelar_pedido(order_id):
    with get_conn() as conn, conn.cursor() as cur:
        pedido = _get_pedido(cur, order_id, lock=True)
        if pedido["status"] == "CANCELADO":
            raise RegraNegocioError(
                f"Pedido '{order_id}' já foi cancelado; o estoque não é devolvido novamente.")
        if pedido["status"] == "RASCUNHO":
            raise RegraNegocioError(
                f"Pedido '{order_id}' é um rascunho e não foi confirmado: "
                "não há o que cancelar (estoque ainda não foi baixado).")

        cur.execute("SELECT product_code, SUM(quantity) AS qtd FROM order_items "
                    "WHERE order_id=%s GROUP BY product_code ORDER BY product_code",
                    (order_id,))
        for linha in cur.fetchall():
            cur.execute("SELECT code FROM products WHERE code=%s FOR UPDATE",
                        (linha["product_code"],))
            cur.execute("UPDATE products SET stock = stock + %s WHERE code=%s",
                        (linha["qtd"], linha["product_code"]))
        cur.execute("UPDATE orders SET status='CANCELADO', cancelled_at=NOW() WHERE id=%s",
                    (order_id,))
    return {"id": order_id}


def _itens_do_pedido(cur, order_id):
    cur.execute(
        "SELECT i.id, i.product_code, p.description, i.quantity, "
        "COALESCE(i.unit_price, p.unit_price) AS unit_price "
        "FROM order_items i JOIN products p ON p.code=i.product_code "
        "WHERE i.order_id=%s ORDER BY i.id", (order_id,))
    itens = cur.fetchall()
    for it in itens:
        it["subtotal"] = it["unit_price"] * it["quantity"]
    return itens


def listar_pedidos(status=None, busca=None):
    with get_conn() as conn, conn.cursor() as cur:
        sql, params = "SELECT * FROM orders WHERE 1=1", []
        if status:
            sql += " AND status=%s"; params.append(status)
        if busca:
            sql += " AND (id LIKE %s OR customer LIKE %s)"
            params += [f"%{busca}%", f"%{busca}%"]
        cur.execute(sql + " ORDER BY created_at, id", params)
        pedidos = cur.fetchall()
        for p in pedidos:
            p["items"] = _itens_do_pedido(cur, p["id"])
            if p["total"] is None:  # rascunho: total prévio (informativo)
                p["total"] = sum((i["subtotal"] for i in p["items"]), Decimal("0.00"))
        return pedidos