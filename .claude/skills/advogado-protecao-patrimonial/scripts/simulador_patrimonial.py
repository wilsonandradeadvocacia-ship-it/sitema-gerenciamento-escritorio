#!/usr/bin/env python3
"""Simulador de cenários de planejamento patrimonial e sucessório.

Compara, com premissas editáveis:
  A) Inventário (nada fazer): ITCMD causa mortis + honorários + custas/emolumentos;
  B) Doação direta dos imóveis com reserva de usufruto;
  C) Holding: integralização dos imóveis + doação de quotas com reserva de usufruto;
e a tributação anual dos aluguéis na pessoa física (carnê-leão) x holding no lucro
presumido (com IR sobre dividendos da Lei 15.270/2025, de forma simplificada).

Uso:
  python3 simulador_patrimonial.py --exemplo > caso.json
  python3 simulador_patrimonial.py caso.json

Todos os resultados são ESTIMATIVAS. Ajuste as premissas à lei estadual do ITCMD,
à lei municipal do ITBI, à tabela de emolumentos e à tabela de honorários.
Não considera CBS/IBS (a partir de 2027), correção monetária nem crescimento de aluguel.
"""

import json
import sys

EXEMPLO = {
    "cliente": "Exemplo — casal com 3 filhos, comunhão parcial",
    "numero_herdeiros": 3,
    "imoveis": [
        {"descricao": "Residência", "valor_mercado": 1_800_000, "valor_declarado_ir": 600_000,
         "aluguel_mensal": 0, "aliquota_itbi": 0.03, "levar_para_holding": False},
        {"descricao": "Sala comercial A", "valor_mercado": 900_000, "valor_declarado_ir": 350_000,
         "aluguel_mensal": 6_000, "aliquota_itbi": 0.03, "levar_para_holding": True},
        {"descricao": "Galpão", "valor_mercado": 2_500_000, "valor_declarado_ir": 1_100_000,
         "aluguel_mensal": 18_000, "aliquota_itbi": 0.02, "levar_para_holding": True},
        {"descricao": "Apartamento alugado", "valor_mercado": 750_000, "valor_declarado_ir": 400_000,
         "aluguel_mensal": 4_000, "aliquota_itbi": 0.03, "levar_para_holding": True},
    ],
    "outros_bens_inventariaveis": 1_200_000,
    "premissas": {
        "_nota": "Edite conforme a lei do Estado/Município e a tabela de honorários.",
        "itcmd_faixas": [
            {"ate": 500_000, "aliquota": 0.02},
            {"ate": 2_000_000, "aliquota": 0.04},
            {"ate": 5_000_000, "aliquota": 0.06},
            {"ate": None, "aliquota": 0.08}
        ],
        "itcmd_progressivo_por_herdeiro": True,
        "itcmd_base_imoveis": "valor_mercado",
        "itcmd_base_quotas_holding": "valor_mercado",
        "honorarios_inventario_pct": 0.06,
        "custas_emolumentos_inventario_pct": 0.015,
        "emolumentos_doacao_pct": 0.012,
        "itbi_imune_na_integralizacao": False,
        "emolumentos_registro_integralizacao_pct": 0.006,
        "custo_implantacao_holding": 25_000,
        "custo_anual_holding": 18_000,
        "honorarios_planejamento": 30_000,
        "outras_rendas_tributaveis_mensais_pf": 20_000,
        "renda_total_anual_pf_para_irpfm": 900_000,
        "horizonte_anos": 10
    }
}

# Tabela mensal do IRPF (a partir de 05/2025) e redução da Lei 15.270/2025 (a partir de 2026).
# CONFIRMAR valores vigentes no ano da simulação.
TABELA_IRPF_MENSAL = [
    (2_428.80, 0.0, 0.0),
    (2_826.65, 0.075, 182.16),
    (3_751.05, 0.15, 394.16),
    (4_664.68, 0.225, 675.49),
    (float("inf"), 0.275, 908.73),
]


