import json
import os
from datetime import datetime as _datetime
import re
import struct
_FICHIER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mails.json")
USAGES = {
    # LE PREMIER MOT QU'ON LUI ADRESSE, et le seul qui ne depende de rien. Voir
    # accuser_reception.py : il part de la demande recue, sans passer par le
    # suivi, donc meme un DFM casse l'envoie.
    "accuse-reception": {"nom": "Demande bien reçue",
                  "quand": "Part dans les dix minutes qui suivent l'envoi du formulaire",
                  "icone": "ti-mail-check", "couleur": "#0f9e6a"},
    "signature": {"nom": "Convention à signer",
                  "quand": "Part dès l'import d'une inscription confirmée",
                  "icone": "ti-writing-sign", "couleur": "#4f7ef8"},
    # LES DEUX RELANCES — 25/10/2026. Elles existaient depuis le debut, mais
    # ecrites en dur dans app.py : seuls courriers de DFM qu'on ne pouvait ni
    # relire ni modifier a l'ecran. Les voila dans le rang.
    "relance_signature": {"nom": "Relance de signature",
                  "quand": "Part à votre main, depuis l'écran de la session, si la convention tarde",
                  "icone": "ti-repeat", "couleur": "#4f7ef8"},
    "confirmation": {"nom": "Inscription confirmée",
                     "quand": "Part dès que la convention est signée",
                     "icone": "ti-circle-check", "couleur": "#0f9e6a"},
    "relance_reglement": {"nom": "Relance de règlement",
                  "quand": "Part à votre main, depuis l'écran de la session, si le règlement tarde",
                  "icone": "ti-repeat", "couleur": "#d4890a"},
    # LA LISTE D'ATTENTE D'OUVERTURE — 29/11/2026. Des personnes ont demande a
    # etre prevenues de la prochaine session d'une formation (voir attente.py).
    # Ce mail leur annonce qu'une session est ouverte, avec son lien.
    "ouverture": {"nom": "Une session est ouverte",
                  "quand": "Part à votre main, depuis Listes d'attente, quand une session ouvre ses inscriptions",
                  "icone": "ti-bell-ringing", "couleur": "#0f9e6a"},
    "attente": {"nom": "Place en file d'attente",
                "quand": "Part quand une inscription arrive sur une session complète ou clôturée",
                "icone": "ti-hourglass", "couleur": "#d4890a"},
    "rappel": {"nom": "Rappel J-20",
               "quand": "Part 20 jours avant la formation, avec les informations pratiques",
               "icone": "ti-bell-ringing", "couleur": "#7c5bf7"},
    "facture": {"nom": "Facture acquittée",
                "quand": "Part dès que le règlement est enregistré",
                "icone": "ti-file-euro", "couleur": "#0f9e6a"},
    # LA FACTURE QUI N'EST PAS ACQUITTEE — 25/10/2026. L'usage « facture »
    # n'avait qu'un texte, ecrit pour une facture deja payee : « nous avons
    # bien recu ton reglement ». Depuis qu'une formation peut facturer DES
    # L'INSCRIPTION, cette phrase part a quelqu'un qui n'a rien paye. Deux
    # situations, deux textes.
    "facture-a-regler": {"nom": "Facture à régler",
                "quand": "Part avec la facture quand elle précède le règlement",
                "icone": "ti-file-euro", "couleur": "#d4890a"},
    # LE RECU DE CHAQUE VERSEMENT — 16/12/2026. Il etait fabrique et range,
    # puis ne partait que si quelqu'un y pensait. Il part desormais au passage
    # suivant l'enregistrement du versement : le temps de corriger une saisie.
    "recu": {"nom": "Reçu de versement",
             "quand": "Part avec le reçu, au passage de 8 h 30 ou 13 h 30 qui suit l'enregistrement d'un versement",
             "icone": "ti-receipt", "couleur": "#0f9e6a"},
    "attestation": {"nom": "Attestation de formation",
                    "quand": "Part à la clôture, après validation manuelle",
                    "icone": "ti-certificate", "couleur": "#4f7ef8"},
    # LE MAIL DU LENDEMAIN — 08/11/2026, demande de Franck. Il porte le
    # certificat et l'attestation, offre un code pour la prochaine formation,
    # et demande l'avis du stagiaire. Il part tout seul, le lendemain de la
    # fin de la formation, a l'heure reglee dans les parametres.
    "certificat": {"nom": "Fin de formation : attestation et certificat",
                   "quand": "Part 48 h après la fin de la formation, à tous les inscrits, avec ou sans réponse aux questionnaires",
                   "icone": "ti-certificate", "couleur": "#0f9e6a"},
    "invitation": {"nom": "Apprenant invité",
                   "quand": "Part uniquement quand vous marquez quelqu'un comme invité — jamais par le pipeline",
                   "icone": "ti-gift", "couleur": "#d4890a"},
    # L'INVITATION D'AVANT L'INSCRIPTION. L'autre s'adresse a quelqu'un qui est
    # deja dans le suivi ; celle-ci part a une simple adresse et porte le
    # formulaire, parce que la personne n'existe encore nulle part.
    "invitation-inscription": {"nom": "Invitation à s'inscrire",
                   "quand": "Part uniquement quand vous invitez quelqu'un par son adresse, depuis la fiche de session",
                   "icone": "ti-mail-heart", "couleur": "#d4890a"},
    # LA RELANCE DE CELLE-CI — 25/10/2026. Meme particularite : elle s'adresse a
    # quelqu'un qui n'est PAS ENCORE dans DFM, donc elle part a la main, depuis
    # envoyer_validation_cycle.py, et non par le parcours automatique.
    "relance-inscription": {"nom": "Relance du questionnaire",
                   "quand": "Part à votre main, à qui n'a pas encore rempli le formulaire d'inscription",
                   "icone": "ti-mail-forward", "couleur": "#d4890a"},
}
BALISES = [
    ("Praticien", [
        ("prenom", "Prénom seul", "Camille"),
        ("nom", "Nom de famille", "DURAND"),
        ("nom_prenom", "Prénom et nom", "Camille DURAND"),
        ("mail", "Adresse du praticien", "camille.durand@exemple.fr"),
        ("ville", "Ville d'exercice", "Bordeaux"),
    ]),
    ("Formation", [
        ("formation", "Intitulé court", "Ma formation"),
        ("titre_formation", "Titre complet", "Intitulé complet de la formation"),
        ("dates", "Dates en toutes lettres", "jeudi 12 et vendredi 13 mars 2027"),
        ("date_debut", "Date de début, seule", "12/03/2027"),
        ("date_fin", "Date de fin, seule", "13/03/2027"),
        ("jours_formation", "Chaque journée avec sa durée",
         "jeudi 12 mars 2027 (7 heures)<br>vendredi 13 mars 2027 (7 heures)"),
        ("nb_jours", "Nombre de journées", "2"),
        ("nb_journees", "Nombre de journées en lettres", "quinze"),
        ("date_limite", "Date limite de réponse, en lettres", "samedi 7 novembre 2026"),
        ("nb_modules", "Nombre de modules, en lettres", "cinq"),
        ("jours_par_module", "Journées par module, en lettres", "trois"),
        ("premier_module", "Les dates du premier module seul",
         "du mercredi 6 au vendredi 8 janvier 2027"),
        ("modules", "Les modules d'un cycle, un par ligne",
         "<b>1 · Essentiels</b> — du mercredi 6 au vendredi 8 janvier 2027<br>"
         "<b>2 · Composites</b> — du mercredi 10 au vendredi 12 mars 2027"),
        ("horaires", "Horaires", "9h00 – 17h30"),
        ("lieu", "Adresse du lieu", "12 avenue des Exemples, 75000 Ville"),
        ("lieu_court", "Lieu en abrégé, pour une phrase", "Paris 15e (61 rue Balard)"),
        ("duree", "Durée", "14 heures"),
        ("tarif", "Tarif en euros", "000"),
        ("code_promo", "Code promo saisi à l'inscription", "BIENVENUE"),
        ("documents_fin", "« Ton certificat et ton attestation », ou « Ton attestation »", "Ton certificat et ton attestation"),
        ("remise", "Remise du code promo, en euros", "98"),
        ("formateur", "Nom du formateur", "NOM Prénom"),
    ]),
    ("Liens", [
        ("lien_signature", "Bouton de signature", "https://exemple.test/signature"),
        ("lien_paiement", "Lien de paiement Stripe", "https://exemple.test/paiement"),
        ("lien_annulation", "Lien d'annulation", "https://exemple.test/annulation"),
        ("lien_renoncer", "Message tout prêt de renoncement (mailto)",
         "mailto:contact@exemple.fr?subject=…ne%20souhaite%20plus%20s'inscrire"),
        ("lien_inscription", "Lien du formulaire d'inscription",
         "https://exemple.test/inscription.html"),
    ]),
    ("Organisme", [
        ("organisme", "Raison sociale", "VOTRE SOCIÉTÉ"),
        ("marque", "Nom commercial", "Votre marque"),
        ("signature", "Signature du mail", "Prénom Nom"),
        ("mail_contact", "Adresse de contact", "contact@exemple.test"),
        ("telephone", "Téléphone", "00 00 00 00 00"),
        ("iban", "IBAN", "FR76 0000 0000 0000 0000 0000 000"),
        ("bic", "BIC", "XXXXFRPPXXX"),
    ]),
    ("Qualiopi", [
        ("accessibilite", "Mention d'accessibilité et référent handicap",
         "Accessibilité : si vous avez besoin d'une adaptation…"),
        ("reclamations", "Voie de réclamation et délai de réponse",
         "Une remarque, un désaccord ? Écrivez à…"),
        ("referent_handicap", "Nom du référent handicap seul", "NOM Prénom"),
        ("lien_reclamation", "Lien vers la page de réclamation",
         "https://exemple.test/reclamation.html"),
        ("delai_reclamation", "Délai de réponse annoncé, en jours", "15"),
    ]),
    # LE VERSEMENT DONT ON ENVOIE LE RECU — 16/12/2026. Hors du mail du recu,
    # elles valent le dernier versement de la personne.
    ("Règlement", [
        ("montant_versement", "Montant du versement", "2 000"),
        ("versement_le", "Date du versement", "15/12/2026"),
        ("reste_a_regler", "Reste à régler, vide si le compte est soldé", "4 000"),
        ("compte_solde", "« 1 » si le compte est soldé, vide sinon", "1"),
    ]),
    ("Particulier", [
        ("delai_reglement", "Délai de règlement en jours", "20"),
        ("intro", "Phrase d'accroche, varie selon le cas", "<p>Merci pour votre inscription.</p>"),
    ]),
]
# L'EN-TETE DES MAILS — « option A, le filet irise », choisie le 21/10/2026.
#
# Le logo, centre et aux vraies proportions, puis un filet aux couleurs de
# l'organisme a la place de l'ancien trait gris. Le corps du mail, lui, n'a pas
# bouge d'une ligne : c'etait la demande.
#
# LE FILET EST ECRIT DEUX FOIS, ET CE N'EST PAS UNE MALADRESSE. « background »
# pose une couleur unie, que TOUTES les messageries savent afficher ;
# « background-image » pose le degrade par-dessus, pour celles qui savent le
# dessiner. Outlook ignore la seconde ligne et garde la premiere : il montre un
# filet uni au lieu d'un filet irise, jamais un trou. C'est la seule facon
# d'avoir un degrade sans passer par une image — et une image de plus, c'est
# une piece jointe de plus dans chaque mail, et un filet qui disparait chez qui
# bloque les images.
#
# « font-size:0; line-height:0 » : sans eux, plusieurs messageries donnent a ce
# bloc de 4 px la hauteur d'une ligne de texte vide.
#
# Les deux couleurs viennent du PROFIL DE L'ORGANISME (voir contexte()) : DSF
# aura les siennes sans qu'on touche a ce gabarit.
ENVELOPPE = ('<div style="font-family: \'Helvetica Neue\', Arial, sans-serif; max-width: 560px;'
             ' margin: 0 auto; color: #2b2f3a; line-height: 1.6;">\n'
             '  <div style="padding: 30px 0 18px;">\n'
             '    <img src="cid:logo" alt="{{marque}}" style="height: 60px;">\n'
             '  </div>\n'
             '  <div style="height:4px; font-size:0; line-height:0; border-radius:2px;'
             ' margin: 0 0 26px; background:{{couleur_filet}};'
             ' background-image:{{degrade_filet}};"></div>\n'
             '{CORPS}\n'
             '</div>')
