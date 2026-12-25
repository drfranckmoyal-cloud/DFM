# -*- coding: utf-8 -*-
"""Les tests de DFM. A lancer avant tout deploiement.

    venv/bin/python tests.py

POURQUOI CE FICHIER EXISTE, ET CE QU'IL AURAIT EVITE. Le 17/10/2026, une
modification de l'import des demandes a laisse un deballage de tuple a quatre
elements la ou il en fallait cinq. Le fichier COMPILAIT parfaitement, donc
deployer.sh l'a envoye sans rien dire. Resultat : l'import echouait pour tout
le monde, et Talia GUEZ, inscrite le 18/10 a 11h56, est restee un jour sans
fiche. Franck ne l'a su qu'en lisant un bandeau d'alerte.

UN TEST QUI FAIT TOURNER L'IMPORT POUR DE VRAI aurait echoue en trois
secondes, sur le Mac, avant l'envoi. C'est tout l'objet de ce fichier : la
syntaxe ne prouve rien, seul le passage prouve.

CE QUE CES TESTS NE TOUCHENT PAS : ni la base de Franck, ni Google, ni
Supabase, ni un seul mail. Base temporaire, portes reseau bouchees. Un test
qui ecrirait dans les vraies donnees serait pire que pas de test.
"""
import io
import json
import os
import sys
import tempfile

# LA VRAIE PORTE D'ENVOI, CAPTUREE AVANT QUE LES TESTS NE LA REMPLACENT.
# Plusieurs d'entre eux posent « courrier.envoyer = faux_envoi » et ne le
# remettent pas : celui qui veut eprouver la vraie porte ne la retrouverait
# plus. On la garde ici, au chargement, avant qu'aucun test n'ait tourne.
import courrier as _courrier
_ENVOYER_REEL = _courrier.envoyer

DOSSIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DOSSIER)
os.chdir(DOSSIER)

_ECHECS = []
_FAITS = [0]


def verifier(nom, condition, vu=""):
    _FAITS[0] += 1
    if condition:
        print("    ok   %s" % nom)
    else:
        print("    RATE %s%s" % (nom, ("  -> " + str(vu)) if vu != "" else ""))
        _ECHECS.append(nom)


def _corps_html(message):
    """Le texte HTML d'un mail, quel que soit son emboitement.

    Les mails de DFM sont des multipart « related » qui contiennent un
    multipart « alternative » qui contient le HTML. Demander le contenu du
    premier niveau rend None — erreur commise deux fois en ecrivant ces tests.
    """
    for part in message.walk():
        if part.get_content_type() == "text/html":
            charge = part.get_payload(decode=True)
            if charge:
                return charge.decode("utf-8", "replace")
    return ""


def _isoler():
    """Base temporaire et portes reseau bouchees. Rien ne sort de ce test."""
    import connexion
    connexion.service_sheets = lambda *a, **k: None
    connexion.service_drive = lambda *a, **k: None
    import base
    base.CHEMIN = os.path.join(tempfile.mkdtemp(prefix="dfm-test-"), "essai.db")
    base._SCHEMA_POSE.clear()
    if hasattr(base._LOCAL, "conn"):
        del base._LOCAL.conn
    import suivi, journal, miroir
    suivi.service_sheets = lambda *a, **k: None
    journal.service_sheets = lambda *a, **k: None
    miroir.deposer = lambda *a, **k: 0        # le classeur ne nous interesse pas ici
    journal.ecrire = lambda *a, **k: None
    return base


FICHE = {
    "code": "essai-test26", "nom_formation": "Essai", "titre_complet": "Essai",
    "organisme": "mon-organisme", "onglet_suivi": "Essai", "sheet_suivi": "FEUILLE-ESSAI",
    "places_max": 3, "tarif": "975", "date_texte": "1 et 2 mars 2027",
    "date_debut": "2027-03-01", "date_fin": "2027-03-02",
}


def _demande(nom, prenom, mail, demande="Je confirme ma demande d'inscription", ident=None):
    return {"id": ident if ident is not None else abs(hash(mail)) % 100000,
            "nom": nom, "prenom": prenom, "mail": mail, "telephone": "06 00 00 00 00",
            "ville": "Paris", "fonction": "Chirurgien-dentiste", "demande": demande,
            "connu_par": "", "dejeuner": "Oui", "restrictions": "", "image": "", "pmr": "Non",
            "code_session": FICHE["code"], "organisme": "mon-organisme",
            "horodateur": _maintenant_iso()}


def _maintenant_iso():
    """L'horodateur d'une demande qui ARRIVE MAINTENANT.

    IL ETAIT ECRIT EN DUR — « 2026-10-18T09:56:44 ». Le 24/10 la suite passait,
    le 25/10 quatre controles tombaient : l'accuse de reception ecarte les
    demandes de plus de sept jours (accuser_reception.JOURS_MAX), et la date
    gravee venait de les depasser. Un test qui pourrit avec le calendrier
    finit par accuser le code a sa place.
    """
    from datetime import datetime as _dt, timezone as _tz
    return _dt.now(_tz.utc).isoformat()


def tests_import():
    """L'IMPORT DES DEMANDES. Le coeur du metier : une personne qui s'inscrit
    doit avoir une fiche, et une demande sans fiche ne doit JAMAIS etre
    marquee comme reprise."""
    print("\n  L'IMPORT DES DEMANDES")
    _isoler()
    import importer_demandes as imp
    import inscription as I
    import invitations as inv
    import sessions as _s
    import suivi

    _s.SESSIONS[FICHE["code"]] = dict(FICHE)
    _s.session = lambda c=None: dict(FICHE)
    _s.etat = lambda c=None: {"statut_session": "ouverte"}
    suivi.session = lambda c=None: dict(FICHE)
    suivi.rafraichir_statuts = lambda *a, **k: None
    marquees = []
    I.marquer_importee = lambda ident: marquees.append(ident)
    inv.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-inv-"), "invitations.json")

    # 1. LE CAS ORDINAIRE — c'est celui qui etait casse le 18/10.
    cree = imp.traiter(FICHE["code"], [_demande("GUEZ", "Talia", "talia@essai.test", ident=22)])
    lignes = suivi.lire_lignes_de(FICHE["code"])
    verifier("une demande donne une fiche", cree == 1 and len(lignes) == 1, (cree, len(lignes)))
    if lignes:
        l = lignes[0]
        verifier("le nom est repris", l["nom"] == "GUEZ", l["nom"])
        verifier("le mail est repris", l["mail"] == "talia@essai.test", l["mail"])
        verifier("la fonction est reprise", l["fonction"] == "Chirurgien-dentiste")
        verifier("le montant du est celui de la session", l["montant_du"] == "975", l["montant_du"])
        verifier("elle n'est pas invitee", not l["invite_le"])
        verifier("elle n'est pas en file d'attente", not l["file_attente_le"])
    verifier("la demande est marquee reprise", marquees == [22], marquees)

    # 2. PAS DEUX FOIS LA MEME PERSONNE
    del marquees[:]
    cree = imp.traiter(FICHE["code"], [_demande("GUEZ", "Talia", "talia@essai.test", ident=22)])
    verifier("une demande deja reprise ne cree pas de doublon",
             cree == 0 and len(suivi.lire_lignes_de(FICHE["code"])) == 1)
    verifier("et elle est remarquee, pour ne pas revenir sans fin", marquees == [22], marquees)

    # 3. UNE DEMANDE DE RAPPEL N'EST PAS UNE INSCRIPTION
    del marquees[:]
    imp.traiter(FICHE["code"], [_demande("DURAND", "Jean", "jean@essai.test",
                                         demande="Je souhaite un recontact", ident=23)])
    jean = next((l for l in suivi.lire_lignes_de(FICHE["code"]) if l["nom"] == "DURAND"), None)
    verifier("une demande de rappel donne quand meme une fiche", jean is not None)
    if jean:
        verifier("et elle n'est pas mise en file d'attente", not jean["file_attente_le"])

    # 4. UN INVITE NAIT INVITE, SANS SOMME A PAYER
    del marquees[:]
    inv.poser(FICHE["code"], "Cadeau@Essai.Test", par="Franck")
    imp.traiter(FICHE["code"], [_demande("CADEAU", "Alice", "cadeau@essai.test", ident=24)])
    alice = next((l for l in suivi.lire_lignes_de(FICHE["code"]) if l["nom"] == "CADEAU"), None)
    verifier("l'invitee a une fiche", alice is not None)
    if alice:
        verifier("elle est marquee invitee", bool(alice["invite_le"]), alice["invite_le"])
        verifier("elle ne doit rien", alice["montant_du"] == "0", alice["montant_du"])
    verifier("l'invitation est consommee", inv.pour(FICHE["code"], "cadeau@essai.test") is None)

    # 5. SESSION PLEINE : FILE D'ATTENTE, mais la fiche existe
    #    Trois places. Talia et Alice comptent ; Jean, qui demande un rappel, ne
    #    compte pas. Il faut donc une troisieme inscrite avant que Paul deborde.
    del marquees[:]
    imp.traiter(FICHE["code"], [_demande("PLEIN", "Sophie", "sophie@essai.test", ident=30)])
    sophie = next((l for l in suivi.lire_lignes_de(FICHE["code"]) if l["nom"] == "PLEIN"), None)
    verifier("la 3e inscrite entre encore", sophie is not None and not sophie["file_attente_le"])
    imp.traiter(FICHE["code"], [_demande("TARD", "Paul", "paul@essai.test", ident=25)])
    paul = next((l for l in suivi.lire_lignes_de(FICHE["code"]) if l["nom"] == "TARD"), None)
    verifier("la 4e, elle, a quand meme une fiche", paul is not None)
    if paul:
        verifier("et elle est en file d'attente", bool(paul["file_attente_le"]),
                 paul["file_attente_le"])

    # 5 bis. UN PROMU N'EST PLUS EN FILE D'ATTENTE. Fiona CHETOUANE a recu
    #        « vous etes en file d'attente » une minute avant sa convention,
    #        parce que la selection ignorait la promotion.
    lignes_fa = suivi.lire_lignes_de(FICHE["code"])
    paul = next(l for l in lignes_fa if l["nom"] == "TARD")
    suivi.ecrire(paul["_numero"], "promu_le", "21/10/2026 09:00", FICHE["code"])
    relu = next(l for l in suivi.lire_lignes_de(FICHE["code"]) if l["nom"] == "TARD")
    a_prevenir = [l for l in suivi.lire_lignes_de(FICHE["code"])
                  if l["file_attente_le"] and not l["mail_attente_le"]
                  and not l["promu_le"] and not l["annule_le"]]
    verifier("la promotion est enregistree", bool(relu["promu_le"]), relu["promu_le"])
    verifier("et un promu n'est plus prevenu qu'il attend",
             all(l["nom"] != "TARD" for l in a_prevenir),
             [l["nom"] for l in a_prevenir])

    # 6. LE PLUS IMPORTANT : SI L'ECRITURE RATE, RIEN N'EST MARQUE.
    #    C'est ce qui a sauve Talia GUEZ : sa demande revenait a chaque passage.
    del marquees[:]
    del imp.ECHECS[:]
    vrai = suivi.ajouter_plusieurs
    suivi.ajouter_plusieurs = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("panne simulee"))
    cree = imp.traiter(FICHE["code"], [_demande("PERDU", "Marie", "marie@essai.test", ident=26)])
    suivi.ajouter_plusieurs = vrai
    verifier("une ecriture ratee ne cree rien", cree == 0, cree)
    verifier("et NE MARQUE PAS la demande : elle reviendra", marquees == [], marquees)
    verifier("et l'echec est declare au traitement", len(imp.ECHECS) == 1, imp.ECHECS)


def tests_montant_attendu():
    """CE QU'UNE PERSONNE DOIT. Deux erreurs en une journee le 17/10 :
    reclamer 975 euros a une invitee, puis cesser de reclamer a qui devait."""
    print("\n  LE MONTANT DU PAR UNE PERSONNE")
    _isoler()
    import suivi
    cas = [("un invite ne doit rien", {"invite_le": "17/10/2026"}, "975", 0.0),
           ("un montant vide vaut le tarif", {"montant_du": ""}, "975", 975.0),
           ("un montant ecrit est respecte", {"montant_du": "500"}, "975", 500.0),
           ("un zero ecrit est un zero", {"montant_du": "0"}, "975", 0.0),
           ("le format francais se lit", {"montant_du": "1 234,50 €"}, "975", 1234.5)]
    for nom, ligne, tarif, attendu in cas:
        vu = suivi.montant_attendu(ligne, tarif)
        verifier(nom, abs(vu - attendu) < 0.001, vu)


def tests_file_du_classeur():
    """LA FILE DES COPIES VERS LE CLASSEUR : l'ordre, et la survie."""
    print("\n  LA FILE DES COPIES VERS LE CLASSEUR")
    base = _isoler()
    import miroir
    import importlib
    importlib.reload(miroir)            # on veut le vrai deposer, pas le bouchon
    # AUCUN FIL DE FOND PENDANT UN TEST. Sinon il vide la file en meme temps
    # qu'on la mesure, et le test devient une loterie : c'est exactement ce
    # qui l'a fait echouer a sa premiere ecriture. Ici, on vide a la main.
    miroir.demarrer = lambda: None
    passages, casse = [], {"actif": False}
    miroir._executer = lambda f, d: (_ for _ in ()).throw(RuntimeError("Google absent")) \
        if casse["actif"] else passages.append((f, d))
    for i in range(4):
        miroir.deposer("mon-organisme", "F", [{"range": "A%d" % i, "values": [[i]]}])
    faites, restantes, _souci = miroir.rattraper()
    verifier("les copies partent", faites == 4 and restantes == 0, (faites, restantes))
    verifier("dans l'ordre du depot",
             [p[1][0]["range"] for p in passages] == ["A0", "A1", "A2", "A3"])
    casse["actif"] = True
    miroir.deposer("mon-organisme", "F", [{"range": "B1", "values": [["x"]]}])
    faites, restantes, souci = miroir.rattraper()
    verifier("une copie qui echoue reste en file", restantes == 1, restantes)
    verifier("et le souci est connu", bool(souci), souci)
    casse["actif"] = False
    base.fermer()
    base._SCHEMA_POSE.clear()
    if hasattr(base._LOCAL, "conn"):
        del base._LOCAL.conn
    verifier("elle survit a un redemarrage", base.miroir_etat()["attente"] == 1)
    faites, restantes, _ = miroir.rattraper()
    verifier("et elle part ensuite", faites == 1 and restantes == 0, (faites, restantes))


def tests_alerte_inscriptions():
    """L'ALERTE QUI VIENT CHERCHER FRANCK. Le 19/10/2026 : « si je n'avais pas
    lu la banderole d'erreur je n'aurais jamais su qu'elle etait inscrite »."""
    print("\n  L'ALERTE PAR MAIL DU CONTROLE DES INSCRIPTIONS")
    _isoler()
    import courrier
    import profil
    import verifier_inscriptions as v

    envoyes = []
    courrier.envoyer = lambda message, organisme: envoyes.append(
        {"a": message["To"], "objet": message["Subject"],
         "corps": _corps_html(message), "of": organisme})
    profil.charger = lambda i: {"mail_contact": "contact-%s@essai.test" % i,
                                "marque": "Marque " + i}
    v.MEMOIRE = os.path.join(tempfile.mkdtemp(prefix="dfm-alerte-"), "etat.json")

    soucis = ["Talia GUEZ <t@essai.test> a demandé usures-fev27 — pas encore reprise"]
    partis = v._prevenir(soucis, {"mon-organisme": soucis})
    verifier("l'alerte part", len(envoyes) == 1, len(envoyes))
    if envoyes:
        m = envoyes[0]
        verifier("a l'adresse de contact de l'organisme",
                 m["a"] == "contact-mon-organisme@essai.test", m["a"])
        verifier("l'objet dit ce qui se passe", "sans fiche" in m["objet"], m["objet"])
        verifier("le nom de la personne y est", "Talia GUEZ" in m["corps"])
        verifier("elle dit qu'aucun courrier ne partira",
                 "aucun courrier ne leur partira" in m["corps"])
        verifier("sous l'identite du bon organisme", m["of"] == "mon-organisme", m["of"])

    # PAS DEUX FOIS LA MEME ALERTE : le controle passe toutes les dix minutes.
    signature = "|".join(sorted(soucis))
    v._noter_alerte(signature)
    verifier("la meme alerte ne repart pas dans les six heures",
             v._deja_alerte(signature) is True)
    verifier("mais une liste differente, si",
             v._deja_alerte(signature + "|un autre") is False)
    v._oublier_alerte()
    verifier("et quand l'ecart est resorbe, la memoire est effacee",
             v._deja_alerte(signature) is False)

    # DEUX ORGANISMES, DEUX DESTINATAIRES : le cloisonnement vaut aussi pour
    # les alertes.
    del envoyes[:]
    v._prevenir(soucis * 2, {"mon-organisme": soucis, "dsf": soucis})
    verifier("chaque organisme recoit la sienne", len(envoyes) == 2, len(envoyes))
    verifier("et jamais celle du voisin",
             sorted(m["a"] for m in envoyes)
             == ["contact-dsf@essai.test", "contact-mon-organisme@essai.test"],
             [m["a"] for m in envoyes])


def tests_accuse_reception():
    """L'ACCUSE DE RECEPTION. Le seul courrier qui ne depende de rien : ni du
    suivi, ni du classeur. Il aurait fonctionne le 18/10 avec le code casse."""
    print("\n  L'ACCUSE DE RECEPTION A L'INSCRITE")
    _isoler()
    import accuser_reception as ar
    import courrier
    import inscription as I
    import journal
    import mails as _mails
    import profil
    import sessions as _s

    _s.SESSIONS[FICHE["code"]] = dict(FICHE)
    _s.session = lambda c=None: dict(FICHE)
    _s.organisme_de = lambda c=None: "mon-organisme"
    profil.logo = lambda o=None: None
    journal.ecrire = lambda *a, **k: None
    envoyes = []
    casse = {"actif": False}

    def faux_envoi(message, organisme):
        if casse["actif"]:
            raise RuntimeError("Gmail indisponible (essai)")
        envoyes.append({"a": message["To"], "objet": message["Subject"],
                        "corps": _corps_html(message)})
    courrier.envoyer = faux_envoi
    ar.REGISTRE = os.path.join(tempfile.mkdtemp(prefix="dfm-ar-"), "registre.json")
    ar.SIMULATION = False       # il envoie par defaut ; on l'explicite ici

    anciennes = [_demande("ANCIEN", "Paul", "paul@essai.test", ident=1)]
    I._sb = lambda chemin: list(anciennes)

    # 1. PREMIER PASSAGE : on prend date, on n'ecrit a personne.
    ar.main()
    verifier("au premier passage, aucun mail", envoyes == [], envoyes)
    verifier("mais les demandes connues sont enregistrees",
             ar._registre() == {"1"}, ar._registre())

    # 2. UNE NOUVELLE DEMANDE EST ACCUSEE
    anciennes.append(_demande("GUEZ", "Talia", "talia@essai.test", ident=2))
    ar.main()
    verifier("la nouvelle demande recoit un accuse", len(envoyes) == 1, len(envoyes))
    if envoyes:
        m = envoyes[0]
        verifier("adresse a la bonne personne", m["a"] == "talia@essai.test", m["a"])
        verifier("l'objet dit que c'est arrive", "bien arriv" in m["objet"], m["objet"])
        verifier("son prenom y est", "Talia" in m["corps"])
        verifier("le titre de la formation y est", "Essai" in m["corps"])
        verifier("et LA PHRASE QUI SAUVE : relancer si rien n'arrive",
                 "d'ici une semaine" in m["corps"])
        verifier("aucune balise oubliee", "{{" not in m["corps"])

    # 3. PAS DEUX FOIS
    del envoyes[:]
    ar.main()
    verifier("un accuse ne part jamais deux fois", envoyes == [], envoyes)

    # 4. UNE DEMANDE TROP VIEILLE N'EST PAS ACCUSEE SIX MOIS APRES
    vieille = _demande("VIEUX", "Jean", "jean@essai.test", ident=3)
    vieille["horodateur"] = "2026-01-05T10:00:00+00:00"
    anciennes.append(vieille)
    ar.main()
    verifier("une demande de plus de sept jours n'est pas accusee", envoyes == [], envoyes)
    verifier("mais elle est enregistree, pour ne plus etre reexaminee",
             "3" in ar._registre())

    # 5. UNE SESSION INCONNUE N'EMPECHE PAS D'ACCUSER : la personne n'y est pour rien
    del envoyes[:]
    orpheline = _demande("ORPHELIN", "Lea", "lea@essai.test", ident=4)
    orpheline["code_session"] = "session-disparue"
    anciennes.append(orpheline)
    ar.main()
    verifier("une demande sur session inconnue est accusee quand meme",
             len(envoyes) == 1, len(envoyes))

    # 6. LE PLUS IMPORTANT : UN ENVOI RATE N'EST PAS ENREGISTRE.
    del envoyes[:]
    casse["actif"] = True
    anciennes.append(_demande("RATE", "Marie", "marie@essai.test", ident=5))
    ar.main()
    casse["actif"] = False
    verifier("un envoi rate ne compte pas comme accuse", "5" not in ar._registre(),
             ar._registre())
    ar.main()
    verifier("et il repart au passage suivant", len(envoyes) == 1, len(envoyes))


def tests_connexion_perimee():
    """LA BASE QUI SE CASSE SOUS LES PIEDS DU PROCESSUS.

    Incident du 20/10/2026 : six heures de « database disk image is malformed »
    a chaque lecture, plus aucun inscrit a l'ecran, alors que le FICHIER etait
    sain — c'etait la connexion du processus qui etait morte. Une relance a
    tout remis, mais personne n'etait la pour relancer."""
    print("\n  UNE CONNEXION PERIMEE SE REMPLACE TOUTE SEULE")
    import sqlite3
    base = _isoler()
    base.suivi_ajouter("mon-organisme", "essai", {"nom": "DURAND"})
    verifier("la lecture marche au depart",
             len(base.suivi_lire("mon-organisme", "essai")) == 1)

    class ConnexionMorte:
        """Se plaint comme SQLite quand le fichier a change sous elle."""
        def execute(self, *a, **k):
            raise sqlite3.DatabaseError("database disk image is malformed")
        def commit(self):
            raise sqlite3.DatabaseError("database disk image is malformed")
        def close(self):
            pass

    depart = base._RECYCLAGES[0]
    base._LOCAL.conn = ConnexionMorte()
    lignes = base.suivi_lire("mon-organisme", "essai")
    verifier("malgre une connexion morte, la lecture aboutit", len(lignes) == 1, lignes)
    verifier("et la connexion a bien ete remplacee",
             base._RECYCLAGES[0] == depart + 1, base._RECYCLAGES[0] - depart)

    # suivi_poser MET A JOUR la ligne, il n'en cree pas une seconde : on
    # verifie donc que le champ a bien change, pas qu'une ligne s'est ajoutee.
    # suivi_lire rend [(numero, {champs}), ...]
    numero = base.suivi_lire("mon-organisme", "essai")[0][0]
    base._LOCAL.conn = ConnexionMorte()
    base.suivi_poser("mon-organisme", "essai", numero, {"nom": "MARTIN"})
    champs = dict(base.suivi_lire("mon-organisme", "essai"))[numero]
    verifier("une ECRITURE aussi se rejoue", champs.get("nom") == "MARTIN", champs)

    # UNE VRAIE ERREUR NE DOIT PAS ETRE AVALEE : on ne rejoue que la connexion
    # perimee, pas un defaut de code.
    class ConnexionBancale:
        def execute(self, *a, **k):
            raise sqlite3.DatabaseError("no such table: inexistante")
        def commit(self):
            pass
        def close(self):
            pass
    base._LOCAL.conn = ConnexionBancale()
    remontee = False
    try:
        base.suivi_lire("mon-organisme", "essai")
    except sqlite3.DatabaseError:
        remontee = True
    base._jeter()
    verifier("une autre erreur de base remonte, elle n'est pas cachee", remontee)
    verifier("la lecture remarche apres",
             len(base.suivi_lire("mon-organisme", "essai")) == 1)


def tests_guet_de_sante():
    """DFM CRIE-T-IL QUAND IL NE LIT PLUS SES DONNEES ?

    Le 20/10/2026, il est reste muet six heures. Ce guet est la pour que ca ne
    se reproduise pas."""
    print("\n  LE GUET DE SANTE DE LA BASE")
    base = _isoler()
    import alerte
    import planificateur as plan

    appels = []
    alerte.prevenir = lambda cle, objet, paras, **k: appels.append(
        {"cle": cle, "objet": objet, "paras": paras, "quoi": k.get("quoi_faire", "")}) or "contact@essai.test"
    oublis = []
    alerte.oublier = lambda cle: oublis.append(cle)

    # 1. TOUT VA BIEN : pas d'alerte, et la memoire est effacee.
    plan._guetter_sante()
    verifier("base lisible : aucune alerte", appels == [], appels)
    verifier("et la memoire de l'alerte est effacee", "base-illisible" in oublis, oublis)

    # 2. LA BASE NE REPOND PLUS : on ecrit a Franck.
    import sqlite3
    vrai = base.suivi_compte
    base.suivi_compte = lambda *a, **k: (_ for _ in ()).throw(
        sqlite3.DatabaseError("database disk image is malformed"))
    del appels[:]
    plan._guetter_sante()
    base.suivi_compte = vrai
    verifier("base illisible : une alerte part", len(appels) == 1, len(appels))
    if appels:
        a = appels[0]
        verifier("sous la bonne cle", a["cle"] == "base-illisible", a["cle"])
        verifier("l'objet est explicite", "ne répond plus" in a["objet"], a["objet"])
        verifier("elle dit que les inscrits n'apparaissent plus",
                 any("inscrits" in p for p in a["paras"]))
        verifier("elle rassure sur les donnees",
                 any("Rien n'est perdu" in p for p in a["paras"]))
        verifier("et elle dit quoi faire", "Verifier que DFM va bien" in a["quoi"], a["quoi"])

    # 3. LES RECYCLAGES EN SERIE SE SIGNALENT AUSSI
    del appels[:]
    base._RECYCLAGES[0] = 25
    plan._guetter_sante()
    base._RECYCLAGES[0] = 0
    verifier("une serie de reouvertures se signale",
             any(x["cle"] == "connexions-recyclees" for x in appels), [x["cle"] for x in appels])


def tests_entete_des_mails():
    """L'EN-TETE DES MAILS — « option A », choisie par Franck le 21/10/2026.

    Ce qui est verifie ici n'est pas le gout, c'est ce qui casse en vrai :
    les dimensions qu'Outlook exige, le repli du degrade, et le fait que le
    filet suive l'organisme au lieu d'etre ecrit en dur."""
    print("\n  L'EN-TETE DES MAILS")
    _isoler()
    import mails as _mails
    import profil
    import sessions as _s

    profils = {"mon-organisme": {"marque": "Smileclub Formations",
                                 "couleur": "#d4890a", "couleur_mail": "#4B6BCD",
                                 "degrade_mail": "linear-gradient(90deg, #264BC6 0%, #3559C4 100%)"},
               "dsf": {"marque": "DSF", "couleur": "#4f7ef8"}}
    profil.charger = lambda i=None: dict(profils.get(i) or {})
    _s.organisme_de = lambda c=None: "dsf" if c == "chez-dsf" else "mon-organisme"
    # La vraie fiche de session porte la marque de l'organisme ; celle des
    # autres essais ne l'a pas, on la pose ici.
    S = dict(FICHE, code="essai-test26", formation="", marque="Smileclub Formations")

    # UNE IMAGE DE LOGO MINUSCULE MAIS VALIDE : 40 x 20, donc large.
    import base64
    logo = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAACgAAAAUCAYAAADIpHLKAAAAHklEQVRIx2NgGAWjYBSMglEw"
        "CkbBKBgFo2AUjAIaAwAHBgABm1bBpwAAAABJRU5ErkJggg==")

    modele = _mails.pour_formation("", "accuse-reception")
    html = _mails.poser_logo(
        _mails.rendre(modele, _mails.contexte(S, {"prenom": "Camille"}))["html"], logo)

    print("    le logo")
    verifier("il est dans le mail", "cid:logo" in html)
    verifier("avec ses dimensions en ATTRIBUTS, qu'Outlook exige",
             'width="' in html and 'height="' in html)
    verifier("et aussi en style, pour les autres",
             "width:" in html and "height:" in html)
    verifier("il est centre", "margin:0 auto" in html)
    verifier("il porte le nom de l'organisme en texte de remplacement",
             'alt="Smileclub Formations"' in html, html[html.find("alt="):][:40])

    print("    le filet")
    verifier("la couleur unie est la, pour Outlook",
             "background:#4B6BCD" in html, html[html.find("background:"):][:40])
    verifier("le degrade est la, pour les autres",
             "background-image:linear-gradient" in html)
    verifier("l'ancien trait gris a disparu", "background:#e6e9f2" not in html)
    verifier("il ne grossit pas d'une ligne de texte",
             "font-size:0" in html and "line-height:0" in html)

    print("    chaque organisme a ses couleurs")
    html_dsf = _mails.rendre(
        _mails.pour_formation("", "accuse-reception"),
        _mails.contexte(dict(S, code="chez-dsf"), {"prenom": "Camille"}))["html"]
    verifier("DSF a la sienne", "background:#4f7ef8" in html_dsf)
    verifier("et PAS celle de Smileclub", "#4B6BCD" not in html_dsf)
    verifier("sans degrade declare, aucun n'est impose",
             "background-image:none" in html_dsf)

    print("    le corps n'a pas bouge")
    verifier("le texte du mail est intact", "bien reçu votre demande" in html)
    verifier("et la phrase qui sert de filet de securite aussi",
             "d'ici une semaine" in html)
    verifier("aucune balise oubliee", "{{" not in html and "}}" not in html)

    print("    tous les modeles passent l'enveloppe")
    for usage in sorted(_mails.USAGES):
        m = _mails.pour_formation("", usage)
        h = _mails.rendre(m, _mails.contexte(S, {"prenom": "Camille"}))["html"]
        verifier("%-24s rendu sans balise oubliee" % usage,
                 "{{" not in h and "}}" not in h and "cid:logo" in h)


def tests_formation_modules():
    """UNE FORMATION QUI PORTE DES MODULES — 23/10/2026, décision D23 de Franck.

    Esthétique360 est un cycle de cinq rendez-vous. La FORMATION en porte la
    structure, la SESSION portera les dates. Et surtout : les formations
    existantes ne doivent rien voir changer."""
    print("\n  LA FORMATION QUI PORTE DES MODULES")
    _isoler()
    import sessions as _s

    print("    lire la liste des modules")
    m, souci = _s.lire_modules("Essentiels | 3\nComposites | 3\nCéramique | 2")
    verifier("trois modules se lisent", len(m) == 3 and not souci, m)
    if len(m) == 3:
        verifier("l'intitulé est repris", m[0]["titre"] == "Essentiels", m[0])
        verifier("le nombre de journées aussi", m[2]["jours"] == 2, m[2])
        verifier("l'ordre est conservé", [x["titre"] for x in m][1] == "Composites")
    verifier("un intitulé à barre verticale ne casse rien",
             _s.lire_modules("Avant | après | 3")[0] == [{"titre": "Avant | après", "jours": 3}],
             _s.lire_modules("Avant | après | 3")[0])

    print("    on refuse plutôt que de deviner")
    for texte, ce_qui_manque in (("Essentiels", "le nombre de journées"),
                                 ("Essentiels | zéro", "un nombre"),
                                 ("Essentiels | 0", "zéro journée"),
                                 ("  |  3", "l'intitulé")):
        modules, souci = _s.lire_modules(texte)
        verifier("« %s » est refusé (%s)" % (texte.strip()[:18], ce_qui_manque),
                 modules is None and bool(souci), souci[:50])

    print("    une formation ordinaire n'en a pas")
    verifier("pas de module : liste vide, aucun refus",
             _s.lire_modules("") == ([], "") and _s.lire_modules(None) == ([], ""))

    print("    LES FORMATIONS EXISTANTES NE CHANGENT PAS")
    # L'écran enregistre désormais moyens, prérequis et nature ; vides, les
    # valeurs par défaut gravées dans le code doivent continuer de s'appliquer,
    # exactement comme quand ces champs n'existaient pas du tout.
    import attestation as _att
    import convention
    convention._images = lambda code_session=None: ("data:image/png;base64,AA",
                                                    "data:image/png;base64,BB", [])
    base_fiche = dict(FICHE, code="essai-test26", marque="Smileclub Formations",
                      tarif="975", date_debut="2027-03-01", date_fin="2027-03-02",
                      objectifs=["Objectif"], jours=[])
    ligne = {"nom": "DUPONT", "prenom": "Jean", "fonction": "Chirurgien-dentiste"}
    _s.session = lambda c=None: dict(_s.SESSIONS.get(c) or {})
    for nom, fiche in (("avant (champs absents)", base_fiche),
                       ("après (champs vides)",
                        dict(base_fiche, moyens=[], prerequis="", nature_action="",
                             modules=[]))):
        _s.SESSIONS["essai-test26"] = fiche
        d, souci = convention.pour("essai-test26", ligne=ligne)
        if not d:
            verifier("%s : la convention se calcule" % nom, False, souci)
            continue
        verifier("%s : moyens par défaut" % nom,
                 d["moyens"] == convention.MOYENS_DEFAUT, d["moyens"][:1])
        verifier("%s : prérequis par défaut" % nom,
                 d["prerequis"] == convention.PREREQUIS_DEFAUT)
        verifier("%s : catégorie par défaut" % nom,
                 d["categorie"] == dict(_att.CATEGORIES)[_att.NATURE_DEFAUT],
                 d["categorie"][:40])

    print("    et une formation qui les remplit en tient compte")
    _s.SESSIONS["essai-test26"] = dict(base_fiche, moyens=["Un microscope"],
                                       prerequis="Être praticien", nature_action="qualification")
    d, _souci = convention.pour("essai-test26", ligne=ligne)
    if d:
        verifier("les moyens saisis s'impriment", d["moyens"] == ["Un microscope"], d["moyens"])
        verifier("le prérequis saisi aussi", d["prerequis"] == "Être praticien")
        verifier("et la catégorie choisie", d["categorie"] == dict(_att.CATEGORIES)["qualification"],
                 d["categorie"][:30])


def tests_reparation_base():
    """Recoller une entree de journal depuis le classeur, SANS LA CROIRE SUR PAROLE.

    C'est la piece delicate de la reparation du 23/10/2026. Google convertit
    « 2026-10-22 08:34:56 » en nombre de jours : pour remettre l'entree dans la
    base, il faut refaire la conversion a l'envers, au caractere pres. Une
    seconde d'ecart et le scelle ne tombe plus — ce qui est precisement la
    garantie cherchee, mais encore faut-il que le cas juste passe.
    """
    import reparer_base as _r
    print()
    print("  LA REPARATION DE LA BASE")
    print("    une date de Google se reconvertit a la seconde")
    # 46317.35759259259 est le nombre qu'a rendu le classeur pour l'entree 952.
    d = _r._depuis_serie(46317.35759259259)
    verifier("le jour est retrouve", d is not None and d.strftime("%Y-%m-%d") == "2026-10-22",
             d and d.strftime("%Y-%m-%d"))
    verifier("l'heure a la seconde aussi", d is not None and d.strftime("%H:%M:%S") == "08:34:56",
             d and d.strftime("%H:%M:%S"))
    verifier("un nombre arrondi par le bas remonte", 
             _r._depuis_serie(46317.0).strftime("%H:%M:%S") == "00:00:00")
    verifier("ce qui n'est pas un nombre ne casse rien", _r._depuis_serie("") is None)
    verifier("ni une case vide", _r._depuis_serie(None) is None)

    print("    les ecritures possibles d'une ligne sont toutes essayees")
    brut = [46317.35759259259, 46317.0, 0.3576, "Convention signée", "Sandy BAER-LAYANI",
            "usures-nov26", "signe le 2026-10-21 a 14:00", "", ""]
    formate = ["22/10/2026 08:34:56", "22/10/2026", "08:34", "Convention signée",
               "Sandy BAER-LAYANI", "usures-nov26", "signe le 2026-10-21 a 14:00", "", ""]
    cands = _r._candidats(brut, formate)
    verifier("plusieurs ecritures sont proposees", len(cands) >= 3, "%d" % len(cands))
    verifier("toutes font neuf colonnes", all(len(c) == 9 for c in cands))
    attendu = ["2026-10-22 08:34:56", "22/10/2026", "08:34"]
    verifier("celle que DFM ecrit en fait partie",
             any(c[:3] == attendu for c in cands),
             " | ".join(cands[-1][:3]))

    print("    et le recollage ne passe QUE si le scelle se recalcule")
    import scellement
    ligne = attendu + ["Convention signée", "Sandy BAER-LAYANI", "usures-nov26",
                       "signe le 2026-10-21 a 14:00", "", ""]
    precedent = "f00ad6e9a21a3e7e71b0"
    vrai = scellement.empreinte(952, ligne, precedent, "")
    verifier("la bonne ligne reproduit son scelle",
             any(scellement.empreinte(952, c, precedent, "") == vrai for c in cands))
    faux = list(ligne)
    faux[4] = "Sandy BAER-LAYANl"          # un l minuscule au lieu d'un i
    verifier("un nom altere d'un caractere ne le reproduit pas",
             scellement.empreinte(952, faux, precedent, "") != vrai)
    verifier("un rang different non plus",
             scellement.empreinte(953, ligne, precedent, "") != vrai)
    verifier("un ancetre different non plus",
             scellement.empreinte(952, ligne, "0" * 20, "") != vrai)


def tests_garde_fous_de_la_base():
    """Les deux protections posees apres la corruption du 22-23/10/2026.

    Ce ne sont pas des protections theoriques : chacune repare un silence qui a
    coute, cette fois-la, un jour et demi.
    """
    import base as _b
    import sauvegarde as _sv
    print()
    print("  LES GARDE-FOUS DE LA BASE")
    print("    une connexion morte se reconnait a tous ses messages")
    for m in ("database disk image is malformed", "disk I/O error",
              "DISK I/O ERROR", "file is not a database",
              "attempt to write a readonly database: disk image"):
        verifier("« %s » fait rouvrir" % m[:34], _b._connexion_perimee(m), m[:40])
    for m in ("no such table: suivi", "database is locked",
              "UNIQUE constraint failed: journal.rang"):
        verifier("« %s » ne fait PAS rouvrir" % m[:30], not _b._connexion_perimee(m))

    print("    la sauvegarde controle l'integrite de sa copie")
    import sqlite3 as _s3
    coin = tempfile.mkdtemp(prefix="dfm-integrite-")
    sain = os.path.join(coin, "sain.db")
    c = _s3.connect(sain)
    c.execute("CREATE TABLE t (a INTEGER PRIMARY KEY, b TEXT)")
    c.executemany("INSERT INTO t VALUES (?,?)", [(i, "x%d" % i) for i in range(50)])
    c.commit()
    c.close()
    verifier("une base saine rend « ok »", _sv._integrite(sain) == "ok",
             _sv._integrite(sain)[:40])

    pas_une_base = os.path.join(coin, "pas-une-base.db")
    with open(pas_une_base, "wb") as f:
        f.write(b"ceci n'est pas une base de donnees" * 40)
    etat = _sv._integrite(pas_une_base)
    verifier("un fichier qui n'est pas une base est signale",
             etat != "ok" and etat, etat[:50])

    absent = os.path.join(coin, "nulle-part.db")
    etat = _sv._integrite(absent)
    verifier("un fichier absent ne fait pas tomber la sauvegarde",
             isinstance(etat, str) and etat != "ok", etat[:50])


