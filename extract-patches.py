#!/usr/bin/env python3
"""
Extract Patches — Script J-1
============================
Prend un repo avec des branches mr/* et produit un kit atelier :
  - Un repo nettoyé (main uniquement)
  - Un catalogue YAML de toutes les MR avec leurs patches
  - Le script workshop CLI

Usage:
  python3 extract-patches.py \
    --repo ./private-repo \
    --output ./workshop-kit \
    --main-branch main

Format attendu des branches :
  mr/NN-descriptif  (ex: mr/01-dashboard, mr/02-email-search)

Métadonnées des branches :
  On lit le message du dernier commit de chaque branche.
  Format attendu du message de commit :
    [MR01] Feature: Dashboard analytics
    Business: 10
    DevOps: 0
    Vuln: SAST-SQLi
    Desc: Ajoute un dashboard avec graphiques des ventes

  OU via un fichier .mr-meta.yaml à la racine de la branche.
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import yaml  # pip install pyyaml


def run(cmd: list[str], cwd: Path = None, check: bool = True) -> subprocess.CompletedProcess:
    """Run a command and return the result."""
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, check=check)


def parse_mr_meta_from_commit(repo_path: Path, branch: str) -> dict | None:
    """Try to extract MR metadata from the last commit message on the branch."""
    try:
        result = run(["git", "log", "-1", "--format=%B", branch], cwd=repo_path)
        message = result.stdout.strip()
        
        meta = {}
        lines = message.split("\n")
        
        # First line: [MRxx] Type: Title
        first_line = lines[0] if lines else ""
        if first_line.startswith("[MR") and "]" in first_line:
            mr_id = first_line[1:first_line.index("]")]
            rest = first_line[first_line.index("]")+1:].strip()
            if ":" in rest:
                meta["mr_id"] = mr_id
                meta["title"] = rest.strip()
        
        # Parse key: value lines
        for line in lines[1:]:
            line = line.strip()
            if ":" in line:
                key, _, value = line.partition(":")
                key = key.strip().lower()
                value = value.strip()
                
                if key == "business":
                    meta["business_points"] = int(value)
                elif key == "devops":
                    meta["devops_points"] = int(value)
                elif key == "vuln":
                    meta["vulnerability"] = value if value.lower() != "none" else None
                elif key == "desc":
                    meta["description"] = value
        
        if "mr_id" in meta and "title" in meta:
            return meta
    except Exception:
        pass
    return None


def parse_mr_meta_from_file(repo_path: Path, branch: str) -> dict | None:
    """Try to extract MR metadata from .mr-meta.yaml on the branch."""
    try:
        # Get the file content from the branch
        result = run(
            ["git", "show", f"{branch}:.mr-meta.yaml"],
            cwd=repo_path, check=False
        )
        if result.returncode == 0:
            return yaml.safe_load(result.stdout)
    except Exception:
        pass
    return None


def get_mr_metadata(repo_path: Path, branch: str) -> dict:
    """Extract MR metadata from the branch (commit message or .mr-meta.yaml)."""
    # Try .mr-meta.yaml first, then commit message
    meta = parse_mr_meta_from_file(repo_path, branch)
    if meta:
        return meta
    
    meta = parse_mr_meta_from_commit(repo_path, branch)
    if meta:
        return meta
    
    # Fallback: generate from branch name
    branch_name = branch.replace("mr/", "").replace("mr\\", "")
    parts = branch_name.split("-", 1)
    mr_num = parts[0] if parts else branch_name
    desc = parts[1].replace("-", " ").title() if len(parts) > 1 else branch_name
    
    return {
        "mr_id": f"MR{mr_num}",
        "title": f"[Feature] {desc}",
        "description": f"Merge request automatique: {desc}",
        "business_points": 10,
        "devops_points": 0,
        "vulnerability": None,
    }


def extract_file_changes(repo_path: Path, branch: str, main_branch: str) -> list[dict]:
    """
    For each file that differs between branch and main, determine the action
    (create, append, replace) and extract the content to add.
    
    Returns a list of {path, action, content}.
    """
    # Get list of files changed in this branch vs main
    result = run(
        ["git", "diff", "--name-status", main_branch, branch],
        cwd=repo_path
    )
    
    changes = []
    for line in result.stdout.strip().split("\n"):
        if not line.strip():
            continue
        
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        
        status = parts[0]   # A (added), M (modified), D (deleted), R (renamed)
        filepath = parts[1] if len(parts) == 2 else parts[2]
        
        if status == "D":
            # Deleted files — ignore for workshop purposes
            continue
        
        # Get file content on the branch
        try:
            content_result = run(
                ["git", "show", f"{branch}:{filepath}"],
                cwd=repo_path, check=False
            )
            if content_result.returncode != 0:
                continue
            content = content_result.stdout
        except Exception:
            continue
        
        # Determine action based on status
        if status == "A":
            # New file — create
            action = "create"
        elif status in ("M", "R"):
            # Modified/renamed — check if main has this file
            main_check = run(
                ["git", "show", f"{main_branch}:{filepath}"],
                cwd=repo_path, check=False
            )
            if main_check.returncode != 0:
                action = "create"  # File doesn't exist on main
            else:
                # File exists on main — determine if append or replace
                # Heuristic: if the file is "standalone" (config, Dockerfile, etc.)
                # → replace. If it's code (app.py) → append the diff.
                main_content = main_check.stdout
                
                standalone_patterns = [
                    ".gitlab-ci.yml", "Dockerfile", "docker-compose",
                    "requirements.txt", "package.json", "Gemfile",
                    ".env.example", "README.md",
                ]
                
                if any(filepath.endswith(p) for p in standalone_patterns):
                    action = "replace"
                else:
                    # For code files, try to compute only the added lines
                    diff_result = run(
                        ["git", "diff", main_branch, branch, "--", filepath],
                        cwd=repo_path
                    )
                    
                    # Extract only added lines (lines starting with +)
                    # This is a simplification — full replace for safety
                    action = "replace"
        
        changes.append({
            "path": filepath,
            "action": action,
            "content": content,
        })
    
    return changes


def extract_branches(repo_path: Path, main_branch: str) -> list[dict]:
    """Extract all mr/* branches with their metadata and file changes."""
    # List branches matching mr/*
    result = run(["git", "branch", "-a"], cwd=repo_path)
    
    mr_branches = []
    for line in result.stdout.split("\n"):
        line = line.strip().lstrip("*").strip()
        if line.startswith("remotes/"):
            # Remote branch — strip remote prefix
            line = "/".join(line.split("/")[2:])
        
        if line.startswith("mr/") or line.startswith("feature/workshop-"):
            if line != f"remotes/origin/{line}":  # avoid duplicates
                mr_branches.append(line)
    
    # Deduplicate
    mr_branches = sorted(set(b for b in mr_branches if b != main_branch))
    
    if not mr_branches:
        print("⚠️  Aucune branche mr/* trouvée !")
        print("   Les branches doivent être nommées : mr/01-nom, mr/02-nom, etc.")
        return []
    
    catalog = []
    for branch in mr_branches:
        print(f"  📦 Traitement de {branch}...")
        
        meta = get_mr_metadata(repo_path, branch)
        files = extract_file_changes(repo_path, branch, main_branch)
        
        entry = {
            **meta,
            "branch": branch,
            "files": files,
        }
        catalog.append(entry)
        print(f"     → {meta['mr_id']}: {meta['title']} ({len(files)} fichiers)")
        if meta.get("vulnerability"):
            print(f"     ⚠️  Vulnérabilité: {meta['vulnerability']}")
    
    return catalog


def create_clean_repo(source_path: Path, dest_path: Path, main_branch: str):
    """Create a clean copy of the repo with only the main branch."""
    if dest_path.exists():
        shutil.rmtree(dest_path)
    
    # Clone with --single-branch to get only main
    run([
        "git", "clone", "--single-branch", "--branch", main_branch,
        str(source_path.absolute()), str(dest_path)
    ])
    
    # Remove .git — teams will re-init when they start
    git_dir = dest_path / ".git"
    if git_dir.exists():
        shutil.rmtree(git_dir)
    
    # Also remove any mr-meta files if they were on main
    meta_file = dest_path / ".mr-meta.yaml"
    if meta_file.exists():
        meta_file.unlink()
    
    print(f"  ✅ Repo nettoyé créé dans {dest_path}")


def generate_workshop_cli(output_dir: Path):
    """Generate the workshop CLI script that reads the YAML catalog."""
    cli_content = textwrap.dedent("""\
    #!/usr/bin/env python3
    '''
    Workshop CLI — Atelier Sécurité GitLab Ultimate
    Lit le catalogue mr-catalog.yaml et interagit avec GitLab.
    
    Usage:
      source .env
      ./workshop list
      ./workshop trigger MR02
      ./workshop status
      ./workshop scan-help
    '''
    
    import os
    import sys
    import requests
    import yaml
    
    # ─── Configuration ───
    GITLAB_URL  = os.environ.get("GITLAB_URL", "").rstrip("/")
    PROJECT_ID  = os.environ.get("PROJECT_ID", "")
    TOKEN       = os.environ.get("GITLAB_TOKEN", "")
    HEADERS     = {"PRIVATE-TOKEN": TOKEN}
    
    if not all([GITLAB_URL, PROJECT_ID, TOKEN]):
        print("❌ Variables d'environnement manquantes.")
        print("   Sourcez le fichier .env fourni :")
        print("   $ source .env")
        sys.exit(1)
    
    # ─── Charger le catalogue ───
    CATALOG_PATH = os.path.join(os.path.dirname(__file__), "mr-catalog.yaml")
    
    if not os.path.exists(CATALOG_PATH):
        print(f"❌ Catalogue introuvable : {CATALOG_PATH}")
        sys.exit(1)
    
    with open(CATALOG_PATH) as f:
        CATALOG = yaml.safe_load(f)
    
    MR_CATALOG = CATALOG.get("merge_requests", {})
    MAIN_BRANCH = CATALOG.get("base_branch", "main")
    
    
    # ─── Utilitaires API GitLab ───
    
    def api_get(path, params=None):
        resp = requests.get(f"{GITLAB_URL}/api/v4{path}", headers=HEADERS, params=params or {})
        return resp
    
    def api_post(path, json_data=None):
        resp = requests.post(f"{GITLAB_URL}/api/v4{path}", headers=HEADERS, json=json_data or {})
        return resp
    
    def api_put(path, json_data=None):
        resp = requests.put(f"{GITLAB_URL}/api/v4{path}", headers=HEADERS, json=json_data or {})
        return resp
    
    
    def create_branch_and_apply_patches(mr_id, info):
        """Crée une branche et applique les patches du catalogue."""
        branch_name = f"workshop/{mr_id.lower()}"
        
        # Vérifier si la branche existe déjà
        resp = api_get(f"/projects/{PROJECT_ID}/repository/branches/{branch_name}")
        if resp.status_code == 200:
            print(f"   ℹ️  Branche {branch_name} déjà existante, réutilisation.")
            return branch_name
        
        # Créer la branche depuis main
        resp = api_post(f"/projects/{PROJECT_ID}/repository/branches", {
            "branch": branch_name,
            "ref": MAIN_BRANCH,
        })
        
        if resp.status_code not in (200, 201):
            print(f"   ❌ Erreur création branche: {resp.json()}")
            return None
        
        # Appliquer chaque fichier du patch
        for file_info in info.get("files", []):
            filepath = file_info["path"]
            content = file_info["content"]
            action = file_info.get("action", "create")
            
            encoded_path = filepath.replace("/", "%2F")
            
            if action == "create":
                # Nouveau fichier
                resp = api_post(
                    f"/projects/{PROJECT_ID}/repository/files/{encoded_path}",
                    {
                        "branch": branch_name,
                        "content": content,
                        "commit_message": f"feat({mr_id}): {info.get('title', '')}",
                    }
                )
            elif action in ("replace", "append"):
                # Fichier existant — récupérer le contenu actuel
                file_resp = api_get(
                    f"/projects/{PROJECT_ID}/repository/files/{encoded_path}",
                    {"ref": branch_name}
                )
                
                if file_resp.status_code == 200:
                    import base64
                    existing = base64.b64decode(file_resp.json()["content"]).decode("utf-8")
                    
                    if action == "append":
                        new_content = existing + "\\n" + content
                    else:
                        new_content = content
                    
                    resp = api_put(
                        f"/projects/{PROJECT_ID}/repository/files/{encoded_path}",
                        {
                            "branch": branch_name,
                            "content": new_content,
                            "commit_message": f"feat({mr_id}): {info.get('title', '')}",
                        }
                    )
                else:
                    # Le fichier n'existe pas encore, le créer
                    resp = api_post(
                        f"/projects/{PROJECT_ID}/repository/files/{encoded_path}",
                        {
                            "branch": branch_name,
                            "content": content,
                            "commit_message": f"feat({mr_id}): {info.get('title', '')}",
                        }
                    )
            
            if resp.status_code not in (200, 201):
                print(f"   ⚠️  Erreur sur {filepath}: {resp.json().get('message', resp.text)}")
        
        return branch_name
    
    
    def create_merge_request(mr_id, info, branch_name):
        """Crée la Merge Request."""
        # Vérifier si une MR existe déjà
        resp = api_get(
            f"/projects/{PROJECT_ID}/merge_requests",
            {"source_branch": branch_name, "state": "opened"}
        )
        if resp.status_code == 200 and resp.json():
            mr = resp.json()[0]
            print(f"   ℹ️  MR déjà existante : {mr['web_url']}")
            return mr
        
        resp = api_post(f"/projects/{PROJECT_ID}/merge_requests", {
            "source_branch": branch_name,
            "target_branch": MAIN_BRANCH,
            "title": info.get("title", f"MR {mr_id}"),
            "description": info.get("description", ""),
            "remove_source_branch": False,
        })
        
        if resp.status_code == 201:
            return resp.json()
        else:
            print(f"   ❌ Erreur création MR: {resp.json()}")
            return None
    
    
    # ─── Commandes ───
    
    def cmd_list():
        print()
        print("=" * 70)
        print("📋 CATALOGUE DES MERGE REQUESTS")
        print("=" * 70)
        
        for mr_id, info in MR_CATALOG.items():
            vuln = info.get("vulnerability")
            vuln_icon = "⚠️ " if vuln else "✅"
            vuln_text = vuln if vuln else "clean"
            
            bp = info.get("business_points", 0)
            dp = info.get("devops_points", 0)
            
            pts = []
            if bp: pts.append(f"💼 {bp} pts métier")
            if dp: pts.append(f"🔧 {dp} pts DevOps")
            
            num_files = len(info.get("files", []))
            
            print(f"\\n  [{mr_id}] {info.get('title', '?')}")
            print(f"  {vuln_icon} Vulnérabilité: {vuln_text}")
            print(f"  📍 {', '.join(pts) if pts else 'Aucun point'}")
            print(f"  📝 {info.get('description', '')} ({num_files} fichier(s))")
        
        print()
        print("-" * 70)
        print("💡 Commandes :")
        print("   ./workshop trigger <MR_ID>    Déclencher une MR")
        print("   ./workshop status             Voir l'état actuel")
        print("   ./workshop scan-help          Aide pour configurer les scans")
        print("=" * 70)
        print()
    
    
    def cmd_trigger(mr_id):
        if mr_id not in MR_CATALOG:
            print(f"❌ MR inconnue : {mr_id}")
            print(f"   MR disponibles : {', '.join(MR_CATALOG.keys())}")
            return
        
        info = MR_CATALOG[mr_id]
        print(f"\\n🚀 Déclenchement de {mr_id} : {info.get('title', '?')}")
        print(f"   {info.get('description', '')}")
        
        branch = create_branch_and_apply_patches(mr_id, info)
        if not branch:
            return
        
        mr = create_merge_request(mr_id, info, branch)
        if mr:
            print(f"\\n✅ MR créée avec succès !")
            print(f"   🔗 {mr['web_url']}")
            print(f"   💼 Points métier : {info.get('business_points', 0)}")
            print(f"   🔧 Points DevOps : {info.get('devops_points', 0)}")
            
            vuln = info.get("vulnerability")
            if vuln:
                print(f"\\n   ⚠️  Cette MR peut contenir une vulnérabilité !")
                print(f"   💡 Lancez un scan de sécurité avant de merger.")
                print(f"       Tapez ./workshop scan-help pour voir comment.")
        print()
    
    
    def cmd_status():
        print("\\n" + "=" * 70)
        print("📊 STATUT DU PROJET")
        print("=" * 70)
        
        # Pipelines
        resp = api_get(f"/projects/{PROJECT_ID}/pipelines", {
            "per_page": 5, "order_by": "updated_at", "sort": "desc"
        })
        print(f"\\n🔧 Derniers pipelines :")
        if resp.status_code == 200:
            for p in resp.json()[:3]:
                icon = {"success": "✅", "failed": "❌", "running": "🔄", "pending": "⏳"}
                print(f"   {icon.get(p['status'], '•')} {p['status']} — {p.get('ref', '?')}")
                print(f"     {p.get('web_url', '')}")
        else:
            print("   Aucun pipeline")
        
        # Vulnérabilités
        resp = api_get(f"/projects/{PROJECT_ID}/vulnerabilities", {"per_page": 50})
        print(f"\\n🛡️  Vulnérabilités :")
        if resp.status_code == 200:
            vulns = resp.json()
            active = [v for v in vulns if v.get("state") not in ("resolved", "dismissed")]
            if active:
                by_sev = {}
                for v in active:
                    sev = v.get("severity", "UNKNOWN")
                    by_sev[sev] = by_sev.get(sev, 0) + 1
                
                print(f"   Actives : {len(active)}")
                for sev in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]:
                    if sev in by_sev:
                        emoji = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "LOW": "🟢", "INFO": "ℹ️"}
                        print(f"     {emoji.get(sev, '•')} {sev}: {by_sev[sev]}")
            else:
                print("   ✅ Aucune vulnérabilité active")
        print()
    
    
    def cmd_scan_help():
        print(r'''
    ╔══════════════════════════════════════════════════════════════╗
    ║          🔧 CONFIGURATION DES SCANS DE SÉCURITÉ             ║
    ╚══════════════════════════════════════════════════════════════╝
    
    Ajoutez ces lignes à votre .gitlab-ci.yml :
    
    ┌─── SAST (Static Application Security Testing) ─────────────────┐
    │ include:                                                       │
    │   - template: Security/SAST.gitlab-ci.yml                      │
    │ sast:                                                          │
    │   stage: test                                                  │
    └────────────────────────────────────────────────────────────────┘
    
    ┌─── Secret Detection ───────────────────────────────────────────┐
    │ include:                                                       │
    │   - template: Security/Secret-Detection.gitlab-ci.yml          │
    │ secret_detection:                                              │
    │   stage: test                                                  │
    └────────────────────────────────────────────────────────────────┘
    
    ┌─── Dependency Scanning (SCA) — ⭐ ULTIMATE ⭐ ──────────────────┐
    │ include:                                                       │
    │   - template: Security/Dependency-Scanning.gitlab-ci.yml       │
    │ dependency_scanning:                                           │
    │   stage: test                                                  │
    └────────────────────────────────────────────────────────────────┘
    
    ┌─── Container Scanning — ⭐ ULTIMATE ⭐ ─────────────────────────┐
    │ include:                                                       │
    │   - template: Security/Container-Scanning.gitlab-ci.yml        │
    │ container_scanning:                                            │
    │   stage: test                                                  │
    └────────────────────────────────────────────────────────────────┘
    
    💡 Les scans s'exécutent sur chaque push et chaque MR.
    ''')
    
    
    # ─── Main ───
    
    if __name__ == "__main__":
        if len(sys.argv) < 2:
            print("Usage: workshop [list|trigger <MR_ID>|status|scan-help]")
            sys.exit(0)
        
        cmd = sys.argv[1]
        if cmd == "list":
            cmd_list()
        elif cmd == "trigger":
            if len(sys.argv) < 3:
                print("❌ Spécifiez un ID : workshop trigger MR02")
            else:
                cmd_trigger(sys.argv[2])
        elif cmd == "status":
            cmd_status()
        elif cmd == "scan-help":
            cmd_scan_help()
        else:
            print(f"❌ Commande inconnue : {cmd}")
    """)
    
    cli_path = output_dir / "workshop"
    cli_path.write_text(cli_content)
    cli_path.chmod(0o755)
    print(f"  ✅ Workshop CLI généré : {cli_path}")


def generate_env_example(output_dir: Path):
    """Generate .env.example file."""
    env_content = textwrap.dedent("""\
    # Configuration de l'atelier — À remplir par chaque équipe
    export GITLAB_URL="https://gitlab.example.com"
    export PROJECT_ID="123"
    export GITLAB_TOKEN="glpat-xxxxxxxxxxxx"
    """)
    (output_dir / ".env.example").write_text(env_content)
    print(f"  ✅ .env.example généré")


def generate_yaml_catalog(catalog: list[dict], output_dir: Path, main_branch: str):
    """Generate the mr-catalog.yaml file."""
    mr_dict = {}
    for entry in catalog:
        mr_id = entry["mr_id"]
        mr_dict[mr_id] = {
            "title": entry["title"],
            "description": entry.get("description", ""),
            "business_points": entry.get("business_points", 0),
            "devops_points": entry.get("devops_points", 0),
            "vulnerability": entry.get("vulnerability"),
            "branch": entry.get("branch", ""),
            "files": entry.get("files", []),
        }
    
    catalog_yaml = {
        "version": 1,
        "base_branch": main_branch,
        "merge_requests": mr_dict,
    }
    
    catalog_path = output_dir / "mr-catalog.yaml"
    with open(catalog_path, "w") as f:
        yaml.dump(catalog_yaml, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    
    print(f"  ✅ Catalogue généré : {catalog_path} ({len(mr_dict)} MR)")


def main():
    parser = argparse.ArgumentParser(
        description="Extrait les branches mr/* d'un repo en kit atelier"
    )
    parser.add_argument("--repo", required=True, help="Chemin vers le repo source (branches mr/*)")
    parser.add_argument("--output", required=True, help="Dossier de sortie pour le kit atelier")
    parser.add_argument("--main-branch", default="main", help="Nom de la branche principale")
    args = parser.parse_args()
    
    repo_path = Path(args.repo).resolve()
    output_dir = Path(args.output).resolve()
    
    if not repo_path.exists():
        print(f"❌ Repo introuvable : {repo_path}")
        sys.exit(1)
    
    print("=" * 60)
    print("🔧 EXTRACTION DES PATCHS POUR L'ATELIER")
    print("=" * 60)
    print(f"   Repo source : {repo_path}")
    print(f"   Dossier sortie : {output_dir}")
    print(f"   Branche principale : {args.main_branch}")
    print()
    
    # 1. Extraire les branches et leurs patches
    print("📦 Étape 1 : Extraction des branches mr/*...")
    catalog = extract_branches(repo_path, args.main_branch)
    print(f"   → {len(catalog)} branches trouvées\n")
    
    # 2. Créer le repo nettoyé
    print("🧹 Étape 2 : Création du repo nettoyé (main uniquement)...")
    clean_repo_dir = output_dir / "repo"
    create_clean_repo(repo_path, clean_repo_dir, args.main_branch)
    
    # 3. Générer le catalogue YAML
    print("\n📝 Étape 3 : Génération du catalogue YAML...")
    generate_yaml_catalog(catalog, output_dir, args.main_branch)
    
    # 4. Générer le workshop CLI
    print("\n🔨 Étape 4 : Génération du workshop CLI...")
    generate_workshop_cli(output_dir)
    
    # 5. Générer .env.example
    print("\n📧 Étape 5 : Fichiers de configuration...")
    generate_env_example(output_dir)
    
    # 6. Résumé
    print("\n" + "=" * 60)
    print("✅ KIT ATELIER PRÊT")
    print("=" * 60)
    print(f"""
    {output_dir}/
    ├── repo/              ← Repo nettoyé (main uniquement) → à pusher sur GitLab
    ├── mr-catalog.yaml    ← Catalogue des MR ({len(catalog)} entrées)
    ├── workshop           ← CLI pour les équipes
    └── .env.example       ← Template de configuration

    📋 Prochaines étapes :
    1. cd {output_dir}/repo && git init && git add . && git commit -m "initial"
    2. git remote add origin <URL_DU_REPO_PUBLIC>
    3. git push -u origin main
    4. Distribuer {output_dir}.zip aux équipes
    """)


if __name__ == "__main__":
    main()