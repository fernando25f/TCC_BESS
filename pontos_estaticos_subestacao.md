# Mapeamento de Pontos Estáticos e Acoplamentos de Subestação

Este documento cataloga todos os elementos, convenções de nomenclatura e parâmetros físicos que estão atualmente fixos (*hardcoded*) no código da simulação (`src/simulation`), impedindo a execução de outra subestação apenas trocando a pasta de arquivos DSS.

---

## 1. Bloqueios Críticos
*Impedem a execução ou provocam exceções imediatas de carregamento/leitura.*

### 1.1. Impossibilidade de Definir `pasta_modelo` em `SimulationConfig`
- **Arquivo:** [`src/simulation/config.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/config.py#L85) (linhas 85 e 99–111)
- **Problema:** O atributo `pasta_modelo` está declarado como `field(init=False)`, impedindo a passagem de caminho personalizado via construtor (ex.: `SimulationConfig(pasta_modelo="anapolis_dss")`). No `__post_init__`, o sistema busca com prioridade máxima o caminho literal `"goiania_leste_dss"`.
- **Impacto:** Se a pasta `"goiania_leste_dss"` existir na raiz do projeto, ela sempre será selecionada, tornando impossível apontar para outra subestação sem substituir fisicamente os arquivos ou alterar o código-fonte.
- **Ação necessária:** Tornar `pasta_modelo: Optional[str] = None` como parâmetro inicializável em `SimulationConfig`, aceitando caminhos relativos ou absolutos e usando a detecção automática apenas quando `pasta_modelo is None`.

### 1.2. Descoberta Rígida de Pastas de Transformadores AT (`["TR1", "TR2", "TR3", "TR4"]`)
- **Arquivos:**
  - [`src/simulation/core/circuit.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/core/circuit.py#L130) (linha 130)
  - [`src/simulation/visualization/geo_map.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/visualization/geo_map.py#L139) (linha 139)
- **Problema:** A detecção se a subestação possui estrutura hierárquica é feita por:
  ```python
  pastas_tr_existentes = [d for d in ["TR1", "TR2", "TR3", "TR4"] if os.path.isdir(os.path.join(self.config.pasta_modelo, d))]
  ```
- **Impacto:** Subestações com 2 transformadores (ex.: `TR1`, `TR2` ou `TF1`, `TF2`), 3 ou mais de 4, ou que usem prefixos como `T1`, `TRAFO_1`, não serão reconhecidas como hierárquicas. O código entrará no modo legado e tentará carregar arquivos ausentes (`transformador_AT.dss`, `linhas_mt.dss`), quebrando o carregamento do circuito.
- **Ação necessária:** Descobrir as pastas de transformadores dinamicamente:
  1. Pelas chaves/metadados presentes em `alimentadores_info.json` (`trafos_subestacao`);
  2. Ou listando todas as subpastas da `pasta_modelo` que contenham arquivos `.dss`.

### 1.3. Nomenclatura Fixa de Disjuntores de Alimentador (`line.DJ_{cod_id}`)
- **Arquivo:** [`src/simulation/core/hooks/probes.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/core/hooks/probes.py#L101) (linha 101)
- **Problema:** A sonda de monitoramento de alimentadores ([`FeederProbe`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/core/hooks/probes.py#L87)) busca rigidamente pelo elemento:
  ```python
  dss.Circuit.SetActiveElement(f"line.DJ_{cod_id}")
  ```
- **Impacto:** Caso os disjuntores ou chaves de tronco da nova rede estejam nomeados como `line.DISJ_...`, `line.CHAVE_...`, `line.SW_...` ou outro identificador, o elemento ativo não será ativado no OpenDSS e as curvas de potência, energia e carregamento do alimentador ficarão zeradas.
- **Ação necessária:** Armazenar o nome do elemento disjuntor em `alimentadores_info.json` (ex.: `"elemento_disjuntor": "line.DJ_5001996"`) ou inferir a partir do primeiro trecho de linha conectado à barra de saída da subestação.

### 1.4. Fallback de Transformadores e Barras Secundárias de Goiânia Leste
- **Arquivo:** [`src/simulation/core/circuit.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/core/circuit.py#L48-L52) (linhas 48–52)
- **Problema:** Se o arquivo `alimentadores_info.json` não for encontrado, o fallback assume 4 transformadores de 50 MVA com as barras secundárias `"1783"`, `"4629"`, `"4630"` e `"6440"`.
- **Impacto:** Essas barras são específicas da topologia de Goiânia Leste. Para qualquer outra rede, não existirão barramentos com essas identificações, gerando erro de elemento não encontrado.
- **Ação necessária:** Tornar obrigatória a presença do manifesto de metadados (`alimentadores_info.json`) ou exigir que a topologia contenha tais definições.

---

## 2. Bloqueios Elétricos e Físicos
*A simulação executa, porém com física distorcida, potências incorretas ou falhas na injeção de recursos.*

### 2.1. Nível de Média Tensão (MT) Cimentado em 13,8 kV
- **Arquivos:**
  - [`src/simulation/core/circuit.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/core/circuit.py#L154) (linha 154): `new circuit.CTMT_{cod_alvo} basekv=13.8 bus1={barra_dj} ...`
  - [`src/simulation/scenarios/solar_overload.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/scenarios/solar_overload.py#L78) (linha 78): `new PVSystem.{nome_pv} phases=3 bus1={bus}.1.2.3 kv=13.8 ...`
  - [`src/simulation/bess/sizing.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/bess/sizing.py#L52) (linhas 52 e 84): `kv_base = 13.8` e `kV=13.8`
- **Problema:** O nível de tensão de operação primária de distribuição está cravado como literal `13.8`.
- **Impacto:** Subestações operando em 13,2 kV, 23 kV ou 34,5 kV terão inversores fotovoltaicos, equivalentes Thévenin e bancos BESS conectados em tensão incorreta, gerando tensões nominais incompatíveis e violações irreais de pu.
- **Ação necessária:** Criar o campo `kv_mt: float = 13.8` em `SimulationConfig` (ou obter do secundário do transformador AT correspondente via metadados).

### 2.2. Filtro de Barras do Alimentador por Sufixo (`b.endswith(cod_alvo)`)
- **Arquivo:** [`src/simulation/scenarios/solar_overload.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/scenarios/solar_overload.py#L48) (linha 48)
- **Problema:** O módulo de sobrecarga solar busca as barras do alimentador através de:
  ```python
  feeder_buses = [b for b in all_buses if b.endswith(cod_alvo)]
  ```
- **Impacto:** Essa lógica depende de uma convenção da Equatorial GO onde os IDs de barras terminam com o código do alimentador. Em arquivos DSS de outras distribuidoras (onde as barras têm identificadores arbitrários como `B_1001`, `BARRA_42`), `feeder_buses` resultará em lista vazia. Como consequência, **nenhuma usina fotovoltaica de média tensão será injetada**.
- **Ação necessária:** Extrair as barras reais pertencentes ao alimentador inspecionando os elementos do próprio alimentador (`dss.Lines`, `dss.Transformers`) ou via rastreamento topológico a partir da barra do disjuntor.

### 2.3. Mapeamento de Transformadores de Distribuição MT (`untrmt_`)
- **Arquivo:** [`src/simulation/core/circuit.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/core/circuit.py#L241) (linhas 241 e 260)
- **Problema:** 
  ```python
  nomes_trafos = [t for t in dss.Transformers.AllNames() if t.startswith('untrmt_')]
  ...
  if any(cod in b for b in buses):
      trafos_por_ctmt[cod].append(...)
  ```
- **Impacto:** Se os transformadores de distribuição da nova subestação não usarem o prefixo padrão BDGD `untrmt_` (ex.: `tr_dist_`, `trafo_mt_`, `t_`) ou se as barras dos transformadores não contiverem a substring do alimentador, nenhum transformador de distribuição será indexado. Quando isso ocorre, o cálculo de potência nominal agregada recorre ao valor arbitrário fixo de `14000.0 kVA` ([solar_overload.py:L52](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/scenarios/solar_overload.py#L52)).
- **Ação necessária:** Generalizar a identificação de transformadores MT como sendo todos os transformadores cujo enrolamento secundário tenha tensão de baixa tensão (ex.: kV < 1.0) ou não pertençam à lista de trafos AT da subestação.

### 2.4. Níveis de Curto-Circuito (Equivalente Thévenin da Slack)
- **Arquivo:** [`src/simulation/core/circuit.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/core/circuit.py#L154) (linhas 154, 162 e 171)
- **Problema:** 
  - Escopo AT / Subestação: `MVAsc3=8000 MVAsc1=7000 X1R1=12 X0R0=12`
  - Escopo Alimentador MT: `MVAsc3=500 MVAsc1=437.5`
- **Impacto:** Estes números representam a robustez da barra de 230 kV de Goiânia Leste. Se outra subestação estiver conectada a uma barra de 138 kV, 69 kV ou a um ponto de rede fraca, a impedância equivalente da fonte estará superdimensionada ou subdimensionada, afetando a resposta de tensão ante a injeção/absorção de potência.
- **Ação necessária:** Parametrizar `mvasc3` e `mvasc1` em `SimulationConfig` para a barra slack de alta tensão e para a barra do disjuntor MT.

---

## 3. Convenções de Arquivos e Metadados Auxiliares

### 3.1. Arquivos com Nomes Obrigatórios
- **`curva_carga.dss`:** Obrigatório em [`circuit.py:L143`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/core/circuit.py#L143). Se a nova pasta usar outro nome (ex.: `loadshapes.dss`, `curvas_demanda.dss`), o carregador lança `CircuitLoadError`.
- **`curva_solar.dss` e LoadShape:** Em [`solar.py:L26`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/scenarios/solar.py#L26), o código assume a existência de uma Loadshape com o padrão `Curva_Solar_{mes_solar}[_PicoUnitario]`.
- **`GD_geradores.dss`:** Procurado em [`solar.py:L15`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/scenarios/solar.py#L15).

### 3.2. Separação de Níveis de Tensão no Mapa Geográfico
- **Arquivo:** [`src/simulation/visualization/geo_map.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/visualization/geo_map.py#L80-L83) (linhas 80–83)
- **Problema:** O mapa geográfico busca comentários literais gerados pelo conversor BDGD2DSS do projeto:
  - `! 6. linhas de baixa tensao` (ativa verde para BT)
  - `! 2. linhas de media tensao` ou `! 3. chaves seccionadoras` (ativa azul para MT)
- **Impacto:** Arquivos OpenDSS originados de outros conversores não contêm esses comentários exatos. O mapa renderizará todos os circuitos com a mesma classificação de condutor.
- **Ação necessária:** Classificar linhas a partir do número de fases/tensão de base das barras nos nós correspondentes via OpenDSS em memória.

### 3.3. Classificação de Seccionadoras no Diagnóstico Topológico
- **Arquivo:** [`src/simulation/analysis/topology_debugger.py`](file:///c:/Users/ferna/Documents/Arquivos/1.%20FACULDADE/1.%20Semestres/TCC/src/simulation/analysis/topology_debugger.py#L97) (linha 97)
- **Problema:** Define seccionadoras através de:
  ```python
  tipo = "SECCIONADORA" if l_name.lower().startswith("sc_") else "LINHA"
  ```
- **Impacto:** O prefixo `sc_` é adotado no modelo da Equatorial GO. Se a nova rede usar `sw_`, `chave_`, `sec_`, essas chaves serão classificadas genericamente como `LINHA`.

### 3.4. Valores Padrão em `SimulationConfig`
- `nome_subestacao = "Goiânia Leste"`
- `sigla_subestacao = "GOL"`
- `barra_slack = "5001462"`
- `kv_slack = 230.0`
- `bases_tensao_kv = [230.0, 13.8, 0.38]`
- `alimentador_alvo = "5001996"`
- `cronograma_tap`: horários e valores de tap voltados para o pico noturno específico da SE Goiânia Leste.

---

## 4. Roteiro Recomendado para Refatoração

Para viabilizar a troca da subestação apenas apontando uma nova pasta de arquivos DSS:

1. **Liberar `pasta_modelo` no `SimulationConfig`:**
   Aceitar o caminho da pasta da subestação como parâmetro inicializável, tornando `diretorio_raiz` o fallback.
2. **Adicionar `kv_mt` e `mvasc_slack` em `SimulationConfig`:**
   Expor a tensão base de média tensão (ex.: 13.8, 13.2, 34.5) e usá-la em todos os comandos DSS que hoje têm `13.8` cravado.
3. **Generalizar a identificação de transformadores e alimentadores:**
   - Detectar pastas filhas de transformadores a partir de `alimentadores_info.json` ou varrendo subpastas com `.dss`.
   - Identificar transformadores MT por nível de tensão e conexão, eliminando a dependência do prefixo `untrmt_`.
4. **Desacoplar busca de barras do alimentador:**
   - Obter as barras do CTMT percorrendo os elementos carregados em vez de checar `b.endswith(cod_alvo)`.
5. **Tornar flexível a ativação de disjuntores:**
   - Permitir registrar o elemento disjuntor do alimentador no arquivo `alimentadores_info.json`.