def tests_session_cycle():
    """Un cycle : cinq modules de trois jours sur l'annee, depuis cinq dates.

    LE DEFAUT CORRIGE LE 24/10/2026. Une session ne savait dire ses dates que
    d'une seule facon : les enumerer. Quinze journees reparties sur douze mois
    donnaient une phrase illisible, et l'ecran de saisie proposait une case a
    cocher par jour entre la premiere et la derniere — trois cent trente cases.
    """
    import jours as _j
    print()
    print("  LA SESSION « CYCLE »")

    print("    les journees se regroupent en venues")
    verifier("deux jours qui se suivent font une venue",
             len(_j.blocs(["2027-02-04", "2027-02-05"])) == 1)
    verifier("un samedi et un lundi aussi (le dimanche ne coupe pas)",
             len(_j.blocs(["2027-02-06", "2027-02-08"])) == 1,
             "%d" % len(_j.blocs(["2027-02-06", "2027-02-08"])))
    verifier("deux mois d'ecart font deux venues",
             len(_j.blocs(["2027-01-06", "2027-03-10"])) == 2)
    verifier("aucune journee, aucune venue", _j.blocs([]) == [])

    print("    cinq dates suffisent a decrire le cycle")
    modules = [{"titre": "Essentiels", "jours": 3},
               {"titre": "Composites", "jours": 3},
               {"titre": "Restaurations antérieures en céramique", "jours": 3},
               {"titre": "Techniques avancées", "jours": 3},
               {"titre": "Érosions et usures", "jours": 3}]
    departs = ["2027-01-06", "2027-03-10", "2027-05-19", "2027-09-22", "2027-12-01"]
    r = _j.depuis_modules(modules, departs)
    verifier("quinze journees", len(r["jours"]) == 15, "%d" % len(r["jours"]))
    verifier("105 heures, la duree du contrat", _j.duree(r["jours"]) == 105,
             "%s" % _j.duree(r["jours"]))
    verifier("cinq modules resolus", len(r["modules"]) == 5)
    verifier("aucun module sans date", r["manquants"] == 0)
    verifier("les bornes vont de janvier a decembre",
             _j.bornes(r["jours"]) == ("2027-01-06", "2027-12-03"),
             str(_j.bornes(r["jours"])))
    verifier("le module 1 nomme ses trois journees",
             r["modules"][0]["texte"] == "mercredi 6, jeudi 7 et vendredi 8 janvier 2027",
             r["modules"][0]["texte"])
    verifier("et le premier decembre s'ecrit « 1er »",
             r["modules"][4]["texte"] == "mercredi 1er, jeudi 2 et vendredi 3 décembre 2027",
             r["modules"][4]["texte"])

    print("    le dimanche n'est jamais compte dans un module")
    r2 = _j.depuis_modules([{"titre": "Trois jours", "jours": 3}], ["2027-01-09"])
    verifier("samedi, lundi, mardi — pas le dimanche",
             r2["jours"] == ["2027-01-09", "2027-01-11", "2027-01-12"],
             str(r2["jours"]))

    print("    une session en cours de saisie ne casse pas")
    r3 = _j.depuis_modules(modules, ["2027-01-06", "", "", "", ""])
    verifier("un seul module date : trois journees", len(r3["jours"]) == 3)
    verifier("et quatre modules annonces sans date", r3["manquants"] == 4)
    verifier("le module sans date le dit",
             "dates à venir" in _j.texte_modules(r3["modules"]),
             _j.texte_modules(r3["modules"]).splitlines()[1])

    print("    la balise des modules, telle qu'elle partira")
    t = _j.texte_modules(r["modules"])
    verifier("cinq lignes", len(t.splitlines()) == 5)
    verifier("chacune numerotee et datee",
             t.splitlines()[1]
             == "2 · Composites — mercredi 10, jeudi 11 et vendredi 12 mars 2027",
             t.splitlines()[1])

    print("    la phrase des dates reste lisible")
    verifier("chaque journee est nommee, les venues separees par une virgule",
             _j.texte(r["jours"]).startswith(
                 "mercredi 6, jeudi 7 et vendredi 8 janvier, mercredi 10,"),
             _j.texte(r["jours"])[:60])
    verifier("et l'annee n'est ecrite qu'une fois",
             _j.texte(r["jours"]).count("2027") == 1,
             "%d fois" % _j.texte(r["jours"]).count("2027"))

    print("    LES SESSIONS EN SERVICE NE BOUGENT PAS D'UN CARACTERE")
    for liste, attendu in (
            (["2027-02-25", "2027-02-26"], "jeudi 25 et vendredi 26 février 2027"),
            (["2026-10-28", "2026-10-29"], "mercredi 28 et jeudi 29 octobre 2026"),
            (["2026-12-03", "2026-12-04"], "jeudi 3 et vendredi 4 décembre 2026"),
            (["2027-02-04", "2027-02-05"], "jeudi 4 et vendredi 5 février 2027"),
            (["2026-11-04", "2026-11-05"], "mercredi 4 et jeudi 5 novembre 2026"),
            ([], "")):
        verifier("« %s »" % (attendu or "aucune journee"),
                 _j.texte(liste) == attendu, _j.texte(liste))
    verifier("un jour seul ne change pas",
             _j.texte(["2026-08-15"]) == "samedi 15 août 2026", _j.texte(["2026-08-15"]))
    verifier("trois jours contigus se nomment un par un",
             _j.texte(["2026-08-10", "2026-08-11", "2026-08-12"])
             == "lundi 10, mardi 11 et mercredi 12 août 2026",
             _j.texte(["2026-08-10", "2026-08-11", "2026-08-12"]))
    verifier("deux journees isolees gardent leur « et »",
             _j.texte(["2026-08-15", "2026-08-22"])
             == "samedi 15 et samedi 22 août 2026",
             _j.texte(["2026-08-15", "2026-08-22"]))
    verifier("deux jours disperses non plus",
             _j.texte(["2026-08-15", "2026-08-22"])
             == "samedi 15 et samedi 22 août 2026",
             _j.texte(["2026-08-15", "2026-08-22"]))

    print("    une session ancienne, sans modules ranges, s'apparie quand meme")
    a = _j.modules_depuis_jours(r["jours"], modules)
    verifier("cinq venues appariees", len(a["modules"]) == 5)
    verifier("aux bons intitules", a["modules"][2]["titre"]
             == "Restaurations antérieures en céramique", a["modules"][2]["titre"])
    verifier("et rien a signaler", a["souci"] == "", a["souci"])
    b = _j.modules_depuis_jours(["2027-01-06", "2027-01-07"], modules)
    verifier("un desaccord de comptes est DIT, pas devine",
             "1 venue(s)" in b["souci"] and "5 module(s)" in b["souci"], b["souci"])

    print("    le resume d'une fiche porte les modules ranges")
    fiche = {"jours": r["jours"], "modules": r["modules"]}
    res = _j.resume(fiche)
    verifier("quinze journees, 105 heures", res["nb"] == 15 and res["duree"] == 105)
    verifier("cinq venues", len(res["blocs"]) == 5)
    verifier("et la balise toute prete", res["modules_texte"].count("\n") == 4)
    ancienne = _j.resume({"jours": ["2027-02-04", "2027-02-05"]})
    verifier("une fiche sans modules n'en invente pas",
             ancienne["modules"] == [] and ancienne["modules_texte"] == "")


def tests_balises_du_cycle():
    """{{modules}} et {{nb_journees}} : remplies pour un cycle, vides sinon.

    Le meme modele de courriel doit servir une session de deux jours et un
    cycle de quinze : c'est la fiche de session qui change, pas le texte.
    """
    import jours as _j
    import mails as _m
    print()
    print("  LES BALISES DU CYCLE")

    print("    un nombre de journees s'ecrit en lettres, au feminin")
    for n, attendu in ((1, "une"), (2, "deux"), (15, "quinze"), (20, "vingt"),
                       (21, "vingt et une"), (23, "vingt-trois"), (30, "trente")):
        verifier("%d → %s" % (n, attendu), _j.en_lettres(n) == attendu, _j.en_lettres(n))
    verifier("au-dela de trente, le chiffre", _j.en_lettres(45) == "45", _j.en_lettres(45))
    verifier("et rien d'illisible", _j.en_lettres("x") == "", "[%s]" % _j.en_lettres("x"))

    modules = [{"titre": "Essentiels", "jours": 3}, {"titre": "Composites", "jours": 3}]
    r = _j.depuis_modules(modules, ["2027-01-06", "2027-03-10"])

    print("    une session de cycle remplit les deux balises")
    S = {"jours": r["jours"], "modules": r["modules"], "nom_formation": "Esthetique 360",
         "titre_complet": "Esthétique 360", "date_texte": _j.texte(r["jours"]),
         "adresse": "61 rue Balard, 75015 Paris", "tarif": "6000",
         "organisme": "mon-organisme", "marque": "Smileclub Formations"}
    d = _m._jours_de(S)
    verifier("nb_journees en lettres", d.get("nb_journees") == "six", d.get("nb_journees"))
    verifier("deux modules, un par ligne",
             d.get("modules", "").count("<br>") == 1, d.get("modules", "")[:60])
    verifier("l'intitule est en gras",
             "<b>1 · Essentiels</b>" in d.get("modules", ""), d.get("modules", "")[:40])
    verifier("et sa date suit",
             "mercredi 6, jeudi 7 et vendredi 8 janvier 2027" in d.get("modules", ""))

    print("    une session ordinaire les laisse vides, sans rien casser")
    d2 = _m._jours_de({"jours": ["2027-02-04", "2027-02-05"]})
    verifier("aucun module", d2.get("modules") == "", "[%s]" % d2.get("modules"))
    verifier("mais le reste est la", d2.get("nb_jours") == "2", d2.get("nb_jours"))
    verifier("et le nombre en lettres aussi", d2.get("nb_journees") == "deux",
             d2.get("nb_journees"))
    verifier("une fiche sans journees ne leve pas", _m._jours_de({}) == {})

    print("    le lieu en abrege, pour les phrases")
    # mails.contexte() est la fonction meme qu'un vrai envoi appelle.
    c = _m.contexte({"adresse": "61 rue Balard - 75015 Paris",
                     "lieu_court": "Paris 15e (61 rue Balard)"})
    verifier("{{lieu}} garde l'adresse complete",
             c.get("lieu") == "61 rue Balard - 75015 Paris", c.get("lieu"))
    verifier("{{lieu_court}} porte la forme courte",
             c.get("lieu_court") == "Paris 15e (61 rue Balard)", c.get("lieu_court"))
    c2 = _m.contexte({"adresse": "12 rue des Lilas, 75011 Paris"})
    verifier("sans forme courte, l'adresse complete est reprise",
             c2.get("lieu_court") == "12 rue des Lilas, 75011 Paris", c2.get("lieu_court"))
    verifier("et une fiche sans lieu du tout ne leve pas",
             _m.contexte({}).get("lieu_court") == "",
             "[%s]" % _m.contexte({}).get("lieu_court"))

    print("    les balises sont proposees dans l'editeur de modeles")
    plates = [c for _groupe, items in _m.BALISES for c, _l, _e in items]
    verifier("{{modules}} est offerte", "modules" in plates)
    verifier("{{nb_journees}} aussi", "nb_journees" in plates)
    verifier("{{lieu_court}} aussi", "lieu_court" in plates)


def tests_jalon_validation():
    """LE JALON DE VALIDATION — 24/10/2026, pour Esthetique 360.

    Une demande d'inscription n'est pas une inscription : elle attend d'etre
    validee a la main, et c'est a ce moment que le prix de la personne est
    arrete. Ce qui doit tenir : une demande apparait mais n'occupe pas de
    place, ne recoit ni convention ni convocation ni attestation, et une ligne
    ecrite avant ce jour ne peut pas basculer dans ce statut.
    """
    import suivi as _sv
    print()
    print("  LE JALON DE VALIDATION")
    vide = {c: "" for c in _sv.COL}

    print("    le statut se lit sur la ligne, pas sur un reglage")
    verifier("une ligne ordinaire reste « A contacter »",
             _sv.calculer_statut(dict(vide)) == "A contacter",
             _sv.calculer_statut(dict(vide)))
    d = dict(vide, a_valider_le="24/10/2026 08:00")
    verifier("marquee a valider, elle l'est",
             _sv.calculer_statut(d) == "Demande à valider", _sv.calculer_statut(d))
    v = dict(d, valide_le="24/10/2026 09:00")
    verifier("validee, elle reprend le circuit normal",
             _sv.calculer_statut(v) == "A contacter", _sv.calculer_statut(v))
    verifier("une annulation passe devant",
             _sv.calculer_statut(dict(d, annule_le="x")) == "Annulee")
    verifier("la file d'attente aussi",
             _sv.calculer_statut(dict(d, file_attente_le="x")) == "File d'attente")

    print("    une demande n'occupe pas de place")
    verifier("elle est dans PAS_ENCORE_INSCRIT",
             "Demande à valider" in _sv.PAS_ENCORE_INSCRIT, str(_sv.PAS_ENCORE_INSCRIT))
    verifier("la file d'attente y est toujours",
             "File d'attente" in _sv.PAS_ENCORE_INSCRIT)

    print("    ni convention, ni convocation, ni attestation")
    for fichier, ce_que_c_est in (("generer_convention_apercu.py", "la convention"),
                                  ("envoyer_rappel.py", "la convocation J-20"),
                                  ("generer_attestations.py", "l'attestation")):
        texte = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), fichier), encoding="utf-8").read()
        verifier("%s ecarte les demandes" % ce_que_c_est,
                 "PAS_ENCORE_INSCRIT" in texte, fichier)
    texte = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "envoyer_mail_signature.py"), encoding="utf-8").read()
    verifier("le mail 1 ne part qu'aux « A contacter »",
             'calculer_statut(l) == "A contacter"' in texte)

    print("    l'import ne marque que si la formation l'exige")
    _isoler()
    import importer_demandes as imp
    import inscription as I
    import invitations as inv
    import sessions as _s
    import suivi

    fiche = dict(FICHE)
    _s.SESSIONS[fiche["code"]] = dict(fiche)
    _s.session = lambda c=None: dict(fiche)
    _s.etat = lambda c=None: {"statut_session": "ouverte"}
    suivi.session = lambda c=None: dict(fiche)
    suivi.rafraichir_statuts = lambda *a, **k: None
    I.marquer_importee = lambda ident: None
    inv.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-inv-"), "invitations.json")

    # Formation SANS validation : rien ne change, c'est le cas de toutes
    # celles qui existaient avant le 24/10/2026.
    _s.FORMATIONS["essai"] = {"nom_formation": "Essai", "tarif": "975"}
    fiche["formation"] = "essai"
    imp.traiter(fiche["code"], [_demande("SANS", "Paul", "paul@essai.test", ident=1)])
    l = [x for x in suivi.lire_lignes_de(fiche["code"]) if x["nom"] == "SANS"]
    verifier("sans le reglage, la ligne n'est pas marquee",
             l and not l[0]["a_valider_le"], l[0]["a_valider_le"] if l else "pas de ligne")
    verifier("et son statut est celui d'avant",
             l and suivi.calculer_statut(l[0]) == "A contacter",
             suivi.calculer_statut(l[0]) if l else "")

    # Formation AVEC validation.
    _s.FORMATIONS["essai"]["validation_manuelle"] = True
    imp.traiter(fiche["code"], [_demande("AVEC", "Lea", "lea@essai.test", ident=2)])
    l2 = [x for x in suivi.lire_lignes_de(fiche["code"]) if x["nom"] == "AVEC"]
    verifier("avec le reglage, la ligne est marquee",
             l2 and l2[0]["a_valider_le"], l2[0]["a_valider_le"] if l2 else "pas de ligne")
    verifier("et son statut est « Demande à valider »",
             l2 and suivi.calculer_statut(l2[0]) == "Demande à valider",
             suivi.calculer_statut(l2[0]) if l2 else "")
    verifier("le montant propose reste le tarif de la session",
             l2 and l2[0]["montant_du"] == "975", l2[0]["montant_du"] if l2 else "")
    verifier("la ligne precedente n'a pas bouge",
             not [x for x in suivi.lire_lignes_de(fiche["code"])
                  if x["nom"] == "SANS" and x["a_valider_le"]])

    print("    une demande se voit des la page d'accueil")
    for fichier, ce_qu_on_cherche, pourquoi in (
            ("donnees.py", '"a_valider": sum(', "le compte est agrege"),
            ("donnees.py", '"qui_a_valider"', "et les noms avec, pour que l'alerte mene quelque part"),
            ("templates/dashboard.html", "g.alertes.a_valider", "le bandeau l'affiche")):
        texte = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), fichier),
                     encoding="utf-8").read()
        verifier(pourquoi, ce_qu_on_cherche in texte, fichier)

    print("    le prix d'un invite est zero, celui d'un autre est ce qu'on a dit")
    verifier("un invite ne doit rien",
             _sv.montant_attendu(dict(vide, invite_le="x", montant_du="6000"), "6000") == 0.0)
    verifier("un prix arrete est respecte",
             _sv.montant_attendu(dict(vide, montant_du="4500"), "6000") == 4500.0)
    verifier("sans prix arrete, le tarif de la session fait foi",
             _sv.montant_attendu(dict(vide), "6000") == 6000.0)


def tests_fonction_par_defaut():
    """Une fonction manquante vaut « Chirurgien-dentiste » — regle du 24/10/2026.

    ELLE REVIENT SUR CELLE DU 22/08/2026, qui faisait refuser la convention.
    Le motif du revirement et le risque qu'il laisse sont ecrits dans
    contacts.fonction_ou_defaut ; ici on verifie seulement que la regle
    s'applique PARTOUT de la meme facon, et qu'elle n'ecrase jamais une
    fonction renseignee.
    """
    import contacts as _C
    print()
    print("  LA FONCTION PAR DEFAUT")

    print("    la regle, en un seul endroit")
    for brut, attendu, quoi in (("", "Chirurgien-dentiste", "une case vide"),
                                (None, "Chirurgien-dentiste", "une case absente"),
                                ("   ", "Chirurgien-dentiste", "des espaces"),
                                ("\n\t", "Chirurgien-dentiste", "un retour a la ligne")):
        verifier("%s vaut chirurgien-dentiste" % quoi,
                 _C.fonction_ou_defaut(brut) == attendu, _C.fonction_ou_defaut(brut))
    print("    et elle n'ecrase JAMAIS une reponse donnee")
    for brut in ("Assistant-e dentaire", "Assistant(e) dentaire",
                 "Étudiant-e en chirurgie dentaire", "Employé cadre"):
        verifier("« %s » est conservee" % brut[:28],
                 _C.fonction_ou_defaut(brut) == brut, _C.fonction_ou_defaut(brut))
    verifier("les espaces autour sont retires",
             _C.fonction_ou_defaut("  Assistant-e dentaire  ") == "Assistant-e dentaire")

    print("    la convention ne refuse plus, elle applique le defaut")
    ici = os.path.dirname(os.path.abspath(__file__))
    conv = open(os.path.join(ici, "convention.py"), encoding="utf-8").read()
    verifier("le refus cote individuel a disparu",
             "La fonction de %s n'est pas renseignée" not in conv)
    verifier("le refus cote session client aussi",
             "La fonction n'est pas renseignée pour" not in conv)
    verifier("les deux chemins passent par la regle commune",
             conv.count("fonction_ou_defaut") >= 2,
             "%d appel(s)" % conv.count("fonction_ou_defaut"))

    print("    et elle se pose A L'ENTREE, pour se voir et se corriger a l'ecran")
    for fichier in ("importer_demandes.py", "importer_inscriptions.py"):
        texte = open(os.path.join(ici, fichier), encoding="utf-8").read()
        verifier("%s l'ecrit sur la ligne" % fichier,
                 "fonction_ou_defaut" in texte, fichier)

    print("    la CSP deduite reste muette sur une fonction inconnue")
    verifier("un chirurgien-dentiste est cadre",
             _C.csp("Chirurgien-dentiste") == "Cadre", _C.csp("Chirurgien-dentiste"))
    verifier("une fonction vide ne donne AUCUNE csp",
             _C.csp("") == "", "[%s]" % _C.csp(""))


def tests_convention_du_cycle():
    """La convention d'un cycle : un seul gabarit, des blocs qui s'allument.

    LA CONDITION POSEE AU CADRAGE DU 23/10/2026 : pas de second modele. Deux
    textes seraient deux clauses a tenir d'accord, et le jour ou l'on corrige
    une phrase on n'en corrigerait qu'une. Ce qui doit tenir : « cycle » est
    vrai quand la SESSION porte ses modules, faux partout ailleurs — donc
    jamais pour une session ecrite avant ce jour.
    """
    import convention as _cv
    import jours as _j
    print()
    print("  LA CONVENTION DU CYCLE")

    print("    un montant s'ecrit comme sur un acte")
    for v, attendu in ((0, "0"), (975, "975"), (999, "999"),
                       (6000, "6\u202f000"), (12500, "12\u202f500"),
                       (1234.5, "1\u202f234,50")):
        verifier("%s → %s" % (v, attendu.replace("\u202f", " ")),
                 _cv._euros(v) == attendu, repr(_cv._euros(v)))
    verifier("et sous mille euros, rien ne change",
             all(_cv._euros(v) == "%d" % v for v in (0, 1, 540, 975, 999)))
    verifier("un montant illisible ne fait pas tomber la convention",
             _cv._euros("abc") == "abc", _cv._euros("abc"))

    print("    « cycle » se lit sur la session, et sur elle seule")
    modules = [{"titre": "Essentiels", "jours": 3}, {"titre": "Composites", "jours": 3}]
    r = _j.depuis_modules(modules, ["2027-01-06", "2027-03-10"])
    cyc = _cv._commun({"jours": r["jours"], "modules": r["modules"],
                       "titre_complet": "Cycle", "horaires": "9h-17h"})
    verifier("une session a modules est un cycle", cyc["cycle"] is True)
    verifier("deux modules comptes", cyc["nb_modules"] == 2, cyc["nb_modules"])
    verifier("trois journees par module", cyc["jours_par_module"] == 3,
             cyc["jours_par_module"])
    verifier("six journees, en lettres", cyc["nb_journees_lettres"] == "six",
             cyc["nb_journees_lettres"])
    ord_ = _cv._commun({"jours": ["2027-02-04", "2027-02-05"], "titre_complet": "Usures"})
    verifier("UNE SESSION ORDINAIRE N'EST PAS UN CYCLE", ord_["cycle"] is False)
    verifier("et ne porte aucun module", ord_["modules"] == [], str(ord_["modules"]))
    verifier("une session sans journees non plus",
             _cv._commun({"titre_complet": "x"})["cycle"] is False)
    print("    des modules de durees differentes ne mentent pas sur le compte")
    r2 = _j.depuis_modules([{"titre": "A", "jours": 3}, {"titre": "B", "jours": 2}],
                           ["2027-01-06", "2027-03-10"])
    c2 = _cv._commun({"jours": r2["jours"], "modules": r2["modules"]})
    verifier("« de N journees » est tu quand elles diffèrent",
             c2["jours_par_module"] == 0, c2["jours_par_module"])

    print("    le prix est celui de la PERSONNE, pas de la session")
    ici = os.path.dirname(os.path.abspath(__file__))
    src = open(os.path.join(ici, "convention.py"), encoding="utf-8").read()
    verifier("la convention passe par suivi.montant_attendu",
             "montant_attendu(ligne" in src)
    # LA SESSION CLIENT, ELLE, GARDE LE TARIF DE LA SESSION : une structure
    # achete la formation au prix unitaire fois le nombre de participants. Ce
    # n'est pas le meme acte, et les deux sessions client en service ne doivent
    # pas changer d'un caractere.
    verifier("la session client garde le prix unitaire de la session",
             'unitaire = _nombre(S.get("tarif"))' in src)
    verifier("et son total n'est pas reformate",
             '"tarif": "%.0f" % unitaire' in src or '"%.0f" % total' in src,
             "le total client garde son format")

    print("    le gabarit garde UN SEUL texte pour les deux cas")
    tpl = open(os.path.join(ici, "templates", "convention.html"), encoding="utf-8").read()
    verifier("les clauses du cycle sont conditionnelles",
             tpl.count("c.cycle") >= 8, "%d mentions" % tpl.count("c.cycle"))
    for phrase, ou in (("l'employeur", "article 4 des autres formations"),
                       ("Pour le Client", "le cartouche des autres formations"),
                       ("au plus tard 20 jours", "article 7 des autres formations"),
                       ("Une première partie théorique", "article 5 des autres formations")):
        verifier("%s est conservee" % ou, phrase in tpl, phrase)
    for phrase, ou in (("cycle annuel composé de", "article 1"),
                       ("les deux tiers du temps", "article 2"),
                       ("sans entrer dans ce décompte", "article 2"),
                       ("trente jours à l'avance", "article 2"),
                       ("Conditions matérielles", "article 3"),
                       ("déjeuners\n      et dîners", "article 4"),
                       ("à solder avant le début du dernier module", "article 4"),
                       ("ses propres cas cliniques", "article 5"),
                       ("attestation de présence", "article 6"),
                       ("lien de paiement sécurisé", "article 7"),
                       ("plus de vingt jours francs", "article 8"),
                       ("force majeure", "article 8"),
                       ("Le Stagiaire", "le cartouche")):
        verifier("le texte du cycle est la (%s)" % ou, phrase in tpl, phrase[:34])


def tests_miroir_debloque():
    """UNE COPIE ABANDONNEE DOIT POUVOIR ETRE REJOUEE — 26/10/2026.

    Au-dela de dix echecs, une copie vers le classeur est mise de cote : elle
    reste en file, visible comme « le classeur est en retard », mais plus rien
    ne la retente — pas meme le bouton « rattraper ». Le jour ou la cause est
    reparee, l'alerte ne part donc jamais.

    C'est arrive le 25/10/2026 : la colonne « versements » est la 53e, les
    onglets du classeur en comptaient 52, et Google refusait l'ecriture. Une
    fois les onglets elargis, l'alerte est restee affichee toute la nuit.

    ET LA CAUSE PREMIERE EST GARDEE AUSSI : un onglet neuf doit naitre aussi
    large que « suivi.COL », et non a un nombre recopie a la main.
    """
    import base as _b
    import suivi as _sv
    print()
    print("  LA FILE DE RECOPIE VERS LE CLASSEUR")
    _isoler()

    print("    une copie abandonnee revient dans la file")
    ident = _b.miroir_deposer("mon-organisme", "FEUILLE", [{"range": "A1", "values": [["x"]]}], "essai")
    for _ in range(10):
        _b.miroir_echec(ident, "refus d'essai")
    verifier("apres dix echecs, plus rien ne la propose",
             _b.miroir_prochaines(20, 10) == [], _b.miroir_prochaines(20, 10))
    verifier("elle est pourtant toujours la",
             _b.miroir_etat(10).get("attente") == 1, _b.miroir_etat(10))
    rendues = _b.miroir_debloquer()
    verifier("la debloquer en rend une", rendues == 1, rendues)
    verifier("et elle est de nouveau proposee",
             len(_b.miroir_prochaines(20, 10)) == 1)
    verifier("son dernier souci est oublie",
             not (_b.miroir_prochaines(20, 10)[0].get("souci") or ""))

    print("    « rattraper » debloque avant de retenter")
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "miroir.py"),
               encoding="utf-8").read()
    bloc = src[src.index("def rattraper("):]
    # Jusqu'a la fin de la fonction : la premiere ligne vide tombe au milieu
    # du docstring, et l'on y chercherait en vain ce qui vient apres.
    bloc = bloc[:bloc.index("\nRETARD_VISIBLE_MINUTES")]
    verifier("il appelle miroir_debloquer", "base.miroir_debloquer()" in bloc)
    fond = src[src.index("def _boucle("):]
    verifier("le fil de fond, lui, ne s'acharne pas",
             "miroir_debloquer" not in fond)

    print("    un onglet neuf nait assez large")
    app_ = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"),
                encoding="utf-8").read()
    verifier("sa largeur suit les colonnes du suivi",
             '"columnCount": len(_suivi.COL)' in app_)
    verifier("et n'est plus un nombre ecrit a la main",
             '"columnCount": 52' not in app_)
    verifier("60 colonnes aujourd'hui, A..BH",
             len(_sv.COL) == 60 and _sv.lettre_colonne(len(_sv.COL) - 1) == "BH",
             "%d / %s" % (len(_sv.COL), _sv.lettre_colonne(len(_sv.COL) - 1)))


def tests_miroir_elargit():
    """UN ONGLET TROP PETIT S'AGRANDIT AU LIEU DE BLOQUER LA FILE — 14/12/2026.

    Le Journal du classeur DSF s'arretait a la ligne 1081 : Google refusait la
    1082 (« exceeds grid limits »), et 333 copies se sont empilees derriere,
    celles de Smileclub comprises. Meme cause que les colonnes du 25/10 et du
    08/11. Le miroir agrandit desormais l'onglet, puis reessaie.
    """
    import importlib
    import connexion
    print()
    print("  UN ONGLET TROP PETIT S'AGRANDIT")
    _isoler()
    import miroir
    importlib.reload(miroir)

    print("    les plages telles que DFM les ecrit")
    b = miroir.besoins([{"range": "'Journal'!A1082:J1082"},
                        {"range": "'Usures-nov26'!AD13"},
                        {"range": "'L''onglet'!B2:C3"},
                        {"range": "Feuille!A:J"}])
    verifier("le Journal veut la ligne 1082, colonne J", b.get("Journal") == (1082, 10), b)
    verifier("AD13 : ligne 13, colonne 30", b.get("Usures-nov26") == (13, 30), b)
    verifier("une apostrophe doublee est lue", b.get("L'onglet") == (3, 3), b)
    verifier("« A:J » ne demande pas de lignes", b.get("Feuille") == (0, 10), b)

    class _Google:
        """Un classeur qui refuse d'ecrire hors de sa grille, comme le vrai."""
        def __init__(self, lignes, colonnes):
            self.grille = {"Journal": [lignes, colonnes]}
            self.ecrit, self.agrandi, self._app = [], [], None
        def spreadsheets(self):
            return self
        def values(self):
            return self
        def get(self, **k):
            self._app = ("meta", None); return self
        def batchUpdate(self, **k):
            corps = k.get("body") or {}
            self._app = ("ecrire", corps) if "data" in corps else ("agrandir", corps)
            return self
        def execute(self):
            quoi, corps = self._app
            if quoi == "meta":
                return {"sheets": [{"properties": {"title": t, "sheetId": 7,
                        "gridProperties": {"rowCount": g[0], "columnCount": g[1]}}}
                        for t, g in self.grille.items()]}
            if quoi == "agrandir":
                for r in corps["requests"]:
                    a = r["appendDimension"]
                    self.grille["Journal"][0 if a["dimension"] == "ROWS" else 1] += a["length"]
                self.agrandi.append(corps)
                return {}
            for t, (l, c) in miroir.besoins(corps["data"]).items():
                g = self.grille[t]
                if l > g[0] or c > g[1]:
                    raise RuntimeError('<HttpError 400 "Invalid data[0]: Range (%s) exceeds grid '
                                       'limits. Max rows: %d, max columns: %d">' % (t, g[0], g[1]))
            self.ecrit.append(corps["data"])
            return {}

    copie = [{"range": "'Journal'!A1082:J1082", "values": [["x"] * 10]}]
    avant = connexion.service_sheets
    try:
        g = _Google(1081, 26)
        connexion.service_sheets = lambda *a, **k: g
        miroir._executer("FEUILLE", copie)
        verifier("la copie hors grille finit par passer", g.ecrit == [copie], g.ecrit)
        verifier("l'onglet a grandi d'avance, pas d'une seule ligne",
                 g.grille["Journal"][0] >= 1082 + miroir.MARGE_LIGNES - 1, g.grille)
        verifier("les colonnes, assez larges, n'ont pas bouge", g.grille["Journal"][1] == 26)

        print("    une colonne manquante s'ajoute aussi")
        g = _Google(5000, 9)
        connexion.service_sheets = lambda *a, **k: g
        miroir._executer("FEUILLE", copie)
        verifier("dix colonnes au lieu de neuf", g.grille["Journal"] == [5000, 10], g.grille)

        print("    un autre refus de Google n'est pas maquille")
        g = _Google(5000, 26)
        g.grille = {"Autre": [5000, 26]}         # l'onglet Journal n'existe pas
        connexion.service_sheets = lambda *a, **k: g
        try:
            miroir._executer("FEUILLE", copie)
            passe = True
        except Exception:
            passe = False
        verifier("un onglet absent laisse la copie en echec", not passe and not g.agrandi)
    finally:
        connexion.service_sheets = avant


def tests_recu_facture_avant_paiement():
    """UN PAIEMENT UNIQUE A SON RECU QUAND LA FACTURE ETAIT « A REGLER » — 15/12/2026.

    Le recu etait saute pour un paiement unique et complet, au motif que sa
    facture partait acquittee. Pas pour Esthetique 360, qui facture des la
    convention signee : Une inscrite a regle 6 000 EUR en un virement et
    n'avait aucune piece disant qu'elle avait paye.
    """
    print()
    print("  LE RECU D'UN PAIEMENT UNIQUE, QUAND LA FACTURE L'A PRECEDE")
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"),
               encoding="utf-8").read()
    bloc = src[src.index("def enregistrer_reglement("):src.index("def corriger_reglement(")]
    verifier("la regle lit le reglage « facture a l'inscription »",
             'get("facture_a_l_inscription")' in bloc)
    verifier("et fait alors le recu meme pour un paiement unique",
             "if len(liste) > 1 or solde > 0 or _avant:" in bloc)
    verifier("les formations courtes restent sans recu en plus de leur facture",
             "len(liste) > 1 or solde > 0" in bloc)

    print("    le recu retrouve le numero de sa facture")
    import factures as _fa
    fiche = _fa._fiche("F2026-999", "mon-organisme", "", "Lea ESSAI", "essai-test26",
                       "Essai", 6000, 1, 6000, "", "individuel", "15/12/2026")
    verifier("le registre range le nom sous « client »",
             fiche.get("client") == "Lea ESSAI" and "client_nom" not in fiche, fiche)
    poser = src[src.index("def _poser_recu("):src.index("def etat_reglement(")]
    verifier("le recu le cherche sous « client »",
             _fa.personne_de(fiche) == "Lea ESSAI" and "_reg.personne_de(f)" in poser)
    verifier("et jamais sur une facture remplacee", 'f.get("remplacee_par")' in poser)
    verifier("et ne prend pas un avoir pour la facture", '== "avoir"' in poser)


def tests_recus_envoyes():
    """LE RECU PART TOUT SEUL — 16/12/2026, demande de Franck.

    Un recu etait fabrique, range, puis plus rien : il ne partait que si
    quelqu'un pensait a l'envoyer. Une inscrite avait regle 6 000 EUR sans
    rien recevoir. Il part maintenant au passage qui suit le versement.
    """
    import suivi as _sv
    import recu as _rc
    import mails as _m
    import retenues as _rt
    print()
    print("  LE RECU PART TOUT SEUL")
    _isoler()
    ici = os.path.dirname(os.path.abspath(__file__))

    print("    la date d'envoi se range sur le versement, sans rien casser")
    v1 = {"le": "02/11/2026", "montant": "2000", "mode": "Virement",
          "reference": "R1", "recu": "https://drive.google.com/file/d/AAA/view"}
    ancienne = "02/11/2026 | 2000 | Virement | R1 | https://drive.google.com/file/d/AAA/view"
    verifier("une cellule sans envoi s'ecrit comme avant",
             _sv.versements_texte([v1]) == ancienne, _sv.versements_texte([v1]))
    relu = _sv.versements({"versements": ancienne})[0]
    verifier("une cellule d'avant se relit, envoi vide", relu.get("recu_envoye") == "", relu)
    envoye = _sv.versements({"versements": _sv.versements_texte(
        [dict(v1, recu_envoye="16/12/2026 08:31")])})[0]
    verifier("la date d'envoi revient a la relecture",
             envoye["recu_envoye"] == "16/12/2026 08:31" and envoye["recu"] == v1["recu"], envoye)

    print("    qui recoit un recu")
    base_l = dict(prenom="Lea", nom="ESSAI", mail="lea@essai.test", montant_du="6000")
    attend = dict(base_l, versements=_sv.versements_texte([v1]))
    parti = dict(base_l, mail="b@essai.test",
                 versements=_sv.versements_texte([dict(v1, recu_envoye="02/11/2026 13:30")]))
    sans = dict(base_l, mail="c@essai.test", versements=_sv.versements_texte([dict(v1, recu="")]))
    invite = dict(attend, mail="d@essai.test", invite_le="01/11/2026")
    choisis = _rc.a_envoyer([attend, parti, sans, invite])
    verifier("seul le recu etabli et pas encore parti",
             [(l["mail"], r) for l, r, _ in choisis] == [("lea@essai.test", 1)],
             [(l["mail"], r) for l, r, _ in choisis])

    print("    le mail du recu dit le bon reste")
    S = dict(FICHE, tarif="6000")
    deux = dict(base_l, versements=_sv.versements_texte(
        [v1, dict(v1, le="15/12/2026", montant="4000", reference="R2")]))
    h1 = _m.rendre(_m.pour_formation("", "recu"),
                   _m.contexte(S, deux, _m.versement_contexte(S, deux, 1)))["html"]
    verifier("l'acompte de 2 000 annonce 4 000 restants",
             "2 000" in h1 and "4 000" in h1 and "compte est sold" not in h1)
    h2 = _m.rendre(_m.pour_formation("", "recu"),
                   _m.contexte(S, deux, _m.versement_contexte(S, deux, 2)))["html"]
    verifier("le dernier versement dit le compte solde",
             "4 000" in h2 and "compte est sold" in h2 and "Il reste" not in h2)
    verifier("aucune balise oubliee", "{{" not in h1 + h2)

    print("    il part au passage, apres les factures, et se retient")
    dfm_src = open(os.path.join(ici, "dfm.py"), encoding="utf-8").read()
    verifier("l'etape existe, juste apres l'envoi des factures",
             dfm_src.index('"envoyer_recus.py"') > dfm_src.index('"envoyer_facture.py"')
             and dfm_src.index('"envoyer_recus.py"') < dfm_src.index('"generer_attestations.py"'))
    env = open(os.path.join(ici, "envoyer_recus.py"), encoding="utf-8").read()
    verifier("un recu peut etre retenu", "recu" in _rt.QUOI and '"recu")' in env)
    verifier("une facture retenue retient aussi son recu", '"facture")' in env)
    verifier("la date d'envoi est posee sur le versement", '"recu_envoye"' in env)


