# -*- coding: utf-8 -*-
"""L'espace apprenants : ce qu'un inscrit retrouve apres sa formation.

DEMANDE DE FRANCK, 19/12/2026 : « cree un espace pour les apprenants avec
identifiants ; dedans ils ont acces a des videos, des documents PDF a
telecharger, etc. » Ses choix, le meme jour :
  - les identifiants partent AUTOMATIQUEMENT de DFM ;
  - chacun ne voit QUE SA FORMATION (deux formations suivies : les deux) ;
  - les videos sont sur YOUTUBE, en « non repertorie » ;
  - l'acces reste ouvert SANS LIMITE de duree.

QUI A LE DROIT D'ENTRER. Personne n'est inscrit ici a la main : le droit se LIT
dans le suivi, a chaque connexion. Une inscription confirmee ouvre la
formation ; une annulation la referme d'elle-meme, sans que personne ait a y
penser. Deux registres d'inscrits a tenir d'accord en feraient diverger un.

CE QUE CE MODULE GARDE : les comptes (adresse, empreinte du mot de passe) et
les contenus (videos, documents, liens), dans dfm.db ; les PDF dans
documents/_espace/<organisme>/<formation>/. Rien de cela ne part avec le code
(deployer.sh n'envoie que le code) : sur le serveur, ce sont des donnees.

LE CLOISONNEMENT PAR ORGANISME TIENT ICI AUSSI. Un compte est une paire
(organisme, adresse) : la meme personne inscrite chez Smileclub et chez DSF a
deux espaces, chacun a l'enseigne de son organisme.

LE MOT DE PASSE N'EST JAMAIS STOCKE. Meme derivation que acces.py (PBKDF2,
240 000 tours) ; le lien de premiere connexion n'est garde que sous forme
d'empreinte : une copie de la base ne donne ni mot de passe ni lien valable.
"""
import datetime as _dt
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

_DOSSIER = os.path.dirname(os.path.abspath(__file__))
RACINE_FICHIERS = os.path.join(_DOSSIER, "documents", "_espace")
CORBEILLE = os.path.join(_DOSSIER, "documents", "_corbeille", "_espace")

GENRES = {"video": "Vidéo", "pdf": "Document PDF", "lien": "Lien"}

# LE LIEN DE PREMIERE CONNEXION VIT TRENTE JOURS : l'invitation arrive souvent
# avant la formation, et l'on ouvre son espace quand on en a besoin. Le lien
# demande ensuite (« mot de passe oublie ») ne vit que deux heures : celui-la,
# on le demande pour s'en servir tout de suite.
DUREE_INVITATION = 30 * 24 * 3600
DUREE_RENOUVELLEMENT = 2 * 3600

TAILLE_PDF_MAX = 20 * 1024 * 1024     # nginx refuse au-dela de 25 Mo

SCHEMA = """
CREATE TABLE IF NOT EXISTS espace_comptes (
    organisme          TEXT NOT NULL,
    mail               TEXT NOT NULL,
    sel                TEXT NOT NULL DEFAULT '',
    empreinte          TEXT NOT NULL DEFAULT '',
    jeton              TEXT NOT NULL DEFAULT '',
    jeton_expire       REAL NOT NULL DEFAULT 0,
    invite_le          TEXT NOT NULL DEFAULT '',
    active_le          TEXT NOT NULL DEFAULT '',
    derniere_connexion TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (organisme, mail)
);
CREATE TABLE IF NOT EXISTS espace_contenus (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    organisme   TEXT NOT NULL,
    formation   TEXT NOT NULL,
    genre       TEXT NOT NULL,
    titre       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    adresse     TEXT NOT NULL DEFAULT '',
    fichier     TEXT NOT NULL DEFAULT '',
    ordre       INTEGER NOT NULL DEFAULT 0,
    ajoute_le   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS espace_contenus_formation
    ON espace_contenus (organisme, formation, ordre);
CREATE TABLE IF NOT EXISTS espace_reglages (
    organisme  TEXT PRIMARY KEY,
    ouvert     INTEGER NOT NULL DEFAULT 0,
    change_le  TEXT NOT NULL DEFAULT ''
);
"""

_SCHEMA_POSE = set()


