#!/usr/bin/env python3
"""Gera um .docx no timbrado do escritório a partir de um texto em Markdown simples.

Uso:
  python3 gerar_docx_timbrado.py entrada.md saida.docx [--timbrado caminho.docx] [--fonte "Century Gothic"]

Markdown aceito: títulos (#, ##, ###), parágrafos, **negrito**, *itálico*, listas com "-" ou "1.",
tabelas no formato | a | b |, citações ("> ") e linhas "---" (ignoradas).
O timbrado (imagem de página inteira no cabeçalho, margens e tamanho A4) é preservado do modelo.
"""

import argparse
import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

AQUI = Path(__file__).resolve().parent
TIMBRADO_PADRAO = AQUI.parent / "assets" / "timbrado" / "timbrado-wilson-andrade.docx"
DOURADO = RGBColor(0xB2, 0x8E, 0x5A)
GRAFITE = RGBColor(0x26, 0x26, 0x26)
# Distância mínima do topo para o texto não sobrepor o logo do timbrado.
TOPO_SEGURO_CM = 4.6


def preparar(timbrado: Path, fonte: str) -> Document:
    doc = Document(str(timbrado))
    body = doc.element.body
    for el in list(body):
        if el.tag != qn("w:sectPr"):
            body.remove(el)
    for sec in doc.sections:
        sec.top_margin = Cm(TOPO_SEGURO_CM)
    normal = doc.styles["Normal"]
    normal.font.name = fonte
    normal.font.size = Pt(11)
    normal.font.color.rgb = GRAFITE
    rpr = normal.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    for att in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(att), fonte)
    for att in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
        rfonts.attrib.pop(qn(att), None)
    lang = rpr.find(qn("w:lang"))
    if lang is not None:
        lang.set(qn("w:val"), "pt-BR")
    pf = normal.paragraph_format
    pf.space_after = Pt(6)
    pf.line_spacing = 1.3
    return doc


def runs(par, texto: str, negrito=False, cor=None, tamanho=None):
    partes = re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", texto)
    for p in partes:
        if not p:
            continue
        b = negrito
        i = False
        if p.startswith("**") and p.endswith("**"):
            p, b = p[2:-2], True
        elif p.startswith("*") and p.endswith("*") and len(p) > 1:
            p, i = p[1:-1], True
        r = par.add_run(p)
        r.bold = b
        r.italic = i
        if cor is not None:
            r.font.color.rgb = cor
        if tamanho:
            r.font.size = Pt(tamanho)


def borda_inferior(par):
    ppr = par._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bot = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "2"), ("w:color", "B28E5A")):
        bot.set(qn(k), v)
    bdr.append(bot)
    ppr.append(bdr)


def titulo(doc, texto, nivel):
    p = doc.add_paragraph()
    p.paragraph_format.keep_with_next = True
    if nivel == 1:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(12)
        runs(p, texto.upper(), negrito=True, cor=DOURADO, tamanho=13)
    elif nivel == 2:
        p.paragraph_format.space_before = Pt(12)
        runs(p, texto, negrito=True, cor=DOURADO, tamanho=12)
        borda_inferior(p)
    else:
        p.paragraph_format.space_before = Pt(8)
        runs(p, texto, negrito=True, tamanho=11)


def sombrear(celula, hexcor):
    tcpr = celula._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hexcor)
    tcpr.append(shd)


def bordas_tabela(tabela):
    tblpr = tabela._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{lado}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:color"), "C9B28F")
        b.append(e)
    tblpr.append(b)


def tabela(doc, linhas):
    dados = []
    for l in linhas:
        if re.fullmatch(r"\|?[\s:\-|]+\|?", l.strip()):
            continue
        dados.append([c.strip() for c in l.strip().strip("|").split("|")])
    if not dados:
        return
    ncol = max(len(r) for r in dados)
    t = doc.add_table(rows=len(dados), cols=ncol)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    bordas_tabela(t)
    for i, r in enumerate(dados):
        for j in range(ncol):
            cel = t.cell(i, j)
            par = cel.paragraphs[0]
            par.paragraph_format.space_after = Pt(2)
            par.paragraph_format.line_spacing = 1.0
            runs(par, r[j] if j < len(r) else "", negrito=(i == 0), tamanho=9.5)
            if i == 0:
                sombrear(cel, "F3ECE1")
    doc.add_paragraph()


def converter(md: str, doc: Document):
    linhas = md.splitlines()
    i = 0
    paragrafo = []

    def descarregar():
        if paragrafo:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            runs(p, " ".join(s.strip() for s in paragrafo))
            paragrafo.clear()

    while i < len(linhas):
        l = linhas[i]
        s = l.strip()
        if not s:
            descarregar()
        elif s.startswith("|"):
            descarregar()
            bloco = []
            while i < len(linhas) and linhas[i].strip().startswith("|"):
                bloco.append(linhas[i])
                i += 1
            tabela(doc, bloco)
            continue
        elif m := re.match(r"^(#{1,6})\s+(.*)", s):
            descarregar()
            titulo(doc, m.group(2), min(len(m.group(1)), 3))
        elif re.fullmatch(r"-{3,}|\*{3,}", s):
            descarregar()
        elif m := re.match(r"^[-*]\s+(?:\[[ x]\]\s+)?(.*)", s):
            descarregar()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.8)
            p.paragraph_format.first_line_indent = Cm(-0.4)
            p.paragraph_format.space_after = Pt(3)
            runs(p, "•  ")
            runs(p, m.group(1))
        elif m := re.match(r"^(\d+)[.)]\s+(.*)", s):
            descarregar()
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.left_indent = Cm(0.8)
            p.paragraph_format.first_line_indent = Cm(-0.6)
            p.paragraph_format.space_after = Pt(3)
            runs(p, f"{m.group(1)}.  ")
            runs(p, m.group(2))
        elif s.startswith(">"):
            descarregar()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(2)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            runs(p, s.lstrip("> "), tamanho=10)
            for r in p.runs:
                r.italic = True
        else:
            # Linha iniciada por rótulo em negrito/itálico ("**Cliente:**", "*Risco:*") abre novo parágrafo.
            if s.startswith("*"):
                descarregar()
            paragrafo.append(s)
        i += 1
    descarregar()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("entrada")
    ap.add_argument("saida")
    ap.add_argument("--timbrado", default=str(TIMBRADO_PADRAO))
    ap.add_argument("--fonte", default="Century Gothic")
    a = ap.parse_args()
    doc = preparar(Path(a.timbrado), a.fonte)
    converter(Path(a.entrada).read_text(encoding="utf-8"), doc)
    doc.save(a.saida)
    print(f"Gerado: {a.saida}")


if __name__ == "__main__":
    main()