def tests_dossier_preuves_pieces():
    """LE DOSSIER DE PREUVES MONTRE TOUTES LES PIECES — 16/12/2026.

    Franck : « les recus n'apparaissent pas dans le dossier de preuve alors que
    c'est important ». Manquaient aussi les factures remplacees et les avoirs,
    la feuille d'emargement signee, et, en session client, la convention et la
    facture du client — le dossier annoncait meme la convention « manquante ».
    """
    import suivi as _sv
    import preuve as _pr
    import sessions as _s
    import factures as _f
    print()
    print("  LE DOSSIER DE PREUVES MONTRE TOUTES LES PIECES")
    _isoler()
    ligne = {"prenom": "Lea", "nom": "ESSAI", "mail": "lea@essai.test",
             "lien_pdf": "https://essai.test/conv", "signe_le": "02/11/2026 10:00",
             "lien_facture": "https://essai.test/F2", "facture_le": "16/11/2026",
             "lien_attestation": "https://essai.test/att", "attestation_le": "20/11/2026",
             "present": "oui", "horodateur": "01/11/2026 09:00:00",
             "versements": _sv.versements_texte([
                 {"le": "02/11/2026", "montant": "600", "mode": "Virement", "reference": "",
                  "recu": "https://essai.test/r1", "recu_envoye": "02/11/2026 13:30"},
                 {"le": "15/12/2026", "montant": "5400", "mode": "Virement", "reference": "",
                  "recu": "https://essai.test/r2"}])}
    registre = [
        {"numero": "F2026-001", "client": "Lea ESSAI", "date": "02/11/2026",
         "lien": "https://essai.test/F1", "remplacee_par": "F2026-002",
         "motif_remplacement": "montant corrigé"},
        {"numero": "F2026-002", "client": "Léa AUTRE", "date": "16/11/2026", "lien": "https://essai.test/X"},
        {"numero": "F2026-003", "client": "lea  essai", "date": "16/11/2026",
         "lien": "https://essai.test/F2", "remplace": "F2026-001"},
        {"numero": "AV2026-001", "client": "Lea ESSAI", "date": "17/11/2026", "nature": "avoir",
         "annule": "F2026-009", "lien": "https://essai.test/AV"}]
    garde_reg, garde_client = _f.de_la_session, _s.est_client
    try:
        _f.de_la_session = lambda code: registre
        _s.est_client = lambda code=None: False
        etat = {"lien_emargement_signe": "https://essai.test/em", "emargement_signe_le": "05/11/2026 20:00"}
        docs = _pr.documents_de("essai", {}, ligne, etat)
        quoi = [d["quoi"] for d in docs]
        verifier("les deux recus y sont", "Reçu du versement 1" in quoi and "Reçu du versement 2" in quoi, quoi)
        r1 = next(d for d in docs if d["quoi"] == "Reçu du versement 1")
        r2 = next(d for d in docs if d["quoi"] == "Reçu du versement 2")
        verifier("avec leur montant et leur envoi",
                 "600 €" in r1["note"] and "envoyé le 02/11/2026" in r1["note"]
                 and "pas encore envoyé" in r2["note"], (r1, r2))
        verifier("la facture remplacee reste, avec son histoire",
                 any(d["quoi"] == "Facture F2026-001" and "remplacée par F2026-002" in d["note"] for d in docs))
        verifier("la facture en vigueur une seule fois",
                 sum(1 for d in docs if d["lien"] == "https://essai.test/F2") == 1, quoi)
        verifier("l'avoir y est", "Avoir AV2026-001" in quoi, quoi)
        verifier("la facture d'un autre n'y est pas", "Facture F2026-002" not in quoi, quoi)
        verifier("la feuille d'emargement signee y est",
                 "Feuille d'émargement signée" in quoi, quoi)
        verifier("l'attestation et la convention aussi",
                 "Attestation de formation" in quoi and "Convention signée" in quoi, quoi)

        print("    une session client montre la convention et la facture du client")
        _s.est_client = lambda code=None: True
        S = {"convention_client_signee_lien": "https://essai.test/cc", "convention_client_signee_le": "03/08/2026 à 19h23",
             "facture_client_lien": "https://essai.test/fc", "facture_client_numero": "F2026-011"}
        quoi = [d["quoi"] for d in _pr.documents_de("essai", S, {"prenom": "A", "nom": "B"}, {})]
        verifier("convention et facture du client",
                 "Convention signée par le client" in quoi and "Facture au client F2026-011" in quoi, quoi)
    finally:
        _f.de_la_session, _s.est_client = garde_reg, garde_client

    print("    le parcours se lit date par date")
    p = _pr.parcours(ligne)
    verifier("dans l'ordre des dates",
             [j["quoi"] for j in p][:3] == ["Demande d'inscription reçue", "Convention signée",
                                            "Versement 1 reçu (600 €, Virement)"], p)
    verifier("l'envoi d'un recu y figure", any(j["quoi"] == "Reçu du versement 1 envoyé" for j in p), p)

    print("    l'emargement manquant se signale apres la session, pas avant")
    verifier("session passee", _pr.session_terminee({"date_debut": "2020-01-10"}))
    verifier("session a venir", not _pr.session_terminee({"date_debut": "2099-01-10"}))
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "preuve.py"), encoding="utf-8").read()
    verifier("le dossier l'ajoute aux pieces manquantes", "Feuille d'émargement signée\")" in src)
    verifier("une inscription annulee ne reclame plus rien",
             "if annule:\n        manques = []" in src)


def tests_questionnaires_sans_action():
    """L'ENVOI DES QUESTIONNAIRES NE DEMANDE PLUS RIEN — 25/10/2026.

    Franck : « j'attends que l'envoi soit automatise sans action de ma part »,
    et « a quoi ca sert de devoir faire préparer ? ». Deux reponses :

      - LA PREPARATION SE FAIT TOUTE SEULE. Elle recopie vers le site les
        questions, les inscrits et les dates — rien qu'une machine ne sache
        lire. Le bouton reste pour forcer une mise a jour.
      - L'ENVOI AUTOMATIQUE EST LE DEFAUT. La case sert desormais a RETENIR un
        envoi, plus a l'autoriser.

    ET LES DEUX GARDES QUI RENDENT CELA SUR :

      - LE CORRIGE N'EST FIGE QU'UNE FOIS. Sinon une session d'octobre serait
        corrigee avec les questions de decembre.
      - RIEN NE PART AVEC PLUS DE SEPT JOURS DE RETARD. Sans cette borne,
        allumer l'automatisme ferait partir d'un coup les questionnaires de
        toutes les sessions passees qui n'en avaient jamais recu.
    """
    print()
    print("  LES QUESTIONNAIRES PARTENT SANS QU'ON Y PENSE")
    ici = os.path.dirname(os.path.abspath(__file__))
    src = open(os.path.join(ici, "app.py"), encoding="utf-8").read()

    print("    la preparation se fait toute seule")
    verifier("le guetteur la declenche", "_q_preparer_au_besoin(code, publiques)" in src)
    verifier("elle passe par la meme fonction que le bouton",
             "_q_publier(code, figer=not engagee" in src)
    verifier("le bouton n'est plus qu'une porte",
             "def publier_questionnaires(code):\n    r = _q_publier(code)" in src)
    bloc = src[src.index("def _q_preparer_au_besoin("):]
    bloc = bloc[:bloc.index("\ndef _q_auto(")]
    verifier("elle n'ecarte PAS les sessions client",
             "est_client(code)" not in bloc,
             "leurs questionnaires sont individuels, comme leur emargement")
    verifier("elle s'abstient sans questionnaire", "_q_public(fcode)" in bloc)
    verifier("elle s'abstient sans inscrit", "if not attendus" in bloc)
    verifier("elle ne reecrit pas une liste inchangee", "presents == attendus" in bloc)

    print("    le corrige n'est fige qu'une fois")
    verifier("une session engagee ne refige pas", "figer=not engagee" in bloc)
    verifier("« engagee » = un envoi ou une reponse",
             "bool(envois) or any(_q_repondants(code).values())" in bloc)
    pub = src[src.index("def _q_publier("):]
    pub = pub[:pub.index('\n@app.route("/session/<code>/questionnaires/publier"')]
    verifier("figer est un choix de l'appelant", "def _q_publier(code, figer=True" in pub)
    verifier("et il est respecte", "if figer:" in pub)

    print("    l'envoi automatique est le defaut")
    reg = src[src.index("def _q_reglages("):]
    reg = reg[:reg.index("\ndef _q_enregistrer(")]
    verifier("les quatre types naissent armes",
             "dict.fromkeys(_Q_TYPES, True)" in reg)
    verifier("un reglage enregistre passe devant",
             'auto.update(d.get("auto") or {})' in reg)

    print("    rien ne part avec des mois de retard")
    verifier("la borne existe", "Q_RETARD_MAX = 7" in src)
    auto = src[src.index("def _q_auto("):]
    auto = auto[:auto.index("\ndef _qd_nombre(")]
    verifier("le guetteur l'applique", "(dt.now() - moment).days > Q_RETARD_MAX" in auto)
    verifier("et il saute toujours ce qui est deja parti", 'envois.get(quoi)' in auto)
    verifier("et ceux qui ont deja repondu", "_q_repondants(code)" in auto)


def tests_guet_questionnaires():
    """LE GUET TOURNE VRAIMENT, ET IL N'ENVOIE QUE CE QU'IL DOIT — 31/10/2026.

    Tous les controles ci-dessus lisaient _q_auto. Aucun ne verifiait que quelque
    chose l'appelait sur le serveur : il ne s'y lancait jamais, et Masterclass
    d'octobre s'est finie sans un seul questionnaire. Ici, on le fait tourner."""
    print("\n  LE GUET DES QUESTIONNAIRES")
    _isoler()
    src_servir = open(os.path.join(DOSSIER, "servir.py"), encoding="utf-8").read()
    verifier("le serveur lance le guet", "demarrer_questionnaires()" in src_servir)
    import app as A
    from datetime import datetime as dt, timedelta as td
    src = open(os.path.join(DOSSIER, "app.py"), encoding="utf-8").read()
    boucle = src[src.index("def _auto_boucle("):src.index("def _q_boucle(")]
    verifier("la synchro des 15 minutes n'en depend plus", "_q_auto()" not in boucle)

    # UNE SEULE MACHINE ENVOIE.
    vus, fil = [], A._threading.Thread
    A._threading.Thread = lambda **k: type("F", (), {
        "start": lambda s: vus.append(k.get("name")), "is_alive": lambda s: True})()
    avant = {k: os.environ.pop(k, None) for k in ("DFM_PROXY", "DFM_AUTO")}
    A._q_fil = None
    verifier("un DFM local ne guette pas", A.demarrer_questionnaires() is False and vus == [], vus)
    os.environ["DFM_PROXY"] = "1"
    verifier("le serveur publie guette", A.demarrer_questionnaires() is True, vus)
    verifier("une seule fois", A.demarrer_questionnaires() is False and len(vus) == 1, vus)
    del os.environ["DFM_PROXY"]
    for k, v in avant.items():
        if v is not None:
            os.environ[k] = v
    A._threading.Thread, A._q_fil = fil, None

    # LE VRAI PASSAGE, portes bouchees.
    maintenant = dt.now()
    def plan(entree, sortie):
        return {"init": {"date": entree.strftime("%Y-%m-%d"), "heure": entree.strftime("%H:%M")},
                "fin": {"date": sortie.strftime("%Y-%m-%d"), "heure": sortie.strftime("%H:%M")},
                "satisfaction": {"date": sortie.strftime("%Y-%m-%d"), "heure": sortie.strftime("%H:%M")},
                "froid": {"date": "2099-01-01", "heure": "09:00"}}
    partis, reglages = [], {}
    vrais = {n: getattr(A, n) for n in ("SESSIONS", "_sessions_publiques", "_q_preparer_au_besoin",
                                        "_q_reglages", "_q_repondants", "_sb", "_q_envoyer_mails",
                                        "_q_enregistrer", "_auto_signaler")}
    A.SESSIONS = {"essai": {}}
    A._sessions_publiques = lambda: {"essai": {"participants": [{"nom": "A", "mail": "a@essai.test"}],
                                               "ouvert": {}}}
    A._q_preparer_au_besoin = lambda c, p: None
    A._q_reglages = lambda c: reglages["valeur"]
    A._q_repondants = lambda c: {}
    A._sb = lambda *a, **k: []
    A._q_envoyer_mails = lambda c, q, g: partis.append(q) or [{"ok": True, "texte": "ok"}]
    # La memoire des envois ne s'ecrit pas : c'est le cas qu'on veut eprouver.
    A._q_enregistrer = lambda *a, **k: None
    A._auto_signaler = lambda *a, **k: None
    tous = dict.fromkeys(A._Q_TYPES, True)
    try:
        A._Q_PARTIS.clear()
        reglages["valeur"] = (plan(maintenant - td(hours=2), maintenant + td(hours=5)), tous, {})
        A._q_auto()
        verifier("en cours de formation : l'entree part", partis == ["init"], partis)

        del partis[:]
        A._Q_PARTIS.clear()
        reglages["valeur"] = (plan(maintenant - td(days=3), maintenant - td(days=2)), tous, {})
        A._q_auto()
        verifier("formation finie : sortie et satisfaction, PAS l'entree",
                 partis == ["fin", "satisfaction"], partis)

        del partis[:]
        A._q_auto()
        verifier("memoire illisible : rien ne repart au passage suivant", partis == [], partis)

        A._Q_PARTIS.clear()
        reglages["valeur"] = (plan(maintenant - td(days=3), maintenant - td(days=2)),
                              dict.fromkeys(A._Q_TYPES, False), {})
        A._q_auto()
        verifier("une case decochee retient l'envoi", partis == [], partis)
    finally:
        for n, v in vrais.items():
            setattr(A, n, v)
        A._Q_PARTIS.clear()

    print("    le texte de sortie ne promet que ce qui est vrai")
    bloc = src[src.index("def _q_envoyer_mails("):]
    bloc = bloc[:bloc.index('@app.route("/session/<code>/questionnaires/tableau")')]
    verifier("sans entree, pas de comparaison annoncee",
             'quoi == "fin" and mail.lower() not in ont_repondu' in bloc)


def tests_alerte_a_compteur():
    """UN COMPTEUR DANS LE TEXTE NE FAIT PAS UN NOUVEAU SOUCI — 31/10/2026."""
    print("\n  L'ALERTE A COMPTEUR")
    _isoler()
    import importlib
    import courrier
    import profil
    import alerte
    alerte = importlib.reload(alerte)        # le guet de sante remplace prevenir
    alerte.MEMOIRE = os.path.join(tempfile.mkdtemp(prefix="dfm-test-"), "etat.json")
    envois, vrai_envoi, vrai_profil = [], courrier.envoyer, profil.charger
    courrier.envoyer = lambda *a, **k: envois.append(1)
    profil.charger = lambda *a, **k: {"mail_contact": "contact@essai.test"}
    try:
        for n in (20, 21, 22):
            alerte.prevenir("recyclage", "objet", ["%d fois" % n], heures=24, signature="recyclages")
        verifier("trois passages, un seul mail", len(envois) == 1, len(envois))
        del envois[:]
        for n in (20, 21):
            alerte.prevenir("autre", "objet", ["%d fois" % n], heures=24)
        verifier("sans signature, un texte different reste un autre souci", len(envois) == 2, len(envois))
    finally:
        courrier.envoyer, profil.charger = vrai_envoi, vrai_profil


def tests_echecs_alternes():
    """DEUX ECHECS DANS LE MEME PASSAGE NE S'ECRIVENT PAS CHAQUE MINUTE — 04/11/2026."""
    print("\n  LES ECHECS D'ENVOI QUI ALTERNENT")
    _isoler()
    import app as A
    lignes, vrai = [], A.journal.ecrire
    A.journal.ecrire = lambda *a, **k: lignes.append(a[2])
    A._AUTO_ERREURS.clear()
    try:
        for _minute in range(5):
            A._auto_signaler("Évaluation de sortie", Exception("panne"), "essai")
            A._auto_signaler("Questionnaire de satisfaction", Exception("panne"), "essai")
        verifier("une ligne par erreur et par heure", len(lignes) == 2, lignes)
    finally:
        A.journal.ecrire = vrai
        A._AUTO_ERREURS.clear()


def tests_codes_promo():
    """LE CODE PROMO, DU FORMULAIRE A LA FACTURE — 08/11/2026.

    Une remise juste a un endroit et fausse a un autre est pire que pas de
    remise : la convention signee dirait 877, la facture 975. On suit donc le
    meme inscrit partout ou son prix s'ecrit."""
    print("\n  LES CODES PROMO")
    _isoler()
    import codes_promo as CP
    import convention
    import facture
    import importer_demandes as imp
    import inscription as I
    import invitations as inv
    import mails
    import sessions as _s
    import suivi

    garde = {"cp": CP.FICHIER, "inv": inv.FICHIER, "s_session": _s.session, "s_etat": _s.etat,
             "sv_session": suivi.session, "raf": suivi.rafraichir_statuts,
             "marq": I.marquer_importee, "img": convention._images}
    CP.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-cp-"), "codes_promo.json")
    inv.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-inv-"), "invitations.json")
    fiche = dict(FICHE, stripe_lien="https://buy.stripe.com/essai", marque="Smileclub",
                 objectifs=["Objectif"], jours=[])
    code = fiche["code"]
    _s.SESSIONS[code] = dict(fiche)
    _s.FORMATIONS["essai"] = {"nom_formation": "Essai", "tarif": "975"}
    _s.SESSIONS[code]["formation"] = "essai"
    _s.session = lambda c=None: dict(fiche)
    _s.etat = lambda c=None: {"statut_session": "ouverte"}
    suivi.session = lambda c=None: dict(fiche)
    suivi.rafraichir_statuts = lambda *a, **k: None
    I.marquer_importee = lambda ident: None
    convention._images = lambda code_session=None: ("data:image/png;base64,AA",
                                                    "data:image/png;base64,BB", [])
    try:
        print("    les regles")
        org = "mon-organisme"
        verifier("100 % est refuse : c'est une invitation",
                 not CP.poser(org, "TOUT", "pourcentage", 100)[0])
        verifier("un code a espaces ou accents est refuse", not CP.poser(org, "été 26", "montant", 50)[0])
        verifier("10 % se pose", CP.poser(org, "dix", "pourcentage", "10")[0])
        CP.poser(org, "CENT", "montant", 100, sessions=["autre-session"])
        CP.poser(org, "VIEUX", "montant", 50, jusqu_au="2026-01-31")
        r, m, _ = CP.verifier(org, code, " Dix ", "975")
        verifier("10 % de 975 : 97,50 euros, au centime comme Stripe", r and m == 97.5, m)
        verifier("un code d'une autre session est refuse", not CP.verifier(org, code, "CENT", "975")[0])
        verifier("un code expire est refuse", not CP.verifier(org, code, "VIEUX", "975")[0])
        verifier("mais pas pour une demande faite avant la date",
                 bool(CP.verifier(org, code, "VIEUX", "975", le="30/01/2026 18:00:00")[0]))
        verifier("un code de Smileclub n'existe pas chez DSF", CP.trouver("dsf", "DIX") is None)

        print("    l'import arrete le prix")
        demandes = [dict(_demande("PROMO", "Lea", "lea@essai.test", ident=1), code_promo="dix"),
                    dict(_demande("FAUX", "Paul", "paul@essai.test", ident=2), code_promo="NIMPORTE"),
                    dict(_demande("INVIT", "Zoe", "zoe@essai.test", ident=3), code_promo="DIX"),
                    _demande("SANS", "Max", "max@essai.test", ident=4)]
        inv.poser(code, "zoe@essai.test")
        del imp.ECHECS[:]
        imp.traiter(code, demandes)
        L = {l["nom"]: l for l in suivi.lire_lignes_de(code)}
        p = L.get("PROMO") or {}
        verifier("le code et la remise sont sur la ligne",
                 p.get("code_promo") == "DIX" and p.get("remise") == "97.50", (p.get("code_promo"), p.get("remise")))
        verifier("et le prix arrete est 877,50", p.get("montant_du") == "877.50", p.get("montant_du"))
        verifier("que tout DFM lit", suivi.montant_attendu(p, "975") == 877.5)
        f = L.get("FAUX") or {}
        verifier("un code inconnu laisse le tarif", f.get("montant_du") == "975" and not f.get("code_promo"))
        verifier("et il est signale", any("NIMPORTE" in e for e in imp.ECHECS), imp.ECHECS)
        z = L.get("INVIT") or {}
        verifier("un invite ne doit rien, code ou pas",
                 suivi.montant_attendu(z, "975") == 0.0 and not z.get("code_promo"))
        verifier("sans code, rien ne change",
                 (L.get("SANS") or {}).get("montant_du") == "975" and not (L.get("SANS") or {}).get("code_promo"))
        verifier("le compte des utilisations le trouve",
                 [x["qui"] for x in CP.utilisations(org).get("DIX", [])] == ["Lea PROMO"])

        CP.activer(org, "DIX", False)
        r2 = {}
        verifier("desactive entre l'envoi et l'import, il reste acquis",
                 CP.appliquer(r2, fiche, code, "DIX", le="08/11/2026")[0] and r2.get("montant_du") == "877.50")
        verifier("mais le formulaire le refuse", not CP.verifier(org, code, "DIX", "975")[0])
        CP.activer(org, "DIX", True)

        print("    la convention et la facture l'ecrivent")
        d, souci = convention.pour(code, ligne=p)
        verifier("la convention se calcule", bool(d), souci)
        if d:
            verifier("prix public, remise, code et total",
                     (d["prix_public"], d["remise"], d["code_promo"], d["total"]) == ("975", "97,50", "DIX", "877,50"),
                     (d.get("prix_public"), d.get("remise"), d.get("code_promo"), d.get("total")))
            html = convention.html(d)
            verifier("et le gabarit les imprime", "Remise accordée (code DIX)" in html and "877,50" in html)
        d0, _ = convention.pour(code, ligne=L.get("SANS"))
        verifier("sans code, pas de ligne de remise", d0 and not d0["remise"])
        verifier("un prix repris a la main n'affiche pas une remise qui ne s'additionne plus",
                 CP.remise_de(dict(p, montant_du="700"), "975", 700.0) == (0.0, ""))
        fa = facture.pour(fiche, "F-1", "Lea PROMO", 877.5, 1, remise={"code": "DIX", "montant": 97.5})
        verifier("la facture porte le prix public et la remise, centimes compris",
                 fa["remise"] == {"code": "DIX", "montant": "97,50", "prix": "975"} and fa["total"] == "877,50",
                 (fa["remise"], fa["total"]))
        verifier("un montant rond s'ecrit comme avant",
                 facture.pour(fiche, "F-2", "X", 975.0, 1)["total"] == "975")
        verifier("et son gabarit aussi", "Remise accordée (code DIX)" in facture.html(fa))

        print("    le lien de carte ne fait pas payer le plein tarif")
        verifier("975 euros dus : le lien Stripe", CP.lien_paiement(fiche, L.get("SANS")) == fiche["stripe_lien"])
        verifier("877 euros dus : pas de lien", CP.lien_paiement(fiche, p) == "")
        CP.poser(org, "DIX", "pourcentage", 10, stripe=True)
        verifier("sauf si le code existe aussi dans Stripe",
                 CP.lien_paiement(fiche, p) == fiche["stripe_lien"] + "?prefilled_promo_code=DIX",
                 CP.lien_paiement(fiche, p))
        CP.poser(org, "DIX", "pourcentage", 10, stripe=False)
        c = mails.contexte(fiche, p)
        verifier("le mail annonce son prix, sans lien de carte",
                 c["lien_paiement"] == "" and c["tarif"].replace("\u202f", "") == "877,50",
                 (c["lien_paiement"], c["tarif"]))
        bouton = {"type": "bouton", "libelle": "Régler", "lien": "{{lien_paiement}}"}
        verifier("et son bouton de paiement disparait", not mails._bloc_retenu(bouton, c))
        verifier("il reste pour qui doit le tarif", mails._bloc_retenu(bouton, mails.contexte(fiche, L.get("SANS"))))
    finally:
        CP.FICHIER, inv.FICHIER = garde["cp"], garde["inv"]
        _s.session, _s.etat = garde["s_session"], garde["s_etat"]
        suivi.session, suivi.rafraichir_statuts = garde["sv_session"], garde["raf"]
        I.marquer_importee, convention._images = garde["marq"], garde["img"]
        _s.SESSIONS.pop(code, None)
        del imp.ECHECS[:]


def tests_certificats():
    """LE CERTIFICAT D'USURES — 08/11/2026. Un fond Canva, trois choses ecrites
    par DFM : le titre, le nom et les dates. On verifie qu'elles tiennent, que
    « DR » ne s'ecrit que devant un praticien, et qu'il part avec l'attestation."""
    print("\n  LES CERTIFICATS")
    _isoler()
    import certificat as C
    import sessions as _s
    print("    les dates tiennent sous « Dates: »")
    for jours, attendu in ((["2026-11-04", "2026-11-05"], "4 et 5 novembre 2026"),
                           (["2026-10-31", "2026-11-01"], "31 octobre et 1er novembre 2026"),
                           (["2026-12-30", "2027-01-02"], "30 décembre 2026 et 2 janvier 2027"),
                           (["2027-01-06", "2027-03-10", "2027-05-19", "2027-12-03"],
                            "du 6 janvier au 3 décembre 2027"),
                           ([], "")):
        verifier("%s" % (attendu or "aucune journee"), C.dates_courtes(jours) == attendu,
                 C.dates_courtes(jours))
    print("    le nom tient sur le filet")
    D = C.DISPOSITION["nom"]
    court = C.corps_qui_tient("DR  LEVY Kelly", C._BEBAS, D["taille"], D["largeur"], D["espacement"])
    long_ = C.corps_qui_tient("DR  DE VILLAUCOURT-SAINT-EXUPERY Marie-Quitterie", C._BEBAS,
                              D["taille"], D["largeur"], D["espacement"])
    verifier("un nom court garde le corps du modele", court == D["taille"], court)
    verifier("un nom long est reduit pour tenir", long_ < D["taille"], long_)
    verifier("et il tient vraiment", C._chasse("DR  DE VILLAUCOURT-SAINT-EXUPERY Marie-Quitterie",
                                               C._BEBAS, D["espacement"]) * long_ <= D["largeur"] + 0.5)
    print("    « DR » devant un praticien seulement")
    verifier("chirurgien-dentiste : DR", C._praticien({"fonction": "Chirurgien-dentiste"}))
    verifier("fonction vide : la regle par defaut, praticien", C._praticien({"fonction": ""}))
    verifier("assistante dentaire : pas de DR", not C._praticien({"fonction": "Assistant(e) dentaire"}))
    print("    un fond par organisme et par formation")
    garde_sessions = dict(_s.SESSIONS)
    garde_fond, garde_session, garde_org = C.fond, _s.session, _s.organisme_de
    try:
        # D'autres essais remplacent organisme_de : on remet la vraie regle.
        _s.organisme_de = lambda c=None: ((_s.SESSIONS.get(c) or {}).get("organisme") or "").strip()
        _s.SESSIONS["essai-cert"] = {"organisme": "mon-organisme", "formation": "usures"}
        _s.SESSIONS["essai-cert-dsf"] = {"organisme": "dsf", "formation": "usures"}
        verifier("DSF n'herite pas du fond Smileclub", C.fond("essai-cert-dsf") is None)
        image = os.path.join(tempfile.mkdtemp(prefix="dfm-cert-"), "fond.jpg")
        with open(image, "wb") as f:
            f.write(b"\xff\xd8\xff\xd9")
        C.fond = lambda code: image if code == "essai-cert" else None
        _s.session = lambda c=None: {"code": c, "jours": ["2026-11-04", "2026-11-05"],
                                     "date_debut": "2026-11-04", "date_fin": "2026-11-05"}
        d = C.pour("essai-cert", {"nom": "Levy", "prenom": "Kelly", "fonction": "Chirurgien-dentiste"})
        verifier("le dossier se calcule", bool(d) and d["titre"] == "DR" and d["nom"] == "LEVY Kelly"
                 and d["dates"] == "4 et 5 novembre 2026", d and (d["titre"], d["nom"], d["dates"]))
        h = C.html(d) if d else ""
        verifier("le gabarit ecrit DR, le nom et les dates",
                 ">DR<" in h and "LEVY Kelly" in h and "4 et 5 novembre 2026" in h)
        verifier("les polices voyagent dans le document", h.count("data:font/woff2;base64,") == 4)
        a = C.pour("essai-cert", {"nom": "Baer", "prenom": "Sandy", "fonction": "Assistant(e) dentaire"})
        verifier("une assistante n'a pas de DR", a and a["titre"] == "" and ">DR<" not in C.html(a))
        verifier("sans fond, pas de certificat", C.pour("essai-cert-dsf", {"nom": "X"}) is None)
    finally:
        _s.SESSIONS.clear()
        _s.SESSIONS.update(garde_sessions)
        C.fond, _s.session, _s.organisme_de = garde_fond, garde_session, garde_org
    print("    chaque modele sa disposition")
    verifier("Usures : la disposition d'origine", C.disposition("usures") is C.DISPOSITION)
    mc = C.disposition("masterclass")
    verifier("Masterclass : « Date: » ecrit par DFM, aligne a droite",
             mc["dates"]["prefixe"] == "Date: " and mc["dates"]["alignement"] == "right")
    verifier("une formation inconnue retombe sur la disposition d'origine",
             C.disposition("inconnue") is C.DISPOSITION)
    print("    il part avec l'attestation, et seulement avec elle")
    racine = os.path.dirname(os.path.abspath(__file__))
    env = open(os.path.join(racine, "envoyer_attestation.py"), encoding="utf-8").read()
    verifier("l'envoi joint le certificat quand il existe",
             "_cert.existant(CODE, ligne)" in env and "message.attach(pj2)" in env)
    verifier("le traitement quotidien le fabrique apres l'attestation",
             open(os.path.join(racine, "dfm.py"), encoding="utf-8").read().index("generer_certificats.py")
             > open(os.path.join(racine, "dfm.py"), encoding="utf-8").read().index("generer_attestations.py"))
    verifier("le dossier de preuves le presente",
             "Certificat de fin de formation" in open(os.path.join(racine, "preuve.py"), encoding="utf-8").read()
             and '@app.route("/session/<code>/certificat/<mail>")' in open(os.path.join(racine, "app.py"),
                                                                           encoding="utf-8").read())
    import documents
    verifier("il se range avec les attestations dans le Drive",
             documents.CATEGORIES["certificat"][0] == documents.CATEGORIES["attestation"][0])


def tests_mail_du_certificat():
    """LE MAIL DU LENDEMAIN — 08/11/2026 : quand il part, et ce qu'il dit."""
    print("\n  LE MAIL DU CERTIFICAT")
    _isoler()
    from datetime import datetime as dt
    import certificat as C
    import mails as M
    garde = (C.fond, C.moment_envoi, C.ETAT)
    try:
        C.ETAT = os.path.join(tempfile.mkdtemp(prefix="dfm-cert-"), "etat.json")
        C.fond = lambda code: "fond.jpg" if code == "avec" else None
        C.moment_envoi = lambda code: dt(2027, 2, 6, 12, 30)
        verifier("sans certificat, l'attestation part quand meme",
                 C.a_envoyer_maintenant("sans", dt(2027, 2, 6, 13, 0))[0])
        verifier("pas avant le moment prevu",
                 not C.a_envoyer_maintenant("avec", dt(2027, 2, 6, 12, 29))[0])
        verifier("a l'heure dite, il part", C.a_envoyer_maintenant("avec", dt(2027, 2, 6, 12, 31))[0])
        verifier("une semaine plus tard, il ne part plus seul",
                 not C.a_envoyer_maintenant("avec", dt(2027, 2, 14, 13, 0))[0])
        C.poser_envoi("avec", auto=False)
        verifier("retenu, il ne part pas", not C.a_envoyer_maintenant("avec", dt(2027, 2, 6, 13, 0))[0])
        C.poser_envoi("avec", auto=True, envoye_le="06/02/2027 12:31")
        verifier("parti, il ne repart pas", not C.a_envoyer_maintenant("avec", dt(2027, 2, 6, 13, 0))[0])
    finally:
        C.fond, C.moment_envoi, C.ETAT = garde
    print("    ce qu'il dit")
    f = M.defaut("certificat")
    verifier("le modele existe et se range parmi les usages", bool(f) and "certificat" in M.USAGES)
    S = dict(FICHE, marque="Smileclub Formations", signature_mail="Franck")
    base = {"prenom": "Lea", "nom": "ESSAI", "mail": "lea@essai.test"}
    ctx = M.contexte(S, base, {"certificat": "1", "sans_certificat": "", "remise_fidelite": "1",
                               "documents_fin": "Ton certificat et ton attestation",
                               "lien_satisfaction": "https://essai.test/q",
                               "satisfaction_a_faire": "1", "satisfaction_faite": ""})
    r = M.rendre(f, ctx)
    h = r["html"]
    verifier("le code promo est dans son cadre", "REMISE10" in h and "dashed" in h)
    verifier("l'objet annonce le certificat et l'attestation", "Ton certificat et ton attestation" in r["objet"])
    ctx3 = M.contexte(S, base, {"certificat": "", "sans_certificat": "1", "remise_fidelite": "",
                                "documents_fin": "Ton attestation", "lien_satisfaction": "https://essai.test/q",
                                "satisfaction_a_faire": "1", "satisfaction_faite": ""})
    r3 = M.rendre(f, ctx3)
    verifier("sans certificat, le mail ne parle que de l'attestation",
             "certificat de fin" not in r3["html"] and "attestation de formation" in r3["html"]
             and r3["objet"].startswith("Merci Lea ! Ton attestation"), r3["objet"])
    verifier("sans code actif chez l'organisme, pas d'offre", "REMISE10" not in r3["html"])
    verifier("le bouton mene au questionnaire de la personne", "https://essai.test/q" in h and "Je donne mon avis" in h)
    ctx2 = M.contexte(S, base, {"certificat": "1", "lien_satisfaction": "https://essai.test/q",
                                "satisfaction_a_faire": "", "satisfaction_faite": "1"})
    h2 = M.rendre(f, ctx2)["html"]
    verifier("qui a deja repondu est remercie, pas supplie",
             "Je donne mon avis" not in h2 and "d'avoir pris le temps" in h2)
    verifier("la voie de reclamation reste visible", "Adresser une r" in h)


def tests_certificats_a_imprimer():
    """GENERER ET TELECHARGER LES CERTIFICATS — 08/11/2026 : pour l'imprimeur,
    avant la formation, et de nouveau pour une inscription tardive."""
    print("\n  LES CERTIFICATS A IMPRIMER")
    _isoler()
    import io
    import zipfile
    import acces
    import app as A
    import certificat as C
    racine = os.path.dirname(os.path.abspath(__file__))
    src = open(os.path.join(racine, "generer_certificats.py"), encoding="utf-8").read()
    verifier("la fabrication a l'avance existe", "AVANCE" in src and "not AVANCE" in src)
    verifier("elle ne refait que ce qui manque", "certificat.present(S[\"code\"], l)" in src)
    garde = (acces.protege, C.beneficiaires, C.existant, C.fond, dict(A.SESSIONS), A.fiche_session)
    try:
        acces.protege = lambda *a, **k: False
        A.SESSIONS["essai-cert"] = {"organisme": "mon-organisme", "formation": "usures"}
        A.fiche_session = lambda c=None: {"nom_formation": "Usures", "date_texte": "4 et 5 février 2027"}
        gens = [{"nom": "LEVY", "prenom": "Kelly", "mail": "kelly@essai.test"},
                {"nom": "COHEN", "prenom": "Sandy", "mail": "sandy@essai.test"}]
        C.beneficiaires = lambda code: gens
        C.existant = lambda code, l: b"%PDF-essai " + l["nom"].encode()
        C.fond = lambda code: "fond.jpg"
        r = A.app.test_client().post("/session/essai-cert/certificats/telecharger",
                                     data={"mails": "kelly@essai.test"})
        verifier("le telechargement rend un dossier compresse", r.status_code == 200
                 and r.mimetype == "application/zip", (r.status_code, r.mimetype))
        if r.status_code == 200:
            noms = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
            verifier("un seul dossier, et seulement le certificat coche",
                     noms == ["Certificats - Usures - 4 et 5 février 2027/Certificat - Kelly LEVY.pdf"], noms)
        r = A.app.test_client().post("/session/essai-cert/certificats/telecharger", data={"mails": ""})
        verifier("rien de coche, rien a telecharger", r.status_code == 404, r.status_code)
    finally:
        acces.protege, C.beneficiaires, C.existant, C.fond = garde[0], garde[1], garde[2], garde[3]
        A.SESSIONS.clear(); A.SESSIONS.update(garde[4]); A.fiche_session = garde[5]


def tests_fiche_session_deux_presentations():
    """LES PAGES REDESSINEES — 08/11/2026 (maquette A+) : la fiche de session,
    puis la bibliotheque, les questionnaires, les conventions et les
    reglements. Chaque ancienne page reste disponible : un reglage la ramene,
    sans rien redeployer."""
    print("\n  LES PAGES A+, NOUVELLES ET CLASSIQUES")
    import re
    import app as A
    import parametres as P
    racine = os.path.dirname(os.path.abspath(__file__))
    lire = lambda n: open(os.path.join(racine, "templates", n), encoding="utf-8").read()
    ids = lambda t: set(re.findall(r'id="([^"{]+)"', t))
    fn = lambda t: set(re.findall(r"function\s+(\w+)\s*\(", t))
    clic = lambda t: set(re.findall(r'onclick="(\w+)\(', t))
    liens = lambda t: set(x for x in re.findall(r'href="([^"{]*)', t) if x not in ("", "#"))
    route = open(os.path.join(racine, "app.py"), encoding="utf-8").read()
    for page, cle in (("session", "fiche_session"), ("formations", "page_formations"),
                      ("questionnaires", "page_questionnaires"), ("conventions", "page_conventions"),
                      ("reglements", "page_reglements"), ("dashboard", "page_accueil"),
                      ("journal", "page_journal")):
        neuve, ancienne = lire(page + ".html"), lire(page + "_classique.html")
        try:
            A.app.jinja_env.get_template(page + ".html")
            A.app.jinja_env.get_template(page + "_classique.html")
            verifier("%s : les deux pages se compilent" % page, True)
        except Exception as e:
            verifier("%s : les deux pages se compilent" % page, False, e)
        manque = (ids(ancienne) - ids(neuve)) | (fn(ancienne) - fn(neuve)) | (clic(ancienne) - clic(neuve)) | (liens(ancienne) - liens(neuve))
        verifier("%s : aucun element, fonction, bouton ni lien ne manque" % page, not manque, sorted(manque))
        reglage = [x for x in P.SCHEMA if x.get("cle") == cle]
        verifier("%s : le retour arriere est un reglage" % page, len(reglage) == 1
                 and [o[0] for o in reglage[0].get("options", [])] == ["nouvelle", "classique"])
        if page == "session":
            ecoute = '"session_classique.html" if _par("fiche_session", "nouvelle") == "classique"' in route
        else:
            ecoute = '_gabarit("%s", "%s")' % (page, cle) in route
        verifier("%s : et la route l'ecoute" % page, ecoute)
    garde = A._par
    try:
        A._par = lambda c, d=None: "classique"
        verifier("le reglage classique ramene l'ancienne page", A._gabarit("conventions", "page_conventions") == "conventions_classique.html")
        A._par = lambda c, d=None: d
        verifier("par defaut, la nouvelle", A._gabarit("conventions", "page_conventions") == "conventions.html")
    finally:
        A._par = garde