def _conn():
    import base
    c = base._conn()
    # La base peut changer d'adresse (les tests en prennent une neuve) : le
    # schema se pose une fois PAR BASE, pas une fois pour toutes.
    if base.CHEMIN not in _SCHEMA_POSE:
        c.executescript(SCHEMA)
        c.commit()
        _SCHEMA_POSE.add(base.CHEMIN)
    return c


def _maintenant():
    return _dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def normaliser(mail):
    return (mail or "").strip().lower()


def adresse_valable(mail):
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normaliser(mail)))


# ---------------------------------------------------------------------------
# QUI A DROIT A QUOI
# ---------------------------------------------------------------------------
# Une inscription ouvre l'espace quand elle est CONFIRMEE : le mail de
# confirmation est parti (convention signee). Avant, ce n'est qu'une demande ;
# apres une annulation, plus rien. Une invitee (sans somme a payer) y a droit
# comme les autres. En mode client, la convention est collective : toute
# personne inscrite et non annulee y a droit.
_STATUTS_OUVERTS = ("En attente reglement", "Reglement partiel", "Reglee", "Invitee", "Inscrit")


def ouvre_droit(ligne):
    import suivi
    return suivi.calculer_statut(ligne, ligne.get("_mode") or "individuel") in _STATUTS_OUVERTS


def inscriptions(organisme, mail=None):
    """Les inscriptions qui ouvrent l'espace : [(mail, formation, session, ligne)].

    Sans adresse : toutes celles de l'organisme (pour les invitations)."""
    import sessions
    import suivi
    m = normaliser(mail) if mail else None
    rendu = []
    for code in list(sessions.SESSIONS):
        if sessions.organisme_de(code) != organisme:
            continue
        formation = (sessions.SESSIONS[code] or {}).get("formation") or ""
        if not formation:
            continue
        try:
            lignes = suivi.lire_lignes_de(code)
        except Exception:
            continue
        for l in lignes:
            adresse = normaliser(l.get("mail"))
            if not adresse or (m and adresse != m):
                continue
            if ouvre_droit(l):
                rendu.append((adresse, formation, code, l))
    return rendu


def formations_de(organisme, mail):
    """Les codes de formation ouverts a cette personne, sans doublon, dans l'ordre."""
    vues = []
    for _a, f, _c, _l in inscriptions(organisme, mail):
        if f not in vues:
            vues.append(f)
    return vues


def prenom_de(organisme, mail):
    for _a, _f, _c, l in inscriptions(organisme, mail):
        p = (l.get("prenom") or "").strip()
        if p:
            return p
    return ""


def couleur(fiche_profil):
    """La couleur des boutons : celle du site si elle est donnee, sinon la
    couleur de reperage de l'organisme."""
    p = fiche_profil or {}
    for cle in ("couleur_espace", "couleur"):
        v = str(p.get(cle) or "").strip()
        if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            return v
    return "#333333"


def nom_formation(code):
    import sessions
    f = sessions.FORMATIONS.get(code) or {}
    return (f.get("titre_complet") or f.get("nom_formation") or code).strip()


# ---------------------------------------------------------------------------
# LES COMPTES
# ---------------------------------------------------------------------------
def _hacher_jeton(jeton):
    return hashlib.sha256((jeton or "").encode("utf-8")).hexdigest()


def compte(organisme, mail):
    r = _conn().execute("SELECT * FROM espace_comptes WHERE organisme=? AND mail=?",
                        (organisme, normaliser(mail))).fetchone()
    return dict(r) if r else None


def comptes(organisme):
    return [dict(r) for r in _conn().execute(
        "SELECT * FROM espace_comptes WHERE organisme=? ORDER BY mail", (organisme,))]


def preparer_lien(organisme, mail, duree, invitation=False):
    """Pose un lien neuf pour choisir son mot de passe. Rend le jeton EN CLAIR,
    le seul moment ou il existe : la base n'en garde que l'empreinte.

    Un nouveau lien annule le precedent : il n'y en a jamais deux valables."""
    m = normaliser(mail)
    jeton = secrets.token_urlsafe(32)
    c = _conn()
    c.execute("INSERT OR IGNORE INTO espace_comptes (organisme, mail) VALUES (?, ?)",
              (organisme, m))
    c.execute("UPDATE espace_comptes SET jeton=?, jeton_expire=? WHERE organisme=? AND mail=?",
              (_hacher_jeton(jeton), time.time() + duree, organisme, m))
    if invitation:
        c.execute("UPDATE espace_comptes SET invite_le=? WHERE organisme=? AND mail=?",
                  (_maintenant(), organisme, m))
    c.commit()
    return jeton


