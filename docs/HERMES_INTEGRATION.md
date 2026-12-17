# Integração Lucía ↔ Hermes (Proxmox VE / Rede Interna)

Este guia documenta a comunicação privada entre o **Sistema Lucía** e o agente **Hermes** dentro do Proxmox VE (VLAN/bridge interna, sem expor webhooks à internet).

---

## 1. Configuração no `.env` do Lucía

Gere dois segredos independentes (`openssl rand -hex 32`): um para o **webhook de saída** (Lucía → Hermes) e outro para a **API Key** (Hermes → Lucía).

```env
# Webhook de saída: Lucía -> Hermes (IP interno da VM/LXC do Hermes no Proxmox)
ALERT_WEBHOOK_URL=http://10.10.20.30:8080/hooks/lucia
ALERT_WEBHOOK_SECRET=segredo-hmac-gerado-com-openssl-rand-hex-32
ALERT_WEBHOOK_TIMEOUT_SECONDS=5
ALERT_WEBHOOK_MAX_RETRIES=3
ALERT_WEBHOOK_RETRY_BACKOFF_SECONDS=1.0

# Worker de SLA / protocolos parados
SLA_WORKER_ENABLED=true
SLA_CHECK_INTERVAL_SECONDS=60
SLA_WARNING_MINUTES=60
STALLED_PROTOCOL_HOURS=24

# API Key dedicada do Hermes (escopo mínimo: ler, abrir e comentar protocolos)
HERMES_API_KEY=api-key-hermes-gerada-com-openssl-rand-hex-32
HERMES_ACTOR_NAME=Agente Hermes
HERMES_TENANT_KEY=default
HERMES_DEFAULT_ORIGIN_DEPARTMENT=ti
HERMES_WEBHOOK_ECHO_SELF=false
```

> **Proteção anti-loop:** com `HERMES_WEBHOOK_ECHO_SELF=false` (padrão), quando o próprio Hermes abrir um protocolo crítico no Lucía, o Lucía **não** reenvia o webhook de volta para o Hermes.

---

## 2. Webhooks de Saída (Lucía → Hermes)

O Lucía envia `POST` JSON para `ALERT_WEBHOOK_URL` apenas nos eventos emergenciais e de monitoramento:

| Evento (`tipo` / `X-Lucia-Event`) | Severidade | Quando dispara |
| :--- | :--- | :--- |
| `novo_protocolo_critico` | `critical` | Protocolo criado com `critico=true` ou `prioridade="critica"` (via `/protocolos` ou convertido do chat) |
| `protocolo_promovido_critico` | `critical` | Protocolo existente promovido para `critico=true` / `prioridade="critica"` via `PATCH` |
| `sla_alerta` | `warning` | Protocolo próximo de estourar o SLA (`SLA_WARNING_MINUTES`) |
| `sla_escalonado` | `critical` | Protocolo ultrapassou o prazo de SLA |
| `protocolo_parado` | `warning` | Protocolo sem atualização acima de `STALLED_PROTOCOL_HOURS` |

### Cabeçalhos enviados

- `Content-Type: application/json`
- `X-Lucia-Event`: tipo do evento (ex.: `novo_protocolo_critico`, `sla_escalonado`, `protocolo_parado`)
- `X-Lucia-Delivery`: UUID único da entrega (use para deduplicação/idempotência no Hermes)
- `X-Lucia-Signature`: `sha256=<hmac-hex>` calculado sobre o corpo bruto com `ALERT_WEBHOOK_SECRET`

### Exemplo de payload (`novo_protocolo_critico`)