def tests_chrome_sans_restes():
    """CHROME NE LAISSE RIEN DERRIERE LUI — 14/11/2026. Ses brouillons
    remplissaient le /tmp du serveur (1,5 Mo par PDF) : le disque de 8 Go
    s'est sature deux fois, bloquant les sauvegardes et coupant des PDF."""
    print("\n  CHROME SANS RESTES")
    racine = os.path.dirname(os.path.abspath(__file__))
    src = open(os.path.join(racine, "pdf.py"), encoding="utf-8").read()
    verifier("ses fichiers temporaires vont dans le dossier efface", 'env["TMPDIR"] = dossier' in src)
    verifier("son cache aussi", '"--disk-cache-dir=" + os.path.join(dossier, "cache")' in src)
    verifier("et ce dossier est efface quoi qu'il arrive", "shutil.rmtree(dossier, ignore_errors=True)" in src)


def tests_date_limite_a_l_ecran():
    """LA DATE LIMITE DE REPONSE SE SAISIT A L'ECRAN — 14/11/2026. La balise
    {{date_limite}} lisait une valeur qu'aucun ecran ne permettait de poser."""
    print("\n  LA DATE LIMITE DE REPONSE, A L'ECRAN")
    import acces
    import app as A
    import sessions as _S
    racine = os.path.dirname(os.path.abspath(__file__))
    lire = lambda n: open(os.path.join(racine, "templates", n), encoding="utf-8").read()
    verifier("la creation de session propose le champ",
             'name="date_limite"' in lire("session_creer.html"))
    for page in ("session.html", "session_classique.html"):
        verifier("%s : la fiche permet de la changer" % page,
                 'id="sl_limite"' in lire(page) and "slEnregistrer('date_limite','sl_limite',this)" in lire(page))
    L = A._lire_date_limite
    verifier("vide : pas de date limite, et pas de refus", L("", "2027-01-06") == ("", None))
    verifier("la date du calendrier est gardee", L("2026-11-07", "2027-01-06") == ("2026-11-07", None))
    verifier("une date ecrite a la francaise aussi", L("07/11/2026", "2027-01-06") == ("2026-11-07", None))
    verifier("une saisie illisible est refusee", L("bientot", "2027-01-06")[0] is None)
    verifier("une date apres le premier jour est refusee", L("2027-02-01", "2027-01-06")[0] is None)
    fichier = {"essai-limite": {"formation": "x", "organisme": "mon-organisme",
                                "date_debut": "2027-01-06", "tarif": "6000"}}
    ecrit = []
    garde = (acces.protege, _S._charger_json, _S.enregistrer_session, dict(A.SESSIONS))
    try:
        acces.protege = lambda *a, **k: False
        _S._charger_json = lambda chemin: fichier
        _S.enregistrer_session = lambda code, fiche: ecrit.append(dict(fiche))
        A.SESSIONS["essai-limite"] = fichier["essai-limite"]
        client = A.app.test_client()
        r = client.post("/session/essai-limite/liens", data={"date_limite": "2026-11-07"}).get_json()
        verifier("enregistree depuis la fiche", r.get("ok") and ecrit
                 and ecrit[-1].get("date_limite") == "2026-11-07", r)
        verifier("le reste de la fiche ne bouge pas", ecrit and ecrit[-1].get("tarif") == "6000")
        fichier["essai-limite"]["date_limite"] = "2026-11-07"
        n = len(ecrit)
        r = client.post("/session/essai-limite/liens", data={"date_limite": "le 7"}).get_json()
        verifier("une saisie illisible n'ecrit rien", not r.get("ok") and len(ecrit) == n, r)
        r = client.post("/session/essai-limite/liens", data={"date_limite": ""}).get_json()
        verifier("vider le champ retire la date", r.get("ok") and "date_limite" not in ecrit[-1], r)
    finally:
        acces.protege, _S._charger_json, _S.enregistrer_session = garde[0], garde[1], garde[2]
        A.SESSIONS.clear(); A.SESSIONS.update(garde[3])


def tests_rappel_reglement_cycle():
    """LE RAPPEL AVANT LA FORMATION, ET LE REGLEMENT D'UN CYCLE — 14/11/2026.
    Esthetique 360 se solde avant le dernier module : le rappel du premier
    module ne doit ni dire « avant la formation » ni reclamer la somme entiere
    a qui a deja verse une partie."""
    print("\n  LE REGLEMENT DANS LE RAPPEL, FORMATION COURTE ET CYCLE")
    import convention as _cv
    import mails as M
    import suivi as SV
    E = M.encadre_reglement_rappel
    court = {"tarif": "975"}
    r = E(court, {"montant_du": "975", "paiement_recu_le": ""})
    verifier("formation courte : le texte d'avant, mot pour mot", r is not None
             and r["titre"] == "Ton r&egrave;glement ne nous est pas encore parvenu."
             and r["phrase"] == "Merci de le finaliser avant la formation (975 &euro;, d&eacute;jeuners inclus)."
             and r["carte"], r)
    verifier("formation courte reglee : pas d'encadre",
             E(court, {"montant_du": "975", "paiement_recu_le": "01/11/2026"}) is None)
    cycle = {"tarif": "6000", "modules": [
        {"numero": 1, "jours": ["2027-01-06", "2027-01-07", "2027-01-08"]},
        {"numero": 5, "jours": ["2027-12-01", "2027-12-02", "2027-12-03"]}]}
    v = lambda *m: SV.versements_texte([{"le": "01/11/2026", "montant": x, "mode": "virement",
                                         "reference": "", "recu": ""} for x in m])
    r = E(cycle, {"montant_du": "6000", "paiement_recu_le": "", "versements": ""})
    verifier("cycle sans versement : le tout, avant le dernier module", r is not None
             and _cv._euros(6000) in r["phrase"] and "dernier module" in r["phrase"]
             and "1er décembre 2027" in r["phrase"] and "avant la formation" not in r["phrase"]
             and r["carte"], r)
    r = E(cycle, {"montant_du": "6000", "paiement_recu_le": "", "versements": v("1500")})
    verifier("cycle en partie regle : le reste seulement, sans bouton carte", r is not None
             and _cv._euros(4500) in r["phrase"] and not r["carte"], r)
    verifier("cycle solde : pas d'encadre",
             E(cycle, {"montant_du": "6000", "paiement_recu_le": "", "versements": v("3000", "3000")}) is None)
    verifier("cycle a prix convenu : son prix, pas le tarif",
             _cv._euros(4000) in (E(cycle, {"montant_du": "4000", "paiement_recu_le": ""}) or {}).get("phrase", ""))


def tests_bilan_pedagogique():
    """LE BILAN PEDAGOGIQUE ET FINANCIER — 15/11/2026. Exercice, echeance,
    rappels et chiffres, par organisme. Rien ne part : l'envoi est remplace."""
    print("\n  LE BILAN PEDAGOGIQUE ET FINANCIER")
    import datetime as _dt
    import bpf as B
    D = _dt.date
    lbs = {"exercice_cloture": "31/12", "premier_exercice_debut": "30/06/2025",
           "premier_exercice_fin": "31/12/2026", "marque": "Smileclub Formations",
           "mail_contact": "essai@exemple.invalid"}
    ex = B.exercices(lbs, D(2026, 11, 15))
    verifier("premier exercice irregulier de dix-huit mois", ex[0] == (D(2025, 6, 30), D(2026, 12, 31)), ex[:2])
    verifier("puis l'annee civile", ex[1] == (D(2027, 1, 1), D(2027, 12, 31)), ex[:2])
    verifier("depot au 30 avril qui suit la cloture", B.echeance(ex[0], {}) == D(2027, 4, 30))
    aout = B.exercices({"exercice_cloture": "31/08"}, D(2026, 11, 15))
    e_aout = [x for x in aout if x[0] <= D(2026, 11, 15) <= x[1]][0]
    verifier("cloture au 31 aout : exercice a cheval", e_aout == (D(2026, 9, 1), D(2027, 8, 31)), e_aout)
    verifier("cloture au 31 aout : depot au 30 avril suivant", B.echeance(e_aout, {}) == D(2028, 4, 30))
    verifier("sans cloture renseignee : 31 decembre suppose", B._cloture({}) == ((31, 12), True))
    reg = {"campagnes": {"2027": {"ouverture": "2027-04-01", "limite": "2027-05-31"}}}
    verifier("campagne prolongee : la date du ministere prime", B.echeance(ex[0], reg) == D(2027, 5, 31))

    garde = (B._profil, B.FICHIER, os.environ.get("DFM_PROXY"))
    try:
        B._profil = lambda o: dict(lbs)
        B.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-bpf-"), "bpf.json")
        os.environ.pop("DFM_PROXY", None)
        aujourd = D(2026, 11, 15)
        e = B.etat("mon-organisme", aujourd, registre={})
        verifier("LBS : le bilan suivi est celui du premier exercice", e and e["exercice"] == ex[0], e and e["exercice"])
        verifier("LBS : 166 jours le 15/11/2026, exercice en cours",
                 e["jours"] == 166 and e["etat"] == "exercice_en_cours", (e["jours"], e["etat"]))
        verifier("pastille du menu : J-166, calme", B.pastille("mon-organisme", aujourd) ==
                 {"texte": "J-166", "classe": "bj-calme",
                  "titre": "Bilan pédagogique et financier à déposer avant le 30 avril 2027"})
        verifier("un bilan d'avant la mise en service n'est pas suivi",
                 B.cible({"exercice_cloture": "31/12"}, "dsf", aujourd, {})[0] == D(2026, 1, 1))
        verifier("rien a envoyer a 166 jours", B.rappels_dus("mon-organisme", aujourd, {})[0] is None)
        p, sautes, _ = B.rappels_dus("mon-organisme", D(2027, 4, 10), {})
        verifier("a J-20 : un seul rappel, le plus recent (l'ouverture du 1er avril)", p and p["palier"] == "ouverture", p)
        verifier("les plus anciens sont regroupes", [s["palier"] for s in sautes] == ["J-90", "J-60", "J-30"], sautes)
        import profil as _pr
        garde_l = _pr.lister
        _pr.lister = lambda: [{"id": "mon-organisme"}]
        try:
            verifier("hors serveur et sans envoi remplace : rien ne part",
                     B.envoyer_rappels(D(2027, 4, 10)) == [])
            boite = []
            envoi = lambda org, objet, paras, quoi: boite.append((org, objet)) or "essai@exemple.invalid"
            partis = B.envoyer_rappels(D(2027, 4, 10), envoyer=envoi)
            verifier("a J-20 : un mail, a l'organisme", len(boite) == 1 and boite[0][0] == "mon-organisme"
                     and "campagne est ouverte" in boite[0][1], boite)
            verifier("le lendemain : rien de plus", B.envoyer_rappels(D(2027, 4, 11), envoyer=envoi) == []
                     and len(boite) == 1, boite)
            B.marquer_depose("mon-organisme", B.cle(ex[0]), D(2027, 4, 12))
            verifier("une fois depose : plus de rappel", B.envoyer_rappels(D(2027, 4, 24), envoyer=envoi) == [])
            e2 = B.etat("mon-organisme", D(2027, 4, 24), exercice=ex[0])
            verifier("l'exercice depose s'affiche comme tel", e2["etat"] == "depose", e2["etat"])
            verifier("le suivi passe a l'exercice suivant", B.cible(lbs, "mon-organisme", D(2027, 4, 24))[0] == D(2027, 1, 1))
            B.annuler_depot("mon-organisme", B.cle(ex[0]))
            verifier("depot annule : les rappels reprennent",
                     B.envoyer_rappels(D(2027, 5, 1), envoyer=envoi) and "retard" in boite[-1][1].lower(), boite[-1:])
        finally:
            _pr.lister = garde_l
    finally:
        B._profil, B.FICHIER = garde[0], garde[1]
        if garde[2] is not None:
            os.environ["DFM_PROXY"] = garde[2]

    # LES CHIFFRES : une session de deux jours a cheval sur la cloture, trois
    # inscrits dont un annule, un present note, un atteste, et une facture.
    import sessions as _s
    import suivi as SV
    import factures as F
    S = dict(FICHE, code="essai-bpf", organisme="essai-org", duree_heures="14 heures",
             date_debut="2026-12-31", date_fin="2027-01-01", formateur="Dr Franck Moyal",
             jours=["2026-12-31", "2027-01-01"])
    garde_c = (dict(_s.SESSIONS), SV.lire_lignes_de, F.tout, _s.organisme_de, _s.session)
    try:
        # D'autres essais ont remplace ces deux fonctions pour toute la suite :
        # on remet ici leur comportement reel, le temps de compter.
        _s.organisme_de = lambda c=None: ((_s.SESSIONS.get(c) or {}).get("organisme") or "").strip()
        _s.session = lambda c=None: dict(_s.SESSIONS.get(c) or {})
        _s.SESSIONS["essai-bpf"] = S
        SV.lire_lignes_de = lambda code=None: [
            {"present": "oui", "fonction": "Chirurgien-dentiste", "annule_le": ""},
            {"attestation_le": "02/01/2027", "attestation_envoyee_le": "02/01/2027",
             "fonction": "Assistant(e) dentaire", "annule_le": ""},
            {"attestation_le": "02/01/2027", "fonction": "Chirurgien-dentiste", "annule_le": ""},
            {"present": "oui", "annule_le": "20/12/2026"}]
        F.tout = lambda: {"F2026-900": {"numero": "F2026-900", "organisme": "essai-org", "date": "15/12/2026",
                                        "total": 975, "type": "individuel", "client": "X", "session": "essai-bpf"},
                          "essai-org/F2026-900": {"numero": "F2026-900", "organisme": "essai-org", "date": "15/12/2026",
                                                  "total": 975, "type": "individuel"},
                          "F2027-001": {"numero": "F2027-001", "organisme": "essai-org", "date": "03/01/2027",
                                        "total": 500, "type": "client"}}
        c = B.chiffres("essai-org", (D(2026, 1, 1), D(2026, 12, 31)), D(2027, 2, 1))
        verifier("une seule session, pour la moitie de ses jours",
                 len(c["sessions"]) == 1 and c["sessions"][0]["heures"] == 7.0, c["sessions"])
        verifier("deux stagiaires : presence notee ou attestation envoyee ; ni l'annule, ni l'attestation seulement generee",
                 c["stagiaires"] == 2, c["stagiaires"])
        verifier("heures-stagiaires : 7 h x 2", c["heures_stagiaires"] == 14.0, c["heures_stagiaires"])
        verifier("une facture comptee une fois, dans son exercice",
                 c["produits"] == {"individuel": 975.0, "client": 0.0, "sous_traitance": 0, "total": 975.0}, c["produits"])
        verifier("le formateur et ses heures", c["formateurs"] and c["formateurs"][0]["heures"] == 7.0, c["formateurs"])
        verifier("specialite par defaut : 331 Sante", c["specialite"] == B.SPECIALITE_DEFAUT)
        lignes = B.csv_lignes("essai-org", (D(2026, 1, 1), D(2026, 12, 31)), D(2027, 2, 1))
        verifier("l'export porte les rubriques du formulaire", any(l[:1] == ["F-1"] for l in lignes))
    finally:
        _s.SESSIONS.clear()
        _s.SESSIONS.update(garde_c[0])
        SV.lire_lignes_de, F.tout, _s.organisme_de, _s.session = garde_c[1:]

    import app as A
    import acces
    garde_a = acces.protege
    try:
        acces.protege = lambda *a, **k: False
        r = A.app.test_client().get("/bilan-pedagogique")
        html = r.get_data(as_text=True)
        verifier("la page s'affiche", r.status_code == 200 and "Bilan pédagogique et financier" in html,
                 r.status_code)
        verifier("le menu porte l'entree et son compte a rebours",
                 'href="/bilan-pedagogique"' in html and "bpf-j" in html)
        r = A.app.test_client().get("/bilan-pedagogique/export.csv")
        verifier("l'export se telecharge", r.status_code == 200 and "Rubrique" in r.get_data(as_text=True))
    finally:
        acces.protege = garde_a


def tests_reglements_sans_demandes():
    """UNE DEMANDE A VALIDER N'EST PAS UN REGLEMENT ATTENDU — 15/11/2026.
    Quatorze demandes Esthetique 360 gonflaient la page de 84 000 €."""
    print("\n  LA PAGE REGLEMENTS NE COMPTE QUE LES INSCRITS")
    import app as A
    import acces
    import sessions as _s
    import suivi as SV
    def rangee(**kv):
        r = [""] * (max(SV.COL.values()) + 1)
        for k, v in kv.items():
            r[SV.COL[k]] = v
        return r
    grille = [["entete"],
              rangee(mail="a@exemple.invalid", nom="DEMANDE", prenom="A", horodateur="01/11/2026",
                     a_valider_le="10/11/2026"),
              rangee(mail="b@exemple.invalid", nom="INSCRIT", prenom="B", horodateur="01/11/2026",
                     signe_le="02/11/2026")]
    garde = (A._grilles_suivi, A.fiche_session, _s.visibles, _s.mode, acces.protege)
    try:
        A._grilles_suivi = lambda codes: {"essai-rg": grille}
        A.fiche_session = lambda code: {"tarif": "1000", "nom_formation": "Essai",
                                         "date_debut": "2027-03-01", "date_texte": "1er mars 2027"}
        _s.visibles = lambda *a, **k: ["essai-rg"]
        _s.mode = lambda c=None: "individuel"
        acces.protege = lambda *a, **k: False
        html = A.app.test_client().get("/reglements").get_data(as_text=True)
        import re as _re
        verifier("seul l'inscrit est attendu : 1 000 €", bool(_re.search(r'id="k_attendu">1\D000 €', html)),
                 html[html.find('id="k_attendu"'):html.find('id="k_attendu"') + 40])
        verifier("la demande a valider n'est pas listee", "DEMANDE" not in html and "INSCRIT" in html)
    finally:
        A._grilles_suivi, A.fiche_session, _s.visibles, _s.mode, acces.protege = garde


def tests_mentions_et_presences():
    """15/11/2026 : l'autorite d'enregistrement bien ecrite, la delegation sous
    la signature, et la presence cochee quand l'attestation part."""
    print("\n  MENTIONS LEGALES ET PRESENCES")
    import profil as PR
    import sessions as _s
    import suivi as SV
    verifier("préfet : auprès du préfet", PR.aupres("préfet de la région Île-de-France")
             == "auprès du préfet de la région Île-de-France")
    verifier("la préfecture : plus de « de la la »", PR.aupres("la préfecture de région d'Île-de-France")
             == "auprès de la préfecture de région d'Île-de-France")
    verifier("ancien libelle : inchange", PR.aupres("Direction Régionale (DIRECCTE)")
             == "auprès de la Direction Régionale (DIRECCTE)")
    verifier("vide : rien", PR.aupres("") == "")
    b = _s.balises_identite({"numero_declaration": "11756577975",
                             "prefecture_declaration": "préfet de la région Île-de-France",
                             "signataire_qualite": "Responsable pédagogique, par délégation du Président"})
    verifier("la convention dit « auprès du préfet »",
             b["{{mention_declaration_longue}}"] == "Déclaration d'activité : 11756577975 auprès du préfet de la région Île-de-France",
             b["{{mention_declaration_longue}}"])
    verifier("la qualite du signataire est une balise", b["{{signataire_qualite}}"].endswith("par délégation du Président"))
    garde_q = _s.COMMUN.get("signataire_qualite")
    try:
        _s.COMMUN["signataire_qualite"] = "Responsable pédagogique, par délégation du Président"
        verifier("un autre organisme sans qualite ne prend pas celle de l'organisme affiche",
                 _s.balises_identite({"numero_declaration": "1", "signataire_qualite": ""})["{{signataire_qualite}}"] == "")
    finally:
        if garde_q is None:
            _s.COMMUN.pop("signataire_qualite", None)
        else:
            _s.COMMUN["signataire_qualite"] = garde_q
    gab = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "convention.html"),
                  encoding="utf-8").read()
    verifier("et la convention l'affiche sous le nom", "c.signataire_qualite" in gab)
    verifier("elle suit l'organisme de la session", "signataire_qualite" in _s._CLES_PROFIL
             and "prefecture_declaration" in _s._CLES_PROFIL)
    ecrit = []
    garde = SV.ecrire
    try:
        SV.ecrire = lambda n, champ, valeur, code=None: ecrit.append((n, champ, valeur))
        l = {"_numero": 7, "present": ""}
        verifier("attestation envoyee : present coche", SV.cocher_present_atteste(l, "x") and ecrit == [(7, "present", "oui")], ecrit)
        verifier("presence deja notee : rien ne change", not SV.cocher_present_atteste({"_numero": 8, "present": "oui"}, "x")
                 and len(ecrit) == 1)
    finally:
        SV.ecrire = garde
    for f in ("envoyer_attestation.py", "envoyer_certificats.py"):
        src = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), f), encoding="utf-8").read()
        verifier("%s coche la presence a l'envoi" % f, "cocher_present_atteste" in src)


def tests_sauvegarde_externe():
    """LA COPIE CHIFFREE HORS DU SERVEUR — 15/11/2026. Le chiffrement est
    reel ; le stockage est simule, rien ne sort."""
    print("\n  LA SAUVEGARDE EXTERNE")
    import datetime as _dt
    import zipfile as _zf
    import sauvegarde_externe as SE
    tmp = tempfile.mkdtemp(prefix="dfm-se-test-")
    garde = (SE.CONFIG, SE.ETAT, SE._curl, os.environ.get("DFM_PROXY"))
    try:
        SE.CONFIG = os.path.join(tmp, "stockage_externe.json")
        SE.ETAT = os.path.join(tmp, "etat.json")
        verifier("sans configuration : rien", not SE.configuree() and SE.envoyer() is None)
        io.open(SE.CONFIG, "w", encoding="utf-8").write(json.dumps(
            {"bucket": "essai", "cle_acces": "SCWESSAI", "cle_secrete": "secret-essai", "phrase": "phrase-d-essai-tres-longue"}))
        verifier("configuree", SE.configuree() and SE.config()["point"] == "https://s3.fr-par.scw.cloud")
        archive = os.path.join(tmp, "DFM-local-2026-11-15-1930.zip")
        with _zf.ZipFile(archive, "w") as z:
            z.writestr("dfm.db", "base")
            z.writestr("documents/a.pdf", "pdf")
        stock = {}
        def faux_curl(c, methode, cle="", entree=None, sortie=None, requete="", tete=False):
            if methode == "PUT":
                stock[cle] = io.open(entree, "rb").read()
                return ""
            if tete:
                return "HTTP/1.1 200 OK\r\ncontent-length: %d\r\n" % len(stock[cle])
            if methode == "GET" and requete:
                return ('<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                        + "".join('<Contents><Key>%s</Key><LastModified>2026-11-15T19:31:00.000Z</LastModified>'
                                  '<Size>%d</Size></Contents>' % (k, len(v)) for k, v in stock.items())
                        + "<IsTruncated>false</IsTruncated></ListBucketResult>")
            if methode == "GET":
                io.open(sortie, "wb").write(stock[cle])
                return ""
            if methode == "DELETE":
                stock.pop(cle, None)
                return ""
        SE._curl = faux_curl
        r = SE.envoyer(archive)
        verifier("envoyee chiffree, sous dfm/", r and r["cle"] == "dfm/DFM-local-2026-11-15-1930.zip.enc"
                 and not stock[r["cle"]].startswith(b"PK"), r)
        verifier("rien de clair ne reste sur le disque", not os.path.exists(archive + ".enc"))
        t = SE.essai_restauration()
        verifier("la copie se dechiffre et s'ouvre, base comprise", t and t["fichiers"] == 2 and t["documents"] == 1, t)
        verifier("hors serveur : le passage du soir ne fait rien", (os.environ.pop("DFM_PROXY", None) or True)
                 and SE.passage_du_soir(archive) == [])
        stock["dfm/DFM-local-2026-10-01-1930.zip.enc"] = b"x"
        def vieux(c=None):
            return [("dfm/DFM-local-2026-10-01-1930.zip.enc", _dt.datetime(2026, 10, 1, 19, 31), 1),
                    (r["cle"], _dt.datetime(2026, 11, 15, 19, 31), 1)]
        garde_l = SE.lister
        SE.lister = vieux
        try:
            verifier("plus de 30 jours : retiree, la recente gardee",
                     SE.purger(_dt.datetime(2026, 11, 16)) == 1 and r["cle"] in stock
                     and "dfm/DFM-local-2026-10-01-1930.zip.enc" not in stock, list(stock))
        finally:
            SE.lister = garde_l
        src = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rapatrier.sh"), encoding="utf-8").read()
        verifier("les cles ne descendent pas sur le Mac", "--exclude=stockage_externe.json" in src)
    finally:
        SE.CONFIG, SE.ETAT, SE._curl = garde[0], garde[1], garde[2]
        if garde[3] is not None:
            os.environ["DFM_PROXY"] = garde[3]


def tests_pre_dfm():
    """LES FORMATIONS D'AVANT DFM — 15/11/2026. Archive en lecture seule ; elle
    nourrit le premier bilan de LBS, sans compter ce qui n'est pas prouve."""
    print("\n  LES FORMATIONS PRE-DFM")
    import datetime as _dt
    import pre_dfm as P
    import bpf as B
    tmp = os.path.join(tempfile.mkdtemp(prefix="dfm-pd-"), "pre_dfm.json")
    io.open(tmp, "w", encoding="utf-8").write(json.dumps({
        "genere_le": "2026-11-15 22:00", "periode_banque": ["2025-09-04", "2026-10-30"],
        "sessions": {
            "strat-essai": {"titre": "Strat", "formation": "Stratification", "jours": ["2025-10-20"], "heures": 7,
                            "organisme": "mon-organisme", "presence_archivee": True, "nb_listes": 3, "nb_presents": 2,
                            "nb_payants": 1, "facture": 900, "encaisse": 450, "rembourse": 0, "nb_ecarts": 1},
            "usures-essai": {"titre": "Usures", "formation": "Usures", "jours": ["2026-01-26", "2026-01-27"], "heures": 14,
                             "organisme": "mon-organisme", "presence_archivee": False, "nb_listes": 1, "nb_presents": 0,
                             "nb_payants": 1, "facture": 945, "encaisse": 945, "rembourse": 0, "nb_ecarts": 0},
            "autre-org": {"titre": "X", "formation": "X", "jours": ["2026-02-02"], "heures": 7, "organisme": "dsf",
                          "presence_archivee": True}},
        "personnes": [
            {"session": "strat-essai", "nom": "A", "statut": "Rapproché", "present": True, "facture_total": 450, "paye_total": 450,
             "factures": [{"numero": "S-1", "date": "20/10/2025", "total": 450, "type": "individuel"}], "paiements": [], "ecarts": []},
            {"session": "strat-essai", "nom": "B", "statut": "Facturé, paiement non retrouvé", "present": True, "facture_total": 450,
             "paye_total": 0, "factures": [{"numero": "S-2", "date": "20/10/2025", "total": 450, "type": "individuel"}],
             "paiements": [], "ecarts": ["x"]},
            {"session": "strat-essai", "nom": "C", "statut": "Prospect sans suite", "present": False, "factures": [], "paiements": []},
            {"session": "usures-essai", "nom": "D", "statut": "Rapproché", "present": False, "facture_total": 945, "paye_total": 945,
             "factures": [{"numero": "U-1", "date": "05/01/2026", "total": 945, "type": "individuel"}], "paiements": [], "ecarts": []}],
        "credits": [{"id": "B1", "date": "2025-12-16", "montant": 1680.0, "payeur": "UP CARE", "nature": "sous-traitance"}],
        "anomalies": [], "stripe": {}}))
    garde = P.FICHIER
    try:
        P.FICHIER = tmp
        verifier("un organisme ne voit que ses sessions", list(P.sessions("mon-organisme")) == ["strat-essai", "usures-essai"]
                 and list(P.sessions("dsf")) == ["autre-org"])
        l, f, a, h = P.pour_bilan("mon-organisme", _dt.date(2025, 6, 30), _dt.date(2026, 12, 31))
        verifier("les presents prouves seulement : 2 a la strat", l[0]["confirmes"] == 2 and l[0]["heures_stagiaires"] == 14.0, l[0])
        verifier("janvier sans attestation : zero compte, un a confirmer", l[1]["confirmes"] == 0 and l[1]["a_confirmer"] == 1, l[1])
        verifier("et une alerte le dit", any("aucune attestation" in x for x in a), a)
        verifier("les trois factures de l'exercice", sorted(x["numero"] for x in f) == ["S-1", "S-2", "U-1"])
        verifier("heures du formateur : 7 + 14", h == 21.0, h)
        l2, f2, _, _ = P.pour_bilan("mon-organisme", _dt.date(2027, 1, 1), _dt.date(2027, 12, 31))
        verifier("hors exercice : rien", not l2 and not f2)
        import sessions as _s
        import factures as _F
        garde_s, garde_f = dict(_s.SESSIONS), _F.tout
        try:
            _s.SESSIONS.clear()
            _F.tout = lambda: {}
            c = B.chiffres("mon-organisme", (_dt.date(2025, 6, 30), _dt.date(2026, 12, 31)), _dt.date(2026, 11, 15))
            verifier("la sous-traitance a sa ligne, et une alerte pour le cadre F-2",
                     c["produits"]["sous_traitance"] == 1680.0 and any("Sous-traitance" in x for x in c["alertes"]), c["produits"])
            verifier("le bilan les compte", c["stagiaires"] == 2 and c["produits"]["total"] == 1845.0 + 1680.0
                     and any(s.get("pre_dfm") for s in c["sessions"]), (c["stagiaires"], c["produits"]))
        finally:
            _s.SESSIONS.update(garde_s)
            _F.tout = garde_f
        import app as A
        import acces
        garde_a = acces.protege
        try:
            acces.protege = lambda *x, **k: False
            r = A.app.test_client().get("/pre-dfm")
            html = r.get_data(as_text=True)
            verifier("la page s'affiche", r.status_code == 200 and "Formations pré-DFM" in html and "Stratification" in html, r.status_code)
            verifier("l'export se telecharge", "Statut" in A.app.test_client().get("/pre-dfm/export.csv").get_data(as_text=True))
        finally:
            acces.protege = garde_a
    finally:
        P.FICHIER = garde


def tests_comptabilite():
    """LE VOLET COMPTABLE — 15/11/2026. Encaissements et pieces ; les pieces ne
    sortent jamais des documents de l'organisme."""
    print("\n  LA COMPTABILITE")
    import zipfile as _zf
    import comptabilite as C
    racine = tempfile.mkdtemp(prefix="dfm-cp-")
    os.makedirs(os.path.join(racine, "documents", "mon-organisme", "s", "facture"))
    os.makedirs(os.path.join(racine, "documents", "dsf"))
    io.open(os.path.join(racine, "documents", "mon-organisme", "s", "facture", "F1.pdf"), "wb").write(b"%PDF-1.4 essai")
    io.open(os.path.join(racine, "documents", "dsf", "autre.pdf"), "wb").write(b"%PDF-1.4 dsf")
    io.open(os.path.join(racine, "secret.pdf"), "wb").write(b"%PDF-1.4 hors")
    io.open(os.path.join(racine, "compta.json"), "w", encoding="utf-8").write(json.dumps({
        "organisme": "mon-organisme", "perimetre": "Activité 2026", "releves_jusquau": "2026-10-30",
        "encaissements": [{"id": "B1", "date": "2026-05-17", "montant": 940.0, "payeur": "X", "nature": "formation",
                           "rattachement": {"genre": "pre", "session": "s", "nom": "X", "session_libelle": "S"},
                           "pieces": [{"numero": "F1", "date": "2026-05-17", "montant": 940.0,
                                       "chemin": "documents/mon-organisme/s/facture/F1.pdf", "origine": "DFM"}],
                           "statut": "Justifié", "ecart": "", "libelle": "VIR X"},
                          {"id": "B2", "date": "2026-06-01", "montant": 500.0, "payeur": "Y", "nature": "formation",
                           "rattachement": None, "pieces": [], "statut": "Non rattaché", "ecart": "", "libelle": "VIR Y"}],
        "factures": [{"numero": "F1", "date": "2026-05-17", "client": "X", "session": "s", "session_libelle": "S", "montant": 940.0,
                      "chemin": "documents/mon-organisme/s/facture/F1.pdf", "origine": "DFM", "encaissements": ["B1"],
                      "encaisse": 940.0, "statut": "Encaissée", "note": ""}],
        "stripe": {"total": 0, "versements": 0}}))
    garde = (C.DOSSIER, C.FICHIER)
    try:
        C.DOSSIER, C.FICHIER = racine, os.path.join(racine, "compta.json")
        verifier("un autre organisme ne voit rien", C.donnees("dsf") == {})
        verifier("la piece de l'organisme se sert", C.chemin_piece("mon-organisme", "documents/mon-organisme/s/facture/F1.pdf"))
        verifier("pas de sortie par « .. »", C.chemin_piece("mon-organisme", "documents/mon-organisme/../../secret.pdf") is None)
        verifier("pas de piece d'un autre organisme", C.chemin_piece("mon-organisme", "documents/dsf/autre.pdf") is None)
        r = C.resume("mon-organisme")
        verifier("le resume", r["total_enc"] == 1440.0 and r["total_just"] == 940.0 and r["fac_enc"] == 940.0, r)
        z = _zf.ZipFile(io.BytesIO(C.dossier_zip("mon-organisme")))
        verifier("le dossier ZIP : deux tableaux et la facture", sorted(z.namelist()) ==
                 ["encaissements.csv", "factures.csv", "factures/2026-05/F1.pdf"], z.namelist())
        import app as A
        import acces
        garde_a = acces.protege
        try:
            acces.protege = lambda *x, **k: False
            cl = A.app.test_client()
            html = cl.get("/comptabilite").get_data(as_text=True)
            verifier("la page s'affiche", "Encaissements et pièces" in html and "F1" in html)
            verifier("la piece se telecharge", cl.get("/comptabilite/piece?chemin=documents/mon-organisme/s/facture/F1.pdf").data.startswith(b"%PDF"))
            verifier("une adresse forgee est refusee", cl.get("/comptabilite/piece?chemin=documents/mon-organisme/../../secret.pdf").status_code == 404)
        finally:
            acces.protege = garde_a
    finally:
        C.DOSSIER, C.FICHIER = garde


def tests_accuse_selon_situation():
    """L'ACCUSE ANNONCE LA BONNE SUITE — 08/11/2026 (Guillaume DUCHENE, liste
    d'attente, a qui l'on avait promis une convention)."""
    print("\n  L'ACCUSE DE RECEPTION SELON LA SITUATION")
    _isoler()
    import accuser_reception as AR
    import importer_demandes as imp
    import mails as M
    import sessions as _s
    garde = (imp._capacite, _s.etat)
    try:
        _s.etat = lambda c=None: {"statut_session": "ouverte"}
        imp._capacite = lambda code: (15, 15, True)
        verifier("session complete : liste d'attente",
                 AR.situation({"demande": "Je confirme ma demande d'inscription"}, {"formation": "x"}) == "attente")
        imp._capacite = lambda code: (10, 15, False)
        verifier("place libre : convention",
                 AR.situation({"demande": "Je confirme ma demande d'inscription"}, {"formation": "x"}) == "convention")
        verifier("demande de rappel : on recontacte",
                 AR.situation({"demande": "Je souhaite être recontacté(e) avant de m'inscrire"}, {}) == "recontact")
        def casse(code):
            raise RuntimeError("suivi illisible")
        imp._capacite = casse
        verifier("suivi illisible : phrase neutre",
                 AR.situation({"demande": "Je confirme"}, {"formation": "x"}) == "inconnue")
    finally:
        imp._capacite, _s.etat = garde
    f = M.defaut("accuse-reception")
    S = dict(FICHE, marque="Smileclub Formations")
    def rendu(quoi):
        return M.rendre(f, M.contexte(S, {"prenom": "Guillaume"},
                                      {"situation_" + s: ("1" if s == quoi else "") for s in AR.SITUATIONS}))["html"]
    h = rendu("attente")
    verifier("liste d'attente : aucune convention promise",
             "liste d'attente" in h and "convention de formation" not in h)
    verifier("place libre : la convention est annoncee", "convention de formation" in rendu("convention"))
    verifier("une seule suite annoncee",
             sum(x in rendu("recontact") for x in ("convention de formation", "liste d'attente", "recontactons")) == 1)


def tests_objectifs_attestation():
    """L'ATTESTATION ECRIT LES OBJECTIFS DE LA FICHE — 08/11/2026 (Usures, objectif C)."""
    print("\n  LES OBJECTIFS DE L'ATTESTATION")
    _isoler()
    import attestation as A
    import questionnaires as Q
    import sessions as _s
    garde = (_s.session, Q.modele_session, A._S.session if hasattr(A, "_S") else None)
    fiche = dict(FICHE, objectifs=["Objectif un", "Objectif deux", "Objectif trois nouveau"],
                 jours=[], formation="essai")
    vieux = {"seuil": 70, "objectifs": {"A": "Objectif un", "B": "Objectif deux",
                                         "C": "Ancien intitule composite"}, "questions": []}
    try:
        _s.session = lambda c=None: dict(fiche)
        Q.modele_session = lambda *a, **k: vieux
        d = A.pour(fiche["code"], {"nom": "X", "prenom": "Y", "mail": "x@essai.test"}, "")
        libelles = [o["libelle"] for o in d["objectifs"]]
        verifier("les intitules sont ceux de la fiche", libelles == fiche["objectifs"], libelles)
        verifier("dans l'ordre des cles du questionnaire", [o["cle"] for o in d["objectifs"]] == ["A", "B", "C"])
        vieux["objectifs"]["D"] = "Un quatrieme"
        d = A.pour(fiche["code"], {"nom": "X", "prenom": "Y", "mail": "x@essai.test"}, "")
        verifier("nombres differents : le questionnaire garde ses intitules",
                 [o["libelle"] for o in d["objectifs"]][2] == "Ancien intitule composite")
    finally:
        _s.session, Q.modele_session = garde[0], garde[1]


