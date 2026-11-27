"""Récupération des lignes de crédits ambiguës par contraintes de somme.

Dans les tableaux « Récapitulation des crédits alloués par le programme aux opérateurs », les cellules
vides disparaissent du texte et des nombres de 3 chiffres collés se découpent de plusieurs façons.
Mais le tableau est arithmétiquement contraint :
  (A) somme des natures d'un opérateur = ligne de l'opérateur ;
  (B) somme des lignes d'opérateurs = ligne « Total » ;
  (C) somme d'une nature sur les opérateurs = « Total des <nature> ».
Une découpe n'est retenue que si, parmi toutes les combinaisons possibles, UNE SEULE satisfait
exactement toutes les équations sur les 4 colonnes. Sinon on ne retient rien (jamais de devinette).
"""

import re
from dataclasses import dataclass, field
from itertools import product

import psycopg

from .extract_validate import _segmentations, norm

COLS = [("credits_ae", "LFI 2025"), ("credits_cp", "LFI 2025"),
        ("credits_ae", "PLF 2026"), ("credits_cp", "PLF 2026")]
_BOILER = re.compile(
    r"^(PLF\s*[–-]\s*PAP|Récapitulation des crédits|RECAPITULATION DES CREDITS|Opérateur financé|"
    r"Nature de la dépense|Autorisations|d.engagement|Crédits\s*$|de paiement|Crédits\s+de paiement|"
    r"LFI 2025|\(1\))", re.I)
_CODE = re.compile(r"\(P(\d+)\)")
# Marqueurs de début de tableau : l'en-tête est parfois absent du texte extrait (coupé par la mise en page),
# la ligne « Opérateur financé (Programme chef de file) » est alors le seul repère.
_HEAD_A = re.compile(r"RECAPITULATION DES CREDITS ALLOUES", re.I)
_HEAD_B = re.compile(r"Op[ée]rateur financ[ée]\s*\(Programme chef de file\)", re.I)
MAX_STATES = 300_000


@dataclass
class Line:
    page_no: int
    kind: str                     # header | nature | total_all | total_nature
    label: str
    excerpt: str                  # ligne(s) source telles qu'écrites dans la page
    cands: list[tuple[int, ...]]
    code: int | None = None
    key: str | None = None        # clé de nature normalisée (nature et total_nature)
    solved: tuple[int, ...] | None = None
    method: str | None = None


@dataclass
class Block:
    header: Line
    natures: list[Line] = field(default_factory=list)
    combos: list | None = None


def nat_key(label: str) -> str:
    low = re.sub(r"^total( des)?\s+", "", label.lower().strip())
    return re.sub(r"s\b", "", low)


def parse_lines(page_no: int, text: str, started: bool) -> tuple[list[Line], bool, bool]:
    """Lignes numériques du tableau de crédits d'une page. Renvoie (lignes, tableau_commencé, fini)."""
    out: list[Line] = []
    pending: list[str] = []
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln:
            continue
        if re.search(r"CONSOLIDATION DES EMPLOIS", ln, re.I):
            return out, started, True
        if _HEAD_A.search(ln) or _HEAD_B.search(ln):
            started = True
            pending = []
            continue
        if not started:
            continue
        if _BOILER.match(ln):
            pending = []
            continue
        toks = ln.split()
        run = 0
        for t in reversed(toks):
            if not t.isdigit():
                break
            run += 1
        if run < 4:
            pending.append(ln)
            continue
        label_part = " ".join(toks[: len(toks) - run])
        label = " ".join(pending + ([label_part] if label_part else [])).strip()
        excerpt = "\n".join(pending + [ln])
        pending = []
        cands = [tuple(c) for c in _segmentations(toks[len(toks) - run:], 4)]
        low = label.lower()
        if low.startswith("total"):
            kind = "total_all" if low.strip() == "total" else "total_nature"
            out.append(Line(page_no, kind, label, excerpt, cands, key=nat_key(label)))
        elif _CODE.search(label):
            out.append(Line(page_no, "header", label, excerpt, cands,
                            code=int(_CODE.findall(label)[-1])))
        else:
            out.append(Line(page_no, "nature", label, excerpt, cands, key=nat_key(label)))
    return out, started, False


