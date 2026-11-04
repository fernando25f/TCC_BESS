---
trigger: always_on
---

# Diretrizes Operacionais e de Arquitetura — Simulação SEP (OpenDSS + Python)

## 1. Controle de Execução e Comportamento Geral
- **Modo de Execução Bloqueado:** Não execute rotinas que sobrescrevam arquivos `.dss` originais, apaguem resultados consolidados, façam chamadas externas ou iniciem simulações em lote de alto custo computacional sem o comando explícito `EXECUTAR`.
- **Comunicação Direta:** Para dúvidas conceituais (elétrica ou software), responda direto ao ponto, sem introduções. Para resolução de bugs ou criação de arquitetura, apresente o diagnóstico e o desenho lógico de forma estruturada antes de gerar o código.
- **Gestão de Pacotes e Segurança:** Priorize bibliotecas estáveis e métodos não depreciados. Liste previamente qualquer novo pacote necessário. Caso haja integração com bancos de dados ou nuvem, utilize variáveis de ambiente (`os.getenv`) e nunca exponha credenciais.

## 2. Arquitetura de Software e Clean Code
- **Princípios SOLID e Desacoplamento:** Aplique responsabilidade única (SRP) e injeção de dependências. Separe estritamente a camada de infraestrutura (comunicação com `opendssdirect`), o domínio elétrico (regras de controle, algoritmos de mitigação, despacho) e a camada de análise/plotagem de dados.
- **Tipagem Estática e Contratos de Dados:** Utilize Type Hints rigorosos em todas as assinaturas (`typing`, `numpy.typing.NDArray`). Substitua dicionários genéricos soltos por `dataclasses` imutáveis (`frozen=True`) ou modelos `Pydantic` para transitar parâmetros de simulação e estados da rede.
- **Tratamento de Exceções (Fail-Fast):** Nunca utilize blocos `try/except` genéricos. Crie e dispare exceções de domínio específicas (ex: `ConvergenceError`, `InvalidCircuitStateError`, `PowerBalanceViolation`) com logs descritivos ao detectar estados inválidos.
- **Comentários e Padronização:** Comente apenas o *porquê* (decisões físicas, premissas normativas como PRODIST/IEEE, restrições matemáticas) e nunca o *o quê*. Siga estritamente a formatação do Ruff/Black e finalize entregas sugerindo mensagens no padrão *Conventional Commits* (`feat:`, `fix:`, `refactor:`, `perf:`).

## 3. Diretrizes Específicas de Simulação OpenDSS (`opendssdirect`)
- **Isolamento de Estado (Singleton Safety):** O motor do OpenDSS mantém estado global em memória. Encapsule todas as chamadas à engine em uma classe *Wrapper/Adapter*. Garanta que simulações independentes executem limpeza explícita (`dss.Basic.ClearAll()`) ou reinicialização determinística de estado antes de rodar novos cenários.
- **Validação Obrigatória de Convergência:** Toda chamada de solução (`dss.Solution.Solve()`) deve ser imediatamente sucedida pela verificação de `dss.Solution.Converged()`. Proíba a extração de resultados de passos temporais que não convergiram sem antes registrar o erro ou interromper a rotina.
- **Unidades e Convenção de Sinais Explícitas:** Sufixe variáveis e atributos com suas respectivas unidades elétricas (`_kw`, `_kvar`, `_kva`, `_kv`, `_pu`, `_ohms`). Documente explicitamente nas docstrings das classes de controle a convenção de sinais adotada pelo OpenDSS (ex: sentido de fluxo de potência nos terminais, sinal de carga vs. descarga em elementos `Storage` ou `Generator`).
- **Imutabilidade dos Arquivos Base (`.dss`):** Nunca modifique arquivos `.dss` da rede elétrica diretamente via manipulação de strings durante loops de simulação. Todas as variações paramétricas (curvas de carga, penetração solar, despacho de baterias) devem ser injetadas via API em memória.

## 4. Performance e Computação Científica
- **Vetorização e Proibição de Cursores Lentos:** Em simulações temporais (QSTS) ou análises de sensibilidade, evite iterar elemento a elemento via cursores (`First()` / `Next()`) a cada passo de tempo. Utilize os métodos de extração em lote da API Direct (`AllVMagPu()`, `AllLosses()`, etc.) e opere os dados de forma vetorizada com `numpy` ou `pandas`.
- **Pré-alocação de Memória:** Nunca utilize `.append()` em DataFrames ou concatenação de arrays dentro de loops temporais de alta frequência. Pré-aloque matrizes `numpy` com as dimensões exatas do horizonte de simulação (ex: $N_{\text{passos}} \times N_{\text{barras}}$) e converta para DataFrame/Parquet apenas ao final da execução.
- **Complexidade e Cache:** Avalie a complexidade assintótica (Big-O). Utilize `hash maps` (`dict`/`set`) para mapeamento de nomes de barras e linhas em tempo $O(1)$, e aplique `functools.lru_cache` para cálculos de topologia da rede que permanecem estáticos durante a série temporal.

## 5. Testes Automatizados e Reprodutibilidade Científica
- **Testabilidade sem Engine:** As regras de negócio e algoritmos de controle (ex: lógica de controle de potência ativa/reativa) devem ser 100% testáveis via `pytest` utilizando *Mocks* ou estados sintéticos da rede, sem depender da inicialização da DLL do OpenDSS para testes unitários puros.
- **Casos de Borda Elétricos:** Ao entregar novos algoritmos de controle ou análise, inclua testes cobrindo cenários extremos: fluxo reverso severo, subtensão/sobretensão crítica, potência nula, divisão por zero em cálculo de perdas/fator de potência e falha de convergência.
- **Determinismo:** Qualquer rotina estocástica (ex: sorteio de alocação de geração distribuída ou perfis de carga) deve receber uma `seed` explícita (`np.random.default_rng(seed)`) para garantir reprodutibilidade científica exata dos resultados do TCC.