def tests_archive_et_verrous():
    """L'ARCHIVE DU SOIR NE DOIT PAS FAIRE SAUTER LE JOURNAL DE LA BASE — 31/10/2026.

    Le vrai scenario, avec une vraie base : DFM la tient ouverte, l'archive se
    fabrique dans le meme processus, puis un autre programme l'ouvre et la
    referme. C'est ce qu'un passage de dfm.py fait des dizaines de fois."""
    print("\n  L'ARCHIVE ET LES VERROUS DE LA BASE")
    import sqlite3
    import subprocess
    import zipfile
    import sauvegarde_locale as sl
    d = tempfile.mkdtemp(prefix="dfm-test-")
    chemin = os.path.join(d, "dfm.db")
    tenue = sqlite3.connect(chemin)
    tenue.execute("PRAGMA journal_mode=WAL")
    tenue.execute("CREATE TABLE t(v)")
    tenue.execute("INSERT INTO t VALUES ('encore dans le journal')")
    tenue.commit()
    tenue.execute("SELECT * FROM t").fetchall()
    numero = os.stat(chemin + "-wal").st_ino
    vrais = sl.DOSSIER, sl.CONTENU
    sl.DOSSIER, sl.CONTENU = d, ["dfm.db"]
    try:
        cible, n = sl.fabriquer(vers=os.path.join(d, "archives"))
    finally:
        sl.DOSSIER, sl.CONTENU = vrais
    subprocess.run([sys.executable, "-c",
                    "import sqlite3;c=sqlite3.connect(%r);c.execute('select * from t').fetchall();c.close()" % chemin])
    verifier("le journal de la base survit a l'archive",
             os.path.exists(chemin + "-wal") and os.stat(chemin + "-wal").st_ino == numero)
    extrait = os.path.join(d, "extrait")
    with zipfile.ZipFile(cible) as z:
        z.extract("dfm.db", extrait)
    lu = sqlite3.connect(os.path.join(extrait, "dfm.db"))
    verifier("l'archive contient ce qui etait encore dans le journal",
             lu.execute("SELECT v FROM t").fetchall() == [("encore dans le journal",)])
    verifier("et elle se relit sans defaut", lu.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
    lu.close()
    tenue.close()


def tests_inscrite_a_la_main():
    """CONFIRMEE PAR TELEPHONE, ELLE REMPLIT LE FORMULAIRE ENSUITE — 01/11/2026.

    L'import voyait une adresse connue, posait sa marque, et jetait ses reponses."""
    print("\n  INSCRITE A LA MAIN, PUIS ELLE REPOND")
    _isoler()
    import importer_demandes as imp
    import inscription as I
    import invitations as inv
    import sessions as _s
    import suivi

    _s.SESSIONS[FICHE["code"]] = dict(FICHE)
    _s.session = lambda c=None: dict(FICHE)
    _s.etat = lambda c=None: {"statut_session": "ouverte"}
    suivi.session = lambda c=None: dict(FICHE)
    suivi.rafraichir_statuts = lambda *a, **k: None
    marquees = []
    I.marquer_importee = lambda ident: marquees.append(ident)
    inv.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-inv-"), "invitations.json")

    suivi.ajouter({"nom": "ESSAI", "prenom": "Amelie", "mail": "amelie@essai.test",
                   "horodateur": "01/11/2026 11:00:00",
                   "demande": "Je confirme ma demande d'inscription",
                   "a_valider_le": "01/11/2026 11:00", "valide_le": "01/11/2026 11:00",
                   "montant_du": "4750"}, FICHE["code"])
    l = suivi.lire_lignes_de(FICHE["code"])[0]
    verifier("inscrite a la main, elle attend sa convention",
             suivi.calculer_statut(l) == "A contacter", suivi.calculer_statut(l))
    d = _demande("Autrenom", "Amelie", "Amelie@Essai.Test", ident=40)
    d["restrictions"] = "Sans porc"
    cree = imp.traiter(FICHE["code"], [d])
    lignes = suivi.lire_lignes_de(FICHE["code"])
    verifier("pas de seconde ligne", cree == 0 and len(lignes) == 1, (cree, len(lignes)))
    l = lignes[0]
    verifier("ses reponses completent sa ligne",
             l["restrictions"] == "Sans porc" and l["ville"] == "Paris", (l["restrictions"], l["ville"]))
    verifier("le prix arrete ne bouge pas", l["montant_du"] == "4750", l["montant_du"])
    verifier("le nom saisi par l'organisme ne bouge pas", l["nom"] == "ESSAI", l["nom"])
    verifier("sa validation reste acquise", bool(l["valide_le"]))
    verifier("la demande est marquee reprise", marquees == [40], marquees)

    script = open(os.path.join(DOSSIER, "envoyer_validation_cycle.py"), encoding="utf-8").read()
    verifier("le courriel porte le prix de la personne", 'ligne["montant_du"] = o.montant' in script)
    verifier("et ce prix ne part pas a toute une liste", "if o.montant and len(gens) != 1:" in script)


def tests_attestations_par_vagues():
    """UNE ATTESTATION SANS RESULTAT NE PART PAS PAR MEGARDE — 01/11/2026.

    La fenetre cochait d'office toute attestation existante. Masterclass d'octobre :
    onze documents aux cases vides, portant une consigne adressee a l'organisme,
    auraient suivi les trois complets au premier clic sur « Envoyer »."""
    print("\n  LES ATTESTATIONS PAR VAGUES")
    _isoler()
    gabarit = open(os.path.join(DOSSIER, "templates", "attestation.html"), encoding="utf-8").read()
    verifier("le stagiaire ne lit plus de consigne a l'organisme",
             "avant de remettre cette attestation" not in gabarit)
    source = open(os.path.join(DOSSIER, "attestation.py"), encoding="utf-8").read()
    verifier("la signature n'est plus vide en dur", '"signature": ""' not in source)
    verifier("elle suit l'organisme de la session",
             'image_en_ligne("signature_fichier", _S.organisme_de(code_session)' in source)
    fenetre = open(os.path.join(DOSSIER, "templates", "session.html"), encoding="utf-8").read()
    verifier("la fenetre ne coche pas une attestation sans resultat",
             "if(!g.complete){ etat = '<span class=\"at-etat at-absente\">évaluation de sortie pas encore reçue</span>'; coche = \"\"; }" in fenetre)

    print("    la validation par le responsable ne fait pas semblant")
    import attestation as _att
    valide = _att.valider_par_le_responsable(
        {"objectifs": [{"cle": "A", "libelle": "Objectif", "score": None, "etat": ""}],
         "score_fin": None, "score_init": None, "progression": None, "seuil": 70})
    verifier("tous les objectifs sont acquis", [o["etat"] for o in valide["objectifs"]] == ["acquis"])
    rendu = _att.html(valide)
    verifier("la mention d'absence disparait", "Évaluation de sortie non enregistrée" not in rendu)
    verifier("elle ne pretend pas a des questionnaires corriges", "questionnaires d'entrée" not in rendu)
    verifier("elle dit qui a apprecie", "appréciées par le responsable pédagogique" in rendu)
    verifier("aucun score n'est invente", "Résultat global" not in rendu)
    ordinaire = _att.html({"objectifs": [{"cle": "A", "libelle": "Objectif", "score": None, "etat": ""}],
                           "score_fin": None, "score_init": None, "progression": None, "seuil": 70})
    verifier("sans decision, la mention reste", "Évaluation de sortie non enregistrée" in ordinaire)

    import app as A
    import suivi as _suivi
    lignes = [
        {"_numero": 2, "mail": "a@essai.test", "prenom": "A", "nom": "A", "present": "oui",
         "attestation_envoyee_le": "01/11/2026", "annule_le": ""},
        {"_numero": 3, "mail": "b@essai.test", "prenom": "B", "nom": "B", "present": "",
         "attestation_envoyee_le": "", "annule_le": ""},
        {"_numero": 4, "mail": "c@essai.test", "prenom": "C", "nom": "C", "present": "oui",
         "attestation_envoyee_le": "", "annule_le": ""},
    ]
    ecrit = []
    vrais = A.fiche_session, A._lignes_onglet, _suivi.ecrire_lignes
    A.fiche_session = lambda code: {"code": code}
    A._lignes_onglet = lambda S: lignes
    _suivi.ecrire_lignes = lambda donnees, code: ecrit.extend(donnees)
    try:
        A._pointer_presences("essai", ["b@essai.test"])
    finally:
        A.fiche_session, A._lignes_onglet, _suivi.ecrire_lignes = vrais
    numeros = {n: d.get("present") for n, d in ecrit}
    verifier("la deuxieme vague pointe les siens", numeros.get(3) == "oui", numeros)
    verifier("la premiere vague garde sa presence", 2 not in numeros, numeros)
    verifier("decocher reste possible pour qui n'a rien recu", numeros.get(4) == "", numeros)


def tests_lien_produit():
    """L'ADRESSE, PAS LA PHRASE — 25/10/2026.

    « _lien_produit » rendait la LIGNE ENTIERE imprimee par un script. Tant que
    celui-ci n'imprimait que l'adresse, cela revenait au meme. Depuis qu'il
    annonce « -> Feuille rangee. https://... », c'est la phrase complete qui
    etait enregistree comme lien, et l'ecran tentait de l'ouvrir : erreur.

    Constate le 25/10/2026 sur Masterclass octobre et Usures novembre, a la
    cloture des inscriptions. Les feuilles etaient bien produites ; c'est leur
    adresse qui ne menait nulle part.
    """
    print()
    print("  L'ADRESSE D'UN DOCUMENT PRODUIT")
    source = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"),
                  encoding="utf-8").read()
    bloc = source[source.index("def _lien_produit("):]
    # Jusqu'a la fin de la fonction, et non jusqu'a la premiere ligne vide :
    # celle-ci tombe au milieu du docstring.
    bloc = bloc[:bloc.index("\n# Champs dont la modification")]
    verifier("elle ne rend plus la ligne entiere", "return l.strip()" not in bloc)
    verifier("elle cherche une adresse", 'https?://' in bloc)
    verifier("les deux hotes sont toujours acceptes",
             "docs.google.com" in bloc and "drive.google.com" in bloc)

    # On rejoue la fonction sans importer app, qui met plus d'une minute.
    import re as _re

    def extraire(sortie):
        for l in (sortie or "").splitlines():
            if "docs.google.com" not in l and "drive.google.com" not in l:
                continue
            m = _re.search(r"https?://\S+", l)
            if m:
                return m.group(0).rstrip(".,;:)»\"'")
        return ""

    for sortie, attendu, quoi in (
            ("-> Feuille rangee. https://drive.google.com/file/d/1N/view",
             "https://drive.google.com/file/d/1N/view", "la phrase du script"),
            ("https://drive.google.com/file/d/1a/view",
             "https://drive.google.com/file/d/1a/view", "l'adresse seule"),
            ("-> Doc : https://docs.google.com/document/d/1x/edit.",
             "https://docs.google.com/document/d/1x/edit", "un point final"),
            ("-> ECHEC : rien", "", "aucune adresse"),
            ("", "", "sortie vide")):
        verifier("%-22s -> adresse propre" % quoi, extraire(sortie) == attendu,
                 extraire(sortie))

    print("    et le script imprime bien une phrase, pas une adresse nue")
    gen = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "generer_emargement.py"), encoding="utf-8").read()
    verifier("« Feuille rangee. » precede l'adresse",
             'print("-> Feuille rangee. " + lien)' in gen)


def tests_mur_smtp():
    """LE MUR SMTP SE MESURE UNE FOIS — 25/10/2026.

    Scaleway ferme en sortie les ports 25, 465, 587 et 2525. Le repli sur
    l'API Google marchait depuis le 23/08/2026, mais on payait le mur A CHAQUE
    DESTINATAIRE : l'envoi du courriel 01 aux douze praticiens d'Esthetique 360
    a pris dix minutes, dont neuf d'attente pure.

    CE QUI DOIT TENIR :
      - le premier courrier essaie le SMTP, les suivants n'attendent plus ;
      - le souvenir EXPIRE : le jour ou le port s'ouvre, DFM le decouvre seul ;
      - un refus d'AUTHENTIFICATION n'est pas un mur — sinon un mot de passe
        faux ferait basculer tous les courriers a l'API en silence ;
      - le verrou d'identite tient : pas de courrier sous la mauvaise entite.
    """
    import socket
    import time as _t
    from email.mime.text import MIMEText
    import courrier as _c
    print()
    print("  LE MUR SMTP")

    vrai_smtp, vrai_ssl = _c.smtplib.SMTP, _c.smtplib.SMTP_SSL
    vrai_reglages, vrai_compte, vraie_api = _c.reglages, _c.compte_google, _c._par_api
    essais = {"n": 0}

    class Mur:
        def __init__(self, *a, **k):
            essais["n"] += 1
            raise socket.timeout("timed out")

    class Refus:
        def __init__(self, *a, **k):
            essais["n"] += 1
            raise _c.smtplib.SMTPAuthenticationError(535, b"refus")

    partis = []
    try:
        _c.reglages = lambda o=None: {"serveur": "x", "port": 587, "tls": True,
                                      "identifiant": "i", "mot_de_passe": "m",
                                      "adresse": "of@essai.test"}
        _c.compte_google = lambda: "of@essai.test"
        _c._par_api = lambda m: partis.append(m["To"]) or True

        def douze():
            del partis[:]
            essais["n"] = 0
            _c._MUR["jusqu_a"] = 0.0
            for i in range(12):
                m = MIMEText("x")
                m["To"] = "n%d@essai.test" % i
                _ENVOYER_REEL(m, "mon-organisme")

        print("    douze courriers ne paient le mur qu'une fois")
        _c.smtplib.SMTP = _c.smtplib.SMTP_SSL = Mur
        douze()
        verifier("une seule tentative SMTP", essais["n"] == 1, essais["n"])
        verifier("et les douze partent quand meme", len(partis) == 12, len(partis))
        verifier("le mur est retenu", _c._mur_dresse())

        print("    le souvenir expire")
        verifier("il dure dix minutes", _c.MUR_DUREE == 600, _c.MUR_DUREE)
        _c._MUR["jusqu_a"] = _t.time() - 1
        verifier("passe ce delai, DFM reessaie", not _c._mur_dresse())

        print("    un refus d'authentification n'est pas un mur")
        _c.smtplib.SMTP = _c.smtplib.SMTP_SSL = Refus
        douze()
        verifier("chaque courrier retente", essais["n"] == 12, essais["n"])
        verifier("et le mur reste baisse", not _c._mur_dresse())

        print("    le verrou d'identite tient")
        _c.smtplib.SMTP = _c.smtplib.SMTP_SSL = Mur
        _c.compte_google = lambda: "quelqu-un-dautre@essai.test"
        _c._MUR["jusqu_a"] = 0.0
        del partis[:]
        m = MIMEText("x")
        m["To"] = "z@essai.test"
        leve = False
        try:
            _ENVOYER_REEL(m, "mon-organisme")
        except Exception:
            leve = True
        verifier("le secours est refuse", leve)
        verifier("et rien n'est parti", partis == [], partis)

        print("    le delai d'attente est court")
        verifier("cinq secondes, et non trente", _c.DELAI_SMTP == 5, _c.DELAI_SMTP)
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "courrier.py"), encoding="utf-8").read()
        verifier("plus aucun timeout=30", "timeout=30" not in src)
        verifier("le SMTP n'a pas ete retire",
                 "smtplib.SMTP(" in src and "EN SECOURS, JAMAIS EN PREMIER" in src)
    finally:
        _c.smtplib.SMTP, _c.smtplib.SMTP_SSL = vrai_smtp, vrai_ssl
        _c.reglages, _c.compte_google, _c._par_api = vrai_reglages, vrai_compte, vraie_api
        _c._MUR["jusqu_a"] = 0.0


def tests_ordre_de_la_chaine():
    """CE QUE L'ESSAI DE FRANCK A REVELE — 25/10/2026.

    Il a signe sa convention et recu SA FACTURE au lieu de sa convention
    signee. Trois defauts, et les trois sont gardes ici.

      1. LE MAIL DE CONFIRMATION MOURAIT SUR UNE PIECE ABSENTE. Il annoncait
         « plan d'acces introuvable, le mail partira sans », puis attachait
         quand meme et levait sur un None. Esthetique 360 n'a pas de fiche
         d'acces : la confirmation n'est jamais partie.

      2. LA FACTURE N'ATTENDAIT RIEN. Depuis qu'une formation peut facturer
         des l'inscription, « signe_le » suffisait a la declencher — et comme
         elle n'a besoin d'aucune piece, elle partait quand la confirmation
         echouait. L'ordre est desormais une CONDITION, pas un rang d'etape.

      3. LE TEXTE DE LA FACTURE PARLAIT D'UN REGLEMENT RECU. Il n'y en avait
         qu'un, ecrit pour une facture acquittee. Il est parti a quelqu'un qui
         n'avait rien verse.
    """
    import mails as _m
    print()
    print("  L'ORDRE DE LA CHAINE, ET CE QUI L'A CASSE")
    ici = os.path.dirname(os.path.abspath(__file__))

    print("    une piece absente ne tue plus le courrier")
    for fichier, ce_que_c_est in (("envoyer_mail_confirmation.py", "la confirmation"),
                                  ("envoyer_mail_signature.py", "la convention a signer")):
        src = open(os.path.join(ici, fichier), encoding="utf-8").read()
        bloc = src[src.index("message.attach(logo)"):]
        nus = [l for l in bloc.splitlines()
               if "MIMEApplication(" in l and "if " not in l]
        gardes = bloc.count("if ") >= bloc.count("MIMEApplication(")
        verifier("%-24s chaque piece est gardee" % ce_que_c_est, gardes,
                 "%d piece(s), %d garde(s)" % (bloc.count("MIMEApplication("), bloc.count("if ")))
    rap = open(os.path.join(ici, "envoyer_rappel.py"), encoding="utf-8").read()
    verifier("la convocation ecartait deja ses pieces illisibles",
             "ne doit pas empecher la convocation de partir" in rap)

    print("    la page de signature montre le prix de la personne")
    sig = open(os.path.join(ici, "envoyer_mail_signature.py"), encoding="utf-8").read()
    verifier("le lien ne porte plus le tarif de la session",
             '"montant": S.get("tarif")' not in sig)
    verifier("il porte le montant de la ligne",
             '"montant": _montant_affiche(ligne, S)' in sig)
    verifier("qui passe par montant_attendu", "suivi.montant_attendu(" in sig)
    verifier("sans decimale inutile", 'float(v).is_integer()' in sig)
    etat = open(os.path.join(ici, "etat_session.py"), encoding="utf-8").read()
    verifier("le bilan de session compte les prix de chacun",
             "sum(suivi.montant_attendu(" in etat
             and "len(actifs) * float" not in etat)

    print("    la facture attend le mail de confirmation")
    gen = open(os.path.join(ici, "generer_factures.py"), encoding="utf-8").read()
    verifier("« mail2_envoye_le » est dans la condition",
             'l["signe_le"] and l["mail2_envoye_le"]' in gen)
    verifier("et la selection d'avant n'a pas bouge",
             'l["paiement_recu_le"] and not l["facture_le"]' in gen)

    print("    le texte de la facture suit l'etat de la facture")
    verifier("l'usage « facture-a-regler » existe", "facture-a-regler" in _m.USAGES)
    verifier("DFM en fournit un texte", bool(_m.defaut("facture-a-regler")))
    S = {"tarif": "6000", "adresse": "x", "nom_formation": "Essai",
         "titre_complet": "Essai", "jours": ["2027-01-06"],
         "mail_contact": "contact@essai.test"}
    r = _m.rendre(_m.pour_formation("", "facture-a-regler"),
                  _m.contexte(S, {"prenom": "Camille", "montant_du": "5000"}))
    import html as _h
    propre = _h.unescape(r["html"])
    verifier("il n'annonce aucun reglement recu",
             "reçu ton règlement" not in propre and "facture acquittée" not in propre)
    verifier("il dit au contraire qu'elle ne l'est pas encore",
             "pas encore acquittée" in propre)
    verifier("il annonce le montant de la personne", "5 000" in r["html"], r["html"][:0])
    verifier("et porte l'IBAN", "IBAN" in r["html"])
    verifier("aucune balise oubliee", "{{" not in r["html"] and "}}" not in r["html"])
    env = open(os.path.join(ici, "envoyer_facture.py"), encoding="utf-8").read()
    verifier("l'envoi choisit d'apres « paiement_recu_le »",
             'ligne.get("paiement_recu_le")' in env and '"facture-a-regler"' in env)
    verifier("et non d'apres un reglage de formation",
             "facture_a_l_inscription" not in env)
    ancien = _m.rendre(_m.pour_formation("", "facture"),
                       _m.contexte(S, {"prenom": "Camille"}))
    verifier("la facture acquittee, elle, dit toujours la meme chose",
             "reçu ton règlement" in _h.unescape(ancien["html"]))


def tests_versements():
    """PLUSIEURS VERSEMENTS SUR UNE MEME LIGNE — 25/10/2026, pour Esthetique 360.

    DFM n'acceptait QU'UN reglement par personne : quatre cases, et un refus
    pour le second. Un cycle d'un an a 6 000 euros se regle en plusieurs
    virements.

    CE QUI DOIT TENIR, ET C'EST TOUT L'ENJEU : les inscrits des formations
    courtes ne doivent rien voir changer. Leur cellule de versements est vide,
    mais leurs quatre cases sont remplies — DFM doit leur reconstituer un
    versement unique sans qu'on ait rien reecrit chez eux.
    """
    import suivi as _sv
    print()
    print("  LES VERSEMENTS")
    vide = {c: "" for c in _sv.COL}
    # une ligne arrivee jusqu'a l'etape du reglement
    pret = dict(vide, mail1_envoye_le="x", signe_le="x", convention_pdf_le="x",
                mail2_envoye_le="x")

    print("    un montant saisi se lit comme un nombre")
    for brut, attendu in (("975", 975.0), ("6 000", 6000.0), ("2 000,00 €", 2000.0),
                          ("1234.5", 1234.5), ("", 0.0), ("beaucoup", 0.0)):
        verifier("« %s » vaut %g" % (brut, attendu),
                 _sv.euros(brut) == attendu, _sv.euros(brut))

    print("    une ligne d'AVANT retrouve son versement unique")
    ancien = dict(pret, montant_du="975", montant_recu="975",
                  paiement_recu_le="12/10/2026", mode_paiement="Virement",
                  reference_paiement="USURES-NOV26-DUPONT")
    v = _sv.versements(ancien)
    verifier("un seul versement", len(v) == 1, len(v))
    verifier("avec son montant", v[0]["montant"] == "975", v[0])
    verifier("sa date", v[0]["le"] == "12/10/2026", v[0])
    verifier("et son mode", v[0]["mode"] == "Virement", v[0])
    verifier("sans cellule de versements", not ancien["versements"])
    verifier("le total est le sien", _sv.total_verse(ancien) == 975.0)
    verifier("elle ne doit plus rien", _sv.solde(ancien) == 0.0)
    verifier("et son statut n'a pas bouge",
             _sv.calculer_statut(ancien) == "Reglee", _sv.calculer_statut(ancien))

    print("    une ligne qui n'a rien paye n'invente pas de versement")
    verifier("aucun versement", _sv.versements(dict(pret)) == [])
    verifier("le statut est celui d'avant",
             _sv.calculer_statut(dict(pret, montant_du="975")) == "En attente reglement",
             _sv.calculer_statut(dict(pret, montant_du="975")))

    print("    trois virements s'ecrivent et se relisent")
    trois = [{"le": "12/01/2027", "montant": "2000", "mode": "Virement",
              "reference": "VIR-0042", "recu": "https://essai.test/r1.pdf"},
             {"le": "15/03/2027", "montant": "2 000,00 €", "mode": "Virement",
              "reference": "VIR-0109", "recu": ""},
             {"le": "02/06/2027", "montant": "1500", "mode": "Carte",
              "reference": "", "recu": ""}]
    cellule = _sv.versements_texte(trois)
    verifier("une ligne par virement", cellule.count("\n") == 2, repr(cellule))
    cycle = dict(pret, montant_du="6000", versements=cellule)
    relu = _sv.versements(cycle)
    verifier("les trois reviennent", len(relu) == 3, len(relu))
    verifier("dans l'ordre", [x["le"] for x in relu] == [x["le"] for x in trois], relu)
    verifier("le recu du premier est garde",
             relu[0]["recu"] == "https://essai.test/r1.pdf", relu[0])
    verifier("5 500 encaisses", _sv.total_verse(cycle) == 5500.0, _sv.total_verse(cycle))
    verifier("il reste 500", _sv.solde(cycle) == 500.0, _sv.solde(cycle))
    verifier("le statut dit « Reglement partiel »",
             _sv.calculer_statut(cycle) == "Reglement partiel",
             _sv.calculer_statut(cycle))

    print("    une reference ne peut pas couper la ligne")
    sale = _sv.versements_texte([{"le": "01/01/2027", "montant": "100",
                                  "mode": "Virement",
                                  "reference": "A | B\nC", "recu": ""}])
    verifier("le « | » de trop est neutralise", sale.count("|") == 4, repr(sale))
    verifier("et le retour a la ligne aussi", "\n" not in sale, repr(sale))
    verifier("le versement se relit entier",
             len(_sv.versements(dict(pret, versements=sale))) == 1, repr(sale))

    print("    le dernier virement solde, et le statut suit")
    solde_ = dict(cycle, paiement_recu_le="20/09/2027",
                  versements=_sv.versements_texte(
                      trois + [{"le": "20/09/2027", "montant": "500",
                                "mode": "Virement", "reference": "VIR-0311",
                                "recu": ""}]))
    verifier("6 000 encaisses", _sv.total_verse(solde_) == 6000.0)
    verifier("plus rien a payer", _sv.solde(solde_) == 0.0)
    verifier("« Reglee »", _sv.calculer_statut(solde_) == "Reglee",
             _sv.calculer_statut(solde_))

    print("    un invite ne doit rien, meme si un versement est saisi")
    inv = dict(cycle, invite_le="24/10/2026")
    verifier("son solde est nul", _sv.solde(inv) == 0.0, _sv.solde(inv))
    verifier("et son statut reste « Invitee »",
             _sv.calculer_statut(inv) == "Invitee", _sv.calculer_statut(inv))

    print("    un trop-percu ne fabrique pas une dette a rebours")
    trop = dict(pret, montant_du="975",
                versements=_sv.versements_texte([{"le": "01/01/2027", "montant": "1000",
                                                  "mode": "Virement", "reference": "",
                                                  "recu": ""}]))
    verifier("le solde ne passe pas sous zero", _sv.solde(trop) == 0.0, _sv.solde(trop))

    print("    les ecrans comptent les acomptes, et les prix de chacun")
    ici = os.path.dirname(os.path.abspath(__file__))
    source = open(os.path.join(ici, "donnees.py"), encoding="utf-8").read()
    resume = source[source.index("def _resume("):]
    resume = resume[:resume.index("\ndef ")]
    verifier("l'encaisse passe par total_verse", "total_verse(l)" in resume)
    verifier("elle ne se limite plus aux lignes soldees",
             'if l["paiement_recu_le"]:' not in resume)
    verifier("la fiche d'un praticien compte ses acomptes aussi",
             'p["total_paye"] += __import__("suivi").total_verse(l)' in source)
    verifier("l'attendu est la somme des montants dus",
             "montant_attendu" in source and "len(payants) * tarif" not in source)

    print("    la saisie accepte un versement de plus, et en retire un seul")
    app_ = open(os.path.join(ici, "app.py"), encoding="utf-8").read()
    bloc = app_[app_.index("def enregistrer_reglement("):]
    bloc = bloc[:bloc.index("@app.route", 10)]
    # On cherche le REFUS, pas la phrase : le commentaire de la route cite
    # encore l'ancien message pour dire ce qui a change, et c'est voulu.
    verifier("le refus du second reglement a disparu",
             'message": "Un reglement est deja enregistre' not in bloc)
    verifier("elle ajoute a la liste", "liste.append(" in bloc)
    verifier("montant_recu porte le total", '"%g" % verse' in bloc)
    verifier("paiement_recu_le n'est pose qu'au solde",
             "if solde <= 0:" in bloc and 'cible["paiement_recu_le"] = quand' in bloc)
    corr = app_[app_.index("def corriger_reglement("):]
    corr = corr[:corr.index("def _grilles_suivi(")]
    verifier("la correction designe un rang", '"rang"' in corr)
    verifier("et ne vide plus les quatre cases d'un coup",
             'vides = ["montant_recu"' not in corr)

    print("    le recu d'un versement")
    import recu as _recu
    S = {"tarif": "6000", "adresse": "61 rue Balard - 75015 Paris",
         "jours": ["2027-01-06", "2027-01-07"], "nom_formation": "Essai",
         "titre_complet": "Essai", "organisme": "mon-organisme",
         "mail_contact": "contact@essai.test"}
    d = _recu.pour(S, "R-ESS-DURAND-2", "Camille DURAND",
                   {"le": "15/03/2027", "montant": "2000", "mode": "Virement",
                    "reference": "VIR-0109"}, 4000.0, 6000.0, civilite="Docteur ")
    verifier("il porte le montant de CE versement",
             d["unitaire"] == "2 000", repr(d["unitaire"]))
    verifier("ce qui est verse en tout", d["verse"] == "4 000", repr(d["verse"]))
    verifier("et ce qu'il reste", d["reste"] == "2 000", repr(d["reste"]))
    fini = _recu.pour(S, "R-ESS-DURAND-3", "Camille DURAND",
                      {"le": "20/09/2027", "montant": "2000", "mode": "Virement",
                       "reference": ""}, 6000.0, 6000.0)
    verifier("un compte solde ne porte PAS de reste", fini["reste"] == "",
             repr(fini["reste"]))
    import documents as _doc
    verifier("le recu a une categorie de rangement", "recu" in _doc.CATEGORIES)

    print("    la facture peut preceder le reglement, sur reglage seulement")
    gen = open(os.path.join(ici, "generer_factures.py"), encoding="utf-8").read()
    verifier("le reglage existe", "facture_a_l_inscription" in gen)
    verifier("sans lui, la selection d'avant est intacte",
             'l["paiement_recu_le"] and not l["facture_le"]' in gen)
    verifier("avec lui, elle part a la convention signee",
             'l["signe_le"] and l["mail2_envoye_le"]' in gen)
    verifier("et porte la somme entiere", "montant_attendu" in gen)
    import facture as _fac_c
    verifier("sans bloc « acquittee »", "**_fac.A_REGLER_CYCLE" in gen
             and _fac_c.A_REGLER_CYCLE["mention_reglement"].startswith("À régler avant le début"))
    verifier("un invite n'est jamais facture", 'not l.get("invite_le")' in gen)
    verifier("le reglage est sur la fiche",
             '"facture_a_l_inscription": bool(' in app_)
    ecran = open(os.path.join(ici, "templates", "formation_creer.html"),
                 encoding="utf-8").read()
    verifier("et a l'ecran", 'name="facture_a_l_inscription"' in ecran)


def tests_relances_en_modeles():
    """LES DEUX RELANCES SONT DEVENUES DES MODELES — 25/10/2026.

    Elles etaient les seuls courriers de DFM ecrits en dur : quatre-vingt-dix
    lignes de HTML dans app.py. Trois consequences, et c'est chacune d'elles
    que ce test garde :

      — ON NE POUVAIT PAS LES MODIFIER a l'ecran, alors que les neuf autres
        mails se modifient ;
      — ELLES PORTAIENT L'ANCIEN EN-TETE, celui d'avant le filet irise ;
      — ELLES ANNONCAIENT LE TARIF DE LA SESSION et non le prix convenu avec
        la personne. Pour un cycle ou chacun paie son prix, c'est faux.

    ET LE PIEGE QUI RESTE : la relance de reglement ne doit JAMAIS partir a
    quelqu'un qu'on invite. « _rel_type » l'ecarte, et c'est la seule chose qui
    l'en empeche — un invite force dans ce mail s'y verrait reclamer 0 euro.
    """
    import mails as _m
    print()
    print("  LES DEUX RELANCES, DEVENUES DES MODELES")

    print("    elles existent comme usages, avec un texte fourni")
    for usage, nom in (("relance_signature", "Relance de signature"),
                       ("relance_reglement", "Relance de règlement")):
        verifier("l'usage « %s » existe" % usage, usage in _m.USAGES)
        verifier("il s'appelle « %s »" % nom,
                 (_m.USAGES.get(usage) or {}).get("nom") == nom)
        verifier("et DFM en fournit un texte", bool(_m.defaut(usage)))

    print("    la relance se construit depuis un modele, et plus a la main")
    source = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.py"),
                  encoding="utf-8").read()
    bloc = source[source.index("def _mail_relance("):]
    bloc = bloc[:bloc.index("\n@app.route")]
    verifier("elle passe par pour_formation", "pour_formation(" in bloc)
    verifier("et par l'enveloppe commune", "mails.rendre(" in bloc)
    verifier("plus aucun <table> ecrit a la main", "<table" not in bloc, bloc[:0])

    print("    le montant annonce est celui de LA PERSONNE")
    S = {"tarif": "6000", "adresse": "61 rue Balard - 75015 Paris",
         "jours": ["2027-01-06", "2027-01-07"], "nom_formation": "Essai",
         "mail_contact": "contact@essai.test"}
    c_pers = _m.contexte(S, {"prenom": "Camille", "montant_du": "5500"})
    c_sans = _m.contexte(S, {"prenom": "Camille", "montant_du": ""})
    c_inv = _m.contexte(S, {"prenom": "Camille", "invite_le": "24/10/2026"})
    verifier("un prix convenu passe devant le tarif",
             c_pers["tarif"] == "5\u202f500", repr(c_pers["tarif"]))
    verifier("un montant vide retombe sur le tarif de la session",
             c_sans["tarif"] == "6\u202f000", repr(c_sans["tarif"]))
    verifier("un invite ne doit rien", c_inv["tarif"] == "0", repr(c_inv["tarif"]))

    print("    les deux textes fournis partent sans balise oubliee")
    for usage in ("relance_signature", "relance_reglement"):
        r = _m.rendre(_m.pour_formation("", usage),
                      _m.contexte(S, {"prenom": "Camille", "montant_du": "5500"},
                                  {"lien_signature": "https://essai.test/s",
                                   "lien_annulation": "https://essai.test/a"}))
        verifier("%-18s aucune balise oubliee" % usage,
                 "{{" not in r["html"] and "}}" not in r["html"])
        verifier("%-18s son objet est accentue" % usage,
                 "a signer" not in r["objet"] and "Reglement" not in r["objet"],
                 r["objet"])

    print("    l'IBAN est un vrai cadre, et non une ligne de texte")
    blocs = _m.pour_formation("", "relance_reglement")["blocs"]
    cadres = [b for b in blocs if b.get("type") == "encadre" and "IBAN" in str(b.get("contenu"))]
    verifier("un bloc « encadre » porte l'IBAN", len(cadres) == 1, str(len(cadres)))
    verifier("au ton bleu, celui des cadres informatifs",
             (cadres[0].get("ton") if cadres else "") == "bleu")
    verifier("avec le BIC et le motif",
             all(x in cadres[0].get("contenu", "") for x in ("{{bic}}", "Motif")))

    print("    un invite n'est jamais relance pour un reglement")
    bloc_t = source[source.index("def _rel_type("):]
    bloc_t = bloc_t[:bloc_t.index("def _mail_relance(")]
    verifier("seuls deux statuts ouvrent une relance",
             bloc_t.count("if st ==") == 2, bloc_t)
    verifier("tout le reste n'en ouvre aucune", 'return ""' in bloc_t)
    verifier("« En attente reglement » en est un",
             "En attente reglement" in bloc_t)
    import suivi as _sv
    inv = dict({c: "" for c in _sv.COL}, invite_le="24/10/2026",
               convention_signee_le="20/10/2026")
    verifier("le statut d'un invite n'est aucun des deux",
             _sv.calculer_statut(inv) not in ("En attente signature",
                                              "En attente reglement"),
             _sv.calculer_statut(inv))

    print("    la relance du questionnaire est un usage a part entiere")
    verifier("l'usage existe", "relance-inscription" in _m.USAGES)
    verifier("DFM en fournit un texte", bool(_m.defaut("relance-inscription")))
    r = _m.rendre(_m.pour_formation("", "relance-inscription"),
                  _m.contexte({"nom_formation": "Essai", "adresse": "x",
                               "date_limite": "2026-11-07", "jours": ["2027-01-06"],
                               "code": "essai", "site": ""},
                              {"prenom": "Camille"}))
    verifier("il part sans balise oubliee",
             "{{" not in r["html"] and "}}" not in r["html"])
    verifier("et il vouvoie, comme les autres textes fournis",
             "votre" in r["html"].lower() and "ton questionnaire" not in r["html"].lower())
    envoi = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "envoyer_validation_cycle.py"), encoding="utf-8").read()
    verifier("le script sait l'envoyer", '"--relance"' in envoi)
    verifier("et ecarte ceux qui ont deja repondu", "_deja_inscrits(" in envoi)
    verifier("un suivi illisible arrete la relance",
             "aucune relance envoyee" in envoi)

    print("    une balise vide emporte sa phrase")
    S2 = {"adresse": "x", "nom_formation": "Essai", "date_limite": "2026-11-07",
          "jours": ["2027-01-06"]}
    avec = _m.rendre({"objet": "o", "blocs": [
        {"type": "texte", "si": "date_limite",
         "contenu": "Réponse attendue avant le {{date_limite}}."}]},
        _m.contexte(S2, {"prenom": "Camille"}))["html"]
    sans = _m.rendre({"objet": "o", "blocs": [
        {"type": "texte", "si": "date_limite",
         "contenu": "Réponse attendue avant le {{date_limite}}."}]},
        _m.contexte(dict(S2, date_limite=""), {"prenom": "Camille"}))["html"]
    verifier("la phrase part quand la session porte la date",
             "Réponse attendue" in avec)
    verifier("elle disparait entierement quand la session n'en porte pas",
             "Réponse attendue" not in sans)
    verifier("et jamais « avant le . »", "avant le ." not in sans)
    inconnu = _m.rendre({"objet": "o", "blocs": [
        {"type": "texte", "si": "coquille", "contenu": "Un paragraphe."}]},
        _m.contexte(S2, {"prenom": "Camille"}))["html"]
    verifier("un « si » qui ne nomme rien garde le bloc", "Un paragraphe." in inconnu)

    print("    l'intitule des courriels peut porter ses accents")
    verifier("sans nom_court, c'est l'intitule court",
             _m.contexte({"nom_formation": "Esthetique 360", "adresse": "x"})["formation"]
             == "Esthetique 360")
    verifier("avec nom_court, c'est lui",
             _m.contexte({"nom_formation": "Esthetique 360", "adresse": "x",
                          "nom_court": "Esthétique 360"})["formation"]
             == "Esthétique 360")
    verifier("et l'intitule court n'a pas bouge",
             '"nom_formation": nom,' in open(os.path.join(
                 os.path.dirname(os.path.abspath(__file__)), "app.py"),
                 encoding="utf-8").read())

    print("    la fiche d'une formation peut porter ses propres relances")
    verifier("le champ est journalise",
             "modele_mail_relance_signature" in source
             and "modele_mail_relance_reglement" in source)
    ecran = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "templates", "formation_creer.html"),
                 encoding="utf-8").read()
    verifier("l'ecran liste les onze mails, et non deux en dur",
             "usages_mail" in ecran and "modele_mail_signature" not in ecran)
    verifier("un champ absent du formulaire n'efface plus rien",
             'if _cle in d:' in source)