# --------------------------------------------------------------------------
# Le logo, dans un mail
# --------------------------------------------------------------------------
# Une messagerie n'est pas un navigateur. Trois regles apprises sur ce seul
# <img>, qui expliquent qu'un meme mail paraisse correct ici, minuscule la, et
# completement etire ailleurs :
#
#   1. Outlook (moteur de rendu Word) IGNORE les dimensions ecrites en CSS et
#      affiche l'image a sa taille reelle. Sans attribut width= / height= HTML,
#      un fichier de 500 px s'affiche en 500 px, quoi qu'en dise le style.
#   2. Gmail sur Android, et plusieurs webmails, imposent leur propre largeur
#      aux images. Une HAUTEUR fixee SANS LARGEUR laisse la largeur etre
#      recalculee sur le conteneur : le rapport est perdu, l'image s'etire.
#   3. Une hauteur ne dit rien du CONTENU. Le fichier de l'organisme est carre
#      alors que la marque y est large : a 60 px de haut, la marque elle-meme
#      ne mesure que 27 px. Correct, et illisible.
#
# D'ou la regle unique appliquee partout : les dimensions sont LUES DANS LE
# FICHIER, jamais devinees, et ecrites deux fois — en attributs HTML pour
# Outlook, en CSS pour les autres — largeur et hauteur toujours ensemble.
# Un fichier remplace par un autre rapport se redimensionne donc tout seul.
_MOTIF_LOGO = re.compile(r"<img[^>]*?cid:logo[^>]*?>", re.I)
_MOTIF_ALT = re.compile(r'alt\s*=\s*"([^"]*)"', re.I)
# OPTION A, 21/10/2026 : le logo passe de 60 a 136 px de haut.
#
# POURQUOI SI GRAND. Franck : « j'aimerais un en-tete un peu plus joli avec le
# logo plus visible ». A 60 px de haut dans un fichier CARRE, la marque elle-
# meme ne mesurait que 27 px — c'est la remarque ecrite juste au-dessus, qui
# datait de l'ancien fichier. Avec un logo aux vraies proportions (large), 136
# de haut donne 260 de large : la largeur maximale ci-dessous prend alors le
# relais, et c'est elle qui commande. Un logo carre, lui, reste carre a 136.
HAUTEUR_LOGO = 136         # hauteur visee, en pixels
LARGEUR_MAX_LOGO = 260     # au-dela, c'est la largeur qui commande


def dimensions_image(octets):
    """(largeur, hauteur) lues dans l'en-tete du fichier. None si illisible.

    On lit l'en-tete plutot que d'installer une bibliotheque d'images : trois
    formats couvrent tout ce qu'un logo peut etre, et une dependance de plus
    serait une panne de plus le jour d'une reinstallation."""
    try:
        o = octets or b""
        if o[:8] == b"\x89PNG\r\n\x1a\n" and o[12:16] == b"IHDR":
            return struct.unpack(">II", o[16:24])
        if o[:3] == b"GIF":
            return struct.unpack("<HH", o[6:10])
        if o[:2] == b"\xff\xd8":                      # JPEG : chercher le SOFn
            i = 2
            while i < len(o) - 9:
                if o[i] != 0xFF:
                    i += 1
                    continue
                marqueur = o[i + 1]
                if marqueur in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                                0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, l = struct.unpack(">HH", o[i + 5:i + 9])
                    return (l, h)
                if marqueur in (0xD8, 0xD9) or 0xD0 <= marqueur <= 0xD7:
                    i += 2
                    continue
                i += 2 + struct.unpack(">H", o[i + 2:i + 4])[0]
    except Exception:
        pass
    return None


def taille_logo(octets, hauteur=HAUTEUR_LOGO, largeur_max=LARGEUR_MAX_LOGO):
    """Dimensions d'affichage, rapport respecte, tenant dans la boite."""
    d = dimensions_image(octets)
    if not d or not d[0] or not d[1]:
        return None
    largeur = int(round(hauteur * d[0] / float(d[1])))
    if largeur > largeur_max:                 # logo tres large : la largeur prime
        hauteur = int(round(largeur_max * d[1] / float(d[0])))
        largeur = largeur_max
    return (max(largeur, 1), max(hauteur, 1))


def html_logo(octets, alt="", source="cid:logo"):
    """La balise <img> du logo, dimensionnee, ou "" si le fichier est illisible."""
    t = taille_logo(octets)
    if not t:
        return ""
    l, h = t
    # « margin:0 auto » CENTRE le logo : l'image est en display:block — un
    # text-align sur le parent ne la bougerait pas — et Outlook, qui ignore
    # beaucoup de choses, respecte les marges automatiques sur une image.
    return ('<img src="%s" alt="%s" width="%d" height="%d" '
            'style="width:%dpx; height:%dpx; max-width:%dpx; display:block; '
            'margin:0 auto; border:0; outline:none; text-decoration:none; '
            '-ms-interpolation-mode:bicubic;">' % (source, alt, l, h, l, h, l))


def poser_logo(html, octets, source="cid:logo"):
    """Remplace la balise logo du HTML par sa version dimensionnee.

    Appelee au moment de l'assemblage du message, la ou les octets du fichier
    sont deja disponibles. Si le fichier est illisible ou absent, le HTML
    ressort INCHANGE : un logo mal dimensionne vaut mieux qu'un mail casse."""
    if not octets or not html:
        return html
    remplacante = html_logo(octets, source=source)
    if not remplacante:
        return html

    def _un(m):
        origine = m.group(0)
        alt = _MOTIF_ALT.search(origine)
        return remplacante.replace('alt=""', 'alt="%s"' % (alt.group(1) if alt else ""))

    return _MOTIF_LOGO.sub(_un, html)


