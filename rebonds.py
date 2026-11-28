# -*- coding: utf-8 -*-
"""Les mails qui ne sont pas arrives — 28/11/2026, demande de Franck.

POURQUOI CE MODULE EXISTE. L'adresse de Dr Anne Laure LY etait fausse. Son
accuse de reception, puis sa convention a signer, sont revenus en « Delivery
Status Notification (Failure) » dans la boite d'envoi de Smileclub. DFM
notait « Mail de signature envoye » et la croyait en train de signer. Seul
Franck, en lisant cette boite sur son telephone, a vu le retour.

CE QU'IL FAIT. Toutes les demi-heures, sur le serveur seulement, il lit EN
LECTURE SEULE la boite de reception de chaque organisme. Il passe par IMAP,
avec l'adresse et le mot de passe d'application deja ranges dans smtp.json
pour l'envoi. Il y cherche les avis de non-remise (mailer-daemon, postmaster).
Pour chaque echec DEFINITIF (code 5.x.x, « Action: failed ») dont l'adresse
est celle d'un inscrit, il :
    - le range dans rebonds.json (hors depot : ce sont des adresses) ;
    - l'ecrit au journal (« Mail non délivré ») ;
    - previent Franck par mail (alerte.prevenir) ;
    - le fait paraitre sur l'accueil, jusqu'a ce que l'adresse soit corrigee
      ou que Franck le marque regle.

CE QU'IL NE FAIT PAS.
    - Il ne touche pas a la boite : rien n'est lu, deplace ni efface aux yeux
      de Gmail (select en lecture seule, BODY.PEEK).
    - Il ne retient pas un retard (4.x.x, « Action: delayed ») : le serveur
      du destinataire reessaiera seul, et un retard sur deux finit par passer.
    - Il ne devine pas la bonne adresse. Une faute de frappe ne se corrige
      qu'aupres de la personne.
    - Il ne signale pas une adresse inconnue de DFM : la boite sert aussi aux
      mails ecrits a la main, qui ne regardent pas DFM.
"""
import email
import hashlib
import imaplib
import os
import re
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(DOSSIER, "rebonds.json")
JOURS_RELUS = 10
DELAI_IMAP = 20

# Le serveur IMAP qui va avec chaque serveur d'envoi. Seul Gmail est en
# service aujourd'hui ; les autres sont ceux que courrier.py sait deviner.
IMAP_DE = {
    "smtp.gmail.com": "imap.gmail.com",
    "smtp-mail.outlook.com": "outlook.office365.com",
    "smtp.office365.com": "outlook.office365.com",
    "smtp.mail.yahoo.com": "imap.mail.yahoo.com",
    "smtp.orange.fr": "imap.orange.fr",
    "smtp.free.fr": "imap.free.fr",
    "smtp.sfr.fr": "imap.sfr.fr",
    "smtp.laposte.net": "imap.laposte.net",
    "smtp.ionos.fr": "imap.ionos.fr",
}


def serveur():
    """Vrai sur le serveur en ligne (meme regle que bpf.serveur)."""
    return (os.environ.get("DFM_PROXY") or "").strip().lower() in ("1", "oui", "true")


# --------------------------------------------------------------------------
# Lire un avis de non-remise
# --------------------------------------------------------------------------
def _texte_entete(v):
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return str(v or "")


def cause(statut, diagnostic=""):
    """Ce qu'un code de retour veut dire, en francais."""
    s = (statut or "").strip()
    d = (diagnostic or "").lower()
    if s.startswith("5.1.1") or s.startswith("5.5.0") or "does not exist" in d \
            or "mailbox unavailable" in d or "user unknown" in d or "address not found" in d \
            or "no such user" in d or "recipient rejected" in d:
        return "cette adresse n'existe pas"
    if s.startswith("5.1.2") or s.startswith("5.4.4") or "domain" in d and "not found" in d:
        return "le domaine de cette adresse n'existe pas"
    if s.startswith("5.2.2") or "quota" in d or "mailbox full" in d:
        return "la boîte de la personne est pleine"
    if s.startswith("5.2.1") or "disabled" in d or "inactive" in d:
        return "cette boîte est désactivée"
    if s.startswith("5.7"):
        return "le serveur du destinataire a refusé le mail (filtrage)"
    return "le serveur du destinataire a refusé le mail"


