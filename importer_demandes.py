"""Reprend dans le suivi les demandes recues par le formulaire public.

    python3 importer_demandes.py [<code_session>]

Sans argument : toutes les sessions. C'est le pendant de
importer_inscriptions.py, qui va chercher les reponses d'un formulaire Google ;
celui-ci lit la table remplie par notre propre page.

LES DEUX PEUVENT COEXISTER. Une session alimentee par l'ancien formulaire
continue de l'etre ; une session publiee sur la nouvelle page passe par ici.
Rien n'oblige a tout basculer le meme jour.

CE QUI EST REPRIS DE L'IMPORT GOOGLE, MOT POUR MOT : la regle de capacite, le
passage en file d'attente quand la session est pleine ou cloturee, le sort des
demandes de rappel. Deux imports qui jugeraient differemment finiraient par
produire deux comportements sur la meme question.

IDEMPOTENT. Chaque demande reprise est marquee « importee_le » DANS SUPABASE,
avant meme d'ecrire la suite : une interruption ne peut pas la faire reprendre
deux fois, et deux lignes de suivi pour une personne produiraient deux
conventions.
"""
import sys
from datetime import datetime

import inscription as I
import codes_promo as _promo
import contacts as _contacts
import facturation as _fact
import invitations as _inv
import journal
import sessions as _s
import suivi

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
CODE = ARGS[0] if ARGS else None

# CE QUI N'A PAS PU ETRE ECRIT. Un echec d'ecriture s'affichait a l'ecran mais
# le script sortait quand meme par zero : l'etape apparaissait EN VERT dans le
# traitement, alors qu'une inscription n'avait pas ete creee. C'est ainsi que
# le defaut du 17/10 a vecu un jour — seul le controle, juste apres, l'a dit.
# Une etape qui n'a pas fait son travail doit le declarer.
ECHECS = []

# Les champs du formulaire, et leur colonne dans le suivi. Nommes plutot que
# recopies par position : une question deplacee ne doit rien decaler.
CHAMPS = ("nom", "prenom", "mail", "telephone", "ville", "demande", "connu_par",
          "dejeuner", "restrictions", "image", "pmr", "fonction")


def _horodateur(brut):
    """L'horodatage de Supabase, dans la forme du suivi.

    Supabase rend de l'ISO (« 2026-08-18T07:50:42.546896+00:00 ») ; le suivi
    attend « 18/08/2026 09:50:42 ». Cette valeur SERT DE MARQUE D'UNICITE dans
    l'onglet : mal formee, elle ferait reimporter la personne au passage suivant.
    """
    s = str(brut or "").strip()
    if not s:
        return datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo:
            d = d.astimezone()
        return d.strftime("%d/%m/%Y %H:%M:%S")
    except Exception:
        return s[:19]


def _quand(texte):
    """« 08/11/2026 20:00 », avec ou sans secondes, ou un jour seul : datetime, ou None."""
    s = str(texte or "").strip()
    for forme, n in (("%d/%m/%Y %H:%M:%S", 19), ("%d/%m/%Y %H:%M", 16), ("%d/%m/%Y", 10)):
        try:
            return datetime.strptime(s[:n], forme)
        except ValueError:
            continue
    return None


def _renvoi_apres_annulation(existante, d):
    """Vrai si cette demande est arrivee APRES l'annulation de la ligne.

    La date compte : une demande plus ancienne que l'annulation est celle qui
    a cree la ligne, revenue parce que sa marque s'est perdue.
    """
    borne = _quand(existante.get("annule_le") or existante.get("annulation_demandee_le"))
    if not borne:
        return False
    arrivee = _quand(_horodateur(d.get("horodateur")))
    return bool(arrivee and arrivee > borne)