DEFAUTS = {
 "relance_signature": {
  "titre": "Relance de signature — texte d'origine",
  "objet": "Convention à signer · {{titre_formation}}",
 },
 "relance_reglement": {
  "titre": "Relance de règlement — texte d'origine",
  "objet": "Règlement en attente · {{titre_formation}}",
 },
 "signature": {
  "titre": "Convention à signer — texte d'origine",
  "objet": "Convention à signer · {{titre_formation}}",
  "objet_promu": "Une place s'est libérée · {{titre_formation}}",
  "corps": """  <p>Bonjour <strong>{{prenom}}</strong>,</p>
  {{intro}}
  <p>Pour <strong>valider ton inscription</strong>, il te suffit de signer ta convention de formation en ligne, en un clic :</p>
  <div style="text-align:center; margin: 28px 0;">
    <a href="{{lien_signature}}" style="display:inline-block; background:#0f9e6a; color:#fff; padding:14px 32px; text-decoration:none; border-radius:8px; font-weight:600; font-size:15px;">Signer ma convention</a>
  </div>
  <p>Tu trouveras &eacute;galement ci-joint le <strong>programme de formation</strong>.</p>
  <p>Une fois ta convention sign&eacute;e, tu recevras un second mail avec les modalit&eacute;s de r&egrave;glement.</p>
  <p>En cas de question, n'h&eacute;site pas &agrave; r&eacute;pondre &agrave; ce mail.</p>
  <p style="margin-top: 24px;">Bonne journ&eacute;e,<br>
  <strong>{{signature}}, {{marque}}</strong></p>
  <p style="text-align:center; margin:26px 0 0; font-size:12px;">
    <a href="{{lien_annulation}}" style="color:#8a90a2; text-decoration:underline;">Je souhaite annuler mon inscription</a>
  </p>""",
 },
 "confirmation": {
  "titre": "Inscription confirmée — texte d'origine",
  "objet": "Inscription confirmee · {{titre_formation}}",
  "corps": """  <p><strong>Bonjour {{prenom}},</strong></p>
  <p>Ta convention est sign&eacute;e et ton inscription &agrave; la formation
  <strong>&laquo; {{titre_formation}} &raquo;</strong>,
  qui aura lieu le <strong>{{dates}}</strong>, est confirm&eacute;e &mdash; merci !</p>
  <p>Tu trouveras ci-joint ta <strong>convention sign&eacute;e</strong> des deux parties.</p>
  <p>Il ne te reste plus qu'&agrave; r&eacute;gler ta formation
  (<strong>{{tarif}} &euro;</strong>, d&eacute;jeuners inclus), jusqu'&agrave; <strong>20 jours avant</strong> la formation.</p>
  <p><em>Deux options :</em></p>
  <div style="text-align:center; margin: 24px 0;">
    <a href="{{lien_paiement}}" style="display:inline-block; background:#635BFF; color:#fff; padding:14px 32px; text-decoration:none; border-radius:8px; font-weight:600; font-size:15px;">R&eacute;gler ma formation</a>
    <div style="font-size:12px; color:#8a90a2; margin-top:6px;">(paiement par carte bancaire)</div>
  </div>
  <p style="margin-bottom:8px;"><strong>Ou par virement :</strong><br>
  <span style="font-size:13px; color:#5b6172;">Motif : {{formation}} + Nom Pr&eacute;nom</span></p>
  <table style="width:100%; border-collapse:collapse; font-size:13px; margin: 8px 0 20px;">
    <tr><td style="padding:8px 10px; background:#f5f8ff; border:1px solid #e0e8fb; font-weight:600; width:120px;">Titulaire</td>
        <td style="padding:8px 10px; border:1px solid #e0e8fb;">{{organisme}}</td></tr>
    <tr><td style="padding:8px 10px; background:#f5f8ff; border:1px solid #e0e8fb; font-weight:600;">IBAN</td>
        <td style="padding:8px 10px; border:1px solid #e0e8fb;">{{iban}}</td></tr>
    <tr><td style="padding:8px 10px; background:#f5f8ff; border:1px solid #e0e8fb; font-weight:600;">BIC</td>
        <td style="padding:8px 10px; border:1px solid #e0e8fb;">{{bic}}</td></tr>
  </table>
  <p>Tu trouveras &eacute;galement en pi&egrave;ce jointe les <strong>informations d'acc&egrave;s</strong> au site de formation.</p>
  <p>Un mail de rappel te sera envoy&eacute; <strong>20 jours avant</strong> la formation avec un rappel sur les modalit&eacute;s d'acc&egrave;s.</p>
  <p>En cas de question, r&eacute;ponds simplement &agrave; ce mail.</p>
  <p style="margin-top: 24px;">Bonne journ&eacute;e,<br>
  <strong>{{signature}}, {{marque}}</strong></p>
  <p style="text-align:center; margin:26px 0 0; font-size:12px;">
    <a href="{{lien_annulation}}" style="color:#8a90a2; text-decoration:underline;">Je souhaite annuler mon inscription</a>
  </p>""",
 },
 "attente": {"titre": "Place en file d'attente — texte d'origine", "objet": "Votre demande d'inscription · {{titre_formation}}"},
 "rappel": {"titre": "Rappel J-20 — texte d'origine", "objet": "Votre formation approche · {{titre_formation}}"},
 "facture": {"titre": "Facture acquittée — texte d'origine", "objet": "Votre facture · {{titre_formation}}"},
 "attestation": {"titre": "Attestation de formation — texte d'origine", "objet": "Votre attestation · {{titre_formation}}"},
 "certificat": {"titre": "Fin de formation : attestation et certificat — texte d'origine",
                "objet": "Merci {{prenom}} ! {{documents_fin}} · {{titre_formation}}"},
 "ouverture": {"titre": "Une session est ouverte — texte d'origine",
                "objet": "Les inscriptions sont ouvertes · {{titre_formation}}"},
 "accuse-reception": {"titre": "Demande bien reçue — texte d'origine",
                "objet": "Votre demande d'inscription est bien arrivée · {{formation}}"},
 "invitation": {"titre": "Apprenant invité — texte d'origine",
                "objet": "Vous êtes invité·e · {{titre_formation}}"},
 "invitation-inscription": {"titre": "Invitation à s'inscrire — texte d'origine",
                "objet": "Vous êtes invité·e · {{titre_formation}}"},
 "relance-inscription": {"titre": "Relance du questionnaire — texte d'origine",
                "objet": "Votre inscription · {{formation}}"},
 "facture-a-regler": {"titre": "Facture à régler — texte d'origine",
                "objet": "Ta facture · {{titre_formation}}"},
 "recu": {"titre": "Reçu de versement — texte d'origine",
          "objet": "Ton reçu · {{titre_formation}}"},
}
TYPES_BLOCS = {
    "texte": {"nom": "Paragraphe", "icone": "ti-align-left",
              "aide": "Un ou plusieurs paragraphes. Laissez une ligne vide entre deux paragraphes."},
    "encadre": {"nom": "Encadré", "icone": "ti-square-rounded",
                "aide": "Un bloc sur fond coloré, pour une information qu'on ne doit pas manquer."},
    "bouton": {"nom": "Bouton", "icone": "ti-hand-click",
               "aide": "Un gros bouton cliquable et centré, pour l'action principale du mail."},
    "tableau": {"nom": "Tableau", "icone": "ti-table",
                "aide": "Deux colonnes, pour des coordonnées bancaires ou des détails pratiques."},
    "signature": {"nom": "Signature", "icone": "ti-signature",
                  "aide": "La formule de politesse et votre nom, en fin de mail."},
    "lien": {"nom": "Lien discret", "icone": "ti-link",
             "aide": "Un petit lien gris et centré, pour l'annulation par exemple."},
    "espace": {"nom": "Espace", "icone": "ti-arrows-vertical",
               "aide": "Une respiration entre deux blocs."},
    "brut": {"nom": "Texte automatique", "icone": "ti-wand",
             "aide": "Un contenu que DFM compose seul selon la situation. Ne se modifie pas."},
    # IMAGE — ajoutee pour les communications, ou le visuel compte autant que
    # le texte. Utilisable aussi dans les mails du parcours : rien ne s'y oppose.
    "image": {"nom": "Image", "icone": "ti-photo",
              "aide": "Une image pleine largeur ou centree. Elle doit etre hebergee "
                      "sur le Drive — DFM s'en charge a l'import."},
    "colonnes": {"nom": "Deux colonnes", "icone": "ti-columns-2",
                 "aide": "Une image d'un cote, du texte de l'autre. Les deux passent "
                         "l'une sous l'autre sur telephone."},
}
TONS = {"bleu": ("#f0f4ff", "#c5d4fb", "#185fa5"),
        "vert": ("#eafaf3", "#9fe1cb", "#0f6e56"),
        "orange": ("#fdf6ec", "#f5dda6", "#8a5a06"),
        "gris": ("#f7f8fb", "#e6e9f2", "#5b6172")}
COULEURS = {"vert": "#0f9e6a", "bleu": "#4f7ef8", "violet": "#635BFF",
            "orange": "#d4890a", "noir": "#2b2f3a"}
