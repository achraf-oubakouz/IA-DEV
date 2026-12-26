"""Conformité du TP6 (20 tests) : lit les fichiers Docker et Compose, sans lancer Docker."""
import json
import re
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
RACINE = Path(__file__).resolve().parents[1]


def lire(nom: str) -> str:
    chemin = RACINE / nom
    assert chemin.is_file(), f"fichier absent : {nom}"
    return chemin.read_text(encoding="utf-8")


def instructions(nom: str = "Dockerfile") -> list[str]:
    """Une instruction par élément : commentaires retirés, lignes en « \\ » recollées."""
    lignes = [li for li in lire(nom).splitlines() if not li.lstrip().startswith("#")]
    texte = re.sub(r"\\\n\s*", " ", "\n".join(lignes))
    return [li.strip() for li in texte.splitlines() if li.strip()]


def services() -> dict:
    return yaml.safe_load(lire("docker-compose.yml"))["services"]


@pytest.mark.parametrize("motif", [".git", ".venv", ".env", "models/"])
def test_dockerignore_exclut(motif):
    assert motif in lire(".dockerignore").splitlines()


def test_image_de_base_epinglee():
    bases = [i for i in instructions() if i.startswith("FROM ")]
    assert bases and all(re.match(r"FROM python:3\.\d+-slim\b", b) for b in bases)


def test_construction_en_deux_etapes():
    ins = instructions()
    assert sum(i.startswith("FROM ") for i in ins) == 2
    assert any(i.startswith("COPY --from=") for i in ins)


def test_cache_dependances_avant_code():
    ins = instructions()
    installation = next(n for n, i in enumerate(ins) if i.startswith("RUN pip install"))
    code = next(n for n, i in enumerate(ins) if i.startswith("COPY api"))
    assert installation < code
    assert not any(i.startswith("COPY . ") for i in ins)


def test_pip_sans_cache():
    assert "PIP_NO_CACHE_DIR=1" in " ".join(instructions())


def test_utilisateur_non_root():
    utilisateurs = [i.split()[1] for i in instructions() if i.startswith("USER ")]
    assert utilisateurs and utilisateurs[-1] not in {"root", "0"}


def test_healthcheck_present():
    assert any(i.startswith("HEALTHCHECK") and "/health" in i for i in instructions())


def test_commande_forme_exec():
    commande = json.loads(instructions()[-1].removeprefix("CMD "))
    assert commande[0] == "uvicorn"
    assert commande[commande.index("--host") + 1] == "0.0.0.0"


def test_chemin_du_modele_lu_dans_l_environnement():
    assert re.search(r"(getenv|environ\.get)\(\s*[\"']MODEL_PATH", lire("src/predict.py"))


def test_env_ignore_par_git():
    assert subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=RACINE).returncode == 0


def test_env_example_documente_les_variables():
    cles = {li.split("=")[0] for li in lire(".env.example").splitlines() if "=" in li}
    assert {"API_PORT", "UI_PORT", "MLFLOW_PORT", "UVICORN_LOG_LEVEL"} <= cles


def test_modele_monte_en_lecture_seule():
    assert "./models:/models:ro" in services()["api"]["volumes"]


def test_api_configuree_par_env():
    api = services()["api"]
    assert api["env_file"] == ".env"
    assert api["environment"]["MODEL_PATH"].startswith("/models/")
    assert "${API_PORT" in api["ports"][0]


def test_healthcheck_de_l_api_dans_compose():
    assert "/health" in " ".join(services()["api"]["healthcheck"]["test"])


def test_ui_joint_l_api_par_son_nom():
    assert services()["ui"]["environment"]["API_URL"] == "http://api:8000"


def test_ui_attend_une_api_saine():
    assert services()["ui"]["depends_on"]["api"]["condition"] == "service_healthy"


def test_mlflow_est_facultatif():
    mlflow = services()["mlflow"]
    assert mlflow["profiles"] == ["tracking"]
    assert "mlflow-data:/mlflow" in mlflow["volumes"]