def lire_lien(organisme, jeton):
    """Le compte que ce lien ouvre, ou None s'il est faux ou perime."""
    if not jeton:
        return None
    r = _conn().execute("SELECT * FROM espace_comptes WHERE organisme=? AND jeton=?",
                        (organisme, _hacher_jeton(jeton))).fetchone()
    if not r or float(r["jeton_expire"] or 0) < time.time():
        return None
    return dict(r)


def choisir_mot_de_passe(organisme, jeton, mot_de_passe):
    """Rend (ok, message, mail)."""
    import acces
    c = lire_lien(organisme, jeton)
    if not c:
        return False, "Ce lien n'est plus valable. Demandez-en un nouveau ci-dessous.", ""
    mdp = mot_de_passe or ""
    if len(mdp) < 8:
        return False, "Huit caractères au minimum.", c["mail"]
    sel, emp = acces.empreinte(mdp)
    _conn().execute(
        "UPDATE espace_comptes SET sel=?, empreinte=?, jeton='', jeton_expire=0,"
        " active_le=CASE WHEN active_le='' THEN ? ELSE active_le END"
        " WHERE organisme=? AND mail=?",
        (sel, emp, _maintenant(), organisme, c["mail"]))
    _conn().commit()
    return True, "", c["mail"]


def authentifier(organisme, mail, mot_de_passe):
    """L'adresse si le mot de passe est le bon ET que la personne a encore une
    formation ouverte ; None sinon. Le meme refus pour tout : dire lequel des
    deux est faux confirmerait qu'une adresse existe."""
    import acces
    c = compte(organisme, mail)
    if not c or not c.get("empreinte"):
        acces.empreinte(mot_de_passe or "")      # meme duree que le vrai calcul
        return None
    _sel, essai = acces.empreinte(mot_de_passe or "", c["sel"])
    if not hmac.compare_digest(essai, c["empreinte"]):
        return None
    if not formations_de(organisme, c["mail"]):
        return None
    _conn().execute("UPDATE espace_comptes SET derniere_connexion=? WHERE organisme=? AND mail=?",
                    (_maintenant(), organisme, c["mail"]))
    _conn().commit()
    return c["mail"]


# ---------------------------------------------------------------------------
# LES TENTATIVES : FREINER CELUI QUI ESSAIE DES MOTS DE PASSE
# ---------------------------------------------------------------------------
# En memoire : un redemarrage remet les compteurs a zero, ce qui ne profite a
# personne de serieux. Une adresse : 8 echecs par quart d'heure. Une machine :
# 30. Une demande de lien : 3 par heure et par adresse, pour qu'on ne puisse
# pas faire pleuvoir les mails sur quelqu'un.
_VERROU = threading.Lock()
_COMPTEURS = {}
LIMITES = {"echec_mail": (8, 900), "echec_ip": (30, 900), "lien": (3, 3600)}


def _frais(cle, genre):
    plafond, fenetre = LIMITES[genre]
    limite = time.time() - fenetre
    with _VERROU:
        marques = [t for t in _COMPTEURS.get((genre, cle), []) if t > limite]
        _COMPTEURS[(genre, cle)] = marques
        return marques, plafond


def bloque(cle, genre):
    marques, plafond = _frais(cle, genre)
    return len(marques) >= plafond


def noter(cle, genre):
    _frais(cle, genre)
    with _VERROU:
        _COMPTEURS.setdefault((genre, cle), []).append(time.time())


def oublier_compteurs():
    with _VERROU:
        _COMPTEURS.clear()


# ---------------------------------------------------------------------------
# LES CONTENUS
# ---------------------------------------------------------------------------
_YOUTUBE = re.compile(
    r"(?:youtu\.be/|youtube(?:-nocookie)?\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/|v/))"
    r"([A-Za-z0-9_-]{11})")


def identifiant_youtube(adresse):
    """L'identifiant d'une video YouTube, quelle que soit la forme du lien
    copie (watch, youtu.be, shorts, embed, live). "" si ce n'en est pas un."""
    m = _YOUTUBE.search((adresse or "").strip())
    return m.group(1) if m else ""


def contenus(organisme, formation):
    return [dict(r) for r in _conn().execute(
        "SELECT * FROM espace_contenus WHERE organisme=? AND formation=? ORDER BY ordre, id",
        (organisme, formation))]