TAILLES = {"petit": "13px", "normal": "", "grand": "17px"}
def _echapper(t):
    """Pour un ATTRIBUT HTML — alt, title. Le guillemet double doit partir,
    sinon un texte contenant « " » referme l'attribut et casse la balise."""
    return (str(t or "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _riche(t):
    t = (t or "")
    t = t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"__(.+?)__", r"<u>\1</u>", t)
    t = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<em>\1</em>", t)
    # LIENS DANS LE TEXTE : [libelle](adresse). Absents jusqu'au 05/08/2026 —
    # un message de communication renvoie presque toujours quelque part, et
    # obliger a passer par un bloc bouton pour un simple lien dans une phrase
    # rendait les textes bavards.
    #
    # L'adresse est bornee a http, https et mailto : « javascript: » dans un
    # href serait sans effet dans un mail, mais l'apercu s'affiche, lui, dans
    # un navigateur.
    def _lien(m):
        cible = m.group(2).strip()
        if not re.match(r"^(https?://|mailto:)", cible, re.I):
            return m.group(1)
        return ('<a href="' + cible.replace('"', "%22")
                + '" style="color:#4f7ef8; text-decoration:underline;">' + m.group(1) + "</a>")
    t = re.sub(r"\[([^\[\]]+)\]\((https?://[^\s()]+|mailto:[^\s()]+)\)", _lien, t)
    for _ in range(4):
        neuf = re.sub(r"\[\[(#[0-9a-fA-F]{3,6})\|([^\[\]]*)\]\]",
                      r'<span style="color:\1">\2</span>', t)
        if neuf == t:
            break
        t = neuf
    return t
def _style_bloc(b):
    bouts = []
    taille = TAILLES.get(b.get("taille") or "normal", "")
    if taille:
        bouts.append("font-size:" + taille)
    if b.get("align") and b.get("align") != "gauche":
        bouts.append("text-align:" + ("center" if b["align"] == "centre" else "right"))
    if b.get("couleur_texte"):
        bouts.append("color:" + b["couleur_texte"])
    espace = b.get("espace")
    if espace == "serre":
        bouts.append("margin:6px 0")
    elif espace == "large":
        bouts.append("margin:22px 0")
    return "; ".join(bouts)
def _paragraphes(t, style=""):
    out = []
    brut = (t or "").replace("\r\n", "\n")
    morceaux = re.split(r"\n\s*\n", brut)
    for m in morceaux:
        m = m.strip("\n")
        if not m.strip():
            out.append('  <div style="height:14px"></div>')
            continue
        out.append("  <p" + (' style="' + style + '"' if style else "") + ">"
                   + _riche(m).replace("\n", "<br>") + "</p>")
    return "\n".join(out)
def html_bloc(b):
    t = b.get("type")
    if t == "texte":
        return _paragraphes(b.get("contenu"), _style_bloc(b))
    if t == "encadre":
        fond, bord, couleur = TONS.get(b.get("ton") or "orange", TONS["orange"])
        return ('  <div style="background:' + fond + '; border:1px solid ' + bord
                + '; border-radius:10px; padding:16px; margin:22px 0; color:' + couleur + ';">\n'
                + _paragraphes(b.get("contenu"), "margin:0; font-size:14px;") + "\n  </div>")
    if t == "bouton":
        couleur = COULEURS.get(b.get("couleur") or "vert", COULEURS["vert"])
        h = ('  <div style="text-align:center; margin: 28px 0;">\n'
             '    <a href="' + (b.get("lien") or "#") + '" style="display:inline-block; background:'
             + couleur + '; color:#fff; padding:14px 32px; text-decoration:none; border-radius:8px;'
             ' font-weight:600; font-size:15px;">' + _riche(b.get("libelle") or "Cliquer ici") + "</a>")
        if (b.get("sous") or "").strip():
            h += ('\n    <div style="font-size:12px; color:#8a90a2; margin-top:6px;">'
                  + _riche(b.get("sous")) + "</div>")
        return h + "\n  </div>"
    if t == "tableau":
        h = ""
        if (b.get("titre") or "").strip():
            h += "  <p style=\"margin-bottom:8px;\">" + _riche(b.get("titre")).replace("\n", "<br>") + "</p>\n"
        h += '  <table style="width:100%; border-collapse:collapse; font-size:13px; margin: 8px 0 20px;">\n'
        for ligne in (b.get("lignes") or []):
            h += ('    <tr><td style="padding:8px 10px; background:#f5f8ff; border:1px solid #e0e8fb;'
                  ' font-weight:600; width:120px;">' + _riche(ligne.get("cle") or "") + "</td>\n"
                  '        <td style="padding:8px 10px; border:1px solid #e0e8fb;">'
                  + _riche(ligne.get("valeur") or "") + "</td></tr>\n")
        return h + "  </table>"
    if t == "signature":
        return ('  <p style="margin-top: 24px;">'
                + _riche(b.get("contenu") or "").replace("\n", "<br>\n  ") + "</p>")
    if t == "lien":
        return ('  <p style="text-align:center; margin:26px 0 0; font-size:12px;">\n'
                '    <a href="' + (b.get("lien") or "#")
                + '" style="color:#8a90a2; text-decoration:underline;">'
                + _riche(b.get("libelle") or "Lien") + "</a>\n  </p>")
    if t == "espace":
        h = {"petit": "10px", "normal": "22px", "grand": "40px"}.get(b.get("hauteur") or "normal", "22px")
        return '  <div style="height:' + h + '"></div>'
    if t == "image":
        # LARGEUR ET HAUTEUR EN ATTRIBUTS, pas seulement en CSS : Outlook ignore
        # les dimensions declarees en style et affiche l'image a sa taille
        # native, ce qui fait exploser la mise en page. Meme lecon que le logo.
        src = (b.get("src") or "").strip()
        if not src:
            return ""
        largeur = str(b.get("largeur") or "560").strip() or "560"
        alt = _echapper(b.get("alt") or "")
        img = ('<img src="' + src + '" alt="' + alt + '" width="' + largeur
               + '" style="width:100%; max-width:' + largeur + 'px; height:auto; display:block;'
               ' border:0; outline:none; text-decoration:none; -ms-interpolation-mode:bicubic;'
               ' border-radius:8px;">')
        if (b.get("lien") or "").strip():
            img = '<a href="' + b["lien"].strip() + '">' + img + "</a>"
        h = '  <div style="text-align:center; margin:22px 0;">\n    ' + img
        if (b.get("legende") or "").strip():
            h += ('\n    <div style="font-size:12px; color:#8a90a2; margin-top:7px;">'
                  + _riche(b.get("legende")) + "</div>")
        return h + "\n  </div>"
    if t == "colonnes":
        # UN TABLEAU, pas du flex : Outlook ne connait ni flexbox ni grid. Les
        # cellules passent l'une sous l'autre sur telephone grace a la largeur
        # en pourcentage et au « max-width » de l'image.
        src = (b.get("src") or "").strip()
        texte = _paragraphes(b.get("contenu"), "margin:0; font-size:14px;")
        cellule_img = ""
        if src:
            cellule_img = ('<td width="45%" style="padding:0 14px 0 0; vertical-align:top;">'
                           '<img src="' + src + '" alt="' + _echapper(b.get("alt") or "")
                           + '" width="240" style="width:100%; max-width:240px; height:auto;'
                           ' display:block; border:0; border-radius:8px;"></td>')
        return ('  <table style="width:100%; border-collapse:collapse; margin:22px 0;">\n'
                '    <tr>' + cellule_img
                + '<td style="vertical-align:top;">' + texte + "</td></tr>\n  </table>")
    if t == "brut":
        return "  " + (b.get("contenu") or "")
    return ""
def html_depuis_blocs(blocs):
    return "\n".join([h for h in [html_bloc(b) for b in (blocs or [])] if h])
# LES DEUX RELANCES DEVIENNENT DES MODELES — 25/10/2026.
#
# Elles etaient ecrites EN DUR dans app.py (_mail_relance), ce qui avait trois
# consequences : on ne pouvait pas les modifier a l'ecran, elles portaient
# encore l'ancien en-tete (un filet gris de 1 pixel) au lieu de celui pose le
# 21/10, et surtout elles annoncaient LE TARIF DE LA SESSION la ou toutes les
# autres pieces de DFM annoncent le prix convenu avec la personne. Un invite y
# recevait donc une relance a 975 euros.
#
# Les blocs ci-dessous reprennent le texte d'alors, phrase pour phrase. Ce qui
# change est voulu et verifie : l'enveloppe commune, et {{tarif}} qui est le
# prix de la personne.
BLOCS_DEFAUTS = {
 "relance_signature": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu":
   "Ta demande d'inscription à la formation **« {{titre_formation}} »** ({{dates}}) est "
   "bien enregistrée, mais nous n'avons pas encore reçu ta convention signée."},
  {"type": "texte", "contenu":
   "Pour **valider définitivement ton inscription**, il te suffit de la signer en ligne, "
   "en un clic :"},
  {"type": "bouton", "libelle": "Signer ma convention", "lien": "{{lien_signature}}",
   "couleur": "vert", "sous": ""},
  {"type": "texte", "contenu":
   "En cas de question ou de changement de programme, réponds simplement à ce mail."},
  {"type": "signature", "contenu": "Bonne journée,\n**{{signature}}, {{marque}}**"},
  {"type": "lien", "libelle": "Je souhaite annuler mon inscription",
   "lien": "{{lien_annulation}}"},
 ],
 "relance_reglement": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu":
   "Ton inscription à la formation **« {{titre_formation}} »** ({{dates}}) est confirmée, "
   "mais nous n'avons pas encore reçu ton règlement."},
  {"type": "texte", "contenu":
   "Le montant est de **{{tarif}} €**, déjeuners inclus."},
  {"type": "bouton", "libelle": "Régler ma formation", "lien": "{{lien_paiement}}",
   "couleur": "violet", "sous": "(paiement par carte bancaire)"},
  {"type": "encadre", "ton": "bleu", "contenu":
   "**Par virement**\nTitulaire : {{organisme}}\nIBAN : {{iban}}\nBIC : {{bic}}\n"
   "Motif : {{formation}} + Nom Prénom"},
  {"type": "texte", "contenu":
   "*Si ton règlement vient d'être effectué, merci d'ignorer ce message.*"},
  {"type": "texte", "contenu":
   "En cas de question ou de changement de programme, réponds simplement à ce mail."},
  {"type": "signature", "contenu": "Bonne journée,\n**{{signature}}, {{marque}}**"},
  {"type": "lien", "libelle": "Je souhaite annuler mon inscription",
   "lien": "{{lien_annulation}}"},
 ],
 "signature": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "brut", "contenu": "{{intro}}"},
  {"type": "texte", "contenu": "Pour **valider ton inscription**, il te suffit de signer ta convention de formation en ligne, en un clic :"},
  {"type": "bouton", "libelle": "Signer ma convention", "lien": "{{lien_signature}}", "couleur": "vert", "sous": ""},
  {"type": "texte", "contenu": "Tu trouveras également ci-joint le **programme de formation**."},
  {"type": "texte", "contenu": "Une fois ta convention signée, tu recevras un second mail avec les modalités de règlement."},
  {"type": "texte", "contenu": "En cas de question, n'hésite pas à répondre à ce mail."},
  {"type": "signature", "contenu": "Bonne journée,\n**{{signature}}, {{marque}}**"},
  {"type": "lien", "libelle": "Je souhaite annuler mon inscription", "lien": "{{lien_annulation}}"},
 ],
 "confirmation": [
  {"type": "texte", "contenu": "**Bonjour {{prenom}},**"},
  {"type": "texte", "contenu": "Ta convention est signée et ton inscription à la formation **« {{titre_formation}} »**, qui aura lieu le **{{dates}}**, est confirmée — merci !"},
  {"type": "texte", "contenu": "Tu trouveras ci-joint ta **convention signée** des deux parties."},
  {"type": "encadre", "ton": "vert", "si": "invite", "contenu": "Tu es **invité·e par {{marque}}** : **rien à régler**. Si un message précédent t'a parlé de paiement, il ne te concerne pas."},
  {"type": "texte", "si": "payant", "contenu": "Il ne te reste plus qu'à régler ta formation (**{{tarif}} €**, déjeuners inclus), jusqu'à **20 jours avant** la formation."},
  {"type": "texte", "si": "lien_paiement", "contenu": "*Deux options :*"},
  {"type": "bouton", "si": "payant", "libelle": "Régler ma formation", "lien": "{{lien_paiement}}", "couleur": "violet", "sous": "(paiement par carte bancaire)"},
  {"type": "texte", "si": "payant", "contenu": "**Ou par virement :**\nMotif : {{formation}} + Nom Prénom"},
  {"type": "tableau", "si": "payant", "titre": "", "lignes": [
     {"cle": "Titulaire", "valeur": "{{organisme}}"},
     {"cle": "IBAN", "valeur": "{{iban}}"},
     {"cle": "BIC", "valeur": "{{bic}}"}]},
  {"type": "texte", "contenu": "Tu trouveras également en pièce jointe les **informations d'accès** au site de formation."},
  {"type": "texte", "contenu": "Un mail de rappel te sera envoyé **20 jours avant** la formation avec un rappel sur les modalités d'accès."},
  {"type": "texte", "contenu": "En cas de question, réponds simplement à ce mail."},
  {"type": "signature", "contenu": "Bonne journée,\n**{{signature}}, {{marque}}**"},
  {"type": "lien", "libelle": "Je souhaite annuler mon inscription", "lien": "{{lien_annulation}}"},
 ],
 "attente": [
  {"type": "brut", "contenu": "<p><strong>Bonjour {{prenom}},</strong></p>"},
  {"type": "brut", "contenu": "<p>Merci pour ta demande d'inscription &agrave; la formation"},
  {"type": "brut", "contenu": "<strong>&laquo; {{titre_formation}} &raquo;</strong> ({{dates}}).</p>\n  {{encadre}}\n  {{suite}}"},
  {"type": "brut", "contenu": "<p>Nous organisons r&eacute;guli&egrave;rement de nouvelles sessions. Si tu pr&eacute;f&egrave;res &ecirc;tre positionn&eacute; sur une date ult&eacute;rieure,\n  dis-le-nous simplement en r&eacute;pondant &agrave; ce mail.</p>"},
  {"type": "brut", "contenu": "<p>N'h&eacute;site pas &agrave; nous &eacute;crire &agrave; <a href=\"mailto:{{mail_contact}}\">{{mail_contact}}</a> pour toute question.</p>"},
  {"type": "brut", "contenu": "<p style=\"margin-top: 24px;\">Bien &agrave; toi,<br>"},
  {"type": "brut", "contenu": "<strong>{{signature}}, {{marque}}</strong></p>"},
 ],
 "rappel": [
  {"type": "brut", "contenu": "<p><strong>Bonjour {{prenom}},</strong></p>"},
  {"type": "brut", "contenu": "<p>Ta formation <strong>&laquo; {{titre_formation}} &raquo;</strong> arrive &agrave; grands pas !</p>"},
  {"type": "brut", "contenu": "<p>Voici les informations pour pr&eacute;parer au mieux ton arriv&eacute;e :</p>"},
  {"type": "brut", "contenu": "<ul style=\"padding-left:20px;margin:14px 0;\">\n    <li style=\"margin-bottom:8px;\"><strong>Adresse</strong> : {{lieu}}</li>\n    <li style=\"margin-bottom:8px;\"><strong>Accueil</strong> &agrave; partir de 8h30, avec petit d&eacute;jeuner</li>\n    <li style=\"margin-bottom:8px;\"><strong>D&eacute;but de la formation</strong> &agrave; 9h00</li>\n    <li style=\"margin-bottom:8px;\">Le <strong>d&eacute;jeuner est inclus</strong> (restaurant &agrave; quelques m&egrave;tres du centre)</li>\n    <li style=\"margin-bottom:8px;\">Si tu pr&eacute;f&egrave;res apporter ton repas, tu pourras le r&eacute;chauffer sur place</li>\n    <li style=\"margin-bottom:8px;\"><strong>Fin de la formation</strong> aux alentours de 17h00</li>\n    <li>Tu trouveras <strong>en pi&egrave;ces jointes</strong> les informations pratiques pour te rendre sur le lieu de formation, ainsi que quelques articles int&eacute;ressants &agrave; lire avant de venir</li>"},
  {"type": "brut", "contenu": "</ul>{{bloc_reglement}}"},
  {"type": "brut", "contenu": "<p>En cas de question, r&eacute;ponds simplement &agrave; ce mail.</p>"},
  {"type": "brut", "contenu": "<p style=\"margin-top: 24px;\">Bonne semaine et &agrave; tr&egrave;s bient&ocirc;t,<br>"},
  {"type": "brut", "contenu": "<strong>{{signature}}, {{marque}}</strong></p>"},
 ],
 "facture": [
  {"type": "brut", "contenu": "<p><strong>Bonjour {{prenom}},</strong></p>"},
  {"type": "brut", "contenu": "<p>Nous avons bien re&ccedil;u ton r&egrave;glement pour la formation"},
  {"type": "brut", "contenu": "<strong>&laquo; {{titre_formation}} &raquo;</strong> &mdash; merci !</p>"},
  {"type": "brut", "contenu": "<p>Tu trouveras ci-joint ta <strong>facture acquitt&eacute;e</strong>.</p>"},
  {"type": "brut", "contenu": "<p>Nous te donnons rendez-vous le <strong>{{dates}}</strong>. Un mail de rappel avec les modalit&eacute;s d'acc&egrave;s te parviendra 20 jours avant la formation.</p>"},
  {"type": "brut", "contenu": "<p>En cas de question, r&eacute;ponds simplement &agrave; ce mail.</p>"},
  {"type": "brut", "contenu": "<p style=\"margin-top: 24px;\">Bonne journ&eacute;e,<br>"},
  {"type": "brut", "contenu": "<strong>{{signature}}, {{marque}}</strong></p>"},
 ],
 "attestation": [
  {"type": "brut", "contenu": "<p><strong>Bonjour {{prenom}},</strong></p>"},
  {"type": "brut", "contenu": "<p>Merci d'avoir particip&eacute; &agrave; la formation"},
  {"type": "brut", "contenu": "<strong>&laquo; {{titre_formation}} &raquo;</strong>. Ce fut un plaisir de te compter parmi nous.</p>"},
  {"type": "brut", "contenu": "<p>Tu trouveras ci-joint ton <strong>attestation de formation</strong>, &agrave; conserver pour ton dossier\n  de formation continue.</p>"},
  # Le certificat, quand la formation en a un et qu'il est joint — 08/11/2026.
  # La balise « certificat » n'est posee que par l'envoi des attestations.
  {"type": "brut", "si": "certificat", "contenu": "<p>Tu trouveras aussi ton <strong>certificat</strong> de fin de formation.</p>"},
  {"type": "brut", "contenu": "<p>Si tu as des questions sur les cas abord&eacute;s pendant ces deux jours, ou si tu souhaites un avis\n  sur une situation clinique, n'h&eacute;site pas &agrave; m'&eacute;crire &mdash; je reste disponible.</p>"},
  {"type": "brut", "contenu": "<p>De nouvelles sessions et d'autres formations sont r&eacute;guli&egrave;rement propos&eacute;es.\n  Nous te tiendrons inform&eacute;.</p>"},
  {"type": "brut", "contenu": "<p style=\"margin-top: 24px;\">Bien &agrave; toi,<br>"},
  {"type": "brut", "contenu": "<strong>{{signature}}, {{marque}}</strong></p>"},
  # LA VOIE DE RECLAMATION, VISIBLE. C'etait une phrase grise de 13 px collee
  # sous la signature : illisible, et personne ne la voyait. L'indicateur 31
  # demande que la voie de reclamation soit PORTEE A LA CONNAISSANCE du
  # beneficiaire — une mention qu'on ne voit pas ne la porte a la connaissance
  # de personne. D'ou un encadre titre, a la taille du reste du message.
  # Construit en TABLE et non en div : Outlook ignore les bordures et le fond
  # d'un div, et le bloc y apparaitrait sans son cadre.
  {"type": "brut", "contenu": "<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" style=\"margin-top:26px;border-collapse:collapse;\"><tr><td style=\"border:1px solid #dbe1f0;border-left:4px solid #4f7ef8;border-radius:8px;padding:15px 18px;background:#f7f9ff;\">"},
  {"type": "brut", "contenu": "<p style=\"margin:0 0 7px;font-size:15px;font-weight:bold;color:#1a1d2e;\">R&eacute;clamation</p>"},
  {"type": "brut", "contenu": "<p style=\"margin:0 0 12px;font-size:14px;line-height:1.55;color:#3d4250;\">Une remarque, une insatisfaction sur le d&eacute;roulement de cette formation ? Dis-le-nous : nous accusons r&eacute;ception et te r&eacute;pondons sous <strong>{{delai_reclamation}} jours</strong>.</p>"},
  {"type": "brut", "contenu": "<p style=\"margin:0;\"><a href=\"{{lien_reclamation}}\" style=\"display:inline-block;background:#4f7ef8;color:#ffffff;text-decoration:none;font-size:14px;font-weight:bold;padding:10px 20px;border-radius:7px;\">Adresser une r&eacute;clamation</a></p>"},
  {"type": "brut", "contenu": "</td></tr></table>"},
 ],
 # LE MAIL DU LENDEMAIN. Trois choses, dans cet ordre : remercier, remettre
 # les documents, donner envie de revenir — puis demander l'avis, avec un
 # bouton qu'on ne peut pas manquer. Le code promo est ecrit en dur : c'est un
 # texte, Franck le change dans l'editeur de modeles s'il change de code.
 # « satisfaction_a_faire » et « satisfaction_faite » sont posees par l'envoi :
 # on ne supplie pas quelqu'un qui a deja repondu, on le remercie.
 "certificat": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu": "Un immense merci pour ta présence à la formation **« {{titre_formation}} »**. Ce fut un vrai plaisir de partager ces journées avec toi."},
  # Avec ou sans certificat : la formation n'en a pas toujours un.
  {"type": "texte", "si": "certificat", "contenu": "Tu trouveras ci-joint ton **certificat de fin de formation**, ainsi que ton **attestation de formation**, à conserver pour ton dossier de formation continue."},
  {"type": "texte", "si": "sans_certificat", "contenu": "Tu trouveras ci-joint ton **attestation de formation**, à conserver pour ton dossier de formation continue."},
  {"type": "texte", "contenu": "Et si un cas te pose question dans les semaines qui viennent, écris-moi : je reste disponible."},
  # UN ENCADRE DISCRET — 08/11/2026, Franck : « démesurément grand ». Une ligne
  # de texte et le code a cote, rien de plus. « remise_fidelite » n'est posee
  # que si l'organisme a ce code ACTIF : jamais dans un mail de DSF, et plus
  # du tout le jour ou le code est desactive.
  {"type": "brut", "si": "remise_fidelite", "contenu": "<table role=\"presentation\" cellpadding=\"0\" cellspacing=\"0\" border=\"0\" width=\"100%\" style=\"margin:18px 0;border-collapse:collapse;\"><tr><td style=\"background:#f5f8ff;border:1px solid #e0e8fb;border-radius:8px;padding:10px 14px;font-size:14px;line-height:1.5;color:#1a1d2e;\">"
                              "Pour ta prochaine formation chez {{marque}}&nbsp;: <strong>10&nbsp;% de remise</strong> avec le code "
                              "<span style=\"display:inline-block;border:1px dashed #4f7ef8;border-radius:5px;background:#ffffff;padding:1px 8px;font-family:'Courier New',Courier,monospace;font-weight:bold;letter-spacing:1px;color:#1a1d2e;\">REMISE10</span>"
                              " &middot; <a href=\"https://smileclubformations.com\" style=\"color:#4f7ef8;\">les prochaines dates</a>"
                              "</td></tr></table>"},
  {"type": "texte", "si": "satisfaction_a_faire", "contenu": "**Une dernière chose, et elle compte énormément pour nous.** Pourrais-tu prendre deux minutes pour nous dire ce que tu as pensé de ces journées ? Chaque réponse est lue, une par une : c'est grâce à elles que la prochaine session sera encore meilleure."},
  {"type": "bouton", "si": "satisfaction_a_faire", "libelle": "Je donne mon avis", "lien": "{{lien_satisfaction}}", "couleur": "vert", "sous": "Deux minutes, promis. Merci du fond du cœur."},
  {"type": "texte", "si": "satisfaction_faite", "contenu": "Merci aussi d'avoir pris le temps de répondre au questionnaire de satisfaction : chaque réponse est lue, et la tienne compte."},
  {"type": "signature", "contenu": "À très bientôt,\n**{{signature}}, {{marque}}**"},
  # LA VOIE DE RECLAMATION, DISCRETE MAIS LISIBLE — 08/11/2026, Franck : le
  # cadre bleu etait « TROP visible ». Une ligne sous un filet, en 13 px gris
  # fonce : l'indicateur 31 veut qu'elle soit portee a la connaissance du
  # stagiaire, pas qu'elle soit mise en avant.
  {"type": "brut", "contenu": "<p style=\"margin:26px 0 0;padding-top:12px;border-top:1px solid #e5e8f0;font-size:13px;line-height:1.5;color:#5b6172;\">Une remarque ou une insatisfaction sur cette formation&nbsp;? <a href=\"{{lien_reclamation}}\" style=\"color:#5b6172;text-decoration:underline;\">Adresser une r&eacute;clamation</a> &mdash; nous r&eacute;pondons sous {{delai_reclamation}} jours.</p>"},
 ],
 # LA LISTE D'ATTENTE D'OUVERTURE — 29/11/2026. Au vouvoiement, comme les
 # autres textes fournis avec DFM. Il ne part jamais seul : Franck le relit a
 # l'ecran Listes d'attente, puis clique.
 "ouverture": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu": "Vous nous aviez demandé d'être prévenu·e de la prochaine session de la formation **« {{titre_formation}} »**. C'est le moment : les inscriptions sont ouvertes."},
  {"type": "encadre", "ton": "bleu", "contenu": "**{{dates}}**\n{{lieu_court}}"},
  {"type": "bouton", "libelle": "Je m'inscris", "lien": "{{lien_inscription}}", "couleur": "vert", "sous": ""},
  {"type": "texte", "contenu": "Les places sont limitées et attribuées dans l'ordre des inscriptions."},
  {"type": "texte", "contenu": "Si cette date ne vous convient pas, répondez simplement à ce message : nous vous garderons informé·e de la suivante."},
  {"type": "signature", "contenu": "À bientôt,\n**{{signature}}, {{marque}}**"},
 ],
 # CE MAIL EST LE FILET DE SECURITE DE L'INSCRITE. Sa derniere phrase n'est pas
 # une politesse : c'est elle qui fait de chaque inscrite une deuxieme paire
 # d'yeux. Le 18/10/2026, Talia GUEZ est restee un jour sans fiche et n'avait
 # AUCUNE trace de son inscription — donc aucune raison de relancer.
 "accuse-reception": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu": "Nous avons bien reçu votre demande d'inscription à la formation **« {{titre_formation}} »** du **{{dates}}**."},
  # LA SUITE ANNONCEE DEPEND DE LA SITUATION — 08/11/2026. Une seule de ces
  # phrases part ; voir accuser_reception.situation.
  {"type": "texte", "si": "situation_convention", "contenu": "Vous recevrez votre **convention de formation à signer** dans les prochains jours."},
  {"type": "texte", "si": "situation_attente", "contenu": "Cette session est **complète** : votre demande est inscrite sur la **liste d'attente**. Nous vous préviendrons dès qu'une place se libère, ou nous vous proposerons la prochaine date."},
  {"type": "texte", "si": "situation_recontact", "contenu": "Comme vous le souhaitez, **nous vous recontactons** très prochainement pour en parler, avant toute inscription."},
  {"type": "texte", "si": "situation_validation", "contenu": "Votre demande va être **étudiée** : nous revenons vers vous rapidement pour la suite."},
  {"type": "texte", "si": "situation_inconnue", "contenu": "Nous revenons vers vous très rapidement avec la suite."},
  {"type": "encadre", "ton": "bleu", "contenu": "Si rien ne vous parvient **d'ici une semaine**, répondez simplement à ce message : c'est qu'il y a eu un souci de notre côté."},
  {"type": "signature", "contenu": "À bientôt,\n**{{signature}}, {{marque}}**"},
 ],
 # PAS DE {{prenom}} DANS CE MODELE : au moment ou ce mail part, on ne connait
 # que l'adresse. Le nom, la fonction et les contraintes alimentaires, c'est le
 # formulaire qui les recueillera — c'est tout l'objet du mail.
 "invitation-inscription": [
  {"type": "texte", "contenu": "Bonjour,"},
  {"type": "texte", "contenu": "Nous avons le plaisir de vous convier à la formation **« {{titre_formation}} »**, qui se tiendra le **{{dates}}**."},
  {"type": "encadre", "ton": "vert", "contenu": "Vous êtes **cordialement invité·e par {{marque}}** : **aucun règlement** ne vous sera demandé, et la convention que vous signerez portera un montant de **zéro euro**."},
  {"type": "texte", "contenu": "Il reste un formulaire à remplir pour finaliser votre inscription : c'est lui qui nous donne ce dont nous avons besoin pour établir votre convention, la feuille d'émargement et votre attestation."},
  {"type": "bouton", "libelle": "Remplir mon inscription", "lien": "{{lien_inscription}}", "couleur": "vert", "sous": "(deux minutes, rien à régler)"},
  {"type": "texte", "contenu": "Ensuite, tout se déroule normalement : convention de formation, informations pratiques, questionnaires et attestation de fin de formation."},
  {"type": "texte", "contenu": "En cas de question, répondez simplement à ce mail."},
  {"type": "signature", "contenu": "Au plaisir de vous accueillir,\n**{{signature}}, {{marque}}**"},
 ],
 # LA FACTURE A REGLER — 25/10/2026. Au tutoiement, comme le texte de la
 # facture acquittee dont elle est la jumelle : les deux partent au meme
 # praticien, selon qu'il a paye ou non.
 "facture-a-regler": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu": "Tu trouveras ci-joint **ta facture** pour la formation **« {{titre_formation}} »**."},
  {"type": "texte", "contenu": "Elle porte le montant convenu, **{{tarif}} €**, TVA non applicable. Elle n'est pas encore acquittée : c'est ton règlement qui la soldera."},
  {"type": "encadre", "ton": "bleu", "contenu": "**Par virement**\nIBAN : {{iban}}\nBIC : {{bic}}\nAu nom de : {{organisme}}\nMotif : {{formation}} + ton nom"},
  {"type": "texte", "contenu": "Chaque versement que tu feras donnera lieu à un reçu ; la facture, elle, reste celle-ci et ne change pas."},
  {"type": "texte", "contenu": "En cas de question, réponds simplement à ce mail."},
  {"type": "signature", "contenu": "Bonne journée,\n**{{signature}}, {{marque}}**"},
 ],
 # LE RECU — 16/12/2026. Au tutoiement, comme la facture a regler dont il est
 # la suite. Deux encadres exclusifs : le compte solde, ou ce qu'il reste.
 "recu": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu": "Nous avons bien reçu ton versement de **{{montant_versement}} €** du {{versement_le}} pour la formation **« {{titre_formation}} »**. Merci !"},
  {"type": "encadre", "ton": "vert", "si": "compte_solde", "contenu": "**Ton compte est soldé** : la totalité de la somme a été réglée, aucun autre versement n'est attendu."},
  {"type": "encadre", "ton": "bleu", "si": "reste_a_regler", "contenu": "Il reste **{{reste_a_regler}} €** à régler, avant le début du dernier module."},
  {"type": "texte", "contenu": "Tu trouveras ci-joint **ton reçu**. Il atteste ce paiement ; ta facture, elle, reste celle que tu as déjà reçue."},
  {"type": "texte", "contenu": "En cas de question, réponds simplement à ce mail."},
  {"type": "signature", "contenu": "Bonne journée,\n**{{signature}}, {{marque}}**"},
 ],
 # LA RELANCE DU QUESTIONNAIRE — 25/10/2026. Au vouvoiement, comme les autres
 # textes fournis avec DFM : c'est le texte de n'importe quel organisme, et
 # celui que Franck tutoie est un MODELE rattache a sa formation.
 #
 # « si: date_limite » : sans date limite sur la session, la phrase entiere
 # disparait plutot que de devenir « avant le . ».
 "relance-inscription": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu": "Nous n'avons pas encore reçu votre formulaire d'inscription à **« {{titre_formation}} »**."},
  {"type": "texte", "contenu": "C'est la seule chose qui manque de votre côté, et il se remplit en deux minutes."},
  {"type": "bouton", "libelle": "Remplir mon inscription", "lien": "{{lien_inscription}}", "couleur": "vert", "sous": ""},
  {"type": "texte", "si": "date_limite", "contenu": "Réponse attendue avant le {{date_limite}}."},
  {"type": "texte", "contenu": "En cas de question, répondez simplement à ce mail."},
  {"type": "signature", "contenu": "Bien à vous,\n**{{signature}}, {{marque}}**"},
 ],
 "invitation": [
  {"type": "texte", "contenu": "Bonjour **{{prenom}}**,"},
  {"type": "texte", "contenu": "Nous avons le plaisir de vous convier à la formation **« {{titre_formation}} »**, qui se tiendra le **{{dates}}**."},
  {"type": "encadre", "ton": "vert", "contenu": "Vous êtes **cordialement invité·e par {{marque}}** : **aucune démarche de règlement** n'est à effectuer de votre part.\nSi vous avez reçu un message mentionnant des modalités de paiement, il ne vous concerne pas."},
  {"type": "texte", "contenu": "Tout le reste se déroule normalement : convention de formation, feuille d'émargement, questionnaires et attestation de fin de formation."},
  {"type": "texte", "contenu": "En cas de question, répondez simplement à ce mail."},
  {"type": "signature", "contenu": "Au plaisir de vous accueillir,\n**{{signature}}, {{marque}}**"},
 ],
}
def expediteur(fiche_session=None):
    """L'adresse d'ou part le mail, selon l'ORGANISME actif.

    Sans cela, Gmail met l'adresse du compte connecte — smileclubformations —
    sur TOUS les mails. Un praticien inscrit chez DSF recevrait sa convention
    depuis l'adresse de Smileclub. Deux entites juridiques, deux Qualiopi :
    l'expediteur n'est pas un detail cosmetique.

    L'adresse doit avoir ete declaree dans Gmail (« Envoyer des e-mails en tant
    que ») et verifiee. Sinon Gmail refuse l'envoi — on prefere ce refus franc
    a un mail parti sous la mauvaise identite.

    Rend "" si rien n'est connu : Gmail reprend alors son comportement
    d'origine, celui d'avant cette fonction."""
    S = fiche_session
    if S is None:
        try:
            import sessions as _s
            S = _s.COMMUN
        except Exception:
            return ""
    adresse = str((S or {}).get("mail_contact") or "").strip()
    if not adresse or "@" not in adresse:
        return ""
    nom = str((S or {}).get("marque") or (S or {}).get("organisme") or "").strip()
    if not nom:
        return adresse
    # Le nom affiche est encode : un accent brut dans un en-tete casse le mail.
    from email.header import Header
    return str(Header(nom, "utf-8")) + " <" + adresse + ">"