def _signaler_renvoi(code, S, existante, d, qui, annulee):
    """Dit a Franck qu'une personne deja connue a renvoye le formulaire.

    Rend vrai si la trace est posee (journal ou mail) : la demande peut alors
    etre marquee reprise sans se perdre. Sinon elle reviendra au passage suivant.
    """
    mail = (d.get("mail") or "").strip().lower()
    saisi = _promo.normaliser(d.get("code_promo"))
    titre = S.get("titre_complet") or S.get("nom_formation") or code
    arrivee = _horodateur(d.get("horodateur"))[:16]
    demande = (d.get("demande") or "").strip()
    if annulee:
        borne = existante.get("annule_le") or existante.get("annulation_demandee_le") or ""
        etat = ("annulée le " if existante.get("annule_le")
                else "en demande d'annulation depuis le ") + borne[:10]
        motif = (existante.get("motif_annulation") or "").strip()
        type_journal = "Nouvelle demande après annulation"
        objet = "DFM : %s a renvoyé une demande pour %s" % (qui, titre)
        paragraphes = [
            "<b>%s</b> (%s) a renvoyé le formulaire d'inscription pour <b>%s</b> (%s), le %s."
            % (qui, mail, titre, S.get("date_texte") or "", arrivee),
            "Sa ligne était %s%s. DFM ne l'a pas réintégrée de lui-même : c'est à vous de décider."
            % (etat, (" — motif : " + motif) if motif else ""),
            "Sa demande : « %s »%s." % (demande, (" — code promo saisi : <b>%s</b>" % saisi) if saisi else ""),
        ]
        quoi = ("Pour l'accepter, ouvrez la session dans DFM et cliquez sur « Réintégrer » sur sa ligne."
                + (" Le code promo n'est pas appliqué automatiquement, et la convention déjà "
                   "envoyée reste à l'ancien prix : le montant et la convention sont à refaire." if saisi else ""))
    else:
        type_journal = "Formulaire renvoyé avec un code promo"
        objet = "DFM : %s a renvoyé le formulaire avec le code %s" % (qui, saisi)
        paragraphes = [
            "<b>%s</b> (%s), déjà inscrit(e) sur <b>%s</b>, a renvoyé le formulaire le %s avec le code "
            "promo <b>%s</b>." % (qui, mail, titre, arrivee, saisi),
            "Ce code n'est pas appliqué automatiquement : sa ligne garde son montant (%s €)."
            % (existante.get("montant_du") or S.get("tarif") or "?"),
        ]
        quoi = "Si vous lui accordez la remise, le montant et la convention sont à refaire."
    detail = demande + ((" — code promo " + saisi) if saisi else "")
    print("   ! %-28s %s" % (qui, type_journal.upper()))
    trace = False
    try:
        journal.ecrire(type_journal, qui, detail, "", code)
        trace = True
    except Exception:
        pass
    try:
        import alerte
        vers = alerte.prevenir(
            "renvoi-%s-%s" % (code, mail), objet, paragraphes,
            organisme=_s.organisme_de(code) or "mon-organisme", heures=24 * 30,
            quoi_faire=quoi,
            pied="Message automatique de DFM, envoyé quand une personne déjà connue "
                 "renvoie le formulaire d'inscription.")
        trace = trace or bool(vers)
    except Exception:
        pass
    return trace


def _payeur_saisi(d):
    """La societe donnee au formulaire, propre — ou None si la facture est a son nom.

    CE QUI NE VA PAS N'ARRETE PAS L'INSCRIPTION : le formulaire a deja controle.
    Un numero illisible est laisse de cote, le nom et l'adresse sont gardes.
    """
    if not (d.get("fact_nom") or "").strip():
        return None
    siret = d.get("fact_siret") or ""
    v, _souci = _fact.verifier(d.get("fact_nom"), d.get("fact_adresse") or "—",
                               siret if _fact.numero_valide(siret) else "", d.get("fact_signataire"))
    if v and v["fact_adresse"] == "—":
        v["fact_adresse"] = ""
    return v


