"""Au nom de qui etablir la convention et la facture — 25/12/2026.

LE CAS. Un praticien s'inscrit, mais c'est sa SELARL — ou le cabinet qui
l'emploie — qui paie. Jusqu'ici il l'ecrivait apres coup, sa facture deja
emise : il fallait l'annuler et la refaire sous un nouveau numero. Le
formulaire pose desormais la question, et la fiche de l'apprenant permet d'y
revenir.

CINQ COLONNES DU SUIVI, vides pour tous ceux qui paient eux-memes :

    fact_nom          la societe ou le cabinet. VIDE = facture a son nom.
    fact_adresse      son adresse
    fact_siret        SIRET (14 chiffres) ou SIREN (9) ; facultatif
    fact_signataire   qui signe pour elle ; vide = la personne inscrite
    fact_convention   le payeur ECRIT SUR LA CONVENTION, quand il a change
                      apres l'envoi de celle-ci (voir pour_convention)

LA PERSONNE FORMEE NE CHANGE JAMAIS : attestation, certificat, emargement et
questionnaires restent a son nom. Seuls la convention, la facture et le recu
regardent ce module.
"""
import json
import re

CHAMPS = ("fact_nom", "fact_adresse", "fact_siret", "fact_signataire")
LONGUEURS = {"fact_nom": 160, "fact_adresse": 240, "fact_siret": 20, "fact_signataire": 120}

ANNUAIRE = "https://recherche-entreprises.api.gouv.fr/search?per_page=1&q="


def _propre(v, maxi=240):
    return " ".join(str(v or "").split())[:maxi]


def chiffres(x):
    return "".join(c for c in str(x or "") if c.isdigit())


def _luhn(n):
    somme = 0
    for rang, c in enumerate(reversed(n)):
        v = int(c) * (2 if rang % 2 else 1)
        somme += v - 9 if v > 9 else v
    return somme % 10 == 0


def numero_valide(x):
    """Vrai pour un SIRET ou un SIREN dont la cle de controle tombe juste.

    La Poste (356000000) a sa propre regle pour ses etablissements : la somme
    des chiffres est un multiple de cinq.
    """
    n = chiffres(x)
    if len(n) not in (9, 14):
        return False
    if len(n) == 14 and n.startswith("356000000"):
        return sum(int(c) for c in n) % 5 == 0 or _luhn(n)
    return _luhn(n)


def numero_ecrit(x):
    """« 12345678200010 » -> « 123 456 782 00010 » ; 9 chiffres -> « 123 456 782 »."""
    n = chiffres(x)
    if len(n) == 14:
        return "%s %s %s %s" % (n[:3], n[3:6], n[6:9], n[9:])
    if len(n) == 9:
        return "%s %s %s" % (n[:3], n[3:6], n[6:])
    return ""


def _depuis(nom, adresse, siret, signataire):
    n = chiffres(siret)
    return {"nom": _propre(nom, 160), "adresse": _propre(adresse), "siret": n,
            "siren": n[:9] if len(n) in (9, 14) else "", "signataire": _propre(signataire, 120)}


def payeur(ligne):
    """La societe qui paie pour cette personne, ou None si elle paie elle-meme.

    UN INVITE NE DOIT RIEN : personne ne paie pour lui, et son acte a zero euro
    reste a son nom.
    """
    l = ligne or {}
    if not _propre(l.get("fact_nom")) or str(l.get("invite_le") or "").strip():
        return None
    return _depuis(l.get("fact_nom"), l.get("fact_adresse"), l.get("fact_siret"), l.get("fact_signataire"))


def pour_convention(ligne):
    """Le payeur a ecrire SUR LA CONVENTION.

    ON SIGNE CE QU'ON A LU. La convention signee est refabriquee au moment de la
    signature : si le payeur avait change entre l'envoi et la signature, le
    document range ne serait plus celui que la personne a recu. A partir de
    l'envoi, la convention garde donc le payeur qu'elle portait ; un changement
    ulterieur ne touche que la facture.
    """
    l = ligne or {}
    fige = str(l.get("fact_convention") or "").strip()
    if fige:
        try:
            d = json.loads(fige)
        except ValueError:
            d = {}
        if not d.get("nom"):
            return None
        return _depuis(d.get("nom"), d.get("adresse"), d.get("siret"), d.get("signataire"))
    return payeur(l)


