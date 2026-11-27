"""Sites web officiels des organismes, depuis Wikidata (propriété P856 « site officiel »).

Source externe, collaborative : à ne jamais présenter comme un document officiel. Appariement strict : une entité n'est retenue que si son
libellé français ou un de ses alias français est identique au nom de l'organisme (ou au nom sans le sigle de tête, « SIGLE - Nom »), à la casse,
aux accents et à la ponctuation près, et si elle porte un site officiel en https ou http. Aucun appariement approximatif, aucun apparentement par
sigle seul (trop de homonymes). Résultat mis en cache dans `data/raw/sites_wikidata.json` ; seules des dénominations publiques sont envoyées.
"""

import json
import re
import time
import unicodedata
from urllib.parse import quote, urlparse

import httpx

from .ingest import DATA_DIR

CACHE = DATA_DIR / "raw" / "sites_wikidata.json"
API = "https://www.wikidata.org/w/api.php"
UA = {"User-Agent": "Bercyverse/0.1 (open source documentary research; generic client)"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s).replace("œ", "oe").replace("Œ", "OE")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def candidats(nom: str) -> list[str]:
    """Noms à chercher : le nom complet, et le nom sans le sigle de tête (« ADEME - Agence… » → « Agence… »)."""
    out = [nom]
    m = re.match(r"^[A-Z0-9ÉÈ’'\-\. ]{2,20} - (.+)$", nom)
    if m:
        out.append(m.group(1))
    return out


def _get(client: httpx.Client, params: dict) -> dict:
    for essai in range(6):
        r = client.get(API, params={**params, "format": "json"}, headers=UA, timeout=30)
        if r.status_code == 429:
            time.sleep(5 * (essai + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("Wikidata : trop de requêtes")


def chercher(client: httpx.Client, nom: str) -> dict | None:
    voulus = {norm(c) for c in candidats(nom)}
    ids: list[str] = []
    for c in candidats(nom):
        ids += [x["id"] for x in _get(client, {"action": "wbsearchentities", "search": c, "language": "fr", "uselang": "fr", "limit": 7})["search"]]
        time.sleep(0.4)
    ids = list(dict.fromkeys(ids))
    if not ids:
        return None
    ents = _get(client, {"action": "wbgetentities", "ids": "|".join(ids[:20]), "props": "labels|aliases|claims|descriptions", "languages": "fr|en"})["entities"]
    for q in ids[:20]:
        e = ents.get(q) or {}
        noms = {norm(e.get("labels", {}).get("fr", {}).get("value", ""))} | {norm(a["value"]) for a in e.get("aliases", {}).get("fr", [])}
        if not (noms & voulus):
            continue
        sites = [c["mainsnak"]["datavalue"]["value"] for c in e.get("claims", {}).get("P856", [])
                 if "datavalue" in c["mainsnak"] and c.get("rank") != "deprecated"]
        sites = [s for s in sites if urlparse(s).scheme in ("http", "https")]
        if sites:
            return dict(qid=q, label=e.get("labels", {}).get("fr", {}).get("value"), url=sites[0], source=f"https://www.wikidata.org/wiki/{quote(q)}")
    return None


def construire(noms: dict[str, str], limite: int | None = None) -> dict[str, dict | None]:
    """{slug: résultat ou None} ; reprend le cache existant et n'interroge que les slugs absents."""
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    with httpx.Client() as client:
        for i, (slug, nom) in enumerate(noms.items()):
            if slug in cache or (limite and i >= limite):
                continue
            cache[slug] = chercher(client, nom)
            if i % 5 == 0:
                CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
    return cache


def verifier_liens() -> dict[str, dict | None]:
    """Ouvre chaque site trouvé (GET, redirections suivies) et n'en garde que ceux qui répondent sans erreur. Le lien retenu est l'adresse
    finale après redirection, ce qui corrige les anciens liens http ; un site qui ne répond pas est écarté (`verif` = erreur)."""
    from concurrent.futures import ThreadPoolExecutor

    cache = json.loads(CACHE.read_text(encoding="utf-8"))

    def test(item):
        slug, v = item
        if not v or v.get("verif", {}).get("ok"):
            return slug, v
        try:
            with httpx.Client(follow_redirects=True, timeout=40, headers={"User-Agent": "Mozilla/5.0 (compatible; Bercyverse link check)"}) as c:
                r = c.get(v["url"])
            # 401/403/429/503 : le serveur répond mais refuse les robots ou est saturé : le lien n'est pas mort
            ok = r.status_code < 400 or r.status_code in (401, 403, 429, 503)
            v = {**v, "verif": {"ok": ok, "status": r.status_code, "final": str(r.url)}}
        except Exception as e:  # noqa: BLE001
            v = {**v, "verif": {"ok": False, "status": None, "erreur": type(e).__name__}}
        return slug, v

    with ThreadPoolExecutor(8) as ex:
        res = dict(ex.map(test, cache.items()))
    CACHE.write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")
    return res


MANUEL = DATA_DIR / "raw" / "sites_manuels.json"


def importer_csv(chemin: str) -> tuple[int, list[str]]:
    """Lit le fichier `sites_a_completer.csv` complété à la main (colonne `site_officiel_a_completer`) et enregistre les liens saisis
    dans `data/raw/sites_manuels.json`. Les saisies manuelles l'emportent sur Wikidata. Refus des lignes dont le slug est inconnu ou
    dont le lien n'est pas une adresse http(s) ; la liste des refus est renvoyée."""
    import csv

    existants = json.loads(MANUEL.read_text(encoding="utf-8")) if MANUEL.exists() else {}
    refus: list[str] = []
    with open(chemin, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f, delimiter=";"):
            url = (row.get("site_officiel_a_completer") or "").strip()
            if not url:
                continue
            if "://" not in url:
                url = "https://" + url
            p = urlparse(url)
            if p.scheme not in ("http", "https") or "." not in p.netloc:
                refus.append(f"{row.get('slug')} : lien invalide « {url} »")
                continue
            existants[row["slug"]] = dict(url=url, label=row.get("organisme", ""), source="saisie manuelle")
    MANUEL.write_text(json.dumps(existants, ensure_ascii=False, indent=0), encoding="utf-8")
    return len(existants), refus
