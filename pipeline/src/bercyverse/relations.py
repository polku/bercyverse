"""Étape 4 : relations financières. Programme (financeur) -> organisme, sans double comptage.

Règles :
- une ligne par (programme financeur, organisme, nature) ; les lignes « Total » ne sont jamais des flux ;
- le programme financeur est celui de la section du PAP où figure le tableau (page-séparateur) ;
- chaque montant renvoie aux faits sources ; une valeur manquante reste NULL ;
- contrôle : la somme des flux d'un tableau doit retomber sur ses lignes « Total ».
"""

import re
from dataclasses import dataclass, field

import psycopg

from .resolve_credits import COLS, nat_key, tables

_HEAD = re.compile(r"^\s*PROGRAMME\s+(\d{3})\s*:\s*(.+?)\s*$", re.I | re.S)


def build_programmes(conn: psycopg.Connection) -> int:
    """Sections de programme : pages-séparateurs dont le texte se réduit à « PROGRAMME NNN : titre »."""
    n = 0
    with conn.transaction():
        for doc_id, title in conn.execute("select id, title from documents where doc_type='PAP'").fetchall():
            toc = " ".join(t for (t,) in conn.execute(
                "select text from pages where document_id=%s and page_no<=8 order by page_no", (doc_id,)))
            m = re.search(r"MISSION\s*:\s*(.+?)\s+\d+\s+(?:Présentation|Récapitulation)", re.sub(r"\s+", " ", toc))
            mission = m.group(1).strip() if m else None
            for page_no, text in conn.execute(
                    "select page_no, text from pages where document_id=%s and page_no>8 order by page_no", (doc_id,)):
                flat = re.sub(r"\s+", " ", text).strip()
                if len(flat) > 260:
                    continue
                h = _HEAD.match(flat)
                if not h:
                    continue
                conn.execute(
                    """insert into programmes (code, title, mission, document_id, start_page)
                       values (%s,%s,%s,%s,%s)
                       on conflict (code) do update set title=excluded.title, mission=excluded.mission,
                           document_id=excluded.document_id, start_page=excluded.start_page""",
                    (int(h.group(1)), h.group(2), mission, doc_id, page_no))
                n += 1
    return n


def funder(conn: psycopg.Connection, doc_id: int, page_no: int) -> int | None:
    row = conn.execute(
        """select code from programmes where document_id=%s and start_page<=%s
           order by start_page desc limit 1""", (doc_id, page_no)).fetchone()
    return row[0] if row else None


@dataclass
class Result:
    flows: int = 0
    skipped_no_funder: list = field(default_factory=list)
    collisions: list = field(default_factory=list)
    recon_ok: int = 0
    recon_partial: list = field(default_factory=list)
    recon_bad: list = field(default_factory=list)


def build_flows(conn: psycopg.Connection) -> Result:
    res = Result()
    rows = conn.execute(
        """select document_id, page_no, organisme_id, nature, programme_code,
                  max(value) filter (where metric='credits_ae' and period='LFI 2025'),
                  max(value) filter (where metric='credits_cp' and period='LFI 2025'),
                  max(value) filter (where metric='credits_ae' and period='PLF 2026'),
                  max(value) filter (where metric='credits_cp' and period='PLF 2026'),
                  array_agg(id order by id)
           from faits_operateurs where metric like 'credits%%'
           group by document_id, page_no, organisme_id, nature, programme_code, operateur""").fetchall()
    with conn.transaction():
        conn.execute("delete from flux_financiers")
        for doc, pg, org, nature, chef, a25, c25, a26, c26, ids in rows:
            if org is None:
                res.skipped_no_funder.append((doc, pg, f"organisme non rattaché : {nature}"))
                continue
            prog = funder(conn, doc, pg)
            if prog is None:
                res.skipped_no_funder.append((doc, pg, nature))
                continue
            try:
                with conn.transaction():
                    conn.execute(
                        """insert into flux_financiers (programme_code, organisme_id, nature, chef_de_file,
                               ae_lfi_2025, cp_lfi_2025, ae_plf_2026, cp_plf_2026, document_id, page_no, fact_ids)
                           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (prog, org, nature, chef, a25, c25, a26, c26, doc, pg, ids))
                res.flows += 1
            except psycopg.errors.UniqueViolation:
                res.collisions.append((doc, pg, org, nature, prog))
    return res


def reconcile(conn: psycopg.Connection, res: Result) -> None:
    """Somme des faits d'un tableau par nature = ligne « Total des … » du document (équation exacte)."""
    for (doc_id,) in conn.execute("select id from documents where doc_type='PAP' order by id").fetchall():
        for lines in tables(conn, doc_id):
            if not lines:
                continue  # tableau sans ligne numérique (vide dans le document)
            pages = sorted({l.page_no for l in lines})
            tot_nat = {l.key: l for l in lines if l.kind == "total_nature" and l.cands}
            tot_all = next((l for l in lines if l.kind == "total_all" and l.cands), None)
            facts = conn.execute(
                """select nature, metric, period, value from faits_operateurs
                   where document_id=%s and page_no = any(%s) and metric like 'credits%%'""",
                (doc_id, pages)).fetchall()
            sums: dict[str, list[int]] = {}
            grand = [0, 0, 0, 0]
            for nature, metric, period, value in facts:
                i = COLS.index((metric, period))
                sums.setdefault(nat_key(nature), [0, 0, 0, 0])[i] += int(value)
                grand[i] += int(value)
            tag = f"doc{doc_id} p{pages[0]}"
            bad, partial = [], []
            for k, t in tot_nat.items():
                got = tuple(sums.get(k, [0, 0, 0, 0]))
                if got in set(t.cands):
                    continue
                # la somme est incomplète si elle est inférieure au total partout : lignes absentes
                (partial if all(g <= max(c[i] for c in t.cands) for i, g in enumerate(got)) else bad).append(k)
            if tot_all is not None and tuple(grand) not in set(tot_all.cands):
                partial.append("total")
            if bad:
                res.recon_bad.append((tag, bad))
            elif partial:
                res.recon_partial.append((tag, partial))
            elif tot_nat or tot_all is not None:
                res.recon_ok += 1