def _personne(ligne):
    return _propre("%s %s" % ((ligne or {}).get("prenom") or "", (ligne or {}).get("nom") or ""))


def nom_du_participant(ligne):
    """« Docteur Paul DURAND » pour un chirurgien-dentiste, le nom seul sinon."""
    import contacts
    f = contacts.fonction_ou_defaut((ligne or {}).get("fonction"))
    return ("Docteur " if "dentiste" in f.lower() else "") + _personne(ligne)


def _cle(nom):
    import unicodedata
    n = unicodedata.normalize("NFD", str(nom or "").lower())
    n = "".join(c for c in n if unicodedata.category(c) != "Mn")
    n = re.sub(r"\b(docteur|dr|monsieur|madame|mme|m)\b\.?", " ", n)
    return " ".join(sorted(re.findall(r"[a-z0-9]+", n)))


def signataire(ligne, p):
    """(nom, vrai si c'est la personne inscrite). Une assistante dont le cabinet
    paie la formation ne peut pas signer pour lui : c'est au cabinet de dire qui
    le represente."""
    moi = _personne(ligne)
    dit = (p or {}).get("signataire") or ""
    if not dit or _cle(dit) == _cle(moi):
        return moi, True
    return dit, False


def est_assistante(fonction):
    return "assistant" in str(fonction or "").lower()


def verifier(nom, adresse, siret="", signe="", ligne=None):
    """(valeurs, souci). Les memes regles que le formulaire public."""
    p = _depuis(nom, adresse, siret, signe)
    if not p["nom"]:
        return None, "Il manque le nom de la société ou du cabinet."
    if not p["adresse"]:
        return None, "Il manque l'adresse de la société : elle figure sur la facture."
    if str(siret or "").strip() and not numero_valide(siret):
        return None, ("Ce numéro ne correspond pas à un SIRET (14 chiffres) ni à un SIREN (9 chiffres). "
                      "Corrigez-le, ou laissez-le vide.")
    if ligne and est_assistante(ligne.get("fonction")) and signataire(ligne, p)[1]:
        return None, ("Indiquez qui signe pour le cabinet : une assistante ne peut pas engager "
                      "la société qui l'emploie.")
    return {"fact_nom": p["nom"], "fact_adresse": p["adresse"], "fact_siret": p["siret"],
            "fact_signataire": p["signataire"]}, ""


def adresse_lisible(a):
    """« 4 PLACE X 75017 PARIS » -> « 4 PLACE X, 75017 PARIS ». Vide si l'annuaire
    la garde confidentielle."""
    a = _propre(a)
    if "NON-DIFFUSIBLE" in a.upper():
        return ""
    return re.sub(r"\s+(\d{5}\s)", r", \1", a, count=1).lstrip(", ")


def chercher(siret):
    """Ce que l'annuaire public des entreprises dit de ce numero.

    Rend {"nom", "adresse", "siret", "fermee"} ; leve ValueError, en clair, si
    le numero est faux ou inconnu, ou si l'annuaire ne repond pas. SEUL LE NUMERO
    PART : ni le nom de la personne, ni la formation.
    """
    import httpx
    n = chiffres(siret)
    if not numero_valide(n):
        raise ValueError("Ce numéro n'est pas un SIRET valable : vérifiez les 14 chiffres.")
    try:
        r = httpx.get(ANNUAIRE + n, timeout=8)
        r.raise_for_status()
        d = r.json()
    except Exception:
        raise ValueError("L'annuaire des entreprises ne répond pas. Saisissez le nom et l'adresse à la main.")
    return lire_annuaire(d, n)


