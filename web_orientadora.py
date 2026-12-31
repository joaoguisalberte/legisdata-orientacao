import csv
import io
import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st

try:
    import db
    import analise
    LOCAL_MODULES_OK = True
except Exception:
    db = None
    analise = None
    LOCAL_MODULES_OK = False


st.set_page_config(
    page_title="LegisData — Resultados e Matriz (Orientação)",
    layout="wide",
)

SNAPSHOT_CANDIDATES = [
    Path(__file__).resolve().parent.parent / "dados" / "snapshot_orientadora.json",
    Path(__file__).resolve().parent / "snapshot_orientadora.json",
]


def _para_csv(linhas: list[dict], colunas: list[str] | None = None) -> bytes:
    if not linhas:
        return b""
    cols = colunas or list(linhas[0].keys())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, delimiter=";", extrasaction="ignore")
    writer.writeheader()
    for row in linhas:
        writer.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in cols})
    return buf.getvalue().encode("utf-8-sig")


def _resumo_para_linhas(resumo_dict: dict, chave_rotulo: str) -> list[dict]:
    ordem_cols = [
        chave_rotulo,
        "total",
        "convergencia",
        "tensao",
        "indeterminacao",
        "silencio",
        "sem_triangulacao",
    ]
    linhas = []
    for rotulo, dados in sorted(resumo_dict.items()):
        item = {chave_rotulo: rotulo}
        for col in ordem_cols[1:]:
            item[col] = int(dados.get(col, 0))
        linhas.append(item)
    return linhas


def _montar_citacao_abnt(fala: dict, data_acesso: str | None = None) -> str:
    fid = (fala.get("id") or "FAL-SEM-ID").strip()
    orador = (fala.get("orador") or "ORADOR").strip().upper()
    sid = (fala.get("sessao_id") or "SESSÃO").strip()
    ts = (fala.get("ts_inicio") or "00:00:00").strip()
    url = (fala.get("url_com_tempo") or "").strip()
    ref_data = data_acesso or date.today().strftime("%d %b. %Y").lower()
    if url:
        return (
            f"JUIZ DE FORA. Câmara Municipal. {sid} — Fala de {orador} ({fid}, {ts}). "
            f"Disponível em: {url}. Acesso em: {ref_data}."
        )
    return f"JUIZ DE FORA. Câmara Municipal. {sid} — Fala de {orador} ({fid}, {ts})."


def _agrupar_achados_autores(codificacoes: list[dict], falas: list[dict]) -> dict:
    mapa_fala = {str(f.get("id") or "").strip(): f for f in falas}
    autores = ["Thompson", "Fairclough", "Perelman"]
    saida = {
        a: {
            "total": 0,
            "por_confianca": {"A": 0, "B": 0, "C": 0},
            "modos": {},
            "estrategias": {},
            "registros": [],
        }
        for a in autores
    }

    for c in codificacoes:
        fam_raw = (c.get("familia") or "").strip().lower()
        autor = next((a for a in autores if a.lower() == fam_raw), None)
        if not autor:
            continue

        fid = str(c.get("fala_id") or "").strip()
        fl = mapa_fala.get(fid, {})
        modo = (c.get("modo_ou_recurso") or "—").strip() or "—"
        est = (c.get("estrategia") or "—").strip() or "—"
        conf = (c.get("confianca") or "A").strip().upper()

        bucket = saida[autor]
        bucket["total"] += 1
        if conf in bucket["por_confianca"]:
            bucket["por_confianca"][conf] += 1
        bucket["modos"][modo] = bucket["modos"].get(modo, 0) + 1
        bucket["estrategias"][est] = bucket["estrategias"].get(est, 0) + 1
        bucket["registros"].append({
            "id": c.get("id", ""),
            "fala_id": fid,
            "orador": fl.get("orador", "—"),
            "partido": (fl.get("partido") or "—").upper(),
            "modo_ou_recurso": modo,
            "estrategia": est,
            "confianca": conf,
            "evidencia_minima": c.get("evidencia_minima", ""),
            "alternativa_interpretativa": c.get("alternativa_interpretativa", ""),
            "memo": c.get("memo", ""),
        })

    return saida


