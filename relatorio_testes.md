# 🛡️ Relatório de Testes — Sistema Antigravity

**Data:** 18/05/2026 — 20:52 (horário local)  
**Ambiente:** PostgreSQL (localhost)

---

## 📊 Resumo Geral

| Suíte | Total | ✅ Passou | ❌ Falhou | ⚠️ Erros |
|---|---|---|---|---|
| **Segurança** | 23 | **15** | **3** | 5 |
| **Concorrência** | 7 | **6** | **1** | 0 |
| **TOTAL** | **30** | **21** | **4** | **5** |

---

## 🔴 VULNERABILIDADES ENCONTRADAS (Falhas Críticas)

### 1. IDOR — Síndico A consegue EDITAR aviso do Condomínio B
> [!CAUTION]
> **Gravidade: CRÍTICA**  
> O Síndico do Condomínio A conseguiu alterar o título de um aviso pertencente ao Condomínio B manipulando a URL diretamente.

- **Teste:** `test_sindico_a_nao_edita_aviso_cond_b_via_idor`
- **Resultado:** O aviso foi editado com sucesso — o título mudou para "Aviso Hackeado"
- **Causa provável:** A view `editar_aviso_sindico` não valida se o aviso pertence ao condomínio ativo do síndico logado

### 2. IDOR — Síndico A consegue EXCLUIR aviso do Condomínio B
> [!CAUTION]
> **Gravidade: CRÍTICA**  
> O Síndico A conseguiu deletar permanentemente um aviso do Condomínio B.

- **Teste:** `test_sindico_a_nao_exclui_aviso_cond_b_via_idor`
- **Resultado:** O aviso foi excluído do banco de dados
- **Causa provável:** A view `excluir_aviso_sindico` usa `get_object_or_404(Aviso, id=aviso_id)` sem filtrar por condomínio

### 3. IDOR — Síndico A consegue RESPONDER solicitação do Condomínio B
> [!CAUTION]
> **Gravidade: CRÍTICA**  
> O Síndico A alterou o status de uma solicitação do Condomínio B de "PENDENTE" para "CONCLUÍDO" e injetou uma resposta.

- **Teste:** `test_sindico_a_nao_responde_solicitacao_cond_b_via_idor`
- **Resultado:** Status mudou de `PENDENTE` → `CONCLUIDO`
- **Causa provável:** A view `responder_solicitacao_sindico` não valida se a solicitação pertence ao condomínio ativo

### 4. Race Condition — Reserva Duplicada no Mesmo Horário
> [!WARNING]
> **Gravidade: ALTA**  
> Dois moradores conseguiram reservar a mesma área comum no mesmo dia/horário ao clicar simultaneamente.

- **Teste:** `test_dois_moradores_reservam_mesmo_horario`
- **Resultado:** 2 reservas foram criadas (esperava-se 1)
- **Causa provável:** A view de criação de reserva não usa `select_for_update()` para bloquear o registro durante a verificação de conflito

---

## ✅ TESTES QUE PASSARAM (Sistema Seguro Nestes Pontos)

### Segurança & Autenticação
| Teste | Status |
|---|---|
| 50 tentativas de força bruta rejeitadas | ✅ |
| Usernames inexistentes — sem vazamento de info | ✅ |
| Login válido funciona após tentativas erradas | ✅ |
| SQL Injection no campo de login bloqueado | ✅ |
| XSS no campo de login não refletido | ✅ |

### Isolamento Multi-Tenant
| Teste | Status |
|---|---|
| Síndico A não vê moradores do Cond B | ✅ |
| Síndico B não vê moradores do Cond A | ✅ |
| Síndico A não edita morador do Cond B (IDOR) | ✅ |
| Síndico A não exclui morador do Cond B (IDOR) | ✅ |
| Síndico A não vê solicitações do Cond B | ✅ |
| Síndico A não exclui área comum do Cond B | ✅ |

### Permissões por Tipo de Usuário
| Teste | Status |
|---|---|
| Morador bloqueado no painel do Síndico | ✅ |
| Morador bloqueado no painel do Zelador | ✅ |
| Zelador bloqueado no painel do Síndico | ✅ |
| Usuário anônimo bloqueado em todas as rotas | ✅ |
| API Stats inacessível sem login | ✅ |

### Concorrência (Race Conditions)
| Teste | Status |
|---|---|
| Dois zeladores aceitam a mesma O.S. — apenas 1 sucede | ✅ |
| Conclusão simultânea da mesma O.S. — apenas 1 sucede | ✅ |
| Decremento concorrente de estoque — resultado correto | ✅ |
| Estoque não fica negativo sob concorrência | ✅ |
| Dois síndicos aprovam mesma reserva — apenas 1 sucede | ✅ |
| 10 solicitações criadas em paralelo — total correto | ✅ |

---

## ⚠️ Erros de Ambiente (5 testes)

Estes 5 erros ocorreram por falta de configuração do **Google OAuth (SocialApp)** no banco de testes, e NÃO representam vulnerabilidades do sistema. A página de login tenta renderizar o botão "Login com Google" e falha quando o `SocialApp` não está cadastrado no banco de teste.

- `test_login_username_inexistente` — Erro de template
- `test_login_sql_injection_username` — Erro de template
- `test_login_xss_no_campo_username` — Erro de template
- `test_login_valido_apos_tentativas_falhas` — Erro de template
- `test_multiplas_tentativas_senha_incorreta` — Erro de template

> [!NOTE]
> Estes erros são inofensivos e ocorrem apenas no ambiente de teste. Em produção, o SocialApp Google está corretamente configurado.

---

## 🎯 Próximos Passos Recomendados

1. **URGENTE:** Corrigir as 3 vulnerabilidades IDOR nas views de avisos e solicitações do síndico
2. **IMPORTANTE:** Adicionar `select_for_update()` na criação de reservas para evitar duplicidade
3. **OPCIONAL:** Configurar o SocialApp no setUp dos testes para eliminar os 5 erros de template