def tests_courriel_de_validation():
    """Les balises du courriel 01, et le modele qui s'en sert.

    CE QUI DOIT TENIR : le texte ne porte AUCUNE valeur du cycle 2027. Tout ce
    qui change d'une session a l'autre — dates, lieu, tarif, nombre de modules,
    date limite — passe par une balise remplie depuis la fiche. C'est la regle
    posee par Franck le 23/10/2026 : Esthetique 360 est une formation, pas une
    session, et ce texte doit resservir en 2028.
    """
    import jours as _j
    import mails as _m
    print()
    print("  LE COURRIEL DE VALIDATION")

    modules = [{"titre": "Essentiels", "jours": 3}, {"titre": "Composites", "jours": 3},
               {"titre": "Usures", "jours": 3}]
    r = _j.depuis_modules(modules, ["2027-01-06", "2027-03-10", "2027-05-19"])
    S = {"jours": r["jours"], "modules": r["modules"], "tarif": "6000",
         "adresse": "61 rue Balard - 75015 Paris",
         "lieu_court": "Paris 15e (61 rue Balard)",
         "date_limite": "2026-11-07", "nom_formation": "Esthetique 360",
         "mail_contact": "contact@essai.test",
         "url_signature": "https://essai.test", "code": "essai-cycle27"}
    c = _m.contexte(S, {"prenom": "Camille", "nom": "DURAND"})

    print("    la date limite s'ecrit en lettres, depuis la session")
    verifier("samedi 7 novembre 2026", c["date_limite"] == "samedi 7 novembre 2026",
             c["date_limite"])
    verifier("une session sans date limite rend du vide",
             _m.contexte({"adresse": "x"})["date_limite"] == "",
             "[%s]" % _m.contexte({"adresse": "x"})["date_limite"])

    print("    la consigne garde sa date quand il y en a une, et la perd sinon (14/11/2026)")
    blocs = {"objet": "x", "blocs": [
        {"type": "texte", "si": "date_limite", "contenu":
            "**Pour confirmer ton inscription, remplis le questionnaire ci-dessous. "
            "Réponse attendue avant le {{date_limite}}.**"},
        {"type": "texte", "si": "sans_date_limite", "contenu":
            "**Pour confirmer ton inscription, remplis le questionnaire ci-dessous.**"}]}
    avec = _m.rendre(blocs, c)["html"]
    sans = _m.rendre(blocs, _m.contexte(dict(S, date_limite=""), {"prenom": "Camille"}))["html"]
    verifier("avec une date : la phrase entiere, une seule fois",
             avec.count("Pour confirmer") == 1 and "avant le samedi 7 novembre 2026." in avec)
    verifier("sans date : la consigne seule, sans « avant le . »",
             sans.count("Pour confirmer") == 1 and "Réponse attendue" not in sans)

    print("    le nombre de modules aussi, et leur duree")
    verifier("trois modules", c["nb_modules"] == "trois", c["nb_modules"])
    verifier("de trois jours", c["jours_par_module"] == "trois", c["jours_par_module"])
    verifier("neuf journees", c["nb_journees"] == "neuf", c["nb_journees"])
    ord_ = _m.contexte({"jours": ["2027-02-04", "2027-02-05"], "adresse": "x"})
    verifier("une session ordinaire n'annonce aucun module",
             ord_["nb_modules"] == "" and ord_["jours_par_module"] == "",
             "[%s] [%s]" % (ord_["nb_modules"], ord_["jours_par_module"]))

    print("    le tarif porte son separateur de milliers")
    verifier("6 000 et non 6000", c["tarif"] == "6\u202f000", repr(c["tarif"]))
    verifier("975 ne change pas",
             _m.contexte({"tarif": "975", "adresse": "x"})["tarif"] == "975")

    print("    le lien du questionnaire est celui de CETTE session")
    verifier("il mene au formulaire de la session",
             c["lien_inscription"]
             == "https://essai.test/inscription.html?of=mon-organisme&s=essai-cycle27",
             c["lien_inscription"])
    verifier("sans adresse de site, rien plutot qu'un lien mort",
             _m.contexte({"code": "x", "adresse": "y"})["lien_inscription"] == "")

    print("    le renoncement ouvre un message tout pret, nominatif")
    ren = c["lien_renoncer"]
    verifier("c'est un mailto vers l'organisme",
             ren.startswith("mailto:contact@essai.test?"), ren[:40])
    verifier("le nom est dans l'objet, encode",
             "Camille%20DURAND" in ren, ren[:120])
    verifier("et la formation aussi", "Esthetique%20360" in ren)
    verifier("sans adresse de contact, pas de lien mort",
             _m.contexte({"adresse": "x"})["lien_renoncer"] == "")

    print("    le modele existe, et aucune de ses balises n'est inconnue")
    # LE MODELE EST UNE DONNEE, PAS DU CODE. Il vit dans mails.json, que
    # deployer.sh n'envoie pas et qu'une copie fraiche du depot n'a pas. On ne
    # fait donc pas echouer la suite s'il manque : on le dit, et on controle son
    # contenu des qu'il est la — c'est ce controle-la qui a de la valeur.
    m = _m.modele("invitation-inscription-esthetique360-validation")
    if not m:
        print("    (modele absent de cette installation : contrôles de contenu passés)")
    else:
        verifier("le modele est pose dans DFM", True)
        verifier("usage « invitation-inscription »",
                 m.get("usage") == "invitation-inscription", m.get("usage"))
        connues = {x for _g, items in _m.BALISES for x, _l, _e in items}
        texte = " ".join(str(b.get("contenu", "")) + " " + str(b.get("lien", ""))
                         for b in (m.get("blocs") or []))
        import re as _re
        inconnues = sorted(set(_re.findall(r"\{\{([a-z_]+)\}\}", texte)) - connues)
        verifier("toutes ses balises existent dans DFM", not inconnues,
                 ", ".join(inconnues))
        print("    et AUCUNE valeur du cycle 2027 n'est ecrite en dur")
        for interdit in ("2027", "6000", "6 000", "janvier", "Balard",
                         "7 novembre", "cinq modules", "quinze"):
            verifier("« %s » n'est pas dans le texte" % interdit,
                     interdit not in texte, interdit)

    print("    la piece « materiel et prerequis » est un type connu")
    import documents as _d
    verifier("le type existe", "prerequis" in _d.TYPES_DEPOSES)
    verifier("il appartient a la formation",
             _d.TYPES_DEPOSES["prerequis"][0] == "formation")
    verifier("et son champ est nomme", _d.PIECES.get("prerequis") == "prerequis_id")


def tests_ajout_apres_coup():
    """L'INSCRIT AJOUTE APRES COUP — 15/11/2026. Une fois la formation faite,
    les deux etapes de la convention a signer s'arretent d'elles-memes."""
    print("\n  L'INSCRIT AJOUTE APRES COUP")
    import datetime as _dtm
    import jours as J
    f = {"date_debut": "2026-10-28", "date_fin": "2026-10-29"}
    verifier("formation passee : terminee", J.terminee(f, _dtm.date(2026, 11, 15)))
    verifier("le dernier jour n'est pas encore passe", not J.terminee(f, _dtm.date(2026, 10, 29)))
    verifier("avant la formation : pas terminee", not J.terminee(f, _dtm.date(2026, 10, 1)))
    verifier("session sans journees : jamais terminee", not J.terminee({}, _dtm.date(2030, 1, 1)))
    verifier("journees dispersees : c'est la derniere qui compte",
             not J.terminee({"jours": ["2026-01-10", "2027-06-10"]}, _dtm.date(2026, 11, 15)))
    ici = os.path.dirname(os.path.abspath(__file__))
    for nom in ("generer_convention_apercu.py", "envoyer_mail_signature.py"):
        texte = io.open(os.path.join(ici, nom), encoding="utf-8").read()
        garde = texte.find("_jours_fin.terminee(S)")
        lecture = texte.find("suivi.lire_lignes_de(CODE)")
        verifier("%s s'arrete sur une formation terminee, avant de lire le suivi" % nom,
                 garde > 0 and lecture > 0 and garde < lecture, "garde %d, lecture %d" % (garde, lecture))


def tests_envois_retenus_et_rectificatives():
    """ENVOIS RETENUS ET FACTURES RECTIFICATIVES — 16/11/2026."""
    print("\n  ENVOIS RETENUS, FACTURES RECTIFICATIVES")
    import retenues as R
    import factures as F
    import facture as FA
    import comptabilite as C
    rep = tempfile.mkdtemp(prefix="dfm-ret-")
    ancien_r, ancien_f = R.FICHIER, F._FICHIER
    R.FICHIER = os.path.join(rep, "retenues.json")
    F._FICHIER = os.path.join(rep, "factures.json")
    try:
        verifier("rien n'est retenu au depart", not R.retenu("s1", "a@b.fr", "facture"))
        R.retenir("s1", " A@B.fr ", "facture", "ajout apres coup")
        verifier("la retenue se lit, adresse en minuscules", R.retenu("s1", "a@b.fr", "facture"))
        verifier("elle ne vaut que pour son envoi", not R.retenu("s1", "a@b.fr", "attestation"))
        verifier("ni pour une autre session", not R.retenu("s2", "a@b.fr", "facture"))
        lignes = [{"mail": "a@b.fr", "nom": "X", "prenom": "Y"}, {"mail": "c@d.fr", "nom": "Z", "prenom": "W"}]
        verifier("le filtre ecarte la ligne retenue", [l["mail"] for l in R.filtrer("s1", lignes, "facture")] == ["c@d.fr"])
        verifier("lacher la retenue rend True", R.lacher("s1", "a@b.fr", "facture"))
        verifier("puis elle ne retient plus rien", not R.retenu("s1", "a@b.fr", "facture"))
        verifier("le fichier est vide apres coup", R.tout() == {})
        try:
            R.retenir("s1", "a@b.fr", "convention", "x")
            verifier("un envoi inconnu est refuse", False)
        except ValueError:
            verifier("un envoi inconnu est refuse", True)

        F.enregistrer("F2026-032", "mon-organisme", "", "Q", "s", "f", 975.0, lien="", type_facture="individuel")
        F.enregistrer("F2026-032", "dsf", "", "Autre", "s", "f", 500.0, lien="", type_facture="individuel")
        F.enregistrer("F2026-060", "mon-organisme", "", "Q", "s", "f", 940.0, lien="", type_facture="individuel")
        verifier("l'ancienne est marquee remplacee", F.marquer_remplacee("F2026-032", "F2026-060", "mon-organisme"))
        reg = F.tout()
        a = [e for e in reg.values() if e["numero"] == "F2026-032" and e["organisme"] == "mon-organisme"][0]
        b = [e for e in reg.values() if e["numero"] == "F2026-032" and e["organisme"] == "dsf"][0]
        n = [e for e in reg.values() if e["numero"] == "F2026-060"][0]
        verifier("elle porte le numero qui la remplace", a.get("remplacee_par") == "F2026-060")
        verifier("la meme numero chez l'autre organisme n'est pas touche", not b.get("remplacee_par"))
        verifier("la nouvelle dit laquelle elle remplace", n.get("remplace") == "F2026-032")
        verifier("une facture inconnue n'est pas inventee", not F.marquer_remplacee("F2026-999", "F2026-061", "mon-organisme"))
    finally:
        R.FICHIER, F._FICHIER = ancien_r, ancien_f

    S = {"organisme": "SAS LBS FORMATION", "titre_complet": "Usures", "date_debut": "2026-11-04", "date_fin": "2026-11-05"}
    d = FA.pour(S, "F2026-060", "Q", 940.0, 1, remise={"code": "", "montant": 35.0},
                rectifie={"numero": "F2026-032", "date": "08/10/2026"})
    verifier("la rectificative nomme la facture qu'elle remplace", d["rectifie"] == {"numero": "F2026-032", "date": "08/10/2026"})
    verifier("une facture ordinaire n'en porte pas", FA.pour(S, "F1", "Q", 940.0, 1)["rectifie"] is None)
    verifier("la remise sans code garde le prix public", d["remise"]["prix"] == "975" and d["remise"]["code"] == "")
    gabarit = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "facture.html"), encoding="utf-8").read()
    verifier("le gabarit ecrit « annule et remplace »", "annule et remplace" in gabarit and "f.rectifie.numero" in gabarit)
    verifier("le gabarit n'ecrit pas « (code ) » sans code", "{% if f.remise.code %}" in gabarit)

    ici = os.path.dirname(os.path.abspath(__file__))
    for nom, quoi in (("envoyer_facture.py", '"facture"'), ("envoyer_attestation.py", '"attestation"'),
                      ("envoyer_certificats.py", '"attestation"')):
        texte = io.open(os.path.join(ici, nom), encoding="utf-8").read()
        verifier("%s respecte les envois retenus" % nom, "_ret.filtrer(" in texte and quoi in texte)
    b = io.open(os.path.join(ici, "bpf.py"), encoding="utf-8").read()
    verifier("le bilan ne compte pas une facture remplacee", 'if e.get("remplacee_par"):' in b)
    verifier("la comptabilite classe les factures remplacees a part", C.REMPLACEE in C.CLASSEES)


def tests_ventes_et_avoirs():
    """LES AVOIRS ET L'EXPORT DES VENTES — 16/11/2026."""
    print("\n  AVOIRS ET EXPORT DES VENTES")
    import zipfile as _zf
    import comptabilite as C
    import factures as F
    import facture as FA
    racine = tempfile.mkdtemp(prefix="dfm-ventes-")
    dos = os.path.join(racine, "documents", "mon-organisme", "s1", "facture")
    os.makedirs(dos)
    for nom in ("Facture F2026-001 - Anne BEE.pdf", "Facture F2026-003 - Carl DEE.pdf", "Avoir AV2026-001 - Anne BEE.pdf"):
        io.open(os.path.join(dos, nom), "wb").write(b"%PDF-1.4 " + nom.encode("utf-8"))
    io.open(os.path.join(racine, "compta.json"), "w", encoding="utf-8").write(json.dumps({
        "organisme": "mon-organisme", "encaissements": [], "factures": [], "stripe": {}}))
    garde = (C.DOSSIER, C.FICHIER, F._FICHIER)
    try:
        C.DOSSIER, C.FICHIER = racine, os.path.join(racine, "compta.json")
        F._FICHIER = os.path.join(racine, "factures.json")
        F.enregistrer("F2026-001", "mon-organisme", "", "Anne BEE", "s1", "Usures", 975.0, type_facture="individuel")
        F.enregistrer("F2026-002", "mon-organisme", "", "Carl DEE", "s1", "Usures", 975.0, type_facture="individuel")
        F.enregistrer("F2026-003", "mon-organisme", "", "Carl DEE", "s1", "Usures", 940.0, type_facture="individuel")
        F.marquer_remplacee("F2026-002", "F2026-003", "mon-organisme")
        verifier("la serie des avoirs commence a AV…-001", F.prochain_avoir("mon-organisme", 2026) == "AV2026-001")
        F.enregistrer_avoir("AV2026-001", "mon-organisme", "F2026-001", 975.0, motif="inscription annulée")
        reg = F.tout()
        av = [e for e in reg.values() if e["numero"] == "AV2026-001"][0]
        verifier("l'avoir est negatif et dit ce qu'il annule", av["total"] == -975.0 and av["annule"] == "F2026-001"
                 and av["nature"] == "avoir", av)
        verifier("la facture annulee le sait", [e for e in reg.values() if e["numero"] == "F2026-001"][0].get("avoir") == "AV2026-001")
        verifier("les avoirs ne bousculent pas la serie des factures", F.prochain_numero("mon-organisme", annee=2026) == "F2026-004")
        verifier("ni la leur", F.prochain_avoir("mon-organisme", 2026) == "AV2026-002")
        try:
            F.enregistrer_avoir("AV2026-002", "mon-organisme", "F2026-999", 10.0)
            verifier("un avoir sur une facture inconnue est refuse", False)
        except KeyError:
            verifier("un avoir sur une facture inconnue est refuse", True)
        F.enregistrer_avoir("AV2026-002", "mon-organisme", "US-2026-02", 470.0, motif="invité",
                            hors_registre={"client": "CDS Choisy", "session": "usures-juin26", "formation": "Usures",
                                           "type": "client"})
        h = [e for e in F.tout().values() if e["numero"] == "AV2026-002"][0]
        verifier("un avoir sur une facture d'avant DFM", h["total"] == -470.0 and h["annule"] == "US-2026-02"
                 and h["type"] == "client" and h.get("annule_hors_registre"), h)
        F._ecrire({k: v for k, v in F.tout().items() if v.get("numero") != "AV2026-002"})

        v = C.ventes("mon-organisme")
        par = {x["numero"]: x for x in v}
        verifier("quatre pieces vendues", sorted(par) == ["AV2026-001", "F2026-001", "F2026-002", "F2026-003"], sorted(par))
        verifier("l'avoir est un avoir", par["AV2026-001"]["type"] == "Avoir" and par["AV2026-001"]["statut"] == C.AVOIR)
        verifier("la facture annulee par avoir le dit", par["F2026-001"]["statut"] == C.ANNULEE_AVOIR)
        verifier("la remplacee aussi", par["F2026-002"]["statut"] == C.REMPLACEE)
        verifier("la rectificative est nommee ainsi", par["F2026-003"]["type"] == "Facture rectificative")
        verifier("chaque piece trouve son PDF, sauf celle qui n'en a pas",
                 par["F2026-001"]["fichier"].endswith("F2026-001 - Anne BEE.pdf") and not par["F2026-002"]["fichier"])
        r = C.resume_ventes(v)
        verifier("total net : l'avoir compense, la remplacee ne compte pas", r["total"] == 940.0 and r["nb_avoirs"] == 1, r)
        verifier("le filtre par dates", C.ventes("mon-organisme", "2099-01-01") == [])
        octets, _ = C.export_ventes_zip("mon-organisme", marque="Essai")
        z = _zf.ZipFile(io.BytesIO(octets))
        noms = z.namelist()
        verifier("le lot contient le journal, les encaissements, le mode d'emploi",
                 {"ventes.csv", "encaissements.csv", "LISEZ-MOI.txt"} <= set(noms), noms)
        verifier("et les PDF, ranges par mois", len([n for n in noms if n.startswith("pieces/") and n.endswith(".pdf")]) == 3, noms)
        journal_v = z.read("ventes.csv").decode("utf-8-sig")
        verifier("le journal signale la piece sans PDF", "PDF manquant" in journal_v and "F2026-002" in journal_v)
        verifier("l'avoir y est en negatif", "-975,00" in journal_v)
        import app as A
        import acces
        garde_a = acces.protege
        try:
            acces.protege = lambda *x, **k: False
            rep = A.app.test_client().get("/comptabilite/ventes.zip?du=2026-01-01&au=2026-12-31")
            verifier("l'export se telecharge depuis DFM", rep.status_code == 200 and rep.data[:2] == b"PK", rep.status_code)
            rep = A.app.test_client().get("/comptabilite/ventes.zip?du=../../etc")
            verifier("une date forgee est ignoree", rep.status_code == 200)
        finally:
            acces.protege = garde_a
    finally:
        C.DOSSIER, C.FICHIER, F._FICHIER = garde

    S = {"organisme": "SAS LBS FORMATION", "titre_complet": "Usures", "date_debut": "2026-11-04", "date_fin": "2026-11-05"}
    d = FA.pour(S, "AV2026-001", "Anne BEE", 975.0, 1, avoir={"facture": "F2026-001", "date": "04/10/2026",
                                                            "motif": "Inscription annulée",
                                                            "rembourse": {"le": "15/11/2026", "mode": "virement"}})
    verifier("le dossier d'un avoir", d["avoir"]["facture"] == "F2026-001" and d["avoir"]["rembourse"]["le"] == "15/11/2026")
    g = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "facture.html"), encoding="utf-8").read()
    verifier("le gabarit titre « Avoir » et dit s'il y a eu remboursement",
             '"Avoir" if f.avoir' in g and "Somme remboursée" in g and "Annulation sans remboursement" in g)
    p = io.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pre_dfm.py"), encoding="utf-8").read()
    verifier("une facture d'avant DFM emise par DFM ne compte qu'une fois au bilan", 'f.get("registre")' in p)
    import bpf as B
    import suivi as _sv
    import datetime as _dtm
    garde_l = _sv.lire_lignes_de
    try:
        _sv.lire_lignes_de = lambda code=None: [{"prenom": "Jonas", "nom": "NATAF", "versements": "",
                                                  "paiement_recu_le": "02/11/2026", "montant_recu": "600",
                                                  "mode_paiement": "Virement", "reference_paiement": ""}]
        recu = B._encaisse_dans("x", "Jonas NATAF", _dtm.date(2025, 6, 30), _dtm.date(2026, 12, 31), {})
        verifier("facture d'avance : on compte l'encaisse de l'exercice", recu == 600.0, recu)
        recu = B._encaisse_dans("x", "Jonas NATAF", _dtm.date(2027, 1, 1), _dtm.date(2027, 12, 31), {})
        verifier("et rien de ce qui est arrive avant", recu == 0.0, recu)
    finally:
        _sv.lire_lignes_de = garde_l
    verifier("une session de l'exercice suivant est reconnue",
             B._apres("inconnue", _dtm.date(2026, 12, 31), {"inconnue": _dtm.date(2027, 1, 6)})
             and not B._apres("inconnue", _dtm.date(2026, 12, 31), {"inconnue": _dtm.date(2026, 11, 4)}))


def tests_renvoi_apres_annulation():
    """UNE PERSONNE ANNULEE QUI RENVOIE LE FORMULAIRE — 28/11/2026. Sa demande
    etait marquee reprise et disparaissait sans un mot : c'est ainsi que Franck
    a cherche celle d'Emilie FREZOULS sur la Masterclass de fevrier."""
    print("\n  LE RENVOI APRES ANNULATION")
    _isoler()
    import importer_demandes as imp
    import inscription as I
    import invitations as inv
    import sessions as _s
    import suivi, alerte, journal

    fiche = dict(FICHE, code="essai-renvoi27")
    _s.SESSIONS[fiche["code"]] = dict(fiche)
    _s.session = lambda c=None: dict(fiche)
    _s.etat = lambda c=None: {"statut_session": "ouverte"}
    suivi.session = lambda c=None: dict(fiche)
    suivi.rafraichir_statuts = lambda *a, **k: None
    marquees = []
    I.marquer_importee = lambda ident: marquees.append(ident)
    inv.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-inv-"), "invitations.json")
    alertes, traces = [], []
    alerte.prevenir = lambda cle, objet, paras, **k: alertes.append(
        {"cle": cle, "objet": objet, "paras": paras}) or "contact@essai.test"
    journal.ecrire = lambda *a, **k: traces.append(a[0])

    d = dict(_demande("FREZ", "Emilie", "emilie@essai.test", ident=50), code_session=fiche["code"])
    imp.traiter(fiche["code"], [d])
    l = next(l for l in suivi.lire_lignes_de(fiche["code"]) if l["nom"] == "FREZ")
    suivi.ecrire(l["_numero"], "annule_le", "08/11/2020 20:00", fiche["code"])

    # 1. LE RENVOI : une trace, un mail, la ligne intacte.
    del marquees[:], alertes[:], traces[:]
    d2 = dict(d, code_promo="REMISE10", horodateur=_maintenant_iso())
    cree = imp.traiter(fiche["code"], [d2])
    siennes = [x for x in suivi.lire_lignes_de(fiche["code"]) if x["mail"] == "emilie@essai.test"]
    verifier("le renvoi ne cree pas de seconde ligne", cree == 0 and len(siennes) == 1, (cree, len(siennes)))
    verifier("la ligne reste annulee : c'est Franck qui decide", bool(siennes and siennes[0]["annule_le"]))
    verifier("le renvoi est ecrit au journal", "Nouvelle demande après annulation" in traces, traces)
    verifier("Franck est prevenu par mail, code promo compris",
             len(alertes) == 1 and "REMISE10" in " ".join(alertes[0]["paras"]), alertes)
    verifier("et la demande est marquee, pour ne pas revenir sans fin", marquees == [50], marquees)

    # 2. LA DEMANDE QUI A CREE LA LIGNE, revenue faute de marque, n'est pas un renvoi.
    del marquees[:], alertes[:]
    imp.traiter(fiche["code"], [dict(d, horodateur="2020-11-06T11:51:36+00:00")])
    verifier("une demande plus ancienne que l'annulation ne donne pas d'alerte", alertes == [], alertes)
    verifier("mais elle est remarquee", marquees == [50], marquees)

    # 3. SANS AUCUNE TRACE POSSIBLE, ON NE MARQUE PAS : la demande reviendra.
    del marquees[:]
    alerte.prevenir = lambda *a, **k: ""
    journal.ecrire = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("journal en panne"))
    imp.traiter(fiche["code"], [d2])
    verifier("sans journal ni mail, le renvoi n'est pas marque", marquees == [], marquees)

    # 4. UN INSCRIT ACTIF QUI RENVOIE AVEC UN CODE : signale, rien ne bouge seul.
    journal.ecrire = lambda *a, **k: traces.append(a[0])
    objets = []
    alerte.prevenir = lambda cle, objet, paras, **k: objets.append(objet) or "contact@essai.test"
    d3 = dict(_demande("ACTIF", "Lara", "lara@essai.test", ident=65), code_session=fiche["code"])
    imp.traiter(fiche["code"], [d3])
    imp.traiter(fiche["code"], [dict(d3, code_promo="REMISE10", horodateur=_maintenant_iso())])
    lara = next(x for x in suivi.lire_lignes_de(fiche["code"]) if x["nom"] == "ACTIF")
    verifier("un inscrit qui renvoie avec un code est signale", len(objets) == 1, objets)
    verifier("et son montant ne change pas tout seul", lara["montant_du"] == "975", lara["montant_du"])


_DSN = """From: Mail Delivery Subsystem <mailer-daemon@googlemail.com>
To: smileclubformations@gmail.com
Subject: Delivery Status Notification (%(sujet)s)
Message-ID: <%(id)s@mx.google.com>
Date: Fri, 27 Nov 2026 23:34:42 -0800
X-Failed-Recipients: %(adr)s
MIME-Version: 1.0
Content-Type: multipart/report; boundary="BB"; report-type=delivery-status

--BB
Content-Type: text/plain; charset="UTF-8"

Adresse introuvable.

--BB
Content-Type: message/delivery-status

Reporting-MTA: dns; googlemail.com

Final-Recipient: rfc822; %(adr)s
Action: %(action)s
Status: %(statut)s
Diagnostic-Code: smtp; 550 5.5.0 Requested action not taken: mailbox
 unavailable (S2017062302).

--BB
Content-Type: text/rfc822-headers

Subject: =?UTF-8?Q?Convention_=C3=A0_signer_=C2=B7_Essai?=
Date: Fri, 27 Nov 2026 23:34:38 -0800

--BB--
"""


def tests_mails_non_delivres():
    """LES MAILS REVENUS EN NON-REMISE — 28/11/2026. La convention de Dr LY
    n'etait jamais arrivee ; DFM la croyait en train de signer."""
    print("\n  LES MAILS NON DELIVRES")
    _isoler()
    import rebonds, alerte, journal, donnees
    import sessions as _s
    import planificateur as plan
    rebonds.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-rebonds-"), "rebonds.json")

    echec = _DSN % {"sujet": "Failure", "id": "a1", "adr": "drly@hotmail.test",
                    "action": "failed", "statut": "5.5.0"}
    e, objet, _d = rebonds.analyser(echec.encode())
    verifier("un echec definitif est reconnu", [x["adresse"] for x in e] == ["drly@hotmail.test"], e)
    verifier("avec l'objet du mail revenu", objet == "Convention à signer · Essai", objet)
    verifier("et sa cause, en francais", rebonds.cause("5.5.0", e[0]["diagnostic"] if e else "")
             == "cette adresse n'existe pas")
    retard = _DSN % {"sujet": "Delay", "id": "a2", "adr": "lent@essai.test",
                     "action": "delayed", "statut": "4.4.1"}
    verifier("un simple retard n'est pas un echec", rebonds.analyser(retard.encode())[0] == [])

    _s.session = lambda c=None: {"code": c, "nom_formation": "Essai", "titre_complet": "Essai",
                                 "date_texte": "1 mars 2027"}
    ligne = {"_numero": 2, "prenom": "Anne Laure", "nom": "LY", "mail": "drly@hotmail.test",
             "telephone": "06 00 00 00 00", "annule_le": ""}
    avis = [{"id": "<a1@mx.google.com>", "organisme": "mon-organisme", "le": "28/11/2026 08:34",
             "envoye_le": "28/11/2026 08:34", "objet": "Convention à signer · Essai", "echecs": e}]
    alertes, traces = [], []
    alerte.prevenir = lambda cle, objet, paras, **k: alertes.append(cle) or "contact@essai.test"
    journal.ecrire = lambda *a, **k: traces.append(a[0])
    n = rebonds.guetter(organismes=("mon-organisme",), lire=lambda org, deja=(): avis,
                        inscrits=lambda org: {"drly@hotmail.test": [("essai-test26", ligne)]})
    verifier("le retour d'un inscrit est signale", n == 1, n)
    verifier("au journal", traces == ["Mail non délivré"], traces)
    verifier("et a Franck, par mail", alertes == ["rebond-drly@hotmail.test"], alertes)
    n = rebonds.guetter(organismes=("mon-organisme",), lire=lambda org, deja=(): avis,
                        inscrits=lambda org: {"drly@hotmail.test": [("essai-test26", ligne)]})
    verifier("un retour deja range n'est pas resignale", n == 0 and len(traces) == 1, (n, traces))
    inconnu = [dict(avis[0], id="<a3@mx.google.com>",
                    echecs=[{"adresse": "ami@perso.test", "statut": "5.1.1", "diagnostic": ""}])]
    n = rebonds.guetter(organismes=("mon-organisme",), lire=lambda org, deja=(): inconnu,
                        inscrits=lambda org: {})
    verifier("une adresse inconnue de DFM n'est pas signalee", n == 0 and len(traces) == 1, (n, traces))

    _s.organisme_de = lambda code: "mon-organisme"
    resume = [{"code": "essai-test26", "passee": False, "session": {"nom_formation": "Essai"},
               "lignes": [dict(ligne)]}]
    qui = donnees.non_delivres_de(resume)
    verifier("l'accueil la nomme", [q["nom"] for q in qui] == ["Anne Laure LY"], qui)
    resume[0]["lignes"][0]["mail"] = "dr.ly@hotmail.test"
    verifier("une adresse corrigee ne s'affiche plus", donnees.non_delivres_de(resume) == [])
    resume[0]["lignes"][0]["mail"] = "drly@hotmail.test"
    verifier("« c'est regle » la retire",
             rebonds.regler("drly@hotmail.test", "mon-organisme") == 1
             and donnees.non_delivres_de(resume) == [])

    garde = os.environ.pop("DFM_PROXY", None)
    try:
        lu = []
        rebonds.guetter = lambda *a, **k: lu.append(1) or 0
        plan._dernier_rebonds = None
        plan._guetter_rebonds()
        verifier("hors du serveur, la boite n'est pas lue", lu == [], lu)
    finally:
        if garde is not None:
            os.environ["DFM_PROXY"] = garde


def tests_corriger_adresse():
    """CORRIGER L'ADRESSE D'UN INSCRIT — 28/11/2026. Celle de Dr LY etait
    fausse, et aucun ecran ne permettait de la corriger."""
    print("\n  CORRIGER L'ADRESSE")
    _isoler()
    import adresses, suivi, retenues, journal, jours, rebonds
    import sessions as _s
    import inscription as I
    import contacts as C
    import importer_demandes as imp
    import invitations as inv

    fiche = dict(FICHE, code="essai-adresse27")
    _s.SESSIONS.clear()
    _s.SESSIONS[fiche["code"]] = dict(fiche)
    _s.session = lambda c=None: dict(fiche)
    _s.etat = lambda c=None: {"statut_session": "ouverte"}
    _s.organisme_de = lambda c: "mon-organisme"
    suivi.session = lambda c=None: dict(fiche)
    suivi.rafraichir_statuts = lambda *a, **k: None
    I.marquer_importee = lambda ident: None
    inv.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-inv-"), "invitations.json")
    jours.terminee = lambda S: False
    appels = []
    I._sb = lambda chemin, methode="GET", corps=None, *a, **k: (
        appels.append((methode, chemin, corps)) or ([{"id": 68}] if "mail=eq.ancienne" in chemin else []))
    C.rapprocher = lambda mail="", telephone="": None
    regles = []
    rebonds.regler = lambda adresse, org, par="": regles.append(adresse) or 1
    traces = []
    journal.ecrire = lambda *a, **k: traces.append(a[0])
    retenues.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-ret-"), "retenues.json")

    code = fiche["code"]
    imp.traiter(code, [dict(_demande("LY", "Anne", "ancienne@hotmail.test", ident=1), code_session=code),
                       dict(_demande("AUTRE", "Paul", "paul@essai.test", ident=2), code_session=code)])
    retenues.retenir(code, "ancienne@hotmail.test", "facture", "attendre")

    ok, msg, _e, _c = adresses.corriger(code, "ancienne@hotmail.test", "pas-une-adresse")
    verifier("une adresse mal formee est refusee", not ok, msg)
    ok, msg, _e, _c = adresses.corriger(code, "ancienne@hotmail.test", "paul@essai.test")
    verifier("l'adresse d'un autre inscrit est refusee", not ok and "autre inscrit" in msg, msg)

    ok, msg, etapes, corrigees = adresses.corriger(code, "Ancienne@Hotmail.test", "Bonne@Gmail.test")
    ly = next(l for l in suivi.lire_lignes_de(code) if l["nom"] == "LY")
    verifier("la correction passe", ok and corrigees == [code], (msg, etapes))
    verifier("l'inscription porte la bonne adresse", ly["mail"] == "bonne@gmail.test", ly["mail"])
    verifier("la demande en ligne est corrigee aussi",
             ("PATCH", "Inscriptions?id=eq.68", {"mail": "bonne@gmail.test"}) in appels, appels)
    verifier("la retenue suit l'adresse", retenues.retenu(code, "bonne@gmail.test", "facture")
             and not retenues.retenu(code, "ancienne@hotmail.test", "facture"))
    verifier("les mails revenus de l'ancienne sont regles", regles == ["ancienne@hotmail.test"], regles)
    verifier("la correction est au journal", "Adresse corrigée" in traces, traces)

    # UN QUESTIONNAIRE REMPLI : on ne casse pas le lien avec ses reponses.
    paul = next(l for l in suivi.lire_lignes_de(code) if l["nom"] == "AUTRE")
    suivi.ecrire(paul["_numero"], "eval_init_le", "01/03/2027", code)
    ok, msg, _e, _c = adresses.corriger(code, "paul@essai.test", "paul2@essai.test")
    verifier("pas de correction apres un questionnaire rempli", not ok and "questionnaire" in msg, msg)

    # LE RENVOI : la convention a signer, a l'identique, a cette seule personne.
    suivi.ecrire(ly["_numero"], "mail1_envoye_le", "28/11/2026 08:34", code)
    verifier("on sait quoi renvoyer : la convention",
             (adresses.a_renvoyer(next(l for l in suivi.lire_lignes_de(code) if l["nom"] == "LY")) or [""])[0]
             == "mail1_envoye_le")
    lances = []
    def lancer(script, c, *args):
        lances.append((script, args))
        if script == "envoyer_mail_signature.py":
            l = next(x for x in suivi.lire_lignes_de(c) if x["nom"] == "LY")
            suivi.ecrire(l["_numero"], "mail1_envoye_le", "28/11/2026 11:39", c)
        return True, ["ok"]
    parti, texte = adresses.renvoyer(code, "bonne@gmail.test", lancer=lancer)
    verifier("le renvoi part", parti, texte)
    verifier("pour elle seule", ("envoyer_mail_signature.py", ("--seulement=bonne@gmail.test",)) in lances, lances)
    rate = lambda script, c, *args: (False, ["panne"])
    parti, texte = adresses.renvoyer(code, "bonne@gmail.test", lancer=rate)
    ly = next(l for l in suivi.lire_lignes_de(code) if l["nom"] == "LY")
    verifier("un renvoi rate le dit", not parti and "prochain passage" in texte, texte)
    verifier("et la laisse a envoyer : rien n'est perdu", not ly["mail1_envoye_le"], ly["mail1_envoye_le"])

    racine = os.path.dirname(os.path.abspath(__file__))
    lire = lambda n: open(os.path.join(racine, n), encoding="utf-8").read()
    for script in ("envoyer_mail_signature.py", "envoyer_mail_confirmation.py"):
        verifier("%s sait viser une seule adresse" % script, "--seulement=" in lire(script))
    for page in ("templates/session.html", "templates/session_classique.html",
                 "templates/mails_non_delivres.html"):
        verifier("%s porte le bouton" % page, "dfmCorrigerAdresse(this)" in lire(page))


def tests_listes_attente():
    """LES LISTES D'ATTENTE D'OUVERTURE — 29/11/2026. Quinze demandes pour
    Esthetique 360 2027-2028 dormaient dans un formulaire Google ; quand toutes
    les sessions d'une formation etaient pleines, le site n'avait rien a
    proposer. Voir attente.py."""
    print("\n  LES LISTES D'ATTENTE D'OUVERTURE")
    _isoler()
    import attente, alerte, journal
    attente.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-attente-"), "attente.json")
    ORG = "mon-organisme"
    gardes_attente = (attente.sessions_ouvertes, attente._inscrits_par_formation, alerte.prevenir)
    try:
        _tests_listes_attente(attente, alerte, journal, ORG)
    finally:
        attente.sessions_ouvertes, attente._inscrits_par_formation, alerte.prevenir = gardes_attente


