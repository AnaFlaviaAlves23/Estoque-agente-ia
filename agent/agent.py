"""Agente de IA (Gemini) que opera a interface web (navegador visível) via Playwright.
Não acessa banco, API nem funções internas: só navega, clica, preenche e lê a tela."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.stdout.reconfigure(encoding="utf-8")

BASE_URL = os.getenv("APP_URL", "http://localhost:8000")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
MAX_PASSOS = 40
TIMEOUT_MS = 40000  # limite por chamada ao modelo
LOG_DIR = Path(__file__).resolve().parent / "logs"
REGISTRO_MD = ROOT / "docs" / "registros.md"

SYSTEM = """Você é um agente que opera um sistema de controle de estoque e pedidos \
EXCLUSIVAMENTE pela interface web, como faria uma pessoa: abrir página, clicar, \
preencher campos, selecionar opções e ler a tela. Você não tem acesso a banco, API ou código.

Procedimento obrigatório:
1. Chame definir_esperado ANTES de agir, descrevendo o resultado correto segundo as regras abaixo.
2. Use ler_tela para descobrir os campos/botões disponíveis (testid) e os dados exibidos. \
Há abas de navegação (Produtos e Pedidos); elementos de uma aba só aparecem quando ela está aberta. \
Nunca invente códigos de produto: descubra-os lendo a tabela de produtos.
3. Execute as ações com clicar, preencher e selecionar (use o testid exato mostrado por ler_tela). \
Cada ação devolve a mensagem exibida na tela.
4. Depois da última ação, chame ler_tela para VERIFICAR o resultado real (total do pedido, \
situação, estoque na aba Produtos, etc.). Se o comando pede conferir total ou estoque, abra a aba certa e leia.
5. Chame finalizar com o que foi OBSERVADO (só fatos lidos na tela), a conclusão e se o \
comportamento observado corresponde ao esperado.

Regras do sistema (para montar o resultado esperado):
- Produto: código único, descrição, preço, estoque (nunca negativo). Códigos duplicados são rejeitados.
- Pedido: identificador único; nasce como RASCUNHO e permite adicionar/alterar/remover itens. \
O estoque só é baixado ao CONFIRMAR; o total usa os preços do cadastro.
- Confirmar verifica o estoque de todos os itens (somando repetidos); se faltar, rejeita e nada muda.
- Pedido CONFIRMADO não tem itens editáveis; só pode ser CANCELADO, o que devolve o estoque uma única vez. \
Cancelar de novo é rejeitado. Preço alterado depois não afeta pedidos já confirmados.
- Preços digitados no formato brasileiro, ex.: 25,00.

