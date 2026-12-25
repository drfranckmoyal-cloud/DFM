"""Le dossier d'un apprenant, tel qu'on le presente en controle.

CE QUE DFM SAVAIT DEJA FAIRE. La route /session/<code>/recap/<mail> restitue
question par question l'evaluation des acquis : l'enonce, ce que la personne a
repondu a l'entree et en sortie, la bonne reponse, l'explication. C'est une
piece solide, et ce module ne la refait pas — il y renvoie.

CE QUI MANQUAIT VRAIMENT, et que ce module ajoute :

1. La SATISFACTION et l'evaluation A FROID n'etaient lisibles qu'en moyennes.
   Les notes d'une personne, ses commentaires libres, et surtout sa reponse a
   « Aviez-vous un besoin particulier d'adaptation ? » n'apparaissaient nulle
   part. Cette derniere est l'indicateur 26 : collecter la demande sans jamais
   pouvoir montrer la reponse, c'est le pire des deux mondes.

2. Le recap exige une evaluation de SORTIE : sans elle il rend 404. Quelqu'un
   qui n'a repondu qu'a l'entree n'avait aucune restitution.

3. Rien ne rassemblait le parcours : convention, reglement, evaluations,
   attestation. En controle on demande le dossier d'une personne, pas un ecran
   par piece.

4. Rien ne disait CE QUI MANQUE. Un dossier incomplet doit se voir avant le
   controle, pas pendant.

CE MODULE NE FABRIQUE RIEN ET N'ECRIT RIEN. Il assemble des pieces existantes :
le modele REELLEMENT utilise pour la session — l'instantane fige, pas celui
d'aujourd'hui —, les reponses telles qu'elles sont arrivees, les liens vers les
documents deja produits.
"""


def _cle(mail):
    return (mail or "").strip().lower()


def _reponses_supabase(code_session, mail):
    """Les questionnaires remplis par cette personne pour cette session.

    Deux colonnes designent la session dans cette table : « session_code »,
    d'origine et renseignee, et « session », ajoutee ensuite et restee vide. On
    accepte les deux. Un enregistrement sans aucune des deux est retenu : il
    date d'avant le rattachement et vaut mieux qu'un trou dans le dossier.
    """
    import config
    from supabase import create_client
    try:
        sb = create_client(config.SUPABASE_URL, config.SUPABASE_KEY)
        r = sb.table("Questionnaires").select("*").eq("mail", _cle(mail)).execute()
        recus = r.data or []
    except Exception:
        return []
    sortie = []
    for x in recus:
        sien = (x.get("session_code") or x.get("session") or "").strip()
        if sien and sien != code_session:
            continue
        sortie.append(x)
    return sorted(sortie, key=lambda x: str(x.get("created_at") or ""))


_INTITULES = {
    "init": ("Évaluation des acquis — à l'entrée", "evaluation"),
    "fin": ("Évaluation des acquis — en sortie", "evaluation"),
    "satisfaction": ("Questionnaire de satisfaction", "satisfaction"),
    "froid": ("Évaluation à froid — trois mois après", "froid"),
}


def _texte_choix(propositions, donnee):
    """Le libelle derriere un indice. Les reponses arrivent parfois en « 0 »."""
    try:
        return (propositions or [])[int(donnee)]
    except (TypeError, ValueError, IndexError):
        return "" if donnee in (None, "") else str(donnee)


def _piece_appreciation(modele, reponses, quoi):
    """Satisfaction et evaluation a froid : notes, recommandation, texte libre.

    Ces modeles n'ont pas de « bonne reponse » — rien a corriger, tout a
    restituer. C'est precisement ce qui n'existait pas.
    """
    axes = modele.get("axes") or {}
    notes = []
    for n in modele.get("notes") or []:
        v = reponses.get(n["id"])
        notes.append({"libelle": n.get("libelle") or "",
                      "axe": axes.get(n.get("axe"), n.get("axe") or ""),
                      "note": v if isinstance(v, (int, float)) else None,
                      "sans_reponse": v in (None, "")})
    reco = None
    r = modele.get("recommandation")
    if r:
        v = reponses.get(r["id"])
        reco = {"libelle": r.get("libelle") or "",
                "note": v if isinstance(v, (int, float)) else None,
                "sans_reponse": v in (None, "")}
    adaptation = None
    a = modele.get("adaptation")
    if a:
        v = reponses.get(a["id"])
        adaptation = {"libelle": a.get("libelle") or "",
                      "repondu": _texte_choix(a.get("propositions"), v),
                      "sans_reponse": v in (None, "")}
    ouvertes = []
    for o in modele.get("ouvertes") or []:
        v = reponses.get(o["id"])
        ouvertes.append({"libelle": o.get("libelle") or "",
                         "repondu": str(v or "").strip(),
                         "sans_reponse": not str(v or "").strip()})
    moyennes = [n["note"] for n in notes if n["note"] is not None]
    return {"notes": notes, "recommandation": reco, "adaptation": adaptation,
            "ouvertes": ouvertes,
            "moyenne": round(sum(moyennes) / len(moyennes), 1) if moyennes else None,
            "sur": 5}