def _matriz_para_markdown(
    linhas: list[dict],
    resumo_partido: dict,
    resumo_orador: dict,
    achados_autores: dict,
    gerado_em: str,
) -> str:
    partes = [
        f"# Resultados, Achados por Autor e Matriz Cruzada — LegisData",
        "",
        f"- **Gerado/atualizado em:** {gerado_em}",
        "- **Modo:** Somente leitura (acompanhamento de orientação)",
        "",
        "## Síntese por Autor Metodológico",
        "",
    ]
    for autor, info in achados_autores.items():
        top_est = ", ".join(
            f"{k} ({v})" for k, v in sorted(info["estrategias"].items(), key=lambda x: -x[1])[:5]
        ) or "—"
        partes.append(
            f"- **{autor}:** {info['total']} codificação(ões) · "
            f"Confiança A:{info['por_confianca']['A']} / B:{info['por_confianca']['B']} / C:{info['por_confianca']['C']} · "
            f"Principais estratégias: {top_est}"
        )

    partes += [
        "",
        "## Resumo por Partido",
        "",
        "| Partido | Total | Convergência | Tensão | Indeterminação | Silêncio | Sem Triangulação |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for part, d in sorted(resumo_partido.items()):
        partes.append(
            f"| {part} | {d.get('total', 0)} | {d.get('convergencia', 0)} | {d.get('tensao', 0)} | "
            f"{d.get('indeterminacao', 0)} | {d.get('silencio', 0)} | {d.get('sem_triangulacao', 0)} |"
        )

    partes += [
        "",
        "## Resumo por Vereador",
        "",
        "| Vereador (Partido) | Total | Convergência | Tensão | Indeterminação | Silêncio | Sem Triangulação |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for orad, d in sorted(resumo_orador.items()):
        partes.append(
            f"| {orad} | {d.get('total', 0)} | {d.get('convergencia', 0)} | {d.get('tensao', 0)} | "
            f"{d.get('indeterminacao', 0)} | {d.get('silencio', 0)} | {d.get('sem_triangulacao', 0)} |"
        )

    partes += [
        "",
        "## Matriz Cruzada por Fala",
        "",
        "| Fala | Sessão | Orador | Partido | Thompson | Fairclough | Perelman | Resultado | Proposição |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in linhas:
        partes.append(
            f"| {r.get('fala_id', '')} | {r.get('sessao_id', '')} | {r.get('orador', '')} | "
            f"{r.get('partido', '')} | {r.get('thompson', '')} | {r.get('fairclough', '')} | "
            f"{r.get('perelman', '')} | {r.get('resultado', '')} | {r.get('proposicao_ref', '')} |"
        )

    return "\n".join(partes)


def _localizar_snapshot() -> Path | None:
    for p in SNAPSHOT_CANDIDATES:
        if p.exists() and p.is_file():
            return p
    return None


@st.cache_data(ttl=15, show_spinner=False)
def _carregar_dados(fonte_preferida: str, token_atualizacao: int):
    _ = token_atualizacao
    snap_path = _localizar_snapshot()

    if fonte_preferida == "snapshot" and snap_path is not None:
        raw = json.loads(snap_path.read_text(encoding="utf-8"))
        return {
            "modo": "snapshot",
            "origem": str(snap_path),
            "gerado_em": raw.get("gerado_em") or datetime.fromtimestamp(snap_path.stat().st_mtime).strftime("%d/%m/%Y %H:%M"),
            "sessoes": raw.get("sessoes") or [],
            "falas": raw.get("falas") or [],
            "codificacoes": raw.get("codificacoes") or [],
            "triangulacoes": raw.get("triangulacoes") or [],
            "resumo_chk": raw.get("resumo_chk") or {},
            "linhas_matriz": raw.get("linhas_matriz") or [],
            "res_partido": raw.get("res_partido") or {},
            "res_orador": raw.get("res_orador") or {},
        }

    if not LOCAL_MODULES_OK:
        raise RuntimeError("Snapshot não encontrado e módulos locais (db/analise) indisponíveis.")

    sessoes = db.listar("sessoes")
    falas = db.listar("falas")
    codificacoes = db.listar("codificacoes")
    triangulacoes = db.listar("triangulacoes")
    resumo_chk = analise.auditar_cadeia_e_saturacao()
    linhas_matriz, res_partido, res_orador = analise.gerar_matriz_triangulacao_cruzada()
    return {
        "modo": "sqlite_local",
        "origem": "SQLite local (db.py / analise.py)",
        "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "sessoes": sessoes,
        "falas": falas,
        "codificacoes": codificacoes,
        "triangulacoes": triangulacoes,
        "resumo_chk": resumo_chk,
        "linhas_matriz": linhas_matriz,
        "res_partido": res_partido,
        "res_orador": res_orador,
    }


def main():
    st.title("LegisData — Resultados, Autores e Matriz Cruzada")
    st.caption("Painel somente leitura para acompanhamento de orientação · Câmara Municipal de Juiz de Fora (2027)")

    if "refresh_token" not in st.session_state:
        st.session_state.refresh_token = 0

    snap_path = _localizar_snapshot()
    default_fonte = "snapshot" if (snap_path is not None and not LOCAL_MODULES_OK) else ("snapshot" if snap_path is not None else "sqlite")

    with st.sidebar:
        st.header("Fonte de dados")
        opcoes = ["snapshot", "sqlite"] if snap_path is not None else ["sqlite"]
        fonte = st.radio(
            "Origem",
            options=opcoes,
            index=opcoes.index(default_fonte) if default_fonte in opcoes else 0,
            format_func=lambda x: "Snapshot JSON (publicação)" if x == "snapshot" else "SQLite local (ao vivo)",
        )
        if st.button("Atualizar leitura", use_container_width=True):
            st.session_state.refresh_token += 1
            st.cache_data.clear()
            st.rerun()

    try:
        dados = _carregar_dados(fonte, st.session_state.refresh_token)
    except Exception as exc:
        st.error(f"Falha ao carregar dados: {exc}")
        st.stop()

    # Indicador de snapshot / frescor no topo
    if dados["modo"] == "snapshot":
        st.info(
            f"**Modo Snapshot JSON ativo** — dados congelados para orientação · "
            f"Atualizado em: **{dados['gerado_em']}** · Arquivo: `{dados['origem']}`"
        )
    else:
        st.warning(
            f"**Modo SQLite local ativo** — leitura direta da base de trabalho · "
            f"Consultado em: **{dados['gerado_em']}**"
        )

    sessoes = dados["sessoes"]
    falas = dados["falas"]
    codificacoes = dados["codificacoes"]
    triangulacoes = dados["triangulacoes"]
    resumo_chk = dados["resumo_chk"]
    linhas_matriz = dados["linhas_matriz"]
    res_partido = dados["res_partido"]
    res_orador = dados["res_orador"]
    achados_autores = _agrupar_achados_autores(codificacoes, falas)

    # Contagem de resultados de triangulação
    cont_res = {"convergencia": 0, "tensao": 0, "indeterminacao": 0, "silencio": 0}
    for t in triangulacoes:
        r = (t.get("resultado") or "").strip().lower()
        if r in cont_res:
            cont_res[r] += 1

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Sessões / Falas", f"{len(sessoes)} / {len(falas)}")
    k2.metric("Convergência", cont_res["convergencia"])
    k3.metric("Tensão", cont_res["tensao"])
    k4.metric("Indeterminação", cont_res["indeterminacao"])
    k5.metric("Silêncio", cont_res["silencio"])

    aba_res, aba_autores, aba_matriz, aba_falas = st.tabs(
        ["Resultados", "Achados por Autor", "Matriz Cruzada", "Falas & ABNT"]
    )

    # ------------------------------------------------------------------
    # ABA 1: RESULTADOS
    # ------------------------------------------------------------------
    with aba_res:
        st.subheader("Síntese de resultados da triangulação")
        c_pronta, c_tri, c_bc = st.columns(3)
        c_pronta.metric("Prontas p/ redação", f"{resumo_chk.get('falas_prontas_redacao', 0)}/{resumo_chk.get('falas_total', 0)}")
        c_tri.metric("Trianguladas", f"{resumo_chk.get('falas_trianguladas', 0)}/{resumo_chk.get('falas_total', 0)}")
        c_bc.metric("Casos de atenção (B/C)", resumo_chk.get("casos_b_ou_c", 0))

        md_geral = _matriz_para_markdown(linhas_matriz, res_partido, res_orador, achados_autores, dados["gerado_em"])
        st.download_button(
            "Baixar Síntese Completa (.md)",
            data=md_geral.encode("utf-8"),
            file_name=f"sintese_orientacao_{datetime.now().strftime('%Y%m%d_%H%M')}.md",
            mime="text/markdown",
        )

        st.markdown("**Justificativas e registros de triangulação**")
        st.dataframe(triangulacoes, use_container_width=True, hide_index=True)

        pendencias = resumo_chk.get("pendencias") or []
        if pendencias:
            with st.expander(f"Pendências de cadeia ({len(pendencias)})", expanded=False):
                st.dataframe(
                    [{"fala_id": fid, "pendencias": pend} for fid, pend in pendencias],
                    use_container_width=True,
                    hide_index=True,
                )

    # ------------------------------------------------------------------
    # ABA 2: ACHADOS POR AUTOR
    # ------------------------------------------------------------------
    with aba_autores:
        st.subheader("O que foi encontrado na metodologia de cada autor")
        sub_tabs = st.tabs(["Thompson", "Fairclough", "Perelman"])

        for sub_tab, autor in zip(sub_tabs, ["Thompson", "Fairclough", "Perelman"]):
            with sub_tab:
                info = achados_autores[autor]
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Total de códigos", info["total"])
                m2.metric("Confiança A", info["por_confianca"]["A"])
                m3.metric("Confiança B", info["por_confianca"]["B"])
                m4.metric("Confiança C", info["por_confianca"]["C"])

                col_mod, col_est = st.columns(2)
                with col_mod:
                    st.markdown("**Modos / recursos mais frequentes**")
                    mod_rows = [{"modo_ou_recurso": k, "ocorrencias": v} for k, v in sorted(info["modos"].items(), key=lambda x: -x[1])]
                    st.dataframe(mod_rows, use_container_width=True, hide_index=True)
                with col_est:
                    st.markdown("**Estratégias / técnicas mais frequentes**")
                    est_rows = [{"estrategia": k, "ocorrencias": v} for k, v in sorted(info["estrategias"].items(), key=lambda x: -x[1])]
                    st.dataframe(est_rows, use_container_width=True, hide_index=True)

                st.markdown("**Evidências e alternativas interpretativas**")
                st.dataframe(info["registros"], use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------
    # ABA 3: MATRIZ CRUZADA
    # ------------------------------------------------------------------
    with aba_matriz:
        st.subheader("Matriz de triangulação cruzada (Falas × Autores × Resultado)")
        mc1, mc2, mc3 = st.columns([1.5, 1.5, 2])
        partidos_opts = ["todos"] + sorted({r.get("partido", "") for r in linhas_matriz if r.get("partido")})
        res_opts = ["todos", "convergencia", "tensao", "indeterminacao", "silencio", "sem_triangulacao"]

        with mc1:
            sel_part = st.selectbox("Partido", partidos_opts, key="mat_part")
        with mc2:
            sel_res = st.selectbox("Resultado", res_opts, key="mat_res")
        with mc3:
            busca_mat = st.text_input("Filtrar por fala_id ou orador", key="mat_busca").strip().lower()

        matriz_filtrada = [
            r for r in linhas_matriz
            if (sel_part == "todos" or (r.get("partido") or "").upper() == sel_part.upper())
            and (sel_res == "todos" or (r.get("resultado") or "").lower() == sel_res.lower())
            and (
                not busca_mat
                or busca_mat in (r.get("fala_id") or "").lower()
                or busca_mat in (r.get("orador") or "").lower()
            )
        ]

        cols_mat = [
            "fala_id", "sessao_id", "orador", "partido",
            "thompson", "fairclough", "perelman", "resultado", "proposicao_ref",
        ]
        md_mat = _matriz_para_markdown(matriz_filtrada, res_partido, res_orador, achados_autores, dados["gerado_em"])

        d1, d2 = st.columns(2)
        with d1:
            st.download_button(
                "Baixar Matriz (.md)",
                data=md_mat.encode("utf-8"),
                file_name=f"matriz_cruzada_{datetime.now().strftime('%Y%m%d_%H%M')}.md",
                mime="text/markdown",
                use_container_width=True,
            )
        with d2:
            st.download_button(
                "Baixar Matriz (.csv)",
                data=_para_csv(matriz_filtrada, cols_mat),
                file_name=f"matriz_cruzada_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                mime="text/csv",
                use_container_width=True,
            )

        p_col, v_col = st.columns(2)
        with p_col:
            st.markdown("**Resumo por partido**")
            st.dataframe(_resumo_para_linhas(res_partido, "partido"), use_container_width=True, hide_index=True)
        with v_col:
            st.markdown("**Resumo por vereador**")
            st.dataframe(_resumo_para_linhas(res_orador, "vereador"), use_container_width=True, hide_index=True)

        st.markdown("**Cruzamento detalhado por fala**")
        st.dataframe(matriz_filtrada, use_container_width=True, hide_index=True)

    # ------------------------------------------------------------------
    # ABA 4: FALAS, CODIFICAÇÕES POR FALA & ABNT
    # ------------------------------------------------------------------
    with aba_falas:
        st.subheader("Inspeção por fala, codificações e citação ABNT")
        if not falas:
            st.info("Nenhuma fala disponível na fonte atual.")
        else:
            mapa_falas = {f"{fl.get('id')} — {fl.get('orador', '')} ({fl.get('partido', '')})": fl for fl in falas}
            rotulo_sel = st.selectbox("Selecione uma fala", list(mapa_falas.keys()))
            fala_sel = mapa_falas[rotulo_sel]
            fid_sel = str(fala_sel.get("id") or "").strip()

            cit_abnt = _montar_citacao_abnt(fala_sel)
            st.markdown("**Citação ABNT pronta**")
            st.code(cit_abnt, language="text")

            if fala_sel.get("url_com_tempo"):
                st.markdown(f"[Abrir vídeo no timestamp]({fala_sel['url_com_tempo']})")

            c_lit, c_limpo = st.columns(2)
            with c_lit:
                st.markdown("**Trecho literal**")
                st.text_area("fala_lit", value=fala_sel.get("trecho_literal") or "", height=130, disabled=True, label_visibility="collapsed")
            with c_limpo:
                st.markdown("**Trecho limpo**")
                st.text_area("fala_limpo", value=fala_sel.get("trecho_limpo") or "", height=130, disabled=True, label_visibility="collapsed")

            st.markdown("**Codificações associadas a esta fala**")
            cods_fala = [c for c in codificacoes if str(c.get("fala_id") or "").strip() == fid_sel]
            if cods_fala:
                st.dataframe(cods_fala, use_container_width=True, hide_index=True)
            else:
                st.caption("Nenhuma codificação registrada para esta fala.")


if __name__ == "__main__":
    main()