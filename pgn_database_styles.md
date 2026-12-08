# PGN Database Editor — Configuração de Estilos do Painel de Lances

## Lances Principais
- **Fonte:** Tahoma 10, **negrito**
- **Cor:** `#000000` (preto)
- **Números de lance:** mesma fonte, negrito, preto
- **TAG_WHITE = TAG_BLACK = TAG_NUM** — mesmo estilo

## Variantes Principais (nível 1)
- **Fonte:** Tahoma 9, *itálico*, sem negrito
- **Cor:** `#0A246A` (azul escuro)
- **Números de lance:** mesma cor, itálico
- **Tags:** `var_move`, `var_num`
- **Margem:** 20px

## Comentários de Variantes
- **Fonte:** Tahoma 8, *itálico*
- **Cor:** `#555555` (cinza médio)
- **Tag:** `var_comment`
- **Margem:** 24px

## Sub-variantes (variante dentro de variante, nível 2+)
- **Fonte:** Tahoma 9, normal (sem negrito, sem itálico)
- **Cor:** `#7B0028` (vinho/bordô)
- **Tags:** `subvar_move`, `subvar_num`
- **Margem:** 28px

## Comentários Principais
- **Fonte:** Tahoma 9, *itálico*
- **Cor:** `#444444` (cinza escuro)
- **Tag:** `TAG_COMMENT`
- **Margem:** 10px

## Lance Selecionado
- **Fundo:** `#CDD26A` (amarelo-verde)
- **Cor texto:** `#000000`
- **Tag:** `TAG_SEL`

---

## Referência de Implementação (pgn_database.py)

```python
# Lances principais — _populate_moves_panel → _setup_moves_txt
TAG_NUM    → font=('Tahoma',10,'bold'), foreground='#000000'
TAG_WHITE  → font=('Tahoma',10,'bold'), foreground='#000000'
TAG_BLACK  → font=('Tahoma',10,'bold'), foreground='#000000'
TAG_COMMENT→ font=('Tahoma',9,'italic'), foreground='#444444'
TAG_SEL    → background='#CDD26A', foreground='#000000'

# Variantes — _populate_moves_panel
var_move    → font=('Tahoma',9,'italic'), foreground='#0A246A'
var_num     → font=('Tahoma',9,'italic'), foreground='#0A246A'
var_comment → font=('Tahoma',8,'italic'), foreground='#555555'

# Sub-variantes — _populate_moves_panel
subvar_move → font=('Tahoma',9),          foreground='#7B0028'
subvar_num  → font=('Tahoma',9),          foreground='#7B0028'
```

## Hierarquia Visual

```
1. e4  e5  2. Nf3  Nc6               ← PRETO NEGRITO (lances principais)
   {Comentário principal}             ← cinza itálico
   2. Nf3 Nc6 3. Bc4                 ← AZUL ITÁLICO (variante nível 1)
      {comentário da variante}        ← cinza itálico menor
      (38... Kg8 39. Kf4)            ← VINHO normal (sub-variante nível 2)
```
