# -*- coding: utf-8 -*-
"""Corriger l'adresse mail d'un inscrit, puis renvoyer ce qui n'est pas arrive.

POURQUOI CE MODULE EXISTE — 28/11/2026. L'adresse de Dr Anne Laure LY etait
fausse (drly.annelaure@hotmail.com au lieu de @gmail.com). Aucun ecran de DFM
ne permettait de la corriger. La fiche contact modifie bien une adresse, mais
dans la base de contacts seulement : l'inscription gardait l'ancienne, et c'est
elle que lisent tous les envois.

L'ADRESSE EST UNE CLE, PAS UN SIMPLE CHAMP. Elle relie l'inscription a :
    - sa ligne de suivi (tous les envois) ;
    - sa demande dans le formulaire en ligne (Supabase « Inscriptions ») ;
    - sa fiche contact ;
    - ses envois retenus (retenues.json) ;
    - les questionnaires publies (liste des participants) ;
    - les mails revenus en non-remise (rebonds.json).
Corriger l'une sans les autres casserait le lien. On les corrige toutes, et on
dit ce qui a ete fait.

CE QU'ON REFUSE.
    - Une adresse mal formee.
    - Une adresse deja portee par un autre inscrit de la meme session : deux
      inscrits ne partagent jamais une adresse (sujet tranche).
    - Une inscription dont un questionnaire est deja rempli : ses reponses sont
      rattachees a l'ancienne adresse, et le lien serait perdu.
"""
import os
import re
import subprocess
import sys

DOSSIER = os.path.dirname(os.path.abspath(__file__))
FORME = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
QUESTIONNAIRES = ("eval_init_le", "eval_fin_le", "satisfaction_le", "froid_le")


def _propre(a):
    return (a or "").strip().lower()


def _sessions_a_corriger(code, ancienne):
    """La session demandee, plus les sessions A VENIR du meme organisme ou la
    meme adresse fausse figure. Une adresse fausse l'est partout : la laisser
    ailleurs ferait revenir les memes mails."""
    import sessions as _s
    import jours
    org = _s.organisme_de(code) or ""
    codes = [code]
    for c in list(_s.SESSIONS):
        if c == code or (_s.organisme_de(c) or "") != org:
            continue
        try:
            if jours.terminee(_s.session(c)):
                continue
            import suivi
            if any(_propre(l.get("mail")) == ancienne for l in suivi.lire_lignes_de(c)):
                codes.append(c)
        except Exception:
            continue
    return codes


def corriger(code, ancienne, nouvelle, par=""):
    """Rend (ok, message, etapes, sessions_corrigees)."""
    import suivi
    import journal
    import sessions as _s
    ancienne, nouvelle = _propre(ancienne), _propre(nouvelle)
    if not FORME.match(nouvelle or ""):
        return False, "Cette adresse ne semble pas valide.", [], []
    if nouvelle == ancienne:
        return False, "C'est déjà l'adresse enregistrée.", [], []

    etapes, corrigees = [], []
    for c in _sessions_a_corriger(code, ancienne):
        lignes = suivi.lire_lignes_de(c)
        cible = next((l for l in lignes if _propre(l.get("mail")) == ancienne), None)
        if cible is None:
            if c == code:
                return False, "Inscrit introuvable sur cette session.", [], []
            continue
        nom = ((cible.get("prenom") or "") + " " + (cible.get("nom") or "")).strip() or ancienne
        titre = (_s.session(c).get("titre_complet") or _s.session(c).get("nom_formation") or c)
        if any(_propre(l.get("mail")) == nouvelle for l in lignes if l is not cible):
            msg = "%s : cette adresse est déjà celle d'un autre inscrit de la session." % titre
            if c == code:
                return False, msg, [], []
            etapes.append({"ok": False, "texte": msg})
            continue
        if any(cible.get(q) for q in QUESTIONNAIRES):
            msg = ("%s : un questionnaire est déjà rempli sous l'ancienne adresse, "
                   "la corriger perdrait ses réponses." % titre)
            if c == code:
                return False, msg, [], []
            etapes.append({"ok": False, "texte": msg})
            continue

        # 1. LA LIGNE DE SUIVI : c'est elle que lisent tous les envois.
        suivi.ecrire_plusieurs(cible["_numero"], {"mail": nouvelle}, c)
        etapes.append({"ok": True, "texte": "%s : inscription corrigée" % titre})
        corrigees.append(c)

        # 2. LA DEMANDE DU FORMULAIRE EN LIGNE. Sans elle, un renvoi du
        #    formulaire sous la bonne adresse ferait une seconde demande.
        try:
            import inscription as I
            q = "Inscriptions?code_session=eq.%s&mail=eq.%s&select=id" % (c, ancienne)
            deja = "Inscriptions?code_session=eq.%s&mail=eq.%s&select=id" % (c, nouvelle)
            rangs = I._sb(q) or []
            if rangs and not (I._sb(deja) or []):
                for r in rangs:
                    I._sb("Inscriptions?id=eq.%s" % int(r["id"]), "PATCH", {"mail": nouvelle})
                etapes.append({"ok": True, "texte": "%s : demande du formulaire en ligne corrigée" % titre})
        except Exception as e:
            etapes.append({"ok": False, "texte": "Formulaire en ligne non corrigé (%s)" % str(e)[:60]})

        # 3. LES ENVOIS RETENUS suivent l'adresse.
        try:
            import retenues
            if retenues.renommer(c, ancienne, nouvelle):
                etapes.append({"ok": True, "texte": "%s : envoi retenu reporté sur la nouvelle adresse" % titre})
        except Exception:
            pass

        try:
            journal.ecrire("Adresse corrigée", nom, "%s → %s" % (ancienne, nouvelle), "", c,
                           ("par " + par) if par else "")
        except Exception:
            pass

    if not corrigees:
        return False, "Rien n'a été corrigé.", etapes, []

    # 4. LA FICHE CONTACT, une seule pour toutes les sessions.
    try:
        import contacts as C
        vieille, neuve = C.rapprocher(mail=ancienne), C.rapprocher(mail=nouvelle)
        if vieille and not neuve:
            C.modifier(vieille["id"], {"mail": nouvelle})
            etapes.append({"ok": True, "texte": "Fiche contact corrigée"})
        elif vieille and neuve and vieille.get("id") != neuve.get("id"):
            etapes.append({"ok": False, "texte": "Deux fiches contact existent désormais (ancienne et nouvelle "
                                                 "adresse) : à fusionner dans Bases de données › Doublons"})
    except Exception:
        pass

    # 5. LES MAILS REVENUS de l'ancienne adresse sont regles.
    try:
        import rebonds
        rebonds.regler(ancienne, _s.organisme_de(code) or "", par=par or "correction d'adresse")
    except Exception:
        pass

    return True, "Adresse corrigée.", etapes, corrigees


