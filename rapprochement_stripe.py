# -*- coding: utf-8 -*-
"""LE RAPPROCHEMENT STRIPE — 06/12/2026.

DEMANDE DE FRANCK : « mets un bouton dans l'accueil de DFM : Rapprochement
Stripe ». Jusque-la, le rapprochement se faisait a la main, par Claude, avec le
connecteur Stripe de claude.ai (competence « rapprochement-stripe ») : DFM ne
savait pas lire Stripe. Premier rapprochement complet le 06/12/2026 : 29
paiements, 27 982,50 EUR, tous retrouves, deux sous un autre nom.

LA REGLE : STRIPE DIT CE QUI A ETE PAYE, DFM DIT CE QUI ETAIT DU. On lit les
deux, on compare, et on montre. Rien n'est ecrit ici :
  - cote Stripe, la cle est RESTREINTE et EN LECTURE. Une cle secrete complete
    (sk_...) est refusee : elle permettrait de rembourser, de creer des liens,
    de vider le compte. DFM n'en a pas besoin et ne doit pas pouvoir le faire ;
  - cote DFM, noter un paiement manquant passe par le bouton de reglement qui
    existe deja (/session/<code>/reglement), le meme que l'ecran Reglements :
    versements, statut, journal, recu. Une seule facon d'enregistrer l'argent.

LES CATEGORIES (les memes que la competence, eprouvees le 06/12/2026) :
  a_noter          paye dans Stripe, absent de DFM          -> bouton « Noter »
  rapproches       paye dans Stripe ET note dans DFM        (un ecart de montant
                   avec ce qui etait du est signale)
  autre_nom        meme session, meme montant, meme jour, mais un autre nom ou
                   une autre adresse (Sandy Baer / BAER-LAYANI)
  dfm_seul         note « Stripe » dans DFM, introuvable dans Stripe
  inconnus         paiement Stripe sans personne dans DFM

LE CLOISONNEMENT : seules les sessions de l'organisme actif. DSF n'a pas de
Stripe ; Smileclub, si. Chaque organisme pose sa propre cle.

LES FICHIERS, hors depot :
  stripe_cle.json     {org: {"cle", "pose_le", "par"}}, droits 600 — un
                      secret, comme smtp.json : ni rapatrie, ni sauvegarde
                      sans les secrets
  stripe_releve.json  {org: {"le", "source", "liens", "paiements",
                      "remboursements", "codes"}} — le dernier releve ; il se
                      refait d'un clic, il n'a rien de precieux
"""
import base64
import json
import os
import stat
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER_CLE = os.path.join(DOSSIER, "stripe_cle.json")
FICHIER_RELEVE = os.path.join(DOSSIER, "stripe_releve.json")
API = "https://api.stripe.com/v1/"
PAGES_MAX = 50              # 5 000 paiements : bien au-dela de ce qu'on aura
TABLEAU_DE_BORD = "https://dashboard.stripe.com/"


class ErreurStripe(Exception):
    """Une reponse de Stripe qui n'est pas un succes, dite en francais."""

    def __init__(self, message, statut=0):
        super().__init__(message)
        self.statut = statut


