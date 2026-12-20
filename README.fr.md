# WorldPol pour Python

[English](README.md) · [Documentation de l’API](https://world-pol.com/api/v1?lang=fr) · [Demander un accès](https://world-pol.com/acces?lang=fr)

WorldPol rattache les publications sur X, Bluesky, Facebook et Instagram aux responsables politiques et aux organisations internationales qui en sont les auteurs. Le répertoire et les publications partagent les mêmes codes de pays et d’institution.

## Installation

Le client fonctionne avec Python 3.10 ou une version ultérieure et sa bibliothèque standard. Si vous avez accès au dépôt, installez le client dans l’environnement de votre projet.

```sh
git clone git@github.com:antoinelemor/world-pol-python.git
cd world-pol-python
python -m pip install .
```

La clé API est distincte de la clé d’accès qui sert à vous connecter au site. Utilisez votre gestionnaire de secrets pour renseigner la variable d’environnement `WORLDPOL_API_KEY`. Dans une session interactive, vous pouvez aussi utiliser `key=getpass.getpass()` après avoir importé `getpass`. Ne copiez jamais votre clé dans un script, un carnet ou un résultat partagé.

```python
from worldpol_client import WorldPol

api = WorldPol()
acces = api.me()
print(acces["tier"], acces["used_today"], acces["daily"], acces["page_size"])
```

## Que publient les membres de la Chambre des communes du Canada ?

Le filtre `country="CA"` sélectionne le Canada. Le filtre `institution="CA"` cible la Chambre des communes. Le champ `id` d’une personne dans le répertoire correspond au champ `person_id` de ses publications.

```python
for institution in api.institutions(country="CA"):
    print(institution["id"], institution["name_fr"])

personnes = api.people(institution="CA", limit=10)
if personnes.data:
    personne = personnes.data[0]
    print(personne["name"], personne["platforms"])
    for publication in api.posts(person_id=personne["id"]):
        print(publication["posted_at"], publication["platform"], publication["url"])
```

Pour compter les publications par réseau, cet exemple retient les sept dernières journées complètes en temps universel (UTC). Il lit cinq pages au maximum et indique si le décompte est partiel.

```python
from collections import Counter
from datetime import datetime, timedelta, timezone

jour = datetime.now(timezone.utc).date()
filtres = dict(institution="CA", since=jour - timedelta(days=7),
               until=jour - timedelta(days=1), limit=acces["page_size"])
total = Counter()
for page in api.pages("posts", max_pages=5, **filtres):
    total.update(publication["platform"] for publication in page)
    suite = page.next_cursor

print(total)
if suite is not None:
    print("Décompte partiel. La période compte d’autres publications.")
    # Pour poursuivre, utilisez api.pages("posts", cursor=suite, **filtres).
```

## Paramètres

| Méthode | Résultat |
| --- | --- |
| `me()` | Niveau d’accès, quotas, utilisation et date d’expiration |
| `institutions()` | Codes, noms bilingues et effectifs au répertoire |
| `people()` | Personnes et organisations, mandats et réseaux |
| `posts()` | Publications, liens, dates et mesures disponibles |

Les trois listes acceptent `country`, `institution`, `limit` et `cursor`. Les filtres se cumulent. La méthode `posts()` accepte aussi `person_id`, `platform` (`x`, `bluesky`, `facebook`, `instagram`), `since` et `until` (dates UTC inclusives au format `AAAA-MM-JJ` ou objets `date`). Par défaut, chaque page contient au plus 20 résultats. La liste des dictionnaires se trouve dans `page.data`. Enregistrez `page.next_cursor` et vos filtres pour reprendre la collecte avec le même compte. La valeur `None` indique la dernière page.

Une mesure absente prend la valeur `None`. Un zéro observé prend la valeur `0`. Le champ `truncated` indique si le texte est incomplet. La couverture varie selon les pays et les réseaux. Consultez la [méthode](https://world-pol.com/methode?lang=fr) et les [conditions d’accès](https://world-pol.com/conditions?lang=fr) avant de diffuser vos résultats.

## Quotas et erreurs

Chaque page utilise une requête. Le client ne suit aucune redirection et ne répète aucune requête automatiquement. Le délai d’attente réseau est de 30 secondes par défaut. Pour le modifier, utilisez par exemple `WorldPol(timeout=60)`.

```python
from worldpol_client import RateLimitError, WorldPolError

try:
    page = api.posts(country="CA", platform="bluesky")
except RateLimitError as erreur:
    print("Quota atteint. Délai en secondes", erreur.retry_after)
except WorldPolError as erreur:
    print(erreur.status, erreur.code)
```

Le code HTTP 400 signale un problème de filtre, de taille de page ou de curseur. Pour une erreur 401, vérifiez la clé et sa date d’expiration. Pour une erreur 429 ou 503, consultez `retry_after` et reprenez au dernier curseur enregistré une fois le délai écoulé. Un délai ou un statut HTTP absent prend la valeur `None`.

Après l’installation, lancez les tests hors ligne avec `python -m unittest discover -s tests`.