class LectureRatee(Exception):
    """Le suivi n'a pas pu etre lu — reseau, quota, jeton.

    POURQUOI CETTE EXCEPTION EXISTE. L'echec de lecture etait avale : `lignes`
    tombait a vide, personne n'y etait trouve, et l'ecran annoncait « cette
    personne n'est pas inscrite sur cette session ». Constate le 06/08/2026, un
    appel sur deux. Un faux diagnostic coute plus cher qu'une erreur affichee :
    on cherche la personne dans le Sheet au lieu de reessayer.
    """


def _lignes(code_session):
    import suivi as _su
    try:
        return _su.lire_lignes_de(code_session)
    except Exception as e:
        raise LectureRatee(str(e))


def formulaire(code_session, mail, type_):
    """UN questionnaire, tel qu'une personne l'a rempli. Question par question.

    POURQUOI CETTE FONCTION EXISTE. Le dossier de preuves montrait le SCORE de
    l'evaluation, pas les reponses. Le detail n'existait que sur le recapitulatif
    pedagogique, qui melange l'entree et la sortie et refuse de s'afficher tant
    que l'evaluation de sortie manque. Devant un auditeur qui demande a voir le
    questionnaire d'un apprenant, il n'y avait rien a ouvrir.

    Rend None si la personne n'a pas rempli ce questionnaire : on ne fabrique
    pas une page vide qui laisserait croire a une piece existante.
    """
    import sessions as _s
    import questionnaires as _q

    try:
        S = _s.session(code_session) or {}
    except Exception:
        return None
    if not S:
        return None
    ligne = next((l for l in _lignes(code_session)
                  if _cle(l.get("mail")) == _cle(mail)), None)
    if ligne is None:
        return None

    enr = next((e for e in _reponses_supabase(code_session, mail)
                if (e.get("type") or "").strip() == type_), None)
    if enr is None:
        return None

    reponses = enr.get("reponses") or {}
    if isinstance(reponses, str):
        import json as _j
        try:
            reponses = _j.loads(reponses)
        except Exception:
            reponses = {}

    libelle, quoi = _INTITULES.get(type_, (type_ or "Questionnaire", "evaluation"))
    try:
        modele = _q.modele_session(code_session, S.get("formation") or "", quoi)
    except Exception:
        modele = None

    base = {"session": S, "code": code_session, "type": type_, "quoi": quoi,
            "libelle": libelle, "modele_titre": (modele or {}).get("titre") or "",
            "nom": ((ligne.get("prenom") or "") + " " + (ligne.get("nom") or "")).strip()
                   or ligne.get("mail") or "Sans nom",
            "mail": ligne.get("mail") or mail,
            "fonction": ligne.get("fonction") or "",
            "quand": _s.date_fr(enr.get("created_at") or ""),
            "fige": bool(_q.fige(code_session)),
            "questions": [], "appreciation": None, "brut": None,
            "score": None, "obtenu": None, "total": None, "seuil": None}

    if not modele:
        # Sans modele on ignore ce qui a ete demande. On restitue les reponses
        # telles quelles : illisible vaut mieux qu'absent pour une preuve.
        base["brut"] = reponses
        return base

    if quoi != "evaluation":
        base["appreciation"] = _piece_appreciation(modele, reponses, quoi)
        return base

    resultat = None
    try:
        resultat = _q.corriger_avec(modele, reponses)
    except Exception:
        resultat = None
    juste_par_id = {d.get("id"): d.get("juste")
                    for d in ((resultat or {}).get("detail") or [])}
    base["seuil"] = modele.get("seuil")
    if resultat:
        base.update({"score": resultat.get("score"), "obtenu": resultat.get("obtenu"),
                     "total": resultat.get("total"),
                     "par_objectif": resultat.get("par_objectif") or {},
                     "objectifs": modele.get("objectifs") or {}})

    for rang, q in enumerate(modele.get("questions") or [], 1):
        donnee = reponses.get(q["id"])
        try:
            choisi = int(donnee)
        except (TypeError, ValueError):
            choisi = None
        attendu = q.get("reponse")
        props = q.get("propositions") or []
        base["questions"].append({
            "rang": rang, "id": q["id"], "objectif": q.get("objectif") or "",
            "enonce": q.get("enonce") or "", "poids": q.get("poids", 1),
            "explication": q.get("explication") or "",
            "juste": juste_par_id.get(q["id"]),
            "sans_reponse": choisi is None,
            "propositions": [
                {"texte": t, "cochee": (i == choisi), "attendue": (i == attendu)}
                for i, t in enumerate(props)],
        })
    return base


