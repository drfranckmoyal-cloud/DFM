# -*- coding: utf-8 -*-
"""Les adresses de l'espace apprenants (voir espace.py pour le pourquoi).

DEUX COTES, DEUX PORTES.
  /espace/<organisme>/...   les apprenants. Hors du mot de passe de DFM (app.py,
                            _garde) : ils ont le leur, et ne voient RIEN d'autre.
  /espace-apprenants...     Franck et son equipe, derriere le mot de passe de DFM
                            comme tout le reste : deposer, ranger, inviter.

LES PAGES DES APPRENANTS NE PASSENT PAS PAR render_template. Celui-ci appelle
les « context processors » de DFM, qui comptent sessions, demandes, bilan...
pour la barre de gauche. Inutile ici, et c'est autant de donnees du bureau
calculees pour une page publique : on rend le gabarit directement.

LA SESSION DE L'APPRENANT EST RANGEE A PART du cookie : la cle « espace »
({organisme: adresse}). Elle ne pose jamais « ouvert », la seule cle que le
garde de DFM regarde. Un apprenant connecte n'ouvre donc rien du bureau.
"""
import io
import os

from flask import abort, jsonify, redirect, request, send_file, session as _session

import espace as E


def _ids_profils():
    import profil
    return [p.get("id") for p in profil.lister() if p.get("id")]


def _enseigne(organisme):
    import profil
    p = profil.charger(organisme) or {}
    return {"id": organisme,
            "marque": (p.get("marque") or p.get("organisme") or "").strip(),
            "couleur": E.couleur(p),
            "site": (p.get("site_web") or "").strip(),
            "contact": (p.get("mail_contact") or "").strip()}


def _qui(organisme):
    return ((_session.get("espace") or {}).get(organisme) or "").strip()


def _ip():
    return (request.headers.get("X-Real-IP") or request.remote_addr or "").strip()