def _payeur_au_renvoi(code, S, existante, d, qui):
    """Une personne DEJA INSCRITE renvoie le formulaire en donnant sa societe.

    La ligne est completee si elle ne porte encore aucun payeur. Une facture deja
    emise, elle, ne se corrige pas toute seule — un numero ne se rend pas : on
    previent, et le bouton de sa fiche fait la rectificative.
    """
    v = _payeur_saisi(d)
    if not v or (existante.get("fact_nom") or "").strip() or existante.get("invite_le"):
        return
    _fact.poser(existante, v, code, "donné en renvoyant le formulaire")
    print("   . %-28s facturation au nom de %s" % (qui, v["fact_nom"]))
    if not (existante.get("facture_le") or "").strip():
        return
    try:
        import alerte
        alerte.prevenir(
            "facturation-%s-%s" % (code, (d.get("mail") or "").strip().lower()),
            "DFM : %s demande sa facture au nom de %s" % (qui, v["fact_nom"]),
            ["<b>%s</b>, déjà inscrit(e) sur <b>%s</b>, a renvoyé le formulaire en demandant une facture "
             "au nom de <b>%s</b>." % (qui, S.get("titre_complet") or code, v["fact_nom"]),
             "Sa facture est déjà émise : DFM ne la refait pas de lui-même."],
            organisme=_s.organisme_de(code) or "mon-organisme", heures=24 * 30,
            quoi_faire="Pour la refaire, ouvrez sa fiche dans DFM, rubrique « Facturation ».")
    except Exception:
        pass


def _capacite(code):
    """(occupees, maxi, complete) — la meme regle que l'import Google."""
    try:
        lignes = suivi.lire_lignes_de(code)
    except Exception:
        return 0, 0, False
    occupees = len([l for l in lignes
                    if "recontact" not in (l["demande"] or "").lower()
                    and not l["annule_le"] and not l["annulation_demandee_le"]
                    and suivi.calculer_statut(l) not in suivi.PAS_ENCORE_INSCRIT])
    maxi = int(_s.session(code).get("places_max") or 0)
    return occupees, maxi, (maxi > 0 and occupees >= maxi)


# Ce que le code promo a donne pour chaque ligne en cours de creation, le
# temps de l'ecrire au journal une fois la ligne relue. Garde a part plutot que
# dans le tuple : un sixieme element se deballe a trois endroits, et le
# 17/10/2026 un cinquieme oublie a l'un d'eux a laisse une inscrite sans fiche.
_PROMOS = {}


