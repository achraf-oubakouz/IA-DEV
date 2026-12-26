# Rapport TP6 : conteneuriser l'API et la déployer avec Docker Compose

Binôme : Hala Sadoumi, Achraf Oubakouz. Mesures relevées le 26 décembre 2026 sous Windows 11 (8 Go de RAM), Docker 29.9.3, Compose 5.7.0.

## 1. Adaptations au dépôt

| Point | Guide | Ce dépôt | Raison |
| --- | --- | --- | --- |
| Kit `appliquer_tp6.py` | Fourni | Non disponible : test de réception, tests de conformité et `ui/Dockerfile` réécrits d'après le guide | Les 9 vérifications et les 20 tests ne sont pas ceux de l'enseignant |
| Modèle | `model.joblib`, chemin dans `api/model.py` | `sentiment.joblib`, chemin dans `src/predict.py` | Organisation issue des TP2 et TP3 |
| Réponse de `/predict` | `positif`, `confidence` | `POSITIVE`, `NEGATIVE` ou `INDETERMINE`, `score` | Contrat des TP3 et TP4 conservé |
| Dépendances de l'image | `requirements.txt` | `requirements-api.txt` et `requirements-ui.txt` | `requirements.txt` contient aussi MLflow, DVC et sentence-transformers, inutiles à l'API |
| Ports sur le poste | 8000 et 8501 | 8010 et 8511, réglés dans `.env` | Ports déjà occupés par d'autres projets |

## 2. Contexte de build (T3)

| Situation | Contexte envoyé |
| --- | --- |
| Sans `.dockerignore`, dépôt complet | 468 Mo déjà transférés après 626 s, build interrompu ; le `.venv` pèse 1,9 Go (58 399 fichiers) |
| Avec `.dockerignore` | 8,66 ko (v2, premier build) |

Pour examiner l'image sans attendre, la v1 a été construite sans `.dockerignore` sur une copie du dépôt munie d'un `.venv` vide. `ls -a /app` y montre `.env` et `.venv` : la configuration locale est dans l'image.

## 3. Mesures des trois versions (T4, T5, T7)

| Mesure | v1 naïve | v2 cache, non root | v3 deux étapes |
| --- | --- | --- | --- |
| Taille de l'image | 766 Mo | 594 Mo | 612 Mo |
| Couche `pip install` | 412 Mo | 321 Mo | dans `/opt/venv` |
| Premier build | 125,6 s | 156,6 s | 251,3 s |
| Rebuild sans changement | 19,3 s | non mesuré | non mesuré |
| Après un commentaire dans `api/main.py` | **192,6 s** | **3,2 s** | non mesuré |
| Après un changement des dépendances | non mesuré | 104,5 s | non mesuré |

Les durées dépendent du réseau et de la mémoire disponible (moins de 1 Go par moments) : seuls les écarts entre versions sont à retenir. Les tests de cache ont été faits sur une copie du dépôt.

## 4. Exécution à la main (T6)

- `/health` : `{"status":"OK","model":"tfidf-logreg (TP2, models/sentiment.joblib)"}`
- `/predict`, « Excellent produit je recommande vivement » : `POSITIVE`, score 0,6941
- Utilisateur : `uid=10001(appuser)` ; état : `healthy`
- Journal : `Modèle chargé depuis /models/sentiment.joblib`

| Panne provoquée | Constat | Explication |
| --- | --- | --- |
| Pas de volume | `FileNotFoundError: sentiment.joblib absent (/models/sentiment.joblib)`, puis `Application startup failed` | Le modèle est chargé au démarrage : l'API échoue tout de suite et clairement |
| `--host 127.0.0.1` | `curl: (52) Empty reply from server` | uvicorn n'écoute que sur la boucle locale du conteneur |

Dans la seconde panne, Docker affiche pourtant `healthy` : la sonde s'exécute dans le conteneur, elle ne prouve pas que le service est joignable de l'extérieur.

## 5. Docker Compose (T8 à T11)

- **T8, T9** : `api` et `ui` sont `healthy`. La page affiche « API prête », puis « Avis positif 78% » pour « Livraison rapide, produit conforme, très satisfait ».
- **Panne du modèle (T9)** : avec `MODEL_PATH=/models/absent.joblib`, l'API redémarre en boucle et `ui` reste à l'état `Created` : `dependency failed to start: container sentiment-app-api-1 is unhealthy`.
- **T10** : avec `UVICORN_LOG_LEVEL=warning`, Compose recrée le conteneur et la ligne `GET /health 200` disparaît, sans toucher au code ni à l'image. Les messages du journal propre à l'API (`sentiment_api`) restent visibles, car `api/main.py` fixe leur niveau.
- **T11** : `mlflow` n'apparaît pas avec un simple `up`, répond 200 avec `--profile tracking`, et le volume `sentiment-app_mlflow-data` existe encore après `down`.

