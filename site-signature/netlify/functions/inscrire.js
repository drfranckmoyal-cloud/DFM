const { createClient } = require("@supabase/supabase-js");

// LA CLE EST SECRETE (verifie le 17/08/2026 : « sb_secret_… » cote Netlify).
// Elle contourne les regles d'acces, ce qui permet de verrouiller entierement
// les tables : personne muni d'une cle publique ne peut lire une inscription.
// Toute verification doit donc etre faite ICI — la base ne protegera rien.
const supabase = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_KEY);

const reponse = (code, corps) => ({
  statusCode: code,
  headers: { "Content-Type": "application/json; charset=utf-8" },
  body: JSON.stringify(corps),
});

// Les champs recopies dans le suivi, et leur longueur admise. Un formulaire
// public recoit ce qu'on y met : sans borne, un seul envoi peut remplir la base.
const CHAMPS = {
  nom: 120, prenom: 120, mail: 200, telephone: 40, ville: 120,
  fonction: 80, demande: 200, connu_par: 120,
  dejeuner: 80, restrictions: 400, image: 200, pmr: 200,
};
// LA SOCIETE QUI PAIE — 25/12/2026. Lues a part : elles ne valent que si la
// personne a repondu « au nom de ma societe », et sont vides sinon.
const FACTURATION = { fact_nom: 160, fact_adresse: 240, fact_siret: 20, fact_signataire: 120 };
const OBLIGATOIRES = ["nom", "prenom", "mail", "telephone", "ville", "fonction", "demande"];

function propre(v, max) {
  return String(v == null ? "" : v).replace(/\s+/g, " ").trim().slice(0, max);
}

// ------------------------------------------------------------------
// LES CODES PROMO — 08/11/2026. La liste est tenue par DFM (codes_promo.py) et
// recopiee dans « Codes_promo » ; cette fonction ne fait que la lire. Les
// regles de calcul sont LES MEMES que celles de DFM, a l'euro pres : la page
// annonce le prix que la convention ecrira.
// ------------------------------------------------------------------
function codePropre(v) {
  return String(v == null ? "" : v).replace(/\s+/g, "").toUpperCase().slice(0, 30);
}

function euros(v) {
  const n = parseFloat(String(v == null ? "" : v).replace(",", ".").replace(/[^0-9.]/g, ""));
  return isFinite(n) ? n : 0;
}

function aujourdhuiParis() {
  // « 2026-11-08 » : un code valable jusqu'au 30 l'est jusqu'a minuit a Paris.
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Paris" }).format(new Date());
}

async function jugerCode(of, codeSession, saisi, mail) {
  const code = codePropre(saisi);
  if (!code) return { ok: false, message: "Aucun code saisi." };
  const { data: sess, error: e1 } = await supabase
    .from("Sessions_inscription").select("code_session,tarif")
    .eq("code_session", codeSession).eq("organisme", of).limit(1);
  if (e1) return { ok: false, message: "Base indisponible.", panne: true };
  if (!sess || !sess.length) return { ok: false, message: "Formation inconnue." };
  const tarif = euros(sess[0].tarif);

  // LE CLOISONNEMENT, ENCORE : on ne cherche que parmi les codes de CET organisme.
  const { data: codes, error: e2 } = await supabase
    .from("Codes_promo").select("*").eq("organisme", of).eq("code", code).limit(1);
  if (e2) return { ok: false, message: "Base indisponible.", panne: true };
  const r = codes && codes[0];
  if (!r) return { ok: false, message: "Ce code n'existe pas." };
  if (!r.actif) return { ok: false, message: "Ce code n'est plus valable." };
  const visees = r.sessions || [];
  if (visees.length && visees.indexOf(codeSession) < 0) {
    return { ok: false, message: "Ce code ne s'applique pas à cette formation." };
  }
  if (r.jusqu_au && aujourdhuiParis() > String(r.jusqu_au).slice(0, 10)) {
    return { ok: false, message: "Ce code a expiré." };
  }
  const plafond = Number(r.max_utilisations || 0);
  if (plafond > 0) {
    // Un renvoi corrige du formulaire ne consomme pas une seconde utilisation.
    let q = supabase.from("Inscriptions").select("id", { count: "exact", head: true })
      .eq("organisme", of).eq("code_promo", code);
    if (mail) q = q.neq("mail", String(mail).toLowerCase());
    const { count, error: e3 } = await q;
    if (e3) return { ok: false, message: "Base indisponible.", panne: true };
    if ((count || 0) >= plafond) {
      return { ok: false, message: "Ce code a déjà été utilisé le nombre de fois prévu." };
    }
  }
  const v = Number(r.valeur || 0);
  // Au centime, comme Stripe et comme DFM (codes_promo.remise) : 10 % de 975 =
  // 97,50. Calcule en centimes pour echapper aux arrondis binaires.
  let remise = r.type === "pourcentage" ? Math.round(tarif * v) / 100 : v;
  remise = Math.max(0, Math.min(remise, tarif));
  // Une formation offerte passe par l'invitation, pas par un code.
  if (remise <= 0 || remise >= tarif) {
    return { ok: false, message: "Ce code ne s'applique pas à cette formation." };
  }
  return {
    ok: true, code, tarif, remise, prix: tarif - remise,
    libelle: r.type === "pourcentage" ? v + " %" : v + " €",
  };
}