def traiter(code, demandes):
    """Reprend les demandes d'UNE session. Rend le nombre de lignes creees."""
    S = _s.session(code)
    _PROMOS.clear()
    print("\n-> Session : %s (%s)" % (S.get("nom_formation") or "?", code))

    # LES DEJA-CONNUS PROTEGENT CONTRE UNE MARQUE PERDUE. « importee_le » est
    # la garde principale ; celle-ci rattrape le cas ou elle n'aurait pas ete
    # ecrite — reseau coupe entre l'ecriture du suivi et le marquage.
    try:
        connus = {(l.get("mail") or "").strip().lower(): l
                  for l in suivi.lire_lignes_de(code) if l.get("mail")}
    except Exception as e:
        print("   Suivi illisible : %s" % str(e)[:120])
        print("   Rien n'est repris pour cette session.")
        return 0

    occupees, maxi, complete = _capacite(code)
    etat = _s.etat(code)
    cloturee = (etat.get("statut_session") or "ouverte") == "cloturee"
    en_attente = complete or cloturee
    print("   Capacite : %s/%s%s" % (occupees, maxi, "  COMPLET" if complete else ""))
    if en_attente:
        motif = "session cloturee" if cloturee else "capacite atteinte"
        print("   %s : les confirmations partent en file d'attente." % motif.upper())

    quand = datetime.now().strftime("%d/%m/%Y %H:%M")
    a_creer, reprises, ignorees = [], [], 0
    _validation_manuelle = bool(
        (_s.FORMATIONS.get(S.get("formation") or "") or {}).get("validation_manuelle"))
    for d in demandes:
        mail = (d.get("mail") or "").strip().lower()
        qui = ((d.get("prenom") or "") + " " + (d.get("nom") or "")).strip() or mail
        if mail and mail in connus and _renvoi_apres_annulation(connus[mail], d):
            # UNE PERSONNE ANNULEE QUI RENVOIE LE FORMULAIRE — 28/11/2026.
            #
            # Elle tombait dans le cas « deja dans le suivi » juste en dessous :
            # marquee reprise, sa ligne laissee annulee, et personne ne le
            # savait. Franck a cherche ainsi la nouvelle demande d'Emilie
            # FREZOULS, annulee le 08/11 sur la Masterclass de fevrier.
            #
            # ON NE LA REINTEGRE PAS SEULE : une annulation peut avoir ses
            # raisons, et la reintegration fait repartir des envois. On le dit,
            # au journal et par mail ; le bouton « Reintegrer » fait le reste.
            if _signaler_renvoi(code, S, connus[mail], d, qui, annulee=True):
                ignorees += 1
                try:
                    I.marquer_importee(d["id"])
                except Exception:
                    pass
            continue
        if mail and mail in connus:
            # Deja dans le suivi : la marque a du se perdre. On la repose sans
            # rien recreer, plutot que de laisser la demande revenir sans fin.
            #
            # OU BIEN L'ORGANISME L'A INSCRITE LUI-MEME AVANT QU'ELLE NE REPONDE —
            # 01/11/2026. Ses reponses completent alors ce qui est vide : sans
            # cela, ses restrictions de repas et son droit a l'image se perdaient
            # sans un mot. Le nom et le prix deja arretes ne bougent pas.
            existante = connus[mail]
            a_completer = {c: d[c] for c in CHAMPS
                           if c not in ("nom", "prenom", "mail", "demande")
                           and d.get(c) and not existante.get(c)}
            if a_completer:
                try:
                    suivi.ecrire_plusieurs(existante["_numero"], a_completer, code)
                    print("   . %-28s reponses reportees sur sa ligne" % qui)
                except Exception as e:
                    # Non marquee : le prochain passage reessaiera.
                    print("   ! %-28s reponses non reportees (%s)" % (qui, str(e)[:60]))
                    continue
            # UN CODE PROMO SAISI AU RENVOI ne s'applique pas tout seul : la
            # convention de cette personne est peut-etre deja partie a l'ancien
            # prix. On le signale plutot que de le perdre sans un mot.
            try:
                _payeur_au_renvoi(code, S, existante, d, qui)
            except Exception as e:
                print("   ! %-28s facturation non reportee (%s)" % (qui, str(e)[:60]))
                continue
            saisi = _promo.normaliser(d.get("code_promo"))
            if (saisi and saisi != _promo.normaliser(existante.get("code_promo"))
                    and not existante.get("invite_le")):
                _signaler_renvoi(code, S, existante, d, qui, annulee=False)
            print("   . %-28s deja dans le suivi, marquee sans doublon" % qui)
            ignorees += 1
            try:
                I.marquer_importee(d["id"])
            except Exception:
                pass
            continue
        ligne = {c: (d.get(c) or "") for c in CHAMPS}
        # LA SOCIETE QUI PAIE, si elle en a donne une au formulaire — 25/12/2026.
        ligne.update(_payeur_saisi(d) or {})
        ligne["horodateur"] = _horodateur(d.get("horodateur"))
        ligne["date_formation"] = S.get("date_texte") or ""
        ligne["montant_du"] = str(S.get("tarif") or "")
        # LA FONCTION SE POSE A L'ENTREE, pas a chaque impression — 24/10/2026.
        # Le formulaire en service pose la question ; si une reponse manque, la
        # regle de Franck veut « Chirurgien-dentiste ». On l'ECRIT sur la ligne
        # plutot que de la deduire plus tard : elle se voit a l'ecran, et elle
        # se corrige d'un clic sur la fiche de l'apprenant si elle est fausse.
        ligne["fonction"] = _contacts.fonction_ou_defaut(ligne.get("fonction"))
        # UNE DEMANDE, ET PAS ENCORE UNE INSCRIPTION — 24/10/2026. Quand la
        # formation exige une validation une par une, la ligne nait marquee
        # « a valider » : elle apparait a l'ecran, elle recoit son accuse de
        # reception, mais AUCUN mail de convention ne part et elle n'occupe pas
        # de place. C'est la marque posee ICI, et non un reglage relu ailleurs,
        # qui fait le statut : une ligne ecrite avant ce jour ne la porte pas.
        if _validation_manuelle:
            ligne["a_valider_le"] = quand
        # CETTE INSCRIPTION REPOND-ELLE A UNE INVITATION ? — 17/10/2026.
        #
        # Franck invite quelqu'un sur sa seule adresse ; la personne remplit le
        # formulaire ordinaire. C'est ICI que les deux se rejoignent : la ligne
        # nait deja marquee « invitee » et sans somme a payer, donc elle ne
        # passe jamais par un etat ou on lui reclamerait quoi que ce soit.
        #
        # LE REGISTRE EST DANS DFM, PAS DANS LE LIEN : un invite ne peut pas
        # s'auto-declarer en bricolant l'adresse du formulaire. Voir
        # invitations.py.
        invitation = None
        try:
            invitation = _inv.pour(code, mail) if mail else None
        except Exception as e:
            print("   ! registre des invitations illisible (%s)" % str(e)[:60])
        if invitation:
            ligne["invite_le"] = invitation.get("le") or quand
            ligne["montant_du"] = "0"
        # LE CODE PROMO ARRETE LE PRIX ICI — 08/11/2026. Le formulaire l'a juge
        # au moment de l'envoi ; DFM le rejuge sur SON registre, au jour de la
        # demande et non au jour de l'import, puis ecrit le prix qui en
        # resulte. Un invite ne doit rien : un code n'a rien a lui retirer.
        promo = ""
        saisi = _promo.normaliser(d.get("code_promo"))
        if saisi and not invitation:
            try:
                ok, promo = _promo.appliquer(ligne, S, code, saisi, le=ligne["horodateur"])
            except Exception as e:
                ok, promo = False, "registre illisible (%s)" % str(e)[:50]
            if not ok:
                # Le formulaire l'avait accepte : un refus ici veut dire que les
                # deux registres divergent. Cela merite un signalement, pas un
                # silence — la personne a vu un prix reduit avant d'envoyer.
                print("   ! %-28s code %s non applique : %s" % (qui, saisi, promo))
                ECHECS.append("%s : %s — code promo %s non applique (%s)" % (code, qui, saisi, promo))
                promo = "refus:" + saisi + " — " + promo
        rappel = "recontact" in (ligne["demande"] or "").lower()
        a_creer.append((d, ligne, qui, rappel, invitation))
        if promo and not promo.startswith("refus:"):
            print("   . %-28s code promo %s" % (qui, promo))
        _PROMOS[id(ligne)] = promo
        if invitation:
            marque = "INVITE\u00b7E — rien a regler"
        elif _validation_manuelle:
            marque = "DEMANDE — a valider a la main"
        else:
            marque = "à recontacter" if rappel else ("file d'attente" if en_attente else "inscrit")
        if _fact.payeur(ligne):
            marque += " — facture au nom de " + ligne["fact_nom"]
        print("   . %-28s %s" % (qui, marque))

    if not a_creer:
        if ignorees:
            print("   %d demande(s) deja connue(s), rien de neuf." % ignorees)
        else:
            print("   Rien a reprendre.")
        return 0

    try:
        # LES CINQ ELEMENTS, PAS QUATRE. Le 17/10/2026, l'invitation a ete
        # ajoutee au tuple et CE deballage-ci a ete oublie : il est ecrit dans
        # une liste en comprehension, que la relecture n'a pas vue. Resultat,
        # « too many values to unpack » a chaque import, et Talia GUEZ est
        # restee un jour sans fiche. Les garde-fous du 13/10 ont tenu — elle
        # n'a pas ete marquee reprise, et le controle l'a nommee — mais le
        # defaut etait la.
        numeros = suivi.ajouter_plusieurs([l for _d, l, _q, _r, _i in a_creer], code)
    except Exception as e:
        print("   ECHEC de l'ecriture dans le suivi : %s" % str(e)[:160])
        print("   AUCUNE demande n'est marquee : le prochain passage reprendra tout.")
        ECHECS.append("%s : %d demande(s) non ecrite(s) — %s"
                      % (code, len(a_creer), str(e)[:90]))
        return 0

    # ON RELIT AVANT DE MARQUER — 13/10/2026. Quatre demandes du 09/10 ont ete
    # marquees « importees » sans que leur ligne existe nulle part : elles ont
    # disparu des deux cotes a la fois, et personne ne l'a vu pendant cinq
    # jours. Les sauvegardes l'ont date au jour pres, mais aucune n'a pu les
    # rendre — elles n'y ont jamais ete.
    #
    # La marque dit « cette demande est reprise ». Elle ne doit donc se poser
    # que sur ce qu'on RETROUVE dans le suivi, pas sur ce qu'on croit y avoir
    # ecrit. Une demande qu'on ne relit pas n'est pas marquee : elle revient au
    # passage suivant. Un rate redevient un retard d'une demi-journee, il ne
    # peut plus etre une perte silencieuse.
    try:
        relus = {(l.get("mail") or "").strip().lower()
                 for l in suivi.lire_lignes_de(code) if l.get("mail")}
    except Exception as e:
        print("   RELECTURE IMPOSSIBLE (%s)." % str(e)[:70])
        print("   AUCUNE demande n'est marquee : le prochain passage reprendra tout.")
        ECHECS.append("%s : suivi illisible apres ecriture — %s" % (code, str(e)[:90]))
        return 0

    perdues = set()
    for (d, ligne, qui, rappel, invitation), numero in zip(a_creer, numeros):
        courriel = (ligne.get("mail") or "").strip().lower()
        if courriel and courriel not in relus:
            perdues.add(d.get("id"))
            ECHECS.append("%s : %s ecrit mais introuvable a la relecture" % (code, qui))
            print("   PERDUE : %s a ete ecrit mais ne se relit pas." % qui)
            print("            Elle n'est pas marquee — le prochain passage la reprendra.")
            continue
        # LA MARQUE D'ABORD. Si le journal ou la file d'attente echouent ensuite,
        # la ligne de suivi existe deja : la reprendre creerait un doublon.
        try:
            I.marquer_importee(d["id"])
        except Exception as e:
            print("   ATTENTION : %s repris mais non marque (%s)." % (qui, str(e)[:70]))
            print("   Verifiez le suivi avant le prochain passage.")
        try:
            if rappel:
                journal.ecrire("Demande de rappel reçue", qui, "à recontacter", "", code)
            elif en_attente:
                journal.ecrire("Place en file d'attente", qui,
                               "session cloturee" if cloturee else "capacite atteinte", "", code)
            else:
                journal.ecrire("Nouvelle inscription", qui, d.get("mail") or "", "", code)
        except Exception:
            pass
        promo = _PROMOS.pop(id(ligne), "")
        if promo:
            try:
                if promo.startswith("refus:"):
                    journal.ecrire("Code promo refusé", qui, promo[len("refus:"):], "", code)
                else:
                    journal.ecrire("Code promo appliqué", qui, promo, "", code)
            except Exception:
                pass
        # L'INVITATION SE CONSOMME. Sans cela, la meme adresse reinscrite plus
        # tard sur une autre session heriterait d'une gratuite qui n'etait pas
        # pour elle. Elle reste au registre, datee : c'est la trace de qui a
        # ete invite, par qui, et quand.
        if invitation:
            try:
                _inv.consommer(code, courriel, numero)
                journal.ecrire("Apprenant invité", qui,
                               "invité·e le %s, inscription reprise" % str(invitation.get("le") or "")[:10],
                               "", code)
            except Exception as e:
                print("   ATTENTION : %s est invite mais le registre n'a pas suivi (%s)."
                      % (qui, str(e)[:60]))

    # LA FILE D'ATTENTE NE CONCERNE QUE LES CONFIRMATIONS. Une demande de
    # rappel n'attend pas une place : elle attend un appel.
    if en_attente:
        for (d, ligne, qui, rappel, invitation), numero in zip(a_creer, numeros):
            if rappel or d.get("id") in perdues:
                continue
            # UN INVITE N'ATTEND PAS SA PLACE : on l'a invite, il l'a. La file
            # d'attente protege la capacite contre les inscriptions du public,
            # pas contre les invites de l'organisme — qui a vu l'avertissement
            # de depassement au moment ou il envoyait l'invitation.
            if invitation:
                print("   %s : invite\u00b7e, donc pas de file d'attente." % qui)
                continue
            try:
                suivi.ecrire(numero, "file_attente_le", quand, code)
            except Exception as e:
                print("   %s : file d'attente non posee (%s)" % (qui, str(e)[:60]))

    try:
        suivi.rafraichir_statuts(code)
    except Exception:
        pass

    if perdues:
        print("   -> %d ligne(s) creee(s), %d NON RETROUVEE(S) et donc non marquee(s)."
              % (len(a_creer) - len(perdues), len(perdues)))
    else:
        print("   -> %d ligne(s) creee(s)." % len(a_creer))
    return len(a_creer) - len(perdues)