```json
{
  "tipo": "novo_protocolo_critico",
  "severidade": "critical",
  "mensagem": "Protocolo crítico 20261215-0004 aberto por Maria: Suporte → TI (Incidente Crítico / Sistema Indisponível)",
  "protocolo": "20261215-0004",
  "protocolo_id": 4,
  "status": "Aberto",
  "workflow_state": "ABERTO",
  "prioridade": "critica",
  "critico": true,
  "descricao": "Servidor de arquivos inacessível no andar 2.",
  "modelo_nome": "Incidente Crítico / Sistema Indisponível",
  "dados_formulario": null,
  "departamento_origem": "suporte",
  "departamento_origem_nome": "Suporte",
  "departamento": "ti",
  "departamento_nome": "TI",
  "departamentos": ["suporte", "ti"],
  "criado_por_user_id": 2,
  "criado_por_nome": "Maria",
  "responsavel_user_id": null,
  "responsavel_nome": null,
  "sla_horas": 2,
  "sla_due_at": "2026-12-15T20:00:00+00:00",
  "timestamp": "2026-12-15T18:00:00+00:00",
  "criado_por_servico": false,
  "proximo_departamento": null
}
```

### Validação da assinatura HMAC no Hermes (Python)

```python
import hashlib
import hmac


def validar_assinatura_lucia(raw_body: bytes, signature_header: str, secret: str) -> bool:
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature_header, expected)
```

---

## 3. Acesso do Hermes à API do Lucía (Hermes → Lucía)

Envie a chave em **`X-API-Key: <HERMES_API_KEY>`** (ou `Authorization: Bearer <HERMES_API_KEY>`).

### Permissões liberadas (princípio do menor privilégio)

- **Ler protocolos e contexto**:
  - `GET /api/protocolos` (suporta `?critico=true`, `?atrasados=true`, `?departamento=ti`, `?status=Aberto`, `?q=...`)
  - `GET /api/protocolos/{numero}`
  - `GET /api/protocolos/{numero}/historico`
  - `GET /api/protocolos/{numero}/anexos/{anexo_id}`
  - `GET /api/protocolos/modelos`
  - `GET /api/departamentos`
  - `GET /api/dashboard/resumo`
- **Abrir protocolos**:
  - `POST /api/protocolos` (registrado com `criado_por_nome="Agente Hermes"`, `trigger_type="ia"`, `trigger_source="service:hermes"`)
- **Comentar diagnósticos**:
  - `POST /api/protocolos/{numero}/comentarios` (registrado no histórico imutável com `trigger_type="ia"`, `trigger_source="service:hermes"`)

### Operações bloqueadas (`403 Forbidden`)

O Hermes **não** pode:
- Alterar status, transicionar workflow, executar intenções ou arquivar protocolos (`PATCH /protocolos/{numero}`, `/transicoes`, `/intencao`, `/arquivar`, `/desarquivar`)
- Aprovar/rejeitar pendências human-in-the-loop (`/aprovacoes/*`)
- Gerenciar usuários, roles, departamentos ou modelos (`/usuarios`, `/roles`, `POST/PATCH/DELETE /departamentos`, `/protocolos/modelos`)
- Acessar chat interno, memória contextual, notificações humanas, perfil (`/auth/me`, `/auth/ws-ticket`) ou enviar CSAT (`/avaliacao`)

### Exemplos rápidos (`curl`)

```bash
# 1. Listar protocolos críticos abertos
curl -sS "http://192.168.1.50/api/protocolos?critico=true&status=Aberto" \
  -H "X-API-Key: $HERMES_API_KEY"

# 2. Listar protocolos com SLA atrasado
curl -sS "http://192.168.1.50/api/protocolos?atrasados=true" \
  -H "X-API-Key: $HERMES_API_KEY"

# 3. Abrir protocolo a partir de um incidente detectado (ex.: Zabbix/pfSense)
curl -sS -X POST "http://192.168.1.50/api/protocolos" \
  -H "X-API-Key: $HERMES_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "departamento_origem_chave": "suporte",
    "departamento_chave": "ti",
    "prioridade": "critica",
    "critico": true,
    "descricao": "[Zabbix] Host fileserver-01 sem resposta ICMP há 5 min."
  }'

# 4. Comentar diagnóstico automatizado em um protocolo existente
curl -sS -X POST "http://192.168.1.50/api/protocolos/20261215-0004/comentarios" \
  -H "X-API-Key: $HERMES_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "comentario": "[Diagnóstico Hermes] Zabbix indica CPU 98% no host SRV-FS01; pfSense WAN1 estável; AD respondendo normalmente."
  }'
```
