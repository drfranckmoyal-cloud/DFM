"""Refaire une facture deja emise au nom d'un autre payeur — 25/12/2026.

    venv/bin/python refaire_facture.py <session> <mail> --au-nom "SELARL ..." \\
        --adresse "4 place X, 75017 Paris" --siren 123456782 [--apercu essai.pdf | --emettre]

LE CAS. Un inscrit regle Esthetique 360, puis demande sa facture au nom de
sa SELARL. Une facture emise ne se modifie pas : on en emet une nouvelle, sous
un nouveau numero, qui « annule et remplace » la premiere. Le montant, la
formation et la personne formee ne bougent pas ; seul le payeur change.

SANS --emettre, RIEN N'EST ECRIT : ni numero pris, ni registre touche. C'est le
mode par defaut, parce qu'un numero de facture ne se rend pas.

RIEN NE PART PAR MAIL D'ICI. « facture_envoyee_le » reste tel quel sur la
ligne : le passage du matin n'enverra donc pas la nouvelle facture tout seul.
"""
import argparse
import sys
from datetime import datetime


def _nom(ligne):
    return ("%s %s" % ((ligne.get("prenom") or "").strip(), (ligne.get("nom") or "").strip())).strip()


def en_vigueur(code, organisme, personne):
    """La facture qui vaut aujourd'hui pour cette personne, ou None."""
    import factures as F
    cible = " ".join(personne.split()).lower()
    bonnes = [e for e in F.de_la_session(code)
              if (e.get("organisme") or "") == organisme and e.get("nature") != "avoir"
              and not e.get("remplacee_par") and not e.get("avoir")
              and " ".join(F.personne_de(e).split()).lower() == cible]
    return max(bonnes, key=lambda e: e.get("numero") or "") if bonnes else None


def a_jour(facture, au_nom, adresse="", siren=""):
    """Cette facture porte-t-elle deja ce payeur ? Le nom d'abord ; l'adresse et
    le SIREN seulement si le registre les a gardes (depuis le 25/12/2026)."""
    def cle(x):
        return " ".join(str(x or "").split()).lower()
    if cle(facture.get("client")) != cle(au_nom):
        return False
    if not adresse and not siren:
        return True                 # seul le nom a ete donne : seul le nom compte
    return all(not cle(facture.get(k)) or cle(facture.get(k)) == cle(v)
               for k, v in (("client_adresse", adresse), ("client_siren", siren)))


def preparer(code, mail, au_nom, adresse="", siren=""):
    """Tout ce qu'il faut pour la nouvelle facture. Leve ValueError, en clair,
    si elle ne doit pas etre faite. N'ecrit rien."""
    import factures as F
    import sessions as _s
    import suivi
    S = _s.session(code)
    org = _s.organisme_de(code)
    mail = (mail or "").strip().lower()
    au_nom = " ".join((au_nom or "").split())
    if not au_nom:
        raise ValueError("Il manque le nom du payeur.")
    ligne = next((l for l in suivi.lire_lignes_de(code)
                  if (l.get("mail") or "").strip().lower() == mail and not l.get("annule_le")), None)
    if not ligne:
        raise ValueError("Aucune inscription en cours a cette adresse sur %s." % code)
    personne = _nom(ligne)
    ancienne = en_vigueur(code, org, personne)
    if not ancienne:
        raise ValueError("Aucune facture en vigueur au nom de %s : rien a remplacer." % personne)
    siren = "".join(c for c in str(siren or "") if c.isdigit())[:9]
    if a_jour(ancienne, au_nom, adresse, siren):
        raise ValueError("La facture %s est deja au nom de %s." % (ancienne["numero"], au_nom))
    return {"S": S, "code": code, "organisme": org, "ligne": ligne, "personne": personne,
            # RETOUR A SON NOM PROPRE : la facture reprend sa forme ordinaire.
            "soi_meme": au_nom.lower() == " ".join(personne.split()).lower(),
            "ancienne": ancienne, "au_nom": au_nom, "adresse": (adresse or "").strip(),
            "siren": siren,
            "montant": float(ancienne.get("total") or 0),
            "numero": F.prochain_numero(org)}