// ------------------------------------------------------------------
// LE SIRET. Les memes regles que DFM (facturation.py) : 14 chiffres, ou les 9
// du SIREN, dont la cle de controle tombe juste. La Poste a sa propre cle.
// ------------------------------------------------------------------
function chiffres(v) {
  return String(v == null ? "" : v).replace(/\D/g, "");
}

function numeroValide(v) {
  const n = chiffres(v);
  if (n.length !== 9 && n.length !== 14) return false;
  let somme = 0;
  for (let i = 0; i < n.length; i++) {
    let c = Number(n[n.length - 1 - i]) * (i % 2 ? 2 : 1);
    somme += c > 9 ? c - 9 : c;
  }
  if (somme % 10 === 0) return true;
  return n.length === 14 && n.startsWith("356000000")
    && [...n].reduce((t, c) => t + Number(c), 0) % 5 === 0;
}

// L'ANNUAIRE PUBLIC DES ENTREPRISES (service de l'Etat, sans cle). Seul le
// numero part : ni le nom du visiteur, ni sa formation.
async function chercherSociete(saisi) {
  const n = chiffres(saisi);
  if (!numeroValide(n)) {
    return { ok: false, message: "Ce numéro n'est pas un SIRET valable : vérifiez les 14 chiffres." };
  }
  let d;
  try {
    const r = await fetch("https://recherche-entreprises.api.gouv.fr/search?per_page=1&q=" + n,
      { signal: AbortSignal.timeout(6000) });
    if (!r.ok) throw new Error("HTTP " + r.status);
    d = await r.json();
  } catch (e) {
    return { ok: false, message: "L'annuaire des entreprises ne répond pas. Remplissez le nom et l'adresse ci-dessous." };
  }
  const e = (d.results || []).find((x) => x.siren === n.slice(0, 9));
  if (!e) {
    return { ok: false, message: "Ce numéro ne figure pas dans l'annuaire. Remplissez le nom et l'adresse ci-dessous." };
  }
  const siege = e.siege || {};
  const etab = n.length === 14
    ? ((e.matching_etablissements || []).find((x) => x.siret === n) || (siege.siret === n ? siege : {}))
    : siege;
  let adresse = propre(etab.adresse, 240);
  if (/NON-DIFFUSIBLE/i.test(adresse)) adresse = "";
  return {
    ok: true, siret: n, nom: propre(e.nom_raison_sociale || e.nom_complet, 160),
    adresse: adresse.replace(/\s+(\d{5}\s)/, ", $1"),
    fermee: etab.etat_administratif === "F" || e.etat_administratif === "C",
  };
}