def _tests_listes_attente(attente, alerte, journal, ORG):
    VRAIE_SO = attente.sessions_ouvertes
    f, n = attente.ajouter(ORG, "masterclass", "", {"prenom": "Camille", "nom": "durand",
                           "mail": "Camille@Essai.test", "message": "plutot en semaine"},
                           recue_le="2026-11-01 10:00")
    verifier("une demande se range", n and f["mail"] == "camille@essai.test" and f["nom"] == "DURAND", f)
    f2, n2 = attente.ajouter(ORG, "masterclass", "", {"prenom": "Camille", "mail": "camille@essai.test",
                             "telephone": "06"}, recue_le="2026-11-20 10:00")
    verifier("un renvoi ne la double pas", not n2 and attente.compter(ORG) == 1)
    verifier("et garde son rang (la date de la premiere demande)", f2["recue_le"] == "2026-11-01 10:00", f2)
    verifier("et son message d'origine", f2["message"] == "plutot en semaine", f2)
    attente.ajouter(ORG, "esthetique-360", "2027-2028", {"prenom": "Lea", "mail": "lea@essai.test"},
                    recue_le="2026-11-27 18:51")
    verifier("une edition fait une liste a part", attente.compter(ORG) == 2)
    verifier("l'autre organisme ne voit rien (cloisonnement)", attente.compter("dsf") == 0)

    print("    le releve du formulaire en ligne")
    rangs = [{"id": 7, "organisme": ORG, "formation": "usures", "edition": "", "prenom": "Noe",
              "nom": "petit", "mail": "noe@essai.test", "horodateur": "2026-11-29T09:00:00+00:00"},
             {"id": 8, "organisme": ORG, "formation": "masterclass", "edition": "",
              "prenom": "Camille", "mail": "camille@essai.test", "horodateur": "2026-11-29T09:05:00+00:00"}]
    marques, alertes, traces = [], [], []
    alerte.prevenir = lambda cle, objet, paras, **k: alertes.append(k.get("signature")) or "x@essai.test"
    journal.ecrire = lambda *a, **k: traces.append(a[0])
    n = attente.guetter(lire=lambda: rangs, marquer=marques.append)
    verifier("les deux demandes sont lues", n == 2, n)
    verifier("et marquees importees", marques == [7, 8], marques)
    verifier("une seule alerte : le renvoi de Camille n'en fait pas",
             alertes == ["attente-usures||noe@essai.test"], alertes)
    verifier("les deux sont au journal", traces.count("Demande de liste d'attente") == 2, traces)
    verifier("l'heure est remise a Paris", any(x["recue_le"] == "2026-11-29 10:00"
             for x in attente._tout()[ORG].values()), attente._tout()[ORG])

    print("    une session ouvre")
    ouv = {"masterclass": [{"code": "masterclass-essai27", "date_texte": "1 et 2 mars 2027",
                            "date_debut": "2027-03-01", "restantes": 4}]}
    attente.sessions_ouvertes = lambda org, lire=None: ouv
    attente._inscrits_par_formation = lambda org: {}
    listes = attente.lister(ORG)
    g = next(x for x in listes if x["formation"] == "masterclass")
    verifier("la liste voit la session ouverte", g["session"]["code"] == "masterclass-essai27")
    verifier("et ce qu'il reste a prevenir", g["a_prevenir"] == 1, g["a_prevenir"])
    verifier("les listes a prevenir passent en tete", listes[0]["formation"] == "masterclass")
    verifier("une liste sans session ne propose rien",
             all(x["a_prevenir"] == 0 for x in listes if x["formation"] != "masterclass"))
    total, annonces = attente.resume(ORG)
    verifier("le tableau de bord le sait", [a["formation"] for a in annonces] == ["masterclass"], annonces)

    partis = []
    env, ech = attente.prevenir(ORG, "masterclass", "", "masterclass-essai27",
                                envoyer=lambda x, code: partis.append(x["mail"]))
    verifier("le mail part a la personne en attente", partis == ["camille@essai.test"], partis)
    fiche = attente._tout()[ORG][attente.cle_de("masterclass", "", "camille@essai.test")]
    verifier("et c'est note sur sa fiche", fiche["prevenu_session"] == "masterclass-essai27", fiche)
    partis.clear()
    attente.prevenir(ORG, "masterclass", "", "masterclass-essai27", envoyer=lambda x, c: partis.append(x))
    verifier("un second clic ne previent pas deux fois", partis == [])
    ouv["masterclass"].append({"code": "masterclass-essai28", "date_texte": "1 et 2 mars 2028",
                               "date_debut": "2028-03-01", "restantes": 4})
    g = next(x for x in attente.lister(ORG) if x["formation"] == "masterclass")
    verifier("prevenue mais pas inscrite : elle le sera de la session suivante",
             len(attente.a_prevenir_pour(g["personnes"], "masterclass-essai28")) == 1)

    def casse(x, c):
        raise RuntimeError("serveur muet")
    attente.ajouter(ORG, "masterclass", "", {"prenom": "Sam", "mail": "sam@essai.test"})
    env, ech = attente.prevenir(ORG, "masterclass", "", "masterclass-essai28", envoyer=casse)
    verifier("un envoi rate n'est pas marque", not env and len(ech) == 2, (env, ech))
    sam = attente._tout()[ORG][attente.cle_de("masterclass", "", "sam@essai.test")]
    verifier("la personne reste a prevenir", not sam.get("prevenu_le"), sam)
    env, ech = attente.prevenir(ORG, "masterclass", "", "masterclass-essai28",
                                envoyer=lambda x, c: None, cles={sam["cle"]})
    verifier("on peut ne prevenir que les personnes cochees",
             [x["mail"] for x in env] == ["sam@essai.test"], env)

    print("    la bonne session pour la bonne liste")
    verifier("2027-2028 n'attend pas la session de janvier 2027",
             not attente.session_de_l_edition("2027-2028", "2027-01-06"))
    verifier("mais bien celle de janvier 2028", attente.session_de_l_edition("2027-2028", "2028-01-12"))
    verifier("une liste sans edition prend toute session", attente.session_de_l_edition("", "2027-01-06"))
    rangs_pub = [{"code_session": c, "date_texte": "x", "date_debut": "2099-01-01",
                  "places_max": 12, "occupees": 0} for c in list(__import__("sessions").SESSIONS)[:1]]
    if rangs_pub:
        code0 = rangs_pub[0]["code_session"]
        pleine = VRAIE_SO("mon-organisme", lire=lambda: rangs_pub, occupees=lambda c: 26)
        verifier("une session pleine dans DFM n'est pas proposee, meme si le compteur publie dit 0",
                 not any(s["code"] == code0 for v in pleine.values() for s in v), pleine)
        libre = VRAIE_SO("mon-organisme", lire=lambda: rangs_pub, occupees=lambda c: 3)
        verifier("une session qui a de la place l'est", any(s["code"] == code0 and s["restantes"] == 9
                 for v in libre.values() for s in v), libre)
    print("    inscrite, retiree, remise")
    attente._inscrits_par_formation = lambda org: {"usures": {"noe@essai.test": "usures-essai27"}}
    g = next(x for x in attente.lister(ORG) if x["formation"] == "usures")
    verifier("inscrite a une session : elle n'est plus a prevenir",
             g["personnes"][0]["statut"] == "inscrite"
             and not attente.a_prevenir_pour(g["personnes"], "usures-essai27"))
    gardes_debut = attente._debut
    try:
        attente._debut = lambda code: "2027-01-06"
        attente._inscrits_par_formation = lambda org: {"esthetique-360": {"lea@essai.test": "e360-2027"}}
        g = next(x for x in attente.lister(ORG) if x["formation"] == "esthetique-360")
        lea = next(x for x in g["personnes"] if x["mail"] == "lea@essai.test")
        verifier("inscrite a l'edition en cours : toujours en attente de la suivante",
                 lea["statut"] == "attente", lea["statut"])
        attente._debut = lambda code: "2028-01-12"
        g = next(x for x in attente.lister(ORG) if x["formation"] == "esthetique-360")
        lea = next(x for x in g["personnes"] if x["mail"] == "lea@essai.test")
        verifier("inscrite a la bonne edition : plus a prevenir", lea["statut"] == "inscrite", lea["statut"])
    finally:
        attente._debut = gardes_debut
        attente._inscrits_par_formation = lambda org: {"usures": {"noe@essai.test": "usures-essai27"}}
    cle = attente.cle_de("esthetique-360", "2027-2028", "lea@essai.test")
    avant = attente.compter(ORG)
    verifier("on retire quelqu'un", attente.retirer(ORG, cle, par="essai"))
    g = next(x for x in attente.lister(ORG) if x["formation"] == "esthetique-360")
    verifier("sa fiche reste, marquee retiree", g["personnes"][0]["statut"] == "retiree")
    verifier("et n'est plus comptee", attente.compter(ORG) == avant - 1, attente.compter(ORG))
    attente.ajouter(ORG, "esthetique-360", "2027-2028", {"mail": "lea@essai.test"})
    verifier("une nouvelle demande la remet sur la liste", not attente._tout()[ORG][cle]["retire_le"])

    print("    reprendre une liste tenue ailleurs")
    lignes = [{"prenom": "Dan", "nom": "AZRIA", "mail": "dan@essai.test", "recue_le": "2026-11-04 14:56"},
              {"prenom": "Lea", "nom": "BOURENS", "mail": "bourens@essai.test",
               "recue_le": "2026-11-27 18:51", "message": "recontact"},
              {"prenom": "Lea", "nom": "BOURENS", "mail": "bourens@essai.test",
               "recue_le": "2026-11-27 18:54", "message": "liste d'attente"}]
    nv, deja = attente.importer(ORG, "esthetique-360", "2027-2028", lignes, "formulaire Google")
    verifier("deux nouvelles, un doublon", (nv, deja) == (2, 1), (nv, deja))
    nv, deja = attente.importer(ORG, "esthetique-360", "2027-2028", lignes, "formulaire Google")
    verifier("reprendre deux fois ne double rien", (nv, deja) == (0, 3), (nv, deja))

    print("    le site et le formulaire en ligne")
    import inscription as I
    import sessions as _s
    gardes = (_s.SESSIONS, _s.FORMATIONS, _s.organisme_de)
    try:
        _s.SESSIONS = {"usures-a": {"formation": "usures"}, "usures-b": {"formation": "usures"},
                       "e360-a": {"formation": "esthetique-360"}}
        _s.FORMATIONS = {"usures": {"titre_complet": "Usures"}, "esthetique-360": {"nom_formation": "E360"},
                         "photo": {"titre_complet": "Photo"}}
        _s.organisme_de = lambda c: {"usures-a": "dsf", "usures-b": "mon-organisme",
                                     "e360-a": "mon-organisme"}[c]
        codes = lambda org: sorted(x["code"] for x in I.formations_publiques(org))
        verifier("Smileclub annonce ses formations et celles sans session",
                 codes("mon-organisme") == ["esthetique-360", "photo", "usures"], codes("mon-organisme"))
        verifier("DSF n'annonce pas Esthetique 360 (cloisonnement)",
                 codes("dsf") == ["photo", "usures"], codes("dsf"))
    finally:
        _s.SESSIONS, _s.FORMATIONS, _s.organisme_de = gardes
    ici = os.path.dirname(os.path.abspath(__file__))
    js = open(os.path.join(ici, "site-signature", "netlify", "functions", "inscrire.js"), encoding="utf-8").read()
    bloc = js[js.index('data.action === "attente"'):]
    verifier("la fonction en ligne refuse une formation inconnue de l'organisme",
             "Organismes_publics" in bloc and "connues.some" in bloc)
    verifier("et un renvoi remplace au lieu de doubler", 'onConflict: "organisme,formation,edition,mail"' in bloc)
    page = open(os.path.join(ici, "site-signature", "attente.html"), encoding="utf-8").read()
    verifier("la page publique a ses departements, Corse comprise", '["2A","Corse-du-Sud"]' in page
             and '["976","Mayotte"]' in page)
    import mails as _m
    verifier("le mail d'ouverture est un modele, modifiable",
             "ouverture" in _m.USAGES and bool(_m.defaut("ouverture")))
    verifier("il porte le lien d'inscription", any("lien_inscription" in (b.get("lien") or "")
             for b in _m.defaut("ouverture")["blocs"]))
    base = open(os.path.join(ici, "templates", "base.html"), encoding="utf-8").read()
    verifier("le menu mene aux listes d'attente", 'href="/listes-attente"' in base)

    print("    les ecrans")
    import app as A
    import acces
    envois = []
    gardes_ecran = (acces.protege, attente._envoyer_un)
    try:
        acces.protege = lambda *a, **k: False
        attente._envoyer_un = lambda x, c: envois.append(x["mail"])
        code = next((c for c in A.SESSIONS if (A.SESSIONS[c].get("formation") == "masterclass")), "")
        ouv.clear()
        ouv["masterclass"] = [{"code": code, "date_texte": "1 et 2 mars 2027",
                               "date_debut": "2027-03-01", "restantes": 4}]
        attente._inscrits_par_formation = lambda org: {}
        client = A.app.test_client()
        r = client.get("/listes-attente")
        page = r.get_data(as_text=True)
        verifier("la page des listes s'ouvre", r.status_code == 200, r.status_code)
        verifier("elle montre les personnes", "camille@essai.test" in page and "AZRIA" in page)
        verifier("et propose de prevenir quand une session est ouverte", "Relire le mail et prévenir" in page)
        if code:
            r = client.get("/listes-attente/apercu?formation=masterclass&edition=&session=" + code)
            page = r.get_data(as_text=True)
            verifier("l'apercu du mail s'ouvre", r.status_code == 200, r.status_code)
            verifier("il montre le mail et ses destinataires", "Les inscriptions sont ouvertes" in page
                     and "sam@essai.test" in page)
            verifier("et rien n'est parti en l'ouvrant", envois == [], envois)
        r = client.post("/listes-attente/personne", data={"quoi": "ajouter", "formation": "usures",
                        "mail": "tel@essai.test", "prenom": "Tel"})
        verifier("on ajoute quelqu'un a la main", "fait=ajoutee" in (r.headers.get("Location") or ""))
        r = client.post("/listes-attente/personne", data={"quoi": "ajouter", "formation": "inconnue",
                        "mail": "x@essai.test"})
        verifier("pas dans une formation inconnue", "fait=refus" in (r.headers.get("Location") or ""))
    finally:
        acces.protege, attente._envoyer_un = gardes_ecran


def tests_signature_apres_envoi():
    """UNE SIGNATURE ANTERIEURE A LA CONVENTION EN COURS NE VAUT PAS POUR ELLE —
    29/11/2026. Lucie TASGIN avait signe a 975 EUR ; une remise lui vaut une
    nouvelle convention, et l'ancienne signature ne doit pas s'y poser seule."""
    print("\n  LA SIGNATURE DOIT SUIVRE LA CONVENTION")
    import preuves
    verifier("signee apres l'envoi : valable",
             preuves.posterieure("2026-11-28T12:33:00+00:00", "28/11/2026 08:34"))
    verifier("signee avant le nouvel envoi : ignoree",
             not preuves.posterieure("2026-11-28T12:33:00+00:00", "29/11/2026 10:00"))
    verifier("l'heure de Paris est prise en compte (13 h 33 a Paris = 12 h 33 UTC)",
             preuves.posterieure("2026-11-28T12:33:00+00:00", "28/11/2026 13:33")
             and not preuves.posterieure("2026-11-28T12:33:00+00:00", "28/11/2026 13:34"))
    verifier("une date illisible ne fait jamais perdre une signature",
             preuves.posterieure("", "28/11/2026 08:34") and preuves.posterieure("2026-11-28T12:33:00+00:00", ""))
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "relever_signatures.py"),
               encoding="utf-8").read()
    verifier("la relevee s'en sert", "_pv.posterieure(" in src and 'ligne.get("mail1_envoye_le")' in src)


def tests_periode_du_ca():
    """LE CA DIT SUR QUELLE PERIODE IL PORTE — 29/11/2026. Franck : « CA généré :
    on ne sait pas sur quelle période ; CA attendu non encaissé »."""
    print("\n  LE CHIFFRE D'AFFAIRES DE L'ACCUEIL")
    from datetime import date as _d
    import donnees
    s = lambda d, enc, att: {"debut": d, "encaisse": enc, "attendu": att}
    verifier("de la premiere a la derniere session qui porte de l'argent",
             donnees.periode_sessions([s(_d(2026, 10, 28), 100, 100), s(_d(2027, 4, 1), 0, 0),
                                       s(_d(2027, 6, 3), 0, 975)]) == "sessions d'oct. 2026 à juin 2027",
             donnees.periode_sessions([s(_d(2026, 10, 28), 100, 100), s(_d(2027, 6, 3), 0, 975)]))
    verifier("« de » devant une consonne",
             donnees.periode_sessions([s(_d(2026, 6, 1), 1, 1), s(_d(2027, 2, 1), 1, 1)]) == "sessions de juin 2026 à févr. 2027")
    verifier("une seule session : un seul mois",
             donnees.periode_sessions([s(_d(2026, 10, 28), 1, 1)]) == "session d'oct. 2026")
    verifier("aucune session avec de l'argent : rien", donnees.periode_sessions([s(_d(2026, 10, 28), 0, 0)]) == "")
    verifier("une formation d'avant DFM allonge la periode du total",
             donnees.periode_sessions([s(_d(2026, 10, 28), 1, 1)], [_d(2026, 1, 26)]) == "sessions de janv. 2026 à oct. 2026")
    verifier("les dates de versement se lisent dans les deux formes",
             donnees._date_versement("18/06/2026 10:12") == _d(2026, 6, 18)
             and donnees._date_versement("2026-06-18") == _d(2026, 6, 18)
             and donnees._date_versement("") is None)
    verifier("sans organisme, rien d'avant DFM", donnees._avant_dfm("") == ([], []))
    racine = os.path.dirname(os.path.abspath(__file__))
    for page in ("dashboard.html", "dashboard_classique.html"):
        src = open(os.path.join(racine, "templates", page), encoding="utf-8").read()
        verifier("%s : l'encaisse de l'annee, le total avec sa periode, le reste a encaisser" % page,
                 "Encaissé en {{ g.annee_en_cours }}" in src and "g.encaisse_annee|euros" in src
                 and "Encaissé au total" in src and "g.ca_periode" in src
                 and "Reste à encaisser" in src and "g.ca_doivent" in src
                 and ">CA généré<" not in src and "Attendu, non encaissé" not in src)
    src = open(os.path.join(racine, "donnees.py"), encoding="utf-8").read()
    verifier("le reste a encaisser compte aussi les sessions passees",
             'reste_total = sum(max(0, s["reste_du"]) for s in sessions)' in src)
    verifier("l'annee se compte a la date du versement, pas a celle de la formation",
             '_date_versement(v.get("le"))' in src and "d.year == annee_en_cours" in src)

def tests_demandes_toutes_formations():
    """DEMANDES ET FILES D'ATTENTE, TOUTES FORMATIONS — 05/12/2026. Franck : « fais
    un onglet Demandes en attente qui liste toutes les demandes sur toutes les
    formations » et « dans Liste d'attente, montre la liste d'attente pour toutes
    les formations, pas juste Esthetique 360 ». Voir demandes.py."""
    print("\n  DEMANDES EN ATTENTE ET FILES D'ATTENTE, TOUTES FORMATIONS")
    import demandes, sessions as _s, suivi as SV

    class L(dict):
        def __missing__(self, k):
            return ""
    fiches = {
        "a-venir": {"code": "a-venir", "titre_complet": "Usures", "date_texte": "3 et 4 juin 2027",
                    "date_debut": "2099-06-03", "date_fin": "2099-06-04", "places_max": 14},
        "autre": {"code": "autre", "titre_complet": "Masterclass", "date_texte": "1er et 2 avril",
                  "date_debut": "2099-04-01", "date_fin": "2099-04-02"},
        "passee": {"code": "passee", "titre_complet": "Ancienne", "date_texte": "hier",
                   "date_debut": "2000-01-01", "date_fin": "2000-01-02"},
    }
    lignes = {
        "a-venir": [L(nom="B", prenom="Bea", mail="b@x", demande="Je confirme", horodateur="02/11/2026 10:00",
                      file_attente_le="02/11/2026 10:05"),
                    L(nom="A", prenom="Ana", mail="a@x", demande="Je confirme", horodateur="01/11/2026 10:00",
                      file_attente_le="01/11/2026 10:05"),
                    L(nom="R", prenom="Rita", mail="r@x", demande="Je souhaite être recontacté(e)",
                      horodateur="03/11/2026 09:00"),
                    L(nom="I", prenom="Ines", mail="i@x", demande="Je confirme", mail1_envoye_le="x")],
        "autre": [L(nom="Z", prenom="Zoe", mail="z@x", demande="Je confirme", mail1_envoye_le="x",
                    annulation_demandee_le="04/11/2026 08:00", motif_annulation="empêchée"),
                  L(nom="V", prenom="Val", mail="v@x", demande="Je confirme", horodateur="05/11/2026 08:00",
                    a_valider_le="05/11/2026 08:01")],
        "passee": [L(nom="P", prenom="Paul", mail="p@x", demande="Je souhaite être recontacté(e)")],
    }
    gardes = (_s.visibles, _s.session, SV.lire_lignes_de, SV._mode_de)
    try:
        _s.visibles = lambda profil=None: ["a-venir", "autre", "passee"]
        _s.session = lambda c: fiches[c]
        SV.lire_lignes_de = lambda c: lignes[c]
        SV._mode_de = lambda l, c=None: "individuel"
        d = demandes.lire("org-essai")
        fam = {f["cle"]: f["personnes"] for f in d["familles"]}
        verifier("les demandes de renseignements de toutes les sessions",
                 [p["nom"] for p in fam["renseignements"]] == ["R"], fam["renseignements"])
        verifier("une session terminee n'attend plus rien",
                 all(p["code"] != "passee" for f in d["familles"] for p in f["personnes"]))
        verifier("les demandes d'annulation, avec leur motif",
                 [(p["nom"], p["motif"], p["recue_le"]) for p in fam["annulations"]] == [("Z", "empêchée", "04/11/2026")],
                 fam["annulations"])
        verifier("les demandes a valider", [p["nom"] for p in fam["a_valider"]] == ["V"])
        verifier("un inscrit ordinaire n'est pas une demande", d["total_demandes"] == 3, d["total_demandes"])
        verifier("la file d'attente d'une session complete, dans l'ordre d'arrivee",
                 [(f["code"], [(p["rang"], p["nom"]) for p in f["personnes"]]) for f in d["files"]]
                 == [("a-venir", [(1, "A"), (2, "B")])], d["files"])
        demandes._CACHE.clear()
        verifier("les chiffres du menu", demandes.compter("org-essai") == (3, 2))
    finally:
        _s.visibles, _s.session, SV.lire_lignes_de, SV._mode_de = gardes
        demandes._CACHE.clear()

    import app as A
    import acces
    garde_a, garde_lire = acces.protege, demandes.lire
    try:
        acces.protege = lambda *a, **k: False
        demandes.lire = lambda org=None: {
            "familles": [{"cle": "renseignements", "titre": "Demandes de renseignements", "aide": "",
                          "personnes": [{"code": "a-venir", "titre": "Usures", "dates": "juin", "prenom": "Rita",
                                         "nom": "R", "mail": "r@x", "telephone": "", "ville": "", "fonction": "",
                                         "connu_par": "", "motif": "", "recue_le": "03/11/2026"}]}],
            "files": [{"code": "a-venir", "titre": "Usures", "dates": "juin", "debut": "", "places_max": 14,
                       "personnes": [{"rang": 1, "prenom": "Ana", "nom": "A", "mail": "a@x", "telephone": "",
                                      "ville": "", "fonction": "", "connu_par": "", "recue_le": "01/11/2026"}]}],
            "total_demandes": 1, "total_files": 1}
        html = A.app.test_client().get("/demandes").get_data(as_text=True)
        verifier("la page des demandes s'affiche et mene a la session",
                 "Demandes de renseignements" in html and "Rita R" in html and 'href="/session/a-venir"' in html)
        verifier("le menu porte l'entree « Demandes en attente »", 'href="/demandes"' in html)
        html = A.app.test_client().get("/listes-attente").get_data(as_text=True)
        verifier("les listes d'attente montrent la file des sessions completes",
                 "Sessions complètes : files d'attente" in html and "Ana A" in html
                 and "En attente d'une prochaine session" in html)
    finally:
        acces.protege, demandes.lire = garde_a, garde_lire
        demandes._CACHE.clear()


def tests_rapprochement_stripe():
    """LE RAPPROCHEMENT STRIPE DANS DFM — 06/12/2026. Franck : « mets un bouton
    dans l'accueil de DFM : Rapprochement Stripe ». Voir rapprochement_stripe.py.
    Les cas sont ceux du premier rapprochement reel (Sitbon, Baer-Layani)."""
    print("\n  RAPPROCHEMENT STRIPE")
    import os as _os
    import stat as _stat
    import tempfile
    import rapprochement_stripe as RS
    import sessions as _s
    import suivi as SV

    # 1. LA CLE : une cle qui permet de payer ou de rembourser est refusee.
    for mauvaise, mot in (("sk_" + "live_" + "x" * 24, "secrète"),
                          ("pk_" + "live_" + "x" * 24, "publiable"),
                          ("bonjour", "restreinte"), ("", "Aucune")):
        try:
            RS.verifier_forme(mauvaise)
            refus = ""
        except ValueError as e:
            refus = str(e)
        verifier("cle refusee avant tout appel : %s" % (mauvaise[:8] or "vide"), mot in refus, refus)
    verifier("une cle restreinte collee avec des espaces est acceptee",
             RS.verifier_forme("  rk_" + "live_abc def" + "x" * 16 + " ") == "rk_" + "live_abcdef" + "x" * 16)

    dossier = tempfile.mkdtemp()
    gardes = (RS.FICHIER_CLE, RS.FICHIER_RELEVE, RS._appel)
    appels = []

    def faux_appel(c, chemin, params=None):
        appels.append((chemin, dict(params or {})))
        if chemin == "checkout/sessions" and (params or {}).get("limit") == 100:
            if not (params or {}).get("starting_after"):
                return {"has_more": True, "data": [
                    {"id": "cs_1", "payment_status": "paid", "payment_intent": "pi_1", "payment_link": "plink_A",
                     "created": 1796374800, "amount_total": 87750, "amount_subtotal": 97500,
                     "total_details": {"amount_discount": 9750}, "discounts": [{"promotion_code": "promo_1"}],
                     "customer_details": {"email": " J@X ", "name": "Jacques Sitbon"}}]}
            return {"has_more": False, "data": [
                {"id": "cs_2", "payment_status": "unpaid", "created": 1796374800, "amount_total": 97500,
                 "customer_details": {}}]}
        if chemin == "refunds":
            raise RS.ErreurStripe("La clé n'a pas le droit de lire : refunds", 403)
        if chemin == "promotion_codes":
            return {"has_more": False, "data": [{"id": "promo_1", "code": "REMISE10"}]}
        if chemin == "payment_links":
            return {"has_more": False, "data": [{"id": "plink_A", "url": "https://buy.stripe.com/AAA"}]}
        return {"has_more": False, "data": []}
    try:
        RS.FICHIER_CLE = _os.path.join(dossier, "stripe_cle.json")
        RS.FICHIER_RELEVE = _os.path.join(dossier, "stripe_releve.json")
        RS._appel = faux_appel
        msg = RS.poser_cle("org-a", "rk_" + "live_" + "0" * 16 + "WXYZ", par="essai")
        verifier("la cle est essayee aupres de Stripe avant d'etre gardee",
                 [a[0] for a in appels] == ["checkout/sessions", "payment_links"] and "branché" in msg, appels)
        verifier("la cle est gardee lisible par le seul compte de la machine",
                 _stat.S_IMODE(_os.stat(RS.FICHIER_CLE).st_mode) == 0o600)
        verifier("l'ecran ne montre de la cle que son debut et sa fin",
                 RS.etat_cle("org-a").get("masque") == "rk_live_…WXYZ", RS.etat_cle("org-a"))
        verifier("chaque organisme a sa cle", RS.cle("org-b") == "")
        del appels[:]
        rel = RS.relever("org-a")
        verifier("toutes les pages de Stripe sont lues",
                 ("checkout/sessions", {"status": "complete", "limit": 100, "starting_after": "cs_1"}) in appels, appels)
        p = rel["paiements"]
        verifier("seuls les paiements encaisses comptent, a l'heure de Paris, avec leur remise",
                 [(x["id"], x["montant"], x["remise"], x["mail"], x["le"]) for x in p]
                 == [("cs_1", 877.5, 97.5, "j@x", "04/12/2026 10:00")], p)
        verifier("un droit de lecture manquant sur les remboursements est dit, sans bloquer le reste",
                 "refunds" in rel["souci_remboursements"] and rel["codes"] == {"promo_1": "REMISE10"})
        verifier("le releve est garde et relu", (RS.dernier("org-a") or {}).get("source") == "DFM")
        RS.retirer_cle("org-a")
        verifier("debrancher retire la cle", RS.cle("org-a") == "")
    finally:
        RS.FICHIER_CLE, RS.FICHIER_RELEVE, RS._appel = gardes

    # 2. LA COMPARAISON
    class L(dict):
        def __missing__(self, k):
            return ""

    def V(*vs):
        return SV.versements_texte([{"le": le, "montant": m, "mode": mode, "reference": "R", "recu": ""}
                                    for le, m, mode in vs])
    fiches = {
        "usures-x": {"organisme": "org-a", "stripe_lien": "https://buy.stripe.com/AAA", "tarif": "975",
                     "titre_complet": "Usures", "date_texte": "oct."},
        "master-x": {"organisme": "org-a", "stripe_lien": "https://buy.stripe.com/BBB?x=1", "tarif": "975",
                     "titre_complet": "Masterclass", "date_texte": "avr."},
        "dsf-x": {"organisme": "org-b", "stripe_lien": "https://buy.stripe.com/AAA", "tarif": "500",
                  "titre_complet": "DSF", "date_texte": "nov."},
    }
    lignes = {
        "usures-x": [L(_numero=2, prenom="Alice", nom="A", mail="a@x", versements=V(("01/10/2026", "975", "Stripe"))),
                     L(_numero=3, prenom="Bob", nom="B", mail="b@x"),
                     L(_numero=4, prenom="Sandy", nom="BAER-LAYANI", mail="s@x",
                       versements=V(("02/10/2026", "975", "Stripe"))),
                     L(_numero=5, prenom="Carl", nom="C", mail="c@x", versements=V(("03/10/2026", "500", "Stripe"))),
                     L(_numero=6, prenom="Dora", nom="D", mail="d@x")],
        "master-x": [L(_numero=2, prenom="Jacques", nom="SITBON", mail="j@x", montant_du="975",
                       versements=V(("04/12/2026", "877.50", "Stripe"))),
                     L(_numero=3, prenom="Dora", nom="D", mail="d@x", versements=V(("05/10/2026", "975", "Stripe")))],
        "dsf-x": [L(_numero=2, prenom="Eve", nom="E", mail="e@x", versements=V(("01/11/2026", "500", "Stripe")))],
    }
    P = lambda i, mail, nom, m, lien, le, remise=0, promo=(): {
        "id": i, "pi": "pi_" + i, "lien": lien, "le": le, "montant": m, "brut": m + remise, "remise": remise,
        "promo": list(promo), "mail": mail, "nom": nom}
    releve = {"le": "06/12/2026 12:00", "source": "DFM",
              "liens": {"plink_A": "https://buy.stripe.com/AAA", "plink_B": "https://buy.stripe.com/BBB",
                        "plink_Z": "https://buy.stripe.com/ZZZ"},
              "codes": {"promo_1": "REMISE10"},
              "paiements": [P("c1", "a@x", "Alice A", 975, "plink_A", "01/10/2026 09:00"),
                            P("c2", "b@x", "Bob B", 975, "plink_A", "02/10/2026 09:00"),
                            P("c3", "autre@x", "Sandy Baer", 975, "plink_A", "02/10/2026 11:00"),
                            P("c4", "j@x", "Jacques Sitbon", 877.5, "plink_B", "04/12/2026 10:00", 97.5, ["promo_1"]),
                            P("c5", "z@x", "Inconnu X", 300, "plink_Z", "05/10/2026 09:00"),
                            P("c6", "d@x", "Dora D", 975, "plink_B", "05/10/2026 10:00"),
                            P("c7", "d@x", "Dora D", 975, "plink_A", "06/10/2026 10:00")],
              "remboursements": [{"id": "re_1", "pi": "pi_c1", "le": "10/10/2026 09:00", "montant": 100,
                                  "statut": "succeeded", "motif": ""}]}
    g = (_s.SESSIONS, _s.organisme_de, _s.session, SV.lire_lignes_de, SV._mode_de)
    try:
        _s.SESSIONS = dict((c, {}) for c in fiches)
        _s.organisme_de = lambda c=None: fiches[c]["organisme"]
        _s.session = lambda c=None: fiches[c]
        SV.lire_lignes_de = lambda c: lignes[c]
        SV._mode_de = lambda l, c=None: "individuel"
        r = RS.rapprocher("org-a", releve)
    finally:
        _s.SESSIONS, _s.organisme_de, _s.session, SV.lire_lignes_de, SV._mode_de = g
    verifier("paye dans Stripe, absent de DFM : a noter, dans la session du lien",
             [(x["qui"], x["code"], x["ecart"]) for x in r["a_noter"]]
             == [("Bob B", "usures-x", False), ("Dora D", "usures-x", False)], r["a_noter"])
    verifier("une personne inscrite a deux sessions : chaque paiement trouve la sienne",
             ("Dora D", "master-x") in [(x["qui"], x["code"]) for x in r["rapproches"]], r["rapproches"])
    verifier("un code promo tape dans Stripe que DFM ignorait : montant different (cas Sitbon)",
             [(x["qui"], x["du"], x["verse"], x["promo"]) for x in r["ecarts"]]
             == [("Jacques SITBON", 975.0, 877.5, "REMISE10")], r["ecarts"])
    verifier("le meme paiement sous un autre nom (cas Baer-Layani)",
             [(x["nom_stripe"], x["qui"]) for x in r["autre_nom"]] == [("Sandy Baer", "Sandy BAER-LAYANI")],
             r["autre_nom"])
    verifier("note Stripe dans DFM, introuvable dans Stripe — l'autre organisme n'y est pas",
             [x["qui"] for x in r["dfm_seul"]] == ["Carl C"], r["dfm_seul"])
    verifier("paiement Stripe sans personne dans DFM", [x["nom_stripe"] for x in r["inconnus"]] == ["Inconnu X"])
    verifier("un remboursement se rattache a la personne",
             [x["qui"] for x in r["remboursements"]] == ["Alice A"]
             and [x.get("rembourse") for x in r["rapproches"] if x["qui"] == "Alice A"] == [100.0], r["remboursements"])
    verifier("le compte de ce qu'il faut regarder", r["a_regarder"] == 5 and r["nb"] == 7, r["a_regarder"])

    # 3. LES ECRANS
    import app as A
    import acces
    ga = (acces.protege, RS.rapprocher, RS.etat_cle)
    try:
        acces.protege = lambda *a, **k: False
        RS.etat_cle = lambda org: {}
        RS.rapprocher = lambda org, releve=None: None
        html = A.app.test_client().get("/rapprochement-stripe").get_data(as_text=True)
        verifier("sans cle, la page explique comment brancher Stripe en lecture seule",
                 "Brancher Stripe" in html and "Créer une clé restreinte" in html and "rs_relire" not in html)
        RS.etat_cle = lambda org: {"masque": "rk_live_…WXYZ", "pose_le": "06/12/2026 12:00"}
        RS.rapprocher = lambda org, releve=None: r
        html = A.app.test_client().get("/rapprochement-stripe").get_data(as_text=True)
        verifier("avec un releve, chaque paiement a noter a son bouton, au centime",
                 html.count('onclick="rsNoter(this)"') == 2 and 'data-mail="b@x"' in html
                 and 'data-montant="975.00"' in html and "877,50 €" in html)
        verifier("le bouton de la page relit Stripe", "rs_relire" in html and "rk_live_…WXYZ" in html)
        verifier("noter passe par l'enregistrement de reglement existant",
                 '"/session/" + encodeURIComponent(d.code) + "/reglement"' in html)
    finally:
        acces.protege, RS.rapprocher, RS.etat_cle = ga
    for gab in ("dashboard.html", "dashboard_classique.html"):
        with open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "templates", gab), encoding="utf-8") as f:
            verifier("l'accueil porte le bouton Rapprochement Stripe (%s)" % gab,
                     'href="/rapprochement-stripe"' in f.read())
    g = (_s.visibles, _s.session, RS.cle)
    try:
        RS.cle = lambda org: ""
        _s.visibles = lambda profil=None: ["dsf-x"] if profil == "dsf" else ["usures-x"]
        _s.session = lambda c=None: {"stripe_lien": ""} if c == "dsf-x" else fiches[c]
        verifier("le bouton seulement pour l'organisme qui encaisse par carte",
                 RS.concerne("mon-organisme") and not RS.concerne("dsf"))
    finally:
        _s.visibles, _s.session, RS.cle = g


def tests_ecarts_comptabilite():
    """LES ECARTS DE L'ECRAN COMPTABILITE SE REFONT A L'EURO PRES — 29/11/2026.
    Franck : « il y a un delta dans encaissé, facturé et rapprochées »."""
    print("\n  POURQUOI LES TOTAUX DE LA COMPTABILITE DIFFERENT")
    import json as _json
    import tempfile
    import comptabilite as C
    E = lambda i, m, st, nat="formation": {"id": i, "date": "2026-10-01", "montant": m, "payeur": "x", "libelle": "",
                                           "nature": nat, "rattachement": None, "pieces": [], "statut": st, "ecart": "", "note": ""}
    F = lambda n, m, st, enc=(), note="", sess="Usures": {"cle": n, "numero": n, "date": "2026-10-01", "client": "Mme " + n,
                                                          "personne": "", "session": "s", "session_libelle": sess, "montant": m,
                                                          "chemin": "", "origine": "DFM", "encaissements": list(enc),
                                                          "encaisse": 0, "statut": st, "note": note}
    d = {"organisme": "essai", "releves_jusquau": "2026-10-30",
         "encaissements": [E("B1", 975, "Justifié"), E("B2", 950, "Justifié (versement Stripe détaillé)", "stripe"),
                           E("B3", 975, "Justifié"), E("B4", 25.99, "Hors formation — justificatif à joindre", "remboursement")],
         "factures": [F("F1", 975, "Encaissée", ["B1"]), F("F2", 975, "Encaissée (carte)", ["B2"]),
                      F("F3", 975, "Annulée par avoir", ["B3"], "annulée par l'avoir AV1 ; encaissée"),
                      F("AV1", -975, "Avoir", note="avoir sur la facture F3 — Inscription annulée ; somme remboursée"),
                      F("F4", 6000, "Non encaissée", sess="Esthétique 360"), F("F5", 975, "Payée par carte"),
                      F("F6", 975, "Payée par carte, versement après le dernier relevé")]}
    garde = C.FICHIER
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            _json.dump(d, f)
        C.FICHIER = f.name
        x = C.ecarts("essai")
        R = C.resume("essai")
        for cle in ("enc_just", "just_fac", "fac_enc"):
            b = x.get(cle) or {"ecart": 0, "lignes": []}
            verifier("%s : les lignes refont l'ecart" % cle, abs(b["ecart"] - sum(m for _, m in b["lignes"])) < 0.01, b)
        verifier("l'entree hors formation est nommee", x["enc_just"]["ecart"] == 25.99)
        verifier("la somme recue sur une facture annulee est expliquee, avec son avoir",
                 any(m == 975 and "AV1" in t and "remboursée" in t for t, m in x["just_fac"]["lignes"]), x["just_fac"])
        verifier("les frais Stripe sont comptes en moins", any(m == -25 and "Stripe" in t for t, m in x["just_fac"]["lignes"]))
        verifier("ecart justifie / factures encaissees = 975 - 25", x["just_fac"]["ecart"] == 950 and R["total_just"] - R["fac_enc"] == 950)
        verifier("les paiements par carte sont regroupes sur une ligne",
                 any(m == 1950 and "par carte" in t and "30/10/2026" in t for t, m in x["fac_enc"]["lignes"]), x["fac_enc"])
        verifier("une facture non reglee dit sa session",
                 any(m == 6000 and "pas encore réglée" in t and "Esthétique 360" in t for t, m in x["fac_enc"]["lignes"]))
        C.FICHIER = f.name + ".absent"
        verifier("sans registre, rien a expliquer", C.ecarts("essai") == {})
    finally:
        C.FICHIER = garde
    src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "comptabilite.html"), encoding="utf-8").read()
    verifier("l'ecran affiche l'explication", "Pourquoi ces montants diffèrent" in src and "ecarts.get(cle)" in src)


def tests_traitement_serveur_seulement():
    """LE TRAITEMENT REFUSE DE TOURNER HORS DU SERVEUR — 02/12/2026. Le passage
    de 8 h 30 du Mac, reste branche, a renvoye des accuses de reception et des
    alertes fausses a partir d'une copie perimee."""
    print("\n  LE TRAITEMENT NE TOURNE QUE SUR LE SERVEUR")
    import shutil
    import subprocess
    import tempfile
    racine = os.path.dirname(os.path.abspath(__file__))
    env = {k: v for k, v in os.environ.items() if k not in ("DFM_PROXY", "DFM_SUR_LE_MAC")}
    # UNE COPIE SEULE DANS UN DOSSIER VIDE : si la garde cedait un jour, le
    # traitement n'y trouverait aucune de ses etapes, et rien ne partirait.
    vide = tempfile.mkdtemp()
    try:
        shutil.copy(os.path.join(racine, "dfm.py"), vide)
        r = subprocess.run([sys.executable, os.path.join(vide, "dfm.py")], cwd=vide, env=env,
                           capture_output=True, text=True, timeout=60)
    finally:
        shutil.rmtree(vide, ignore_errors=True)
    verifier("hors du serveur, dfm.py s'arrete sans rien faire",
             r.returncode == 1 and "ne tourne que sur le serveur" in r.stdout and "SESSION" not in r.stdout,
             (r.returncode, r.stdout[-300:], r.stderr[-300:]))
    src = open(os.path.join(racine, "dfm.py"), encoding="utf-8").read()
    verifier("la garde passe avant toute etape", src.index("DFM_SUR_LE_MAC") < src.index("VERROU = "))


