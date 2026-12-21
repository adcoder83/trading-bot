# trading-bot — paper trading de memecoins Solana

Bot de **paper trading** (simulation, argent fictif) de memecoins Solana, avec tableau de bord web.
Aucun argent réel, aucune clé privée, aucun secret.

## Fichiers

- `bot.py` : le bot (Python, bibliothèque standard). Paramètres en haut du fichier.
- `serve.py` : sert le tableau de bord (`docs/index.html`) sans cache.
- `docs/data/` : `state.json`, `equity.csv`, `trades.csv` (écrits par le bot).
- `.github/workflows/bot.yml` : lance un cycle toutes les 5 minutes.

## Mode gratuit (par défaut) : GitHub Actions + GitHub Pages

- GitHub Actions lance `python3 bot.py` toutes les 5 minutes (souvent avec quelques minutes de retard) et commite `docs/data/`.
- GitHub Pages affiche `docs/index.html`, rafraîchi toutes les 60 s.
- Le dépôt doit être **public** (il ne contient aucun secret) : minutes Actions illimitées et Pages gratuit.
- Limite : un stop-loss peut être franchi largement entre deux cycles, les pertes simulées peuvent donc dépasser −25 %.
- Les conditions de GitHub réservent Actions au développement et aux tests du projet : un usage de ce type reste toléré tant qu'il est léger, mais GitHub peut le restreindre.

Mise en route : Settings > Pages > branche `main`, dossier `/docs` ; onglet Actions > activer les workflows > Run workflow.

## Mode serveur (plus fidèle, payant ou VPS)

`python3 bot.py --loop` : positions vérifiées toutes les 15 s, scan toutes les 60 s, verrou anti-doublon.
`python3 serve.py 8000` sert le tableau de bord. Sur PythonAnywhere, il faut un compte payant (« Always-on task ») ;
dans le fichier WSGI de la web app : `import sys; sys.path.insert(0, "/home/PSEUDO/trading-bot")` puis `from serve import application`.
Ne jamais faire tourner ce mode en même temps que GitHub Actions.

## Règles (modifiables en haut de `bot.py`, une à la fois)

- Capital fictif : 1 000 $ · 50 $ par trade · 5 positions max
- Entrée : liquidité ≥ 20 k$, volume 1 h ≥ 10 k$, âge 30 min–48 h, ≥ 30 achats/1 h, ratio achats/ventes ≥ 1,1, FDV ≤ 5 M$
- Sortie : stop-loss −25 %, take-profit +50 %, trailing stop −20 % depuis le plus haut (actif dès +30 %), sortie après 6 h, sortie si liquidité < 5 k$, sortie si le token disparaît de l'API pendant 3 contrôles
- Frais + slippage simulés : 3 % à l'achat, 3 % à la vente
- `ALLOW_REBUY = True` : comme l'ancien bot, un token peut être racheté juste après sa vente

Les seuils de sortie se basent sur le prix de marché ; le PnL des trades inclut les frais.

## Historique

Les données du premier test sur PythonAnywhere (Bears clôturé, BUBU ouvert) ont été reprises au démarrage.

## Réinitialiser

Désactiver le workflow, supprimer `docs/data/state.json`, `equity.csv` et `trades.csv` : il repart de 1 000 $.

⚠️ Projet éducatif. Les résultats simulés sont plus optimistes que le réel (pas de tokens impossibles à revendre, pas de bots qui passent devant vous, pas de délai d'exécution). La plupart des memecoins finissent à zéro. Ce n'est pas un conseil financier.