def _add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def solve(lines: list[Line]) -> str:
    """Renseigne `solved`/`method` sur les lignes d'opérateurs et de natures. Renvoie un diagnostic."""
    blocks: list[Block] = []
    for ln in lines:
        if ln.kind == "header":
            blocks.append(Block(ln))
        elif ln.kind == "nature":
            if not blocks:
                return "orphelin"  # suite d'un tableau dont l'en-tête est sur une page non vue
            blocks[-1].natures.append(ln)
    if not blocks:
        return "vide"
    # (A) contraintes locales par opérateur
    broken = False
    for b in blocks:
        members = [b.header, *b.natures]
        if any(not m.cands for m in members):
            b.combos = None
            broken = True
            continue
        combos = []
        for h in b.header.cands:
            for choice in product(*[n.cands for n in b.natures]):
                tot = (0, 0, 0, 0)
                for c in choice:
                    tot = _add(tot, c)
                if (not b.natures) or tot == h:
                    combos.append((h, choice))
        if not combos:
            return "incohérent"  # l'arithmétique locale ne se vérifie pas : on n'ose rien
        b.combos = combos
    # (B)+(C) contraintes de page, seulement si tout est lisible et les totaux présents
    total_all = next((l for l in lines if l.kind == "total_all"), None)
    total_nat = {l.key: l for l in lines if l.kind == "total_nature"}
    diag = "locale"
    if (not broken and total_all is not None and total_all.cands
            and all(t.cands for t in total_nat.values())):
        verdict, winner = _page_level(blocks, total_all, total_nat)
        if verdict == "ok":
            for b, ci in zip(blocks, winner):
                h, choice = b.combos[ci]
                b.header.solved, b.header.method = h, "contrainte_somme"
                for n, c in zip(b.natures, choice):
                    n.solved, n.method = c, "contrainte_somme"
            return "somme"
        if verdict == "aucune":
            return "aucune"  # les totaux contredisent toute lecture : tableau mal lu, on ne retient rien
        diag = verdict
    # repli : valeurs identiques dans toutes les combinaisons locales de l'opérateur
    for b in blocks:
        if not b.combos:
            continue
        for i, n in enumerate(b.natures):
            vals = {choice[i] for _, choice in b.combos}
            if len(vals) == 1:
                n.solved, n.method = next(iter(vals)), "contrainte_locale"
        hv = {h for h, _ in b.combos}
        if len(hv) == 1:
            b.header.solved, b.header.method = next(iter(hv)), "contrainte_locale"
    return diag


def _vsum(a, b):
    return tuple(_add(x, y) for x, y in zip(a, b))


def _page_level(blocks: list[Block], total_all: Line, total_nat: dict[str, Line], drop: str | None = None):
    """Cherche l'UNIQUE affectation de découpes qui satisfait (B) et (C). Recherche par les deux bouts.
    `drop` : équation écartée (« __total__ » ou une clé de nature), pour les tableaux dont le document est
    lui-même incohérent (arrondi). Renvoie ("ok", [indice par bloc]) | ("ambigu"|"aucune"|"trop gros", None)."""
    keys = sorted({n.key for b in blocks for n in b.natures if n.key in total_nat and n.key != drop})
    use_total = drop != "__total__"
    ncomp = (1 if use_total else 0) + len(keys)
    zero = tuple((0, 0, 0, 0) for _ in range(ncomp))

    def contrib(b: Block, ci: int):
        h, choice = b.combos[ci]
        parts = [(0, 0, 0, 0)] * ncomp
        off = 0
        if use_total:
            parts[0] = h
            off = 1
        for n, c in zip(b.natures, choice):
            if n.key in keys:
                i = off + keys.index(n.key)
                parts[i] = _add(parts[i], c)
        return tuple(parts)

    const = zero
    amb: list[tuple[int, dict]] = []
    fixed: dict[int, int] = {}
    for bi, b in enumerate(blocks):
        table: dict = {}
        for ci in range(len(b.combos)):
            v = contrib(b, ci)
            e = table.get(v)
            if e is None:
                table[v] = [1, ci]
            else:
                e[0] = min(2, e[0] + 1)
        if len(table) == 1 and next(iter(table.values()))[0] == 1:
            const = _vsum(const, next(iter(table)))
            fixed[bi] = next(iter(table.values()))[1]
        else:
            amb.append((bi, table))

    amb.sort(key=lambda x: -len(x[1]))
    g1: list = []
    g2: list = []
    p1 = p2 = 1
    for item in amb:
        if p1 <= p2:
            g1.append(item)
            p1 *= len(item[1])
        else:
            g2.append(item)
            p2 *= len(item[1])

    def enum(group, start):
        states = {start: [1, []]}
        for bi, table in group:
            nxt: dict = {}
            for st_, (cnt, wit) in states.items():
                for v, (c, ci) in table.items():
                    k2 = _vsum(st_, v)
                    e = nxt.get(k2)
                    if e is None:
                        nxt[k2] = [min(2, cnt * c), wit + [(bi, ci)]]
                    else:
                        e[0] = min(2, e[0] + cnt * c)
            states = nxt
            if len(states) > MAX_STATES:
                return None
        return states

    left = enum(g1, const)
    right = enum(g2, zero)
    if left is None or right is None:
        return "trop gros", None
    ta = list(dict.fromkeys(total_all.cands)) if use_total else []
    tn = [list(dict.fromkeys(total_nat[k].cands)) for k in keys]
    n_targets = (len(ta) if use_total else 1)
    for t in tn:
        n_targets *= len(t)
    if n_targets * len(right) > 40_000_000:
        return "trop gros", None
    heads = [(a,) for a in ta] if use_total else [()]
    targets = [h + rest for h in heads for rest in product(*tn)]
    ways, winner = 0, None
    for r, (cr, wr) in right.items():
        for t in targets:
            need = tuple(tuple(x - y for x, y in zip(tc, rc)) for tc, rc in zip(t, r))
            hit = left.get(need)
            if hit is None:
                continue
            ways += hit[0] * cr
            winner = hit[1] + wr
            if ways > 1:
                return "ambigu", None
    if ways != 1:
        return "aucune", None
    chosen = dict(winner)
    return "ok", [chosen[bi] if bi in chosen else fixed[bi] for bi in range(len(blocks))]


