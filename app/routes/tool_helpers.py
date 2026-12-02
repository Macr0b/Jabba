"""Ce que partagent les API des outils de l'appli (Mémoire d'atelier, Courses, Tâches, Papiers, Veille,
Vidéothèque) : l'erreur du service traduite en réponse, et le corps JSON vérifié.

Sommaire :
  run(action, *args)   : appelle le service ; ValueError → 400 (le message tel quel), KeyError → 404
  json_body(request)   : le corps de la requête, un objet JSON (400 sinon, même illisible)
"""

from fastapi import HTTPException


def run(action, *args):
    try:
        return action(*args)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except KeyError as error:
        raise HTTPException(404, f"Introuvable : {error.args[0]}.")


async def json_body(request):
    try:
        body = await request.json()
    except ValueError:  # pas du JSON : une erreur claire, pas une erreur 500
        body = None
    if not isinstance(body, dict):
        raise HTTPException(400, "Requête illisible.")
    return body
