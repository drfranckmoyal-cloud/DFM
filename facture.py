"""La facture, fabriquee sans Google.

POURQUOI CE MODULE EXISTE. Meme raison que convention.py : la facture passait
par un modele Google Docs copie, dont on remplacait les balises avant de
demander au Drive de l'exporter en PDF. Trois appels reseau et un document
contractuel vivant ailleurs que le code qui le remplit.

DEUX FORMES, UN SEUL DOCUMENT. La facture d'un praticien et celle d'une
structure ne different que par le destinataire, la quantite et la mention de
reglement — jamais par le texte. Le modele Docs l'avait deja compris ; on le
garde.

LE TEXTE EST REPRIS MOT POUR MOT du modele « Facture — modele unique », y
compris les trois mentions legales du pied : article 293 B, enregistrement
prefectoral, penalites de retard. Une facture est une piece comptable ; ses
mentions ne se reformulent pas a l'occasion d'un changement d'outil.
"""
from datetime import datetime


def _nombre(valeur):
    try:
        return float(str(valeur or 0).replace(",", ".").replace(" ", ""))
    except ValueError:
        return 0.0


def _montant(x):
    """« 975 », ou « 877,50 » quand il y a des centimes — une remise en
    pourcentage en produit (08/11/2026). Les montants ronds s'ecrivent comme
    avant."""
    x = round(float(x or 0), 2)
    return ("%.0f" % x) if x == int(x) else ("%.2f" % x).replace(".", ",")


def _siren(x):
    """« 123456782 » -> « 123 456 782 » ; un numero incomplet ne s'imprime pas.
    D'un SIRET on garde les neuf premiers chiffres : c'est le SIREN du client
    que la loi demande sur une facture entre professionnels."""
    c = "".join(k for k in str(x or "") if k.isdigit())
    return "%s %s %s" % (c[:3], c[3:6], c[6:9]) if len(c) in (9, 14) else ""


# LA MENTION D'UNE FACTURE EMISE AVANT LE REGLEMENT, pour un cycle paye en
# plusieurs fois. Ecrite une fois : la facture d'origine et sa rectificative
# doivent dire la meme chose.
A_REGLER_CYCLE = {
    "mention_reglement": "À régler avant le début du dernier module",
    "ligne_reglement": "Par virement sur le compte ci-dessous. Le règlement peut être échelonné ; "
                       "chaque versement donne lieu à un reçu.",
}


def _jours(S):
    try:
        import jours as _J
        r = _J.resume(S or {})
        if not r["jours"]:
            return {}
        return {"detail": r["detail"], "texte": r["texte"],
                "duree": "%s heures" % r["duree"], "nb": str(r["nb"])}
    except Exception:
        return {}


def pour(S, numero, destinataire, unitaire, quantite, civilite="",
         mention_reglement="", ligne_reglement="", paiement=None, remise=None,
         rectifie=None, avoir=None, adresse_client="", siren_client="", participant=""):
    """Le dossier d'une facture, prêt pour le gabarit.

    `destinataire` est le praticien ou la raison sociale : la facture ne
    distingue pas les deux ailleurs que sur cette ligne.
    """
    import sessions as _s
    ident = _s.balises_identite(S)

    def b(cle):
        return (ident.get("{{%s}}" % cle) or "").strip()

    # Un profil sans IBAN ne doit pas produire « IBAN :   —   BIC : » : la
    # ligne disparait entierement, comme la mention de declaration.
    iban, bic = b("iban"), b("bic")
    j = _jours(S)
    total = unitaire * quantite
    return {
        "organisme": b("organisme"),
        "adresse_organisme": b("adresse_organisme"),
        "siret": b("siret"),
        "mention_declaration": b("mention_declaration"),
        "marque": b("marque") or b("organisme"),
        "numero": numero,
        "date_facture": datetime.now().strftime("%d/%m/%Y"),
        "civilite": civilite,
        "destinataire": destinataire,
        # UN PAYEUR QUI N'EST PAS LA PERSONNE FORMEE — 25/12/2026 : sa SELARL,
        # avec son adresse et son SIREN, et le nom du participant dans la
        # designation. Vides sur une facture ordinaire, qui ne change pas.
        "adresse_client": (adresse_client or "").strip(),
        "siren_client": _siren(siren_client),
        "participant": (participant or "").strip(),
        "titre_formation": S.get("titre_complet") or S.get("nom_formation") or "",
        "quantite": quantite,
        "date_formation": j.get("texte") or S.get("date_texte") or "",
        "jours_formation": j.get("detail") or [],
        "duree": j.get("duree") or str(S.get("duree_heures") or S.get("duree") or ""),
        "unitaire": _montant(unitaire),
        "total": _montant(total),
        "mention_reglement": mention_reglement,
        "ligne_reglement": ligne_reglement,
        "iban": iban, "bic": bic,
        "rib": ("IBAN : %s   —   BIC : %s" % (iban, bic)) if iban else "",
        # Une facture deja reglee porte la trace du paiement ; une facture a
        # regler porte les coordonnees bancaires. Jamais les deux.
        "paiement": paiement or None,
        # LA REDUCTION DE PRIX FIGURE SUR LA FACTURE — 08/11/2026. Le code de
        # commerce l'exige (art. L441-9 : « toute reduction de prix acquise »),
        # et c'est ce qui rend le montant lisible a cote du tarif annonce.
        # {"code": "BIENVENUE", "montant": 98.0}, ou None.
        "remise": ({"code": remise["code"], "montant": _montant(remise["montant"]),
                    "prix": _montant(unitaire + remise["montant"])}
                   if remise and remise.get("montant") else None),
        # LA FACTURE RECTIFICATIVE — 16/11/2026. Une facture emise ne se modifie
        # pas : on en emet une nouvelle, sous un nouveau numero, qui dit
        # laquelle elle annule et remplace. {"numero": "F2026-032",
        # "date": "08/10/2026"}, ou None.
        "rectifie": ({"numero": rectifie["numero"], "date": rectifie.get("date") or ""}
                     if rectifie and rectifie.get("numero") else None),
        # L'AVOIR — 16/11/2026. Meme document, autre titre : il annule tout ou
        # partie d'une facture emise. {"facture": "F2026-042", "date": "27/10/2026",
        # "motif": "...", "rembourse": {"le": ..., "mode": ...} ou None}.
        "avoir": ({"facture": avoir["facture"], "date": avoir.get("date") or "",
                   "motif": avoir.get("motif") or "", "rembourse": avoir.get("rembourse") or None}
                  if avoir and avoir.get("facture") else None),
    }


def html(donnees):
    from flask import render_template
    import app as _app
    with _app.app.app_context():
        return render_template("facture.html", f=donnees)


def fabriquer(*args, **kwargs):
    """Les octets du PDF. Mêmes arguments que pour()."""
    import pdf as _pdf
    return _pdf.depuis_html(html(pour(*args, **kwargs)))