def tables(conn: psycopg.Connection, doc_id: int):
    """Tableaux de crédits d'un document : liste de listes de lignes (un tableau peut couvrir 2-3 pages)."""
    rows = conn.execute("select page_no, text from pages where document_id=%s order by page_no",
                        (doc_id,)).fetchall()
    by_page = dict(rows)
    consumed: set[int] = set()
    for pg, text in rows:
        if pg in consumed:
            continue  # suite d'un tableau déjà traité
        if not (_HEAD_A.search(text) or _HEAD_B.search(text)):
            continue
        lines, started, done = parse_lines(pg, text, False)
        nxt = pg
        while not done and not any(l.kind == "total_all" for l in lines) and nxt - pg < 3:
            nxt += 1
            if nxt not in by_page or _HEAD_A.search(by_page[nxt]):
                break
            more, started, done = parse_lines(nxt, by_page[nxt], True)
            lines += more
            consumed.add(nxt)
        yield lines


def apply_jaune(lines: list[Line], jidx: dict, org_of, known: dict) -> int:
    """Lève l'ambiguïté d'une ligne PAP encore non résolue grâce au jaune (montants sommés sur les programmes).
    Règle : parmi les lectures possibles de la ligne, une seule doit donner, avec les autres flux connus de
    l'organisme, un total égal (à l'arrondi du k€ près) à l'une des lectures de la ligne du jaune."""
    n = 0
    cur: Line | None = None
    for ln in lines:
        if ln.kind == "header":
            cur = ln
            continue
        if ln.kind != "nature" or ln.solved is not None or not ln.cands or cur is None:
            continue
        oid = org_of(re.sub(r"\s*\(P\d+\)\s*", " ", cur.label).strip())
        j = jidx.get((oid, ln.key)) if oid else None
        if not j:
            continue
        others = known.get((oid, ln.key), (0, 0, 0, 0))
        if others is None:
            continue
        ok = [c for c in ln.cands
              if any(all(abs(round((others[i] + c[i]) / 1000) - jc[i]) <= 1 for i in range(4))
                     for cands in j for jc in cands)]
        if len(ok) == 1:
            ln.solved, ln.method = ok[0], "contrainte_jaune"
            n += 1
    return n


@dataclass
class Stats:
    tables: int = 0
    diag: dict = field(default_factory=dict)
    lines_solved: int = 0
    consistent: int = 0
    conflicts: list = field(default_factory=list)
    new_facts: list = field(default_factory=list)
    jaune: int = 0


