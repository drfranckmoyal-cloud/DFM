"""Les demandes qui attendent un geste, toutes formations confondues.

DEMANDE DE FRANCK DU 05/12/2026 : « un onglet Demandes en attente qui liste
toutes les demandes sur toutes les formations » et, dans les listes d'attente,
« la liste d'attente pour toutes les formations, pas juste Esthetique 360 ».

Jusque-la, chaque fiche de session gardait les siennes dans son onglet
« Demandes & annulations », et la page « Listes d'attente » ne montrait que les
personnes qui attendent l'OUVERTURE d'une formation (attente.py). Une personne
en file d'attente d'une session COMPLETE, ou qui demandait a etre recontactee,
ne se voyait qu'en ouvrant la bonne session.

RIEN N'EST ECRIT ICI : ce module lit les lignes de suivi et les classe. Les
gestes (faire monter, traiter une annulation, valider) restent sur la fiche de
la session, ou ils existent deja et ou leurs gardes vivent.

LE CLOISONNEMENT : seules les sessions de l'organisme actif (sessions.visibles).
LES SESSIONS TERMINEES sont ecartees : une demande sur une formation passee
n'attend plus rien.
"""
import time
from datetime import date, datetime

# Les quatre familles, dans l'ordre ou l'ecran les montre.
FAMILLES = (
    ("Annulation demandee", "annulations", "Demandes d'annulation à traiter",
     "Reçues par le lien d'annulation des mails. Chacune attend votre décision, sur la fiche de la session."),
    ("Demande à valider", "a_valider", "Demandes d'inscription à valider",
     "Formations où chaque demande est validée une par une, avec son prix."),
    ("A recontacter", "renseignements", "Demandes de renseignements",
     "Ces personnes ont demandé à être recontactées avant de s'inscrire."),
)
FILE = "File d'attente"

_CACHE = {}
_DUREE_CACHE = 30          # secondes : le menu relit au plus deux fois par minute


def _jour(texte):
    """« 31/10/2026 21:53 » -> date(2026, 10, 31). None si illisible."""
    t = (texte or "").strip()[:10]
    try:
        return datetime.strptime(t, "%d/%m/%Y").date()
    except ValueError:
        return None


def _iso(texte):
    j = _jour(texte)
    return j.isoformat() if j else ""


def _sessions_en_cours(organisme=None):
    """(code, fiche) des sessions visibles qui ne sont pas terminees."""
    import sessions as _s
    aujourdhui = date.today().isoformat()
    for code in _s.visibles(organisme):
        try:
            S = _s.session(code)
        except Exception:
            continue
        if (S.get("date_fin") or "9999") < aujourdhui:
            continue
        yield code, S


def _personne(l, S, code, depuis):
    return {
        "code": code, "titre": S.get("titre_complet") or S.get("nom_formation") or code,
        "dates": S.get("date_texte") or "", "debut": S.get("date_debut") or "",
        "prenom": (l.get("prenom") or "").strip(), "nom": (l.get("nom") or "").strip(),
        "mail": (l.get("mail") or "").strip(), "telephone": (l.get("telephone") or "").strip(),
        "ville": (l.get("ville") or "").strip(), "fonction": (l.get("fonction") or "").strip(),
        "connu_par": (l.get("connu_par") or "").strip(),
        "motif": (l.get("motif_annulation") or "").strip(),
        "recue_le": (depuis or "").strip()[:10], "recue_iso": _iso(depuis),
    }


def lire(organisme=None):
    """Tout ce qui attend, classe. Rend un dict :

      familles : [{cle, titre, aide, personnes:[...]}] dans l'ordre de FAMILLES
      files    : [{code, titre, dates, debut, places_max, personnes:[...]}],
                 une par session complete qui a une file d'attente
      total_demandes, total_files : les chiffres du menu
    """
    import suivi
    par_famille = {cle: [] for _s, cle, _t, _a in FAMILLES}
    files = []
    for code, S in _sessions_en_cours(organisme):
        try:
            lignes = suivi.lire_lignes_de(code)
        except Exception:
            continue
        en_file = []
        for l in lignes:
            st = suivi.calculer_statut(l, suivi._mode_de(l, code))
            if st == FILE:
                en_file.append(_personne(l, S, code, l.get("file_attente_le") or l.get("horodateur")))
                continue
            for statut, cle, _t, _a in FAMILLES:
                if st == statut:
                    depuis = {"annulations": l.get("annulation_demandee_le"),
                              "a_valider": l.get("horodateur") or l.get("a_valider_le")}.get(cle) \
                        or l.get("horodateur")
                    par_famille[cle].append(_personne(l, S, code, depuis))
        if en_file:
            # L'ORDRE DE LA FILE est celui de l'entree en file : c'est lui qui dit
            # a qui proposer d'abord une place qui se libere.
            en_file.sort(key=lambda p: (p["recue_iso"], p["nom"]))
            for i, p in enumerate(en_file, 1):
                p["rang"] = i
            files.append({"code": code, "titre": en_file[0]["titre"], "dates": S.get("date_texte") or "",
                          "debut": S.get("date_debut") or "", "places_max": S.get("places_max") or "",
                          "personnes": en_file})
    familles = []
    for statut, cle, titre, aide in FAMILLES:
        ps = sorted(par_famille[cle], key=lambda p: (p["recue_iso"], p["nom"]))
        familles.append({"cle": cle, "titre": titre, "aide": aide, "personnes": ps})
    files.sort(key=lambda f: (f["debut"], f["code"]))
    return {"familles": familles, "files": files,
            "total_demandes": sum(len(f["personnes"]) for f in familles),
            "total_files": sum(len(f["personnes"]) for f in files)}


def compter(organisme=None):
    """(demandes, en file) pour le menu. Garde 30 s : le menu s'affiche sur
    chaque page, et relire toutes les sessions a chaque clic serait du gaspillage."""
    if organisme is None:
        try:
            import profil as _p
            organisme = (_p.actif() or "").strip()
        except Exception:
            organisme = ""
    garde = _CACHE.get(organisme)
    if garde and time.time() - garde[0] < _DUREE_CACHE:
        return garde[1]
    try:
        d = lire(organisme or None)
        chiffres = (d["total_demandes"], d["total_files"])
    except Exception:
        chiffres = (0, 0)
    _CACHE[organisme] = (time.time(), chiffres)
    return chiffres