def analyser(octets):
    """Les echecs DEFINITIFS que porte un avis de non-remise.

    Rend (echecs, objet_original, date_original) ; echecs est une liste de
    {"adresse", "statut", "diagnostic"}. Liste vide pour un retard ou pour un
    message qui n'est pas un avis de non-remise.
    """
    m = email.message_from_bytes(octets) if isinstance(octets, bytes) else email.message_from_string(octets)
    echecs, objet, date_orig = [], "", ""
    for p in m.walk():
        ct = p.get_content_type()
        if ct == "message/delivery-status":
            # Un bloc par destinataire, separes par une ligne vide.
            brut = p.as_string()
            for bloc in re.split(r"\n\s*\n", brut):
                adr = re.search(r"^Final-Recipient:\s*rfc822;\s*<?([^\s>]+)>?", bloc, re.I | re.M) \
                    or re.search(r"^Original-Recipient:\s*rfc822;\s*<?([^\s>]+)>?", bloc, re.I | re.M)
                if not adr:
                    continue
                action = (re.search(r"^Action:\s*(\S+)", bloc, re.I | re.M) or [None, ""])[1].lower()
                statut = (re.search(r"^Status:\s*(\S+)", bloc, re.I | re.M) or [None, ""])[1]
                diag = re.search(r"^Diagnostic-Code:\s*(.+(?:\n[ \t].+)*)", bloc, re.I | re.M)
                diag = re.sub(r"\s+", " ", diag.group(1)).strip() if diag else ""
                if action == "failed" or (statut.startswith("5") and action != "delayed"):
                    echecs.append({"adresse": adr.group(1).strip().lower(),
                                   "statut": statut, "diagnostic": diag[:240]})
        elif ct in ("message/rfc822", "text/rfc822-headers") and not objet:
            charge = p.get_payload()
            if isinstance(charge, list) and charge:
                objet = _texte_entete(charge[0].get("Subject"))
                date_orig = charge[0].get("Date") or ""
            else:
                t = p.get_payload(decode=True) or b""
                entetes = email.message_from_bytes(t) if isinstance(t, bytes) else email.message_from_string(t)
                objet = _texte_entete(entetes.get("Subject"))
                date_orig = entetes.get("Date") or ""
    if not echecs:
        # Quelques serveurs ne joignent pas de rapport normalise mais posent
        # l'en-tete X-Failed-Recipients. On ne le croit que pour un echec
        # annonce comme tel : un « Delay » le porte aussi parfois.
        x = m.get("X-Failed-Recipients") or ""
        sujet = _texte_entete(m.get("Subject")).lower()
        if x and ("failure" in sujet or "undeliver" in sujet or "non remis" in sujet
                  or "échec" in sujet or "echec" in sujet or "returned" in sujet):
            for a in re.split(r"[,\s]+", x):
                if "@" in a:
                    echecs.append({"adresse": a.strip().lower(), "statut": "", "diagnostic": ""})
    vus, uniques = set(), []
    for e in echecs:
        if e["adresse"] not in vus:
            vus.add(e["adresse"])
            uniques.append(e)
    return uniques, objet, date_orig


# --------------------------------------------------------------------------
# Relever une boite
# --------------------------------------------------------------------------
def _identifiants(organisme):
    try:
        import courrier
        r = courrier.reglages(organisme) or {}
    except Exception:
        return None
    hote = IMAP_DE.get((r.get("serveur") or "").strip().lower())
    ident = r.get("identifiant") or r.get("adresse") or ""
    mot = r.get("mot_de_passe") or ""
    if not (hote and ident and mot):
        return None
    return hote, ident, mot


