#!/usr/bin/env python3
"""
Scoring Engine pour l'atelier GitLab Ultimate Security
À exécuter par l'animateur pour calculer les scores des équipes.
"""

import json
import requests
import os
from collections import defaultdict

GITLAB_URL = os.environ.get("GITLAB_URL", "https://gitlab.com")
TOKEN = os.environ.get("GITLAB_TOKEN", "")
HEADERS = {"PRIVATE-TOKEN": TOKEN}

# --- Configuration des équipes ---
TEAMS = {
    "team-a": {"project_id": 1, "name": "Équipe Alpha"},
    "team-b": {"project_id": 2, "name": "Équipe Bravo"},
}

# --- Catalogue des MR (doit correspondre au workshop CLI) ---
MR_CATALOG = {
    "MR01": {"business": 10, "devops": 0,  "vuln": None},
    "MR02": {"business": 15, "devops": 0,  "vuln": "SAST-SQLi"},
    "MR03": {"business": 10, "devops": 0,  "vuln": None},
    "MR04": {"business": 0,  "devops": 20, "vuln": None},
    "MR05": {"business": 15, "devops": 0,  "vuln": "SECRET"},
    "MR06": {"business": 0,  "devops": 15, "vuln": None},
    "MR07": {"business": 20, "devops": 0,  "vuln": "SCA"},
    "MR08": {"business": 0,  "devops": 10, "vuln": "CONTAINER"},
}

# --- Seuils de gravité des vulnérabilités ---
VULN_WEIGHTS = {
    "CRITICAL": 10,
    "HIGH": 5,
    "MEDIUM": 2,
    "LOW": 1,
}


def get_team_metrics(project_id: int) -> dict:
    """Récupère les métriques d'une équipe via l'API GitLab."""
    
    # 1. Compter les MR mergées
    mrs = requests.get(
        f"{GITLAB_URL}/api/v4/projects/{project_id}/merge_requests",
        headers=HEADERS,
        params={"state": "merged", "per_page": 100}
    )
    merged_mrs = mrs.json() if mrs.status_code == 200 else []
    
    # 2. Récupérer les vulnérabilités
    vulns = requests.get(
        f"{GITLAB_URL}/api/v4/projects/{project_id}/vulnerabilities",
        headers=HEADERS,
        params={"per_page": 100}
    )
    vulnerabilities = vulns.json() if vulns.status_code == 200 else []
    
    return {
        "merged_mrs": merged_mrs,
        "vulnerabilities": vulnerabilities,
    }


def parse_mr_type(mr_title: str) -> str | None:
    """Identifie le type de MR à partir de son titre."""
    for mr_id, info in MR_CATALOG.items():
        if info.get("title", "").lower() in mr_title.lower():
            return mr_id
    # Fallback: chercher par nom de branche source
    return None


def calculate_score(project_id: int) -> dict:
    """Calcule le score final d'une équipe."""
    metrics = get_team_metrics(project_id)
    
    business_points = 0
    devops_points = 0
    
    # Calculer les points à partir des MR mergées
    for mr in metrics["merged_mrs"]:
        mr_id = parse_mr_type(mr.get("title", ""))
        if mr_id and mr_id in MR_CATALOG:
            business_points += MR_CATALOG[mr_id]["business"]
            devops_points += MR_CATALOG[mr_id]["devops"]
    
    # Score de base : points métier × multiplicateur DevOps
    base_score = business_points * (100 + devops_points) / 100
    
    # Calculer le « risque cyber » à partir des vulnérabilités restantes
    active_vulns = [v for v in metrics["vulnerabilities"]
                    if v.get("state") not in ("resolved", "dismissed")]
    
    total_vuln_weight = 0
    critical_count = 0
    high_count = 0
    
    for vuln in active_vulns:
        severity = vuln.get("severity", "LOW")
        weight = VULN_WEIGHTS.get(severity, 1)
        total_vuln_weight += weight
        if severity == "CRITICAL":
            critical_count += 1
        elif severity == "HIGH":
            high_count += 1
    
    # Seuils de risque (paramétrables)
    # Seuil critique : au moins 1 CRITICAL ou 3+ HIGH ou weight > 15
    # Seuil moyen : au moins 1 HIGH ou weight > 5
    critical_threshold_met = (
        critical_count >= 1 or
        high_count >= 3 or
        total_vuln_weight >= 15
    )
    
    medium_threshold_met = (
        not critical_threshold_met and
        (high_count >= 1 or total_vuln_weight >= 5)
    )
    
    # Application du facteur de risque
    if critical_threshold_met:
        final_score = 0
        risk_level = "CRITIQUE"
        narrative = (
            "🔴 CYBERATTAQUE MAJEURE — Fuite de données sensibles ou déni de service.\n"
            "   Les vulnérabilités critiques ont été exploitées. La réputation de\n"
            "   l'entreprise est gravement compromise. Le PDG est furieux."
        )
    elif medium_threshold_met:
        final_score = base_score / 3
        risk_level = "MOYEN"
        narrative = (
            "🟡 INCIDENT DE SÉCURITÉ — Tentative d'intrusion partiellement réussie.\n"
            "   Les équipes SecOps ont dû intervenir en urgence. Déploiement retardé."
        )
    else:
        final_score = base_score
        risk_level = "FAIBLE"
        narrative = (
            "🟢 SÉCURISÉ — Aucun incident critique détecté. Les bonnes pratiques\n"
            "   de sécurité ont protégé l'application. Félicitations !"
        )
    
    return {
        "business_points": business_points,
        "devops_points": devops_points,
        "base_score": base_score,
        "risk_level": risk_level,
        "final_score": final_score,
        "narrative": narrative,
        "vuln_details": {
            "total": len(active_vulns),
            "critical": critical_count,
            "high": high_count,
            "total_weight": total_vuln_weight,
        },
    }


def display_scoreboard():
    """Affiche le tableau des scores pour toutes les équipes."""
    print("\n" + "=" * 80)
    print("🏆 SCOREBOARD — Atelier Sécurité GitLab Ultimate")
    print("=" * 80)
    
    results = {}
    for team_id, team_info in TEAMS.items():
        print(f"\n📊 Calcul du score pour {team_info['name']}...")
        try:
            score = calculate_score(team_info["project_id"])
            results[team_id] = {**team_info, **score}
        except Exception as e:
            print(f"  ❌ Erreur: {e}")
            results[team_id] = {**team_info, "error": str(e)}
    
    # Tri par score final décroissant
    ranked = sorted(
        [(k, v) for k, v in results.items() if "final_score" in v],
        key=lambda x: x[1]["final_score"],
        reverse=True
    )
    
    print("\n" + "=" * 80)
    print("📋 RÉSULTATS FINAUX")
    print("=" * 80)
    
    for rank, (team_id, data) in enumerate(ranked, 1):
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        medal = medals.get(rank, f"  {rank}.")
        
        print(f"\n{medal} {data['name']}")
        print(f"   Score final : {data['final_score']:.1f}")
        print(f"   Détail : {data['business_points']} pts métier × "
              f"(100 + {data['devops_points']} DevOps)/100 = {data['base_score']:.1f}")
        print(f"   Risque : {data['risk_level']}")
        print(f"   Vulnérabilités : {data['vuln_details']['total']} "
              f"({data['vuln_details']['critical']} critiques, "
              f"{data['vuln_details']['high']} hautes)")
        print(f"   {data['narrative']}")
    
    print("\n" + "=" * 80)


if __name__ == "__main__":
    display_scoreboard()