def run(conn: psycopg.Connection, load: bool = False) -> Stats:
    st = Stats()
    docs = [r[0] for r in conn.execute(
        "select id from documents where doc_type='PAP' order by id").fetchall()]
    # appui du jaune (facultatif) : montants par opérateur et nature, et flux déjà connus
    jidx, org_of, known = {}, (lambda n: None), {}
    jd = conn.execute("select id from documents where doc_type='JAUNE'").fetchone()
    if jd:
        from .jaune_check import index
        from .referentiel import _entities, key as nkey, match
        from .remunerations import known_names

        jidx, names, ents = index(conn, jd[0]), known_names(conn), _entities(conn)

        def org_of(n):  # noqa: F811
            oid = names.get(nkey(n))
            if oid is None:
                e, method, _ = match(n, ents)
                oid = e.id if e is not None and method in ("exact", "nom", "sigle+nom") else None
            return oid

        acc: dict = {}
        for oid, nat, a25, c25, a26, c26 in conn.execute(
                "select organisme_id, nature, ae_lfi_2025, cp_lfi_2025, ae_plf_2026, cp_plf_2026 from flux_financiers"):
            k = (oid, nat_key(re.sub(r"\s*\(titre.*\)", "", nat)))
            vals = (a25, c25, a26, c26)
            if any(v is None for v in vals) or acc.get(k, 0) is None:
                acc[k] = None
            else:
                prev = acc.get(k, (0, 0, 0, 0))
                acc[k] = tuple(float(p) + float(v) for p, v in zip(prev, vals))
        known = acc
    for doc_id in docs:
        existing: dict[tuple[int, str], list] = {}
        for pg, ex, metric, period, val, op in conn.execute(
                """select page_no, excerpt, metric, period, value, operateur from faits_operateurs
                   where document_id=%s and metric like 'credits%%'""", (doc_id,)):
            existing.setdefault((pg, norm(ex)), []).append((metric, period, int(val), op))
        for lines in tables(conn, doc_id):
            st.tables += 1
            diag = solve(lines)
            st.diag[diag] = st.diag.get(diag, 0) + 1
            if jidx:
                st.jaune += apply_jaune(lines, jidx, org_of, known)
            # nature -> opérateur (en-tête précédent), pour nommer les faits
            cur = None
            counts: dict[tuple[int, str], int] = {}
            for ln in lines:
                if ln.kind == "nature":
                    counts[(ln.page_no, norm(ln.excerpt))] = counts.get((ln.page_no, norm(ln.excerpt)), 0) + 1
            for ln in lines:
                if ln.kind == "header":
                    cur = ln
                    continue
                if ln.kind != "nature" or ln.solved is None or cur is None:
                    continue
                st.lines_solved += 1
                key = (ln.page_no, norm(ln.excerpt))
                have = existing.get(key, [])
                if have:
                    if counts[key] > 1:
                        continue  # ligne répétée : on ne peut pas apparier sans risque
                    got = {(m, p): v for m, p, v, _ in have}
                    want = {c: ln.solved[i] for i, c in enumerate(COLS)}
                    bad = {c: (got[c], want[c]) for c in want if c in got and got[c] != want[c]}
                    if bad:
                        st.conflicts.append((doc_id, ln.page_no, ln.label, bad))
                    else:
                        st.consistent += 1
                    continue
                name = re.sub(r"\s*\(P\d+\)\s*", " ", cur.label).strip()
                for i, (metric, period) in enumerate(COLS):
                    st.new_facts.append({
                        "document_id": doc_id, "page_no": ln.page_no, "operateur": name,
                        "programme_code": cur.code, "metric": metric, "nature": ln.label,
                        "period": period, "value": ln.solved[i], "unit": "EUR",
                        "excerpt": ln.excerpt, "method": ln.method})
    if load and st.new_facts and not st.conflicts:
        with conn.transaction(), conn.cursor() as cur_:
            for f in st.new_facts:
                cur_.execute(
                    """insert into faits_operateurs (document_id, page_no, operateur, programme_code,
                           metric, nature, period, value, unit, excerpt, method)
                       values (%(document_id)s, %(page_no)s, %(operateur)s, %(programme_code)s,
                           %(metric)s, %(nature)s, %(period)s, %(value)s, %(unit)s, %(excerpt)s, %(method)s)
                       on conflict do nothing""", f)
    return st


def repair_programme_codes(conn: psycopg.Connection) -> int:
    """Aligne `programme_code` des faits de crédits sur le code littéral `(Pxxx)` de la ligne d'opérateur,
    lu dans la structure du tableau (donc valable même quand la ligne source est répétée dans la page)."""
    from .referentiel import key as nkey

    updated = 0
    docs = [r[0] for r in conn.execute("select id from documents where doc_type='PAP'").fetchall()]
    with conn.transaction():
        for doc_id in docs:
            for lines in tables(conn, doc_id):
                for ln in lines:
                    if ln.kind != "header" or ln.code is None:
                        continue
                    name = nkey(re.sub(r"\s*\(P\d+\)\s*", " ", ln.label))
                    cur = conn.execute(
                        """select id, operateur, programme_code from faits_operateurs
                           where document_id=%s and page_no=%s and metric like 'credits%%'""",
                        (doc_id, ln.page_no)).fetchall()
                    for fid, op, code in cur:
                        if nkey(op) == name and code != ln.code:
                            conn.execute("update faits_operateurs set programme_code=%s where id=%s",
                                         (ln.code, fid))
                            updated += 1
    return updated
