const $ = (id) => document.getElementById(id);

function moeda(v) {
  return "R$ " + Number(v).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function msg(texto, tipo) {
  const el = $("mensagem");
  el.textContent = texto;
  el.className = "msg " + tipo;     // "ok" ou "erro"
  el.dataset.tipo = tipo;
}

async function api(metodo, url, corpo) {
  const opts = { method: metodo, headers: { "Content-Type": "application/json" } };
  if (corpo !== undefined) opts.body = JSON.stringify(corpo);
  const r = await fetch(url, opts);
  const dados = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(dados.erro || "Erro inesperado (" + r.status + ")");
  return dados;
}

// executa uma ação, mostra a mensagem de sucesso/erro e atualiza as listas
async function acao(fn, textoOk) {
  try {
    await fn();
    msg(textoOk, "ok");
  } catch (e) {
    msg("ERRO: " + e.message, "erro");
  }
  await carregarProdutos();
  await carregarPedidos();
}

// ---------------- abas ----------------
function mostrarAba(nome) {
  $("tela-produtos").hidden = nome !== "produtos";
  $("tela-pedidos").hidden = nome !== "pedidos";
  $("aba-produtos").classList.toggle("ativa", nome === "produtos");
  $("aba-pedidos").classList.toggle("ativa", nome === "pedidos");
}
$("aba-produtos").onclick = () => mostrarAba("produtos");
$("aba-pedidos").onclick = () => mostrarAba("pedidos");

// ---------------- produtos ----------------
async function carregarProdutos() {
  const busca = $("prod-busca").value.trim();
  const lista = await api("GET", "/api/produtos" + (busca ? "?busca=" + encodeURIComponent(busca) : ""));
  const tbody = $("tabela-produtos").querySelector("tbody");
  tbody.innerHTML = "";
  for (const p of lista) {
    const tr = document.createElement("tr");
    tr.dataset.testid = "linha-produto-" + p.code;
    tr.innerHTML =
      `<td data-testid="prod-${p.code}-codigo">${p.code}</td>` +
      `<td data-testid="prod-${p.code}-descricao">${p.description}</td>` +
      `<td data-testid="prod-${p.code}-preco">${moeda(p.unit_price)}</td>` +
      `<td data-testid="prod-${p.code}-estoque">${p.stock}</td>`;
    tbody.appendChild(tr);
  }
}

$("btn-cadastrar-produto").onclick = () => acao(async () => {
  await api("POST", "/api/produtos", {
    code: $("prod-codigo").value, description: $("prod-descricao").value,
    unit_price: $("prod-preco").value, stock: $("prod-estoque").value,
  });
  ["prod-codigo", "prod-descricao", "prod-preco", "prod-estoque"].forEach((i) => ($(i).value = ""));
}, "Produto cadastrado com sucesso.");

$("btn-salvar-produto").onclick = () => acao(async () => {
  const corpo = {};
  if ($("edit-descricao").value.trim()) corpo.description = $("edit-descricao").value;
  if ($("edit-preco").value.trim()) corpo.unit_price = $("edit-preco").value;
  if (!Object.keys(corpo).length) throw new Error("Informe a nova descrição e/ou o novo preço.");
  await api("PUT", "/api/produtos/" + encodeURIComponent($("edit-codigo").value.trim()), corpo);
  ["edit-codigo", "edit-descricao", "edit-preco"].forEach((i) => ($(i).value = ""));
}, "Produto atualizado com sucesso.");

$("btn-ajustar-estoque").onclick = () => acao(async () => {
  await api("PUT", "/api/produtos/" + encodeURIComponent($("ajuste-codigo").value.trim()) + "/estoque",
            { stock: $("ajuste-estoque").value });
  ["ajuste-codigo", "ajuste-estoque"].forEach((i) => ($(i).value = ""));
}, "Estoque ajustado com sucesso.");

$("btn-buscar-produtos").onclick = () => acao(async () => {}, "Consulta de produtos atualizada.");

// ---------------- pedidos ----------------
async function carregarPedidos() {
  const busca = $("ped-busca").value.trim();
  const status = $("ped-filtro-status").value;
  const qs = new URLSearchParams();
  if (busca) qs.set("busca", busca);
  if (status) qs.set("status", status);
  const pedidos = await api("GET", "/api/pedidos" + (qs.toString() ? "?" + qs : ""));

  const box = $("lista-pedidos");
  box.innerHTML = "";
  for (const p of pedidos) {
    const rascunho = p.status === "RASCUNHO";
    const card = document.createElement("div");
    card.className = "pedido";
    card.dataset.testid = "pedido-" + p.id;

    let linhas = "";
    for (const i of p.items) {
      const acoes = rascunho
        ? `<input class="qtd" data-testid="item-${i.id}-qtd" value="${i.quantity}">
           <button data-testid="btn-alterar-item-${i.id}" data-item="${i.id}" class="b-alterar">Alterar qtd</button>
           <button data-testid="btn-remover-item-${i.id}" data-item="${i.id}" class="b-remover">Remover</button>`
        : `${i.quantity}`;
      linhas += `<tr data-testid="item-linha-${i.id}">
        <td>${i.product_code}</td><td>${i.description}</td>
        <td>${moeda(i.unit_price)}</td><td>${acoes}</td><td>${moeda(i.subtotal)}</td></tr>`;
    }

    let botoes = "";
    if (rascunho) botoes = `<button data-testid="btn-confirmar-${p.id}" data-pedido="${p.id}" class="b-confirmar">Confirmar pedido</button>`;
    if (p.status === "CONFIRMADO") botoes = `<button data-testid="btn-cancelar-${p.id}" data-pedido="${p.id}" class="b-cancelar">Cancelar pedido</button>`;
    // pedido cancelado: sem botão. Para testar o cancelamento repetido existe o campo "Cancelar pedido por ID".

    card.innerHTML = `
      <h3>Pedido <span data-testid="pedido-${p.id}-id">${p.id}</span>
        — <span class="status ${p.status}" data-testid="pedido-${p.id}-status">${p.status}</span></h3>
      <div>Cliente: <span data-testid="pedido-${p.id}-cliente">${p.customer || "-"}</span></div>
      <table><thead><tr><th>Cód.</th><th>Produto</th><th>Preço</th><th>Qtd</th><th>Subtotal</th></tr></thead>
      <tbody>${linhas}</tbody></table>
      <div>Total: <strong data-testid="pedido-${p.id}-total">${moeda(p.total)}</strong></div>
      <div class="acoes">${botoes}</div>`;
    box.appendChild(card);
  }
}

$("btn-criar-pedido").onclick = () => acao(async () => {
  await api("POST", "/api/pedidos", { id: $("ped-id").value, customer: $("ped-cliente").value });
  $("ped-id").value = ""; $("ped-cliente").value = "";
}, "Pedido criado como rascunho.");

$("btn-add-item").onclick = () => acao(async () => {
  await api("POST", "/api/pedidos/" + encodeURIComponent($("item-pedido").value.trim()) + "/itens",
            { product_code: $("item-produto").value.trim(), quantity: $("item-qtd").value });
  $("item-produto").value = ""; $("item-qtd").value = "";
}, "Item adicionado ao pedido.");

$("btn-cancelar-por-id").onclick = () => {
  const id = $("cancel-id").value.trim();
  acao(async () => {
    await api("POST", `/api/pedidos/${encodeURIComponent(id)}/cancelar`);
    $("cancel-id").value = "";
  }, `Pedido ${id} cancelado com sucesso.`);
};

$("btn-buscar-pedidos").onclick = () => acao(async () => {}, "Consulta de pedidos atualizada.");

// ações dentro dos cartões de pedido (delegação de eventos)
$("lista-pedidos").addEventListener("click", (ev) => {
  const b = ev.target.closest("button");
  if (!b) return;
  if (b.classList.contains("b-confirmar"))
    acao(() => api("POST", `/api/pedidos/${encodeURIComponent(b.dataset.pedido)}/confirmar`),
         `Pedido ${b.dataset.pedido} confirmado com sucesso.`);
  else if (b.classList.contains("b-cancelar"))
    acao(() => api("POST", `/api/pedidos/${encodeURIComponent(b.dataset.pedido)}/cancelar`),
         `Pedido ${b.dataset.pedido} cancelado com sucesso.`);
  else if (b.classList.contains("b-alterar")) {
    const qtd = document.querySelector(`[data-testid="item-${b.dataset.item}-qtd"]`).value;
    acao(() => api("PUT", `/api/itens/${b.dataset.item}`, { quantity: qtd }), "Quantidade do item alterada.");
  } else if (b.classList.contains("b-remover"))
    acao(() => api("DELETE", `/api/itens/${b.dataset.item}`), "Item removido do pedido.");
});

// inicialização
carregarProdutos().then(carregarPedidos);