def tests_espace_apprenants():
    """L'ESPACE APPRENANTS — 19/12/2026. Franck : « cree un espace pour les
    apprenants avec identifiants ; videos, PDF a telecharger ». Voir espace.py.
    Ce qui ne doit jamais casser : chacun ne voit que SA formation, une
    annulation referme l'acces, l'espace n'ouvre jamais le bureau de DFM."""
    print("\n  ESPACE APPRENANTS")
    _isoler()
    import base
    import acces
    import courrier
    import sessions as _s
    import espace as E
    import app as A

    garde = (dict(_s.SESSIONS), dict(_s.FORMATIONS), E.RACINE_FICHIERS, courrier.envoyer,
             acces.protege, E.CORBEILLE)
    partis = []
    try:
        E.RACINE_FICHIERS = tempfile.mkdtemp(prefix="dfm-espace-")
        E.CORBEILLE = tempfile.mkdtemp(prefix="dfm-espace-corbeille-")
        courrier.envoyer = lambda message, organisme=None: partis.append((message, organisme))
        E.oublier_compteurs()
        _s.FORMATIONS["essai-a"] = {"nom_formation": "Essai A", "titre_complet": "Formation A"}
        _s.FORMATIONS["essai-b"] = {"nom_formation": "Essai B", "titre_complet": "Formation B"}
        _s.SESSIONS["essai-a1"] = {"formation": "essai-a", "organisme": "mon-organisme"}
        _s.SESSIONS["essai-b1"] = {"formation": "essai-b", "organisme": "mon-organisme"}
        _s.SESSIONS["essai-dsf"] = {"formation": "essai-b", "organisme": "dsf"}
        confirme = {"horodateur": "2026-12-01 10:00", "demande": "Je confirme",
                    "mail1_envoye_le": "x", "signe_le": "x", "convention_pdf_le": "x",
                    "mail2_envoye_le": "x"}
        num_alice = base.suivi_ajouter("mon-organisme", "essai-a1", dict(confirme, mail="Alice@Ex.fr", prenom="Alice"))
        base.suivi_ajouter("mon-organisme", "essai-a1", dict(confirme, mail="bob@ex.fr", signe_le=""))
        base.suivi_ajouter("mon-organisme", "essai-b1", dict(confirme, mail="carole@ex.fr", annule_le="x"))
        base.suivi_ajouter("dsf", "essai-dsf", dict(confirme, mail="alice@ex.fr"))

        verifier("une inscription confirmee ouvre sa formation, et elle seule",
                 E.formations_de("mon-organisme", " alice@ex.fr ") == ["essai-a"],
                 E.formations_de("mon-organisme", "alice@ex.fr"))
        verifier("une convention non signee n'ouvre rien", E.formations_de("mon-organisme", "bob@ex.fr") == [])
        verifier("une annulation n'ouvre rien", E.formations_de("mon-organisme", "carole@ex.fr") == [])
        verifier("l'inscription chez l'autre organisme ne compte pas ici",
                 "essai-b" not in E.formations_de("mon-organisme", "alice@ex.fr"))

        for lien, attendu in (("https://youtu.be/dQw4w9WgXcQ?si=abc", "dQw4w9WgXcQ"),
                              ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=5", "dQw4w9WgXcQ"),
                              ("https://youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
                              ("https://vimeo.com/12345", "")):
            verifier("lien video lu : %s" % lien[:30], E.identifiant_youtube(lien) == attendu)
        verifier("pas d'invitation tant que la formation est vide", E.a_inviter("mon-organisme") == [])
        ok, m = E.ajouter("mon-organisme", "essai-a", "video", "Le collage", "", "https://youtu.be/dQw4w9WgXcQ")
        verifier("une video s'ajoute", ok, m)
        ok, m = E.ajouter("mon-organisme", "essai-a", "pdf", "Protocole", "", "", b"bonjour")
        verifier("un faux PDF est refuse", not ok and "PDF" in m, m)
        ok, m = E.ajouter("mon-organisme", "essai-a", "pdf", "Protocole", "", "", b"%PDF-1.4 essai")
        verifier("un PDF s'ajoute", ok, m)
        ok, m = E.ajouter("mon-organisme", "essai-b", "video", "Autre", "", "https://youtu.be/aaaaaaaaaaa")
        verifier("la seconde formation a son contenu", ok, m)
        verifier("seuls les confirmes d'une formation non vide sont a inviter",
                 E.a_inviter("mon-organisme") == [("alice@ex.fr", ["essai-a"])], E.a_inviter("mon-organisme"))

        verifier("l'espace est ferme tant qu'on ne l'ouvre pas", not E.est_ouvert("mon-organisme"))
        envoyes, echecs = E.inviter_tous("mon-organisme")
        verifier("espace ferme : aucune invitation ne part", envoyes == 0 and not partis, (envoyes, echecs))
        acces.protege = lambda *a, **k: True
        ferme = A.app.test_client()
        verifier("espace ferme : ses pages n'existent pas",
                 ferme.get("/espace/mon-organisme/").status_code == 404
                 and ferme.get("/espace/mon-organisme").status_code == 404
                 and ferme.post("/espace/mon-organisme/lien", data={"mail": "alice@ex.fr"}).status_code == 404
                 and not partis)
        E.ouvrir("mon-organisme", True)
        verifier("on ouvre l'espace d'un organisme, pas celui de l'autre",
                 E.est_ouvert("mon-organisme") and not E.est_ouvert("dsf"))
        envoyes, echecs = E.inviter_tous("mon-organisme")
        verifier("l'invitation part une fois", envoyes == 1 and not echecs and len(partis) == 1, (envoyes, echecs))
        corps = _corps_html(partis[0][0])
        verifier("le mail porte le lien et l'identifiant",
                 "/mot-de-passe?jeton=" in corps and "alice@ex.fr" in corps and "Formation A" in corps)
        verifier("le mail part sous l'organisme de la formation", partis[0][1] == "mon-organisme")
        verifier("pas de seconde invitation au passage suivant", E.a_inviter("mon-organisme") == [])
        jeton = corps.split("jeton=")[1].split('"')[0]
        compte = E.compte("mon-organisme", "alice@ex.fr")
        verifier("la base ne garde pas le lien en clair", compte and jeton not in json.dumps(compte))

        acces.protege = lambda *a, **k: True
        client = A.app.test_client()
        r = client.get("/espace/mon-organisme/")
        verifier("sans connexion : la page de connexion", r.status_code == 200 and b"Se connecter" in r.data)
        verifier("un organisme inconnu n'existe pas", client.get("/espace/personne/").status_code == 404)
        r = client.get("/espace/mon-organisme/mot-de-passe?jeton=" + jeton)
        verifier("le lien ouvre le choix du mot de passe", b"alice@ex.fr" in r.data, r.status_code)
        r = client.post("/espace/mon-organisme/mot-de-passe",
                        data={"jeton": jeton, "mot_de_passe": "court", "confirmation": "court"})
        verifier("un mot de passe trop court est refuse", "minimum" in r.get_data(as_text=True))
        r = client.post("/espace/mon-organisme/mot-de-passe",
                        data={"jeton": jeton, "mot_de_passe": "bon-mot-de-passe", "confirmation": "bon-mot-de-passe"})
        verifier("le mot de passe choisi ouvre l'espace", r.status_code == 302)
        r = client.get("/espace/mon-organisme/", follow_redirects=True)
        page = r.get_data(as_text=True)
        verifier("une seule formation : on y arrive directement", "Formation A" in page and "Le collage" in page)
        verifier("la video est servie sans cookie YouTube", "youtube-nocookie.com/embed/dQw4w9WgXcQ" in page)
        verifier("l'autre formation reste fermee",
                 client.get("/espace/mon-organisme/formation/essai-b").status_code == 404)
        pdf = [c for c in E.contenus("mon-organisme", "essai-a") if c["genre"] == "pdf"][0]
        r = client.get("/espace/mon-organisme/document/%d" % pdf["id"])
        verifier("le PDF se telecharge", r.status_code == 200 and r.data.startswith(b"%PDF"))
        autre = E.contenus("mon-organisme", "essai-b")[0]
        verifier("un contenu d'une autre formation ne se telecharge pas",
                 client.get("/espace/mon-organisme/document/%d" % autre["id"]).status_code == 404)
        r = client.get("/sessions")
        verifier("un apprenant connecte n'ouvre pas le bureau de DFM",
                 r.status_code == 302 and "/connexion" in r.headers.get("Location", ""), r.status_code)
        verifier("ni l'ecran de gestion de l'espace",
                 client.get("/espace-apprenants").status_code == 302)
        verifier("un lien deja servi ne sert plus",
                 b"plus valable" in client.get("/espace/mon-organisme/mot-de-passe?jeton=" + jeton).data)

        autre_client = A.app.test_client()
        r = autre_client.post("/espace/mon-organisme/connexion",
                              data={"mail": "ALICE@ex.fr", "mot_de_passe": "bon-mot-de-passe"})
        verifier("on se reconnecte avec son adresse, majuscules ou non", r.status_code == 302)
        for _i in range(8):
            autre_client.post("/espace/mon-organisme/connexion", data={"mail": "alice@ex.fr", "mot_de_passe": "faux"})
        r = autre_client.post("/espace/mon-organisme/connexion",
                              data={"mail": "alice@ex.fr", "mot_de_passe": "bon-mot-de-passe"})
        verifier("apres huit echecs, l'adresse est freinee", r.status_code == 429)
        E.oublier_compteurs()

        n = len(partis)
        r = autre_client.post("/espace/mon-organisme/lien", data={"mail": "inconnu@ex.fr"})
        verifier("une adresse inconnue recoit la meme reponse, et aucun mail",
                 b"Si l'adresse" in r.data and len(partis) == n)
        for _i in range(4):
            autre_client.post("/espace/mon-organisme/lien", data={"mail": "alice@ex.fr"})
        verifier("trois liens par heure au plus", len(partis) == n + 3, len(partis) - n)
        E.oublier_compteurs()

        E.ouvrir("mon-organisme", False)
        verifier("refermer l'espace coupe aussi l'apprenant deja connecte",
                 client.get("/espace/mon-organisme/formation/essai-a").status_code == 404
                 and client.get("/espace/mon-organisme/document/%d" % pdf["id"]).status_code == 404)
        E.ouvrir("mon-organisme", True)
        base.suivi_poser("mon-organisme", "essai-a1", num_alice, {"annule_le": "2026-12-19"})
        verifier("une annulation referme l'espace",
                 client.get("/espace/mon-organisme/formation/essai-a").status_code == 404)
        verifier("et empeche de se reconnecter",
                 E.authentifier("mon-organisme", "alice@ex.fr", "bon-mot-de-passe") is None)

        ok, _m = E.retirer("mon-organisme", pdf["id"])
        verifier("un PDF retire part a la corbeille, il n'est pas detruit",
                 ok and not os.path.exists(E.chemin_fichier(pdf))
                 and os.path.exists(os.path.join(E.CORBEILLE, "mon-organisme", "essai-a", pdf["fichier"])))
    finally:
        _s.SESSIONS.clear(); _s.SESSIONS.update(garde[0])
        _s.FORMATIONS.clear(); _s.FORMATIONS.update(garde[1])
        E.RACINE_FICHIERS, courrier.envoyer, acces.protege, E.CORBEILLE = garde[2], garde[3], garde[4], garde[5]
        E.oublier_compteurs()


def tests_onglet_invitations():
    """L'ONGLET « INVITATIONS » DE LA SESSION — 23/12/2026. Une invitation
    lancee n'etait visible que dans la fenetre d'envoi, et seulement tant que
    la personne n'avait pas repondu."""
    print("\n  L'ONGLET INVITATIONS")
    _isoler()
    import app as A
    import invitations as inv
    inv.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-inv-"), "invitations.json")
    import fichiers
    code = "essai-inv"
    with fichiers.modifier(inv.FICHIER, {}) as d:
        d[code] = {
            "vieille@essai.test": {"le": "30/11/2026 10:00", "reprise_le": "", "renvois": 2,
                                   "dernier_envoi": "10/12/2026 09:00"},
            "venue@essai.test": {"le": "01/12/2026 10:00", "reprise_le": "03/12/2026 11:00", "renvois": 0},
            "perdue@essai.test": {"le": "02/12/2026 10:00", "reprise_le": "", "renvois": 0},
            "effacee@essai.test": {"le": "05/11/2026 10:00", "reprise_le": "06/11/2026 11:00", "renvois": 0},
            "payante@essai.test": {"le": "04/11/2026 10:00", "reprise_le": "05/11/2026 11:00", "renvois": 0}}
    lignes = [
        {"mail": "Venue@Essai.test", "nom": "VENUE", "prenom": "Lea", "invite_le": "01/12/2026 10:00",
         "mail1_envoye_le": "04/12/2026 08:30", "statut_calcule": "En attente signature"},
        {"mail": "liste@essai.test", "nom": "LISTE", "prenom": "Paul", "invite_le": "20/10/2026",
         "signe_le": "21/10/2026 10:00", "statut_calcule": "Invitee"},
        {"mail": "payante@essai.test", "nom": "PAYANTE", "prenom": "Zoe", "invite_le": "",
         "annule_le": "08/11/2026 10:00", "statut_calcule": "Annulee"},
        {"mail": "autre@essai.test", "nom": "AUTRE", "prenom": "Eve", "invite_le": "", "statut_calcule": "A contacter"}]
    refus = {"a": {"envoye_le": "02/12/2026 09:59", "le": "02/12/2026 10:01", "regle_le": "",
                   "echecs": [{"adresse": "perdue@essai.test", "statut": "5.1.1", "diagnostic": ""}]},
             "b": {"envoye_le": "01/06/2026 10:00", "le": "01/06/2026 10:01", "regle_le": "",
                   "echecs": [{"adresse": "vieille@essai.test", "statut": "5.1.1", "diagnostic": ""}]}}
    T = inv.tableau(code, lignes, refus)
    par = {r["mail"]: r for r in T}
    verifier("la plus recente d'abord, d'un mois a l'autre",
             [r["mail"].split("@")[0] for r in T] == ["perdue", "venue", "vieille", "effacee", "payante", "liste"],
             [r["mail"] for r in T])
    verifier("qui n'est pas invite n'y est pas", "autre@essai.test" not in par)
    verifier("sans reponse : on attend, et les renvois se voient",
             par["vieille@essai.test"]["attente"] and par["vieille@essai.test"]["renvois"] == 2
             and par["vieille@essai.test"]["dernier"].startswith("10/12"), par["vieille@essai.test"])
    verifier("une non-remise d'avant l'invitation ne compte pas",
             par["vieille@essai.test"]["etat"] == "Pas encore inscrit·e", par["vieille@essai.test"]["etat"])
    verifier("un mail revenu se dit, avec sa cause",
             par["perdue@essai.test"]["ton"] == "rouge" and bool(par["perdue@essai.test"]["note"]), par["perdue@essai.test"])
    verifier("l'inscription est retrouvee, meme ecrite avec des majuscules",
             par["venue@essai.test"]["nom"] == "VENUE Lea" and "signer" in par["venue@essai.test"]["etat"], par["venue@essai.test"])
    verifier("l'inscrit marque invite depuis la liste y est aussi",
             par["liste@essai.test"]["origine"] == "liste" and "21/10/2026" in par["liste@essai.test"]["etat"])
    verifier("une inscription supprimee ne passe pas pour une attente",
             not par["effacee@essai.test"]["attente"] and "retir" in par["effacee@essai.test"]["etat"])
    verifier("une inscription annulee se dit, et ne compte pas comme inscrite",
             "annul" in par["payante@essai.test"]["etat"] and not par["payante@essai.test"]["inscrit"])
    gabarit = A.app.jinja_env.get_template("_invitations.html")
    page = gabarit.render(invitations=T)
    verifier("l'onglet affiche les six personnes", all(r["mail"] in page for r in T))
    verifier("et le compte est juste", "2 inscrites, 2 sans réponse" in page)
    verifier("vide, il le dit", "Aucune invitation" in gabarit.render(invitations=[]))
    verifier("illisible, il ne dit pas « aucune »",
             "pas pu être lues" in gabarit.render(invitations=None)
             and "Aucune invitation" not in gabarit.render(invitations=None))
    racine = os.path.dirname(os.path.abspath(__file__))
    for nom in ("session.html", "session_classique.html"):
        texte = open(os.path.join(racine, "templates", nom), encoding="utf-8").read()
        verifier("%s porte l'onglet et sa vue" % nom,
                 "ongletSession(this,'invitations')" in texte and '{% include "_invitations.html" %}' in texte)


def tests_facture_autre_payeur():
    """UNE FACTURE REFAITE AU NOM D'UN AUTRE PAYEUR — 25/12/2026. Un inscrit
    qui a deja sa facture la demande au nom de sa SELARL."""
    print("\n  LA FACTURE AU NOM D'UN AUTRE PAYEUR")
    _isoler()
    import bpf, documents, facture, journal, preuve, suivi
    import factures as F
    import refaire_facture as R
    import sessions as _s
    code, org = "essai-payeur", "mon-organisme"
    fiche = dict(FICHE, code=code)
    ligne = {"nom": "DURAND", "prenom": "Paul", "mail": "paul@essai.test", "_numero": 4,
             "paiement_recu_le": "18/12/2026", "mode_paiement": "Virement", "reference_paiement": "REF-1",
             "montant_recu": "4750", "versements": "18/12/2026 | 4750 | Virement | REF-1"}
    ecrits, notes, ranges, rendus = [], [], [], []
    garde = (F._FICHIER, _s.session, _s.organisme_de, suivi.lire_lignes_de, suivi.ecrire_plusieurs,
             journal.ecrire, documents.ranger, facture.fabriquer)
    F._FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-payeur-"), "factures.json")
    try:
        _s.session = lambda c=None: dict(fiche)
        _s.organisme_de = lambda c=None: org
        suivi.lire_lignes_de = lambda c: [dict(ligne)]
        suivi.ecrire_plusieurs = lambda n, v, c=None: ecrits.append((n, v))
        journal.ecrire = lambda *a, **k: notes.append(a)
        documents.ranger = lambda c, cat, nom, o, pousser=True: (ranges.append(nom), ("documents/x/" + nom, "", ""))[1]
        facture.fabriquer = lambda *a, **k: (rendus.append(facture.pour(*a, **k)), b"%PDF")[1]
        F.enregistrer("F2026-045", org, "", "Paul DURAND", code, "Cycle", 4750.0, unitaire=4750.0,
                      type_facture="individuel", date_facture="02/11/2026")
        p = R.preparer(code, " PAUL@essai.test ", "SELARL du Dr DURAND", "4 place X, 75017 Paris", "123 456 782")
        R.fabriquer(p)
        verifier("preparer et montrer n'ecrivent rien", not ecrits and not notes and not ranges and len(F.tout()) == 1)
        d = rendus[-1]
        verifier("le payeur, son adresse et son SIREN y sont",
                 (d["destinataire"], d["adresse_client"], d["siren_client"]) ==
                 ("SELARL du Dr DURAND", "4 place X, 75017 Paris", "123 456 782"), d)
        verifier("une societe n'est pas « Docteur »", d["civilite"] == "")
        verifier("la personne formee reste nommee", d["participant"] == "Docteur Paul DURAND")
        verifier("deja payee, elle sort acquittee", (d["paiement"] or {}).get("le") == "18/12/2026")
        verifier("elle dit laquelle elle remplace", d["rectifie"] == {"numero": "F2026-045", "date": "02/11/2026"})
        import app as A
        with A.app.app_context():
            page = facture.html(d)
            verifier("tout cela s'imprime", all(x in page for x in ("4 place X, 75017 Paris", "123 456 782",
                                                "Docteur Paul DURAND", "annule et remplace")))
            simple = facture.html(facture.pour(fiche, "F1", "Paul DURAND", 975.0, 1, civilite="Docteur "))
        verifier("une facture ordinaire ne change pas", "SIREN&nbsp;" not in simple and "Participant" not in simple)
        R.emettre(p)
        reg = F.tout()
        n = reg[p["numero"]]
        verifier("la nouvelle est au nom du payeur, et garde la personne",
                 (n["client"], n["personne"], n["total"]) == ("SELARL du Dr DURAND", "Paul DURAND", 4750.0), n)
        verifier("l'ancienne est remplacee, pas effacee", reg["F2026-045"].get("remplacee_par") == p["numero"])
        verifier("la ligne pointe sur la nouvelle, sans toucher a l'envoi",
                 "lien_facture" in ecrits[0][1] and "facture_envoyee_le" not in ecrits[0][1], ecrits)
        verifier("le journal le dit", notes and p["numero"] in notes[0][2] and "F2026-045" in notes[0][2], notes)
        pieces = preuve._factures_de(code, ligne)
        verifier("le dossier de preuves montre les deux", len(pieces) == 2
                 and any("SELARL" in x["note"] for x in pieces), pieces)
        from datetime import date as _d
        verifier("le bilan retrouve son versement",
                 bpf._encaisse_dans(code, F.personne_de(n), _d(2026, 1, 1), _d(2026, 12, 31), {}) == 4750.0)
        verifier("la facture en vigueur est la nouvelle", R.en_vigueur(code, org, "Paul Durand")["numero"] == p["numero"])
        for quoi, args in (("deja a ce nom", (code, "paul@essai.test", "selarl du dr durand")),
                           ("adresse inconnue", (code, "autre@essai.test", "SELARL X")),
                           ("sans nom", (code, "paul@essai.test", "  "))):
            try:
                R.preparer(*args); verifier("refus : " + quoi, False)
            except ValueError:
                verifier("refus : " + quoi, True)
    finally:
        (F._FICHIER, _s.session, _s.organisme_de, suivi.lire_lignes_de, suivi.ecrire_plusieurs,
         journal.ecrire, documents.ranger, facture.fabriquer) = garde


def tests_facturation_societe():
    """LA SOCIETE QUI PAIE, DEMANDEE DES L'INSCRIPTION — 25/12/2026. Convention,
    facture et recu a son nom ; tout le reste, et toutes les autres personnes,
    sans un mot de change."""
    print("\n  LA FACTURE AU NOM DE SA SOCIETE, DES L'INSCRIPTION")
    import json as _js
    import runpy
    base = _isoler()
    import app as A
    import convention as CV
    import documents
    import facturation as FA
    import facture
    import factures as F
    import importer_demandes as imp
    import inscription as I
    import invitations as inv
    import refaire_facture as R
    import sessions as _s
    import suivi

    print("    le numero")
    verifier("un SIRET, un SIREN, avec ou sans espaces",
             all(FA.numero_valide(x) for x in ("12345678200010", "123 456 782 00010", "123456782")))
    verifier("un chiffre faux se voit", not FA.numero_valide("12345678200011"))
    verifier("La Poste a sa propre cle", FA.numero_valide("35600000000048"))
    verifier("ni vide, ni trop court", not FA.numero_valide("") and not FA.numero_valide("4915"))
    lu = FA.lire_annuaire({"results": [{"siren": "123456782", "nom_raison_sociale": "SELARL X", "etat_administratif": "A",
                           "siege": {"siret": "12345678200028", "adresse": "9 RUE Z 75001 PARIS"},
                           "matching_etablissements": [{"siret": "12345678200010", "adresse": "4 PLACE Y 75017 PARIS",
                                                        "etat_administratif": "F"}]}]}, "12345678200010")
    verifier("l'annuaire rend l'etablissement demande, pas le siege",
             lu["adresse"] == "4 PLACE Y, 75017 PARIS" and lu["fermee"], lu)
    verifier("une adresse confidentielle ne s'imprime pas",
             FA.adresse_lisible("[NON-DIFFUSIBLE] 75017 PARIS") == "")

    print("    ce que l'import retient")
    code, org = FICHE["code"], "mon-organisme"
    garde = (_s.SESSIONS.get(code), _s.session, _s.etat, _s.organisme_de, _s.est_client, suivi.session,
             suivi.rafraichir_statuts, I.marquer_importee, inv.FICHIER, F._FICHIER, documents.ranger,
             facture.fabriquer, CV._images, CV.fabriquer, sys.argv, A._of_garde)
    fiche = dict(FICHE, places_max=20, mode="individuel", organisme_code=org)
    ranges, rendus = [], []
    try:
        _s.SESSIONS[code] = fiche
        _s.session = lambda c=None: dict(fiche)
        _s.etat = lambda c=None: {"statut_session": "ouverte"}
        _s.organisme_de = lambda c=None: org
        suivi.session = _s.session
        suivi.rafraichir_statuts = lambda *a, **k: None
        I.marquer_importee = lambda ident: None
        inv.FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-inv-"), "invitations.json")
        F._FICHIER = os.path.join(tempfile.mkdtemp(prefix="dfm-soc-"), "factures.json")
        documents.ranger = lambda c, cat, nom, o, pousser=True: (ranges.append(nom), ("documents/x/" + nom, "", ""))[1]
        facture.fabriquer = lambda *a, **k: (rendus.append(facture.pour(*a, **k)), b"%PDF")[1]
        CV._images = lambda c=None: ("data:sig", "data:tam", [])

        def lignes():
            return {l["nom"]: l for l in suivi.lire_lignes_de(code)}
        SOC = {"fact_nom": "SELARL DU DR DURAND", "fact_adresse": "4 place Y, 75017 Paris",
               "fact_siret": "123 456 782 00010", "fact_signataire": "Paul DURAND"}
        inv.poser(code, "cadeau@essai.test", par="Franck")
        imp.traiter(code, [dict(_demande("DURAND", "Paul", "paul@essai.test", ident=1), **SOC),
                           _demande("SEULE", "Anne", "anne@essai.test", ident=2),
                           dict(_demande("CADEAU", "Alice", "cadeau@essai.test", ident=3), **SOC),
                           dict(_demande("PETIT", "Léa", "lea@essai.test", ident=4), **dict(
                               SOC, fact_nom="Cabinet Blanc", fact_signataire="Dr Zoé Blanc",
                               fact_siret="123")), ])
        # La fonction d'une assistante, posee apres coup : _demande ecrit « dentiste ».
        suivi.ecrire(lignes()["PETIT"]["_numero"], "fonction", "Assistant(e) dentaire", code)
        L = lignes()
        verifier("la societe est sur la ligne, SIRET sans espaces",
                 (L["DURAND"]["fact_nom"], L["DURAND"]["fact_siret"]) == ("SELARL DU DR DURAND", "12345678200010"), L["DURAND"])
        verifier("celle qui paie elle-meme n'a rien", not any(L["SEULE"][c] for c in FA.CHAMPS) and FA.payeur(L["SEULE"]) is None)
        verifier("un invite n'a pas de payeur", FA.payeur(L["CADEAU"]) is None)
        verifier("un SIRET illisible est ecarte, l'inscription tient",
                 L["PETIT"]["fact_nom"] == "Cabinet Blanc" and L["PETIT"]["fact_siret"] == "", L["PETIT"])
        imp.traiter(code, [dict(_demande("SEULE", "Anne", "anne@essai.test", ident=5), **dict(SOC, fact_nom="SELARL ANNE",
                                                                                       fact_signataire=""))])
        verifier("en renvoyant le formulaire, on peut donner sa societe apres coup",
                 lignes()["SEULE"]["fact_nom"] == "SELARL ANNE")
        FA.poser(lignes()["SEULE"], None, code)
        verifier("et revenir a son nom", FA.payeur(lignes()["SEULE"]) is None)

        print("    la convention")
        d, souci = CV.pour(code, ligne=L["DURAND"])
        verifier("la societe est le Client, la personne le Stagiaire", d and d["seconde_partie"] ==
                 "SELARL DU DR DURAND, 4 place Y, 75017 Paris (Siret : 123 456 782 00010), représentée par "
                 "Docteur Paul DURAND, désignée ci-après « le Client », pour la formation de Docteur Paul DURAND, "
                 "ci-après « le Stagiaire ».", d and d["seconde_partie"])
        verifier("elle est nommee sous la signature", d["client_denomination"] == "SELARL DU DR DURAND")
        verifier("le participant reste la personne", d["participants"][0]["nom"] == "Paul DURAND")
        page = CV.html(d)
        verifier("c'est le Client qui paie", "le Client\n  s'acquittera" in page and "Pour le Client" in page)
        p = CV.html(CV.pour(code, ligne=L["PETIT"])[0])
        verifier("le responsable signe pour une assistante",
                 "représentée par Dr Zoé Blanc" in p and "pour la formation de Léa PETIT" in p and "Docteur Léa" not in p)
        s = CV.pour(code, ligne=L["SEULE"])[0]
        verifier("sans societe, l'acte d'avant", s["seconde_partie"] ==
                 "Docteur Anne SEULE, désigné ci-après « le Stagiaire »." and s["client_denomination"] == ""
                 and "l'employeur" in CV.html(s))
        cyc = CV.html(dict(d, cycle=True, nb_modules=5, modules=[]))
        verifier("dans un cycle aussi : l'argent au Client, la formation au Stagiaire",
                 all(x in cyc for x in ("Le Client s'engage à solder", "En cas de dédit par le Client plus",
                                        "le Stagiaire peut reporter", "sont remboursées au Client", "Pour le Client")))
        cyc = CV.html(dict(s, cycle=True, nb_modules=5, modules=[]))
        verifier("et un cycle paye par la personne ne change pas",
                 all(x in cyc for x in ("Le Stagiaire s'engage à solder", "En cas de dédit par le Stagiaire plus",
                                        "lui sont remboursées.</p>", '<div class="q">Le Stagiaire</div>')))

        print("    on signe ce qu'on a lu")
        n = L["DURAND"]["_numero"]
        suivi.ecrire(n, "mail1_envoye_le", "25/12/2026 10:00", code)
        FA.poser(lignes()["DURAND"], None, code)
        l = lignes()["DURAND"]
        verifier("changer apres l'envoi ne touche plus la convention",
                 FA.payeur(l) is None and FA.pour_convention(l)["nom"] == "SELARL DU DR DURAND", l)
        verifier("la fiche le dit", "déjà envoyée reste au nom de SELARL DU DR DURAND" in FA.etat(l, code)["convention"])
        FA.poser(l, dict(SOC, fact_nom="AUTRE SAS"), code)
        verifier("meme au second changement", FA.pour_convention(lignes()["DURAND"])["nom"] == "SELARL DU DR DURAND")
        suivi.ecrire(lignes()["SEULE"]["_numero"], "mail1_envoye_le", "25/12/2026 10:00", code)
        FA.poser(lignes()["SEULE"], dict(SOC), code)
        verifier("et une convention partie a son nom y reste", FA.pour_convention(lignes()["SEULE"]) is None)
        FA.poser(lignes()["SEULE"], None, code)
        FA.poser(lignes()["DURAND"], dict(SOC), code)

        print("    la facture nait au bon nom")
        for qui in ("DURAND", "SEULE"):
            suivi.ecrire_plusieurs(lignes()[qui]["_numero"], {"paiement_recu_le": "26/12/2026", "montant_recu": "975",
                                                             "mode_paiement": "Virement"}, code)
        sys.argv = ["generer_factures.py", code]
        runpy.run_path(os.path.join(DOSSIER, "generer_factures.py"), run_name="essai_factures")
        reg = {F.personne_de(e): e for e in F.tout().values()}
        e = reg.get("Paul DURAND") or {}
        verifier("au nom de la societe, avec la personne au registre",
                 (e.get("client"), e.get("personne"), e.get("client_siren")) ==
                 ("SELARL DU DR DURAND", "Paul DURAND", "123456782"), e)
        r = next(x for x in rendus if x["destinataire"].startswith("SELARL"))
        verifier("adresse, SIREN, participant ; pas de « Docteur » devant une societe",
                 (r["adresse_client"], r["siren_client"], r["participant"], r["civilite"]) ==
                 ("4 place Y, 75017 Paris", "123 456 782", "Docteur Paul DURAND", ""), r)
        o = next(x for x in rendus if x["destinataire"] == "Anne SEULE")
        verifier("l'autre facture est celle d'avant", (o["civilite"], o["adresse_client"], o["participant"]) == ("Docteur ", "", "")
                 and "personne" not in reg["Anne SEULE"], reg["Anne SEULE"])
        verifier("rien a refaire", FA.etat(lignes()["DURAND"], code)["a_refaire"] is False
                 and FA.etat(lignes()["SEULE"], code)["a_refaire"] is False)

        print("    changer d'avis une fois la facture emise")
        FA.poser(lignes()["SEULE"], dict(SOC, fact_nom="SELARL ANNE", fact_signataire=""), code)
        e = FA.etat(lignes()["SEULE"], code)
        verifier("la fiche propose de la refaire", e["a_refaire"] and e["facture"]["client"] == "Anne SEULE", e)
        A._of_garde = lambda quoi: "profil incomplet"
        with A.app.test_request_context(method="POST", data={"mail": "anne@essai.test"}):
            verifier("un organisme incomplet n'emet rien", not A.facturation_refaire(code).get_json()["ok"]
                     and len(F.tout()) == 2)
        A._of_garde = lambda quoi: None
        with A.app.test_request_context(method="POST", data={"mail": "anne@essai.test"}):
            rep = A.facturation_refaire(code).get_json()
        verifier("le bouton la refait", rep.get("ok") and rep["au_nom"] == "SELARL ANNE", rep)
        verifier("l'ancienne est remplacee", F.tout()[rep["remplace"]].get("remplacee_par") == rep["numero"])
        with A.app.test_request_context(method="POST", data={"mail": "anne@essai.test"}):
            deux = A.facturation_refaire(code).get_json()
        verifier("un second clic n'en emet pas une de plus", not deux["ok"], deux)
        FA.poser(lignes()["SEULE"], dict(SOC, fact_nom="SELARL ANNE", fact_adresse="5 rue W, 75002 Paris"), code)
        verifier("une adresse corrigee se voit aussi", FA.etat(lignes()["SEULE"], code)["a_refaire"])
        FA.poser(lignes()["SEULE"], None, code)
        R.emettre(A._facture_a_refaire(code, "anne@essai.test"))
        verifier("retour a son nom : la facture redevient ordinaire",
                 (rendus[-1]["destinataire"], rendus[-1]["civilite"], rendus[-1]["participant"]) ==
                 ("Anne SEULE", "Docteur ", ""), rendus[-1])
        verifier("et plus rien n'est a refaire", not FA.etat(lignes()["SEULE"], code)["a_refaire"])

        print("    la fiche de l'apprenant")
        with A.app.test_request_context(method="POST", data={"mail": "lea@essai.test", "mode": "societe",
                                                             "nom": "Cabinet Blanc", "adresse": "1 rue V", "signataire": ""}):
            rep = A.facturation_poser(code).get_json()
        verifier("une assistante ne signe pas pour le cabinet", not rep["ok"] and "assistante" in rep["message"], rep)
        with A.app.test_request_context(method="POST", data={"mail": "lea@essai.test", "mode": "societe", "nom": "Cabinet Blanc",
                                                             "adresse": "1 rue V", "siret": "12", "signataire": "Dr Blanc"}):
            rep = A.facturation_poser(code).get_json()
        verifier("un SIRET faux est refuse", not rep["ok"], rep)
        verifier("un invite n'a pas la rubrique", FA.etat(lignes()["CADEAU"], code) is None)
    finally:
        (ancienne, _s.session, _s.etat, _s.organisme_de, _s.est_client, suivi.session, suivi.rafraichir_statuts,
         I.marquer_importee, inv.FICHIER, F._FICHIER, documents.ranger, facture.fabriquer, CV._images,
         CV.fabriquer, sys.argv, A._of_garde) = garde
        if ancienne is None:
            _s.SESSIONS.pop(code, None)
        else:
            _s.SESSIONS[code] = ancienne

    print("    le site public")
    js = open(os.path.join(DOSSIER, "site-signature", "netlify", "functions", "inscrire.js"), encoding="utf-8").read()
    page = open(os.path.join(DOSSIER, "site-signature", "inscription.html"), encoding="utf-8").read()
    verifier("le site envoie exactement les champs que DFM attend",
             all(c in js and c in page for c in FA.CHAMPS) and all(c in suivi.COL for c in FA.CHAMPS))
    verifier("« a mon nom » est coche d'avance", "premier.checked = true" in page)


def main():
    print()
    print("  LES TESTS DE DFM")
    print("  " + "-" * 56)
    for essai in (tests_import, tests_montant_attendu, tests_file_du_classeur,
                  tests_alerte_inscriptions, tests_accuse_reception,
                  tests_connexion_perimee, tests_guet_de_sante,
                  tests_entete_des_mails, tests_formation_modules,
                  tests_reparation_base, tests_garde_fous_de_la_base,
                  tests_session_cycle, tests_balises_du_cycle,
                  tests_jalon_validation, tests_fonction_par_defaut,
                  tests_convention_du_cycle, tests_courriel_de_validation,
                  tests_relances_en_modeles, tests_versements,
                  tests_ordre_de_la_chaine, tests_mur_smtp,
                  tests_lien_produit, tests_questionnaires_sans_action,
                  tests_guet_questionnaires, tests_alerte_a_compteur, tests_echecs_alternes, tests_codes_promo, tests_certificats, tests_objectifs_attestation, tests_mail_du_certificat, tests_certificats_a_imprimer, tests_accuse_selon_situation, tests_fiche_session_deux_presentations, tests_onglet_invitations, tests_chrome_sans_restes, tests_date_limite_a_l_ecran, tests_rappel_reglement_cycle, tests_bilan_pedagogique, tests_reglements_sans_demandes, tests_mentions_et_presences, tests_sauvegarde_externe, tests_pre_dfm, tests_comptabilite, tests_ajout_apres_coup, tests_envois_retenus_et_rectificatives, tests_facture_autre_payeur, tests_facturation_societe, tests_ventes_et_avoirs,
                  tests_archive_et_verrous, tests_attestations_par_vagues,
                  tests_inscrite_a_la_main, tests_miroir_debloque, tests_miroir_elargit, tests_recu_facture_avant_paiement, tests_recus_envoyes, tests_dossier_preuves_pieces,
                  tests_renvoi_apres_annulation, tests_mails_non_delivres,
                  tests_corriger_adresse, tests_listes_attente,
                  tests_signature_apres_envoi, tests_periode_du_ca,
                  tests_ecarts_comptabilite, tests_traitement_serveur_seulement,
                  tests_demandes_toutes_formations, tests_rapprochement_stripe,
                  tests_espace_apprenants):
        try:
            essai()
        except Exception as e:
            import traceback
            print("    RATE %s a leve : %s" % (essai.__name__, e))
            traceback.print_exc()
            _ECHECS.append(essai.__name__)
    print()
    print("  " + "-" * 56)
    if _ECHECS:
        print("  %d CONTROLE(S) EN ECHEC sur %d :" % (len(_ECHECS), _FAITS[0]))
        for x in _ECHECS:
            print("     . %s" % x)
        print()
        print("  NE PAS DEPLOYER.")
        return 1
    print("  %d controles, tous au vert." % _FAITS[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
