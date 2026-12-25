# Mettre en service « Facture au nom de ma société »

Préparé le 25 décembre 2026 sur la branche `facture-societe`. Mise en ligne demandée par Franck le même jour.

## Ce que ça change

- Formulaire d'inscription : une question de plus, « Facture à établir ». « À mon nom » est coché d'avance.
  Sinon : SIRET (facultatif, il remplit nom et adresse depuis l'annuaire public), nom, adresse, signataire.
- Convention, facture et reçu au nom de la société. Attestation, certificat, émargement et questionnaires
  restent au nom de la personne formée.
- Fiche de l'apprenant : « Facture au nom de… », modifiable ; si une facture est déjà émise, un bouton la refait
  (nouveau numéro, l'ancienne est annulée et reste au registre). Aucun mail ne part de ce bouton.
- La convention garde le nom qu'elle portait à l'envoi : on signe ce qu'on a lu.

## Ce que Franck a décidé

1. La clause « Client » de la convention est mise en ligne telle quelle (`convention.py`, `_individuelle`, et
   `templates/convention.html`).
2. Pas d'avertissement FIF PL dans le formulaire.

## Resté en l'état

- L'article cité en tête de convention, L. 6353-3 à L. 6353-7 : il vise la personne qui se forme à ses frais.
  Pour une société, ce serait L. 6353-1 et L. 6353-2. Le texte n'a pas été touché.

## L'ordre, à respecter

La fonction du site écrit les nouvelles colonnes à CHAQUE inscription : publiée avant l'étape 1, elle
refuserait toutes les inscriptions.

1. **Supabase**, projet « DFM », ajout seul, sans effet sur l'existant :

   ```sql
   alter table "Inscriptions"
     add column if not exists fact_nom text not null default '',
     add column if not exists fact_adresse text not null default '',
     add column if not exists fact_siret text not null default '',
     add column if not exists fact_signataire text not null default '';
   notify pgrst, 'reload schema';
   ```

2. **DFM** : fusionner la branche dans `main`, contrôles au vert (`tests.py`), puis `deployer.sh`.
   Les cinq colonnes du suivi se créent seules ; l'onglet Google s'agrandit seul.
3. **Site** (Netlify, dossier `site-signature`) : publier page et fonction ensemble.
4. **Vérifier en vrai** : une inscription d'essai au nom d'une société, sa convention dans DFM, puis l'annuler ;
   et une inscription ordinaire, qui doit donner la même convention qu'avant.

## Revenir en arrière

Republier la version précédente du site suffit : sans la question, les colonnes restent vides et tout le monde
est facturé à son nom, comme avant. Les colonnes ajoutées ne gênent rien.