def contenu(organisme, ident):
    r = _conn().execute("SELECT * FROM espace_contenus WHERE organisme=? AND id=?",
                        (organisme, int(ident))).fetchone()
    return dict(r) if r else None


def formations_ouvertes(organisme):
    """Les formations qui ont au moins un contenu : seules celles-la envoient
    des identifiants. Inviter quelqu'un dans un espace vide le decevrait."""
    return [r[0] for r in _conn().execute(
        "SELECT DISTINCT formation FROM espace_contenus WHERE organisme=?", (organisme,))]


def _prochain_ordre(organisme, formation):
    r = _conn().execute("SELECT MAX(ordre) FROM espace_contenus WHERE organisme=? AND formation=?",
                        (organisme, formation)).fetchone()
    return (r[0] or 0) + 1


def _nom_de_fichier(titre):
    import unicodedata
    t = unicodedata.normalize("NFKD", titre or "document").encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return (t or "document")[:60]


def ajouter(organisme, formation, genre, titre, description="", adresse="", donnees_pdf=None):
    """Ajoute un contenu. Rend (ok, message)."""
    import sessions
    if formation not in sessions.FORMATIONS:
        return False, "Formation inconnue."
    if genre not in GENRES:
        return False, "Type de contenu inconnu."
    titre = (titre or "").strip()
    if not titre:
        return False, "Donnez un titre."
    description = (description or "").strip()
    adresse = (adresse or "").strip()
    fichier = ""
    if genre == "video":
        if not identifiant_youtube(adresse):
            return False, ("Ce lien n'est pas une vidéo YouTube. Copiez l'adresse de la "
                           "vidéo depuis YouTube (bouton « Partager »).")
    elif genre == "lien":
        if not re.match(r"https?://", adresse):
            return False, "Le lien doit commencer par https://"
    else:
        if not donnees_pdf:
            return False, "Choisissez un fichier PDF."
        if not donnees_pdf.startswith(b"%PDF"):
            return False, "Ce fichier n'est pas un PDF."
        if len(donnees_pdf) > TAILLE_PDF_MAX:
            return False, "Fichier trop lourd : 20 Mo au maximum."
        dossier = os.path.join(RACINE_FICHIERS, organisme, formation)
        os.makedirs(dossier, exist_ok=True)
        fichier = "%s-%s.pdf" % (_dt.datetime.now().strftime("%Y%m%d%H%M%S"), _nom_de_fichier(titre))
        with open(os.path.join(dossier, fichier), "wb") as f:
            f.write(donnees_pdf)
        adresse = ""
    c = _conn()
    c.execute("INSERT INTO espace_contenus (organisme, formation, genre, titre, description,"
              " adresse, fichier, ordre, ajoute_le) VALUES (?,?,?,?,?,?,?,?,?)",
              (organisme, formation, genre, titre, description, adresse, fichier,
               _prochain_ordre(organisme, formation), _maintenant()))
    c.commit()
    return True, "Ajouté."


def modifier(organisme, ident, titre=None, description=None):
    c = contenu(organisme, ident)
    if not c:
        return False, "Contenu introuvable."
    titre = c["titre"] if titre is None else titre.strip()
    if not titre:
        return False, "Donnez un titre."
    description = c["description"] if description is None else description.strip()
    _conn().execute("UPDATE espace_contenus SET titre=?, description=? WHERE id=?",
                    (titre, description, c["id"]))
    _conn().commit()
    return True, "Modifié."


def deplacer(organisme, ident, sens):
    """Monte (-1) ou descend (+1) un contenu dans sa formation."""
    c = contenu(organisme, ident)
    if not c:
        return False, "Contenu introuvable."
    liste = contenus(organisme, c["formation"])
    ids = [x["id"] for x in liste]
    i = ids.index(c["id"])
    j = i + (1 if sens > 0 else -1)
    if 0 <= j < len(ids):
        ids[i], ids[j] = ids[j], ids[i]
    con = _conn()
    for rang, x in enumerate(ids, 1):
        con.execute("UPDATE espace_contenus SET ordre=? WHERE id=?", (rang, x))
    con.commit()
    return True, ""