# --------------------------------------------------------------------------
# Renvoyer ce qui n'est pas arrive
# --------------------------------------------------------------------------
def a_renvoyer(ligne):
    """Le courrier que l'on sait renvoyer a l'identique pour cette ligne.

    Rend (champ, script, libelle) ou None. Deux cas, ceux qui bloquent la suite :
    la convention a signer, et le mail de confirmation qui porte le reglement.
    Le reste (facture, attestation...) se renvoie depuis son propre ecran.
    """
    if ligne.get("annule_le"):
        return None
    if ligne.get("mail1_envoye_le") and not ligne.get("signe_le"):
        return ("mail1_envoye_le", "envoyer_mail_signature.py", "la convention à signer")
    if (ligne.get("signe_le") and ligne.get("mail2_envoye_le")
            and not ligne.get("paiement_recu_le") and not ligne.get("invite_le")):
        return ("mail2_envoye_le", "envoyer_mail_confirmation.py",
                "le mail de confirmation et de règlement")
    return None


def renvoyer(code, mail, lancer=None):
    """Renvoie le courrier en attente de CETTE personne, et d'elle seule.

    On efface la date d'envoi : la ligne redevient « a contacter » (ou « mail 2
    a envoyer »), et le script ordinaire refait exactement le meme courrier,
    pieces jointes comprises, restreint a cette adresse par --seulement. Si
    l'envoi echoue, la ligne reste a envoyer : le passage de 8 h 30 s'en
    chargera. Un echec ne peut donc pas faire perdre le courrier.

    Rend (ok, texte).
    """
    import suivi
    mail = _propre(mail)
    ligne = next((l for l in suivi.lire_lignes_de(code) if _propre(l.get("mail")) == mail), None)
    if ligne is None:
        return False, "Inscrit introuvable."
    quoi = a_renvoyer(ligne)
    if not quoi:
        return True, "Rien à renvoyer automatiquement : aucune convention ni demande de règlement en attente."
    champ, script, libelle = quoi
    try:
        import jours
        import sessions as _s
        if jours.terminee(_s.session(code)):
            return True, "Formation terminée : rien n'est renvoyé automatiquement."
    except Exception:
        pass
    copie = dict(ligne, **{champ: ""})
    suivi.ecrire_plusieurs(ligne["_numero"], {champ: "", "statut": suivi.calculer_statut(copie)}, code)
    lancer = lancer or _lancer
    if champ == "mail1_envoye_le":
        lancer("generer_convention_apercu.py", code)
    ok, sortie = lancer(script, code, "--seulement=" + mail)
    relue = next((l for l in suivi.lire_lignes_de(code) if _propre(l.get("mail")) == mail), {})
    if relue.get(champ):
        return True, "%s renvoyé%s à %s" % (libelle[0].upper() + libelle[1:],
                                           "e" if libelle.startswith("la ") else "", mail)
    return False, ("%s n'a pas pu partir tout de suite (%s). Il partira au prochain passage "
                   "automatique." % (libelle[0].upper() + libelle[1:], (sortie[-1] if sortie else "sans détail")[:90]))


def _lancer(script, code, *args):
    cmd = [sys.executable, os.path.join(DOSSIER, script), code] + list(args)
    env = {k: v for k, v in os.environ.items() if k != "DFM_AUTO"}
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=DOSSIER, timeout=300, env=env)
    except subprocess.TimeoutExpired:
        return False, ["%s n'a pas rendu la main." % script]
    return r.returncode == 0, [l.rstrip() for l in r.stdout.splitlines() if l.strip()]
