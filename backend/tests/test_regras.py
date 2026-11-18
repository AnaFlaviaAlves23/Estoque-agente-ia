import pytest
from decimal import Decimal

import services as s
from db import get_conn


@pytest.fixture(autouse=True)
def banco_limpo():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM order_items")
        cur.execute("DELETE FROM orders")
        cur.execute("DELETE FROM products")
    s.criar_produto("1", "Mouse", "50,00", 10)
    s.criar_produto("2", "Teclado", "120,00", 8)
    s.criar_produto("3", "Monitor", "800,00", 5)


def estoque(code):
    return next(p["stock"] for p in s.listar_produtos() if p["code"] == code)


def test_exemplo_do_enunciado():
    s.criar_pedido("001")
    s.adicionar_item("001", "3", 2)
    s.adicionar_item("001", "2", 1)
    s.adicionar_item("001", "1", 1)
    r = s.confirmar_pedido("001")
    assert Decimal(r["total"]) == Decimal("1770.00")
    assert (estoque("3"), estoque("2"), estoque("1")) == (3, 7, 9)


def test_estoque_insuficiente_nao_altera_nada():
    s.criar_pedido("010")
    s.adicionar_item("010", "1", 2)
    s.adicionar_item("010", "3", 6)
    with pytest.raises(s.RegraNegocioError, match="Estoque insuficiente"):
        s.confirmar_pedido("010")
    assert (estoque("1"), estoque("3")) == (10, 5)


def test_produto_repetido_soma_quantidades():
    s.criar_pedido("011")
    s.adicionar_item("011", "3", 3)
    s.adicionar_item("011", "3", 3)
    with pytest.raises(s.RegraNegocioError, match="Estoque insuficiente"):
        s.confirmar_pedido("011")


def test_cancelamento_devolve_uma_unica_vez():
    s.criar_pedido("002")
    s.adicionar_item("002", "1", 2)
    s.confirmar_pedido("002")
    assert estoque("1") == 8
    s.cancelar_pedido("002")
    assert estoque("1") == 10
    with pytest.raises(s.RegraNegocioError, match="já foi cancelado"):
        s.cancelar_pedido("002")
    assert estoque("1") == 10


def test_preco_congelado_apos_confirmacao():
    s.criar_pedido("003")
    s.adicionar_item("003", "1", 1)
    s.confirmar_pedido("003")
    s.editar_produto("1", unit_price="99,00")
    ped = next(p for p in s.listar_pedidos() if p["id"] == "003")
    assert ped["total"] == Decimal("50.00")


def test_item_confirmado_nao_editavel():
    s.criar_pedido("004")
    s.adicionar_item("004", "1", 1)
    s.confirmar_pedido("004")
    with pytest.raises(s.RegraNegocioError, match="RASCUNHO"):
        s.adicionar_item("004", "1", 1)


def test_validacoes_basicas():
    with pytest.raises(s.RegraNegocioError, match="já está em uso"):
        s.criar_produto("1", "Outro", "1", 1)
    s.criar_pedido("005")
    with pytest.raises(s.RegraNegocioError, match="já está em uso"):
        s.criar_pedido("005")
    with pytest.raises(s.RegraNegocioError, match="não existe"):
        s.adicionar_item("005", "999", 1)
    with pytest.raises(s.RegraNegocioError, match="maior que zero"):
        s.adicionar_item("005", "1", 0)
    with pytest.raises(s.RegraNegocioError, match="negativa"):
        s.ajustar_estoque("1", -1)