
# Sistema de controle de estoque com agente de IA

Teste técnico Realtec: sistema web para cadastrar produtos, registrar pedidos e controlar o estoque, mais um **agente de inteligência artificial** que opera o sistema pela interface visível (navegador), a partir de instruções em linguagem natural.

**Autora:** Ana Flávia Tavares Alves

## Visão geral

| Parte | Tecnologia |
|---|---|
| Backend, regras de negócio e API | Python 3.12 + FastAPI |
| Banco de dados | MySQL 8 (Docker) |
| Interface | HTML + JavaScript puro (sem framework) |
| Agente de IA | Python + Playwright (navegador visível) + Gemini (API `google-genai`) |

### Como o agente funciona

O modelo de linguagem recebe o comando em português e conduz a execução em um ciclo: **observa a tela, escolhe uma ação, executa, observa de novo**. As únicas ferramentas que ele possui são de interface:

`abrir_pagina`, `clicar`, `preencher`, `selecionar`, `ler_tela`, além de `definir_esperado` e `finalizar` (registro).

- Não há sequência fixa de cliques por frase: cada passo é decidido pelo modelo a partir do que está na tela.
- O agente **não acessa o banco, não chama a API e não invoca funções internas**. A ferramenta `abrir_pagina` recusa qualquer endereço `/api`.
- Antes de agir, o agente registra o **resultado esperado**. Depois de agir, ele relê a tela e só então conclui, comparando o **observado** com o esperado.
- Se aparecer erro na tela, se um campo não existir ou se a operação for rejeitada, o agente registra a ocorrência e não afirma sucesso.
- O navegador (Chromium) abre visível, com destaque nos elementos usados e um **painel no canto da tela** que mostra o comando, as ações, o esperado, o observado e a conclusão.

## Regras de negócio implementadas

- Produto com código único, descrição, preço unitário e estoque (nunca negativo).
- Edição de descrição e preço, e ajuste de estoque pela interface.
- Pedido nasce como **RASCUNHO**; itens podem ser incluídos, alterados e removidos. O estoque só baixa na **confirmação**.
- Na confirmação, o estoque de todos os itens é verificado antes (produtos repetidos têm as quantidades somadas). Se faltar qualquer item, o pedido é rejeitado e **nenhum estoque muda** (transação com rollback).
- O total usa os preços do cadastro, que ficam gravados nos itens no momento da confirmação. Mudar o preço depois não altera pedidos já confirmados.
- Pedido confirmado não tem itens editáveis. Para modificar, cancela-se e cria-se outro.
- Cancelamento (apenas de pedido **confirmado**) devolve o estoque uma única vez; novo cancelamento é rejeitado. Cancelar um rascunho também é rejeitado, porque o estoque ainda não foi baixado.
- Códigos de produto e identificadores de pedido duplicados são rejeitados, e as mensagens de erro explicam o motivo.

## Pré-requisitos