def charger():
    try:
        with open(_FICHIER, encoding="utf-8") as f:
            tout = json.load(f)
    except Exception:
        tout = {}
    return tout if isinstance(tout, dict) else {}
def enregistrer(tout):
    import fichiers
    fichiers.ecrire(_FICHIER, tout)
def lister(usage=None):
    tout = charger()
    sortie = []
    for cle, fiche in tout.items():
        if usage and fiche.get("usage") != usage:
            continue
        f = dict(fiche)
        f["id"] = cle
        sortie.append(f)
    sortie.sort(key=lambda x: (x.get("titre") or "").lower())
    return sortie
def modele(identifiant):
    if not identifiant:
        return None
    f = charger().get(identifiant)
    if not f:
        return None
    g = dict(f)
    g["id"] = identifiant
    return g
def defaut(usage):
    f = DEFAUTS.get(usage)
    if not f:
        return None
    g = dict(f)
    g["id"] = ""
    g["usage"] = usage
    g["blocs"] = [dict(b) for b in BLOCS_DEFAUTS.get(usage, [])]
    g.pop("corps", None)
    return g
def nouvel_id(usage, titre):
    base = re.sub(r"[^a-z0-9]+", "-", (titre or usage).lower()).strip("-") or usage
    base = usage + "-" + base
    tout = charger()
    if base not in tout:
        return base
    n = 2
    while (base + "-" + str(n)) in tout:
        n += 1
    return base + "-" + str(n)
