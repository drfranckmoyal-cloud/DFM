# -*- coding: utf-8 -*-
"""Les listes d'attente d'OUVERTURE : qui veut etre prevenu de la prochaine
session d'une formation.

POURQUOI CE MODULE EXISTE — 29/11/2026, demande de Franck. Quand toutes les
sessions d'une formation sont completes, ou qu'aucune date n'est encore posee,
le site n'avait rien a proposer d'autre qu'une adresse mail. Et les demandes
pour Esthetique 360 2027-2028 arrivaient dans un formulaire Google que personne
ne relisait : quinze en un mois, sans qu'aucune n'apparaisse dans DFM.

CE N'EST PAS LA FILE D'ATTENTE D'UNE SESSION. Celle-la (file_attente_le, dans
le suivi) concerne une session qui existe et qui est pleine : on y promeut
quelqu'un quand une place se libere. Ici, il n'y a pas encore de session — la
demande est rattachee a la FORMATION, et parfois a une edition (« 2027-2028 »).

LE CHEMIN.
    site (bouton « Je souhaite etre recontacte·e a la prochaine ouverture »)
      -> attente.html sur Netlify -> table Supabase « Attente_formations »
      -> releve par DFM toutes les dix minutes (sur le serveur seulement)
      -> attente.json, l'ecran « Listes d'attente », une alerte a l'organisme
      -> a l'ouverture d'une session : « Prevenir », a la main de Franck.

RIEN NE PART TOUT SEUL. Le seul mail automatique est l'alerte a l'organisme
(« une nouvelle demande est arrivee »). Le mail aux personnes part quand Franck
clique, apres en avoir relu le texte.

RIEN NE S'EFFACE. Une personne retiree garde sa fiche, marquee retiree : on
sait qu'elle a demande, et quand.
"""
import json
import os
from datetime import datetime

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(DOSSIER, "attente.json")
TABLE = "Attente_formations"


def _propre(a):
    return (a or "").strip().lower()


def _maintenant():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def cle_de(formation, edition, mail):
    return "%s|%s|%s" % (_propre(formation), (edition or "").strip(), _propre(mail))


