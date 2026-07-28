# 🛡️ Workshop GitLab Ultimate Security — Scripts

Scripts et outils pour organiser un atelier hands-on de sensibilisation
à la sécurité applicative avec GitLab Ultimate.

## 📦 Contenu

| Fichier | Rôle | Cible |
|---------|------|-------|
| `init-mr-branches.py` | Crée les branches `mr/*` dans le repo de dev | Développeur (J-15) |
| `extract-patches.py` | Extrait les branches en catalogue YAML + kit atelier | Animateur (J-1) |
| `scoring-engine.py` | Calcule les scores finaux via l'API GitLab | Animateur (Jour J) |
| `.mr-meta.yaml.template` | Template de métadonnées pour chaque branche MR | Développeur |

## 🚀 Workflow complet

### 1. Développement (J-15 → J-1)

```bash
# Créer l'app CRM dans un repo GitLab/GitHub privé
git clone <repo-app>
cd repo-app

# Initialiser les branches MR
python3 init-mr-branches.py

# Pour chaque branche, implémenter la feature + vulnérabilité
git checkout mr/02-email-search
# ... coder ...
git push origin mr/02-email-search
# Créer une vraie MR dans GitLab pour tester les scans
```

### 2. Extraction (J-1)

```bash
python3 extract-patches.py \
    --repo ./repo-app \
    --output ./workshop-kit
```

Produit `workshop-kit/` contenant :
- `repo/` — Application nettoyée (branche main uniquement)
- `mr-catalog.yaml` — Catalogue des MR avec leurs patches
- `workshop` — CLI pour les équipes
- `.env.example` — Template de configuration

### 3. Jour J

```bash
# Pusher le repo nettoyé sur GitLab
cd workshop-kit/repo
git init && git add . && git commit -m "initial"
git remote add origin <GITLAB_URL>/<namespace>/workshop-team-X.git
git push -u origin main

# Distribuer workshop-kit.zip aux équipes
```

### 4. Scoring final

```bash
python3 scoring-engine.py \
    --gitlab-url <URL> \
    --teams team-alpha:123,team-bravo:456
```

## 🔧 Prérequis

- Python 3.9+
- `pip install pyyaml requests`
- GitLab Ultimate (pour Dependency Scanning et Container Scanning)
- Token GitLab avec scope `api`

## 📋 Types de vulnérabilités

| Type | Scan requis | Tiers GitLab |
|------|-------------|--------------|
| `SAST-SQLi` | SAST | Free+ |
| `SECRET` | Secret Detection | Free+ |
| `SCA` | Dependency Scanning | ⭐ Ultimate |
| `CONTAINER` | Container Scanning | ⭐ Ultimate |
