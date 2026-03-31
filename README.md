# httpbin Uptime Checker (Typer + BeautifulSoup)

Aplicação simples em Python para monitorar o uptime de https://httpbin.org/
com checagem de HTML via BeautifulSoup e CLI via Typer.

O container executa um job a cada 1 minuto, grava histórico em NDJSON
com volume local, e permite consultar:

- Relatório da última semana + desde o início
- Intervalos de downtime

## Funcionalidades

- Check periódico (default: 60s)
- Validação básica de "online":
  - HTTP 200
  - Content-Type contendo text/html
  - HTML com:
    - title contendo "httpbin" OU
    - presença do elemento #swagger-ui
- Persistência append-only em NDJSON
- CLI com Typer para relatórios

## Estrutura

uptime/
  docker-compose.yml
  Dockerfile
  requirements.txt
  uptime_cli.py
  data/                # volume local para logs

## Requisitos locais (opcional)

- Python 3.11+ (ideal 3.12)
- pip

## Instalação local (sem Docker)

pip install -r requirements.txt

Rodar o monitor manualmente:
python uptime_cli.py httpbin run

Gerar relatório:
python uptime_cli.py httpbin

Ver downtime:
python uptime_cli.py httpbin log

## Uso com Docker

Build e subir em background:
docker compose up -d --build

O serviço "uptime" ficará rodando com restart sempre ativo.

### Ver relatório

docker compose exec uptime httpbin

Mostra:
- número de amostras
- primeira e última amostra
- uptime dos últimos 7 dias
- uptime desde o início

### Ver intervalos de downtime

docker compose exec uptime httpbin log

Mostra intervalos aproximados baseados na amostragem de 1 minuto.
O "end" de um downtime é marcado no primeiro check OK após a queda.
Se um downtime ainda estiver ocorrendo, será exibido como ongoing.

## Variáveis de ambiente

Você pode ajustar pelo docker-compose:

- UPTIME_LOG_PATH
  Default: /data/httpbin.ndjson

- UPTIME_INTERVAL_SECONDS
  Default: 60

- UPTIME_TIMEOUT_SECONDS
  Default: 10

Exemplo:
environment:
  - UPTIME_LOG_PATH=/data/httpbin.ndjson
  - UPTIME_INTERVAL_SECONDS=60
  - UPTIME_TIMEOUT_SECONDS=10

## Formato do log (NDJSON)

Um objeto JSON por linha, ex.:

{
  "ts": "2025-12-08T18:00:00+00:00",
  "target": "httpbin",
  "url": "https://httpbin.org/",
  "ok": true,
  "reason": "title_match",
  "status_code": 200,
  "content_type": "text/html; charset=utf-8",
  "elapsed_ms": 123.45
}

## Observações

- Este monitor é propositalmente simples.
- O cálculo de uptime é amostral (proporção de checks OK).
- Para maior robustez, você pode:
  - checar também /spec.json
  - adicionar retry curto antes de registrar falha
  - suportar múltiplos alvos via config
  - gerar relatórios mensais/anuais

## Comandos úteis

Parar:
docker compose down

Ver logs do container:
docker compose logs -f uptime

Entrar no container:
docker compose exec uptime sh