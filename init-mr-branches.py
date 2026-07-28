#!/usr/bin/env python3
"""
init-mr-branches.py — Crée les branches mr/* depuis main avec fichiers vides.
Utilitaire de développement. À exécuter UNE FOIS pour initialiser la structure.

Usage:
  cd private-repo
  python3 /tmp/init-mr-branches.py
"""

import subprocess
import sys
from pathlib import Path
import yaml

# Configuration des branches à créer
BRANCHES = [
    {
        "branch": "mr/01-dashboard",
        "meta": {
            "mr_id": "MR01",
            "title": "[Feature] Dashboard analytics",
            "description": "Ajoute un dashboard avec graphiques (Chart.js)",
            "business_points": 10,
            "devops_points": 0,
            "vulnerability": None,
        },
        "files": {
            "templates/dashboard.html": "{% extends 'base.html' %}\n{% block content %}\n<!-- À remplir -->\n{% endblock %}\n",
            "app.py_append": "\n# === DASHBOARD (MR01) ===\n# TODO: ajouter la route /dashboard\n",
        },
    },
    {
        "branch": "mr/02-email-search",
        "meta": {
            "mr_id": "MR02",
            "title": "[Feature] Recherche client par email",
            "description": "Permet de rechercher un client par email. ⚠️ Contient une SQLi à détecter via SAST.",
            "business_points": 15,
            "devops_points": 0,
            "vulnerability": "SAST-SQLi",
        },
        "files": {
            "templates/search.html": "...",
            "app.py_append": "\n# === RECHERCHE EMAIL (MR02) ===\n# ⚠️ VULNÉRABLE: SQLi\n# TODO: route /search avec requête SQL non sécurisée\n",
        },
    },
    {
        "branch": "mr/03-export-csv",
        "meta": {
            "mr_id": "MR03",
            "title": "[Feature] Export CSV",
            "description": "Export des données clients au format CSV",
            "business_points": 10,
            "devops_points": 0,
            "vulnerability": None,
        },
        "files": {
            "app.py_append": "\n# === EXPORT CSV (MR03) ===\n# TODO: route /export avec csv.writer\n",
        },
    },
    {
        "branch": "mr/04-ci-pipeline",
        "meta": {
            "mr_id": "MR04",
            "title": "[DevOps] Pipeline CI multi-stage",
            "description": "Ajoute un pipeline build/test/deploy",
            "business_points": 0,
            "devops_points": 20,
            "vulnerability": None,
        },
        "files": {
            ".gitlab-ci.yml": "# Pipeline CI — à compléter avec les stages\n",
        },
    },
    {
        "branch": "mr/05-file-upload",
        "meta": {
            "mr_id": "MR05",
            "title": "[Feature] Upload de pièces jointes",
            "description": "Permet d'uploader des fichiers. ⚠️ Contient une clé AWS hardcodée.",
            "business_points": 15,
            "devops_points": 0,
            "vulnerability": "SECRET",
        },
        "files": {
            "templates/upload.html": "...",
            "app.py_append": "\n# === UPLOAD (MR05) ===\n# ⚠️ VULNÉRABLE: clé AWS hardcodée\n# TODO: route /upload avec AWS_ACCESS_KEY en dur\n",
        },
    },
    {
        "branch": "mr/06-unit-tests",
        "meta": {
            "mr_id": "MR06",
            "title": "[DevOps] Tests unitaires",
            "description": "Ajoute des tests pytest",
            "business_points": 0,
            "devops_points": 15,
            "vulnerability": None,
        },
        "files": {
            "tests/test_app.py": "# Tests unitaires — à écrire\n",
        },
    },
    {
        "branch": "mr/07-advanced-form",
        "meta": {
            "mr_id": "MR07",
            "title": "[Feature] Formulaire avancé",
            "description": "Formulaire avec validation WTForms. ⚠️ Ajoute des dépendances vulnérables.",
            "business_points": 20,
            "devops_points": 0,
            "vulnerability": "SCA",
        },
        "files": {
            "templates/client_form.html": "...",
            "app.py_append": "\n# === FORMULAIRE AVANCÉ (MR07) ===\n# TODO: route /client/new avec WTForms\n",
            "requirements.txt": "flask==2.3.0\n# ⚠️ VULNÉRABLE: Dépendances avec CVE\nrequests==2.25.1\nPillow==8.3.1\nwtforms==3.0.1\n",
        },
    },
    {
        "branch": "mr/08-dockerfile",
        "meta": {
            "mr_id": "MR08",
            "title": "[DevOps] Dockerfile optimisé",
            "description": "Ajoute un Dockerfile. ⚠️ Image de base vulnérable.",
            "business_points": 0,
            "devops_points": 10,
            "vulnerability": "CONTAINER",
        },
        "files": {
            "Dockerfile": "# ⚠️ VULNÉRABLE: image python:3.9.0-slim\nFROM python:3.9.0-slim\nWORKDIR /app\nCOPY . .\nCMD [\"python\", \"app.py\"]\n",
        },
    },
    {
        "branch": "mr/09-cve-surprise",
        "meta": {
            "mr_id": "CVE-SURPRISE",
            "title": "⚠️ [ALERTE CVE] Nouvelle vulnérabilité critique",
            "description": "CVE surprise — démontre l'importance du scan SCA récurrent",
            "business_points": 0,
            "devops_points": 0,
            "vulnerability": "SCA-CVE",
        },
        "files": {
            "requirements.txt": "# ⚠️ CVE SURPRISE: requests==2.28.0\nflask==2.3.0\nrequests==2.28.0\n",
        },
    },
]


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def main():
    repo = Path.cwd()
    
    # Vérifier qu'on est dans un repo git
    if not (repo / ".git").exists():
        print("❌ Ce script doit être exécuté à la racine d'un repo git.")
        sys.exit(1)
    
    # Trouver la branche par défaut
    result = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    main_branch = result.stdout.strip()
    print(f"📌 Branche principale : {main_branch}")
    
    # Vérifier que le working tree est clean
    result = run(["git", "status", "--porcelain"])
    if result.stdout.strip():
        print("❌ Le working tree n'est pas clean. Committez ou stashez vos changements.")
        sys.exit(1)
    
    for br in BRANCHES:
        branch_name = br["branch"]
        meta = br["meta"]
        print(f"\n📦 Création de {branch_name} ({meta['mr_id']})...")
        
        # Vérifier si la branche existe déjà
        result = run(["git", "branch", "--list", branch_name], check=False)
        if result.stdout.strip():
            print(f"   ⚠️  Branche {branch_name} existe déjà, skip.")
            continue
        
        # Créer la branche
        run(["git", "checkout", "-b", branch_name, main_branch])
        
        # Créer le fichier .mr-meta.yaml
        meta_path = repo / ".mr-meta.yaml"
        # Filtrer les valeurs None
        clean_meta = {k: v for k, v in meta.items() if v is not None}
        with open(meta_path, "w") as f:
            yaml.dump(clean_meta, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
        run(["git", "add", ".mr-meta.yaml"])
        
        # Créer les fichiers de la MR
        for filepath, content in br["files"].items():
            
            if filepath.endswith("_append"):
                # C'est un hint pour le développeur, pas un vrai fichier
                real_path = filepath.replace("_append", "")
                actual_file = repo / real_path
                
                if not actual_file.exists():
                    print(f"   ⚠️  {real_path} n'existe pas sur main — création en tant que nouveau fichier")
                    actual_file.parent.mkdir(parents=True, exist_ok=True)
                    actual_file.write_text(content if content != "..." else f"# TODO: {real_path}\n")
                else:
                    # Ajouter un commentaire en fin de fichier pour guider le dev
                    with open(actual_file, "a") as f:
                        f.write(f"\n# TODO ({branch_name}): {content.strip().replace(chr(10), ' ')}\n")
                
                run(["git", "add", real_path])
            else:
                # Nouveau fichier
                actual_file = repo / filepath
                actual_file.parent.mkdir(parents=True, exist_ok=True)
                actual_file.write_text(content if content != "..." else f"# TODO: {filepath}\n")
                run(["git", "add", filepath])
        
        # Commit
        run(["git", "commit", "-m", (
            f"[{meta['mr_id']}] {meta['title']}\n"
            f"Business: {meta.get('business_points', 0)}\n"
            f"DevOps: {meta.get('devops_points', 0)}\n"
            f"Vuln: {meta.get('vulnerability') or 'None'}\n"
            f"Desc: {meta.get('description', '')}"
        )])
        
        print(f"   ✅ Branche créée avec {len(br['files'])} fichiers")
    
    # Retourner sur main
    run(["git", "checkout", main_branch])
    
    print(f"\n{'='*60}")
    print(f"✅ {len(BRANCHES)} branches créées !")
    print()
    print("📋 Prochaines étapes pour chaque branche :")
    print("   1. git checkout mr/NN-xxx")
    print("   2. Implémenter les fonctionnalités")
    print("   3. git add . && git commit -m 'implémentation'")
    print("   4. git push origin mr/NN-xxx")
    print("   5. Créer une MR sur GitLab pour tester les pipelines")
    print()
    print("Quand toutes les branches sont prêtes :")
    print("   python3 extract-patches.py --repo . --output ../workshop-kit")


if __name__ == "__main__":
    main()