def brl(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def irpf_mensal(renda: float) -> float:
    imposto = 0.0
    for limite, aliq, deducao in TABELA_IRPF_MENSAL:
        if renda <= limite:
            imposto = max(0.0, renda * aliq - deducao)
            break
    # Redução da Lei 15.270/2025 (confirmar): zera até R$ 5 mil; decrescente até R$ 7.350.
    if renda <= 5_000:
        reducao = imposto
    elif renda <= 7_350:
        reducao = max(0.0, 978.62 - 0.133145 * renda)
    else:
        reducao = 0.0
    return max(0.0, imposto - reducao)


def itcmd(base: float, p: dict, herdeiros: int) -> float:
    faixas = p["itcmd_faixas"]

    def progressivo(valor: float) -> float:
        total, piso = 0.0, 0.0
        for f in faixas:
            teto = f["ate"] if f["ate"] is not None else float("inf")
            if valor > piso:
                total += (min(valor, teto) - piso) * f["aliquota"]
            piso = teto
        return total

    if p.get("itcmd_progressivo_por_herdeiro", True) and herdeiros > 0:
        return progressivo(base / herdeiros) * herdeiros
    return progressivo(base)


def aliquota_irpfm(renda_anual: float) -> float:
    """Alíquota mínima da Lei 15.270/2025 (confirmar): 0 até 600 mil; linear até 10% em 1,2 mi."""
    if renda_anual <= 600_000:
        return 0.0
    if renda_anual >= 1_200_000:
        return 0.10
    return (renda_anual / 60_000 - 10) / 100


def presumido_aluguel_anual(receita_anual: float) -> float:
    base_ir = receita_anual * 0.32
    irpj = base_ir * 0.15 + max(0.0, base_ir - 240_000) * 0.10
    csll = receita_anual * 0.32 * 0.09
    pis_cofins = receita_anual * 0.0365
    return irpj + csll + pis_cofins


def simular(caso: dict) -> dict:
    p = caso["premissas"]
    n = caso["numero_herdeiros"]
    imoveis = caso["imoveis"]
    outros = caso.get("outros_bens_inventariaveis", 0)
    base_imovel = p.get("itcmd_base_imoveis", "valor_mercado")

    valor_imoveis = sum(i[base_imovel] for i in imoveis)
    monte = valor_imoveis + outros
    na_holding = [i for i in imoveis if i.get("levar_para_holding")]
    fora_holding = [i for i in imoveis if not i.get("levar_para_holding")]
    aluguel_anual = sum(i["aluguel_mensal"] for i in imoveis) * 12
    aluguel_holding_anual = sum(i["aluguel_mensal"] for i in na_holding) * 12
    anos = p.get("horizonte_anos", 10)

    # Tributação de aluguel na PF (alíquota marginal sobre as outras rendas)
    outras = p.get("outras_rendas_tributaveis_mensais_pf", 0)

    def ir_pf_aluguel_anual(aluguel_mensal: float) -> float:
        return (irpf_mensal(outras + aluguel_mensal) - irpf_mensal(outras)) * 12

    ir_pf_total = ir_pf_aluguel_anual(aluguel_anual / 12)
    ir_pf_fora_holding = ir_pf_aluguel_anual((aluguel_anual - aluguel_holding_anual) / 12)

    # A) Inventário de tudo
    itcmd_a = itcmd(monte, p, n)
    hon_a = monte * p["honorarios_inventario_pct"]
    cust_a = monte * p["custas_emolumentos_inventario_pct"]
    a_sucessao = itcmd_a + hon_a + cust_a
    a_anual = ir_pf_total

    # B) Doação direta de todos os imóveis com usufruto; resto vai a inventário
    itcmd_b_doacao = itcmd(valor_imoveis, p, n)
    emol_b = valor_imoveis * p["emolumentos_doacao_pct"]
    b_implantacao = itcmd_b_doacao + emol_b + p.get("honorarios_planejamento", 0)
    b_sucessao = (itcmd(outros, p, n) + outros * (p["honorarios_inventario_pct"]
                  + p["custas_emolumentos_inventario_pct"]))
    b_anual = ir_pf_total  # usufrutuário continua recebendo e tributando os aluguéis

    # C) Holding com os imóveis marcados; demais imóveis doados; resto a inventário
    valor_h_mercado = sum(i["valor_mercado"] for i in na_holding)
    valor_h_declarado = sum(i["valor_declarado_ir"] for i in na_holding)
    itbi = 0.0 if p.get("itbi_imune_na_integralizacao") else sum(
        i["valor_mercado"] * i["aliquota_itbi"] for i in na_holding)
    registro = valor_h_mercado * p["emolumentos_registro_integralizacao_pct"]
    base_quotas = valor_h_mercado if p.get("itcmd_base_quotas_holding") == "valor_mercado" else valor_h_declarado
    itcmd_quotas = itcmd(base_quotas, p, n)
    valor_fora = sum(i[base_imovel] for i in fora_holding)
    itcmd_fora = itcmd(valor_fora, p, n)
    emol_fora = valor_fora * p["emolumentos_doacao_pct"]
    c_implantacao = (itbi + registro + itcmd_quotas + itcmd_fora + emol_fora
                     + p.get("custo_implantacao_holding", 0) + p.get("honorarios_planejamento", 0))
    c_sucessao = b_sucessao
    tributo_pj = presumido_aluguel_anual(aluguel_holding_anual)
    lucro_distribuido = aluguel_holding_anual - tributo_pj - p.get("custo_anual_holding", 0)
    irpfm = max(0.0, lucro_distribuido) * aliquota_irpfm(p.get("renda_total_anual_pf_para_irpfm", 0))
    c_anual = tributo_pj + irpfm + p.get("custo_anual_holding", 0) + ir_pf_fora_holding

    def cenario(nome, implantacao, sucessao, anual):
        total = implantacao + sucessao + anual * anos
        return {"cenario": nome, "implantacao_agora": implantacao, "custo_na_sucessao": sucessao,
                "custo_anual_renda": anual, f"total_{anos}_anos": total}

    res = [
        cenario("A — Inventário (nada fazer)", 0.0, a_sucessao, a_anual),
        cenario("B — Doação direta c/ usufruto", b_implantacao, b_sucessao, b_anual),
        cenario("C — Holding + doação de quotas", c_implantacao, c_sucessao, c_anual),
    ]
    detalhes = {
        "monte_considerado": monte,
        "itcmd_inventario": itcmd_a, "honorarios_inventario": hon_a, "custas_inventario": cust_a,
        "itbi_integralizacao": itbi, "registro_integralizacao": registro,
        "itcmd_doacao_quotas": itcmd_quotas, "base_quotas": base_quotas,
        "ir_pf_aluguel_anual": ir_pf_total, "tributo_pj_aluguel_anual": tributo_pj,
        "irpfm_dividendos_anual_estimado": irpfm,
        "carga_pj_sobre_receita": (tributo_pj / aluguel_holding_anual) if aluguel_holding_anual else 0.0,
    }
    return {"horizonte_anos": anos, "cenarios": res, "detalhes": detalhes}


def imprimir(caso: dict, r: dict) -> None:
    anos = r["horizonte_anos"]
    print(f"\nSIMULAÇÃO PATRIMONIAL — {caso.get('cliente', '')}")
    print("(estimativa; premissas no arquivo de entrada)\n")
    cab = f"{'Cenário':34} {'Implantação':>16} {'Na sucessão':>16} {'Anual (renda)':>16} {'Total ' + str(anos) + ' anos':>18}"
    print(cab)
    print("-" * len(cab))
    base_total = r["cenarios"][0][f"total_{anos}_anos"]
    for c in r["cenarios"]:
        print(f"{c['cenario']:34} {brl(c['implantacao_agora']):>16} {brl(c['custo_na_sucessao']):>16} "
              f"{brl(c['custo_anual_renda']):>16} {brl(c[f'total_{anos}_anos']):>18}")
    print("\nEconomia vs. A no horizonte:")
    for c in r["cenarios"][1:]:
        print(f"  {c['cenario']}: {brl(base_total - c[f'total_{anos}_anos'])}")
    print("\nDetalhes:")
    for k, v in r["detalhes"].items():
        print(f"  {k}: {f'{v:.2%}' if k.startswith('carga') else brl(v)}")
    print("\nNão incluídos: CBS/IBS (2027+), ganho de capital em vendas futuras, correção e "
          "crescimento de aluguéis, valor do dinheiro no tempo. Confirme alíquotas na lei local.")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--exemplo":
        print(json.dumps(EXEMPLO, ensure_ascii=False, indent=2))
        return
    caso = EXEMPLO
    if len(sys.argv) > 1:
        with open(sys.argv[1], encoding="utf-8") as f:
            caso = json.load(f)
    resultado = simular(caso)
    if "--json" in sys.argv:
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
    else:
        imprimir(caso, resultado)


if __name__ == "__main__":
    main()
