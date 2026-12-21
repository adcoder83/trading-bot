# trading-bot — paper trading de memecoins Solana

Bot de **paper trading** (simulation, argent fictif) de memecoins Solana, avec tableau de bord web.
Aucun argent réel, aucune clé privée, aucun secret.

## Fichiers

- `bot.py` : le bot (Python, bibliothèque standard). Paramètres en haut du fichier.
- `serve.py` : sert le tableau de bord (`docs/index.html`) sans cache.
- `docs/data/` : `state.json`, `equity.csv`, `trades.csv` (écrits par le bot).
- `.github/workflows/bot.yml` : mode de secours GitHub Actions (manuel par défaut).

## Mode recommandé : serveur permanent

`python3 bot.py --loop` tourne en continu : positions vérifiées toutes les **15 s**, nouveaux tokens scannés toutes les **60 s**.
C'est la cadence la plus proche du réel, donc les résultats simulés les plus fiables.
Un verrou empêche deux bots de tourner en même temps sur le même dossier.

### Sur PythonAnywhere (tout depuis le navigateur de l'iPad)

L'offre gratuite ne permet pas de faire tourner un bot en continu : il faut un compte payant avec une « Always-on task ».

1. Console **Bash** : `git clone https://github.com/adcoder83/trading-bot.git` (dépôt privé : demande un jeton GitHub en lecture seule, ou rendez le dépôt public).
2. Copier vos anciens `state.json`, `trades.csv`, `equity.csv` dans `trading-bot/docs/data/` pour garder l'historique (BUBU, Bears… sont repris automatiquement).
3. Onglet **Tasks** > Always-on task : `python3 /home/VOTRE_PSEUDO/trading-bot/bot.py --loop`
4. Onglet **Web** > Add a new web app > Manual configuration > Python 3. Dans le fichier WSGI, remplacer tout par :
   ```python
   import sys; sys.path.insert(0, "/home/VOTRE_PSEUDO/trading-bot")
   from serve import application
   ```
   puis Reload. Le tableau de bord est sur `https://VOTRE_PSEUDO.pythonanywhere.com`.
5. Arrêter l'ancien `memecoin_bot.py` dans la console (un seul bot à la fois).

### Sur un VPS

```bash
python3 bot.py --loop          # le bot (à lancer avec systemd ou tmux)
python3 serve.py 8000          # le tableau de bord
```

## Mode de secours : GitHub Actions + Pages

Un cycle toutes les 5 minutes (souvent retardé par GitHub), sans serveur. Moins fidèle : un stop-loss peut être franchi largement entre deux cycles.
Les conditions de GitHub réservent Actions au développement et aux tests du projet : un bot qui tourne en permanence peut être restreint.
Pour l'activer : dépôt public, décommenter le `cron` dans le workflow, puis Settings > Pages > branche `main`, dossier `/docs`.

## Règles (modifiables en haut de `bot.py`, une à la fois)

- Capital fictif : 1 000 $ · 50 $ par trade · 5 positions max
- Entrée : liquidité ≥ 20 k$, volume 1 h ≥ 10 k$, âge 30 min–48 h, ≥ 30 achats/1 h, ratio achats/ventes ≥ 1,1, FDV ≤ 5 M$
- Sortie : stop-loss −25 %, take-profit +50 %, trailing stop −20 % depuis le plus haut (actif dès +30 %), sortie après 6 h, sortie si liquidité < 5 k$, sortie si le token disparaît de l'API pendant 3 contrôles
- Frais + slippage simulés : 3 % à l'achat, 3 % à la vente
- `ALLOW_REBUY = True` : comme l'ancien bot, un token peut être racheté juste après sa vente

Les seuils de sortie se basent sur le prix de marché ; le PnL des trades inclut les frais.

## Réinitialiser

Arrêter le bot, supprimer `docs/data/state.json`, `equity.csv` et `trades.csv` : il repart de 1 000 $.

⚠️ Projet éducatif. Les résultats simulés sont plus optimistes que le réel (pas de tokens impossibles à revendre, pas de bots qui passent devant vous, pas de délai d'exécution). La plupart des memecoins finissent à zéro. Ce n'est pas un conseil financier.