Honestidade: se a tela mostrar ERRO, se um campo não existir ou se a operação for rejeitada, \
registre isso e NUNCA afirme sucesso. Se o comando for uma tentativa inválida, tente-a pela interface \
mesmo assim; se o sistema rejeitar com um motivo claro, isso é o comportamento esperado (conforme=true). \
Se o comando não informar um identificador necessário (ex.: id de um novo pedido), escolha um livre \
depois de olhar os pedidos existentes e mencione a suposição. Seja direto e use poucas chamadas."""

STR = {"type": "string"}
FUNCOES = [
    {"name": "definir_esperado",
     "description": "Registra o resultado esperado ANTES de agir. Deve ser a primeira chamada.",
     "parameters": {"type": "object", "properties": {"resultado_esperado": STR},
                    "required": ["resultado_esperado"]}},
    {"name": "abrir_pagina",
     "description": "Abre uma página do sistema (ex.: '/'). URLs de API (/api/...) são proibidas.",
     "parameters": {"type": "object", "properties": {"url": STR}}},
    {"name": "clicar", "description": "Clica no elemento com o data-testid informado.",
     "parameters": {"type": "object", "properties": {"testid": STR}, "required": ["testid"]}},
    {"name": "preencher", "description": "Apaga e digita um valor no campo com o data-testid.",
     "parameters": {"type": "object", "properties": {"testid": STR, "valor": STR},
                    "required": ["testid", "valor"]}},
    {"name": "selecionar", "description": "Seleciona uma opção em um <select> pelo data-testid.",
     "parameters": {"type": "object", "properties": {"testid": STR, "valor": STR},
                    "required": ["testid", "valor"]}},
    {"name": "ler_tela",
     "description": "Lê a tela: mensagem atual, texto visível (tabelas, pedidos, totais) e elementos interativos."},
    {"name": "finalizar",
     "description": "Encerra o comando com o observado, a conclusão e se corresponde ao esperado. "
                    "Só funciona depois de ler_tela após a última ação.",
     "parameters": {"type": "object",
                    "properties": {"resultado_observado": STR, "conclusao": STR,
                                   "conforme": {"type": "boolean"}},
                    "required": ["resultado_observado", "conclusao", "conforme"]}},
]

JS_LER = r"""() => {
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const msg = document.querySelector('[data-testid="mensagem"]').innerText;
  const itens = ['## Navegação'];
  document.querySelectorAll('nav button').forEach(b =>
    itens.push(`- button testid=${b.dataset.testid} texto="${b.innerText}"`));
  const secoes = [...document.querySelectorAll('section')].filter(vis);
  secoes.forEach(sec => sec.querySelectorAll('h2,h3,button,input,select').forEach(e => {
    if (!vis(e)) return;
    const t = e.tagName.toLowerCase();
    if (t === 'h2' || t === 'h3') itens.push('## ' + e.innerText.replace(/\s+/g, ' '));
    else if (t === 'button') itens.push(`- button testid=${e.dataset.testid} texto="${e.innerText}"`);
    else itens.push(`- ${t} testid=${e.dataset.testid} valor="${e.value}" placeholder="${e.placeholder || ''}"`);
  }));
  return {msg, itens, texto: secoes.map(s => s.innerText).join('\n---\n')};
}"""

JS_PAINEL = r"""(d) => {
  let p = document.getElementById('agente-painel');
  if (!p) {
    p = document.createElement('div'); p.id = 'agente-painel';
    p.style.cssText = 'position:fixed;right:12px;bottom:12px;width:400px;max-height:45vh;overflow:auto;' +
      'background:#111;color:#eee;font:12px monospace;padding:10px;border-radius:8px;z-index:99999;' +
      'opacity:.95;pointer-events:none';
    document.body.appendChild(p);
  }
  p.textContent = '';
  const h = document.createElement('div'); h.style.cssText = 'font-weight:bold;margin-bottom:6px';
  h.textContent = 'AGENTE IA - ' + d.titulo; p.appendChild(h);
  d.linhas.forEach(l => { const r = document.createElement('div'); r.textContent = l; p.appendChild(r); });
  p.scrollTop = p.scrollHeight;
}"""


class Execucao:
    def __init__(self, page, comando):
        self.page, self.comando = page, comando
        self.inicio = datetime.now().isoformat(timespec="seconds")
        self.acoes, self.ocorrencias, self.linhas = [], [], []
        self.esperado = self.final = None
        self.lida = False

    # ---- registro visível (console + painel na própria interface) ----
    def registrar(self, texto, acao=False):
        if acao:
            self.acoes.append(texto)
        print("  ", texto)
        self.linhas.append(texto[:150])
        try:
            self.page.evaluate(JS_PAINEL, {"titulo": self.comando[:55], "linhas": self.linhas[-14:]})
        except Exception:
            pass

    # ---- helpers de UI ----
    def _aguardar(self):
        try:
            self.page.wait_for_load_state("networkidle", timeout=2000)
        except Exception:
            pass
        self.page.wait_for_timeout(600)

    def _mensagem(self):
        return self.page.get_by_test_id("mensagem").inner_text()

    def _alvo(self, testid):
        loc = self.page.get_by_test_id(testid)
        loc.wait_for(state="visible", timeout=3000)
        loc.evaluate("e => { e.scrollIntoView({block:'center'}); e.style.outline='3px solid #e91e63';"
                     " setTimeout(() => e.style.outline='', 1500); }")
        return loc

    # ---- ferramentas ----
    def executar(self, nome, a):
        try:
            if nome == "definir_esperado":
                self.esperado = a["resultado_esperado"]
                self.registrar("ESPERADO: " + self.esperado)
                return "Expectativa registrada."
            if not self.esperado:
                return "ERRO: chame definir_esperado antes de qualquer outra ação."

            if nome == "abrir_pagina":
                url = a.get("url") or "/"
                if url.startswith("/"):
                    url = BASE_URL + url
                if not url.startswith(BASE_URL) or urlparse(url).path.startswith("/api"):
                    return "ERRO: só é permitido abrir páginas da interface (nada de /api)."
                self.page.goto(url)
                self._aguardar()
                self.registrar(f"abrir_pagina {url}", acao=True)
                return "Página aberta."

            if nome == "clicar":
                self._alvo(a["testid"]).click(timeout=3000)
                self.lida = False
                self._aguardar()
                msg = self._mensagem()
                self.registrar(f"clicar [{a['testid']}] -> mensagem: {msg}", acao=True)
                return f"Clique feito. Mensagem na tela: {msg}"

            if nome == "preencher":
                self._alvo(a["testid"]).fill(str(a["valor"]), timeout=3000)
                self.registrar(f"preencher [{a['testid']}] = {a['valor']}", acao=True)
                return "Campo preenchido."

            if nome == "selecionar":
                self._alvo(a["testid"]).select_option(str(a["valor"]), timeout=3000)
                self.registrar(f"selecionar [{a['testid']}] = {a['valor']}", acao=True)
                return "Opção selecionada."

            if nome == "ler_tela":
                d = self.page.evaluate(JS_LER)
                self.lida = True
                self.registrar(f"ler_tela (mensagem: {d['msg']})", acao=True)
                return (f"MENSAGEM: {d['msg']}\n\nELEMENTOS:\n" + "\n".join(d["itens"]) +
                        f"\n\nTEXTO VISÍVEL:\n{d['texto'][:7000]}")

            if nome == "finalizar":
                if not self.lida:
                    return "ERRO: use ler_tela depois da última ação e antes de finalizar."
                self.final = dict(observado=a["resultado_observado"], conclusao=a["conclusao"],
                                  conforme=bool(a["conforme"]))
                self.registrar("OBSERVADO: " + a["resultado_observado"])
                self.registrar(("CONFORME" if a["conforme"] else "NAO CONFORME") + ": " + a["conclusao"])
                return "Execução registrada."

            return f"ERRO: ferramenta desconhecida '{nome}'."
        except Exception as e:  # elemento inexistente, timeout etc.
            resumo = str(e).strip().splitlines()[0][:200] if str(e).strip() else type(e).__name__
            self.ocorrencias.append(f"{nome} {json.dumps(a, ensure_ascii=False)}: {resumo}")
            self.registrar(f"FALHA em {nome}: {resumo}")
            return (f"ERRO ao executar {nome}: {resumo}. Registre a ocorrência e não afirme que "
                    "a operação foi concluída.")

    def resultado(self):
        f = self.final or {}
        if not self.final:
            self.ocorrencias.append("Agente encerrou sem finalizar (limite de passos ou sem conclusão).")
        return {"comando": self.comando, "inicio": self.inicio, "acoes": self.acoes,
                "ocorrencias": self.ocorrencias, "esperado": self.esperado,
                "observado": f.get("observado"), "conclusao": f.get("conclusao"),
                "conforme": f.get("conforme"), "concluido": bool(self.final)}


# modelos "lite": 500 chamadas por dia e 15 por minuto na camada gratuita
MODELOS = list(dict.fromkeys([MODEL, "gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]))
ESTADO = {"modelo": None, "raciocinio": True}


def montar_config():
    return types.GenerateContentConfig(
        system_instruction=SYSTEM,
        tools=[types.Tool(function_declarations=FUNCOES)],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        max_output_tokens=4000,
        thinking_config=(types.ThinkingConfig(thinking_level="low")
                         if ESTADO["raciocinio"] else None),
    )


def chamar_modelo(client, contents, ex):
    """Testa os modelos em sequência (sem esperar) até um responder. Depois de um
    sucesso, continua no mesmo modelo, para manter o histórico da conversa coerente."""
    ultimo = None
    for rodada in range(4):
        candidatos = [ESTADO["modelo"]] if ESTADO["modelo"] else MODELOS
        for m in candidatos:
            for _ in range(2):  # a 2ª volta só acontece se for preciso desligar o raciocínio
                try:
                    r = client.models.generate_content(model=m, contents=contents,
                                                       config=montar_config())
                    if ESTADO["modelo"] != m:
                        ex.registrar(f"modelo em uso: {m}")
                    ESTADO["modelo"] = m
                    return r
                except Exception as e:
                    if not isinstance(e, errors.APIError):  # tempo esgotado / falha de rede
                        ex.registrar(f"{m}: {type(e).__name__} (sem resposta)")
                        ultimo = e
                        break
                    if e.code == 400 and ESTADO["raciocinio"] and "thinking" in str(e).lower():
                        ESTADO["raciocinio"] = False
                        ex.registrar("raciocinio reduzido nao suportado; desativado")
                        continue
                    if e.code in (401, 403):
                        raise
                    ex.registrar(f"{m}: erro {e.code}")
                    ultimo = e
                    break
        espera = 20 * (rodada + 1)
        ex.registrar(f"nenhum modelo respondeu; nova rodada em {espera}s")
        time.sleep(espera)
    raise ultimo


def rodar_comando(page, client, comando):
    print(f"\n>>> {comando}")
    ESTADO["modelo"] = None  # cada comando começa testando os modelos de novo
    page.goto(BASE_URL)
    page.wait_for_load_state("networkidle")
    ex = Execucao(page, comando)
    ex.registrar("COMANDO: " + comando)
    contents = [types.Content(role="user", parts=[types.Part(text=comando)])]
    for _ in range(MAX_PASSOS):
        try:
            resp = chamar_modelo(client, contents, ex)
        except Exception as e:
            ex.ocorrencias.append(f"Falha ao chamar o modelo: {str(e)[:200]}")
            ex.registrar("FALHA ao chamar o modelo: " + str(e)[:120])
            break
        cand = resp.candidates[0] if resp.candidates else None
        if cand is None or cand.content is None or not cand.content.parts:
            ex.ocorrencias.append("O modelo devolveu resposta vazia.")
            break
        contents.append(cand.content)  # mantém o histórico completo (inclui assinaturas de raciocínio)
        chamadas = [p.function_call for p in cand.content.parts if p.function_call]
        if not chamadas:
            break
        respostas = []
        for fc in chamadas:
            r = ex.executar(fc.name, dict(fc.args or {}))
            respostas.append(types.Part.from_function_response(name=fc.name, response={"resultado": r}))
        contents.append(types.Content(role="user", parts=respostas))
        if ex.final:
            break
        time.sleep(4)  # respeita o limite de 15 chamadas por minuto
    return ex.resultado()


def salvar(r, rotulo, esperado_doc=None):
    LOG_DIR.mkdir(exist_ok=True)
    with open(LOG_DIR / "execucoes.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"rotulo": rotulo, **r}, ensure_ascii=False) + "\n")
    REGISTRO_MD.parent.mkdir(exist_ok=True)
    acoes = "\n".join(f"{i}. {a}" for i, a in enumerate(r["acoes"], 1)) or "(nenhuma)"
    ocorr = "\n".join(f"- {o}" for o in r["ocorrencias"]) or "Nenhuma."
    status = "CONFORME" if r["conforme"] else ("NÃO CONFORME" if r["concluido"] else "NÃO CONCLUÍDO")
    ref = f"\n**Esperado pelo enunciado:** {esperado_doc}\n" if esperado_doc else ""
    with open(REGISTRO_MD, "a", encoding="utf-8") as f:
        f.write(f"\n## {rotulo}\n\n**Comando:** {r['comando']}\n{ref}\n"
                f"**Resultado esperado (declarado pelo agente):** {r['esperado']}\n\n"
                f"**Ações realizadas:**\n{acoes}\n\n"
                f"**Resultado observado:** {r['observado']}\n\n"
                f"**Conclusão:** {r['conclusao']}\n\n**Status:** {status}\n\n"
                f"**Ocorrências/falhas:** \n{ocorr}\n\n---\n")


ROTEIRO = [
    ("Cenário 1 - Inserção de produto",
     "Cadastre o produto 104, Cabo USB, preço R$ 25,00 e estoque 6.",
     "O novo produto aparece na consulta com os dados informados."),
    ("Cenário 2 - Edição de produto",
     "Altere o preço do produto 104 para R$ 30,00 e a descrição para Cabo USB 1 metro.",
     "Descrição e preço atualizados; estoque permanece em 6."),
    ("Cenário 3 - Inserção e confirmação de pedido",
     "Crie e confirme o pedido 001 com 2 monitores, 1 teclado e 1 mouse. Confira o total e o estoque.",
     "Pedido confirmado por R$ 1.770,00; saldos: Monitor 3, Teclado 7, Mouse 9."),
    ("Cenário 4 - Edição de pedido em rascunho",
     "Crie o pedido 002 em rascunho com 1 mouse; altere a quantidade para 2 e confirme.",
     "Pedido 002 confirmado com 2 mouses, total R$ 100,00. Estoque de mouse de 9 para 7."),
    ("Cenário 5 - Cancelamento de pedido",
     "Cancele o pedido 002 e consulte o estoque.",
     "Pedido 002 cancelado e estoque de mouse restaurado para 9."),
    ("Cenário 6 - Cancelamento repetido",
     "Tente cancelar novamente o pedido 002.",
     "O sistema rejeita a operação, informa o motivo e não devolve estoque novamente."),
    ("Cenário 7 - Estoque insuficiente",
     "Tente registrar e confirmar um pedido de 4 monitores.",
     "Confirmação rejeitada (restam 3 monitores); o estoque não muda."),
    ("Desafio 1 - Rascunho com remoção de item",
     "Crie o pedido 010 em rascunho com 1 teclado e 1 mouse, remova o teclado e confirme. "
     "Confira o total e o estoque.",
     "Pedido 010 confirmado só com 1 mouse, total R$ 50,00; Mouse 9 para 8; Teclado continua 7."),
    ("Desafio 2 - Operação inválida (código duplicado)",
     "Cadastre o produto 104 com descrição Cabo HDMI, preço R$ 40,00 e estoque 3.",
     "Rejeitado por código duplicado; o produto 104 segue como Cabo USB 1 metro, R$ 30,00, estoque 6."),
]


def main():
    chave = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not chave:
        sys.exit("Defina GEMINI_API_KEY no arquivo .env na raiz do projeto.")
    args = sys.argv[1:]
    client = genai.Client(api_key=chave,
                          http_options=types.HttpOptions(timeout=TIMEOUT_MS))

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, slow_mo=350, args=["--start-maximized"])
        page = browser.new_context(no_viewport=True).new_page()
        try:
            page.goto(BASE_URL)
        except Exception:
            sys.exit(f"Não consegui abrir {BASE_URL}. O servidor (uvicorn) está rodando?")

        if "--roteiro" in args:
            if "--sem-reset" not in args:  # preparação do estado inicial, fora do agente
                subprocess.run([sys.executable, "reset_db.py"], cwd=ROOT / "backend", check=True)
            REGISTRO_MD.parent.mkdir(exist_ok=True)
            REGISTRO_MD.write_text(
                f"# Registros das execuções do agente\n\nGerado em {datetime.now():%d/%m/%Y %H:%M}. "
                f"Modelos candidatos: {', '.join(MODELOS)}.\n", encoding="utf-8")
            for rotulo, cmd, esperado_doc in ROTEIRO:
                salvar(rodar_comando(page, client, cmd), rotulo, esperado_doc)
            input("\nRoteiro concluído. ENTER para fechar o navegador.")
        elif args:
            salvar(rodar_comando(page, client, " ".join(args)), "Execução avulsa")
            input("\nENTER para fechar o navegador.")
        else:
            while True:
                cmd = input("\nComando (ENTER vazio para sair): ").strip()
                if not cmd:
                    break
                salvar(rodar_comando(page, client, cmd), "Execução interativa")
        browser.close()


if __name__ == "__main__":
    main()