def sauver(identifiant, fiche):
    tout = charger()
    if not identifiant:
        identifiant = nouvel_id(fiche.get("usage") or "mail", fiche.get("titre"))
    fiche = dict(fiche)
    fiche["modifie_le"] = _datetime.now().strftime("%d/%m/%Y %H:%M")
    tout[identifiant] = fiche
    enregistrer(tout)
    return identifiant
def supprimer(identifiant):
    tout = charger()
    if identifiant in tout:
        del tout[identifiant]
        enregistrer(tout)
        return True
    return False
def pour_formation(code_formation, usage):
    try:
        from sessions import FORMATIONS
        ref = (FORMATIONS.get(code_formation) or {}).get("modele_mail_" + usage)
    except Exception:
        ref = None
    if ref:
        f = modele(ref)
        if f:
            return f
    return defaut(usage)
def _jours_de(S):
    """Les journees de la session, mises en forme pour un document.

    Rend un dictionnaire vide plutot que de lever : une balise absente vaut
    mieux qu'un mail qui ne part pas.
    """
    try:
        import jours as _J
        r = _J.resume(S or {})
        if not r["jours"]:
            return {}
        # LES MODULES D'UN CYCLE — 24/10/2026. Une formation de deux jours n'en a
        # pas, et la balise reste vide : un courriel de cycle et un courriel de
        # session courte se servent du MEME modele, et seule la fiche change.
        lignes = []
        for m in (r.get("modules") or []):
            tete = "%d · %s" % (m.get("numero") or 0, m.get("titre") or "")
            lignes.append("<b>%s</b> — %s" % (tete, m.get("texte") or "dates à venir"))
        # LE NOMBRE DE MODULES ET LEUR DUREE, EN LETTRES — 24/10/2026. « cinq
        # modules de trois jours » etait ecrit en dur dans le courriel 01 : juste
        # pour le cycle 2027, faux pour un cycle a quatre modules, et personne ne
        # l'aurait vu. En lettres, comme nb_journees, parce que c'est ainsi que la
        # phrase se lit.
        mods = r.get("modules") or []
        memes = len({m.get("nb") for m in mods}) == 1 if mods else False
        return {
            "date_debut": _J._d(r["date_debut"]).strftime("%d/%m/%Y"),
            "date_fin": _J._d(r["date_fin"]).strftime("%d/%m/%Y"),
            "jours_formation": "<br>".join(r["detail"]),
            "nb_jours": str(r["nb"]),
            "nb_journees": _J.en_lettres(r["nb"]),
            "modules": "<br>".join(lignes),
            "nb_modules": _J.en_lettres(len(mods)) if mods else "",
            "jours_par_module": _J.en_lettres(mods[0]["nb"]) if memes else "",
            # LE PREMIER MODULE, SEUL ET EN TOUTES LETTRES — 25/10/2026. Le kit
            # de demarrage et les convocations parlent d'UN module, pas des
            # cinq : « du mercredi 6 au vendredi 8 janvier 2027 ». Sans cette
            # balise, la date du premier jour s'ecrivait en dur, et le texte
            # etait a reecrire chaque annee. Vide pour une formation sans
            # modules, ou {{dates}} dit deja tout.
            "premier_module": (mods[0].get("texte") or "") if mods else "",
            "duree_texte": "%s heures" % r["duree"],
        }
    except Exception:
        return {}