def relever(organisme, jours=JOURS_RELUS, deja=()):
    """Les avis de non-remise des `jours` derniers jours. Rend une liste de dicts.

    `deja` : identifiants deja ranges, qu'on ne relit pas en entier.
    """
    ids = _identifiants(organisme)
    if not ids:
        return []
    hote, ident, mot = ids
    depuis = (datetime.now() - timedelta(days=jours)).strftime("%d-%b-%Y")
    trouves = []
    M = imaplib.IMAP4_SSL(hote, 993, timeout=DELAI_IMAP)
    try:
        M.login(ident, mot)
        M.select("INBOX", readonly=True)
        typ, num = M.search(None, '(SINCE "%s" OR FROM "mailer-daemon" FROM "postmaster")' % depuis)
        for n in (num[0] or b"").split():
            typ, h = M.fetch(n, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID DATE SUBJECT)])")
            entete = email.message_from_bytes(h[0][1])
            cle = (entete.get("Message-ID") or "").strip() or hashlib.sha1(h[0][1]).hexdigest()
            if cle in deja:
                continue
            typ, d = M.fetch(n, "(BODY.PEEK[])")
            echecs, objet, date_orig = analyser(d[0][1])
            try:
                le = parsedate_to_datetime(entete.get("Date")).astimezone().strftime("%d/%m/%Y %H:%M")
            except Exception:
                le = datetime.now().strftime("%d/%m/%Y %H:%M")
            try:
                envoye = parsedate_to_datetime(date_orig).astimezone().strftime("%d/%m/%Y %H:%M")
            except Exception:
                envoye = ""
            trouves.append({"id": cle, "organisme": organisme, "le": le, "objet": objet,
                            "envoye_le": envoye,
                            "echecs": [e for e in echecs if e["adresse"] != ident.lower()]})
    finally:
        try:
            M.logout()
        except Exception:
            pass
    return trouves


# --------------------------------------------------------------------------
# Le registre
# --------------------------------------------------------------------------
def registre():
    import fichiers
    return fichiers.lire(FICHIER, {}) or {}


def _inscrits_de(organisme):
    """{adresse: [(code, ligne), ...]} pour toutes les sessions de l'organisme."""
    import sessions as _s
    import suivi
    par = {}
    for code in list(_s.SESSIONS):
        try:
            if (_s.organisme_de(code) or "") != organisme:
                continue
            for l in suivi.lire_lignes_de(code):
                a = (l.get("mail") or "").strip().lower()
                if a:
                    par.setdefault(a, []).append((code, l))
        except Exception:
            continue
    return par


def guetter(organismes=("mon-organisme", "dsf"), lire=None, inscrits=None):
    """Un tour : releve chaque boite, range et signale le neuf. Rend le nombre
    d'echecs nouveaux qui concernent un inscrit.

    `lire` et `inscrits` remplacent la boite et le suivi dans les essais.
    """
    import fichiers
    neufs = 0
    for org in organismes:
        deja = set(registre())
        try:
            avis = (lire or relever)(org, deja=deja)
        except Exception as e:
            print("   (boite de %s illisible : %s)" % (org, str(e)[:120]))
            continue
        avis = [a for a in avis if a["id"] not in deja]
        if not avis:
            continue
        connus = (inscrits(org) if inscrits else _inscrits_de(org))
        for a in avis:
            touches = []
            for e in a["echecs"]:
                for code, l in connus.get(e["adresse"], []):
                    touches.append((e, code, l))
            with fichiers.modifier(FICHIER, {}) as d:
                d[a["id"]] = {"organisme": org, "le": a["le"], "objet": a["objet"],
                              "envoye_le": a.get("envoye_le") or "",
                              "echecs": a["echecs"], "inscrits": bool(touches),
                              "releve_le": datetime.now().strftime("%d/%m/%Y %H:%M"),
                              "regle_le": ""}
            for e, code, l in _la_bonne_inscription(touches, a["objet"]):
                neufs += 1
                _signaler(org, a, e, code, l)
    return neufs