def _euros(x):
    """6000 -> « 6 000 € », 877.5 -> « 877,50 € »."""
    try:
        import suivi as _su
        x = _su.euros(x)
    except Exception:
        return str(x or "")
    entier = abs(x - round(x)) < 0.005
    t = ("{:,.0f}" if entier else "{:,.2f}").format(x)
    return t.replace(",", " ").replace(".", ",") + " €"


def session_terminee(S):
    """Vrai si le dernier jour de la session est passe (jours.terminee)."""
    try:
        import jours as _jours
        return bool(_jours.terminee(S or {}))
    except Exception:
        return False


def _factures_de(code_session, ligne):
    """Les factures et avoirs du registre au nom de cette personne, avec leur
    histoire : remplacee, rectificative, annulee par un avoir."""
    try:
        import factures as _reg
        registre = _reg.de_la_session(code_session) or []
    except Exception:
        return []
    nom = " ".join(((ligne.get("prenom") or "") + " " + (ligne.get("nom") or "")).split()).lower()
    if not nom:
        return []
    sortie = []
    for f in registre:
        client = " ".join(_reg.personne_de(f).split()).lower()
        if client != nom:
            continue
        numero = f.get("numero") or ""
        if f.get("nature") == "avoir":
            quoi, icone = "Avoir %s" % numero, "ti-receipt-refund"
            note = "annule la facture %s" % (f.get("annule") or "")
            if f.get("motif"):
                note += " — " + str(f["motif"])
        else:
            quoi, icone = "Facture %s" % numero, "ti-receipt"
            if f.get("remplacee_par"):
                note = "remplacée par %s" % f["remplacee_par"]
                if f.get("motif_remplacement"):
                    note += " — " + str(f["motif_remplacement"])
            elif f.get("avoir"):
                note = "annulée par l'avoir %s" % f["avoir"]
            elif f.get("remplace"):
                note = "remplace la facture %s" % f["remplace"]
                if f.get("personne"):
                    note += " — au nom de %s" % (f.get("client") or "")
            elif f.get("personne"):
                note = "au nom de %s" % (f.get("client") or "")
            else:
                note = ""
        sortie.append({"quoi": quoi, "quand": str(f.get("date") or "")[:10],
                       "lien": f.get("lien") or "", "note": note, "icone": icone})
    return sortie


