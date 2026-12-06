# Tour13 — Africa & World Buzz

Système de veille journalistique automatisée, indépendant de SPORTIME.

## Fonctionnement
- Trois collectes quotidiennes : 07 h, 13 h et 19 h (heure du Bénin, UTC+1).
- Recherche web en direct via l'outil web_search de l'API OpenAI Responses.
- Couverture Afrique et monde : actualité, insolite, buzz, faits divers, société, politique, économie, sport, culture, sciences et technologie.
- Dossiers détaillés en français, y compris traduction et contextualisation des sources étrangères.
- Sources et liens directs conservés dans chaque dossier.
- Détection persistante des sujets déjà envoyés et possibilité d'envoyer une évolution substantielle.
- Distribution exclusivement au compte Telegram configuré.
- Aucun envoi Facebook, aucune image, aucune rédaction de publication sociale.

## Secrets GitHub requis
Dans Settings → Secrets and variables → Actions :

- TELEGRAM_BOT_TOKEN : token du bot @aff1xTeam_Bot
- TELEGRAM_CHAT_ID : identifiant Telegram du destinataire (7842289302)
- OPENAI_API_KEY : clé API OpenAI

Le workflow utilise également le GITHUB_TOKEN fourni automatiquement par GitHub Actions avec la permission Contents: write pour conserver l'historique anti-doublons dans data/seen.json.

## Horaires
GitHub Actions utilise UTC. Les déclenchements 06:00, 12:00 et 18:00 UTC correspondent à 07:00, 13:00 et 19:00 au Bénin. Les horaires GitHub Actions peuvent subir un léger retard en période de forte charge.

## Lancement manuel
Ouvrir Actions → Tour13 — Collecte Telegram → Run workflow.

## Sécurité
Ne jamais inscrire les tokens ou clés API dans le code, les commits, les journaux ou les messages Telegram.