def brancher(app):
    env = app.jinja_env

    def rendre(gabarit, organisme, statut=200, **ctx):
        ctx.setdefault("of", _enseigne(organisme))
        ctx.setdefault("racine", "/espace/%s" % organisme)
        # Le bandeau ne montre l'adresse et « Se deconnecter » qu'a une
        # personne CONNECTEE — pas a celle qui choisit son mot de passe.
        ctx.setdefault("connecte", _qui(organisme))
        reponse = app.response_class(env.get_template(gabarit).render(**ctx),
                                     status=statut, mimetype="text/html")
        # Pages personnelles : ni cache partage, ni moteur de recherche.
        reponse.headers["Cache-Control"] = "private, no-store"
        reponse.headers["X-Robots-Tag"] = "noindex, nofollow"
        return reponse

    def verifier_organisme(organisme):
        # Un espace ferme n'existe pas pour le public : meme reponse qu'un
        # organisme inconnu.
        if organisme not in _ids_profils() or not E.est_ouvert(organisme):
            abort(404)

    # ------------------------------------------------------------------ apprenants
    @app.route("/espace/<organisme>/")
    def espace_accueil(organisme):
        verifier_organisme(organisme)
        mail = _qui(organisme)
        if not mail:
            # LE COOKIE EST « SameSite=Strict » : il ne voyage pas quand on
            # arrive d'un autre site (le lien du site Smile Club, un mail lu
            # dans Gmail). Sans ce detour, un apprenant deja connecte se verrait
            # redemander son mot de passe a chaque arrivee. Une page de chez
            # nous qui se recharge elle-meme rend la navigation « de meme site ».
            if request.headers.get("Sec-Fetch-Site") == "cross-site" and not request.args.get("r"):
                return rendre("espace_relais.html", organisme, cible="?r=1")
            return rendre("espace_connexion.html", organisme, souci="", mail="")
        formations = E.formations_de(organisme, mail)
        if not formations:
            _session.get("espace", {}).pop(organisme, None)
            _session.modified = True
            return rendre("espace_connexion.html", organisme, mail=mail,
                          souci="Aucune formation n'est ouverte pour cette adresse.")
        if len(formations) == 1:
            return redirect("/espace/%s/formation/%s" % (organisme, formations[0]))
        cartes = [{"code": f, "nom": E.nom_formation(f),
                   "nombre": len(E.contenus(organisme, f))} for f in formations]
        return rendre("espace_accueil.html", organisme, mail=mail,
                      prenom=E.prenom_de(organisme, mail), formations=cartes)

    @app.route("/espace/<organisme>")
    def espace_sans_barre(organisme):
        verifier_organisme(organisme)
        return redirect("/espace/%s/" % organisme)

    @app.route("/espace/<organisme>/connexion", methods=["POST"])
    def espace_connexion(organisme):
        verifier_organisme(organisme)
        mail = E.normaliser(request.form.get("mail"))
        ip = _ip()
        if E.bloque(mail, "echec_mail") or E.bloque(ip, "echec_ip"):
            return rendre("espace_connexion.html", organisme, mail=mail, statut=429,
                          souci="Trop d'essais. Réessayez dans un quart d'heure, ou "
                                "demandez un nouveau lien ci-dessous.")
        trouve = E.authentifier(organisme, mail, request.form.get("mot_de_passe") or "")
        if not trouve:
            E.noter(mail, "echec_mail")
            E.noter(ip, "echec_ip")
            return rendre("espace_connexion.html", organisme, mail=mail, statut=401,
                          souci="Adresse ou mot de passe incorrect.")
        _session.permanent = True
        ouverts = dict(_session.get("espace") or {})
        ouverts[organisme] = trouve
        _session["espace"] = ouverts
        return redirect("/espace/%s/" % organisme)

    @app.route("/espace/<organisme>/deconnexion", methods=["POST"])
    def espace_deconnexion(organisme):
        ouverts = dict(_session.get("espace") or {})
        ouverts.pop(organisme, None)
        _session["espace"] = ouverts
        return redirect("/espace/%s/" % organisme)

    @app.route("/espace/<organisme>/lien", methods=["GET", "POST"])
    def espace_lien(organisme):
        """Premiere connexion ou mot de passe oublie : on recoit un lien.

        LA MEME REPONSE QUE L'ADRESSE SOIT CONNUE OU NON. Dire « cette adresse
        n'est inscrite nulle part » apprendrait a n'importe qui la liste des
        apprenants."""
        verifier_organisme(organisme)
        if request.method == "GET":
            return rendre("espace_lien.html", organisme, envoye=False, mail="", souci="")
        mail = E.normaliser(request.form.get("mail"))
        if not E.adresse_valable(mail):
            return rendre("espace_lien.html", organisme, envoye=False, mail=mail,
                          souci="Cette adresse e-mail n'est pas complète.")
        if not E.bloque(mail, "lien") and not E.bloque(_ip(), "echec_ip"):
            E.noter(mail, "lien")
            if E.formations_de(organisme, mail):
                deja = E.compte(organisme, mail) or {}
                try:
                    E.envoyer_lien(organisme, mail, invitation=not deja.get("empreinte"))
                except Exception as e:
                    print("  Espace apprenants : lien non envoye a %s (%s)" % (mail, str(e)[:120]))
            else:
                E.noter(_ip(), "echec_ip")
        return rendre("espace_lien.html", organisme, envoye=True, mail=mail, souci="")

    @app.route("/espace/<organisme>/mot-de-passe", methods=["GET", "POST"])
    def espace_mot_de_passe(organisme):
        verifier_organisme(organisme)
        jeton = (request.values.get("jeton") or "").strip()
        compte = E.lire_lien(organisme, jeton)
        if request.method == "GET":
            if not compte:
                return rendre("espace_lien.html", organisme, envoye=False, mail="",
                              souci="Ce lien n'est plus valable (il a déjà servi, ou il a "
                                    "expiré). Demandez-en un nouveau.")
            return rendre("espace_mot_de_passe.html", organisme, jeton=jeton,
                          mail=compte["mail"], souci="")
        mdp = request.form.get("mot_de_passe") or ""
        if mdp != (request.form.get("confirmation") or ""):
            return rendre("espace_mot_de_passe.html", organisme, jeton=jeton,
                          mail=(compte or {}).get("mail", ""),
                          souci="Les deux mots de passe ne sont pas identiques.")
        ok, souci, mail = E.choisir_mot_de_passe(organisme, jeton, mdp)
        if not ok:
            if not mail:
                return rendre("espace_lien.html", organisme, envoye=False, mail="", souci=souci)
            return rendre("espace_mot_de_passe.html", organisme, jeton=jeton, mail=mail, souci=souci)
        _session.permanent = True
        ouverts = dict(_session.get("espace") or {})
        ouverts[organisme] = mail
        _session["espace"] = ouverts
        return redirect("/espace/%s/" % organisme)

    @app.route("/espace/<organisme>/formation/<formation>")
    def espace_formation(organisme, formation):
        verifier_organisme(organisme)
        mail = _qui(organisme)
        if not mail:
            return redirect("/espace/%s/" % organisme)
        ouvertes = E.formations_de(organisme, mail)
        if formation not in ouvertes:
            abort(404)
        elements = []
        for c in E.contenus(organisme, formation):
            if c["genre"] == "video":
                c["youtube"] = E.identifiant_youtube(c["adresse"])
            elements.append(c)
        return rendre("espace_formation.html", organisme, mail=mail,
                      prenom=E.prenom_de(organisme, mail), formation=formation,
                      nom=E.nom_formation(formation), contenus=elements,
                      plusieurs=len(ouvertes) > 1)

    @app.route("/espace/<organisme>/document/<int:ident>")
    def espace_document(organisme, ident):
        verifier_organisme(organisme)
        mail = _qui(organisme)
        c = E.contenu(organisme, ident)
        if not mail or not c or c["genre"] != "pdf" or c["formation"] not in E.formations_de(organisme, mail):
            abort(404)
        chemin = E.chemin_fichier(c)
        if not chemin or not os.path.exists(chemin):
            abort(404)
        reponse = send_file(chemin, mimetype="application/pdf", as_attachment=True,
                            download_name=E._nom_de_fichier(c["titre"]) + ".pdf", max_age=0)
        reponse.headers["Cache-Control"] = "private, no-store"
        return reponse

    @app.route("/espace/<organisme>/logo.png")
    def espace_logo(organisme):
        verifier_organisme(organisme)
        import profil
        donnees = None
        try:
            donnees = profil.logo(organisme)
        except Exception:
            pass
        if not donnees:
            abort(404)
        return send_file(io.BytesIO(donnees), mimetype="image/png", max_age=86400)

    # ------------------------------------------------------------------ le bureau
    def _org_actif():
        import profil
        return (profil.actif() or "").strip()

    def _formations_de_l_organisme(organisme):
        import sessions
        vues = []
        for code, s in sessions.SESSIONS.items():
            f = (s or {}).get("formation") or ""
            if sessions.organisme_de(code) == organisme and f and f not in vues:
                vues.append(f)
        return vues

    def _journal(quoi, detail=""):
        try:
            import journal
            journal.ecrire(quoi, "", detail)
        except Exception:
            pass

    @app.route("/espace-apprenants")
    def espace_gestion():
        from flask import render_template
        organisme = _org_actif()
        formations = []
        for f in _formations_de_l_organisme(organisme):
            elements = E.contenus(organisme, f)
            for c in elements:
                if c["genre"] == "video":
                    c["youtube"] = E.identifiant_youtube(c["adresse"])
            formations.append({"code": f, "nom": E.nom_formation(f), "contenus": elements,
                               "etat": E.etat_formation(organisme, f)})
        return render_template("espace_gestion.html", formations=formations,
                               ouvert=E.est_ouvert(organisme),
                               genres=E.GENRES, adresse=E.adresse_publique(organisme),
                               a_inviter=len(E.a_inviter(organisme)))

    @app.route("/espace-apprenants/ajouter", methods=["POST"])
    def espace_ajouter():
        organisme = _org_actif()
        f = request.form
        fichier = request.files.get("fichier")
        donnees = fichier.read() if fichier else None
        ok, message = E.ajouter(organisme, f.get("formation") or "", f.get("genre") or "",
                                f.get("titre") or "", f.get("description") or "",
                                f.get("adresse") or "", donnees)
        if ok:
            _journal("Espace apprenants : contenu ajouté",
                     "%s — %s « %s »" % (E.nom_formation(f.get("formation") or ""),
                                         E.GENRES.get(f.get("genre") or "", ""), (f.get("titre") or "").strip()))
        return jsonify({"ok": ok, "message": message})

    @app.route("/espace-apprenants/<int:ident>/modifier", methods=["POST"])
    def espace_modifier(ident):
        ok, message = E.modifier(_org_actif(), ident, request.form.get("titre"),
                                 request.form.get("description"))
        return jsonify({"ok": ok, "message": message})

    @app.route("/espace-apprenants/<int:ident>/deplacer", methods=["POST"])
    def espace_deplacer(ident):
        ok, message = E.deplacer(_org_actif(), ident, int(request.form.get("sens") or 1))
        return jsonify({"ok": ok, "message": message})

    @app.route("/espace-apprenants/<int:ident>/retirer", methods=["POST"])
    def espace_retirer(ident):
        organisme = _org_actif()
        c = E.contenu(organisme, ident) or {}
        ok, message = E.retirer(organisme, ident)
        if ok:
            _journal("Espace apprenants : contenu retiré",
                     "%s — « %s »" % (E.nom_formation(c.get("formation") or ""), c.get("titre") or ""))
        return jsonify({"ok": ok, "message": message})

    @app.route("/espace-apprenants/ouvrir", methods=["POST"])
    def espace_ouvrir():
        organisme = _org_actif()
        ouvert = request.form.get("ouvert") == "1"
        E.ouvrir(organisme, ouvert)
        _journal("Espace apprenants : %s" % ("ouvert aux apprenants" if ouvert else "fermé aux apprenants"))
        return jsonify({"ok": True, "message": "Espace ouvert." if ouvert else "Espace fermé."})

    @app.route("/espace-apprenants/inviter", methods=["POST"])
    def espace_inviter():
        organisme = _org_actif()
        if not E.est_ouvert(organisme):
            return jsonify({"ok": False, "message": "L'espace est fermé : aucun identifiant n'est envoyé."})
        envoyes, echecs = E.inviter_tous(organisme)
        if envoyes:
            _journal("Espace apprenants : identifiants envoyés", "%d apprenant(s)" % envoyes)
        message = "%d invitation(s) envoyée(s)." % envoyes
        if echecs:
            message += " %d n'ont pas pu partir : %s" % (
                len(echecs), ", ".join(m for m, _r in echecs[:5]))
        return jsonify({"ok": not echecs, "message": message})
