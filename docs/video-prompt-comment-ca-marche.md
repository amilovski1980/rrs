# Prompt — Vidéo explicative 3D « Comment ça marche » (Road Runner Solutions)

## Paramètres de génération

- **Durée** : 30 secondes
- **Format** : 16:9, 1920×1080, 30 fps
- **Style** : 3D isométrique premium, UI sombre « Liquid Glass », rendu produit type Apple/Stripe
- **Palette** : fond bleu nuit #0b0d14, halos indigo #6d8cff → violet #b06cff → rose #ff5f8f, texte blanc
- **Voix off** : française, féminine, posée, chaleureuse (Aminia)
- **Sous-titres** : français, incrustés, sans faute
- **Musique** : nappe électronique douce, montée légère, pas de voix chantée

## Prompt principal (à coller dans Sora / Veo / Kling / Runway)

> Vidéo explicative 3D de 30 secondes, style produit premium, pour « Road Runner Solutions », logiciel de comptabilité pour artisans et TPE. Fond bleu nuit avec halos indigo, violet et rose. Interface sombre en verre dépoli, panneaux 3D flottants, caméra isométrique fluide, transitions douces, profondeur de champ légère. Aucun texte illisible, aucune déformation d’interface.
>
> **Plan 1 (0–3 s)** — Le logo Road Runner (carré noir, cadre blanc, orbe dégradé orange/violet) apparaît en 3D, tourne légèrement, puis se pose au centre. Texte : « Road Runner Solutions ».
>
> **Plan 2 (3–9 s)** — Un artisan (vue 3D stylisée, sans visage détaillé) tape « Menuiserie Dupont » sur un écran flottant. La fiche officielle de la société se déploie : SIREN, adresse, régime. Texte : « Votre société, en une recherche ».
>
> **Plan 3 (9–15 s)** — Le cockpit 3D s’assemble en panoramique : cartes KPI, grand livre, factures, TVA. Les panneaux s’emboîtent avec des reflets de verre. Texte : « Votre cockpit se prépare ».
>
> **Plan 4 (15–23 s)** — L’orbe Aminia (sphère dégradée, anneaux lumineux, ondes audio) s’active. L’artisan parle : « J’ai acheté une perceuse à 240 € chez Leroy Merlin. » Sous-titres STT en temps réel. Aminia répond avec une bulle TTS : « Dépense trouvée : 240 € TTC, classée en outillage, 40 € de TVA récupérable. Je prépare le brouillon. » Le brouillon de facture se remplit à l’écran. Texte : « Aminia vous guide ».
>
> **Plan 5 (23–27 s)** — Un curseur 3D clique sur « Valider ». Une coche verte apparaît, l’écriture se range dans le journal des achats. Texte : « Vous validez ».
>
> **Plan 6 (27–30 s)** — Retour sur le logo et l’orbe Aminia. Texte final : « Aminia vous guide. Vous gardez le contrôle. » + « roadrunner-solutions.fr ».

## Voix off (français, ~30 s)

1. **0–3 s** — « Road Runner Solutions. »
2. **3–9 s** — « Votre société en une recherche : nom, SIREN ou SIRET. »
3. **9–15 s** — « Votre cockpit se prépare automatiquement : plan comptable, journaux, TVA. »
4. **15–23 s** — « Ensuite, c’est Aminia qui vous guide. Vous parlez, elle transcrit, elle prépare le brouillon et vous montre où il se trouve. »
5. **23–27 s** — « Vous relisez, vous corrigez, vous validez. Rien n’est enregistré sans votre accord. »
6. **27–30 s** — « Aminia vous guide. Vous gardez le contrôle. »

## Prompt négatif

> pas de visages réalistes détaillés, pas de texte flou ou illisible, pas de watermark, pas de logo inventé, pas de couleurs criardes, pas de mouvement de caméra brusque, pas de sous-titres en anglais, pas de déformation des panneaux d’interface, pas de mains à six doigts.

## Conseils de production

- Générer en **deux passes** si l’outil limite à 10–15 s, puis assembler (plan 1–3 / plan 4–6).
- Garder la même graine (seed) et la même palette entre les deux passes.
- Ajouter la voix off et les sous-titres en post-production (ElevenLabs voix française + montage).
- Déposer le fichier final dans `static/video/comment-ca-marche.mp4` : la page `/comment-ca-marche/` l’affichera automatiquement.