def _date_limite(S):
    """La date avant laquelle repondre, en toutes lettres. "" si aucune.

    POURQUOI SUR LA SESSION ET NON DANS LE TEXTE — 24/10/2026. « avant le
    7 novembre » ecrit en dur dans un modele serait a reecrire a chaque session,
    et finirait un jour par partir avec la date de l'an dernier. La fiche de
    session la porte, le modele ne porte que la balise.
    """
    brut = str((S or {}).get("date_limite") or "").strip()
    if not brut:
        return ""
    try:
        import jours as _J
        d = _J._d(brut)
        return _J._jour(d) if d else brut
    except Exception:
        return brut


def _lien_inscription(S):
    """Le formulaire public de CETTE session, ou "". Aucun reseau.

    Meme calcul que l'ecran de session, et pour la meme raison : le lien se
    calcule, il ne se stocke pas. Rien a creer a la naissance d'une session,
    rien a reparer si l'adresse du site change. Une session CLIENT n'en a pas :
    ses participants sont saisis par le centre.
    """
    base = str((S or {}).get("url_signature") or "").strip().rstrip("/")
    code = str((S or {}).get("code") or "").strip()
    if not base or not code:
        return ""
    try:
        import sessions as _s
        if _s.est_client(code):
            return ""
        org = _s.organisme_de(code) or ""
    except Exception:
        org = ""
    if not org:
        return ""
    return "%s/inscription.html?of=%s&s=%s" % (base, org, code)


def _lien_renoncer(ligne, S):
    """Un message tout pret de renoncement, vers la boite de l'organisme.

    POURQUOI UN « mailto » ET PAS UN BOUTON QUI ENVOIE — 23/10/2026. Un bouton
    dans un courriel n'envoie rien tout seul : il faudrait une page, donc une
    adresse publique, donc un formulaire a tenir. Le lien ouvre la messagerie du
    destinataire avec le message deja ecrit, et la personne appuie sur Envoyer.
    Limite connue, assumee par Franck : quelques webmails de bureau mal
    configures n'ouvrent pas ces liens.

    LE NOM VOYAGE DANS L'OBJET, correctement encode : c'est ce qui permet de
    voir qui renonce sans ouvrir le message, dans une boite qui en recoit vingt.
    """
    import urllib.parse
    qui = ((ligne or {}).get("prenom") or "").strip()
    nom = ((ligne or {}).get("nom") or "").strip()
    complet = (qui + " " + nom).strip()
    formation = str((S or {}).get("nom_formation") or "").strip()
    contact = str((S or {}).get("mail_contact") or "").strip()
    if not contact:
        return ""
    objet = "%s%s ne souhaite plus s'inscrire" % (
        (formation + " — ") if formation else "", complet or "Un praticien")
    corps = ("Bonjour,\n\nJe ne souhaite plus m'inscrire%s.\n\n%s\n"
             % ((" à " + formation) if formation else "", complet))
    return "mailto:%s?%s" % (contact, urllib.parse.urlencode(
        {"subject": objet, "body": corps}, quote_via=urllib.parse.quote))


def _couleur_filet(S):
    """(couleur unie, degre) du filet de l'en-tete, pour CET organisme.

    LA COULEUR UNIE EST LE REPLI D'OUTLOOK, le degrade est pour les autres :
    voir ENVELOPPE. Les deux se lisent dans le profil de l'organisme —
    « couleur_mail » et « degrade_mail » — pour qu'un second organisme ait les
    siennes sans qu'on touche au gabarit.

    SANS RIEN DANS LE PROFIL, on retombe sur la couleur d'accent de
    l'organisme, celle qui colore deja ses ecrans. Jamais sur une couleur
    ecrite en dur ici : un filet aux couleurs de Smileclub dans un mail de DSF
    serait une faute, pas un detail.
    """
    defaut = "#4B6BCD"
    try:
        import profil
        import sessions as _s
        ident = _s.organisme_de((S or {}).get("code") or "") or ""
        fiche = profil.charger(ident) or {}
    except Exception:
        fiche = {}
    couleur = (fiche.get("couleur_mail") or fiche.get("couleur") or defaut).strip()
    degrade = (fiche.get("degrade_mail") or "").strip() or "none"
    return couleur, degrade


def encadre_reglement_rappel(S, ligne):
    """L'encadre « reglement » du rappel avant la formation, ou None s'il n'a pas lieu.

    Rend {"titre", "phrase", "carte"} : les deux lignes du haut de l'encadre, et
    si le bouton de paiement par carte a sa place.

    UNE FORMATION ORDINAIRE NE CHANGE PAS D'UN CARACTERE : « Merci de le
    finaliser avant la formation (975 €, dejeuners inclus) », a qui n'a pas
    regle.

    UN CYCLE A MODULES, SI — 14/11/2026, demande de Franck pour Esthetique 360.
    Le texte des formations courtes y etait faux deux fois : la convention dit
    « a solder avant le debut du DERNIER module », et non avant la formation ;
    et une personne qui avait deja verse une partie relisait la somme entiere.
    Pour un cycle, l'encadre dit donc LE RESTE A PAYER et la date du dernier
    module, et il disparait quand tout est solde. Le bouton carte, qui encaisse
    la somme entiere, ne reste que pour qui n'a encore rien verse.
    """
    import suivi as _suivi
    du = _suivi.montant_attendu(ligne, (S or {}).get("tarif"))
    mods = (S or {}).get("modules") or []
    if not mods:
        if (ligne.get("paiement_recu_le") or "").strip() or du <= 0:
            return None
        texte = ("%d" % du) if du == int(du) else ("%.2f" % du)
        return {"titre": "Ton r&egrave;glement ne nous est pas encore parvenu.",
                "phrase": "Merci de le finaliser avant la formation (%s &euro;, "
                          "d&eacute;jeuners inclus)." % texte,
                "carte": True}
    reste = _suivi.solde(ligne, (S or {}).get("tarif"))
    if reste <= 0:
        return None
    import convention as _cv
    import jours as _J
    jours_dernier = (mods[-1] or {}).get("jours") or []
    d = _J._d(jours_dernier[0]) if jours_dernier else None
    quand = (" (%s)" % _J._jour(d)) if d else ""
    return {"titre": "Ton r&egrave;glement n'est pas encore sold&eacute;.",
            "phrase": "Il reste <strong>%s &euro;</strong> &agrave; r&eacute;gler, &agrave; "
                      "solder avant le d&eacute;but du dernier module%s."
                      % (_cv._euros(reste), quand),
            "carte": _suivi.total_verse(ligne) <= 0}


def _tarif_de(ligne, S):
    """Le montant du par CETTE personne, en texte, pour la balise {{tarif}}.

    AVEC SON SEPARATEUR DE MILLIERS — 24/10/2026 : « 6 000 € » et non
    « 6000 € ». Meme regle que la convention, au meme endroit (convention._euros)
    pour que les deux ne divergent pas. Les formations courtes etant toutes sous
    mille euros, aucun mail en service ne change.
    """
    try:
        import suivi as _suivi
        v = _suivi.montant_attendu(ligne or {}, (S or {}).get("tarif"))
    except Exception:
        return str((ligne or {}).get("montant_du") or (S or {}).get("tarif") or "")
    try:
        import convention as _cv
        return _cv._euros(v)
    except Exception:
        return ("%d" % v) if float(v) == int(v) else ("%.2f" % v)


def _bloc_retenu(bloc, contexte):
    """Un bloc marque « si » ne part qu'au bon destinataire.

    POURQUOI CE MECANISME EXISTE — 18/10/2026. Le mail 2 disait « il ne te
    reste plus qu'a regler ta formation (975 euros) », bouton de paiement et
    IBAN compris. Il est parti tel quel a CINQ invites, a qui l'on ne demande
    rien. Mettre le tarif a zero n'aurait pas suffi : c'est la phrase entiere
    qui n'a rien a faire dans leur courrier.

    « si: payant » disparait pour un invite, « si: invite » n'apparait que pour
    lui. Un bloc sans « si » part a tout le monde — donc tous les modeles
    existants, et tous ceux que Franck ecrira sans y penser, se comportent
    exactement comme avant.
    """
    # UN BOUTON SANS DESTINATION DISPARAIT — 08/11/2026. « Regler ma
    # formation » vers un lien vide menerait nulle part : c'est le cas de
    # quiconque doit un autre prix que celui du lien Stripe de la session. Le
    # virement, ecrit juste a cote dans tous les modeles, reste.
    if (bloc or {}).get("type") == "bouton" and "{{" in str(bloc.get("lien") or ""):
        if not remplacer(bloc.get("lien"), contexte or {}).strip():
            return False
    si = str((bloc or {}).get("si") or "").strip().lower()
    if not si:
        return True
    invite = str((contexte or {}).get("est_invite") or "") == "1"
    if si == "payant":
        return not invite
    if si == "invite":
        return invite
    # UNE BALISE VIDE EMPORTE SA PHRASE — 25/10/2026. « si: date_limite » garde
    # le bloc seulement quand la session porte une date limite : sans cela, une
    # session qui n'en a pas verrait partir « Reponse attendue avant le . ».
    # C'est le meme principe que « payant » : ce n'est pas la valeur qu'il faut
    # vider, c'est la phrase entiere qu'il faut retirer.
    #
    # UN « si » QUI NE NOMME AUCUNE BALISE GARDE LE BLOC, comme avant : une
    # faute de frappe dans un modele ne doit pas faire disparaitre un
    # paragraphe en silence.
    if si in (contexte or {}):
        return bool(str((contexte or {}).get(si) or "").strip())
    return True