def documents_de(code_session, S, ligne, etat=None):
    """TOUTES les pieces produites pour cette personne, dans l'ordre du parcours.

    POURQUOI CETTE FONCTION — 16/12/2026, Franck : « les recus n'apparaissent
    pas dans le dossier de preuve alors que c'est important ». Le dossier ne
    montrait que quatre pieces lues sur la ligne de suivi : convention,
    facture, attestation, certificat. Manquaient, alors que DFM les produit :
    - les RECUS de chaque versement ;
    - les factures REMPLACEES et les AVOIRS (seule la derniere facture restait) ;
    - la FEUILLE D'EMARGEMENT signee, preuve de presence ;
    - pour une session CLIENT, la convention signee par le client et sa
      facture — le dossier annoncait meme « convention manquante ».

    Chaque piece : {quoi, quand, lien, note, icone}. La fiche apprenant et le
    dossier de preuves lisent la meme liste : elles ne peuvent plus diverger.
    """
    import sessions as _s
    import suivi as _su
    S = S or {}
    client = _s.est_client(code_session)
    docs = []

    # LA CONVENTION
    if client and (S.get("convention_client_signee_lien") or "").strip():
        docs.append({"quoi": "Convention signée par le client",
                     "quand": str(S.get("convention_client_signee_le") or "")[:10],
                     "lien": S["convention_client_signee_lien"],
                     "note": str(S.get("convention_client_signataire") or ""),
                     "icone": "ti-file-check"})
    if (ligne.get("lien_pdf") or "").strip():
        docs.append({"quoi": "Convention signée", "quand": str(ligne.get("signe_le") or "")[:10],
                     "lien": ligne["lien_pdf"], "note": "", "icone": "ti-file-check"})

    # LES FACTURES, avec leur histoire
    if client and (S.get("facture_client_lien") or "").strip():
        docs.append({"quoi": "Facture au client %s" % (S.get("facture_client_numero") or ""),
                     "quand": str(S.get("facture_client_le") or "")[:10],
                     "lien": S["facture_client_lien"], "note": "une facture pour tout le groupe",
                     "icone": "ti-receipt"})
    factures = _factures_de(code_session, ligne)
    lien_facture = (ligne.get("lien_facture") or "").strip()
    if lien_facture and lien_facture not in [f["lien"] for f in factures]:
        # Une facture d'avant le registre, ou un nom ecrit autrement : elle
        # reste au dossier, sans son histoire.
        factures.insert(0, {"quoi": "Facture", "quand": str(ligne.get("facture_le") or "")[:10],
                            "lien": lien_facture, "note": "", "icone": "ti-receipt"})
    docs.extend(factures)

    # LES RECUS, un par versement
    for rang, v in enumerate(_su.versements(ligne), 1):
        if not (v.get("recu") or "").strip():
            continue
        envoye = (v.get("recu_envoye") or "").strip()
        docs.append({"quoi": "Reçu du versement %d" % rang, "quand": str(v.get("le") or "")[:10],
                     "lien": v["recu"],
                     "note": "%s · %s" % (_euros(v.get("montant")),
                                          ("envoyé le " + envoye[:10]) if envoye else "pas encore envoyé"),
                     "icone": "ti-file-dollar"})

    # LA PRESENCE
    if etat is None:
        try:
            etat = _s.etat(code_session)
        except Exception:
            etat = {}
    if (etat.get("lien_emargement_signe") or "").strip():
        docs.append({"quoi": "Feuille d'émargement signée",
                     "quand": str(etat.get("emargement_signe_le") or "")[:10],
                     "lien": etat["lien_emargement_signe"],
                     "note": "toute la session" + (" · présence pointée" if ligne.get("present") else ""),
                     "icone": "ti-writing-sign"})

    # LA FIN DE FORMATION
    if (ligne.get("lien_attestation") or "").strip():
        docs.append({"quoi": "Attestation de formation",
                     "quand": str(ligne.get("attestation_le") or "")[:10],
                     "lien": ligne["lien_attestation"],
                     "note": ("envoyée le " + str(ligne.get("attestation_envoyee_le"))[:10])
                             if ligne.get("attestation_envoyee_le") else "",
                     "icone": "ti-certificate"})
    # LE CERTIFICAT — 08/11/2026. Son lien Drive est dans l'index des documents,
    # pas sur la ligne de suivi ; DFM le sert lui-meme si la copie Drive manque.
    # Sa date est celle de sa fabrication.
    try:
        import certificat as _cert
        import documents as _docs
        import os as _os
        from datetime import datetime as _dt
        chemin = _docs.chemin(_docs.reference(code_session, "certificat", _cert.nom_fichier(ligne)))
        if chemin:
            docs.append({"quoi": "Certificat de fin de formation",
                         "quand": _dt.fromtimestamp(_os.path.getmtime(chemin)).strftime("%d/%m/%Y"),
                         "lien": _cert.lien(code_session, ligne), "note": "", "icone": "ti-award"})
    except Exception:
        pass
    return docs