def _la_bonne_inscription(touches, objet):
    """Une seule inscription par adresse : celle que le mail concernait.

    Une meme personne peut etre inscrite a deux sessions. L'objet du mail
    revenu nomme presque toujours la formation (« Convention a signer ·
    Masterclass Composite ») ; a defaut, on prend une inscription en cours.
    """
    import sessions as _s
    par_adresse = {}
    for e, code, l in touches:
        par_adresse.setdefault(e["adresse"], []).append((e, code, l))
    objet = (objet or "").lower()
    retenues = []
    for adresse, cas in par_adresse.items():
        def score(c):
            e, code, l = c
            try:
                S = _s.session(code)
            except Exception:
                S = {}
            noms = [x.lower() for x in (S.get("nom_formation"), S.get("titre_complet")) if x]
            return (any(n in objet for n in noms), not l.get("annule_le"), code)
        retenues.append(max(cas, key=score))
    return retenues


def _signaler(org, avis, echec, code, ligne):
    import journal
    qui = ((ligne.get("prenom") or "") + " " + (ligne.get("nom") or "")).strip() or echec["adresse"]
    pourquoi = cause(echec["statut"], echec["diagnostic"])
    objet = avis["objet"] or "un mail"
    try:
        journal.ecrire("Mail non délivré", qui,
                       "%s — « %s » — %s" % (echec["adresse"], objet, pourquoi), "", code)
    except Exception:
        pass
    try:
        import alerte
        import sessions as _s
        S = _s.session(code)
        titre = S.get("titre_complet") or S.get("nom_formation") or code
        tel = (ligne.get("telephone") or "").strip()
        alerte.prevenir(
            "rebond-%s" % echec["adresse"],
            "DFM : un mail n'a pas pu être remis à %s" % qui,
            ["Le mail « %s », envoyé le %s à <b>%s</b> (%s), n'a pas été remis : <b>%s</b>."
             % (objet, avis.get("envoye_le") or avis["le"], qui, echec["adresse"], pourquoi),
             "Inscription concernée : %s (%s)." % (titre, S.get("date_texte") or ""),
             ] + (["Réponse du serveur : <span style=\"color:#6b7280\">%s</span>" % echec["diagnostic"]]
                  if echec["diagnostic"] else []),
            # UN MAIL PAR ADRESSE ET PAR SEMAINE : deux mails revenus pour la
            # meme adresse (accuse puis convention) disent la meme chose.
            organisme=org, heures=24 * 7, signature="rebond-%s" % echec["adresse"],
            quoi_faire=("Contacter la personne%s pour obtenir la bonne adresse. Une fois l'adresse "
                        "corrigée, les mails qui ne sont pas arrivés sont à renvoyer."
                        % ((" au " + tel) if tel else "")),
            pied="Message automatique de DFM, envoyé quand un mail adressé à un inscrit revient "
                 "en non-remise.")
    except Exception:
        pass


# --------------------------------------------------------------------------
# Ce qui reste a traiter
# --------------------------------------------------------------------------
def en_cours():
    """{adresse: [echec, ...]} des echecs non regles, avec organisme, date,
    objet et cause. Une adresse qui n'est plus celle d'aucun inscrit (corrigee)
    disparait d'elle-meme : c'est a l'appelant de croiser avec le suivi."""
    par = {}
    for cle, r in registre().items():
        if r.get("regle_le") or not r.get("inscrits"):
            continue
        for e in r.get("echecs") or []:
            par.setdefault(e["adresse"], []).append({
                "id": cle, "organisme": r.get("organisme") or "",
                "le": r.get("envoye_le") or r.get("le") or "",
                "objet": r.get("objet") or "", "statut": e.get("statut") or "",
                "cause": cause(e.get("statut"), e.get("diagnostic")),
                "diagnostic": e.get("diagnostic") or ""})
    return par


def regler(adresse, organisme, par=""):
    """Marque reglees toutes les non-remises de cette adresse. Rend leur nombre."""
    import fichiers
    adresse = (adresse or "").strip().lower()
    n = 0
    with fichiers.modifier(FICHIER, {}) as d:
        for cle, r in d.items():
            if r.get("regle_le") or (r.get("organisme") or "") != organisme:
                continue
            if any(e.get("adresse") == adresse for e in r.get("echecs") or []):
                r["regle_le"] = datetime.now().strftime("%d/%m/%Y %H:%M")
                r["regle_par"] = par
                n += 1
    return n