def main():
    if CODE and CODE not in _s.SESSIONS:
        print("-> Session inconnue : %s" % CODE)
        raise SystemExit(1)

    demandes = I.en_attente()
    if CODE:
        demandes = [d for d in demandes if d.get("code_session") == CODE]
    if not demandes:
        print("-> Aucune demande a reprendre.")
        raise SystemExit(0)

    # ON REGROUPE PAR SESSION : la capacite, la cloture et la file d'attente se
    # jugent session par session, jamais demande par demande.
    par_session = {}
    orphelines = []
    for d in demandes:
        c = d.get("code_session") or ""
        if c in _s.SESSIONS:
            par_session.setdefault(c, []).append(d)
        else:
            orphelines.append(d)

    print("-> %d demande(s) en attente, sur %d session(s)."
          % (len(demandes), len(par_session)))
    total = 0
    for c in sorted(par_session):
        total += traiter(c, par_session[c])

    if orphelines:
        # ON NE LES MARQUE PAS. Une session supprimee apres une inscription
        # laisse quelqu'un qui a rempli le formulaire et attend une reponse ;
        # l'effacer en silence serait le pire des traitements.
        print("\n-> ATTENTION : %d demande(s) visent une session inconnue de DFM."
              % len(orphelines))
        for d in orphelines[:6]:
            print("   . %s %s — session « %s »"
                  % (d.get("prenom") or "", d.get("nom") or "", d.get("code_session")))
        print("   Elles restent en attente : a traiter a la main.")

    print("\n-> Termine : %d inscription(s) reprise(s)." % total)
    if ECHECS:
        print()
        print("-> %d ECHEC(S) : des demandes recues n'ont PAS de fiche." % len(ECHECS))
        for x in ECHECS:
            print("   . %s" % x)
        print("   Ce sont de vraies personnes qui attendent une convention.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