- **Python 3.12** (ou compatível)
- **Docker Desktop** (para o MySQL)
- **Chave de API do Gemini** (Google AI Studio: https://aistudio.google.com)
- Windows com PowerShell (os comandos abaixo são para PowerShell; em Linux/macOS, troque a ativação do ambiente por `source backend/.venv/bin/activate`)

## Instalação

Na raiz do projeto:

```powershell
# 1) Ambiente Python e dependências
cd backend
python -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2) Navegador usado pelo agente
playwright install chromium
cd ..
```

### Configuração do agente

Copie o arquivo de exemplo e preencha a chave:

```powershell
Copy-Item .env.example .env
```

Conteúdo do `.env` (uma linha por variável, sem aspas e sem espaços):

```
GEMINI_API_KEY=sua_chave_aqui
GEMINI_MODEL=gemini-3.1-flash-lite
```

O arquivo `.env` está no `.gitignore` e não deve ser versionado.

## Como executar

### 1. Banco de dados (MySQL no Docker)

Na raiz do projeto:

```powershell
docker compose up -d
```

- O MySQL fica na porta **3307** do computador (usuário `root`, senha `root`, banco `estoque`).
- As tabelas são criadas automaticamente a partir de `backend/schema.sql` na **primeira** inicialização. Aguarde cerca de 30 segundos.
- Para recriar o banco do zero: `docker compose down -v` e depois `docker compose up -d`.

### 2. Estado inicial com os três produtos do exemplo

Com o ambiente Python ativo, dentro de `backend`:

```powershell
python reset_db.py
```

Isso apaga produtos e pedidos e cadastra Mouse (código 1, R$ 50,00, estoque 10), Teclado (código 2, R$ 120,00, estoque 8) e Monitor (código 3, R$ 800,00, estoque 5).

### 3. Servidor web

Dentro de `backend`, em um terminal que fica aberto:

```powershell
uvicorn main:app --port 8000
```

A interface fica em **http://localhost:8000** (abas **Produtos** e **Pedidos**).

### 4. Agente de IA

Em **outro terminal**, com o ambiente Python ativo, dentro da pasta `agent`:

```powershell
cd agent

# um comando em linguagem natural
python agent.py "Cadastre o produto 104, Cabo USB, preço R$ 25,00 e estoque 6."

# roteiro completo (7 cenários obrigatórios + 2 do desafio adicional)
python agent.py --roteiro

# roteiro sem reiniciar o banco antes
python agent.py --roteiro --sem-reset

# modo interativo (digite um comando por vez; ENTER vazio para sair)
python agent.py
```

- O servidor (`uvicorn`) e o MySQL precisam estar no ar.
- Com `--roteiro`, o banco é restaurado para o estado inicial **antes** de o agente começar (`reset_db.py`). Essa preparação é feita fora do agente, e nenhuma operação do roteiro usa o banco ou a API.
- Não clique no navegador do agente durante a execução.

## Registro das execuções

Cada execução gera um registro com **comando recebido, ações realizadas, resultado esperado, resultado observado e conclusão**:

- `docs/registros.md`: relatório legível (recriado a cada `--roteiro`).
- `agent/logs/execucoes.jsonl`: o mesmo registro em formato estruturado.
- Painel na própria interface, durante a execução.

### Cenários

Os resultados observados (e as falhas encontradas) dos **sete cenários obrigatórios** e dos **dois cenários adicionais** estão em [`docs/registros.md`](docs/registros.md).

| # | Cenário | Comando |
|---|---|---|
| 1 | Inserção de produto | "Cadastre o produto 104, Cabo USB, preço R$ 25,00 e estoque 6." |
| 2 | Edição de produto | "Altere o preço do produto 104 para R$ 30,00 e a descrição para Cabo USB 1 metro." |
| 3 | Pedido criado e confirmado | "Crie e confirme o pedido 001 com 2 monitores, 1 teclado e 1 mouse. Confira o total e o estoque." |
| 4 | Edição de rascunho | "Crie o pedido 002 em rascunho com 1 mouse; altere a quantidade para 2 e confirme." |
| 5 | Cancelamento | "Cancele o pedido 002 e consulte o estoque." |
| 6 | Cancelamento repetido (inválido) | "Tente cancelar novamente o pedido 002." |
| 7 | Estoque insuficiente (inválido) | "Tente registrar e confirmar um pedido de 4 monitores." |
| A1 | Adicional: remoção de item em rascunho | "Crie o pedido 010 em rascunho com 1 teclado e 1 mouse, remova o teclado e confirme. Confira o total e o estoque." |
| A2 | Adicional: operação inválida | "Cadastre o produto 104 com descrição Cabo HDMI, preço R$ 40,00 e estoque 3." (código duplicado) |

## Vídeo de demonstração

> **Link do vídeo:** _(https://drive.google.com/file/d/1Kaon0_5pykmaeqpp0iJjsRMcJlyXOkFy/view?usp=sharing)_

## Testes automatizados das regras de negócio

Com o ambiente ativo, dentro de `backend`:

```powershell
python -m pytest tests -v
```

**Atenção:** os testes apagam os dados das tabelas. Depois deles, rode `python reset_db.py` para restaurar o estado inicial.

## Estrutura do repositório

```
.
├── docker-compose.yml        # MySQL
├── .env.example              # modelo de configuração do agente
├── backend/
│   ├── schema.sql            # tabelas (produtos, pedidos, itens)
│   ├── db.py                 # conexão (commit/rollback)
│   ├── services.py           # regras de negócio
│   ├── main.py               # API FastAPI + serve a interface
│   ├── reset_db.py           # estado inicial para a demonstração
│   ├── requirements.txt
│   └── tests/                # testes das regras
├── frontend/                 # interface (HTML, CSS, JavaScript)
├── agent/
│   ├── agent.py              # agente de IA (Gemini + Playwright)
│   └── logs/                 # registros estruturados
└── docs/
    └── registros.md          # registros dos cenários
```

## Observações e limitações

- **Modelo e cota.** O agente usa a camada gratuita da API do Gemini, com o modelo `gemini-3.1-flash-lite`. Nos modelos "Flash" completos, a camada gratuita permite poucas chamadas por dia, o que não comporta o roteiro. O agente espera e repete a chamada quando recebe erros temporários (429, 503, 504). Um modelo menor pode errar mais em comandos de várias etapas; qualquer divergência fica registrada em `docs/registros.md`.
- **Troca de modelo.** O modelo pode ser alterado pela variável `GEMINI_MODEL` no `.env`.
- **Seletores estáveis.** Todos os campos e botões da interface têm `data-testid` fixos, e a mensagem de sucesso ou erro aparece sempre no mesmo elemento. Isso torna a leitura do resultado pelo agente confiável.
- **Cancelamento por ID.** Como pedidos já cancelados não exibem botão, a aba Pedidos tem o campo "Cancelar pedido por ID". Ele permite testar a tentativa inválida de cancelamento repetido pela interface.
