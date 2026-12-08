# FZA Chess Database — Manual do Usuário (Beta)

**Versão:** Beta 1.0  
**Licença:** GNU GPL v3  
**Contato para reportar erros:** edsonvdfiuza@gmail.com

---

## Índice

1. [Introdução](#1-introdução)
2. [Instalação](#2-instalação)
3. [Tela Inicial](#3-tela-inicial)
4. [Janela Principal — Banco de Dados](#4-janela-principal--banco-de-dados)
5. [Editor de Partidas](#5-editor-de-partidas)
6. [Análise com Stockfish](#6-análise-com-stockfish)
7. [Exportação em PDF](#7-exportação-em-pdf)
8. [Atalhos de Teclado](#8-atalhos-de-teclado)
9. [Perguntas Frequentes](#9-perguntas-frequentes)

---

## 1. Introdução

O **FZA Chess Database** é um editor de banco de dados PGN para xadrez, desenvolvido para Windows 10 e 11. Com ele você pode:

- Gerenciar coleções de partidas no formato PGN
- Visualizar e editar partidas com tabuleiro interativo
- Buscar partidas por jogador, ECO, resultado ou sequência de lances
- Analisar partidas com o motor Stockfish
- Exportar relatórios em PDF com diagramas e figurinhas
- Comparar jogadores (Cruzamento H2H)
- Ver estatísticas de aberturas

O programa suporta arquivos PGN de qualquer tamanho — foi testado com mais de 134.000 partidas sem travar.

---

## 2. Instalação

### Versão compilada (recomendada para testers)

1. Extraia o arquivo `FZA_Chess_Database_Beta.zip` em qualquer pasta
2. Abra a pasta `FZA_Chess_Database`
3. Execute `FZA_Chess_Database.exe`
4. Não é necessário instalar Python ou qualquer outra dependência

### Stockfish (análise de partidas — opcional)

O Stockfish é um motor de xadrez gratuito necessário para usar as funções de análise.

1. Baixe em: https://stockfishchess.org/download/
2. Escolha a versão para Windows (64-bit)
3. Extraia o arquivo `.exe` em qualquer pasta
4. No programa, vá em **Análise → Configurar Stockfish** e localize o arquivo

> Se o Stockfish não estiver configurado, todas as outras funções do programa funcionam normalmente.

---

## 3. Tela Inicial

Ao abrir o programa, você vê a **Tela Inicial** com atalhos para seus bancos de dados favoritos.

### Adicionar um atalho

1. Clique em **+ Adicionar atalho**
2. Localize o arquivo `.pgn` desejado
3. O atalho aparece como um card na tela inicial
4. Para marcar como **Banco Principal** (★), clique com o botão direito no card

### Banco Principal (★)

O banco principal fica destacado em amarelo. Ele abre automaticamente toda vez que o programa inicia. Ideal para quem trabalha com um banco de referência fixo.

### Abrir arquivo

- **Clique no card** de um atalho para abrir aquele banco
- **Abrir arquivo...** — abre qualquer arquivo PGN pelo explorador
- **Continuar sem banco** — abre o programa sem carregar nenhum arquivo

### Arquivos recentes

No rodapé da tela inicial há um menu com os últimos arquivos abertos.

---

## 4. Janela Principal — Banco de Dados

### Visão geral

A janela principal tem três áreas:

- **Esquerda:** Lista de partidas
- **Centro:** Explorador de aberturas (tabuleiro de busca por lances)
- **Direita:** Painel de análise Stockfish

### 4.1 Lista de Partidas

Cada linha mostra: **Brancas | Pretas | Resultado | ECO | Lances | Data**

**Ordenar:** Clique no cabeçalho de qualquer coluna para ordenar. Clique novamente para inverter a ordem. Uma seta ▲▼ indica a coluna ativa.

**Selecionar:** Clique em uma partida para selecioná-la. Use Ctrl+Clique ou Shift+Clique para selecionar várias.

**Abrir no editor:** Duplo clique em uma partida, ou selecione e clique em **▶ Editar**.

### 4.2 Barra de Busca

A barra de busca fica acima da lista. Você pode filtrar por:

- **Nome do jogador** — digite parte do nome (funciona para Brancas ou Pretas)
- **ECO** — código da abertura (ex: `E60`, `B20`)
- **Resultado** — dropdown com `*`, `1-0`, `0-1`, `1/2-1/2`
- **Lances mín./máx.** — filtra partidas por número de lances

Clique **Buscar** ou pressione Enter para aplicar. Clique **Limpar** para remover todos os filtros.

### 4.3 Busca por Lances (Explorador de Aberturas)

Esta função filtra as partidas que passam por uma sequência específica de lances.

**Como usar:**

1. Clique em **🔍 Por lances...** na barra de ferramentas (ou menu Visualizar)
2. O explorador abre com um tabuleiro vazio
3. Jogue os lances que deseja buscar clicando no tabuleiro
4. A lista de partidas se atualiza automaticamente mostrando apenas as que contêm essa sequência nas primeiras 12 jogadas
5. Clique **↩ Desfazer** para remover o último lance
6. Clique **✕ Limpar** para reiniciar a busca

> **Nota:** A busca funciona apenas nas primeiras 12 jogadas de cada partida. Sequências que ocorrem depois do 12° lance não serão encontradas.

### 4.4 Menu Visualizar

#### Estatísticas

Abre um painel com:
- Total de partidas, jogadores e aberturas no banco
- Top 10 jogadores com mais partidas
- Aberturas mais frequentes (por código ECO)
- Distribuição de resultados (vitórias brancas/pretas/empates)

#### Continuações

Mostra quais lances são jogados nas partidas filtradas a partir da posição atual do explorador. Para cada lance, exibe:
- Número de partidas
- Porcentagem de vitórias brancas / empates / vitórias pretas
- Uma barra visual de proporção

**Clique num lance** da lista para jogá-lo no tabuleiro do explorador.

**Livro de aberturas (Polyglot).** Com um livro escolhido em **Análise → Livro de aberturas (Polyglot .bin)...**, as Continuações mostram também, abaixo dos lances do banco, os lances do livro na posição do explorador: a porcentagem (pela soma dos pesos) e o peso de cada lance. Quando a posição sai do livro, aparece "Fora do livro". O lance do livro também se clica. **Análise → Desligar o livro de aberturas** tira o livro.

#### Localizador de Jogadores

Lista todos os jogadores do banco com estatísticas:
- Total de partidas jogadas
- % Vitórias / % Empates / % Derrotas
- Elo médio (quando disponível)
- Período de atividade

**Duplo clique** em um jogador filtra automaticamente a lista principal para mostrar apenas as partidas dele.

#### Cruzamento H2H (Head-to-Head)

Compara dois jogadores específicos:
1. Selecione o Jogador 1 no primeiro campo
2. Selecione o Jogador 2 no segundo campo
3. Clique **Buscar**

O resultado mostra todas as partidas entre eles e um resumo: "X partidas: V vitórias, D empates, E derrotas".

### 4.5 Ferramentas (Barra Superior)

| Botão | Função |
|-------|--------|
| 📂 Abrir | Abre um arquivo PGN |
| 💾 Salvar | Salva o banco atual |
| ▶ Editar | Abre a partida selecionada no editor |
| ✕ Excluir | Remove a(s) partida(s) selecionada(s) |

### 4.6 Menu Arquivo

- **Abrir** — abre um banco PGN
- **Abrir Recente** — submenu com os últimos 10 arquivos
- **Salvar / Salvar como** — salva o banco
- **Importar PGN** — adiciona partidas de outro arquivo ao banco atual
- **Exportar selecionadas** — salva as partidas selecionadas em um novo arquivo
- **Exportar PDF (lista)** — gera PDF com índice de todas as partidas

### 4.7 Menu Editar

- **Editar campo em lote** — altera um campo (ex: Evento, Local) em várias partidas de uma vez. Selecione pelo menos 2 partidas antes de usar.
- **Deduplicar** — detecta e remove partidas duplicadas. Dois jogos são considerados duplicados se tiverem os mesmos Brancas, Pretas, Data e primeiros 10 lances.
- **Nova partida em branco** — cria uma partida vazia para edição

---

## 5. Editor de Partidas

O editor abre em uma janela separada ao dar duplo clique em uma partida.

### 5.1 Tabuleiro

O tabuleiro é interativo. Para jogar um lance:
1. Clique na peça que deseja mover
2. Clique na casa de destino
3. O lance é executado (mas não salvo automaticamente)

**Flip:** Clique **⇅** para virar o tabuleiro (jogar com as pretas embaixo).

**Seta do último lance:** Uma seta laranja indica de onde veio a última peça movida.

### 5.2 Navegação

| Botão | Ação |
|-------|------|
| ⏮ | Início da partida |
| ← | Lance anterior |
| → | Próximo lance |
| ⏭ | Fim da partida |

Você também pode clicar diretamente em qualquer lance no **Painel de Lances** (à direita do tabuleiro).

### 5.3 Painel de Lances

Mostra a notação da partida com suporte a variantes. As cores indicam:
- **Azul** — lance atual selecionado
- **Normal** — lances da linha principal
- **Itálico / indentado** — variantes e sub-variantes
- **Verde/Vermelho/Laranja** — anotações do Stockfish (!!, ??, etc.)

**Clicar em um lance** navega para aquela posição.  
**Clicar em uma variante** navega dentro dela.

### 5.4 Comentários

1. Clique em um lance no painel de lances para selecioná-lo
2. O campo de comentário (abaixo do painel) mostra o comentário existente
3. Edite o texto
4. Clique **💾 Salvar** para gravar o comentário

O comentário é exibido em itálico no painel de lances após o lance correspondente.

### 5.5 NAG — Símbolos de Anotação

NAG são os símbolos padrão de anotação em xadrez (!, ?, !!, ??, etc.)

1. Navegue até o lance desejado
2. Clique **NAG ♟** na barra de ferramentas
3. Uma tabela com todos os símbolos aparece
4. Clique no símbolo para aplicá-lo ao lance atual

Símbolos comuns:
- `!` — bom lance
- `?` — erro
- `!!` — lance brilhante
- `??` — erro grave
- `!?` — lance interessante
- `?!` — lance duvidoso
- `=` — posição igual
- `±` — brancas com vantagem pequena
- `∓` — pretas com vantagem pequena

### 5.6 Variantes

Para inserir uma variante a partir de qualquer posição:
1. Navegue até o lance onde a variante começa
2. Jogue o lance alternativo diretamente no tabuleiro
3. O lance é automaticamente inserido como variante

**Apagar variante:** No menu **Editar** do editor, clique em **Apagar variante**.

**Apagar remanescentes:** Remove todos os lances após a posição atual na linha principal.

### 5.7 Undo / Redo

- **↩ Desfazer** (ou Ctrl+Z) — desfaz a última alteração
- **↪ Refazer** (ou Ctrl+Y) — refaz

O histórico guarda até 30 estados anteriores por partida.

### 5.8 Cores do Tabuleiro

No menu **Visualizar → Cores do Tabuleiro** há 9 esquemas de cores:

| Nome | Descrição |
|------|-----------|
| Padrão (madeira) | Marrom clássico |
| Verde (Scid clássico) | Verde do Scid vs PC |
| Azul | Tom azul suave |
| Ártico | Azul claro |
| Nogueira escura | Marrom escuro |
| Cinza | Neutro preto e branco |
| Coral | Laranja/vermelho |
| Torneio (P&B) | Preto e branco puro |
| Bege claro | Tom bege suave |

A preferência é salva automaticamente entre sessões.

### 5.9 Menu do Editor

**Editar:**
- Inserir antes / Inserir após — adiciona lances na linha principal
- Apagar comentário — remove o comentário do lance atual
- Apagar remanescentes — remove lances após a posição atual
- Apagar variante — remove a variante selecionada
- Apagar todos os lances — zera a partida
- Desfazer / Refazer

**Exportar:**
- Inserir diagrama — marca a posição atual para gerar diagrama no PDF
- PDF — gera PDF desta partida
- Copiar PGN — copia o PGN editado para a área de transferência
- Copiar FEN — copia a FEN da posição atual

**Visualizar:**
- Cores do Tabuleiro — submenu com esquemas de cores
- Flip do tabuleiro

---

## 6. Análise com Stockfish

O Stockfish é integrado tanto no editor quanto na janela principal.

### 6.1 Configurar o Stockfish

1. No menu **Análise → Configurar Stockfish**
2. Clique em **Localizar** e selecione o arquivo `stockfish.exe`
3. Ajuste a profundidade de análise (padrão: 18)
4. Clique **OK**

### 6.2 Analisar um Lance

No editor de partidas:
O Stockfish abre **desligado** em cada partida (o programa já o deixa carregado, então liga na hora). Ao abrir outra partida, ele volta a ficar desligado.
1. No painel direito (Stockfish), clique **▶ Ligar SF**, ou aperte **Ctrl+Espaço** (a mesma tecla do SK Chess)
2. A avaliação aparece em tempo real: `+0.35` (brancas melhor) ou `-1.20` (pretas melhor), e acompanha cada lance que você visitar
3. As melhores linhas são mostradas com os lances sugeridos
4. Clique **■ Desligar SF**, ou Ctrl+Espaço de novo, para desligar

### 6.3 Analisar o Jogo Completo

1. No painel Stockfish, clique **🔬 Analisar jogo**
2. O Stockfish analisa todas as posições sequencialmente
3. Uma barra de progresso mostra o andamento
4. Ao terminar, os erros são marcados no painel de lances:
   - 🔴 `??` — Erro grave (queda de mais de 300 centipawns)
   - 🟠 `?` — Erro (queda de 100–300 cp)
   - 🟡 `?!` — Imprecisão (queda de 50–100 cp)
5. O resumo mostra a **precisão** de brancas e pretas, de 0 a 100% (fórmula da Lichess, com média simples dos lances)
6. A análise fica **escrita nos comentários**, entre `(Stockfish: ...)`: em cada erro, o tipo, quanto se perdeu e o melhor lance; no início da partida, a precisão e a contagem de erros. Salve a partida para guardar. Uma análise nova troca a anterior, e Ctrl+Z desfaz
7. **F8** vai ao próximo erro, **Shift+F8** ao anterior. Com a acessibilidade ligada, o programa fala, por exemplo: "Lance 3 das pretas, Cavalo f6: erro grave, perdeu mais de 10 peões. Melhor era g6."

### 6.4 Interpretar a Avaliação

A avaliação é dada em **centipawns** (cp). 100 cp = 1 peão de vantagem.

| Avaliação | Significado |
|-----------|-------------|
| `0.00` | Posição igual |
| `+0.50` | Brancas com leve vantagem |
| `+2.00` | Brancas com vantagem de 2 peões |
| `+M5` | Brancas dão xeque-mate em 5 lances |
| `-1.50` | Pretas com vantagem de 1,5 peões |

### 6.5 Tablebases Syzygy (finais)

Nas posições com até 7 peças (reis incluídos), o editor mostra, acima das linhas do Stockfish, o resultado exato da tablebase:

- o resultado com o lado a jogar: **vencem**, **empate** ou **perdem**;
- cada lance com o resultado dele, o melhor primeiro: o mate, depois a vitória mais rápida, o empate e, se não houver nada melhor, a derrota mais demorada.

**Como ler os números:**
- **DTZ** é o número de lances até o próximo lance de peão ou captura.
- **Mate em N** (ou `M N` ao lado do lance) só aparece na consulta online.
- **vence\*** e **perde\*** marcam o resultado que a regra dos 50 lances transforma em empate.

**De onde vem o resultado:**
1. **Pasta local** (**Análise → Pasta das tablebases Syzygy...**): a pasta com os arquivos `.rtbw` e `.rtbz`. O conjunto 3-4-5 peças tem cerca de 940 MB e funciona sem internet. O Stockfish também recebe essa pasta (`SyzygyPath`) e passa a jogar os finais com perfeição.
2. **Lichess online** (**Análise → Consultar tablebase online**, ligado de início): quando a pasta não cobre a posição (6 e 7 peças), o programa pergunta à tablebase da Lichess. Precisa de internet e envia só a FEN da posição.

A tablebase não vale para posições com direito de roque.

---

## 7. Exportação em PDF

### 7.1 PDF da Lista de Partidas

No menu **Arquivo → Exportar PDF (lista)**:
- Gera uma capa com título e autor (extraídos do nome do arquivo)
- Índice de partidas com hiperlinks internos
- Índice de aberturas por código ECO
- Gráfico de avaliação quando disponível (`[%evp]`)

### 7.2 PDF de uma Partida

No editor, menu **Exportar → PDF** (ou botão **📄 PDF**):
- Gera a partida com notação em figurinhas (♔♕♖♗♘♙)
- Variantes e comentários formatados
- Diagramas nas posições marcadas com **Inserir diagrama**
- Anotações NAG renderizadas

### 7.3 Diagramas no PDF

Para inserir um diagrama de tabuleiro no PDF:
1. Navegue até a posição desejada no editor
2. Menu **Exportar → Inserir diagrama** (ou Ctrl+D)
3. Um marcador `[%diagram]` é inserido no comentário
4. Ao exportar o PDF, essa posição gera um diagrama visual

---

## 7A. Acessibilidade (para quem não enxerga)

O menu **Acessibilidade** liga a fala e os sons. **Ativar acessibilidade** (Ctrl+Alt+A) libera os outros itens, e cada recurso é uma caixa de marcar:

- falar os lances e o número do lance;
- bipe quando o lance tem comentário; ler o comentário automaticamente (desligado de início);
- ler sozinho o texto do livro (lance nulo `Z0`);
- bipe e aviso de quantas variantes há;
- símbolos por extenso;
- sons ao entrar e sair de variante;
- falar a partida selecionada na lista;
- Enter abre o Leitor de estudo.

**Quem fala** (escolha no mesmo menu):
- **Fala pela voz do Windows**: o programa fala sozinho, sem internet. Em **Voz e sons...** se escolhem a voz em português, a voz em inglês, a velocidade e o volume. Comentário em inglês é lido com a voz inglesa.
- **Fala pelo leitor de tela (NVDA, JAWS...)**: o texto vai para o leitor de tela que a pessoa já usa, com a voz, a velocidade e o idioma dela. Assim o programa e o leitor não falam ao mesmo tempo. Ao escolher, o programa diz qual leitor encontrou. Se nenhum estiver aberto, ele avisa e usa a voz do Windows até o leitor abrir.

Os bipes de comentário e de variante tocam nos dois modos.

A ligação com os leitores de tela usa a biblioteca livre **Tolk** (LGPL, github.com/ndarilek/tolk). Ela é instalada junto com o programa, na pasta `acessibilidade_libs`, com as licenças.

**Leitor de estudo** (Enter na lista ou Ctrl+L): janela só de teclado.

| Tecla | Ação |
|---|---|
| → / ← | Próximo / lance anterior |
| Home / End | Início / fim da linha atual |
| C | Lê o comentário (o bipe avisa que há um) |
| 1 a 9 | Entra na variante; 0 volta à linha do lance |
| ↑ / ↓ | Variantes vizinhas, no mesmo ponto |
| Backspace | Sai da variante (volta ao pai) |
| Esc | Volta à linha principal |
| B / P | Peças brancas / peças pretas |
| Alt + Shift + a…h | Peças de uma coluna |
| Ctrl + 1…8 | Peças de uma fileira |
| N | Onde estou (lance, quem joga, nível da variante) |
| H | Cabeçalho da partida |
| T ou Ctrl+T | Treino: adivinhe o lance |
| Alt+P | Fala a posição (as peças das duas cores e quem joga) |
| Alt+A | Lê o comentário (igual ao C) |
| Alt+M | Fala o último lance |
| Alt+N | Fala os lances do início até aqui |
| Espaço | Repete a última fala |
| F1 | Lista de teclas |

As teclas com Alt (P, A, M e N) e o Ctrl+T são as mesmas do programa SK Chess, para quem usa os dois. Por isso as peças da coluna saíram do Ctrl + letra: no SK Chess, Ctrl+A edita o comentário, Ctrl+C copia, Ctrl+F gira o tabuleiro.

O lance nulo `Z0`, que os livros usam para pendurar o sumário, o prefácio e os títulos, não é falado: o programa lê só o texto.

---

## 8. Atalhos de Teclado

### Janela Principal

| Atalho | Ação |
|--------|------|
| Ctrl+O | Abrir arquivo |
| Ctrl+S | Salvar |
| Ctrl+E | Editar partida selecionada |
| Delete | Excluir partidas selecionadas |
| F5 | Atualizar lista |

### Editor de Partidas

| Atalho | Ação |
|--------|------|
| ← | Lance anterior |
| → | Próximo lance |
| Home | Início da partida |
| End | Fim da partida |
| Ctrl+Z | Desfazer |
| Ctrl+Y | Refazer |
| Ctrl+C | Copiar PGN |
| Ctrl+D | Inserir diagrama |
| F | Flip do tabuleiro |
| Ctrl+Espaço | Liga e desliga o Stockfish |
| F8 / Shift+F8 | Próximo / anterior erro da análise |

---

## 9. Perguntas Frequentes

**O programa demora para abrir um arquivo grande?**  
Na primeira abertura, o programa indexa as posições para permitir busca por lances. Para um arquivo com 134.000 partidas, isso pode levar alguns minutos. O progresso é mostrado na barra de status. Na próxima abertura do mesmo arquivo, o índice é carregado do disco em segundos.

**Fechei o programa enquanto indexava — perdeu tudo?**  
Não. O índice é salvo a cada 10.000 partidas. Na próxima abertura, o programa retoma de onde parou.

**Posso editar uma partida sem salvar o banco inteiro?**  
Não. As alterações feitas no editor ficam pendentes até você clicar **Salvar** na janela principal. O programa faz um backup automático (`arquivo_backup.pgn`) antes de sobrescrever.

**O Stockfish não aparece / não funciona.**  
Verifique se o caminho do executável está correto em **Análise → Configurar Stockfish**. O arquivo deve terminar em `.exe`. Se baixou a versão errada (ex: para Linux), baixe especificamente a versão Windows.

**A busca por lances não encontra uma sequência que eu sei que existe.**  
A busca cobre apenas as primeiras 12 jogadas (24 meios-lances) de cada partida. Sequências que ocorrem mais tarde não são indexadas.

**Como reportar um erro?**  
Envie um e-mail para edsonvdfiuza@gmail.com descrevendo o que aconteceu, qual arquivo estava usando e o texto do erro (se houver).

---

*FZA Chess Database — Beta 1.0 — 2026*  
*Licença GNU GPL v3 — Software livre e de código aberto*