def _tout():
    try:
        with open(FICHIER, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _organisme(org=None):
    if org:
        return org
    try:
        import profil
        return profil.actif() or "mon-organisme"
    except Exception:
        return "mon-organisme"


# --------------------------------------------------------------------------
# Ecrire
# --------------------------------------------------------------------------
CHAMPS = ("prenom", "nom", "mail", "telephone", "fonction", "lieu", "message")


def ajouter(organisme, formation, edition, donnees, origine="formulaire", recue_le=None, depot=""):
    """Range une demande. Rend (fiche, nouvelle).

    UN RENVOI NE DOUBLE PAS. La meme adresse pour la meme formation et la
    meme edition met la fiche a jour et garde sa date d'origine : c'est elle
    qui donne le rang dans la liste. Une personne retiree qui redemande
    revient dans la liste — elle a change d'avis, c'est son droit.
    """
    import fichiers
    mail = _propre(donnees.get("mail"))
    if not mail or "@" not in mail:
        return None, False
    cle = cle_de(formation, edition, mail)
    with fichiers.modifier(FICHIER, {}) as tout:
        fiches = tout.setdefault(organisme, {})
        f = fiches.get(cle)
        nouvelle = f is None
        if nouvelle:
            f = {"cle": cle, "formation": _propre(formation), "edition": (edition or "").strip(),
                 "recue_le": recue_le or _maintenant(), "origine": origine, "depot": str(depot or ""),
                 "prevenu_le": "", "prevenu_session": "", "retire_le": "", "retire_par": ""}
        else:
            f["renvoyee_le"] = recue_le or _maintenant()
            if f.get("retire_le"):
                f["retire_le"], f["retire_par"] = "", ""
        for c in CHAMPS:
            v = str(donnees.get(c) or "").strip()
            if c == "mail":
                v = mail
            if c == "nom":
                v = v.upper()
            if v or nouvelle:
                # Un message vide n'efface pas celui de la premiere demande.
                if c == "message" and not v and f.get(c):
                    continue
                f[c] = v
        fiches[cle] = f
        return dict(f), nouvelle


def retirer(organisme, cle, par=""):
    import fichiers
    with fichiers.modifier(FICHIER, {}) as tout:
        f = tout.get(organisme, {}).get(cle)
        if not f:
            return False
        f["retire_le"], f["retire_par"] = _maintenant(), par
        return True


def remettre(organisme, cle):
    import fichiers
    with fichiers.modifier(FICHIER, {}) as tout:
        f = tout.get(organisme, {}).get(cle)
        if not f:
            return False
        f["retire_le"], f["retire_par"] = "", ""
        return True


# --------------------------------------------------------------------------
# Relever le formulaire en ligne
# --------------------------------------------------------------------------
def _lire_supabase():
    import inscription as I
    return I._sb(TABLE + "?importee_le=is.null&select=*&order=horodateur.asc") or []


def _marquer_importee(ident):
    import inscription as I
    from datetime import timezone
    I._sb(TABLE + "?id=eq.%d" % int(ident), "PATCH",
          {"importee_le": datetime.now(timezone.utc).isoformat()})


def _date_locale(iso):
    """« 2026-11-29T10:12:00+00:00 » -> « 2026-11-29 11:12 », heure de Paris."""
    try:
        from zoneinfo import ZoneInfo
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return d.astimezone(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(iso or "")[:16].replace("T", " ") or _maintenant()


def relever(lire=None, marquer=None):
    """Rapatrie les demandes du formulaire en ligne. Rend la liste des
    (organisme, fiche, nouvelle) rangees.

    LA MARQUE D'IMPORT EST POSEE APRES LE RANGEMENT : si DFM tombe entre les
    deux, la demande sera relue au passage suivant — et ajouter() ne la
    doublera pas. L'inverse la perdrait.
    """
    lire = lire or _lire_supabase
    marquer = marquer or _marquer_importee
    rangees = []
    for r in lire() or []:
        org = (r.get("organisme") or "").strip()
        formation = (r.get("formation") or "").strip()
        if not org or not formation:
            continue
        fiche, nouvelle = ajouter(org, formation, r.get("edition") or "", r,
                                  origine=r.get("origine") or "formulaire",
                                  recue_le=_date_locale(r.get("horodateur") or r.get("created_at")),
                                  depot=r.get("id") or "")
        if fiche:
            rangees.append((org, fiche, nouvelle))
        if r.get("id") is not None:
            try:
                marquer(r["id"])
            except Exception:
                pass
    return rangees


def guetter(lire=None, marquer=None):
    """Un tour de guet : releve, trace au journal, previent l'organisme.
    Rend le nombre de demandes rangees. SUR LE SERVEUR SEULEMENT : le Mac
    poserait la marque d'import et garderait la demande pour lui."""
    import journal
    import alerte
    rangees = relever(lire, marquer)
    for org, f, nouvelle in rangees:
        qui = ("%s %s" % (f.get("prenom") or "", f.get("nom") or "")).strip() or f.get("mail")
        quoi = nom_formation(f["formation"]) + (" — édition " + f["edition"] if f.get("edition") else "")
        try:
            journal.ecrire("Demande de liste d'attente", qui,
                           "%s — %s" % (quoi, f.get("mail") or ""), "", "",
                           "renvoi d'une demande déjà connue" if not nouvelle else "")
        except Exception:
            pass
        if not nouvelle:
            continue
        try:
            alerte.prevenir(
                "liste-attente",
                "Liste d'attente : %s veut être prévenu·e · %s" % (qui, quoi),
                ["<b>%s</b> souhaite être prévenu·e de la prochaine session de <b>%s</b>." % (qui, quoi),
                 "%s · %s · %s · %s" % (f.get("mail") or "", f.get("telephone") or "",
                                        f.get("fonction") or "", f.get("lieu") or "")]
                + (["« %s »" % f["message"]] if f.get("message") else [])
                + ["La demande est rangée dans DFM, rubrique <b>Listes d'attente</b>. "
                   "Quand une session de cette formation ouvrira, DFM vous proposera de prévenir "
                   "tout le monde d'un clic."],
                organisme=org, heures=24 * 365, signature="attente-" + f["cle"],
                pied="Message automatique de DFM : une demande arrivée par le site.")
        except Exception:
            pass
    return len(rangees)


# --------------------------------------------------------------------------
# Lire
# --------------------------------------------------------------------------
def nom_formation(code):
    try:
        import sessions as _s
        f = _s.FORMATIONS.get(code) or {}
        return f.get("titre_complet") or f.get("nom_formation") or code
    except Exception:
        return code


def _couleur(code):
    try:
        import sessions as _s
        return (_s.FORMATIONS.get(code) or {}).get("couleur") or "#4f7ef8"
    except Exception:
        return "#4f7ef8"


def sessions_ouvertes(organisme, lire=None, occupees=None):
    """Les sessions de l'organisme ouvertes au public ET pas pleines, par
    formation : {formation: [session, ...]}. Une seule lecture de Supabase.

    LE NOMBRE D'INSCRITS VIENT DE DFM, PAS DU COMPTEUR PUBLIE. Celui-ci n'est
    rafraichi qu'a la publication : le 29/11/2026, Esthetique 360 2026-2027
    affichait 0 place prise sur 12 alors que DFM en comptait 26. La liste
    2027-2028 aurait ete invitee a s'inscrire a une session pleine."""
    try:
        if lire is None:
            import inscription as I
            rangs = I._sb("Sessions_inscription?organisme=eq.%s&ouverte=eq.true"
                          "&select=code_session,date_texte,date_debut,places_max,occupees" % organisme) or []
        else:
            rangs = lire()
    except Exception:
        return {}
    import sessions as _s
    aujourdhui = datetime.now().strftime("%Y-%m-%d")
    par = {}
    for r in rangs:
        code = r.get("code_session") or ""
        if code not in _s.SESSIONS:
            continue
        maxi = int(r.get("places_max") or 0)
        try:
            if occupees is None:
                import inscription as I
                prises = int(I._occupees(code))
            else:
                prises = int(occupees(code))
        except Exception:
            prises = int(r.get("occupees") or 0)
        if maxi and prises >= maxi:
            continue
        if str(r.get("date_debut") or "9999") < aujourdhui:
            continue
        f = _s.SESSIONS[code].get("formation") or ""
        par.setdefault(f, []).append({"code": code, "date_texte": r.get("date_texte") or "",
                                      "date_debut": str(r.get("date_debut") or ""),
                                      "restantes": max(0, maxi - prises) if maxi else None})
    for f in par:
        par[f].sort(key=lambda s: s["date_debut"])
    return par


def session_de_l_edition(edition, date_debut):
    """Une liste « edition 2027-2028 » n'attend pas n'importe quelle session :
    celle de l'edition 2026-2027, deja pleine et commencee en janvier 2027, ne
    la concerne pas. Une edition « AAAA-BBBB » commence au plus tot le 1er
    juillet AAAA (annee de formation). Sans edition, toute session convient."""
    import re
    m = re.match(r"^\s*(\d{4})\s*[-/]\s*(\d{4})\s*$", edition or "")
    if not m:
        return True
    return str(date_debut or "") >= "%s-07-01" % m.group(1)


def _inscrits_par_formation(organisme):
    """{formation: {mail: code_session}} des inscriptions actives a des
    sessions A VENIR : la personne de la liste qui s'y est inscrite n'a plus
    besoin d'etre prevenue."""
    import sessions as _s
    import jours
    import suivi
    vus = {}
    for code in list(_s.SESSIONS):
        if (_s.organisme_de(code) or "") != organisme:
            continue
        try:
            S = _s.session(code)
            if jours.terminee(S):
                continue
            f = _s.SESSIONS[code].get("formation") or ""
            for l in suivi.lire_lignes_de(code):
                if l.get("annule_le"):
                    continue
                vus.setdefault(f, {})[_propre(l.get("mail"))] = code
        except Exception:
            continue
    return vus


def _debut(code):
    try:
        import sessions as _s
        return str(_s.session(code).get("date_debut") or "")
    except Exception:
        return ""


def inscrite_a(f, inscrits=None):
    """La session a laquelle la personne s'est inscrite, ou "". POUR UNE
    EDITION, seule une session de cette edition compte : etre dans le cycle
    2026-2027 ne dispense pas d'etre prevenue de 2027-2028."""
    code = (inscrits or {}).get(f["formation"], {}).get(_propre(f.get("mail"))) or ""
    if code and not session_de_l_edition(f.get("edition"), _debut(code)):
        return ""
    return code


def statut(f, inscrits=None):
    if f.get("retire_le"):
        return "retiree"
    if inscrite_a(f, inscrits):
        return "inscrite"
    if f.get("prevenu_le"):
        return "prevenue"
    return "attente"


def lister(organisme=None, ouvertes=None, inscrits=None):
    """Les listes, formation par formation (et edition par edition), dans
    l'ordre des demandes. Chaque groupe dit s'il a une session ouverte et
    combien de personnes restent a prevenir pour elle."""
    org = _organisme(organisme)
    fiches = list(_tout().get(org, {}).values())
    ouvertes = sessions_ouvertes(org) if ouvertes is None else ouvertes
    inscrits = _inscrits_par_formation(org) if inscrits is None else inscrits
    groupes = {}
    for f in fiches:
        g = groupes.setdefault((f["formation"], f.get("edition") or ""), {
            "formation": f["formation"], "edition": f.get("edition") or "",
            "nom": nom_formation(f["formation"]), "couleur": _couleur(f["formation"]),
            "personnes": []})
        x = dict(f)
        x["statut"] = statut(f, inscrits)
        x["inscrite_session"] = inscrite_a(f, inscrits)
        g["personnes"].append(x)
    rendu = []
    for g in groupes.values():
        g["personnes"].sort(key=lambda x: x.get("recue_le") or "")
        for i, x in enumerate(g["personnes"], 1):
            x["rang"] = i
        g["en_attente"] = len([x for x in g["personnes"] if x["statut"] == "attente"])
        g["prevenues"] = len([x for x in g["personnes"] if x["statut"] == "prevenue"])
        g["inscrites"] = len([x for x in g["personnes"] if x["statut"] == "inscrite"])
        g["sessions"] = [s for s in ouvertes.get(g["formation"], [])
                         if session_de_l_edition(g["edition"], s.get("date_debut"))]
        session = g["sessions"][0] if g["sessions"] else None
        g["session"] = session
        g["a_prevenir"] = len(a_prevenir_pour(g["personnes"], session["code"])) if session else 0
        rendu.append(g)
    rendu.sort(key=lambda g: (-g["a_prevenir"], -g["en_attente"], g["nom"], g["edition"]))
    return rendu


def a_prevenir_pour(personnes, code_session):
    """Ceux a qui annoncer CETTE session : ni retires, ni deja inscrits, ni
    deja prevenus pour elle. Quelqu'un prevenu pour une autre session, qui ne
    s'est pas inscrit, l'est de nouveau pour la suivante."""
    return [x for x in personnes
            if x.get("statut") in ("attente", "prevenue")
            and x.get("prevenu_session") != code_session]


def resume(organisme=None):
    """Pour le menu et le tableau de bord : (en attente, ouvertures a annoncer).
    Les ouvertures sont les groupes qui ont une session ouverte et des
    personnes a prevenir."""
    try:
        listes = lister(organisme)
    except Exception:
        return 0, []
    total = sum(g["en_attente"] + g["prevenues"] for g in listes)
    annonces = [{"formation": g["formation"], "edition": g["edition"], "nom": g["nom"],
                 "n": g["a_prevenir"], "session": g["session"]}
                for g in listes if g["a_prevenir"]]
    return total, annonces


def compter(organisme=None):
    """Le chiffre du menu, sans toucher au reseau : les personnes ni retirees
    ni prevenues."""
    org = _organisme(organisme)
    return len([f for f in _tout().get(org, {}).values()
                if not f.get("retire_le") and not f.get("prevenu_le")])


# --------------------------------------------------------------------------
# Prevenir
# --------------------------------------------------------------------------
def mail_pour(fiche, code_session):
    """(objet, html) du mail d'ouverture pour une personne. Le texte est le
    modele « ouverture » de la formation, modifiable dans Modeles."""
    import mails
    import sessions as _s
    S = _s.session(code_session)
    modele = mails.pour_formation(S.get("formation") or fiche.get("formation") or "", "ouverture")
    ctx = mails.contexte(S, {"prenom": fiche.get("prenom") or "", "nom": fiche.get("nom") or "",
                             "mail": fiche.get("mail") or ""})
    rendu = mails.rendre(modele, ctx)
    return rendu["objet"], rendu["html"]


def _envoyer_un(fiche, code_session):
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    from email.mime.image import MIMEImage
    import mails
    import courrier
    import profil
    import sessions as _s
    S = _s.session(code_session)
    org = _s.organisme_de(code_session)
    objet, html = mail_pour(fiche, code_session)
    logo = profil.logo(org)
    message = MIMEMultipart("related")
    message["To"] = fiche["mail"]
    exp = mails.expediteur(S)
    if exp:
        message["From"] = exp
    message["Subject"] = objet
    corps = MIMEMultipart("alternative")
    corps.attach(MIMEText(mails.poser_logo(html, logo) if logo else html, "html"))
    message.attach(corps)
    if logo:
        im = MIMEImage(logo)
        im.add_header("Content-ID", "<logo>")
        im.add_header("Content-Disposition", "inline", filename="logo.png")
        message.attach(im)
    courrier.envoyer(message, org)


def prevenir(organisme, formation, edition, code_session, par="", envoyer=None, cles=None):
    """Annonce la session a la liste. Rend (envoyes, echecs).

    Chaque envoi reussi est marque AUSSITOT : une coupure au milieu ne fait
    pas repartir les premiers au clic suivant."""
    import fichiers
    import journal
    envoyer = envoyer or _envoyer_un
    groupe = next((g for g in lister(organisme)
                   if g["formation"] == formation and g["edition"] == (edition or "")), None)
    if not groupe:
        return [], []
    cibles = a_prevenir_pour(groupe["personnes"], code_session)
    if cles is not None:
        cibles = [x for x in cibles if x["cle"] in cles]
    envoyes, echecs = [], []
    for x in cibles:
        try:
            envoyer(x, code_session)
        except Exception as e:
            echecs.append((x, str(e)[:160]))
            continue
        with fichiers.modifier(FICHIER, {}) as tout:
            f = tout.get(organisme, {}).get(x["cle"])
            if f:
                f["prevenu_le"], f["prevenu_session"] = _maintenant(), code_session
                f.setdefault("historique", []).append({"le": f["prevenu_le"], "session": code_session,
                                                       "par": par})
        envoyes.append(x)
    if envoyes:
        try:
            journal.ecrire("Liste d'attente prévenue", "",
                           "%d personne(s) prévenue(s) de l'ouverture — %s" % (
                               len(envoyes), nom_formation(formation)),
                           "", code_session, ", ".join(x.get("mail") or "" for x in envoyes)[:900])
        except Exception:
            pass
    return envoyes, echecs


# --------------------------------------------------------------------------
# Reprendre une liste tenue ailleurs (formulaire Google, tableur)
# --------------------------------------------------------------------------
def importer(organisme, formation, edition, lignes, origine):
    """`lignes` : des dictionnaires aux CHAMPS habituels, plus « recue_le ».
    Rend (nouvelles, deja_connues). Idempotent, comme ajouter()."""
    nouvelles = deja = 0
    for l in lignes:
        _f, nouvelle = ajouter(organisme, formation, edition, l, origine=origine,
                               recue_le=l.get("recue_le"))
        if _f is None:
            continue
        if nouvelle:
            nouvelles += 1
        else:
            deja += 1
    return nouvelles, deja
