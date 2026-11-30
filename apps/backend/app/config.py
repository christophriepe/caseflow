import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent.parent

# packages/form-definitions: the Questionnaires (questionnaires/**/*.json).
# In Docker it is copied to /backend/form-definitions (see Dockerfile).
FORM_DEFINITIONS_DIR = Path(
    os.environ.get("FORM_DEFINITIONS_DIR", REPO_DIR / "packages" / "form-definitions")
).resolve()
QUESTIONNAIRE_DIR = FORM_DEFINITIONS_DIR / "questionnaires"

# apps/web: the web app (index.html, src/, styles/), served at /.
# In Docker it is copied to /backend/web (see Dockerfile).
WEB_DIR = Path(os.environ.get("WEB_DIR", REPO_DIR / "apps" / "web")).resolve()

# One JSON file per case. In Docker this is a named volume mounted at /data.
DATA_DIR = Path(os.environ.get("DATA_DIR", BACKEND_DIR / "data")).resolve()
CASES_DIR = DATA_DIR / "cases"

# Login (HTTP Basic, one user for now; see auth.py). The password is stored only
# as an scrypt hash: create it with `python3 -m app.passwords`. Both unset = auth
# off, for local development only. docker-compose.yml requires both.
AUTH_USER = os.environ.get("PULSENOTE_USER", "")
AUTH_PASSWORD_HASH = os.environ.get("PULSENOTE_PASSWORD_HASH", "")