# Les jalons du parcours, tels que la ligne de suivi les date. Les libelles
# sont ceux du journal scelle, ou chacun a son entree.
_JALONS = (
    ("horodateur", "Demande d'inscription reçue"),
    ("valide_le", "Demande validée"),
    ("mail1_envoye_le", "Convention envoyée à la signature"),
    ("relance_signature_le", "Relance pour la signature"),
    ("signe_le", "Convention signée"),
    ("mail2_envoye_le", "Mail de confirmation envoyé"),
    ("relance_reglement_le", "Relance pour le règlement"),
    ("facture_envoyee_le", "Facture envoyée"),
    ("rappel_le", "Rappel J-20 envoyé (informations pratiques)"),
    ("eval_init_le", "Évaluation d'entrée remplie"),
    ("eval_fin_le", "Évaluation de sortie remplie"),
    ("satisfaction_le", "Questionnaire de satisfaction rempli"),
    ("attestation_envoyee_le", "Attestation envoyée"),
    ("froid_le", "Évaluation à froid remplie"),
    ("annulation_demandee_le", "Annulation demandée"),
    ("annule_le", "Annulation validée"),
)


def _cle_date(texte):
    from datetime import datetime
    t = str(texte or "").strip()
    for fmt, n in (("%d/%m/%Y %H:%M:%S", 19), ("%d/%m/%Y %H:%M", 16), ("%d/%m/%Y", 10)):
        try:
            return datetime.strptime(t[:n], fmt)
        except ValueError:
            continue
    return None


def parcours(ligne):
    """Le parcours de la personne, date par date : ce qu'elle a recu, signe,
    rempli. Ce qui n'est pas date ne s'invente pas : il n'y figure pas."""
    import suivi as _su
    jalons = []
    for champ, quoi in _JALONS:
        valeur = str(ligne.get(champ) or "").strip()
        quand = _cle_date(valeur)
        if quand:
            jalons.append({"quoi": quoi, "le": quand})
    for rang, v in enumerate(_su.versements(ligne), 1):
        quand = _cle_date(v.get("le"))
        if quand:
            jalons.append({"quoi": "Versement %d reçu (%s%s)" % (
                rang, _euros(v.get("montant")),
                ", " + v["mode"] if v.get("mode") else ""), "le": quand})
        envoi = _cle_date(v.get("recu_envoye"))
        if envoi:
            jalons.append({"quoi": "Reçu du versement %d envoyé" % rang, "le": envoi})
    # PAR JOUR, et dans l'ordre logique au sein d'un jour : un versement saisi
    # sans heure ne doit pas passer avant la signature du matin.
    jalons.sort(key=lambda j: j["le"].date())
    return [{"quoi": j["quoi"], "quand": j["le"].strftime("%d/%m/%Y")} for j in jalons]