def fabriquer(p):
    """Les octets du PDF. Une facture deja reglee sort acquittee."""
    import codes_promo
    import facturation
    import facture
    import sessions as _s
    l = p["ligne"]
    suite = {}
    if (l.get("paiement_recu_le") or "").strip():
        suite["paiement"] = {"le": l["paiement_recu_le"], "mode": (l.get("mode_paiement") or "virement").lower(),
                             "reference": l.get("reference_paiement") or "-"}
    elif (_s.FORMATIONS.get(p["S"].get("formation") or "") or {}).get("facture_a_l_inscription"):
        suite.update(facture.A_REGLER_CYCLE)
    else:
        suite["mention_reglement"] = "À régler"
        suite["ligne_reglement"] = "Par virement sur le compte ci-dessous."
    # LA REMISE D'UN CODE PROMO SE LIT AUSSI SUR LA RECTIFICATIVE : elle explique
    # le prix, et la loi la veut sur la facture.
    remise, code = codes_promo.remise_de(l, p["S"].get("tarif"), p["montant"])
    if remise:
        suite["remise"] = {"code": code, "montant": remise}
    if p["soi_meme"]:
        suite["civilite"] = "Docteur "
    else:
        suite.update(adresse_client=p["adresse"], siren_client=p["siren"],
                     participant=facturation.nom_du_participant(l))
    return facture.fabriquer(
        p["S"], p["numero"], p["au_nom"], p["montant"], 1,
        rectifie={"numero": p["ancienne"]["numero"], "date": p["ancienne"].get("date") or ""}, **suite)


def emettre(p):
    """Range la facture, l'inscrit au registre et annule l'ancienne."""
    import documents
    import factures as F
    import journal
    import suivi
    octets = fabriquer(p)
    ref, lien, souci = documents.ranger(
        p["code"], "facture", "Facture %s - %s.pdf" % (p["numero"], p["au_nom"]), octets)
    if not ref:
        raise ValueError("La facture n'a pas pu etre rangee : %s" % souci)
    # SANS COPIE DRIVE, l'ecran ouvre l'exemplaire local, comme pour un recu.
    from urllib.parse import quote
    adresse_ecran = lien or ("/document?ref=" + quote(ref))
    F.enregistrer(p["numero"], p["organisme"], "", p["au_nom"], p["code"],
                  p["ancienne"].get("formation") or "", p["montant"], participants=1,
                  unitaire=p["montant"], lien=lien or ref, type_facture=p["ancienne"].get("type") or "individuel",
                  personne=p["personne"], adresse=p["adresse"], siren=p["siren"])
    F.marquer_remplacee(p["ancienne"]["numero"], p["numero"], p["organisme"],
                        motif="nouveau destinataire : %s" % p["au_nom"])
    ecritures = {"lien_facture": adresse_ecran,
                 "facture_le": datetime.now().strftime("%d/%m/%Y %H:%M")}
    # LA LIGNE RETIENT LE PAYEUR : ses prochains recus porteront le meme nom.
    import facturation
    connu = facturation.payeur(p["ligne"]) or {}
    if not p["soi_meme"] and (connu.get("nom") or "").lower() != p["au_nom"].lower():
        ecritures.update(facturation.ecritures(p["ligne"], {
            "fact_nom": p["au_nom"], "fact_adresse": p["adresse"], "fact_siret": p["siren"]}))
    suivi.ecrire_plusieurs(p["ligne"]["_numero"], ecritures, p["code"])
    journal.ecrire("Facture rectificative émise", p["personne"],
                   "%s au nom de %s — annule et remplace la facture %s du %s"
                   % (p["numero"], p["au_nom"], p["ancienne"]["numero"], p["ancienne"].get("date") or "?"),
                   "%.2f" % p["montant"], p["code"])
    return octets, ref


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("session")
    a.add_argument("mail")
    a.add_argument("--au-nom", required=True)
    a.add_argument("--adresse", default="")
    a.add_argument("--siren", default="")
    a.add_argument("--apercu", default="", help="ecrit le PDF ici, sans rien enregistrer")
    a.add_argument("--emettre", action="store_true")
    o = a.parse_args()
    try:
        p = preparer(o.session, o.mail, o.au_nom, o.adresse, o.siren)
        print("-> %s : %s -> %s, %.2f EUR, remplace %s" % (
            p["personne"], p["ancienne"].get("client"), p["au_nom"], p["montant"], p["ancienne"]["numero"]))
        if o.emettre:
            _, ref = emettre(p)
            print("-> EMISE : %s, rangee sous %s. Aucun mail envoye." % (p["numero"], ref))
        elif o.apercu:
            with open(o.apercu, "wb") as f:
                f.write(fabriquer(p))
            print("-> Apercu ecrit : %s (numero prevu %s, non pris)." % (o.apercu, p["numero"]))
        else:
            print("-> Rien d'ecrit. Ajoutez --apercu <fichier> ou --emettre.")
    except ValueError as e:
        print("-> REFUS : %s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
