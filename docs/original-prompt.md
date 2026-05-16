# Prompt Claude Code — IMAP Migrator Web App

## Contexte

Je veux construire une application web locale pour gérer la migration d'emails entre
deux serveurs IMAP en utilisant `imapsync` en arrière-plan.

**Prérequis sur la machine hôte : Docker uniquement.**
Aucune installation de imapsync, Perl, Python ou autre outil n'est requise.
Tout est embarqué dans l'image Docker. L'utilisateur fait juste :

```bash
docker-compose up --build
```

et accède à l'app sur http://localhost:5000.

---

## Stack technique

- **Backend** : Python 3.11 + Flask
- **Frontend** : HTML/CSS/JS vanilla (pas de framework JS)
- **Outil de migration** : `imapsync` (installé dans le container)
- **Conteneurisation** : Docker + docker-compose
- **Persistance** : fichiers JSON locaux dans un dossier `data/`
  (pas de base de données)

---

## Structure du projet à générer

```
imap-migrator/
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
├── app/
│   ├── main.py              # Flask app + routes API
│   ├── imapsync_runner.py   # Wrapper imapsync (subprocess + parsing logs)
│   ├── job_manager.py       # Gestion état des jobs (JSON)
│   └── templates/
│       └── index.html       # UI complète (SPA single page)
├── data/
│   ├── config.json          # Config serveurs source/destination
│   ├── accounts.csv         # Comptes à migrer
│   └── logs/                # Logs par compte (un fichier par user)
└── README.md
```

---

## Fonctionnalités à implémenter

### 1. Configuration des serveurs (`/api/config`)

- Formulaire pour configurer les deux serveurs IMAP :
  - Hôte, port, SSL/TLS, méthode d'auth (LOGIN, PLAIN)
- Bouton **Tester la connexion** qui vérifie host1 et host2 séparément
  via `imapsync --testslive` ou une connexion IMAP test
- Sauvegarde dans `data/config.json`

### 2. Gestion des comptes (`/api/accounts`)

- Import d'un fichier CSV avec le format :
  ```
  user1@ancien.com,user1@nouveau.com,MotDePasse1
  user2@ancien.com,user2@nouveau.com,AncienPass,NouveauPass
  ```
- Ajout / suppression / édition de comptes via l'interface
- Affichage du statut de chaque compte (en attente, en cours, réussi, erreur)

### 3. Lancement de la migration (`/api/migration/start`)

- Choix du mode : **simulation (--dry)** ou **réel**
- Choix du nombre de jobs parallèles (1 à 5)
- Options avancées :
  - `--automap` (activé par défaut)
  - `--skipcrossduplicates` (activé par défaut)
  - `--delete2` (désactivé par défaut)
  - Exclusion de dossiers (champ texte, ex: `Trash|Spam`)
  - Limite bande passante (octets/s, 0 = illimité)
- Chaque compte est lancé dans un **thread séparé** via `subprocess.Popen`
- Le statut de chaque job est stocké en mémoire + dans `data/jobs.json`

### 4. Tableau de bord en temps réel

- Métriques en haut : Total / Réussis / En cours / Erreurs
- Tableau des comptes avec :
  - Barre de progression (parsée depuis les logs imapsync)
  - Badge de statut coloré
  - Bouton pour voir le log complet
  - Bouton pour relancer uniquement ce compte
- **Polling toutes les 2 secondes** sur `/api/status` pour mettre à jour l'UI
  (pas de WebSocket, polling simple suffit)

### 5. Logs (`/api/logs/<username>`)

- Affichage du log brut imapsync pour un compte donné
- Colorisation des lignes : erreurs en rouge, succès en vert, info en bleu
- Filtre rapide : afficher seulement les erreurs

### 6. Rapport final (`/api/report`)

- Résumé : combien de comptes réussis / échoués / ignorés
- Liste des comptes en erreur avec le message d'erreur extrait du log
- Bouton export CSV du rapport

---

## Parsing des logs imapsync

Le runner doit extraire depuis les logs :

```python
# Exemples de patterns à parser :
# Progression : "Transferred 1240/3100 messages"
# Succès      : "Exiting with return value 0"
# Erreur auth : "AUTHENTICATIONFAILED"
# Erreur      : "Exiting with return value 1" (ou != 0)
```

Stocker pour chaque job :
```json
{
  "user1": "paul@ancien.com",
  "user2": "paul@nouveau.com",
  "status": "running",        // waiting | running | done | error
  "msgs_done": 1240,
  "msgs_total": 3100,
  "error_msg": "",
  "started_at": "2026-05-15T23:07:23",
  "ended_at": null
}
```

---

## Dockerfile

**L'image doit être 100% self-contained** : imapsync, toutes ses dépendances Perl,
et Python/Flask sont installés dans l'image. L'utilisateur n'installe rien sur sa
machine hôte — Docker suffit.

Utiliser `gilleslamiral/imapsync` comme image de base (imapsync déjà installé avec
toutes ses dépendances Perl), puis ajouter Python/Flask par-dessus :

```dockerfile
FROM gilleslamiral/imapsync

# Ajouter Python et pip par-dessus l'image imapsync existante
RUN apt-get update && apt-get install -y \
    python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip3 install -r requirements.txt --break-system-packages

COPY app/ .
CMD ["python3", "main.py"]
```

> Avantage : `gilleslamiral/imapsync` est l'image officielle imapsync, maintenue
> à jour, avec toutes les dépendances Perl déjà résolues. Pas besoin de les
> lister manuellement.

## docker-compose.yml

```yaml
services:
  imap-migrator:
    build: .
    ports:
      - "5000:5000"
    volumes:
      - ./data:/app/data
    restart: unless-stopped
```

---

## UI — Design & comportement

- Interface **single page** avec navigation par onglets :
  `Tableau de bord | Serveurs | Comptes | Lancer | Logs | Rapport`
- Thème sombre de préférence, propre et lisible
- Responsive (fonctionne sur écran 1280px minimum)
- Aucune dépendance externe JS (pas de React, pas de Vue)
  → HTML/CSS/JS pur, éventuellement un CDN pour les icônes (ex: tabler-icons)
- Le polling (`/api/status`) met à jour le tableau sans rechargement de page

---

## Points importants

1. **Sécurité minimale** : l'app est locale uniquement, pas d'auth nécessaire
2. **Gestion des erreurs** : si imapsync n'est pas trouvé, afficher un message clair
3. **Arrêt propre** : bouton "Arrêter" qui kill le subprocess du job en cours
4. **Idempotence** : relancer un compte déjà migré ne doit pas créer de doublons
   (grâce à `--skipcrossduplicates --useheader Message-Id`)
5. **Logs persistants** : les logs sont écrits dans `data/logs/<user>.log`
   et survivent au redémarrage du container

---

## Pour démarrer

```bash
# Construire et lancer
docker-compose up --build

# Accéder à l'app
open http://localhost:5000
```

---

## Livrable attendu

Génère **tous les fichiers** du projet avec le code complet et fonctionnel.
Commence par `docker-compose.yml` et `Dockerfile`, puis `app/main.py`,
puis `app/imapsync_runner.py`, puis `app/job_manager.py`,
et enfin `app/templates/index.html`.