def retirer(organisme, ident):
    """Retire un contenu. LE PDF N'EST PAS DETRUIT : il va dans la corbeille de
    DFM, comme tout document retire (« on ne detruit pas »)."""
    c = contenu(organisme, ident)
    if not c:
        return False, "Contenu introuvable."
    if c["fichier"]:
        source = chemin_fichier(c)
        if source and os.path.exists(source):
            corbeille = os.path.join(CORBEILLE, organisme, c["formation"])
            os.makedirs(corbeille, exist_ok=True)
            os.replace(source, os.path.join(corbeille, c["fichier"]))
    _conn().execute("DELETE FROM espace_contenus WHERE id=?", (c["id"],))
    _conn().commit()
    return True, "Retiré."


def chemin_fichier(c):
    if not c or not c.get("fichier"):
        return ""
    nom = os.path.basename(c["fichier"])           # jamais de « ../ »
    return os.path.join(RACINE_FICHIERS, c["organisme"], c["formation"], nom)


# ---------------------------------------------------------------------------
# LES INVITATIONS
# ---------------------------------------------------------------------------
def a_inviter(organisme):
    """Les personnes a qui envoyer leurs identifiants : une inscription
    confirmee a une formation qui a du contenu, et jamais d'invitation encore.
    [(mail, [formations])]"""
    ouvertes = set(formations_ouvertes(organisme))
    if not ouvertes:
        return []
    deja = {c["mail"] for c in comptes(organisme) if c.get("invite_le")}
    par_mail = {}
    for adresse, f, _c, _l in inscriptions(organisme):
        if f in ouvertes and adresse not in deja:
            par_mail.setdefault(adresse, [])
            if f not in par_mail[adresse]:
                par_mail[adresse].append(f)
    return sorted(par_mail.items())


def message_lien(organisme, mail, lien, invitation=True):
    """Le mail qui porte le lien de premiere connexion (ou de nouveau mot de passe)."""
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    from email.mime.image import MIMEImage
    from html import escape
    import profil
    p = profil.charger(organisme) or {}
    marque = (p.get("marque") or p.get("organisme") or "").strip()
    couleur_bouton = couleur(p)
    prenom = prenom_de(organisme, mail)
    formations = [nom_formation(f) for f in formations_de(organisme, mail)]
    bonjour = "Bonjour %s," % escape(prenom) if prenom else "Bonjour,"
    if invitation:
        objet = "Votre espace apprenant %s" % marque
        intro = ("Votre espace apprenant est ouvert. Vous y retrouvez les vidéos et les "
                 "documents de votre formation, à revoir et à télécharger quand vous le "
                 "souhaitez, sans limite de durée.")
        bouton = "Choisir mon mot de passe"
        fin = ("Ce lien est valable 30 jours. Ensuite, vous vous connecterez avec votre "
               "adresse e-mail et le mot de passe que vous aurez choisi.")
    else:
        objet = "Votre lien de connexion %s" % marque
        intro = "Voici le lien demandé pour choisir un nouveau mot de passe."
        bouton = "Choisir un mot de passe"
        fin = ("Ce lien est valable deux heures. Si vous n'avez rien demandé, ignorez ce "
               "message : votre mot de passe actuel reste valable.")
    liste = ""
    if formations:
        liste = ("<p style=\"margin:0 0 18px\">Formation%s : <b>%s</b></p>"
                 % ("s" if len(formations) > 1 else "", escape(" · ".join(formations))))
    logo = None
    try:
        logo = profil.logo(organisme)
    except Exception:
        pass
    html = (
        "<!doctype html><html><body style=\"margin:0;background:#f6f4f1;padding:28px 12px;"
        "font:16px/1.6 -apple-system,'Segoe UI',Roboto,sans-serif;color:#222\">"
        "<div style=\"max-width:520px;margin:0 auto;background:#fff;border-radius:14px;"
        "padding:30px 28px\">"
        + ("<img src=\"cid:logo\" alt=\"%s\" style=\"max-height:56px;margin-bottom:20px\">"
           % escape(marque) if logo else "")
        + "<p style=\"margin:0 0 14px\">%s</p>" % bonjour
        + "<p style=\"margin:0 0 18px\">%s</p>" % intro
        + liste
        + "<p style=\"margin:0 0 22px\"><a href=\"%s\" style=\"display:inline-block;"
          "background:%s;color:#fff;text-decoration:none;padding:12px 22px;border-radius:9px;"
          "font-weight:600\">%s</a></p>" % (escape(lien, True), escape(couleur_bouton, True), bouton)
        + "<p style=\"margin:0 0 10px;font-size:14px;color:#555\">Votre identifiant : "
          "<b>%s</b></p>" % escape(mail)
        + "<p style=\"margin:0;font-size:14px;color:#555\">%s</p>" % fin
        + "<p style=\"margin:22px 0 0;font-size:14px;color:#555\">%s</p>" % escape(marque)
        + "</div></body></html>")
    message = MIMEMultipart("related")
    message["To"] = mail
    expediteur = ""
    try:
        import mails
        fiche = {"mail_contact": p.get("mail_contact") or "", "marque": marque,
                 "organisme": p.get("organisme") or ""}
        expediteur = mails.expediteur(fiche)
    except Exception:
        pass
    if expediteur:
        message["From"] = expediteur
    message["Subject"] = objet
    corps = MIMEMultipart("alternative")
    corps.attach(MIMEText(html, "html", "utf-8"))
    message.attach(corps)
    if logo:
        image = MIMEImage(logo)
        image.add_header("Content-ID", "<logo>")
        image.add_header("Content-Disposition", "inline", filename="logo.png")
        message.attach(image)
    return message


