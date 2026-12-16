"""Envoie chaque recu etabli et pas encore parti — 16/12/2026.

POURQUOI. Un recu etait fabrique a l'enregistrement d'un versement, range,
puis plus rien : il ne partait que si quelqu'un pensait a l'envoyer. Lea
BAADARANI a regle ses 6 000 EUR d'Esthetique 360 le 15/12/2026 et n'aurait rien
recu. Franck : « il faut regler ce probleme dans DFM pour que ca ne se
reproduise plus ».

QUAND. C'est une etape du passage de 8 h 30 et 13 h 30, juste apres l'envoi
des factures — pas le clic d'enregistrement. Une saisie fausse (6 000 au lieu
de 600) laisse ainsi le temps d'etre retiree avant de partir : un versement
retire emporte son recu, et rien ne part.

CE QUI EST NOTE. La date d'envoi sur le versement lui-meme (« recu_envoye »),
puis une entree au journal. Un recu retenu (retenues.py, « recu » ou
« facture ») ne part pas.

Usage : python envoyer_recus.py <code_session>
"""
import sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from email.mime.image import MIMEImage

import courrier
import journal
import recu as _recu
import suivi
from sessions import session

CODE = sys.argv[1] if len(sys.argv) > 1 else None
S = session(CODE)
import sessions as _sessions
_sessions.refuser_si_client(CODE, "le reglement d'une session client se traite avec le client.")
print(f"-> Session : {S['nom_formation']} ({S['code']})")

lignes = suivi.lire_lignes_de(CODE)
import retenues as _ret
# Une personne dont la FACTURE est retenue ne recoit pas non plus son recu :
# la retenue dit « n'envoyez rien de comptable sans mon accord ».
gardees = _ret.filtrer(CODE or S["code"], _ret.filtrer(CODE or S["code"], lignes, "facture"), "recu")
a_envoyer = _recu.a_envoyer(gardees)
if not a_envoyer:
    print("-> Aucun recu a envoyer.")
    sys.exit(0)
print(f"-> {len(a_envoyer)} recu(s) a envoyer.")

import mails as _mails
import profil as _profil
logo_bytes = _profil.logo(_sessions.organisme_de(S["code"]))
compte = 0
for ligne, rang, versement in a_envoyer:
    nom_prenom = f"{ligne['prenom']} {ligne['nom']}".strip()
    print(f"-> Recu {rang} de {nom_prenom}...")
    pdf = _recu.octets(versement.get("recu"))
    if not pdf:
        # On ne marque rien : il repartira au passage suivant, une fois le
        # document retrouve. Le dire suffit, ne rien envoyer vaut mieux qu'un
        # mail sans sa piece.
        print("   Recu introuvable, ni en local ni dans le Drive : rien n'est envoye.")
        continue
    modele = _mails.pour_formation(S.get("formation", ""), "recu")
    ctx = _mails.contexte(S, ligne, _mails.versement_contexte(S, ligne, rang))
    rendu = _mails.rendre(modele, ctx)
    html = _mails.poser_logo(rendu["html"], logo_bytes)

    message = MIMEMultipart("related")
    message["To"] = ligne["mail"]
    _exp = _mails.expediteur(S)
    if _exp:
        message["From"] = _exp
    message["Subject"] = rendu["objet"]
    corps = MIMEMultipart("alternative")
    corps.attach(MIMEText(html, "html"))
    message.attach(corps)
    if logo_bytes:
        logo = MIMEImage(logo_bytes)
        logo.add_header("Content-ID", "<logo>")
        logo.add_header("Content-Disposition", "inline", filename="logo.png")
        message.attach(logo)
    pj = MIMEApplication(pdf, _subtype="pdf")
    pj.add_header("Content-Disposition", "attachment",
                  filename=f"Recu {rang} - {nom_prenom}.pdf")
    message.attach(pj)
    # L'organisme DE LA SESSION choisit l'adresse d'expedition.
    courrier.envoyer(message, _sessions.organisme_de(CODE or S["code"]))

    # LA DATE D'ENVOI SUR LE VERSEMENT, relu juste avant d'ecrire : un autre
    # versement a pu etre saisi pendant l'envoi, il ne doit pas etre ecrase.
    frais = next((l for l in suivi.lire_lignes_de(CODE)
                  if l["_numero"] == ligne["_numero"]), ligne)
    liste = suivi.versements(frais)
    if 0 < rang <= len(liste):
        liste[rang - 1]["recu_envoye"] = suivi.aujourdhui()
        suivi.ecrire(frais["_numero"], "versements", suivi.versements_texte(liste), CODE)
    try:
        qui = (ligne["prenom"] or "").strip() + " " + (ligne["nom"] or "").strip().upper()
        journal.ecrire("Reçu envoyé", qui.strip(),
                       "%s — versement %d, %s € du %s" % (ligne["mail"], rang,
                                                          ctx.get("montant_versement"),
                                                          ctx.get("versement_le")),
                       versement.get("montant") or "", S["code"])
    except Exception:
        pass
    print("   Recu envoye.")
    compte += 1
print(f"-> Termine : {compte} recu(s) envoye(s).")
