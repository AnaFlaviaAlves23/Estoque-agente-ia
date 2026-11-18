from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional

import services as s

app = FastAPI(title="Controle de Estoque")
FRONT = Path(__file__).resolve().parent.parent / "frontend"


@app.exception_handler(s.RegraNegocioError)
async def regra_handler(request: Request, exc: s.RegraNegocioError):
    return JSONResponse(status_code=400, content={"erro": str(exc)})


class ProdutoIn(BaseModel):
    code: str
    description: str
    unit_price: str
    stock: str


class ProdutoEdit(BaseModel):
    description: Optional[str] = None
    unit_price: Optional[str] = None


class EstoqueIn(BaseModel):
    stock: str


class PedidoIn(BaseModel):
    id: str
    customer: Optional[str] = None


class ItemIn(BaseModel):
    product_code: str
    quantity: str


class QtdIn(BaseModel):
    quantity: str


# ---- produtos ----
@app.get("/api/produtos")
def api_listar_produtos(busca: Optional[str] = None):
    return s.listar_produtos(busca)


@app.post("/api/produtos")
def api_criar_produto(p: ProdutoIn):
    return s.criar_produto(p.code, p.description, p.unit_price, p.stock)


@app.put("/api/produtos/{code}")
def api_editar_produto(code: str, p: ProdutoEdit):
    return s.editar_produto(code, p.description, p.unit_price)


@app.put("/api/produtos/{code}/estoque")
def api_ajustar_estoque(code: str, e: EstoqueIn):
    return s.ajustar_estoque(code, e.stock)


# ---- pedidos ----
@app.get("/api/pedidos")
def api_listar_pedidos(status: Optional[str] = None, busca: Optional[str] = None):
    return s.listar_pedidos(status, busca)


@app.post("/api/pedidos")
def api_criar_pedido(p: PedidoIn):
    return s.criar_pedido(p.id, p.customer)


@app.post("/api/pedidos/{order_id}/itens")
def api_add_item(order_id: str, i: ItemIn):
    return s.adicionar_item(order_id, i.product_code, i.quantity)


@app.put("/api/itens/{item_id}")
def api_alterar_item(item_id: int, q: QtdIn):
    return s.alterar_item(item_id, q.quantity)


@app.delete("/api/itens/{item_id}")
def api_remover_item(item_id: int):
    return s.remover_item(item_id)


@app.post("/api/pedidos/{order_id}/confirmar")
def api_confirmar(order_id: str):
    return s.confirmar_pedido(order_id)


@app.post("/api/pedidos/{order_id}/cancelar")
def api_cancelar(order_id: str):
    return s.cancelar_pedido(order_id)


# ---- front ----
app.mount("/static", StaticFiles(directory=FRONT), name="static")


@app.get("/")
def index():
    return FileResponse(FRONT / "index.html")