def adresse_publique(organisme):
    """L'adresse a laquelle les apprenants atteignent leur espace."""
    base = (os.environ.get("DFM_ESPACE_ADRESSE") or "").strip().rstrip("/")
    if base:
        return base
    return "https://163-172-8-49.nip.io/espace/%s" % organisme


# ---------------------------------------------------------------- l'interrupteur
# FERME PAR DEFAUT — 20/12/2026. Franck : « mets l'espace en ligne mais pas
# accessible ni utilise pour le moment ». Tant qu'un organisme n'a pas ouvert
# son espace, les pages des apprenants n'existent pas (404) et AUCUN lien ne
# part, ni par le bouton ni par « mot de passe oublie ». Le bureau, lui, peut
# deja deposer les contenus.

def est_ouvert(organisme):
    r = _conn().execute("SELECT ouvert FROM espace_reglages WHERE organisme=?",
                        (organisme,)).fetchone()
    return bool(r and r[0])


def ouvrir(organisme, ouvert):
    _conn().execute(
        "INSERT INTO espace_reglages (organisme, ouvert, change_le) VALUES (?,?,?) "
        "ON CONFLICT(organisme) DO UPDATE SET ouvert=excluded.ouvert, change_le=excluded.change_le",
        (organisme, 1 if ouvert else 0, _maintenant()))
    _conn().commit()


def envoyer_lien(organisme, mail, invitation=True):
    """Pose un lien et l'envoie. Leve si l'envoi echoue (le lien reste pose,
    sans dommage : il sera remplace au prochain essai)."""
    if not est_ouvert(organisme):
        raise RuntimeError("l'espace apprenants est fermé")
    import courrier
    duree = DUREE_INVITATION if invitation else DUREE_RENOUVELLEMENT
    jeton = preparer_lien(organisme, mail, duree, invitation=False)
    lien = "%s/mot-de-passe?jeton=%s" % (adresse_publique(organisme), jeton)
    courrier.envoyer(message_lien(organisme, mail, lien, invitation), organisme)
    if invitation:
        _conn().execute("UPDATE espace_comptes SET invite_le=? WHERE organisme=? AND mail=?",
                        (_maintenant(), organisme, normaliser(mail)))
        _conn().commit()
    return True


def inviter_tous(organisme, limite=None):
    """Envoie les identifiants a ceux qui ne les ont pas encore. Rend
    (envoyes, echecs[(mail, raison)])."""
    envoyes, echecs = 0, []
    for mail, _f in a_inviter(organisme)[:limite]:
        try:
            envoyer_lien(organisme, mail, invitation=True)
            envoyes += 1
        except Exception as e:
            echecs.append((mail, str(e)[:140]))
    return envoyes, echecs


def etat_formation(organisme, formation):
    """Pour l'ecran de gestion : combien ont droit, combien sont invites, actifs."""
    ayant_droit = sorted({a for a, f, _c, _l in inscriptions(organisme) if f == formation})
    cpt = {c["mail"]: c for c in comptes(organisme)}
    invites = [m for m in ayant_droit if (cpt.get(m) or {}).get("invite_le")]
    actifs = [m for m in ayant_droit if (cpt.get(m) or {}).get("active_le")]
    return {"ayant_droit": len(ayant_droit), "invites": len(invites), "actifs": len(actifs)}