# ---------------------------------------------------------------------------
# LA CLE
# ---------------------------------------------------------------------------
def _lire_cles():
    try:
        with open(FICHIER_CLE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _ecrire_cles(d):
    import fichiers
    fichiers.ecrire(FICHIER_CLE, d)
    try:
        os.chmod(FICHIER_CLE, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass


def cle(org):
    return str((_lire_cles().get(org) or {}).get("cle") or "")


def etat_cle(org):
    """Ce que l'ecran peut montrer de la cle : jamais la cle elle-meme."""
    f = _lire_cles().get(org) or {}
    c = str(f.get("cle") or "")
    if not c:
        return {}
    return {"masque": c[:8] + "…" + c[-4:], "pose_le": f.get("pose_le") or "",
            "essai": c.startswith("rk_test_")}


def verifier_forme(texte):
    """La cle nettoyee, ou ValueError avec la raison, AVANT tout appel reseau."""
    c = (texte or "").strip().replace(" ", "")
    if not c:
        raise ValueError("Aucune clé saisie.")
    if c.startswith("sk_"):
        raise ValueError("C'est la clé secrète complète (elle commence par « sk_ ») : elle permet tout, "
                         "y compris rembourser. DFM n'en veut pas. Créez une clé RESTREINTE, en lecture "
                         "seule : elle commence par « rk_live_ ».")
    if c.startswith("pk_"):
        raise ValueError("C'est la clé publiable (« pk_ ») : elle ne permet pas de lire les paiements. "
                         "Il faut une clé restreinte, qui commence par « rk_live_ ».")
    if not (c.startswith("rk_live_") or c.startswith("rk_test_")) or len(c) < 20:
        raise ValueError("Ce n'est pas une clé restreinte Stripe : elle doit commencer par « rk_live_ ».")
    return c


def poser_cle(org, texte, par=""):
    """Essaie la cle, puis l'enregistre. Rend le message a montrer.

    ON ESSAIE AVANT D'ENREGISTRER. Une cle enregistree mais fausse donnerait
    l'impression que tout est branche jusqu'au premier clic qui echoue."""
    c = verifier_forme(texte)
    _appel(c, "checkout/sessions", {"limit": 1})
    _appel(c, "payment_links", {"limit": 1})
    d = _lire_cles()
    d[org] = {"cle": c, "pose_le": datetime.now().strftime("%d/%m/%Y %H:%M"), "par": par or ""}
    _ecrire_cles(d)
    return "Stripe est branché : DFM peut lire les paiements."


def retirer_cle(org):
    d = _lire_cles()
    if org in d:
        d.pop(org)
        _ecrire_cles(d)


# ---------------------------------------------------------------------------
# LA LECTURE DE STRIPE
# ---------------------------------------------------------------------------
def _appel(c, chemin, params=None):
    """Un GET sur l'API Stripe. Rend le JSON, ou leve ErreurStripe."""
    url = API + chemin
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    jeton = base64.b64encode((c + ":").encode()).decode()
    req = urllib.request.Request(url, headers={"Authorization": "Basic " + jeton})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            detail = (json.loads(e.read().decode("utf-8")).get("error") or {}).get("message") or ""
        except Exception:
            detail = ""
        if e.code == 401:
            raise ErreurStripe("Stripe ne reconnaît pas cette clé (elle a peut-être été supprimée "
                               "ou recopiée incomplète).", 401)
        if e.code == 403:
            raise ErreurStripe("La clé n'a pas le droit de lire tout ce qu'il faut. Dans Stripe, "
                               "modifiez-la et mettez « Lecture » sur la ligne que cite Stripe : "
                               + (detail or "permission manquante"), 403)
        raise ErreurStripe("Stripe a répondu %d : %s" % (e.code, detail or "erreur"), e.code)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ErreurStripe("Stripe ne répond pas (%s). Réessayez dans un instant."
                           % str(getattr(e, "reason", e))[:80])


def _tout(c, chemin, params=None):
    """Toutes les pages d'une liste Stripe (100 par page)."""
    p = dict(params or {}, limit=100)
    rendu = []
    for _ in range(PAGES_MAX):
        d = _appel(c, chemin, p)
        lot = d.get("data") or []
        rendu.extend(lot)
        if not d.get("has_more") or not lot:
            break
        p["starting_after"] = lot[-1]["id"]
    return rendu


def _paris(horodatage):
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(int(horodatage or 0), ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y %H:%M")


def paiement_de(s):
    """Une session de paiement Stripe (checkout session) -> la forme commune.
    La meme que scripts/extraire.py de la competence : les deux chemins
    (bouton de DFM, ou Claude avec le connecteur) deposent le meme releve."""
    cd = s.get("customer_details") or {}
    return {
        "id": s["id"], "pi": s.get("payment_intent") or "", "lien": s.get("payment_link") or "",
        "le": _paris(s.get("created")),
        "montant": (s.get("amount_total") or 0) / 100, "brut": (s.get("amount_subtotal") or 0) / 100,
        "remise": ((s.get("total_details") or {}).get("amount_discount") or 0) / 100,
        "promo": [x.get("promotion_code") for x in s.get("discounts") or [] if x.get("promotion_code")],
        "mail": (cd.get("email") or "").strip().lower(),
        "nom": cd.get("name") or cd.get("individual_name") or "",
    }


def relever(org):
    """Lit Stripe et garde le releve. Rend le releve."""
    c = cle(org)
    if not c:
        raise ErreurStripe("Stripe n'est pas branché pour cet organisme.")
    liens = {l["id"]: l.get("url") or "" for l in _tout(c, "payment_links")}
    paiements = [paiement_de(s) for s in _tout(c, "checkout/sessions", {"status": "complete"})
                 if s.get("payment_status") == "paid"]
    remb = []
    try:
        for r in _tout(c, "refunds"):
            remb.append({"id": r["id"], "pi": r.get("payment_intent") or "", "le": _paris(r.get("created")),
                         "montant": (r.get("amount") or 0) / 100, "statut": r.get("status") or "",
                         "motif": r.get("reason") or ""})
        souci_remb = ""
    except ErreurStripe as e:
        souci_remb = str(e) if e.statut == 403 else "lecture impossible"
    # LE NOM DES CODES PROMO est un plus : sans le droit de les lire, on montre
    # la remise sans son nom, et le reste marche.
    codes = {}
    try:
        for p in _tout(c, "promotion_codes"):
            codes[p["id"]] = p.get("code") or ""
    except ErreurStripe:
        pass
    return garder(org, {"liens": liens, "paiements": paiements, "remboursements": remb,
                        "codes": codes, "souci_remboursements": souci_remb}, "DFM")


def garder(org, releve, source):
    """Range un releve (lu par DFM, ou depose par Claude depuis le connecteur)."""
    import fichiers
    r = {"le": datetime.now().strftime("%d/%m/%Y %H:%M"), "source": source,
         "liens": dict(releve.get("liens") or {}), "paiements": list(releve.get("paiements") or []),
         "remboursements": list(releve.get("remboursements") or []),
         "codes": dict(releve.get("codes") or {}),
         "souci_remboursements": releve.get("souci_remboursements") or ""}
    with fichiers.modifier(FICHIER_RELEVE, {}) as d:
        d[org] = r
    try:
        os.chmod(FICHIER_RELEVE, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass
    return r


def dernier(org):
    import fichiers
    return (fichiers.lire(FICHIER_RELEVE, {}) or {}).get(org)


def concerne(org):
    """Le bouton de l'accueil n'a de sens que pour un organisme qui encaisse par
    Stripe : une cle posee, ou au moins une session avec un lien de paiement."""
    if cle(org):
        return True
    try:
        import sessions as S
        return any((S.session(c).get("stripe_lien") or "").strip() for c in S.visibles(org))
    except Exception:
        return False


# ---------------------------------------------------------------------------
# LA COMPARAISON
# ---------------------------------------------------------------------------
def _norm(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return " ".join(sorted(t.replace("-", " ").split()))


def _base(url):
    return (url or "").split("?")[0].rstrip("/")


def _cle_date(le):
    """« 04/12/2026 10:30 » -> « 202612041030 », pour trier."""
    le = le or ""
    return le[6:10] + le[3:5] + le[:2] + le[11:13] + le[14:16]


def _est_stripe(v):
    return (v.get("mode") or "").strip().lower().startswith("stripe")


def rapprocher(org, releve=None):
    """Compare le releve Stripe aux lignes de DFM. Ne lit que DFM, n'ecrit rien."""
    import sessions as S
    import suivi
    releve = releve if releve is not None else dernier(org)
    if not releve:
        return None
    liens, codes_promo = releve.get("liens") or {}, releve.get("codes") or {}
    paiements = sorted(releve.get("paiements") or [], key=lambda p: _cle_date(p.get("le")))

    # Les sessions de l'organisme, PASSEES COMPRISES : un paiement d'octobre
    # appartient a une session d'octobre.
    codes = [c for c in S.SESSIONS if S.organisme_de(c) == org]
    fiches, lignes = {}, {}
    for c in codes:
        try:
            fiches[c] = S.session(c)
            lignes[c] = suivi.lire_lignes_de(c)
        except Exception:
            continue
    codes = [c for c in codes if c in fiches]
    session_du_lien = {}
    for c in codes:
        u = _base(fiches[c].get("stripe_lien"))
        if u:
            session_du_lien.setdefault(u, []).append(c)

    def titre(c):
        F = fiches.get(c) or {}
        return F.get("titre_complet") or F.get("nom_formation") or c

    def dates(c):
        return (fiches.get(c) or {}).get("date_texte") or ""

    def qui(l):
        return ("%s %s" % (l.get("prenom") or "", l.get("nom") or "")).strip()

    def article(p, c=None, l=None, deja_note=False):
        a = {"id": p.get("id"), "le": p.get("le") or "", "montant": float(p.get("montant") or 0),
             "remise": float(p.get("remise") or 0), "nom_stripe": p.get("nom") or "",
             "mail_stripe": p.get("mail") or "",
             "promo": ", ".join(codes_promo.get(x) or "" for x in p.get("promo") or [] if codes_promo.get(x)),
             "code": c or "", "titre": titre(c) if c else "", "dates": dates(c) if c else ""}
        if l is not None:
            du = suivi.montant_attendu(l, (fiches.get(c) or {}).get("tarif"))
            # CE QUI AURA ETE VERSE EN TOUT, ce paiement compris. L'ECART se
            # juge la-dessus : Sitbon a paye 877,50 EUR quand DFM attendait 975
            # (04/12/2026). Un cycle paye en plusieurs fois n'est pas un ecart
            # une fois solde.
            verse = suivi.total_verse(l) + (0 if deja_note else a["montant"])
            try:
                statut = suivi.calculer_statut(l, suivi._mode_de(l, c))
            except Exception:
                statut = l.get("statut") or ""
            a.update({"qui": qui(l), "mail": (l.get("mail") or "").strip(), "du": du, "verse": verse,
                      "ecart": abs(du - a["montant"]) >= 0.01 and abs(du - verse) >= 0.01,
                      "statut": statut})
        return a

    vus = set()
    a_noter, rapproches, sans_personne = [], [], []
    for p in paiements:
        cands_codes = session_du_lien.get(_base(liens.get(p.get("lien"), ""))) or codes
        cand = []
        for c in cands_codes:
            for l in lignes.get(c) or []:
                m = (l.get("mail") or "").strip().lower()
                if (p.get("mail") and m == p["mail"]) or (p.get("nom") and _norm(qui(l)) == _norm(p["nom"])):
                    cand.append((c, l))
        if not cand:
            sans_personne.append((p, session_du_lien.get(_base(liens.get(p.get("lien"), ""))) or []))
            continue
        # PARMI LES CANDIDATS, celui dont un versement « Stripe » du meme montant
        # attend encore son paiement : une personne inscrite a deux sessions
        # ne doit pas voir son second paiement pris pour le premier.
        trouve = None
        for c, l in cand:
            for i, v in enumerate(suivi.versements(l)):
                if (c, l["_numero"], i) in vus or not _est_stripe(v):
                    continue
                if abs(suivi.euros(v.get("montant")) - float(p.get("montant") or 0)) < 0.01:
                    trouve = (c, l, i, v)
                    break
            if trouve:
                break
        if trouve:
            c, l, i, v = trouve
            vus.add((c, l["_numero"], i))
            rapproches.append(dict(article(p, c, l, deja_note=True), note_le=v.get("le") or ""))
        else:
            c, l = cand[0]
            a_noter.append(article(p, c, l))

    dfm_seul = []
    for c in codes:
        for l in lignes.get(c) or []:
            for i, v in enumerate(suivi.versements(l)):
                if _est_stripe(v) and (c, l["_numero"], i) not in vus:
                    dfm_seul.append({"code": c, "titre": titre(c), "dates": dates(c), "qui": qui(l),
                                     "mail": (l.get("mail") or "").strip(),
                                     "montant": suivi.euros(v.get("montant")), "le": v.get("le") or "",
                                     "reference": v.get("reference") or ""})

    # LE MEME PAIEMENT SOUS DEUX NOMS — constate le 06/12/2026 : « Sandy Baer »
    # dans Stripe, « Sandy BAER-LAYANI » dans DFM ; « Emmanuelle Cahen
    # Girsowicz » contre « Emmanuelle CAHEN », avec une autre adresse. Meme
    # session, meme montant, meme jour : c'est le meme reglement.
    autre_nom, inconnus = [], []
    for p, cs in sans_personne:
        apparie = None
        for x in dfm_seul:
            if x["code"] in cs and abs(x["montant"] - float(p.get("montant") or 0)) < 0.01 \
                    and (x["le"] or "")[:10] == (p.get("le") or "")[:10]:
                apparie = x
                break
        if apparie:
            dfm_seul.remove(apparie)
            autre_nom.append(dict(article(p, apparie["code"]), qui=apparie["qui"], mail=apparie["mail"]))
        else:
            inconnus.append(dict(article(p, cs[0] if len(cs) == 1 else None), sessions=cs))

    # LES REMBOURSEMENTS : chacun doit correspondre a une annulation (et un
    # avoir) dans DFM. On dit a qui il se rattache.
    par_pi = {p.get("pi"): p for p in paiements if p.get("pi")}
    tous = {x["id"]: x for x in rapproches + a_noter + autre_nom + inconnus}
    remb = []
    for r in releve.get("remboursements") or []:
        p = par_pi.get(r.get("pi"))
        x = tous.get(p.get("id")) if p else None
        remb.append(dict(r, qui=(x or {}).get("qui") or (p or {}).get("nom") or "",
                         titre=(x or {}).get("titre") or "", code=(x or {}).get("code") or "",
                         statut_dfm=(x or {}).get("statut") or ""))
        if x is not None:
            x["rembourse"] = x.get("rembourse", 0) + float(r.get("montant") or 0)

    total = sum(float(p.get("montant") or 0) for p in paiements)
    return {
        "le": releve.get("le") or "", "source": releve.get("source") or "",
        "nb": len(paiements), "total": total,
        "a_noter": a_noter, "rapproches": rapproches, "autre_nom": autre_nom,
        "dfm_seul": dfm_seul, "inconnus": inconnus, "remboursements": remb,
        "ecarts": [x for x in rapproches if x.get("ecart")],
        "souci_remboursements": releve.get("souci_remboursements") or "",
        "a_regarder": len(a_noter) + len(dfm_seul) + len(inconnus)
                      + len([x for x in rapproches if x.get("ecart")]),
    }
