#!/usr/bin/env python
"""Test de réception du TP6 : démarre la pile Compose et vérifie neuf points.

Usage : python scripts/smoke_test.py [--keep] [--no-build]
  --keep      laisse la pile démarrée
  --no-build  réutilise les images existantes
Code de sortie 0 si tout passe, 1 sinon (utilisable en intégration continue).
"""
import argparse
import json
import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
RESULTATS: list[bool] = []


def compose(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["docker", "compose", *args], cwd=RACINE, capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def port(nom: str, defaut: str) -> str:
    """Même priorité que Compose : variable d'environnement, puis .env, puis défaut."""
    if nom in os.environ:
        return os.environ[nom]
    fichier = RACINE / ".env"
    for ligne in fichier.read_text(encoding="utf-8-sig").splitlines() if fichier.is_file() else []:
        if ligne.startswith(f"{nom}="):
            return ligne.split("=", 1)[1].strip()
    return defaut


def appeler(url: str, corps: dict | None = None) -> tuple[int, str]:
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
    requete = urllib.request.Request(url, data=donnees, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete, timeout=10) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")
    except OSError as e:
        return 0, str(e)


def noter(ok: bool, libelle: str, detail: str = "") -> None:
    RESULTATS.append(ok)
    print(f"[{'OK' if ok else 'ECHEC'}] {len(RESULTATS)}. {libelle}" + (f" : {detail}" if detail else ""))


def etiquette(url: str, texte: str) -> tuple[str, str]:
    code, corps = appeler(url, {"text": texte})
    return (json.loads(corps)["label"] if code == 200 else f"code {code}"), corps


def verifier(sans_build: bool) -> None:
    api = f"http://127.0.0.1:{port('API_PORT', '8000')}"
    ui = f"http://127.0.0.1:{port('UI_PORT', '8501')}"

    demarrage = compose("up", "-d", "--wait", *([] if sans_build else ["--build"]))
    noter(demarrage.returncode == 0, "docker compose up --wait",
          "" if demarrage.returncode == 0 else demarrage.stderr.strip()[-400:])

    code, corps = appeler(f"{api}/health")
    noter(code == 200, "/health répond 200", f"code {code}")
    noter(code == 200 and json.loads(corps)["status"] == "OK", "modèle chargé", corps)

    label, corps = etiquette(f"{api}/predict", "Livraison rapide, produit conforme, très satisfait")
    noter(label == "POSITIVE", "/predict, avis positif", corps)
    label, corps = etiquette(f"{api}/predict", "Produit cassé et service injoignable, à fuir")
    noter(label == "NEGATIVE", "/predict, avis négatif", corps)
    code, _ = appeler(f"{api}/predict", {"text": ""})
    noter(code == 422, "texte vide refusé", f"code {code}")

    code, corps = appeler(f"{ui}/_stcore/health")
    noter(code == 200, "l'interface Streamlit répond", corps)

    uid = compose("exec", "-T", "api", "id", "-u").stdout.strip()
    noter(uid == "10001", "l'API ne tourne pas en root", f"uid {uid or 'inconnu'}")
    fichiers = compose("exec", "-T", "api", "ls", "-a", "/app")
    noter(fichiers.returncode == 0 and ".env" not in fichiers.stdout.split(),
          "aucun .env dans l'image", " ".join(fichiers.stdout.split()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="laisser la pile démarrée")
    parser.add_argument("--no-build", action="store_true", help="réutiliser les images")
    args = parser.parse_args()
    try:
        verifier(args.no_build)
    finally:
        if not args.keep:
            compose("down")
            print("Pile arrêtée (docker compose down)")
    print(f"Résultat : {sum(RESULTATS)}/{len(RESULTATS)} vérifications réussies")
    return 0 if all(RESULTATS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
