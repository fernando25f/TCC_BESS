import opendssdirect as dss
from typing import Dict, Any, Tuple, List, Optional
from src.simulation.core.engine import ScenarioResult
from src.simulation.core.circuit import CircuitManager
from src.simulation.config import SimulationConfig
from src.simulation.core.target_resolver import resolver_trafo_at


class BESSSizer:
    """
    Analisa os resultados da simulação com sobrecarga solar (cenário COM_GD) e dimensiona
    automaticamente a potência (kW) e energia (kWh) dos sistemas BESS.

    Suporta alocação desacoplada e independente nos pontos de interesse:
    - 'TRAFO_AT': Barra secundária MT (13.8 kV) do(s) transformador(es) de alta tensão da SE.
    - 'ALIMENTADOR': Cabeceira MT (13.8 kV) do(s) alimentador(es) selecionado(s).
    - 'TRAFOS_BT': Secundário de Baixa Tensão (220/380 V) de transformador(es) de distribuição.
    """

    @classmethod
    def dimensionar(
        cls, res_gd: ScenarioResult, config: SimulationConfig, circuit: CircuitManager
    ) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
        """
        Dimensiona automaticamente o BESS conforme a alocação e o alvo definidos em config.
        """
        alocacao = (config.bess_alocacao or "ALIMENTADOR").upper()

        if alocacao == "TRAFO_AT":
            return cls._dimensionar_trafo_at(res_gd, config, circuit)
        elif alocacao == "ALIMENTADOR":
            return cls._dimensionar_alimentador(res_gd, config, circuit)
        elif alocacao in ["TRAFOS_BT", "TRAFO_BT"]:
            return cls._dimensionar_trafos_bt(res_gd, config, circuit)
        else:
            return [], {}

    @classmethod
    def _dimensionar_trafo_at(
        cls, res_gd: ScenarioResult, config: SimulationConfig, circuit: CircuitManager
    ) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
        """Dimensiona BESS na barra secundária de Transformador(es) AT da Subestação."""
        comandos_dss: List[str] = []
        regras_bess: Dict[str, Dict[str, Any]] = {}
        dt_h = config.passo_horas

        trafos_alvo: List[Tuple[str, Dict[str, Any]]] = []
        alvo_especifico = config.bess_alvo
        trafos_dict = circuit.todos_trafos_subestacao_info or circuit.trafos_subestacao_info

        if alvo_especifico and alvo_especifico.upper() != "AUTO":
            tr_nome, tr_info = resolver_trafo_at(alvo_especifico, trafos_dict)
            trafos_alvo.append((tr_nome, dict(tr_info)))
        else:
            for tr_nome, tr_info in trafos_dict.items():
                trafos_alvo.append((tr_nome, dict(tr_info)))

        for tr_nome, tr_info in trafos_alvo:
            curva_p_kw = res_gd.perfil_p_trafos_at.get(tr_nome, [])
            if not curva_p_kw:
                continue

            p_min = float(min(curva_p_kw))
            if p_min >= 0.0:
                continue

            p_rev_max = abs(p_min)
            kw_inversor = round(p_rev_max * 1.05, 1)
            kwh_calculado = sum(-p * dt_h for p in curva_p_kw if p < 0.0)
            kwh_capacidade = round(max(kwh_calculado, kw_inversor * dt_h), 1)

            tr_short = tr_info.get("identificador") or tr_nome.split("-")[-1]
            barra_sec = (
                circuit.trafo_sec_bus.get(tr_nome)
                or tr_info.get("barra_secundaria")
                or config.barra_slack
            )
            pot_nom_mva = float(tr_info.get("pot_nom_mva", 50.0))

            nome_bess = f"BESS_{tr_short}"
            cmd = (
                f"New Storage.{nome_bess} phases=3 Bus1={barra_sec} kV=13.8 "
                f"kWrated={kw_inversor} kWhrated={kwh_capacidade} "
                f"%stored=10 %reserve=10 %EffCharge=90 %EffDischarge=90 state=IDLING"
            )
            comandos_dss.append(cmd)

            regras_bess[nome_bess] = {
                "monitor": f"Transformer.{tr_nome}",
                "limite_reverso_kw": 0.0,
                "limite_pico_kw": round(pot_nom_mva * 1000.0 * 0.90, 1),
                "kw_rated": kw_inversor
            }

        return comandos_dss, regras_bess

    @classmethod
    def _dimensionar_alimentador(
        cls, res_gd: ScenarioResult, config: SimulationConfig, circuit: CircuitManager
    ) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
        """Dimensiona BESS na cabeceira de Média Tensão (13.8 kV) de Alimentador(es)."""
        comandos_dss: List[str] = []
        regras_bess: Dict[str, Dict[str, Any]] = {}
        dt_h = config.passo_horas

        alvo_especifico = config.bess_alvo
        codigos_ctmt: List[str] = []

        if alvo_especifico and alvo_especifico.upper() != "AUTO":
            cod, _ = circuit.resolver_alimentador(alvo_especifico)
            codigos_ctmt.append(cod)
        elif res_gd.dados_ctmt:
            codigos_ctmt.extend(list(res_gd.dados_ctmt.keys()))
        else:
            cod_padrao, _ = circuit.resolver_alimentador(config.alimentador_alvo)
            codigos_ctmt.append(cod_padrao)

        for cod_alvo in codigos_ctmt:
            curva_liquida = []
            if cod_alvo in res_gd.dados_ctmt and res_gd.dados_ctmt[cod_alvo].curva_p_kw:
                curva_liquida = res_gd.dados_ctmt[cod_alvo].curva_p_kw
            elif len(codigos_ctmt) == 1 and res_gd.curva_subestacao_kw:
                curva_liquida = res_gd.curva_subestacao_kw

            if not curva_liquida:
                continue

            p_min = float(min(curva_liquida))
            p_max = float(max(curva_liquida))
            if p_min >= 0.0:
                continue

            p_rev_max = abs(p_min)
            kw_inversor = round(p_rev_max * 1.05, 1)
            kwh_calculado = sum(-p * dt_h for p in curva_liquida if p < 0.0)
            kwh_capacidade = round(max(kwh_calculado, kw_inversor * dt_h), 1)

            info_ctmt = circuit.dict_ctmt_info.get(cod_alvo) or circuit.todos_ctmt_info.get(cod_alvo, {})
            bus_alvo = info_ctmt.get("pac_ini") or config.barra_slack
            linha_tronco = info_ctmt.get("arquivo_dss", "").replace(".dss", "").split("/")[-1]

            nome_bess = f"BESS_CTMT_{cod_alvo}"
            elemento_monitor = cls._resolver_monitor_linha(linha_tronco)

            cmd = (
                f"New Storage.{nome_bess} phases=3 Bus1={bus_alvo} kV=13.8 "
                f"kWrated={kw_inversor} kWhrated={kwh_capacidade} "
                f"%stored=10 %reserve=10 %EffCharge=90 %EffDischarge=90 state=IDLING"
            )
            comandos_dss.append(cmd)

            regras_bess[nome_bess] = {
                "monitor": elemento_monitor,
                "limite_reverso_kw": 0.0,
                "limite_pico_kw": round(p_max * 0.90, 1),
                "kw_rated": kw_inversor
            }

        return comandos_dss, regras_bess

    @classmethod
    def _dimensionar_trafos_bt(
        cls, res_gd: ScenarioResult, config: SimulationConfig, circuit: CircuitManager
    ) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
        """Dimensiona múltiplos BESSs modulares diretamente nos secundários dos transformadores BT."""
        comandos_dss: List[str] = []
        regras_bess: Dict[str, Dict[str, Any]] = {}
        dt_h = config.passo_horas
        alvo_especifico = (config.bess_alvo or "").lower()

        # 1. Dimensionamento a partir das curvas monitoradas de baixa tensão
        if res_gd.curvas_trafos_bt:
            for t_nome, dados_gd in res_gd.curvas_trafos_bt.items():
                if alvo_especifico and alvo_especifico != "auto" and alvo_especifico not in t_nome.lower():
                    continue

                curva_p = dados_gd.get("curva_p_kw", [])
                if not curva_p:
                    continue

                p_min = float(min(curva_p))
                if p_min >= 0.0:
                    continue

                p_rev_max = abs(p_min)
                kw_inversor = round(p_rev_max * 1.05, 1)
                kwh_calculado = sum(-p * dt_h for p in curva_p if p < 0.0)
                kwh_capacidade = round(max(kwh_calculado, kw_inversor * dt_h), 1)

                kva_nom = float(dados_gd.get("kva_nom", 112.5))
                barra_bt = dados_gd.get("barra_bt", "")

                fases_tr, kv_sec, bus_fallback = cls._consultar_parametros_trafo_dss(t_nome)
                if not barra_bt:
                    barra_bt = bus_fallback

                if not barra_bt:
                    continue

                nome_bess = f"BESS_{t_nome}"
                cmd = (
                    f"New Storage.{nome_bess} phases={fases_tr} Bus1={barra_bt} kV={kv_sec} "
                    f"kWrated={kw_inversor} kWhrated={kwh_capacidade} "
                    f"%stored=10 %reserve=10 %EffCharge=90 %EffDischarge=90 state=IDLING"
                )
                comandos_dss.append(cmd)

                regras_bess[nome_bess] = {
                    "monitor": f"Transformer.{t_nome}",
                    "limite_reverso_kw": 0.0,
                    "limite_pico_kw": kva_nom,
                    "kw_rated": kw_inversor
                }

        # 2. Fallback caso haja apenas trafos_sobrecarregados
        elif res_gd.trafos_sobrecarregados:
            for nome_trafo in res_gd.trafos_sobrecarregados:
                if alvo_especifico and alvo_especifico != "auto" and alvo_especifico not in nome_trafo.lower():
                    continue

                fases_tr, kv_sec, bus_sec = cls._consultar_parametros_trafo_dss(nome_trafo)
                if not bus_sec:
                    continue

                kva_nom = cls._consultar_kva_trafo_dss(nome_trafo)
                kw_inversor = round(kva_nom * 0.5, 1)
                kwh_capacidade = round(kw_inversor * 2.0, 1)

                nome_bess = f"BESS_{nome_trafo}"
                cmd = (
                    f"New Storage.{nome_bess} phases={fases_tr} Bus1={bus_sec} kV={kv_sec} "
                    f"kWrated={kw_inversor} kWhrated={kwh_capacidade} "
                    f"%stored=10 %reserve=10 %EffCharge=90 %EffDischarge=90 state=IDLING"
                )
                comandos_dss.append(cmd)

                regras_bess[nome_bess] = {
                    "monitor": f"Transformer.{nome_trafo}",
                    "limite_reverso_kw": 0.0,
                    "limite_pico_kw": kva_nom,
                    "kw_rated": kw_inversor
                }

        return comandos_dss, regras_bess

    @staticmethod
    def _resolver_monitor_linha(linha_tronco: str) -> str:
        """Verifica no OpenDSS se a linha existe como elemento monitor, com fallback para Vsource."""
        if not linha_tronco:
            return "Vsource.source"
        try:
            if dss.Circuit.NumElements() > 0:
                candidato = f"Line.{linha_tronco}"
                dss.Circuit.SetActiveElement(candidato)
                if dss.CktElement.Name().lower() == candidato.lower():
                    return candidato
        except (AttributeError, RuntimeError):
            # Fallback seguro para isolamento de testes unitários onde a DLL do OpenDSS não foi compilada
            pass
        return "Vsource.source"

    @staticmethod
    def _consultar_parametros_trafo_dss(t_nome: str) -> Tuple[int, float, str]:
        """Consulta fases, kV secundário e barra secundária do trafo no DSS, tolerando circuito não ativo."""
        fases = 3
        kv_sec = 0.38
        barra_sec = ""
        try:
            if dss.Circuit.NumElements() > 0:
                dss.Circuit.SetActiveElement(f"Transformer.{t_nome}")
                if dss.CktElement.Name().lower() == f"transformer.{t_nome}".lower():
                    fases = dss.CktElement.NumPhases()
                    dss.Transformers.Wdg(2)
                    kv_sec = float(dss.Transformers.kV())
                    buses = dss.CktElement.BusNames()
                    barra_sec = buses[1] if len(buses) > 1 else buses[0]
        except (AttributeError, RuntimeError, IndexError):
            # Fallback seguro para testes unitários isolados
            pass
        return fases, kv_sec, barra_sec

    @staticmethod
    def _consultar_kva_trafo_dss(t_nome: str) -> float:
        """Consulta kVA nominal do transformador no DSS com fallback seguro de 112.5 kVA."""
        try:
            if dss.Circuit.NumElements() > 0:
                dss.Circuit.SetActiveElement(f"Transformer.{t_nome}")
                if dss.CktElement.Name().lower() == f"transformer.{t_nome}".lower():
                    return float(dss.Transformers.kVA())
        except (AttributeError, RuntimeError):
            # Fallback seguro para testes unitários isolados
            pass
        return 112.5