def lire_annuaire(d, n):
    r = next((x for x in (d or {}).get("results") or [] if x.get("siren") == n[:9]), None)
    if not r:
        raise ValueError("Ce numéro ne figure pas dans l'annuaire des entreprises.")
    etab = r.get("siege") or {}
    if len(n) == 14:
        etab = next((e for e in r.get("matching_etablissements") or [] if e.get("siret") == n),
                    etab if etab.get("siret") == n else {})
    return {"nom": _propre(r.get("nom_raison_sociale") or r.get("nom_complet"), 160),
            "adresse": adresse_lisible(etab.get("adresse")),
            "siret": n,
            "fermee": etab.get("etat_administratif") == "F" or r.get("etat_administratif") == "C"}


def ecritures(ligne, valeurs):
    """Les cellules a ecrire pour poser ce payeur (ou l'oter : valeurs = None).

    Si la convention est deja partie, on fige d'abord celui qu'elle porte.
    """
    l = ligne or {}
    neuves = {c: (valeurs or {}).get(c, "") for c in CHAMPS}
    if (str(l.get("mail1_envoye_le") or "").strip() or str(l.get("signe_le") or "").strip()) \
            and not str(l.get("fact_convention") or "").strip():
        p = payeur(l) or {}
        neuves["fact_convention"] = json.dumps(
            {c: p.get(c, "") for c in ("nom", "adresse", "siret", "signataire")} if p else {},
            ensure_ascii=False)
    return neuves


def etat(ligne, code):
    """Ce que la fiche de l'apprenant montre, et ce qu'il reste a faire.

    « a_refaire » : une facture est emise, et elle ne porte pas ce payeur-la.
    """
    import refaire_facture as R
    import sessions as _s
    l = ligne or {}
    if str(l.get("invite_le") or "").strip() or str(l.get("annule_le") or "").strip():
        return None
    p = payeur(l)
    moi = _personne(l)
    sortie = {"societe": p, "numero": numero_ecrit(p["siret"]) if p else "", "facture": None,
              "a_refaire": False, "convention": "",
              "signataire": signataire(l, p)[0] if p else "", "signe_lui_meme": signataire(l, p)[1]}
    f = R.en_vigueur(code, _s.organisme_de(code) or "", moi)
    if f:
        sortie["facture"] = {"numero": f.get("numero") or "", "client": f.get("client") or ""}
        sortie["a_refaire"] = not R.a_jour(f, p["nom"] if p else moi,
                                           p["adresse"] if p else "", p["siren"] if p else "")
    # LA CONVENTION DEJA PARTIE GARDE LE NOM QU'ELLE PORTAIT : on le dit.
    if str(l.get("mail1_envoye_le") or "").strip() or str(l.get("signe_le") or "").strip():
        c = pour_convention(l)
        if _cle(c["nom"] if c else moi) != _cle(p["nom"] if p else moi):
            sortie["convention"] = "La convention %s reste au nom de %s." % (
                "signée" if str(l.get("signe_le") or "").strip() else "déjà envoyée",
                c["nom"] if c else moi)
    return sortie


def poser(ligne, valeurs, code, origine=""):
    """Enregistre le payeur sur la ligne, et le dit au journal."""
    import journal
    import suivi
    e = ecritures(ligne, valeurs)
    suivi.ecrire_plusieurs(ligne["_numero"], e, code)
    ligne.update(e)
    _refaire_apercu(ligne, code)
    try:
        journal.ecrire("Facturation modifiée", _personne(ligne),
                       ("au nom de %s" % e["fact_nom"]) if e["fact_nom"] else "à son nom propre",
                       "", code, origine)
    except Exception:
        pass
    return e


def _refaire_apercu(ligne, code):
    """La convention preparee mais PAS ENCORE PARTIE est refaite : la chaine ne
    refabrique jamais un exemplaire deja range."""
    if str(ligne.get("mail1_envoye_le") or "").strip():
        return
    try:
        import convention
        import documents
        nom = "Convention a signer - %s.pdf" % _personne(ligne)
        if not documents.chemin(documents.reference(code, "convention", nom)):
            return
        octets, _souci = convention.fabriquer(code, ligne=ligne)
        if octets:
            documents.ranger(code, "convention", nom, octets)
    except Exception as e:
        print("   (convention preparee non refaite : %s)" % str(e)[:80])