## 6. Test de réception et tests (T12)

```text
[OK] 1. docker compose up --wait
[OK] 2. /health répond 200 : code 200
[OK] 3. modèle chargé : {"status":"OK","model":"tfidf-logreg (TP2, models/sentiment.joblib)"}
[OK] 4. /predict, avis positif : {"label":"POSITIVE","score":0.777,"text":"Livraison rapide, produit conforme, très satisfait"}
[OK] 5. /predict, avis négatif : {"label":"NEGATIVE","score":0.7465,"text":"Produit cassé et service injoignable, à fuir"}
[OK] 6. texte vide refusé : code 422
[OK] 7. l'interface Streamlit répond : ok
[OK] 8. l'API ne tourne pas en root : uid 10001
[OK] 9. aucun .env dans l'image : . .. api src
Résultat : 9/9 vérifications réussies
```

Suite pytest complète : 115 réussis, 3 échecs attendus (erreurs du modèle déclarées au TP4), 1 ignoré (paquet non installé). Les 20 tests de conformité sont inclus.

## 7. Questions

### Q1. Pourquoi la v1 réinstalle-t-elle tout, et pas la v2 ?

Quand une couche change, Docker refait toutes les suivantes. En v1, `COPY . .` précède `pip install` : un simple commentaire coûte 192,6 s. En v2, la liste des dépendances est copiée et installée avant le code : la même modification prend 3,2 s, l'installation étant `CACHED`. Si `requirements-api.txt` change, la réinstallation est normale (104,5 s).

### Q2. Pourquoi `0.0.0.0`, et pourquoi `http://api:8000` ?

Chaque conteneur a sa propre interface réseau, et `127.0.0.1` y désigne le conteneur lui-même. uvicorn doit donc écouter sur `0.0.0.0` pour recevoir les requêtes du port publié. Pour la même raison, `localhost` dans le conteneur de l'interface désigne l'interface. Sur le réseau Compose, le nom du service `api` est traduit en adresse du bon conteneur. Le port est 8000, celui du conteneur, et non 8010, publié sur le poste.

### Q3. La construction en deux étapes réduit-elle l'image ?

Pas ici : 612 Mo en v3 contre 594 Mo en v2. L'essentiel du poids vient des paquets Python (321 Mo, surtout scikit-learn, SciPy et NumPy), nécessaires à l'exécution et donc présents dans les deux. La v3 ajoute même le `pip` de l'environnement virtuel. Le gain est réel quand la première étape a besoin d'outils absents de la seconde, comme un compilateur ou des en-têtes système.

### Q4. Modèle en volume ou dans l'image ?

| Volume (choix actuel) | |
| --- | --- |
| Avantages | On change de modèle sans reconstruire l'image ; l'image est plus légère et le modèle reste hors du registre |
| Inconvénients | L'image seule ne suffit pas (panne 1) ; rien ne garantit que le modèle monté correspond au code et à la version de scikit-learn |

On l'embarque quand chaque version déployée doit être autonome et reproductible, par exemple pour revenir en arrière avec une seule étiquette d'image.

### Q5. Quels risques sans `.dockerignore`, et comment fournir une clé ?

Deux risques : `.env` entre dans l'image, donc quiconque l'obtient lit les secrets ; le contexte gonfle (1,9 Go de `.venv`), ce qui ralentit chaque build. Une clé se fournit à l'exécution, par `env_file` ou par un secret Compose, avec un `.env` ignoré par Git et par Docker. Jamais par `ENV` ou `ARG` : la valeur resterait lisible avec `docker history` ou `docker inspect`.

## 8. Difficultés rencontrées

- Envoi du `.venv` à Docker très lent : résolu par `.dockerignore`.
- Moteur Docker interrompu une fois pendant un build, sur un poste à court de mémoire : build relancé avec succès, tâches lourdes ensuite lancées une par une.
- CI rouge depuis le TP5 : la CI n'épinglait pas pytest, et pytest 9 ne restaurait pas le modèle après `test_modele_non_charge`. Test corrigé et versions épinglées.

## 9. Répartition du travail

À compléter par le binôme.