const sansTitre = (v) => String(v || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
  .replace(/\b(docteur|dr|monsieur|madame|mme|m)\b\.?/g, " ").match(/[a-z0-9]+/g) || [];
const memePersonne = (a, b) => sansTitre(a).sort().join(" ") === sansTitre(b).sort().join(" ");

exports.handler = async (event) => {
  if (event.httpMethod !== "POST") {
    return reponse(405, { ok: false, message: "Methode non autorisee" });
  }
  // Un corps demesure est rejete avant meme d'etre analyse.
  if ((event.body || "").length > 20000) {
    return reponse(413, { ok: false, message: "Requete trop volumineuse." });
  }

  let data;
  try {
    data = JSON.parse(event.body || "{}");
  } catch (e) {
    return reponse(400, { ok: false, message: "Requete illisible." });
  }

  const of = propre(data.of, 80);
  if (!of) return reponse(200, { ok: false, message: "Organisme non precise." });

  // ------------------------------------------------------------------
  // 1. CE QUE LA PAGE AFFICHE : l'organisme et ses sessions ouvertes.
  // ------------------------------------------------------------------
  if (data.action === "sessions") {
    const { data: orgs, error: e1 } = await supabase
      .from("Organismes_publics").select("*").eq("organisme", of).limit(1);
    if (e1) return reponse(500, { ok: false, message: "Base indisponible." });
    if (!orgs || !orgs.length) {
      return reponse(200, { ok: false, message: "Ce lien ne correspond a aucun organisme." });
    }

    // LE CLOISONNEMENT EST ICI. On ne rend QUE les sessions de cet organisme :
    // deux entites, deux Qualiopi, et un praticien ne doit jamais voir sur le
    // formulaire de l'une les formations de l'autre.
    const { data: sess, error: e2 } = await supabase
      .from("Sessions_inscription").select("*")
      .eq("organisme", of).eq("ouverte", true)
      .order("date_debut", { ascending: true });
    if (e2) return reponse(500, { ok: false, message: "Base indisponible." });

    const o = orgs[0];
    return reponse(200, {
      ok: true,
      organisme: {
        marque: o.marque || of, accroche: o.accroche || "",
        mail_contact: o.mail_contact || "", telephone_contact: o.telephone_contact || "",
        logo: o.logo || "",
        // Les formations de l'organisme, pour la page « etre prevenu »
        // (attente.html) : elle nomme la formation sans la deviner du lien.
        formations: Array.isArray(o.formations) ? o.formations : [],
      },
      sessions: (sess || []).map((s) => {
        const maxi = Number(s.places_max || 0);
        const prises = Number(s.occupees || 0);
        return {
          code: s.code_session, formation: s.formation || "", titre: s.titre || "",
          date_texte: s.date_texte || "", lieu: s.lieu || "", tarif: s.tarif || "",
          couleur: s.couleur || "#4f7ef8", descriptif: s.descriptif || "",
          restantes: Math.max(0, maxi - prises),
          complet: maxi > 0 && prises >= maxi,
          // POUR LE SITE DE L'ORGANISME, qui lit cette meme adresse depuis le
          // 16/10/2026 au lieu de recopier les sessions a la main. La page
          // d'inscription, elle, ignore ces champs : les ajouter ne lui coute
          // rien et evite une seconde adresse a maintenir.
          date_debut: s.date_debut || "", date_fin: s.date_fin || "",
          places_max: maxi, occupees: prises,
        };
      }),
    });
  }

  // ------------------------------------------------------------------
  // 2. UN CODE PROMO, JUGE AVANT L'ENVOI : la page montre le prix reduit.
  // ------------------------------------------------------------------
  if (data.action === "code") {
    const j = await jugerCode(of, propre(data.session, 120), data.code, propre(data.mail, 200));
    if (j.panne) return reponse(500, { ok: false, message: j.message });
    return reponse(200, j);
  }

  // ------------------------------------------------------------------
  // 2 bis. LE NOM ET L'ADRESSE D'UNE SOCIETE, d'apres son SIRET.
  // ------------------------------------------------------------------
  if (data.action === "siret") return reponse(200, await chercherSociete(data.siret));

  // ------------------------------------------------------------------
  // 3. LA DEMANDE D'INSCRIPTION.
  // ------------------------------------------------------------------
  if (data.action === "inscrire") {
    const d = data.donnees || {};
    const code = propre(d.session, 120);
    if (!code) return reponse(200, { ok: false, message: "Formation non precisee." });

    // ON NE FAIT PAS CONFIANCE AU CODE ENVOYE. Il vient du navigateur, donc de
    // n'importe qui : sans ce controle, une requete forgee inscrirait quelqu'un
    // dans la session d'un AUTRE organisme, ou dans une session fermee.
    const { data: sess, error: e3 } = await supabase
      .from("Sessions_inscription").select("code_session,organisme,ouverte,titre")
      .eq("code_session", code).eq("organisme", of).limit(1);
    if (e3) return reponse(500, { ok: false, message: "Base indisponible." });
    if (!sess || !sess.length) {
      return reponse(200, { ok: false, message: "Cette formation n'est pas proposee ici." });
    }
    if (!sess[0].ouverte) {
      return reponse(200, {
        ok: false,
        message: "Les inscriptions a cette formation viennent d'etre closes. "
               + "Ecrivez-nous, nous vous proposerons la prochaine date.",
      });
    }

    const ligne = { organisme: of, code_session: code };
    for (const [c, max] of Object.entries(CHAMPS)) ligne[c] = propre(d[c], max);
    for (const c of OBLIGATOIRES) {
      if (!ligne[c]) return reponse(200, { ok: false, message: "Formulaire incomplet." });
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(ligne.mail)) {
      return reponse(200, { ok: false, message: "Cette adresse mail ne semble pas valide." });
    }
    ligne.mail = ligne.mail.toLowerCase();
    ligne.nom = ligne.nom.toUpperCase();

    // AU NOM DE QUI FACTURER. Une facture de societe sans nom ni adresse serait
    // a refaire : les deux sont exiges. Le SIRET reste facultatif, mais un
    // numero faux est refuse plutot qu'imprime.
    const societe = d.facturation === "societe";
    for (const [c, max] of Object.entries(FACTURATION)) ligne[c] = societe ? propre(d[c], max) : "";
    if (societe) {
      if (!ligne.fact_nom || !ligne.fact_adresse) {
        return reponse(200, { ok: false, message: "Il manque le nom ou l'adresse de la société à facturer." });
      }
      if (ligne.fact_siret && !numeroValide(ligne.fact_siret)) {
        return reponse(200, { ok: false, message: "Ce SIRET n'est pas valable : corrigez-le, ou laissez-le vide." });
      }
      ligne.fact_siret = chiffres(ligne.fact_siret);
      if (!ligne.fact_signataire) ligne.fact_signataire = ligne.prenom + " " + ligne.nom;
      // UNE ASSISTANTE N'ENGAGE PAS LE CABINET QUI L'EMPLOIE.
      if (/assistant/i.test(ligne.fonction)
          && memePersonne(ligne.fact_signataire, ligne.prenom + " " + ligne.nom)) {
        return reponse(200, { ok: false, message: "Indiquez le nom du praticien ou du responsable qui signera pour le cabinet." });
      }
    }

    // LE CODE EST REJUGE ICI, au moment ou il compte. La page l'a deja verifie,
    // mais elle tourne chez le visiteur : on ne lui fait pas confiance. Un code
    // refuse arrete l'envoi avec son motif — la personne a vu un prix, elle ne
    // doit pas en recevoir un autre sans le savoir.
    ligne.code_promo = "";
    if (codePropre(d.code_promo)) {
      const j = await jugerCode(of, code, d.code_promo, ligne.mail);
      if (j.panne) return reponse(500, { ok: false, message: j.message });
      if (!j.ok) return reponse(200, { ok: false, champ: "code_promo", message: "Code promo : " + j.message });
      ligne.code_promo = j.code;
    }

    // UN RENVOI CORRIGE REMPLACE, il ne double pas. Quelqu'un qui se rend
    // compte d'une faute de frappe renvoie le formulaire ; deux lignes pour
    // une personne creeraient deux conventions.
    //
    // MAIS UN RENVOI APRES L'IMPORT DOIT REVENIR DANS DFM — 28/11/2026. La
    // ligne remplacee gardait sa marque « importee_le » et son horodateur
    // d'origine : DFM ne la relisait jamais. Une personne annulee qui se
    // reinscrivait avec la meme adresse disparaissait ainsi sans un mot. On
    // efface la marque et on date le renvoi ; c'est DFM qui juge ensuite
    // (doublon, renvoi apres annulation, code promo) sans rien recreer.
    const { data: deja, error: e4 } = await supabase
      .from("Inscriptions").select("id,importee_le")
      .eq("code_session", code).eq("mail", ligne.mail).limit(1);
    if (e4) return reponse(500, { ok: false, message: "Base indisponible." });
    if (deja && deja.length && deja[0].importee_le) {
      ligne.importee_le = null;
      ligne.horodateur = new Date().toISOString();
    }
    const { error } = await supabase
      .from("Inscriptions")
      .upsert(ligne, { onConflict: "code_session,mail" });
    if (error) {
      return reponse(500, { ok: false, message: "Enregistrement impossible : " + error.message });
    }
    return reponse(200, { ok: true, message: "Demande enregistree" });
  }

  // ------------------------------------------------------------------
  // 4. ETRE PREVENU DE LA PROCHAINE SESSION — 29/11/2026, demande de Franck.
  //    Quand aucune session d'une formation n'est ouverte (toutes complètes,
  //    ou pas encore de date), le site propose « Je souhaite être recontacté·e
  //    à la prochaine ouverture de session ». La demande n'est rattachée à
  //    aucune session — il n'y en a pas — mais à la FORMATION, et parfois à une
  //    édition (Esthétique 360 2027-2028). DFM la relève et la range dans ses
  //    listes d'attente ; à l'ouverture d'une session, il propose de prévenir.
  // ------------------------------------------------------------------
  if (data.action === "attente") {
    const d = data.donnees || {};
    const formation = propre(d.formation, 60).toLowerCase();
    if (!/^[a-z0-9][a-z0-9-]{1,59}$/.test(formation)) {
      return reponse(200, { ok: false, message: "Formation non précisée." });
    }
    // LA FORMATION DOIT EXISTER CHEZ CET ORGANISME : la liste vient de DFM, pas
    // du lien. Sans ce controle, n'importe qui remplirait la base de formations
    // imaginaires.
    const { data: orgs, error: e5 } = await supabase
      .from("Organismes_publics").select("formations").eq("organisme", of).limit(1);
    if (e5) return reponse(500, { ok: false, message: "Base indisponible." });
    const connues = (orgs && orgs[0] && Array.isArray(orgs[0].formations)) ? orgs[0].formations : [];
    if (!connues.some((f) => f && f.code === formation)) {
      return reponse(200, { ok: false, message: "Cette formation n'est pas proposée ici." });
    }
    const ligne = {
      organisme: of, formation,
      edition: propre(d.edition, 40),
      prenom: propre(d.prenom, 120), nom: propre(d.nom, 120).toUpperCase(),
      mail: propre(d.mail, 200).toLowerCase(), telephone: propre(d.telephone, 40),
      fonction: propre(d.fonction, 80), lieu: propre(d.lieu, 120),
      message: String(d.message == null ? "" : d.message).trim().slice(0, 1500),
      origine: "formulaire",
    };
    for (const c of ["prenom", "nom", "mail", "telephone", "fonction", "lieu"]) {
      if (!ligne[c]) return reponse(200, { ok: false, message: "Formulaire incomplet." });
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(ligne.mail)) {
      return reponse(200, { ok: false, message: "Cette adresse mail ne semble pas valide." });
    }
    // UN RENVOI REMPLACE, il ne double pas — et il revient dans DFM, comme
    // pour les inscriptions : on efface la marque d'import et on date le renvoi.
    ligne.importee_le = null;
    ligne.horodateur = new Date().toISOString();
    const { error } = await supabase.from("Attente_formations")
      .upsert(ligne, { onConflict: "organisme,formation,edition,mail" });
    if (error) {
      return reponse(500, { ok: false, message: "Enregistrement impossible : " + error.message });
    }
    return reponse(200, { ok: true, message: "Demande enregistrée" });
  }

  return reponse(200, { ok: false, message: "Action inconnue" });
};