def contexte(S, ligne=None, extras=None):
    ligne = ligne or {}
    def n(v):
        return "" if v is None else str(v)
    prenom = n(ligne.get("prenom")).strip()
    nom = n(ligne.get("nom")).strip().upper()
    c = {
        "prenom": prenom,
        "nom": nom,
        "nom_prenom": (prenom + " " + nom).strip(),
        "mail": n(ligne.get("mail")).strip(),
        "ville": n(ligne.get("ville")),
        # L'INTITULE COURT, CORRECTEMENT ACCENTUE — 25/10/2026. « nom_formation »
        # ne sert pas qu'a l'affichage : il fabrique le nom de l'onglet du
        # classeur et sert de cle aux signatures cote Supabase. Le corriger
        # orphelinerait des donnees. « nom_court » est donc un champ a part, pour
        # la seule lecture humaine — meme raison que « lieu_court », et il
        # retombe sur l'intitule quand il est vide, donc rien ne change pour les
        # formations qui ne le remplissent pas.
        "formation": n(S.get("nom_court") or S.get("nom_formation")),
        "titre_formation": n(S.get("titre_complet") or S.get("nom_formation")),
        "dates": n(S.get("date_texte")),
        "horaires": n(S.get("horaires")),
        "lieu": n(S.get("adresse")),
        # LE LIEU EN UNE PHRASE, qui retombe sur l'adresse complete s'il n'a
        # pas ete rempli : un modele qui porte {{lieu_court}} reste utilisable
        # par une formation qui n'a pas renseigne la forme courte.
        "lieu_court": n(S.get("lieu_court") or S.get("adresse")),
        # LA DATE LIMITE DE REPONSE, portee par la session. Vide ailleurs.
        "date_limite": _date_limite(S),
        # SON CONTRAIRE, pour qu'un modele choisisse entre deux versions du meme
        # paragraphe — 14/11/2026, courriel 01 d'Esthetique 360. « si:
        # date_limite » retire un bloc ; il ne sait pas en mettre un autre a la
        # place. Avec les deux, la phrase « Pour confirmer… Reponse attendue
        # avant le … » reste UN paragraphe quand la session a une date, et perd
        # sa seconde moitie quand elle n'en a pas. Meme principe que
        # « sans_certificat ».
        "sans_date_limite": "" if _date_limite(S) else "1",
        # LE LIEN DU FORMULAIRE D'INSCRIPTION DE CETTE SESSION — 24/10/2026.
        # Il etait calcule par l'ecran de session et passe a la main par la
        # seule route qui s'en servait : tout autre modele qui portait la balise
        # la voyait vide. Il se calcule, il ne se stocke pas (voir app.py).
        "lien_inscription": _lien_inscription(S),
        # LE MESSAGE TOUT PRET DE RENONCEMENT, fabrique POUR CETTE PERSONNE.
        "lien_renoncer": _lien_renoncer(ligne, S),
        # La duree se DEDUIT des journees retenues : 7 h par journee. Le champ
        # « duree_heures » de la fiche formation reste le repli, pour les
        # sessions ecrites avant l'existence de la liste.
        "duree": n(_jours_de(S).get("duree_texte") or S.get("duree") or S.get("duree_heures")),
        # LES MODULES ET LE NOMBRE DE JOURNEES EN LETTRES, pour les cycles.
        # Vides pour une session ordinaire : un modele qui les porte reste
        # utilisable par les deux.
        "modules": _jours_de(S).get("modules") or "",
        "nb_journees": _jours_de(S).get("nb_journees") or "",
        "nb_modules": _jours_de(S).get("nb_modules") or "",
        "jours_par_module": _jours_de(S).get("jours_par_module") or "",
        "premier_module": _jours_de(S).get("premier_module") or "",
        # LE TARIF DE CETTE PERSONNE, pas celui de la session : zero pour un
        # invite. Meme regle que les ecrans et la convention, un seul endroit.
        "tarif": _tarif_de(ligne, S),
        "formateur": n(S.get("formateur")),
        # LE FILET DE L'EN-TETE, aux couleurs de l'organisme. Deux balises
        # internes, pas des balises a ecrire dans un modele.
        "couleur_filet": _couleur_filet(S)[0],
        "degrade_filet": _couleur_filet(S)[1],
        # Pilote les blocs « si: payant » / « si: invite ». Pas une balise a
        # ecrire dans un modele : un interrupteur interne.
        "est_invite": ("1" if str((ligne or {}).get("invite_le") or "").strip() else ""),
        "organisme": n(S.get("organisme")),
        "marque": n(S.get("marque") or S.get("organisme")),
        "signature": n(S.get("signature_mail") or S.get("formateur")),
        "mail_contact": n(S.get("mail_contact")),
        "telephone": n(S.get("telephone_contact")),
        "iban": n(S.get("iban")),
        "bic": n(S.get("bic")),
        # LE LIEN DE CETTE PERSONNE, pas celui de la session — 08/11/2026. Le
        # lien Stripe encaisse le tarif de la session : vide pour qui doit un
        # autre prix (code promo, prix convenu), et son bouton disparait.
        "lien_paiement": _lien_paiement(S, ligne),
        "code_promo": n((ligne or {}).get("code_promo")),
        "remise": n((ligne or {}).get("remise")),
        "lien_signature": "",
        "lien_annulation": "",
        "delai_reglement": "",
        "intro": "",
    }
    try:
        import parametres
        c["delai_reglement"] = str(parametres.valeur("delai_reglement", 20))
    except Exception:
        c["delai_reglement"] = "20"
    # --- Mentions Qualiopi, disponibles dans tous les modeles ---
    # Elles se resolvent a VIDE tant que la fiche de l'organisme n'est pas
    # renseignee : un mail qui annoncerait un referent sans nom, ou une adresse
    # de reclamation inexistante, serait pire que le silence.
    try:
        import accessibilite as _acc
        c["accessibilite"] = _acc.phrase(S)
    except Exception:
        c["accessibilite"] = ""
    contact_rec = n(S.get("reclamations_contact")).strip()
    delai_rec = n(S.get("reclamations_delai")).strip() or "15"
    c["reclamations"] = ("Une remarque, un désaccord ? Écrivez à %s : nous accusons "
                         "réception et vous répondons sous %s jours."
                         % (contact_rec, delai_rec)) if contact_rec else ""
    c["referent_handicap"] = n(S.get("referent_handicap")).strip()
    # Debut, fin et detail des journees : un financeur lit les bornes comme
    # deux champs distincts, et verifie le detail en regard.
    _j = _jours_de(S)
    for cle in ("date_debut", "date_fin", "jours_formation", "nb_jours"):
        c[cle] = _j.get(cle, "")
    # Le lien de depot d'une reclamation, prerempli du nom et de l'adresse du
    # destinataire quand on les connait : une personne mecontente ne doit pas
    # avoir a ressaisir ce que l'organisme sait deja.
    try:
        import reclamations as _rec
        c["lien_reclamation"] = _rec.lien(contact_ligne=dict(ligne, _session=S.get("code") or ""))
    except Exception:
        c["lien_reclamation"] = ""
    c["delai_reclamation"] = n(S.get("reclamations_delai")).strip() or "15"
    # LE VERSEMENT DU RECU — 16/12/2026. Par defaut, le dernier de la personne ;
    # l'envoi des recus passe celui dont il s'agit en « extras ». Les quatre
    # cles existent TOUJOURS, meme vides : « si: compte_solde » ne retire son
    # encadre que si la cle est connue du contexte (voir _bloc_retenu).
    c.update(versement_contexte(S, ligne))
    for cle, valeur in (extras or {}).items():
        if valeur is not None:
            c[cle] = str(valeur)
    return c
def _euros_texte(x):
    """6000 -> « 6 000 », 877.5 -> « 877,50 » : comme sur le recu."""
    entier = abs(x - round(x)) < 0.005
    t = ("{:,.0f}" if entier else "{:,.2f}").format(x)
    return t.replace(",", " ").replace(".", ",")


def versement_contexte(S, ligne, rang=None):
    """Les balises d'un versement : celui de rang `rang` (1 = le premier), ou le
    dernier. Le reste et le solde se comptent JUSQU'A ce versement compris :
    le recu d'un acompte de novembre dit ce qui restait en novembre."""
    vide = {"montant_versement": "", "versement_le": "", "reste_a_regler": "",
            "compte_solde": ""}
    try:
        import suivi as _suivi
        liste = _suivi.versements(ligne or {})
        if not liste:
            return vide
        rang = rang or len(liste)
        v = liste[rang - 1]
        verse = sum(_suivi.euros(x.get("montant")) for x in liste[:rang])
        du = _suivi.montant_attendu(ligne, (S or {}).get("tarif"))
        reste = max(0.0, du - verse)
        return {"montant_versement": _euros_texte(_suivi.euros(v.get("montant"))),
                "versement_le": str(v.get("le") or "")[:10],
                "reste_a_regler": _euros_texte(reste) if reste > 0.005 else "",
                "compte_solde": "" if reste > 0.005 else "1"}
    except Exception:
        return vide


def _lien_paiement(S, ligne):
    try:
        import codes_promo
        return codes_promo.lien_paiement(S, ligne)
    except Exception:
        # Dans le doute, pas de lien : un bouton qui encaisserait le mauvais
        # prix est pire qu'un virement.
        return "" if (ligne or {}).get("code_promo") else str(S.get("stripe_lien") or "")


def remplacer(texte, contexte):
    if not texte:
        return ""
    def sub(m):
        cle = m.group(1).strip()
        v = contexte.get(cle)
        return "" if v is None else str(v)
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", sub, texte)
def rendre(fiche, contexte, promu=False):
    objet = fiche.get("objet_promu") if (promu and fiche.get("objet_promu")) else fiche.get("objet")
    if fiche.get("blocs"):
        retenus = [b for b in fiche.get("blocs") if _bloc_retenu(b, contexte)]
        corps = remplacer(html_depuis_blocs(retenus), contexte)
    else:
        corps = remplacer(fiche.get("corps") or "", contexte)
    html = ENVELOPPE.replace("{CORPS}", corps)
    html = remplacer(html, contexte)
    return {"objet": remplacer(objet or "", contexte), "html": html}
def exemple():
    c = {}
    for _, groupe in BALISES:
        for cle, _, valeur in groupe:
            c[cle] = valeur
    return c
def inconnues(texte):
    connues = set()
    for _, groupe in BALISES:
        for cle, _, _ in groupe:
            connues.add(cle)
    return sorted({m for m in re.findall(r"\{\{\s*(\w+)\s*\}\}", texte or "") if m not in connues})