def dossier(code_session, mail):
    """Tout ce qui prouve le parcours d'une personne sur une session.

    Rend None si la personne n'est pas inscrite sur cette session : on ne
    fabrique pas de dossier pour quelqu'un qui n'y figure pas.
    """
    import sessions as _s
    import questionnaires as _q

    try:
        S = _s.session(code_session) or {}
    except Exception:
        return None
    if not S:
        return None
    ligne = next((l for l in _lignes(code_session)
                  if _cle(l.get("mail")) == _cle(mail)), None)
    if ligne is None:
        return None

    formation = S.get("formation") or ""
    pieces = []
    for enr in _reponses_supabase(code_session, mail):
        type_ = (enr.get("type") or "").strip()
        libelle, quoi = _INTITULES.get(type_, (type_ or "Questionnaire", "evaluation"))
        reponses = enr.get("reponses") or {}
        if isinstance(reponses, str):
            import json as _j
            try:
                reponses = _j.loads(reponses)
            except Exception:
                reponses = {}
        try:
            modele = _q.modele_session(code_session, formation, quoi)
        except Exception:
            modele = None

        piece = {"type": type_, "libelle": libelle, "quoi": quoi,
                 # LE QUESTIONNAIRE REMPLI, consultable tel quel. Un auditeur
                 # qui demande a voir les reponses d'un apprenant doit avoir un
                 # lien a ouvrir, pas un score a croire.
                 "lien": "/session/%s/questionnaire/%s/%s" % (
                     code_session, ligne.get("mail") or mail, type_),
                 # Supabase horodate en ISO. Partout ailleurs DFM affiche des
                 # dates francaises ; un dossier presente en controle ne peut
                 # pas etre le seul ecran a parler une autre langue.
                 "quand": _s.date_fr(enr.get("created_at") or ""),
                 "modele_titre": (modele or {}).get("titre") or "",
                 "score": enr.get("score"), "detail": None,
                 # Sans modele on ne sait pas ce qui a ete demande. On garde les
                 # reponses brutes plutot que de les taire : illisible vaut
                 # mieux qu'absent quand il s'agit d'une preuve.
                 "brut": None}
        if not modele:
            piece["brut"] = reponses
        elif quoi == "evaluation":
            # L'evaluation des acquis a deja son ecran detaille, concu pour etre
            # remis au praticien. On n'en refait pas une seconde version : on
            # resume et on renvoie dessus.
            resultat = None
            try:
                resultat = _q.corriger_avec(modele, reponses)
            except Exception:
                resultat = None
            if resultat:
                piece["score"] = resultat.get("score")
                piece["detail"] = {
                    "obtenu": resultat.get("obtenu"), "total": resultat.get("total"),
                    "par_objectif": resultat.get("par_objectif") or {},
                    "objectifs": modele.get("objectifs") or {},
                    "questions": len(modele.get("questions") or []),
                    "justes": len([d for d in (resultat.get("detail") or []) if d.get("juste")]),
                }
            else:
                piece["brut"] = reponses
        else:
            piece["detail"] = _piece_appreciation(modele, reponses, quoi)
        pieces.append(piece)

    a = {t: any(p["type"] == t for p in pieces) for t in ("init", "fin", "satisfaction", "froid")}

    try:
        etat = _s.etat(code_session) or {}
    except Exception:
        etat = {}
    documents = documents_de(code_session, S, dict(ligne, mail=ligne.get("mail") or mail), etat)
    annule = bool(str(ligne.get("annule_le") or "").strip())

    manques = []
    # UNE SESSION CLIENT n'a pas de convention par personne : c'est le client
    # qui signe pour le groupe. Le dossier l'annoncait « manquante » a tort.
    if _s.est_client(code_session):
        if not (S.get("convention_client_signee_lien") or "").strip():
            manques.append("Convention signée par le client")
    elif not (ligne.get("lien_pdf") or "").strip():
        manques.append("Convention signée")
    if not a["init"]:
        manques.append("Évaluation d'entrée")
    if not a["fin"]:
        manques.append("Évaluation de sortie")
    if not a["satisfaction"]:
        manques.append("Questionnaire de satisfaction")
    if not (ligne.get("lien_attestation") or "").strip():
        manques.append("Attestation")
    # LA PREUVE DE PRESENCE — 16/12/2026. Exigee des que la session est passee :
    # avant, son absence est normale.
    if (session_terminee(S) and not annule
            and not (etat.get("lien_emargement_signe") or "").strip()):
        manques.append("Feuille d'émargement signée")
    # UNE INSCRIPTION ANNULEE n'attend plus aucune piece de formation : le
    # dossier reclamait evaluations et attestation a quelqu'un qui n'est pas
    # venu. Ce qui prouve, c'est l'annulation elle-meme, et l'avoir.
    if annule:
        manques = []

    nom = ((ligne.get("prenom") or "") + " " + (ligne.get("nom") or "")).strip()
    return {
        "session": S, "code": code_session, "ligne": ligne,
        "nom": nom or ligne.get("mail") or "Sans nom",
        "mail": ligne.get("mail") or mail,
        "fonction": ligne.get("fonction") or "",
        "pieces": pieces, "documents": documents, "manques": manques,
        "parcours": parcours(ligne),
        "annule": str(ligne.get("annule_le") or "").strip()[:10],
        "accessibilite": str(ligne.get("pmr") or "").strip(),
        # Le recap detaille n'existe qu'avec une evaluation de sortie : y
        # renvoyer sans elle menerait a une page 404.
        "recap": ("/session/%s/recap/%s" % (code_session, ligne.get("mail") or mail))
                 if a["fin"] else "",
        "fige": bool(_q.fige(code_session)),
    }
